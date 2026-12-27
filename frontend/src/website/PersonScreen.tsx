// Someone's own page: /player/<username> or /coach/<username>. Anyone can see it, with photos and videos they're
// tagged in as that role, and on a coach's page, the public teams they've coached. People logged in also see the
// teams they were on with them: coaching together, playing together, or this coach coaching their children. On a coach's page, a parent can ask the coach to coach their child; the coach answers on
// their Notifications page. A coach adds photos and videos to their own page from it. People logged in also see a
// coach's email and phone number, if the coach chose to show them on their Account page.
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Image, Pressable, Text, View } from 'react-native';
import * as ImagePicker from 'expo-image-picker';

import { SPORTS, type Sport } from '../sports';
import { useTheme } from '../theme';
import {
  agesLabel,
  api,
  priceLabel,
  ApiError,
  eventPath,
  fullName,
  sportsLabel,
  teamPath,
  teamRoleLabel,
  yourLinkText,
  type ApiUser,
  type HistoryTeam,
  type PageRole,
  type ProfilePage,
  type TeamRole,
} from './api';
import { AuthScreen } from './AuthScreen';
import { longDate, StatusBadge, timeRange } from './CoachScheduleScreen';
import { MediaView } from './PhotosScreen';
import { Avatar } from './ProfilePhoto';
import { zoneNote } from './timezones';
import { Button, Card, Choice, confirm, Field, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

type Child = NonNullable<ProfilePage['children']>[number];

export function PersonScreen({
  role,
  username,
  user,
  onSignedIn,
  goTo,
  onOpenAccount,
}: {
  role: PageRole;
  username: string;
  user: ApiUser | null;
  onSignedIn: (user: ApiUser) => void;
  // Opens another page of the website, like an event's.
  goTo: (path: string) => void;
  onOpenAccount: () => void;
}) {
  const { t } = useTheme();
  const [page, setPage] = useState<ProfilePage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | null>(null);

  const load = useCallback(() => {
    api.profilePage(role, username).then(setPage, (e) => setError(errorText(e)));
  }, [role, username]);

  // Again after logging in, to get your children.
  useEffect(load, [load, user?.id]);

  if (!page) {
    return (
      <View style={{ maxWidth: 560, width: '100%', alignSelf: 'center' }}>
        <Card title={role === 'coach' ? 'Coach' : 'Player'}>{error ? <Message text={error} /> : <ActivityIndicator />}</Card>
      </View>
    );
  }

  const person = page.user;
  const name = fullName(person);
  const coachName = person.firstName || name;
  const isMe = user?.id === person.id;

  const run = async (child: Child, action: () => Promise<unknown>, done: string) => {
    setBusy(child.id);
    setError(null);
    setNote(null);
    try {
      await action();
      setNote(done);
      load();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  };

  const ask = (child: Child) =>
    run(child, () => api.requestCoach(person.id, child.id), `We asked ${coachName} to coach ${child.name}. You'll get a notification when they answer.`);

  const cancel = async (child: Child) => {
    if (!(await confirm(`Take back your request for ${coachName} to coach ${child.name}?`, 'Take it back'))) return;
    run(child, () => api.cancelCoachRequest(child.requestId!), 'Request taken back.');
  };

  const remove = async (id: number, kind: string) => {
    if (!(await confirm(`Delete this ${kind}? It comes off your page.`, 'Delete'))) return;
    setError(null);
    setNote(null);
    try {
      await api.deleteMedia(id);
      setNote('Deleted.');
      load();
    } catch (e) {
      setError(errorText(e));
    }
  };

  const line = { color: t.mutedStrong, marginTop: 4, lineHeight: 20 };
  const row = { flexDirection: 'row' as const, flexWrap: 'wrap' as const, alignItems: 'center' as const, gap: 8, paddingVertical: 10, borderTopWidth: 1, borderTopColor: t.grid };

  return (
    <View style={{ maxWidth: 560, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Card>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 16 }}>
          <Avatar user={person} photo={page.photo} size={72} />
          <View style={{ flex: 1 }}>
            <Text style={{ fontSize: 24, fontWeight: '800', color: t.heading }}>{name}</Text>
            <Text style={line}>
              {role === 'coach' ? (person.juniorCoach ? 'Junior Coach' : 'Coach') : 'Player'} · @{person.username}
            </Text>
          </View>
        </View>
        {/* Only worth saying for someone who plays more than one. */}
        {(person.sports?.length ?? 0) > 1 && (
          <Text style={line}>
            {role === 'coach' ? 'Coaches' : 'Plays'} {sportsLabel(person.sports)}
          </Text>
        )}
        {(page.email || page.phone) && (
          <Text selectable style={[line, { color: t.text }]}>
            {[page.email, page.phone].filter(Boolean).join(' · ')}
          </Text>
        )}
        {isMe && <Text style={[line, { color: t.muted }]}>This is your page. Share its address so people can find you.</Text>}
        {isMe && role === 'coach' && (
          <Text style={[line, { color: t.muted }]}>
            You can show your email and phone number here, to people who are logged in, from your Account page.
          </Text>
        )}
        {page.yourLink && <Text style={[line, { color: t.text, fontWeight: '600' }]}>{yourLinkText(page.yourLink)}</Text>}
        <View style={{ marginTop: 12 }}>
          <Message text={error} />
          {note && <Message kind="success" text={note} />}
        </View>
        {page.canSeeStats && !isMe && person.type !== 'youth' && (
          <View style={{ marginTop: 12 }}>
            <Button label="See their stats" kind="secondary" onPress={onOpenAccount} />
          </View>
        )}
      </Card>

      {!!page.sharedTeams?.length && (
        <Card title={`You and ${coachName}`}>
          {page.sharedTeams.map((team) => (
            <TeamRow key={team.id} team={team} goTo={goTo}>
              {[
                `${coachName}: ${team.roles.map(roleLabel).join(', ')}`,
                ...team.you.map((y) => `${y.name ?? 'You'}: ${roleLabel(y.role)}`),
              ].join(' · ')}
            </TeamRow>
          ))}
        </Card>
      )}

      {role === 'coach' && (
        <>
          {!isMe &&
            (!user ? (
              <AuthScreen onSignedIn={onSignedIn} intro={`Parents: log in or create an account to ask ${coachName} to coach your child.`} />
            ) : page.children ? (
              <Card title={`Ask ${coachName} to coach your child`}>
                {page.children.length === 0 && (
                  <Text style={{ color: t.mutedStrong, lineHeight: 20 }}>Add your child on your Account page first, then come back here.</Text>
                )}
                {page.children.map((child) => (
                  <View key={child.id} style={row}>
                    <Text style={{ flex: 1, minWidth: 160, color: t.text, fontSize: 16 }}>{child.name}</Text>
                    {child.coached ? (
                      <Text style={{ color: '#2b8a3e', fontWeight: '700' }}>Coached by {coachName}</Text>
                    ) : child.requestId ? (
                      <>
                        <Text style={{ color: t.muted }}>Waiting for {coachName}</Text>
                        <Button label="Take back" kind="secondary" onPress={() => cancel(child)} busy={busy === child.id} />
                      </>
                    ) : (
                      <Button label="Ask to coach" onPress={() => ask(child)} busy={busy === child.id} />
                    )}
                  </View>
                ))}
              </Card>
            ) : null)}

          <Card title="Upcoming events">
            {page.events?.length ? (
              page.events.map((e) => {
                const ages = agesLabel(e);
                return (
                  <Pressable key={e.id} onPress={() => goTo(eventPath(e))} accessibilityRole="link" style={row}>
                    <View style={{ flex: 1, minWidth: 200 }}>
                      <Text style={{ color: t.accent, fontWeight: '700', fontSize: 16 }}>{e.title}</Text>
                      <Text style={line}>
                        {longDate(e.date)}, {timeRange(e.date, e.start, e.end)}
                        {zoneNote(e.timezone)}
                      </Text>
                      <Text style={line}>
                        {e.locationName}
                        {ages ? ` · ${ages}` : ''}
                        {priceLabel(e) ? ` · ${priceLabel(e)}` : ''}
                      </Text>
                    </View>
                    <StatusBadge event={e} />
                  </Pressable>
                );
              })
            ) : (
              <Text style={{ color: t.muted }}>No upcoming events.</Text>
            )}
          </Card>

          {(isMe || !!page.coachedTeams?.length) && (
            <Card title="Teams coached">
              {page.coachedTeams?.length ? (
                page.coachedTeams.map((team) => (
                  <TeamRow key={team.id} team={team} goTo={goTo}>
                    {team.roles.map(roleLabel).join(', ')}
                  </TeamRow>
                ))
              ) : (
                <Text style={{ color: t.muted }}>Teams you coach show here once they have a public page, which their settings turn on.</Text>
              )}
            </Card>
          )}
        </>
      )}

      {isMe && role === 'coach' && <AddCoachPhoto coach={person} onAdded={load} />}

      {/* A section for each of their sports, or just one when they have one sport. */}
      {((person.sports?.length ?? 0) > 1 ? person.sports! : [null]).map((sport: Sport | null) => {
        const photos = sport ? page.photos.filter((m) => m.sport === sport) : page.photos;
        const name = sport ? SPORTS[sport].name.toLowerCase() : null;
        return (
          <Card key={sport ?? 'all'} title={sport ? `${SPORTS[sport].name} photos` : 'Photos'}>
            {photos.length === 0 && (
              <Text style={{ color: t.muted }}>
                {isMe
                  ? role === 'coach'
                    ? `Photos you add${name ? ` of ${name}` : ''}, and ones you're tagged in as a coach once you accept the tag, show here.`
                    : `Photos you're tagged in as a ${role}${name ? ` in ${name}` : ''} show here once you accept the tag.`
                  : `No ${name ? `${name} ` : ''}photos yet.`}
              </Text>
            )}
            <View style={{ gap: 16 }}>
              {photos.map((m) => (
                <View key={m.id} style={{ gap: 6 }}>
                  <MediaView media={m} />
                  {!!m.caption && <Text style={{ color: t.text }}>{m.caption}</Text>}
                  <Text style={{ color: t.muted, fontSize: 13 }}>From {fullName(m.uploadedBy)}</Text>
                  {isMe && m.uploadedBy.id === person.id && (
                    <View style={{ flexDirection: 'row' }}>
                      <Button label="Delete" kind="secondary" onPress={() => remove(m.id, m.kind)} />
                    </View>
                  )}
                </View>
              ))}
            </View>
          </Card>
        );
      })}
    </View>
  );
}

const roleLabel = (role: TeamRole | 'player') => (role === 'player' ? 'Player' : teamRoleLabel(role));

// When someone was on a team: its season, or else the years, like 2025–2026 or Since 2026.
function whenLabel(team: HistoryTeam) {
  if (team.season) return team.season;
  const from = team.from.slice(0, 4);
  const to = team.to?.slice(0, 4);
  if (!to) return `Since ${from}`;
  return from === to ? from : `${from}–${to}`;
}

// A team in someone's history, opening its page when you can see it, with who was on it below.
function TeamRow({ team, goTo, children }: { team: HistoryTeam; goTo: (path: string) => void; children: string }) {
  const { t } = useTheme();
  const where = [whenLabel(team), team.division, team.league?.name].filter(Boolean).join(' · ');
  const body = (
    <>
      <Text style={{ color: team.canOpen ? t.accent : t.text, fontWeight: '700', fontSize: 16 }}>{team.name}</Text>
      <Text style={{ color: t.mutedStrong, marginTop: 4, lineHeight: 20 }}>{where}</Text>
      <Text style={{ color: t.mutedStrong, marginTop: 4, lineHeight: 20 }}>{children}</Text>
    </>
  );
  const style = { paddingVertical: 10, borderTopWidth: 1, borderTopColor: t.grid };
  return team.canOpen ? (
    <Pressable onPress={() => goTo(teamPath(team.id))} accessibilityRole="link" style={style}>
      {body}
    </Pressable>
  ) : (
    <View style={style}>{body}</View>
  );
}

// On a coach's own page: adds a photo or video to it. It's uploaded with the coach tagged as a coach, which they
// accept by adding it, so it shows on their page right away.
function AddCoachPhoto({ coach, onAdded }: { coach: ApiUser; onAdded: () => void }) {
  const { t } = useTheme();
  const sports = coach.sports?.length ? coach.sports : (['basketball'] as Sport[]);
  const [picked, setPicked] = useState<ImagePicker.ImagePickerAsset | null>(null);
  const [caption, setCaption] = useState('');
  const [sport, setSport] = useState<Sport>(sports[0]);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ text: string; kind: 'error' | 'success' } | null>(null);

  const choose = async () => {
    setNote(null);
    const result = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images', 'videos'], quality: 1 });
    if (!result.canceled) setPicked(result.assets[0]);
  };

  const upload = async () => {
    if (!picked) return;
    const form = new FormData();
    // In a browser the picker gives a File; on a phone, a file address the upload reads from.
    if (picked.file) form.append('file', picked.file);
    else form.append('file', { uri: picked.uri, name: picked.fileName ?? 'upload', type: picked.mimeType ?? 'application/octet-stream' } as unknown as Blob);
    form.append('caption', caption);
    form.append('sport', sport);
    form.append('tags', `${coach.id}:coach`);
    setBusy(true);
    setNote(null);
    try {
      await api.uploadMedia(form);
      setPicked(null);
      setCaption('');
      setNote({ text: 'Added to your page.', kind: 'success' });
      onAdded();
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title="Add photos to your page">
      {note && <Message text={note.text} kind={note.kind} />}
      {picked ? (
        <View>
          {picked.type === 'video' ? (
            <Text style={{ color: t.mutedStrong, marginBottom: 8 }}>Video chosen: {picked.fileName ?? 'video'}</Text>
          ) : (
            <Image source={{ uri: picked.uri }} resizeMode="contain" style={{ width: '100%', height: 220, borderRadius: 8, backgroundColor: t.chip, marginBottom: 8 }} />
          )}
          <Field label="Caption (optional)" value={caption} onChangeText={setCaption} maxLength={500} placeholder="Summer camp, week one" />
          {sports.length > 1 && (
            <>
              <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 4 }}>Sport</Text>
              <Choice options={sports.map((key) => ({ key, label: SPORTS[key].name }))} value={sport} onChange={setSport} />
            </>
          )}
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
            <Button label="Add to your page" onPress={upload} busy={busy} />
            <Button label="Choose another" kind="secondary" onPress={choose} />
            <Button label="Cancel" kind="secondary" onPress={() => setPicked(null)} />
          </View>
        </View>
      ) : (
        <View style={{ gap: 6 }}>
          <Text style={{ color: t.mutedStrong, lineHeight: 20 }}>Anyone who visits your page sees them. Photos can be up to 15 MB and videos up to 100 MB.</Text>
          <View style={{ flexDirection: 'row' }}>
            <Button label="Add a photo or video" onPress={choose} />
          </View>
        </View>
      )}
    </Card>
  );
}
