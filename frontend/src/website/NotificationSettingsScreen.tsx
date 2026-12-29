// How you're told about notifications outside EveryGameHQ, or how your child is: for each kind, email right away, in
// a daily summary, or not at all, texts for event changes, and silent hours when texts wait until morning. Everything
// is on the Notifications page either way. Each change saves as it's made. A youth sees theirs, but their parents
// choose.
import { useEffect, useState } from 'react';
import { ActivityIndicator, Text, TextInput, View } from 'react-native';

import { useTheme } from '../theme';
import {
  api,
  ApiError,
  type ApiUser,
  type EmailChoice,
  type NotificationSettings,
  type NotificationSettingsChange,
  type SilentHours,
} from './api';
import { parseTime, timeLabel } from './CoachScheduleScreen';
import { SECTION_PATHS } from './routes';
import { zoneName } from './timezones';
import { Card, Checkbox, Choice, Message } from './ui';
import { BlockedSenders } from './Outreach';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

type Note = { text: string; kind: 'error' | 'success'; card: 'categories' | 'silent' } | null;

const EMAIL_CHOICES: { key: EmailChoice; label: string }[] = [
  { key: 'now', label: 'Email right away' },
  { key: 'digest', label: 'Daily summary' },
  { key: 'off', label: 'No emails' },
];

// What silent hours start as when they're turned on, as the server's are at first, and on weekends.
const SILENT_HOURS: SilentHours = { start: 21 * 60, end: 7 * 60, weekend: null, urgent: true };
const WEEKEND = { start: 23 * 60, end: 9 * 60 };

export function NotificationSettingsScreen({
  user,
  youthId,
  goTo,
}: {
  user: ApiUser;
  youthId: number | null;
  goTo: (path: string) => void;
}) {
  const { t } = useTheme();
  const [settings, setSettings] = useState<NotificationSettings | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setSettings(null);
    setError(null);
    api.notificationSettings(youthId ?? undefined).then(setSettings, (e) => setError(errorText(e)));
  }, [youthId, user.id]);

  const save = async (card: 'categories' | 'silent', changes: NotificationSettingsChange) => {
    if (busy || !settings?.canChange) return;
    setBusy(true);
    setNote(null);
    try {
      setSettings(await api.saveNotificationSettings(changes, youthId ?? undefined));
      setNote({ text: 'Saved.', kind: 'success', card });
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error', card });
    } finally {
      setBusy(false);
    }
  };

  const heading = { fontSize: 26, fontWeight: '800' as const, color: t.heading };
  const body = { color: t.mutedStrong, lineHeight: 20 };
  const back = (
    <Text style={{ color: t.accent, fontWeight: '600' }} accessibilityRole="link" onPress={() => goTo(SECTION_PATHS.account)}>
      ‹ Account
    </Text>
  );

  if (!settings) {
    return (
      <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center', gap: 16 }}>
        {back}
        <Text style={heading}>Notification settings</Text>
        {error ? <Message text={error} /> : <ActivityIndicator />}
      </View>
    );
  }

  const yours = youthId === null;
  const kid = settings.firstName || 'your child';
  const you = yours ? 'you' : kid;
  const silent = settings.silentHours;
  const changeSilent = (changes: Partial<SilentHours>) => silent && save('silent', { silentHours: { ...silent, ...changes } });
  const noteIn = (card: 'categories' | 'silent') => note?.card === card && <Message text={note.text} kind={note.kind} />;

  // Where emails and texts go, and what's missing to get them.
  const where = [
    settings.email && settings.emailVerified
      ? `Emails go to ${settings.email}.`
      : settings.email
        ? `${yours ? 'Verify your' : `${kid}'s`} email${yours ? ' on your Account page' : ' needs to be verified'} to get emails.`
        : `Add an email${yours ? ' on your Account page' : ` to ${kid}'s profile`} to get emails.`,
    settings.phone && settings.phoneVerified
      ? `Texts go to ${settings.phone}.`
      : `Add a phone number${yours ? '' : ` to ${kid}'s profile`} and log in with it once to get texts.`,
    settings.pushDevices
      ? `Phone notifications go to the EveryGameHQ app on ${settings.pushDevices === 1 ? 'one phone' : `${settings.pushDevices} phones`}.`
      : `To get notifications on ${yours ? 'your' : `${kid}'s`} phone, log in to the EveryGameHQ app and let it send notifications.`,
  ].join(' ');

  return (
    <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center', gap: 16 }}>
      {back}
      <Text style={heading}>{yours ? 'Notification settings' : `${kid}'s notification settings`}</Text>
      <Text style={body}>
        Everything shows on {yours ? 'your' : `${kid}'s`} Notifications page. Choose what {you} {yours ? 'get' : 'gets'} by email,
        on {yours ? 'your' : 'their'} phone, and by text. The daily summary is one email at {timeLabel(settings.digestAt)} with everything you chose for it. {where}
      </Text>
      {!settings.canChange && <Message text="Your parent or guardian chooses these for you." kind="info" />}

      <Card title="What you get">
        {noteIn('categories')}
        {settings.categories.map((c, i) => (
          <View key={c.key} style={{ paddingVertical: 12, borderTopWidth: i ? 1 : 0, borderTopColor: t.grid }}>
            <Text style={{ color: t.text, fontSize: 16, fontWeight: '700' }}>{c.label}</Text>
            <Text style={[body, { marginBottom: 8 }]}>{c.about}</Text>
            <Choice
              options={EMAIL_CHOICES}
              value={c.email}
              onChange={(email) => email !== c.email && save('categories', { notifications: { email: { [c.key]: email } } })}
            />
            <Checkbox
              checked={c.push}
              label="On my phone"
              onPress={() => save('categories', { notifications: { push: { [c.key]: !c.push } } })}
            />
            {c.text !== null && (
              <Checkbox
                checked={c.text}
                label={yours ? 'Text me too' : `Text ${kid} too`}
                detail={settings.phone && settings.phoneVerified ? settings.phone : undefined}
                onPress={() => save('categories', { notifications: { text: { [c.key]: !c.text } } })}
              />
            )}
          </View>
        ))}
      </Card>

      <Card title="Silent hours">
        {noteIn('silent')}
        <Text style={[body, { marginBottom: 8 }]}>
          Texts wait until silent hours end, and phone notifications come without a sound. Emails aren't affected, since they wait in the inbox anyway. Times are{' '}
          {zoneName(settings.timezone)}, where {yours ? 'you live' : `${kid} lives`}.
        </Text>
        <Checkbox
          checked={!!silent}
          label="Silent hours"
          onPress={() => save('silent', { silentHours: silent ? null : SILENT_HOURS })}
        />
        {silent && (
          <>
            <TimeRow
              label={silent.weekend ? 'Sunday to Thursday nights' : 'Every night'}
              window={silent}
              disabled={!settings.canChange}
              onChange={(w) => changeSilent(w)}
            />
            <Checkbox
              checked={!!silent.weekend}
              label="Different times on Friday and Saturday nights"
              onPress={() => changeSilent({ weekend: silent.weekend ? null : WEEKEND })}
            />
            {silent.weekend && (
              <TimeRow
                label="Friday and Saturday nights"
                window={silent.weekend}
                disabled={!settings.canChange}
                onChange={(w) => changeSilent({ weekend: w })}
              />
            )}
            <Checkbox
              checked={silent.urgent}
              label="Text urgent event changes anyway"
              detail="when the event starts before silent hours end, or within 2 hours after"
              onPress={() => changeSilent({ urgent: !silent.urgent })}
            />
          </>
        )}
      </Card>
      {yours && <BlockedSenders />}
    </View>
  );
}

// When silent hours start and end, typed in like 9:00 PM. Saved once a box is left with a time in it.
function TimeRow({
  label,
  window,
  disabled,
  onChange,
}: {
  label: string;
  window: { start: number; end: number };
  disabled: boolean;
  onChange: (window: { start: number; end: number }) => void;
}) {
  const { t } = useTheme();
  const [from, setFrom] = useState(timeLabel(window.start));
  const [to, setTo] = useState(timeLabel(window.end));
  const [error, setError] = useState<string | null>(null);

  // Shown as saved, when they're saved or changed elsewhere.
  useEffect(() => {
    setFrom(timeLabel(window.start));
    setTo(timeLabel(window.end));
  }, [window.start, window.end]);

  const done = () => {
    const start = parseTime(from);
    const end = parseTime(to);
    if (start === null || end === null) {
      setError('Enter times like 9:00 PM.');
      return;
    }
    setError(null);
    if (start !== window.start || end !== window.end) onChange({ start, end });
  };

  const input = (name: string, value: string, set: (text: string) => void) => (
    <TextInput
      accessibilityLabel={`${label}: ${name}`}
      value={value}
      onChangeText={set}
      onBlur={done}
      onSubmitEditing={done}
      editable={!disabled}
      placeholder={name === 'Start' ? '9:00 PM' : '7:00 AM'}
      placeholderTextColor={t.muted}
      style={{ width: 105, borderWidth: 1, borderColor: t.border, borderRadius: 8, padding: 10, fontSize: 16, color: t.text, backgroundColor: t.background }}
    />
  );

  return (
    <View style={{ paddingVertical: 8 }}>
      <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 4 }}>{label}</Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8 }}>
        {input('Start', from, setFrom)}
        <Text style={{ color: t.mutedStrong }}>to</Text>
        {input('End', to, setTo)}
      </View>
      {error && <Text style={{ color: '#c92a2a', marginTop: 4 }}>{error}</Text>}
    </View>
  );
}
