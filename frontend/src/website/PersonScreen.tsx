// Someone's own page: /player/<username> or /coach/<username>. Anyone can see it, with photos and videos they're
// tagged in as that role. On a coach's page, a parent can ask the coach to coach their child; the coach answers on
// their Notifications page.
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, Text, View } from 'react-native';

import { SPORTS, type Sport } from '../sports';
import { useTheme } from '../theme';
import { agesLabel, api, ApiError, eventPath, fullName, sportsLabel, yourLinkText, type ApiUser, type PageRole, type ProfilePage } from './api';
import { AuthScreen } from './AuthScreen';
import { longDate, StatusBadge, timeLabel } from './CoachScheduleScreen';
import { MediaView } from './PhotosScreen';
import { zoneNote } from './timezones';
import { Button, Card, confirm, Message } from './ui';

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
  const [friendBusy, setFriendBusy] = useState(false);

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

  const askFriend = async () => {
    setFriendBusy(true);
    setError(null);
    setNote(null);
    try {
      const sent = await api.requestFriend({ userId: person.id });
      setNote(sent.fromApproved ? `Friend request sent to ${person.firstName || name}.` : 'Your parent will be asked to approve it first.');
      load();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setFriendBusy(false);
    }
  };

  const ask = (child: Child) =>
    run(child, () => api.requestCoach(person.id, child.id), `We asked ${coachName} to coach ${child.name}. You'll get a notification when they answer.`);

  const cancel = async (child: Child) => {
    if (!(await confirm(`Take back your request for ${coachName} to coach ${child.name}?`, 'Take it back'))) return;
    run(child, () => api.cancelCoachRequest(child.requestId!), 'Request taken back.');
  };

  const line = { color: t.mutedStrong, marginTop: 4, lineHeight: 20 };
  const row = { flexDirection: 'row' as const, flexWrap: 'wrap' as const, alignItems: 'center' as const, gap: 8, paddingVertical: 10, borderTopWidth: 1, borderTopColor: t.grid };

  return (
    <View style={{ maxWidth: 560, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Card>
        <Text style={{ fontSize: 24, fontWeight: '800', color: t.heading }}>{name}</Text>
        <Text style={line}>
          {role === 'coach' ? (person.juniorCoach ? 'Junior Coach' : 'Coach') : 'Player'} · @{person.username}
        </Text>
        {/* Only worth saying for someone who plays more than one. */}
        {(person.sports?.length ?? 0) > 1 && (
          <Text style={line}>
            {role === 'coach' ? 'Coaches' : 'Plays'} {sportsLabel(person.sports)}
          </Text>
        )}
        {isMe && <Text style={[line, { color: t.muted }]}>This is your page. Share its address so people can find you.</Text>}
        {page.yourLink && <Text style={[line, { color: t.text, fontWeight: '600' }]}>{yourLinkText(page.yourLink)}</Text>}
        {user && !isMe && (
          <View style={{ marginTop: 12 }}>
            {page.friendship?.status === 'accepted' ? (
              <Text style={{ color: '#2b8a3e', fontWeight: '700' }}>Friends</Text>
            ) : page.friendship ? (
              <Text style={{ color: t.muted }}>{page.friendship.sentByYou ? 'Friend request sent' : 'They asked to be friends. Answer it on your Notifications page.'}</Text>
            ) : (
              <Button label="Add friend" kind="secondary" onPress={askFriend} busy={friendBusy} />
            )}
          </View>
        )}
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
                        {longDate(e.date)}, {timeLabel(e.start)} – {timeLabel(e.end)}
                        {zoneNote(e.timezone)}
                      </Text>
                      <Text style={line}>
                        {e.locationName}
                        {ages ? ` · ${ages}` : ''}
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
        </>
      )}

      {/* A section for each of their sports, or just one when they have one sport. */}
      {((person.sports?.length ?? 0) > 1 ? person.sports! : [null]).map((sport: Sport | null) => {
        const photos = sport ? page.photos.filter((m) => m.sport === sport) : page.photos;
        const name = sport ? SPORTS[sport].name.toLowerCase() : null;
        return (
          <Card key={sport ?? 'all'} title={sport ? `${SPORTS[sport].name} photos` : 'Photos'}>
            {photos.length === 0 && (
              <Text style={{ color: t.muted }}>
                {isMe
                  ? `Photos you're tagged in as a ${role}${name ? ` in ${name}` : ''} show here once you accept the tag.`
                  : `No ${name ? `${name} ` : ''}photos yet.`}
              </Text>
            )}
            <View style={{ gap: 16 }}>
              {photos.map((m) => (
                <View key={m.id} style={{ gap: 6 }}>
                  <MediaView media={m} />
                  {!!m.caption && <Text style={{ color: t.text }}>{m.caption}</Text>}
                  <Text style={{ color: t.muted, fontSize: 13 }}>From {fullName(m.uploadedBy)}</Text>
                </View>
              ))}
            </View>
          </Card>
        );
      })}
    </View>
  );
}
