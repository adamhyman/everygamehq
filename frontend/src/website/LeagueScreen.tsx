// A league's public page, /league/<slug>: what it is, its seasons, and each season's divisions and teams. Anyone
// can see it. Families sign up their children there (adult players sign up themselves), and see and withdraw their
// sign-ups. Where teams apply instead, coaches apply with their own teams.
// The league's admins also get a link to manage it. Also the list of leagues you run, at the top of Teams.
import { useEffect, useState } from 'react';
import { ActivityIndicator, Image, Text, View } from 'react-native';

import { SPORTS } from '../sports';
import { font, radius, useTheme } from '../theme';
import {
  api,
  ApiError,
  divisionRange,
  divisionSpotsLabel,
  costLabel,
  fitsDivision,
  fullName,
  LEAGUE_GENDERS,
  leaguePath,
  mediaUrl,
  mediumDate,
  organizationPath,
  placementValue,
  showCurrentLeagueAddress,
  toIsoDate,
  typeDate,
  type ApiUser,
  type League,
  type MyTeam,
  type Registerable,
  type Registration,
  type RegistrationFields,
  type Season,
} from './api';
import { AuthScreen } from './AuthScreen';
import { timeLabel } from './CoachScheduleScreen';
import { momentOf, zoneNote } from './timezones';
import { Button, Card, Choice, confirm, Field, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

// Like "Sign-ups open until Dec 15, 2026", or "Sign-ups open Dec 1, 2026 at 9:00 AM" (with the time zone when it isn't
// yours).
export function registrationLabel(season: Season) {
  const { registrationOpens: opens, registrationOpensAt: at, registrationCloses: closes } = season;
  if (season.registrationOpen) return closes ? `Sign-ups open until ${mediumDate(closes)}` : 'Sign-ups open';
  if (opens && momentOf(opens, at ?? 0, season.timezone) > Date.now()) {
    return `Sign-ups open ${mediumDate(opens)}${at === null ? '' : ` at ${timeLabel(at)}${zoneNote(season.timezone)}`}`;
  }
  return 'Sign-ups closed';
}

export const seasonDates = (season: Season) => `${mediumDate(season.startDate)} – ${mediumDate(season.endDate)}`;

// Like "Registered" or "On the waitlist (#3)".
export const registrationStatus = (r: Pick<Registration, 'status' | 'waitlistPosition'>) =>
  r.status === 'waitlisted' ? `On the waitlist (#${r.waitlistPosition})` : 'Registered';

// A grade typed as a number or K: 0 for kindergarten, or null if it isn't one.
export function typedGrade(text: string) {
  const value = text.trim().toLowerCase();
  if (value === 'k') return 0;
  return /^\d{1,2}$/.test(value) && Number(value) <= 12 ? Number(value) : null;
}

function SignUpForm({
  league,
  season,
  people,
  onDone,
  onCancel,
}: {
  league: League;
  season: Season;
  // Who can still be signed up for this season.
  people: Registerable[];
  onDone: (note: string) => void;
  onCancel: () => void;
}) {
  const { t } = useTheme();
  const [playerId, setPlayerId] = useState(people[0]?.id ?? 0);
  const [gender, setGender] = useState<'male' | 'female' | ''>('');
  const [birthDate, setBirthDate] = useState('');
  const [grade, setGrade] = useState('');
  const [divisionId, setDivisionId] = useState(0);
  const [notes, setNotes] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (people.length === 0) {
    return (
      <View style={{ marginTop: 12, gap: 8 }}>
        <Text style={{ color: t.mutedStrong, lineHeight: 20 }}>
          Everyone you can sign up is already signed up. To sign up a child, add them on your Account page first.
        </Text>
        <View style={{ flexDirection: 'row' }}>
          <Button label="Close" kind="secondary" onPress={onCancel} />
        </View>
      </View>
    );
  }

  const player = people.find((p) => p.id === playerId) ?? people[0];
  const name = player.isYou ? 'you' : player.name.split(' ')[0];
  const method = season.divisionMethod;
  // Adults without a date of birth on their account give it here. A youth's is on their profile.
  const asksBirthDate = method !== 'grade' && !player.birthDate && player.type !== 'youth';
  const missingYouthBirthDate = method !== 'grade' && !player.birthDate && player.type === 'youth';
  const typedBirthDate = asksBirthDate ? toIsoDate(birthDate) : player.birthDate;
  const value = placementValue(method, season, typedBirthDate, method === 'grade' ? typedGrade(grade) : null);
  const fitting = value === null ? [] : season.divisions.filter((d) => fitsDivision(d, value));
  const division = fitting.find((d) => d.id === divisionId);
  const divisionFull = !!division && division.spotsLeft !== null && division.spotsLeft <= 0;
  const leagueGender = LEAGUE_GENDERS.find((g) => g.key === league.gender)!.label.toLowerCase();
  const youth = player.type === 'youth';

  const choose = (id: number) => {
    setPlayerId(id);
    setDivisionId(0);
  };

  const submit = async () => {
    if (league.gender !== 'coed' && !gender) {
      setError(`Say whether ${name === 'you' ? 'you are' : `${name} is`} a ${youth ? 'boy or a girl' : 'man or a woman'}.`);
      return;
    }
    if (!division) {
      setError('Choose a division.');
      return;
    }
    const fields: RegistrationFields = {
      playerId: player.id,
      divisionId: division.id,
      notes,
      ...(gender && { gender }),
      ...(asksBirthDate && typedBirthDate && { birthDate: typedBirthDate }),
      ...(method === 'grade' && { grade: typedGrade(grade)! }),
    };
    setBusy(true);
    setError(null);
    try {
      const saved = await api.signUpForSeason(season.id, fields);
      const who = player.isYou ? 'You are' : `${player.name.split(' ')[0]} is`;
      onDone(
        saved.status === 'waitlisted'
          ? `${division.name} is full, so ${who.toLowerCase()} #${saved.waitlistPosition} on its waitlist. The league will let you know if a spot opens.`
          : `${who} signed up for ${division.name}.`,
      );
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const label = { color: t.mutedStrong, fontWeight: '600' as const, marginBottom: 4 };
  return (
    <View style={{ marginTop: 12 }}>
      <Message text={error} />
      <Text style={label}>Who's playing?</Text>
      <Choice options={people.map((p) => ({ key: String(p.id), label: p.isYou ? `${p.name} (you)` : p.name }))} value={String(player.id)} onChange={(id) => choose(Number(id))} />

      {league.gender !== 'coed' && (
        <>
          <Text style={label}>This league is for {leagueGender}. {name === 'you' ? 'Are you' : `Is ${name}`} a…</Text>
          <Choice
            options={[
              { key: 'male' as const, label: youth ? 'Boy' : 'Man' },
              { key: 'female' as const, label: youth ? 'Girl' : 'Woman' },
            ]}
            value={gender}
            onChange={setGender}
          />
        </>
      )}

      {missingYouthBirthDate && <Message text={`Add ${name}'s date of birth on your Account page first, so we can find their division.`} />}
      {asksBirthDate && (
        <Field label="Your date of birth" value={birthDate} onChangeText={(v) => setBirthDate(typeDate(v))} placeholder="MM/DD/YYYY" inputMode="numeric" />
      )}
      {method === 'grade' && (
        <Field
          label={`What grade ${name === 'you' ? 'are you' : `is ${name}`} in?`}
          value={grade}
          onChangeText={setGrade}
          placeholder="5"
          hint="K for kindergarten."
          maxLength={2}
        />
      )}

      <Text style={label}>Division</Text>
      {value === null ? (
        <Text style={{ color: t.muted, marginBottom: 12 }}>
          {method === 'grade' ? 'Enter the grade to see the divisions.' : 'Enter the date of birth to see the divisions.'}
        </Text>
      ) : fitting.length === 0 ? (
        <Text style={{ color: t.muted, marginBottom: 12 }}>None of this season's divisions fit {name}.</Text>
      ) : (
        <Choice
          options={fitting.map((d) => {
            const spots = divisionSpotsLabel(league.teamMode, d);
            return { key: String(d.id), label: spots ? `${d.name} (${spots.toLowerCase()})` : d.name };
          })}
          value={division ? String(division.id) : ''}
          onChange={(id) => setDivisionId(Number(id))}
        />
      )}
      {divisionFull && (
        <Text style={{ color: t.mutedStrong, marginBottom: 12, lineHeight: 20 }}>
          {division!.name} is full. Signing up puts {name === 'you' ? 'you' : name} on its waitlist, and the league decides who gets the next spot.
        </Text>
      )}

      <Field
        label="Requests (optional)"
        value={notes}
        onChangeText={setNotes}
        multiline
        numberOfLines={3}
        maxLength={2000}
        hint="Like a coach or teammate you'd like. Only the league's admins see this."
      />
      <View style={{ flexDirection: 'row', gap: 8 }}>
        <Button label={divisionFull ? 'Join the waitlist' : 'Sign up'} onPress={submit} busy={busy} disabled={missingYouthBirthDate} />
        <Button label="Cancel" kind="secondary" onPress={onCancel} />
      </View>
    </View>
  );
}

function ApplyForm({
  league,
  season,
  teams,
  onDone,
  onCancel,
}: {
  league: League;
  season: Season;
  // Your own teams in the league's sport.
  teams: MyTeam[];
  onDone: (note: string) => void;
  onCancel: () => void;
}) {
  const { t } = useTheme();
  const [teamId, setTeamId] = useState(teams[0]?.id ?? 0);
  const [divisionId, setDivisionId] = useState(0);
  const [notes, setNotes] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (teams.length === 0) {
    return (
      <View style={{ marginTop: 12, gap: 8 }}>
        <Text style={{ color: t.mutedStrong, lineHeight: 20 }}>
          To apply, make your own {SPORTS[league.sport].name.toLowerCase()} team on the Teams page first. You need a coach
          account, and you'll be its head coach.
        </Text>
        <View style={{ flexDirection: 'row' }}>
          <Button label="Close" kind="secondary" onPress={onCancel} />
        </View>
      </View>
    );
  }

  const submit = async () => {
    const division = season.divisions.find((d) => d.id === divisionId);
    if (!division) {
      setError('Choose a division.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api.applyToDivision(teamId, division.id, notes);
      onDone(`Applied to ${division.name}. The league's admins will let you know.`);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const label = { color: t.mutedStrong, fontWeight: '600' as const, marginBottom: 4 };
  return (
    <View style={{ marginTop: 12 }}>
      <Message text={error} />
      <Text style={label}>Team</Text>
      <Choice options={teams.map((team) => ({ key: String(team.id), label: team.name }))} value={String(teamId)} onChange={(id) => setTeamId(Number(id))} />
      <Text style={label}>Division</Text>
      <Choice
        options={season.divisions.map((d) => {
          const spots = divisionSpotsLabel(league.teamMode, d);
          return { key: String(d.id), label: spots ? `${d.name} (${spots.toLowerCase()})` : d.name };
        })}
        value={divisionId ? String(divisionId) : ''}
        onChange={(id) => setDivisionId(Number(id))}
      />
      <Text style={{ color: t.muted, marginBottom: 12, lineHeight: 20 }}>
        The league's admins see your roster and decide, in the order teams applied.
      </Text>
      <Field label="Anything the league should know (optional)" value={notes} onChangeText={setNotes} multiline numberOfLines={3} maxLength={2000} />
      <View style={{ flexDirection: 'row', gap: 8 }}>
        <Button label="Apply" onPress={submit} busy={busy} />
        <Button label="Cancel" kind="secondary" onPress={onCancel} />
      </View>
    </View>
  );
}

export function LeagueScreen({
  slug,
  user,
  onSignedIn,
  goTo,
}: {
  slug: string;
  user: ApiUser | null;
  onSignedIn: (user: ApiUser) => void;
  goTo: (path: string) => void;
}) {
  const { t } = useTheme();
  const [league, setLeague] = useState<League | null>(null);
  const [error, setError] = useState<string | null>(null);
  // The season whose sign-up form (or login, when logged out) is open.
  const [signingUp, setSigningUp] = useState<number | null>(null);
  const [note, setNote] = useState<{ seasonId: number; text: string; kind: 'error' | 'success' } | null>(null);
  // Where teams apply: your own teams, which you can apply with.
  const [ownTeams, setOwnTeams] = useState<MyTeam[]>([]);

  const load = () => api.league(slug).then(setLeague, (e) => setError(errorText(e)));
  const teamsApply = league?.teamMode === 'applications';
  useEffect(() => {
    if (user && teamsApply) api.myTeams().then(setOwnTeams, () => {});
  }, [user?.id, teamsApply]);
  // Again after logging in, for who you can sign up.
  useEffect(() => {
    load();
  }, [slug, user?.id]);

  useEffect(() => {
    if (league && typeof document !== 'undefined') document.title = league.name;
    if (league) showCurrentLeagueAddress(slug, league);
  }, [league]);

  if (!league) {
    return (
      <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center' }}>
        <Card title="League">{error ? <Message text={error} /> : <ActivityIndicator />}</Card>
      </View>
    );
  }

  const withdraw = async (r: Registration, season: Season) => {
    const who = r.player.id === user?.id ? 'your' : `${r.player.firstName}'s`;
    if (!(await confirm(`Withdraw ${who} sign-up for ${season.name}?`, 'Withdraw'))) return;
    try {
      await api.withdrawRegistration(r.id);
      setNote({ seasonId: season.id, text: 'Withdrawn.', kind: 'success' });
      load();
    } catch (e) {
      setNote({ seasonId: season.id, text: errorText(e), kind: 'error' });
    }
  };

  const line = { color: t.mutedStrong, marginTop: 4, lineHeight: 20 };
  const gender = LEAGUE_GENDERS.find((g) => g.key === league.gender)!.label;
  const row = { flexDirection: 'row' as const, flexWrap: 'wrap' as const, alignItems: 'center' as const, gap: 8, paddingVertical: 8, borderTopWidth: 1, borderTopColor: t.grid };

  return (
    <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Card>
        {!!league.photo && (
          <Image
            source={{ uri: mediaUrl(league.photo) }}
            resizeMode="contain"
            style={{ width: '100%', height: 260, borderRadius: radius.md, backgroundColor: t.chip, marginBottom: 12 }}
            accessibilityLabel={`Photo of ${league.name}`}
          />
        )}
        <Text style={{ fontSize: font.xxl, fontWeight: '800', color: t.heading }}>{league.name}</Text>
        <Text style={line}>
          {SPORTS[league.sport].name} · {gender} · Run by{' '}
          <Text style={{ color: t.accent, fontWeight: '600' }} onPress={() => goTo(organizationPath(league.organization))} accessibilityRole="link">
            {league.organization.name}
          </Text>
        </Text>
        {!!league.description && <Text style={[line, { color: t.text, marginTop: 12 }]}>{league.description}</Text>}
        {league.youRun && (
          <View style={{ marginTop: 12 }}>
            <Button label="Manage league" kind="secondary" onPress={() => goTo(`${leaguePath(league.slug)}/manage`)} />
          </View>
        )}
      </Card>

      {league.seasons.length === 0 && (
        <Card>
          <Text style={{ color: t.muted }}>No seasons yet.</Text>
        </Card>
      )}
      {league.seasons.map((season) => {
        const mine = (league.yourRegistrations ?? []).filter((r) => r.seasonId === season.id);
        const left = (league.youCanRegister ?? []).filter((p) => !mine.some((r) => r.player.id === p.id));
        const canSignUp = season.registrationOpen && season.divisions.length > 0;
        const eligible = ownTeams.filter((team) => team.yourRole === 'head_coach' && !team.league && !team.archived && team.sport === league.sport);
        return (
          <Card key={season.id} title={season.name}>
            <Text style={{ color: t.text }}>{seasonDates(season)}</Text>
            <Text style={[line, { fontWeight: '600', color: season.registrationOpen ? t.success : t.mutedStrong }]}>
              {registrationLabel(season)}
            </Text>
            {costLabel(season.registrationFee, season.showFree) && (
              <Text style={line}>Registration fee: {costLabel(season.registrationFee, season.showFree)}</Text>
            )}
            {season.divisions.length > 0 && (
              <View style={{ marginTop: 12 }}>
                {season.divisions.map((d) => {
                  const spots = divisionSpotsLabel(league.teamMode, d);
                  return (
                    <View key={d.id} style={row}>
                      <Text style={{ color: t.heading, fontWeight: '700', minWidth: 120 }}>{d.name}</Text>
                      <Text style={{ flex: 1, minWidth: 160, color: t.mutedStrong }}>{divisionRange(season.divisionMethod, season, d)}</Text>
                      {spots && <Text style={{ color: spots.startsWith('Full') ? t.danger : t.success, fontWeight: '600' }}>{spots}</Text>}
                      {d.teams.map((team) => (
                        <View key={team.id} style={{ width: '100%', paddingLeft: 12, marginTop: 2 }}>
                          <Text style={{ color: t.text, fontWeight: '600' }}>{team.name}</Text>
                          {team.coaches.length > 0 && (
                            <Text style={{ color: t.mutedStrong, fontSize: font.sm }}>
                              {team.coaches.length === 1 ? 'Coach' : 'Coaches'}: {team.coaches.map(fullName).join(', ')}
                            </Text>
                          )}
                          {team.players && (
                            <Text style={{ color: t.muted, fontSize: font.sm }}>
                              {team.players.length ? `Players: ${team.players.map(fullName).join(', ')}` : 'No players yet.'}
                            </Text>
                          )}
                        </View>
                      ))}
                    </View>
                  );
                })}
              </View>
            )}

            {mine.length > 0 && (
              <View style={{ marginTop: 16 }}>
                <Text style={{ fontWeight: '700', color: t.heading, marginBottom: 4 }}>Your sign-ups</Text>
                {mine.map((r) => (
                  <View key={r.id} style={row}>
                    <Text style={{ flex: 1, minWidth: 200, color: t.text }}>
                      {r.player.id === user?.id ? 'You' : r.player.firstName} · {season.divisions.find((d) => d.id === r.divisionId)?.name} ·{' '}
                      <Text style={{ fontWeight: '600', color: r.status === 'waitlisted' ? t.warning : t.success }}>{registrationStatus(r)}</Text>
                      {!!season.registrationFee && (
                        <Text style={{ color: r.paid ? t.success : t.warning }}> · {r.paid ? 'Paid' : 'Not paid yet'}</Text>
                      )}
                    </Text>
                    <Button label="Withdraw" kind="secondary" onPress={() => withdraw(r, season)} />
                  </View>
                ))}
              </View>
            )}

            {note?.seasonId === season.id && (
              <View style={{ marginTop: 12 }}>
                <Message text={note.text} kind={note.kind} />
              </View>
            )}
            {canSignUp &&
              (signingUp !== season.id ? (
                <View style={{ flexDirection: 'row', marginTop: 12 }}>
                  <Button
                    label={teamsApply ? 'Apply with your team' : 'Sign up'}
                    onPress={() => {
                      setNote(null);
                      setSigningUp(season.id);
                    }}
                  />
                </View>
              ) : !user ? (
                <View style={{ marginTop: 12 }}>
                  <AuthScreen
                    onSignedIn={onSignedIn}
                    intro={teamsApply ? `Coaches: log in to apply to ${league.name} with your team.` : `Log in or create an account to sign up for ${league.name}.`}
                  />
                </View>
              ) : teamsApply ? (
                <ApplyForm
                  league={league}
                  season={season}
                  teams={eligible}
                  onCancel={() => setSigningUp(null)}
                  onDone={(text) => {
                    setSigningUp(null);
                    setNote({ seasonId: season.id, text, kind: 'success' });
                    load();
                  }}
                />
              ) : (
                <SignUpForm
                  league={league}
                  season={season}
                  people={left}
                  onCancel={() => setSigningUp(null)}
                  onDone={(text) => {
                    setSigningUp(null);
                    setNote({ seasonId: season.id, text, kind: 'success' });
                    load();
                  }}
                />
              ))}
          </Card>
        );
      })}
    </View>
  );
}

// The leagues you're an admin of, at the top of the Teams section. Shows nothing if you don't run any.
export function LeaguesYouRun({ user, goTo }: { user: ApiUser; goTo: (path: string) => void }) {
  const { t } = useTheme();
  // Loaded again, so a league renamed on its manage page shows its new name.
  const [leagues, setLeagues] = useState(user.leaguesRun ?? []);
  useEffect(() => {
    api.me().then((me) => setLeagues(me.leaguesRun ?? []), () => {});
  }, []);

  if (!leagues.length) return null;
  return (
    <Card title="Leagues you run">
      {leagues.map((l, i) => (
        <View key={l.slug} style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8, paddingVertical: 10, borderTopWidth: i ? 1 : 0, borderTopColor: t.grid }}>
          <Text style={{ flex: 1, minWidth: 180, color: t.heading, fontSize: font.md, fontWeight: '600' }}>{l.name}</Text>
          <Button label="Manage" onPress={() => goTo(`${leaguePath(l.slug)}/manage`)} />
          <Button label="League page" kind="secondary" onPress={() => goTo(leaguePath(l.slug))} />
        </View>
      ))}
    </Card>
  );
}
