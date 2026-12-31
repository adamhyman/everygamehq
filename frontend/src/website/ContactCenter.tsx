// The Contact Center on Account: the coaches and organizations that can send you messages and event invites, and for
// which of your players, who sees your email and phone number, and for each sender, whether they reach you as messages
// in EveryGameHQ, by email, both, or neither (backend/outreach/contacts.py).
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Text, View } from 'react-native';

import { useTheme } from '../theme';
import {
  api,
  ApiError,
  leaguePath,
  organizationPath,
  personPath,
  teamPath,
  type ContactCenter as Contacts,
  type ContactSender,
  type NotificationCategory,
} from './api';
import { useGoTo } from './routes';
import { Card, Checkbox, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

// The notification category messages and event invites are in.
const CATEGORY = 'coach_messages';

// "Kim, Lee, and you".
function listed(names: string[]) {
  if (names.length <= 2) return names.join(' and ');
  return `${names.slice(0, -1).join(', ')}, and ${names[names.length - 1]}`;
}

export function ContactCenter() {
  const { t } = useTheme();
  const goTo = useGoTo();
  const [contacts, setContacts] = useState<Contacts | null>(null);
  const [category, setCategory] = useState<NotificationCategory | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [found, settings] = await Promise.all([api.contactCenter(), api.notificationSettings()]);
      setContacts(found);
      setCategory(settings.categories.find((c) => c.key === CATEGORY) ?? null);
    } catch (e) {
      setError(errorText(e));
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  // Does one change, then shows the page as it is now.
  const act = async (change: () => Promise<unknown>, done?: string) => {
    if (busy) return;
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      await change();
      await load();
      if (done) setNote(done);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const saveEmail = (email: boolean) =>
    act(async () => {
      const settings = await api.saveNotificationSettings({ notifications: { email: { [CATEGORY]: email } } });
      setCategory(settings.categories.find((c) => c.key === CATEGORY) ?? null);
    }, 'Saved.');

  if (!contacts) return error ? <Message text={error} /> : <ActivityIndicator />;

  const body = { color: t.mutedStrong, lineHeight: 20 };
  const link = { color: t.accent, fontSize: 16, fontWeight: '700' as const };
  const names = new Map(contacts.players.map((p) => [p.id, p.you ? 'you' : p.firstName]));
  const who = (ids: number[]) => listed(ids.map((id) => names.get(id) ?? 'a player'));

  // Stops, or starts again, one sender's messages in EveryGameHQ or emails.
  const toggle = (s: ContactSender, way: 'messages' | 'emails') => {
    const stop = !s.stopped?.[way];
    const what = way === 'messages' ? 'messages in EveryGameHQ' : 'emails';
    act(
      () =>
        api.blockSender({
          ...(s.organization ? { organizationId: s.organization.id } : { coachId: s.coach!.id }),
          ...(way === 'messages' ? { stopMessages: stop } : { stopEmails: stop }),
        }),
      stop ? `You won't get ${what} from ${s.name} anymore.` : `You'll get ${what} from ${s.name} again.`,
    );
  };

  const pageOf = (s: ContactSender) =>
    s.organization
      ? organizationPath(s.organization)
      : s.coach?.hasPage && s.coach.username
        ? personPath('coach', s.coach.username)
        : null;

  return (
    <View style={{ gap: 16 }}>
      <Text style={body}>
        Coaches and organizations whose teams or events you or your children were part of in the last year can send you
        messages and invites to their events, as a message in EveryGameHQ or by email. They see who they're sending to by
        name, but not your email address or phone number. Choose how each of them can reach you below.
      </Text>
      <Message text={error} />
      <Message text={note} kind="success" />

      {category && (
        <Card title="Emails from all of them">
          <Text style={[body, { marginBottom: 8 }]}>
            Clear this to stop emails from every coach and organization at once. It's the same as Messages from coaches on
            the Notifications tab. Messages in EveryGameHQ come to Messages, and you're told about them as you chose for
            Messages there. They're never texted.
          </Text>
          <Checkbox checked={category.email} label="Emails" onPress={() => saveEmail(!category.email)} />
        </Card>
      )}

      <Card title="Coaches and organizations">
        {contacts.senders.length === 0 && (
          <Text style={body}>
            Nobody yet. Coaches and organizations show here once you or your children are on one of their teams or go to one of
            their events.
          </Text>
        )}
        {contacts.senders.map((s, i) => {
          const page = pageOf(s);
          const choosing = s.players.length > 0 || !!s.stopped;
          return (
            <View
              key={s.organization ? `o${s.organization.id}` : `c${s.coach?.id}`}
              style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, alignItems: 'center', paddingVertical: 12, borderTopWidth: i ? 1 : 0, borderTopColor: t.grid }}
            >
              <View style={{ flex: 1, minWidth: 220, gap: 2 }}>
                {page ? (
                  <Text accessibilityRole="link" style={link} onPress={() => goTo(page)}>
                    {s.name}
                  </Text>
                ) : (
                  <Text style={{ color: t.text, fontSize: 16, fontWeight: '700' }}>{s.name}</Text>
                )}
                {s.organization && <Text style={{ color: t.muted, fontSize: 13 }}>Organization, sent by its admins</Text>}
                {s.players.length > 0 && (
                  <Text style={body}>Can send messages and event invites: coached {who(s.players)} in the last year.</Text>
                )}
                {s.teams.length > 0 && (
                  <Text style={body}>
                    Sees your email and phone number on the roster of{' '}
                    {s.teams.map((team, j) => (
                      <Text key={team.id}>
                        {j > 0 && (j === s.teams.length - 1 ? ' and ' : ', ')}
                        <Text style={{ color: t.accent }} onPress={() => goTo(teamPath(team.id))}>
                          {team.name}
                        </Text>
                      </Text>
                    ))}
                    , while they coach or run it.
                  </Text>
                )}
                {choosing && (
                  <View style={{ marginTop: 4 }}>
                    <Checkbox checked={!s.stopped?.messages} label="Messages in EveryGameHQ" onPress={() => !busy && toggle(s, 'messages')} />
                    <Checkbox
                      checked={!s.stopped?.emails}
                      label="Emails"
                      detail={category && !category.email ? 'off for all coaches and organizations above' : undefined}
                      onPress={() => !busy && toggle(s, 'emails')}
                    />
                  </View>
                )}
              </View>
            </View>
          );
        })}
      </Card>

      {contacts.leagues.length > 0 && (
        <Card title="Leagues">
          <Text style={[body, { marginBottom: 8 }]}>
            A league's admins see your email and phone number for players on its teams and ones you signed up, so they can reach
            you about the league.
          </Text>
          {contacts.leagues.map((l) => (
            <View key={l.slug} style={{ paddingVertical: 6 }}>
              <Text accessibilityRole="link" style={link} onPress={() => goTo(leaguePath(l.slug))}>
                {l.name}
              </Text>
              <Text style={body}>For {who(l.players)}.</Text>
            </View>
          ))}
        </Card>
      )}
    </View>
  );
}
