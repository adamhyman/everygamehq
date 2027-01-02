// A team's page, /team/<id>: where it plays, who runs it and how to reach them, and its roster. For its coaches,
// players, and families, and its league's admins; coaches and admins also see how to reach each player's family.
// Anyone else, logged in or not, sees its public page if it has one: where it plays, its coaches, and if chosen, its
// schedule, but never its players.
// A coach's own team's head coaches also change its coaches, invite players, and see its league applications here,
// and its coaches and team manager have a Settings tab (see TeamSettings); families answer its invites and can take
// their own player off it.
// Also the Teams section, listing the teams you play on, your children play on, or you help run, where coaches make
// their own teams.
import { useEffect, useState, type ReactNode } from 'react';
import { ActivityIndicator, Image, Pressable, Text, View, useWindowDimensions } from 'react-native';

import { SPORTS, type Sport } from '../sports';
import { font, radius, useTheme } from '../theme';
import { AuthScreen } from './AuthScreen';
import { LeaguesYouRun } from './LeagueScreen';
import { OrganizationsYouRun } from './OrganizationManageScreen';
import { MessageFamilies } from './Outreach';
import { Avatar, GroupPhoto } from './ProfilePhoto';
import { TeamPhotos } from './TeamPhotos';
import { TeamSchedule } from './TeamSchedule';
import { TeamSettings } from './TeamSettings';
import {
  activeSports,
  api,
  ApiError,
  fullName,
  hasBeta,
  hasRole,
  leaguePath,
  mediaUrl,
  pageRoleOf,
  TEAM_ROLES,
  teamPath,
  teamRoleLabel,
  type ApiUser,
  type MyTeam,
  type PublicTeamPage,
  type TeamApplication,
  type TeamPage,
  type TeamRole,
} from './api';
import { Button, Card, Choice, confirm, Field, Message, TextButton, UnderlineTabs } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

// Like "Westside Hoops · Winter 2027 · U12".
const whereItPlays = (team: Pick<TeamPage, 'league' | 'season' | 'division'>) =>
  [team.league?.name, team.season, team.division].filter(Boolean).join(' · ');

// Like "Waiting for an answer" or "Approved".
const applicationStatus = (a: TeamApplication) =>
  ({ pending: 'Waiting for an answer', approved: 'Approved', declined: 'Declined', withdrawn: 'Withdrawn' })[a.status];

const reach = (c: { email?: string | null; phone?: string | null }) => [c.email, c.phone].filter(Boolean).join(' · ');

// The team's coaches and manager, with links to their coach pages, and on the team's own page, how to reach them.
// after is anything to put at the end of a coach's row, like a button.
function CoachRows({ staff, goTo, after }: { staff: TeamPage['staff']; goTo: (path: string) => void; after?: (s: TeamPage['staff'][number]) => ReactNode }) {
  const { t } = useTheme();
  return (
    <>
      {staff.length === 0 && <Text style={{ color: t.muted }}>No coaches yet.</Text>}
      {staff.map((s) => (
        <View key={s.id} style={{ paddingVertical: 10, borderTopWidth: 1, borderTopColor: t.grid, flexDirection: 'row', alignItems: 'center', gap: 12 }}>
          <Avatar user={s.user} photo={s.photo} size={44} />
          <View style={{ flex: 1, gap: 2 }}>
            <Text style={{ color: t.heading, fontWeight: '700' }}>
              {/* A link to their coach page, when they have one. */}
              {s.user.username && hasRole(s.user, 'coach') ? (
                <Text style={{ color: t.accent }} accessibilityRole="link" onPress={() => goTo(`/coach/${s.user.username}`)}>
                  {fullName(s.user)}
                </Text>
              ) : (
                fullName(s.user)
              )}{' '}
              <Text style={{ color: t.mutedStrong, fontWeight: '400' }}>· {teamRoleLabel(s.role)}</Text>
            </Text>
            {[s.email, s.phone].filter(Boolean).map((how) => (
              <Text key={how} selectable style={{ color: t.mutedStrong, fontSize: font.sm }}>
                {how}
              </Text>
            ))}
          </View>
          {after?.(s)}
        </View>
      ))}
    </>
  );
}

// Like "WW" for Westside Warriors, for a team with no photo.
const initials = (name: string) =>
  name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((word) => word[0].toUpperCase())
    .join('');

// The top of a team's page: its photo across the top, or its initials beside its name; its name, sport, and where it
// plays, with a link to its league; and at the right, anything else, like the button to its chat.
function TeamHeading({ team, goTo, photo = true, end }: { team: TeamPage | PublicTeamPage; goTo: (path: string) => void; photo?: boolean; end?: ReactNode }) {
  const { t } = useTheme();
  const banner = photo && !!team.photo;
  const details: ReactNode[] = [SPORTS[team.sport].name];
  if (team.league) {
    details.push(
      <Text key="league" style={{ color: t.accent, fontWeight: '600' }} accessibilityRole="link" onPress={() => goTo(leaguePath(team.league!.slug))}>
        {team.league.name}
      </Text>,
    );
  }
  if (team.season) details.push(team.season);
  if (team.division) details.push(team.division);
  if (team.playsIn?.length) details.push(`Plays in ${team.playsIn.map((a) => `${a.league.name} ${a.season} (${a.division})`).join(', ')}`);
  return (
    <>
      {banner && (
        <Image
          source={{ uri: mediaUrl(team.photo!) }}
          resizeMode="cover"
          style={{ height: 220, marginTop: -20, marginHorizontal: -20, marginBottom: 16, borderTopLeftRadius: radius.lg, borderTopRightRadius: radius.lg, backgroundColor: t.chip }}
          accessibilityLabel={`Photo of ${team.name}`}
        />
      )}
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 16 }}>
        {!banner && (
          <View style={{ width: 64, height: 64, borderRadius: radius.lg, backgroundColor: t.primary, alignItems: 'center', justifyContent: 'center' }}>
            <Text style={{ color: '#fff', fontSize: font.xl, fontWeight: '800' }}>{initials(team.name)}</Text>
          </View>
        )}
        <View style={{ flex: 1, minWidth: 200, gap: 4 }}>
          <Text style={{ fontSize: font.xxl, fontWeight: '800', color: t.heading }}>{team.name}</Text>
          <Text style={{ color: t.mutedStrong, lineHeight: 20 }}>
            {details.map((d, i) => (
              <Text key={i}>
                {i > 0 && ' · '}
                {d}
              </Text>
            ))}
          </Text>
        </View>
        {end}
      </View>
    </>
  );
}

// A team's public page, for anyone not on it: where it plays, its coaches, and if its coaches chose, its schedule.
function PublicTeam({ team, goTo }: { team: PublicTeamPage; goTo: (path: string) => void }) {
  return (
    <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Card>
        <TeamHeading team={team} goTo={goTo} />
      </Card>
      {/* Without goTo, its events don't link to their own pages, which are only for the team. */}
      {team.publicSchedule !== 'hidden' && <TeamSchedule teamId={team.id} />}
      <Card title="Coaches">
        <CoachRows staff={team.staff} goTo={goTo} />
      </Card>
    </View>
  );
}

// Wide enough for a team page's second column.
const TWO_COLUMNS = 960;

export function TeamScreen({
  id,
  user,
  onSignedIn,
  goTo,
}: {
  id: number;
  user: ApiUser | null;
  onSignedIn: (user: ApiUser) => void;
  goTo: (path: string) => void;
}) {
  const { t } = useTheme();
  const [page, setPage] = useState<TeamPage | PublicTeamPage | null>(null);
  const team = page && !('publicView' in page) ? page : null;
  const setTeam = (next: TeamPage) => setPage(next);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<{ text: string; kind: 'error' | 'success' } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [tab, setTab] = useState<'team' | 'settings'>('team');
  const [addingCoach, setAddingCoach] = useState(false);
  const [coachIdentifier, setCoachIdentifier] = useState('');
  const [coachRole, setCoachRole] = useState<TeamRole>('assistant');
  const [playerIdentifier, setPlayerIdentifier] = useState('');
  const [invitable, setInvitable] = useState<{ id: number; name: string }[]>([]);
  const wide = useWindowDimensions().width >= TWO_COLUMNS;

  const load = () => api.team(id).then(setPage, (e) => setError(errorText(e)));
  useEffect(() => {
    load();
  }, [id]);

  // A coach's own team's head coaches pick players to invite from the players they coach and their children. Not
  // once it's archived, when nothing about it changes.
  const ownTeam = !!team?.independent && team.youManage && !team.archived;
  useEffect(() => {
    if (ownTeam) api.invitable(id).then(setInvitable, () => {});
  }, [ownTeam, id, team?.invites?.length, team?.roster.length]);

  // Runs a change; the team's page comes back from most of them, or is loaded again.
  const run = async (key: string, action: () => Promise<TeamPage | unknown>, done?: string) => {
    setBusy(key);
    setNote(null);
    try {
      const next = await action();
      if (next && typeof next === 'object' && 'roster' in next) setTeam(next as TeamPage);
      else await load();
      if (done) setNote({ text: done, kind: 'success' });
      return true;
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
      return false;
    } finally {
      setBusy(null);
    }
  };

  useEffect(() => {
    if (page && typeof document !== 'undefined') document.title = page.name;
  }, [page]);

  if (page && 'publicView' in page) return <PublicTeam team={page} goTo={goTo} />;
  if (!team) {
    return (
      <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center', gap: 16 }}>
        <Card title="Team">{error ? <Message text={error} /> : <ActivityIndicator />}</Card>
        {/* A team without a public page may be one they're on, once they log in. */}
        {error && !user && <AuthScreen onSignedIn={onSignedIn} intro="If you're on this team, log in to see it." />}
      </View>
    );
  }

  // A coach's own team's coaches and team manager change its name, where it plays, its photo, and its public page in its
  // Settings tab. A league's team's admins choose its photo and public page there.
  const hasSettings = team.independent ? team.youRunIt : team.youManage;
  const settings = hasSettings && tab === 'settings';
  const photoHere = team.youRunIt && !hasSettings;

  const takeOff = async (m: TeamPage['roster'][number]) => {
    const name = m.player.firstName || 'this player';
    const question = team.youManage ? `Take ${name} off ${team.name}? Their family will be told.` : `Take ${name} off ${team.name}? The coaches will be told.`;
    if (!(await confirm(question, team.youManage ? 'Take off' : 'Leave'))) return;
    run(`off-${m.id}`, () => api.removeTeamMember(m.id), `${name} is off ${team.name}.`);
  };

  const addCoach = async () => {
    if (await run('coach', () => api.addOwnTeamStaff(team.id, coachIdentifier, coachRole), 'Added. They have been told.')) {
      setAddingCoach(false);
      setCoachIdentifier('');
    }
  };

  const invite = async (who: { playerId: number } | { identifier: string }, key: string) => {
    if (await run(key, () => api.invitePlayer(team.id, who), 'Invited. Their family (or they) will be asked to say yes.')) setPlayerIdentifier('');
  };

  const withdraw = async (a: TeamApplication) => {
    const what = a.status === 'approved' ? `Take ${team.name} out of ${a.league.name}?` : `Withdraw ${team.name}'s application to ${a.league.name}?`;
    if (!(await confirm(what, 'Withdraw'))) return;
    run(`app-${a.id}`, () => api.withdrawApplication(a.id), 'Withdrawn.');
  };

  const row = { paddingVertical: 10, borderTopWidth: 1, borderTopColor: t.grid, gap: 2 };

  return (
    <View style={{ maxWidth: settings || !wide ? 720 : 1120, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Card>
        {/* Those who can change the photo here, without a Settings tab, see it with its buttons. */}
        {!settings && photoHere && (
          <GroupPhoto
            photo={team.photo}
            name={team.name}
            canChange
            upload={(photo) => api.setTeamPhoto(team.id, photo)}
            remove={() => api.removeTeamPhoto(team.id)}
          />
        )}
        <TeamHeading
          team={team}
          goTo={goTo}
          photo={!settings && !photoHere}
          end={
            team.inChat && (
              <Button
                label={team.chatUnread ? `Team chat (${team.chatUnread} new)` : 'Team chat'}
                kind={team.chatUnread ? 'primary' : 'secondary'}
                onPress={() => goTo(`/team/${team.id}/chat`)}
              />
            )
          }
        />
        {hasSettings && (
          <View style={{ marginTop: 16, marginBottom: -8 }}>
            <UnderlineTabs
              options={[
                { key: 'team' as const, label: 'Team' },
                { key: 'settings' as const, label: 'Settings' },
              ]}
              value={tab}
              onChange={setTab}
            />
          </View>
        )}
        {note && (
          <View style={{ marginTop: 12 }}>
            <Message text={note.text} kind={note.kind} />
          </View>
        )}
        {!team.announced && (
          <View style={{ marginTop: 12 }}>
            <Message text="This team isn't announced yet, so only the league's admins can see it." />
          </View>
        )}
        {team.archived && (
          <View style={{ marginTop: 12 }}>
            <Message
              kind="info"
              text={`${team.name} is archived. Its page stays as it was, but nothing about it can change, and its events aren't on calendars.${team.youManage ? ' You can unarchive it in Settings.' : ''}`}
            />
          </View>
        )}
      </Card>

      {settings && <TeamSettings team={team} onChanged={setTeam} onRemoved={() => goTo('/teams')} />}

      {!settings &&
        (() => {
          // The schedule, roster, and photos; beside them on wide screens, the coaches and the tools for running the team.
          const schedule = (
            <>
              {team.announced && <TeamSchedule teamId={team.id} zoneInSettings={hasSettings && !!team.independent} goTo={goTo} />}
            </>
          );
          const coaches = (
            <>
              <Card title="Coaches">
                  <CoachRows
                    staff={team.staff}
                    goTo={goTo}
                    after={(s) =>
                      ownTeam && <TextButton label="Remove" danger onPress={() => run(`staff-${s.id}`, () => api.removeOwnTeamStaff(s.id))} busy={busy === `staff-${s.id}`} />
                    }
                  />
                  {ownTeam &&
                    (addingCoach ? (
                      <View style={{ marginTop: 12 }}>
                        <Field label="Their email or username" value={coachIdentifier} onChangeText={setCoachIdentifier} autoCapitalize="none" />
                        <Choice options={TEAM_ROLES} value={coachRole} onChange={setCoachRole} />
                        <View style={{ flexDirection: 'row', gap: 8 }}>
                          <Button label="Add" onPress={addCoach} busy={busy === 'coach'} disabled={!coachIdentifier.trim()} />
                          <Button label="Cancel" kind="secondary" onPress={() => setAddingCoach(false)} />
                        </View>
                      </View>
                    ) : (
                      <View style={{ flexDirection: 'row', marginTop: 12 }}>
                        <Button label="Add a coach or team manager" kind="secondary" onPress={() => setAddingCoach(true)} />
                      </View>
                    ))}
                </Card>
            </>
          );
          const rest = (
            <>
                  <Card title={`Roster (${team.roster.length})`}>
                  {team.roster.length === 0 && <Text style={{ color: t.muted }}>No players yet.</Text>}
                  {team.roster.map((m) => (
                    <View key={m.id} style={[row, { flexDirection: 'row', alignItems: 'center', gap: 12 }]}>
                      <Avatar user={m.player} photo={m.photo} size={44} />
                      <View style={{ flex: 1, gap: 2 }}>
                        {/* A link to their player page, when they have one. */}
                        {pageRoleOf(m.player) === 'player' ? (
                          <Text style={{ color: t.accent, fontWeight: '700' }} accessibilityRole="link" onPress={() => goTo(`/player/${m.player.username}`)}>
                            {fullName(m.player)}
                          </Text>
                        ) : (
                          <Text style={{ color: t.heading, fontWeight: '700' }}>{fullName(m.player)}</Text>
                        )}
                        {/* Each of the family on a line, with how to reach them under it, so an email doesn't break. */}
                        {m.contacts?.map((c, i) => (
                          <View key={i} style={{ marginTop: i ? 4 : 0 }}>
                            <Text selectable style={{ color: t.text, fontSize: font.sm }}>
                              {c.name}
                            </Text>
                            {!!reach(c) && (
                              <Text selectable style={{ color: t.muted, fontSize: font.sm }}>
                                {reach(c)}
                              </Text>
                            )}
                          </View>
                        ))}
                        {m.contacts?.length === 0 && <Text style={{ color: t.muted, fontSize: font.sm }}>No family contact yet.</Text>}
                      </View>
                      {m.canRemove && (
                        <TextButton label={team.youManage ? 'Take off' : 'Leave team'} danger onPress={() => takeOff(m)} busy={busy === `off-${m.id}`} />
                      )}
                    </View>
                  ))}
                </Card>
                {team.announced && !team.independent && <TeamPhotos teamId={team.id} teamName={team.name} />}
                {team.independent && <TeamPhotos teamId={team.id} teamName={team.name} />}
            </>
          );
          const tools = (
            <>
                  {ownTeam && (
                  <Card title="Add players">
                    <Text style={{ color: t.mutedStrong, lineHeight: 20, marginBottom: 8 }}>
                      A youth's family, or an adult player, is asked to say yes before they join.
                    </Text>
                    {invitable.map((p) => (
                      <View key={p.id} style={[row, { flexDirection: 'row', alignItems: 'center', gap: 8 }]}>
                        <Text style={{ flex: 1, color: t.text }}>{p.name}</Text>
                        <TextButton label="Invite" onPress={() => invite({ playerId: p.id }, `invite-${p.id}`)} busy={busy === `invite-${p.id}`} />
                      </View>
                    ))}
                    <View style={{ marginTop: 8 }}>
                      <Field
                        label="Someone else: their email or username"
                        value={playerIdentifier}
                        onChangeText={setPlayerIdentifier}
                        autoCapitalize="none"
                        hint="For a youth, their username. They need a parent on EveryGameHQ."
                      />
                      <View style={{ flexDirection: 'row' }}>
                        <Button label="Invite" onPress={() => invite({ identifier: playerIdentifier }, 'invite')} busy={busy === 'invite'} disabled={!playerIdentifier.trim()} />
                      </View>
                    </View>
                    {!!team.invites?.length && (
                      <View style={{ marginTop: 16 }}>
                        <Text style={{ color: t.heading, fontWeight: '700', marginBottom: 4 }}>Waiting for an answer</Text>
                        {team.invites.map((inv) => (
                          <View key={inv.id} style={[row, { flexDirection: 'row', alignItems: 'center', gap: 8 }]}>
                            <Text style={{ flex: 1, color: t.text }}>{fullName(inv.player)}</Text>
                            <TextButton label="Take back" onPress={() => run(`cancel-${inv.id}`, () => api.cancelTeamInvite(inv.id))} busy={busy === `cancel-${inv.id}`} />
                          </View>
                        ))}
                      </View>
                    )}
                  </Card>
                )}
                {ownTeam && (
                  <Card title="Leagues">
                    <Text style={{ color: t.mutedStrong, lineHeight: 20, marginBottom: 8 }}>
                      To play in a league where teams apply, open the league's page and choose Apply with your team.
                    </Text>
                    {team.applications?.length === 0 && <Text style={{ color: t.muted }}>{team.name} hasn't applied to any leagues.</Text>}
                    {team.applications?.map((a) => (
                      <View key={a.id} style={[row, { flexDirection: 'row', alignItems: 'center', gap: 8 }]}>
                        <View style={{ flex: 1, gap: 2 }}>
                          <Text style={{ color: t.accent, fontWeight: '700' }} accessibilityRole="link" onPress={() => goTo(leaguePath(a.league.slug))}>
                            {a.league.name}
                          </Text>
                          <Text style={{ color: t.mutedStrong }}>
                            {a.season} · {a.division} · {applicationStatus(a)}
                          </Text>
                        </View>
                        {(a.status === 'pending' || a.status === 'approved') && (
                          <TextButton label="Withdraw" danger onPress={() => withdraw(a)} busy={busy === `app-${a.id}`} />
                        )}
                      </View>
                    ))}
                  </Card>
                )}
            </>
          );
          return (
            <>
                {!team.youManage &&
                  team.invites?.map((inv) => (
                    <Card key={inv.id} title="Invitation">
                      <Text style={{ color: t.text, lineHeight: 22, marginBottom: 12 }}>
                        {fullName(inv.invitedBy)} asked {inv.player.firstName || fullName(inv.player)} to join {team.name}.
                      </Text>
                      <View style={{ flexDirection: 'row', gap: 8 }}>
                        <Button label="Say yes" onPress={() => run(`yes-${inv.id}`, () => api.answerTeamInvite(inv.id, 'accept'), `${inv.player.firstName} joined ${team.name}.`)} busy={busy === `yes-${inv.id}`} />
                        <Button label="No thanks" kind="secondary" onPress={() => run(`no-${inv.id}`, () => api.answerTeamInvite(inv.id, 'decline'), 'Declined.')} busy={busy === `no-${inv.id}`} />
                      </View>
                    </Card>
                  ))}
              {/* On narrow screens, the coaches come right after the schedule. */}
              {wide ? (
                <View style={{ flexDirection: 'row', gap: 20, alignItems: 'flex-start' }}>
                  <View style={{ flex: 1, minWidth: 0, gap: 16 }}>
                    {schedule}
                    {rest}
                  </View>
                  <View style={{ width: 360, gap: 16 }}>
                    {coaches}
                    {tools}
                  </View>
                </View>
              ) : (
                <>
                  {schedule}
                  {coaches}
                  {rest}
                  {tools}
                </>
              )}
            </>
          );
        })()}
    </View>
  );
}

// The Teams section: the leagues you run, then teams you play on, your children play on, or you help run.
export function TeamsScreen({ user, goTo }: { user: ApiUser; goTo: (path: string) => void }) {
  const { t } = useTheme();
  const [teams, setTeams] = useState<MyTeam[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const sports = activeSports(user);
  const multiSport = hasBeta(user, 'multisport');
  const [making, setMaking] = useState(false);
  const [name, setName] = useState('');
  const [sport, setSport] = useState<Sport>(sports[0]);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.myTeams().then(setTeams, (e) => setError(errorText(e)));
  }, []);

  const make = async () => {
    setBusy(true);
    setError(null);
    try {
      const team = await api.createTeam(name, sport);
      goTo(teamPath(team.id));
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  };


  // A team in the list, which opens its page.
  const listed = (team: MyTeam, i: number) => (
    <Pressable
      key={team.id}
      onPress={() => goTo(teamPath(team.id))}
      accessibilityRole="link"
      style={{ paddingVertical: 12, borderTopWidth: i ? 1 : 0, borderTopColor: t.grid, gap: 2 }}
    >
      <Text style={{ color: t.accent, fontWeight: '700', fontSize: font.md }}>{team.name}</Text>
      {/* The sport only matters to people trying out more than one. */}
      {(multiSport || !!whereItPlays(team)) && (
        <Text style={{ color: t.mutedStrong }}>
          {[multiSport && SPORTS[team.sport].name, whereItPlays(team)].filter(Boolean).join(' · ')}
        </Text>
      )}
      <Text style={{ color: t.text }}>
        {[
          team.yourRole && `You: ${teamRoleLabel(team.yourRole)}`,
          team.player && (team.player.id === user.id ? 'You play' : `${team.player.firstName} plays`),
        ]
          .filter(Boolean)
          .join(' · ')}
      </Text>
    </Pressable>
  );

  return (
    <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Text style={{ fontSize: font.xxl, fontWeight: '800', color: t.heading }}>Teams</Text>
      <OrganizationsYouRun user={user} goTo={goTo} />
      <LeaguesYouRun user={user} goTo={goTo} />
      {hasRole(user, 'coach') && <MessageFamilies />}
      {hasRole(user, 'coach') && !user.juniorCoach && (
        <Card title="Your own team">
          {making ? (
            <>
              <Text style={{ color: t.mutedStrong, lineHeight: 20, marginBottom: 12 }}>
                Like a travel team. You'll be its head coach, invite its players, and can apply to play in leagues.
              </Text>
              <Field label="Team name" value={name} onChangeText={setName} maxLength={60} placeholder="Westside Elite 12U" />
              {sports.length > 1 && (
                <>
                  <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 4 }}>Sport</Text>
                  <Choice options={sports.map((key) => ({ key, label: SPORTS[key].name }))} value={sport} onChange={setSport} />
                </>
              )}
              <View style={{ flexDirection: 'row', gap: 8 }}>
                <Button label="Make the team" onPress={make} busy={busy} disabled={!name.trim()} />
                <Button label="Cancel" kind="secondary" onPress={() => setMaking(false)} />
              </View>
            </>
          ) : (
            <View style={{ flexDirection: 'row' }}>
              <Button label="Make a team" onPress={() => setMaking(true)} />
            </View>
          )}
        </Card>
      )}
      <Card>
        {error && <Message text={error} />}
        {!teams && !error && <ActivityIndicator />}
        {teams?.length === 0 && (
          <Text style={{ color: t.muted, lineHeight: 20 }}>
            You're not on any teams yet. When a league puts you or your child on a team, or you start coaching one, it
            shows here.
          </Text>
        )}
        {!!teams?.length && teams.every((team) => team.archived) && (
          <Text style={{ color: t.muted, lineHeight: 20 }}>Your teams are all archived.</Text>
        )}
        {teams?.filter((team) => !team.archived).map((team, i) => listed(team, i))}
      </Card>
      {teams?.some((team) => team.archived) && (
        <Card title="Archived">
          {teams.filter((team) => team.archived).map((team, i) => listed(team, i))}
        </Card>
      )}
    </View>
  );
}

