// Polls in team chats: whoever runs the team asks a question with answers to choose one from, and each player on the
// team gets one answer, given by them or, for a youth, by any of their parents and guardians. Everyone sees who
// answered what.
import { useState } from 'react';
import { Pressable, Text, View } from 'react-native';

import { startOfDay } from '../dates';
import { font, radius, useTheme } from '../theme';
import { api, ApiError, fullName, type ApiUser, type ChatMessage, type ChatPoll } from './api';
import { Button, Card, Choice, DayField, Dropdown, Field, Message } from './ui';

const MAX_OPTIONS = 10;
const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

// The closing times offered, on the hour from 6 AM to 11 PM, in minutes after midnight.
const CLOSING_TIMES = Array.from({ length: 18 }, (_, i) => (6 + i) * 60).map((minutes) => ({
  key: String(minutes),
  label: new Date(2000, 0, 1, 0, minutes).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' }),
}));

const closingText = (ms: number) =>
  new Date(ms).toLocaleString(undefined, { weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });

// Asking the team a question, in its chat.
export function PollForm({
  conversationId,
  onAsked,
  onCancel,
}: {
  conversationId: number;
  onAsked: (message: ChatMessage) => void;
  onCancel: () => void;
}) {
  const { t } = useTheme();
  const [question, setQuestion] = useState('');
  const [options, setOptions] = useState(['', '']);
  const [closes, setCloses] = useState<'never' | 'at'>('never');
  const [day, setDay] = useState(() => startOfDay(Date.now() + 24 * 60 * 60 * 1000));
  const [time, setTime] = useState('1260');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const ask = async () => {
    setBusy(true);
    setError(null);
    try {
      const closesAt = closes === 'at' ? day + Number(time) * 60 * 1000 : null;
      onAsked(await api.askPoll(conversationId, { question, options, closesAt }));
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  };

  return (
    <Card title="New poll">
      <Field label="Question" value={question} onChangeText={setQuestion} maxLength={200} placeholder="Like: Can your player make Saturday's game?" />
      <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 4 }}>Answers to choose from</Text>
      {options.map((option, i) => (
        <View key={i} style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
          <View style={{ flex: 1 }}>
            <Field
              label={`Answer ${i + 1}`}
              value={option}
              onChangeText={(text) => setOptions(options.map((o, j) => (j === i ? text : o)))}
              maxLength={100}
            />
          </View>
          {options.length > 2 && (
            <Pressable
              onPress={() => setOptions(options.filter((_, j) => j !== i))}
              accessibilityRole="button"
              accessibilityLabel={`Remove answer ${i + 1}`}
              hitSlop={8}
            >
              <Text style={{ color: t.muted, fontSize: font.lg }}>✕</Text>
            </Pressable>
          )}
        </View>
      ))}
      {options.length < MAX_OPTIONS && (
        <View style={{ marginBottom: 12 }}>
          <Button label="Add an answer" kind="secondary" onPress={() => setOptions([...options, ''])} />
        </View>
      )}
      <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 4 }}>Closes</Text>
      <Choice
        options={[
          { key: 'never' as const, label: 'When I close it' },
          { key: 'at' as const, label: 'At a time' },
        ]}
        value={closes}
        onChange={setCloses}
      />
      {closes === 'at' && (
        <View style={{ gap: 8, marginBottom: 12 }}>
          <DayField day={day} onChange={setDay} />
          <Dropdown label="Time" options={CLOSING_TIMES} value={time} onChange={setTime} />
        </View>
      )}
      <Message text={error} />
      <View style={{ flexDirection: 'row', gap: 8 }}>
        <Button label="Ask the team" onPress={ask} busy={busy} disabled={!question.trim() || options.filter((o) => o.trim()).length < 2} />
        <Button label="Cancel" kind="secondary" onPress={onCancel} />
      </View>
    </Card>
  );
}

// A player's name, and who answered for them when it wasn't them: "Kim Kay (Dan Kay)".
const voteName = (v: ChatPoll['options'][number]['votes'][number]) =>
  v.votedBy ? `${fullName(v.player)} (${fullName(v.votedBy)})` : fullName(v.player);

// A poll in a chat: what each player answered, and for the players you answer for, a way to answer.
export function PollCard({ message, user, onChanged }: { message: ChatMessage; user: ApiUser; onChanged: (message: ChatMessage) => void }) {
  const { t } = useTheme();
  const poll = message.poll!;
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const total = poll.options.reduce((sum, o) => sum + o.votes.length, 0);

  const run = async (key: string, action: () => Promise<ChatMessage>) => {
    setBusy(key);
    setError(null);
    try {
      onChanged(await action());
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  };

  return (
    <View style={{ width: '100%', maxWidth: 480, backgroundColor: t.background, borderRadius: radius.lg, borderWidth: 1, borderColor: t.border, padding: 14, gap: 10 }}>
      <View style={{ gap: 2 }}>
        <Text style={{ color: t.muted, fontSize: font.xs, fontWeight: '700' }}>POLL</Text>
        <Text selectable style={{ color: t.heading, fontSize: font.md, fontWeight: '700' }}>
          {message.text}
        </Text>
        <Text style={{ color: t.mutedStrong, fontSize: font.sm }}>
          {poll.closed ? 'Closed' : poll.closesAt ? `Closes ${closingText(poll.closesAt)}` : 'Open'} · {total} {total === 1 ? 'answer' : 'answers'}
        </Text>
      </View>
      {poll.options.map((o) => (
        <View key={o.id} style={{ gap: 2 }}>
          <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: 8 }}>
            <Text style={{ color: t.text, fontWeight: '600', flexShrink: 1 }}>{o.text}</Text>
            <Text style={{ color: t.mutedStrong }}>{o.votes.length}</Text>
          </View>
          <View style={{ height: 6, borderRadius: 3, backgroundColor: t.chip, overflow: 'hidden' }}>
            <View style={{ height: 6, width: `${total ? (o.votes.length / total) * 100 : 0}%`, backgroundColor: t.accent }} />
          </View>
          {o.votes.length > 0 && <Text style={{ color: t.mutedStrong, fontSize: font.sm }}>{o.votes.map(voteName).join(', ')}</Text>}
        </View>
      ))}
      {poll.notVoted.length > 0 && <Text style={{ color: t.muted, fontSize: font.sm }}>No answer yet: {poll.notVoted.map(fullName).join(', ')}</Text>}
      {poll.yours.map((y) => (
        <View key={y.player.id} style={{ gap: 6, paddingTop: 8, borderTopWidth: 1, borderTopColor: t.grid }}>
          <Text style={{ color: t.text, fontWeight: '600' }}>
            {y.player.id === user.id ? 'Your answer' : `Answer for ${y.player.firstName || fullName(y.player)}`}
          </Text>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
            {poll.options.map((o) => {
              const on = y.optionId === o.id;
              return (
                <Button
                  key={o.id}
                  label={on ? `✓ ${o.text}` : o.text}
                  kind={on ? 'primary' : 'secondary'}
                  busy={busy === `${y.player.id}-${o.id}`}
                  onPress={() => run(`${y.player.id}-${o.id}`, () => api.answerPoll(poll.id, y.player.id, on ? null : o.id))}
                />
              );
            })}
          </View>
        </View>
      ))}
      <Message text={error} />
      {poll.canClose && <Button label="Close poll" kind="secondary" busy={busy === 'close'} onPress={() => run('close', () => api.closePoll(poll.id))} />}
    </View>
  );
}
