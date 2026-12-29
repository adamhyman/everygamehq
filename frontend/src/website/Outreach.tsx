// Messages and event invites from coaches and organizations to the families of players they coached in the last
// year (backend/outreach): writing one, seeing who it goes to and what was sent, the page an email's stop link opens,
// and the coaches and organizations someone stopped.
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, Text, View } from 'react-native';

import { formatDate } from '../dates';
import { useTheme } from '../theme';
import { api, ApiError, fullName, type Audience, type BlockedSender, type CoachMessage, type OrganizationRef, type StopInfo } from './api';
import { Button, Card, Field, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

// Who it goes to: how many people, and a list by player that opens.
function Recipients({ audience, invite }: { audience: Audience | null; invite: boolean }) {
  const { t } = useTheme();
  const [open, setOpen] = useState(false);
  if (!audience) return <ActivityIndicator style={{ alignSelf: 'flex-start', marginBottom: 10 }} />;
  const { players, recipients } = audience;
  if (players.length === 0) {
    return (
      <Text style={{ color: t.muted, lineHeight: 20, marginBottom: 10 }}>
        {invite
          ? "Nobody to invite: the players you've coached in the last year are signed up already, or there are none yet."
          : "Nobody yet. Messages go to the families of players you've coached in the last year, on a team or at an event."}
      </Text>
    );
  }
  return (
    <View style={{ marginBottom: 12 }}>
      <Text style={{ color: t.mutedStrong, lineHeight: 20 }}>
        Goes to {recipients} {recipients === 1 ? 'person' : 'people'}: the parents and guardians of {players.length}{' '}
        {players.length === 1 ? 'player' : 'players'} you've coached in the last year, or the players themselves if they're
        adults.{' '}
        <Text accessibilityRole="button" style={{ color: t.accent }} onPress={() => setOpen((v) => !v)}>
          {open ? 'Hide who' : 'See who'}
        </Text>
      </Text>
      {open &&
        players.map(({ player, to }) => (
          <Text key={player.id} style={{ color: t.text, lineHeight: 22, marginTop: 4 }}>
            {fullName(player)}
            <Text style={{ color: t.muted }}>
              {' · '}
              {to.length ? `to ${to.join(', ')}` : invite ? 'already invited, or no one to send it to' : 'no one to send it to'}
            </Text>
          </Text>
        ))}
    </View>
  );
}

// Writing a message to the families of players coached in the last year, or with event, an invite to it. With
// organization, it's from the organization, to its players.
export function WriteMessage({
  organization,
  event,
  onSent,
  onCancel,
}: {
  organization?: OrganizationRef;
  event?: { id: number; title: string };
  onSent: (message: CoachMessage) => void;
  onCancel?: () => void;
}) {
  const [audience, setAudience] = useState<Audience | null>(null);
  const [subject, setSubject] = useState('');
  const [text, setText] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.audience(event ? { eventId: event.id } : { organizationId: organization?.id }).then(setAudience, (e) => setError(errorText(e)));
  }, [event?.id, organization?.id]);

  const send = async () => {
    setError(null);
    setBusy(true);
    try {
      onSent(
        await api.sendMessage(event ? { eventId: event.id, text } : { ...(organization && { organizationId: organization.id }), subject, text }),
      );
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <View>
      <Message text={error} />
      <Recipients audience={audience} invite={!!event} />
      {!event && <Field label="Subject" value={subject} onChangeText={setSubject} maxLength={120} placeholder="Summer camp sign-ups are open" />}
      <Field
        label={event ? 'Note (optional)' : 'Message'}
        value={text}
        onChangeText={setText}
        multiline
        numberOfLines={event ? 3 : 6}
        maxLength={5000}
        hint={event ? `They get a link to ${event.title}'s page, where they sign up.` : undefined}
      />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        <Button
          label={event ? 'Send invites' : 'Send'}
          onPress={send}
          busy={busy}
          disabled={!audience?.recipients || (!event && (!subject.trim() || !text.trim()))}
        />
        {onCancel && <Button label="Cancel" kind="secondary" onPress={onCancel} />}
      </View>
    </View>
  );
}

// The messages and invites sent, newest first.
function SentList({ messages }: { messages: CoachMessage[] }) {
  const { t } = useTheme();
  const [open, setOpen] = useState<number | null>(null);
  if (messages.length === 0) return null;
  return (
    <View style={{ marginTop: 16 }}>
      <Text style={{ fontSize: 16, fontWeight: '700', color: t.heading, marginBottom: 4 }}>Sent</Text>
      {messages.map((m) => (
        <Pressable
          key={m.id}
          onPress={() => setOpen(open === m.id ? null : m.id)}
          accessibilityRole="button"
          style={{ paddingVertical: 8, borderTopWidth: 1, borderTopColor: t.grid }}
        >
          <Text style={{ color: t.text, fontWeight: '600' }}>{m.event ? `Invite to ${m.event.title}` : m.subject}</Text>
          <Text style={{ color: t.muted, marginTop: 2 }}>
            {formatDate(m.createdAt)} · to {m.sentTo} {m.sentTo === 1 ? 'person' : 'people'}
          </Text>
          {open === m.id && !!m.text && <Text style={{ color: t.mutedStrong, marginTop: 6, lineHeight: 20 }}>{m.text}</Text>}
        </Pressable>
      ))}
    </View>
  );
}

// A card for messaging the families of players coached in the last year: a coach's own, or an organization's.
export function MessageFamilies({ organization }: { organization?: OrganizationRef }) {
  const { t } = useTheme();
  const [writing, setWriting] = useState(false);
  const [sent, setSent] = useState<CoachMessage[]>([]);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(() => {
    api.sentMessages(organization?.id).then((res) => setSent(res.messages), () => {});
  }, [organization?.id]);
  useEffect(load, [load]);

  return (
    <Card title="Message families">
      {note && <Message kind="success" text={note} />}
      {writing ? (
        <WriteMessage
          organization={organization}
          onCancel={() => setWriting(false)}
          onSent={(m) => {
            setWriting(false);
            setNote(`Sent to ${m.sentTo} ${m.sentTo === 1 ? 'person' : 'people'}.`);
            load();
          }}
        />
      ) : (
        <>
          <Text style={{ color: t.mutedStrong, lineHeight: 20, marginBottom: 12 }}>
            Send news to the families of players {organization ? `${organization.name} has` : "you've"} coached in the last
            year, on a team or at an event. They can stop your messages at any time.
          </Text>
          <View style={{ flexDirection: 'row' }}>
            <Button
              label="Write a message"
              onPress={() => {
                setNote(null);
                setWriting(true);
              }}
            />
          </View>
        </>
      )}
      <SentList messages={sent} />
    </Card>
  );
}

// /stop-messages?token=, from the link in a message's email. Works without logging in.
export function StopMessagesScreen({ token }: { token: string }) {
  const { t } = useTheme();
  const [info, setInfo] = useState<StopInfo | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.stopInfo(token).then(setInfo, (e) => setError(errorText(e)));
  }, [token]);

  const stop = async () => {
    setBusy(true);
    try {
      setInfo(await api.stopMessages(token));
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <View style={{ maxWidth: 560, width: '100%', alignSelf: 'center' }}>
      <Card title="Stop messages">
        {error ? (
          <Message text={error} />
        ) : !info ? (
          <ActivityIndicator />
        ) : info.stopped ? (
          <Message
            kind="success"
            text={`${info.to ? `${info.to} won't` : "You won't"} get messages or event invites from ${info.name} anymore.`}
          />
        ) : (
          <>
            <Text style={{ color: t.mutedStrong, lineHeight: 20, marginBottom: 12 }}>
              Stop messages and event invites from {info.name}
              {info.to ? <Text style={{ fontWeight: '700', color: t.text }}> to {info.to}</Text> : null}?
              {info.to ? ` If that isn't you, someone forwarded you their email, and this stops their messages, not yours.` : ''}{' '}
              They can be started again from notification settings.
            </Text>
            <View style={{ flexDirection: 'row' }}>
              <Button label={`Stop messages from ${info.name}`} onPress={stop} busy={busy} />
            </View>
          </>
        )}
      </Card>
    </View>
  );
}

// The coaches and organizations you stopped messages from, on your notification settings, to start them again.
export function BlockedSenders() {
  const { t } = useTheme();
  const [blocked, setBlocked] = useState<BlockedSender[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.blockedSenders().then((res) => setBlocked(res.blocked), (e) => setError(errorText(e)));
  }, []);

  const restart = async (b: BlockedSender) => {
    try {
      setBlocked((await api.unblockSender(b.id)).blocked);
    } catch (e) {
      setError(errorText(e));
    }
  };

  if (!error && !blocked?.length) return null;
  return (
    <Card title="Messages you stopped">
      <Message text={error} />
      <Text style={{ color: t.mutedStrong, lineHeight: 20, marginBottom: 8 }}>
        You don't get messages or event invites from these coaches and organizations.
      </Text>
      {blocked?.map((b) => (
        <View key={b.id} style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8, paddingVertical: 6 }}>
          <Text style={{ flex: 1, minWidth: 160, color: t.text, fontSize: 16 }}>{b.name}</Text>
          <Button label="Start again" kind="secondary" onPress={() => restart(b)} />
        </View>
      ))}
    </Card>
  );
}
