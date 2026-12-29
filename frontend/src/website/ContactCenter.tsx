// The Contact Center on Account: the coaches and organizations that can send you messages and event invites, and for
// which of your players, how those reach you, who sees your email and phone number, and stopping or restarting each
// sender (backend/outreach/contacts.py).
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
  type EmailChoice,
  type NotificationCategory,
} from './api';
import { useGoTo } from './routes';
import { Button, Card, Checkbox, Choice, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

// The notification category messages and event invites are in.
const CATEGORY = 'coach_messages';

const EMAIL_CHOICES: { key: EmailChoice; label: string }[] = [
  { key: 'now', label: 'Email right away' },
  { key: 'digest', label: 'Daily summary' },
  { key: 'off', label: 'No emails' },
];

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

  const saveChannel = (changes: { email?: EmailChoice; push?: boolean }) =>
    act(async () => {
      const settings = await api.saveNotificationSettings({
        notifications: {
          ...(changes.email && { email: { [CATEGORY]: changes.email } }),
          ...(changes.push !== undefined && { push: { [CATEGORY]: changes.push } }),
        },
      });
      setCategory(settings.categories.find((c) => c.key === CATEGORY) ?? null);
    }, 'Saved.');

  if (!contacts) return error ? <Message text={error} /> : <ActivityIndicator />;

  const body = { color: t.mutedStrong, lineHeight: 20 };
  const link = { color: t.accent, fontSize: 16, fontWeight: '700' as const };
  const names = new Map(contacts.players.map((p) => [p.id, p.you ? 'you' : p.firstName]));
  const who = (ids: number[]) => listed(ids.map((id) => names.get(id) ?? 'a player'));

  const stop = (s: ContactSender) =>
    act(
      () => api.blockSender(s.organization ? { organizationId: s.organization.id } : { coachId: s.coach!.id }),
      `You won't get messages or event invites from ${s.name} anymore.`,
    );
  const restart = (s: ContactSender) =>
    act(() => api.unblockSender(s.stoppedId!), `You'll get messages and event invites from ${s.name} again.`);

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
        messages and invites to their events. They see who they're sending to by name, but not your email address or
        phone number. Stop any of them here, or with the link in one of their emails.
      </Text>
      <Message text={error} />
      <Message text={note} kind="success" />

      {category && (
        <Card title="How they reach you">
          <Text style={[body, { marginBottom: 8 }]}>
            Messages and invites always show on your Notifications page. They're never texted. Choose whether they're emailed
            too, and sent to your phone. These are the same as Messages from coaches on the Notifications tab.
          </Text>
          <Choice options={EMAIL_CHOICES} value={category.email} onChange={(email) => email !== category.email && saveChannel({ email })} />
          <Checkbox checked={category.push} label="On my phone" detail="with the EveryGameHQ app" onPress={() => saveChannel({ push: !category.push })} />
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
          const canStop = s.players.length > 0 && !s.stoppedId;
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
                {s.stoppedId ? (
                  <Text style={body}>Messages and event invites stopped.</Text>
                ) : s.players.length > 0 ? (
                  <Text style={body}>Can send messages and event invites: coached {who(s.players)} in the last year.</Text>
                ) : null}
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
              </View>
              {canStop && <Button label="Stop messages" kind="secondary" busy={busy} onPress={() => stop(s)} />}
              {!!s.stoppedId && <Button label="Start again" kind="secondary" busy={busy} onPress={() => restart(s)} />}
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
