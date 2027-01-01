// Reporting a photo, a video, a message, or a person to EveryGameHQ: why, from a short list, and maybe more in your own
// words. Staff review it on the Reports page.
import { useState } from 'react';
import { Pressable, Text, View } from 'react-native';

import { font, radius, useTheme } from '../theme';
import { ApiError, REPORT_REASONS, type ReportReason } from './api';
import { Button, Field, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

export function ReportForm({
  what,
  note,
  onReport,
  onCancel,
}: {
  // What's being reported, like "this photo".
  what: string;
  // What happens next, like "It's hidden while we review it."
  note: string;
  onReport: (reason: ReportReason, details: string) => Promise<unknown>;
  onCancel: () => void;
}) {
  const { t } = useTheme();
  const [reason, setReason] = useState<ReportReason | null>(null);
  const [details, setDetails] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const send = async () => {
    if (!reason) return;
    setBusy(true);
    setError(null);
    try {
      await onReport(reason, details.trim());
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  };

  return (
    <View style={{ gap: 8, padding: 12, borderRadius: radius.md, borderWidth: 1, borderColor: t.border, backgroundColor: t.surface, width: '100%', maxWidth: 480 }}>
      <Text style={{ color: t.heading, fontWeight: '700' }}>Why are you reporting {what}?</Text>
      {REPORT_REASONS.map((r) => (
        <Pressable
          key={r.key}
          onPress={() => setReason(r.key)}
          accessibilityRole="radio"
          accessibilityState={{ checked: reason === r.key }}
          style={{ flexDirection: 'row', alignItems: 'center', gap: 8, paddingVertical: 4 }}
        >
          <Text style={{ fontSize: font.lg, color: reason === r.key ? t.accent : t.muted }}>{reason === r.key ? '◉' : '○'}</Text>
          <Text style={{ color: t.text }}>{r.label}</Text>
        </Pressable>
      ))}
      {reason === 'safety' && <Message kind="error" text="If someone is in danger right now, call 911." />}
      <Field label="Anything else we should know (optional)" value={details} onChangeText={setDetails} multiline maxLength={2000} />
      <Text style={{ color: t.mutedStrong, fontSize: font.sm }}>{note} Whoever you're reporting isn't told it was you.</Text>
      <Message text={error} />
      <View style={{ flexDirection: 'row', gap: 8 }}>
        <Button label="Report" kind="danger" onPress={send} busy={busy} disabled={!reason} />
        <Button label="Cancel" kind="secondary" onPress={onCancel} />
      </View>
    </View>
  );
}
