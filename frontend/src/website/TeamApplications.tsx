// A division's teams where teams apply, for its league's admins: the applications waiting, in the order they came in,
// and the teams approved. Each shows the team's coaches, how to reach them, and its roster. Admins approve or
// decline, and can take an approved team out; the team's coaches are told.
import { useEffect, useState } from 'react';
import { ActivityIndicator, Text, View } from 'react-native';

import { font, radius, useTheme } from '../theme';
import { api, ApiError, fullName, teamPath, teamRoleLabel, type TeamApplication } from './api';
import { useOpenPage } from './routes';
import { Button, confirm, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

export function TeamApplications({
  divisionId,
  divisionName,
  describe,
  onChanged,
  onClose,
}: {
  divisionId: number;
  divisionName: string;
  // What a player is placed by, from their date of birth, like "Age 11 on Aug 31, 2026".
  describe: (birthDate: string | null) => string | null;
  onChanged: () => void;
  onClose: () => void;
}) {
  const { t } = useTheme();
  const openPage = useOpenPage();
  const [list, setList] = useState<TeamApplication[] | null>(null);
  const [note, setNote] = useState<{ text: string; kind: 'error' | 'success' } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = () => api.divisionApplications(divisionId).then(setList, (e) => setNote({ text: errorText(e), kind: 'error' }));
  useEffect(() => {
    load();
  }, [divisionId]);

  const run = async (key: string, action: () => Promise<unknown>, done: string) => {
    setBusy(key);
    setNote(null);
    try {
      await action();
      setNote({ text: done, kind: 'success' });
      await load();
      onChanged();
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(null);
    }
  };

  const takeOut = async (a: TeamApplication) => {
    if (!(await confirm(`Take ${a.team!.name} out of ${divisionName}? Its coaches will be told.`, 'Take out'))) return;
    run(`out-${a.id}`, () => api.withdrawApplication(a.id), `${a.team!.name} is out of ${divisionName}.`);
  };

  const waiting = list?.filter((a) => a.status === 'pending') ?? [];
  const approved = list?.filter((a) => a.status === 'approved') ?? [];

  const card = (a: TeamApplication, place?: number) => {
    const team = a.team!;
    return (
      <View key={a.id} style={{ paddingVertical: 10, borderTopWidth: 1, borderTopColor: t.grid, gap: 4 }}>
        <Text style={{ color: t.heading, fontWeight: '700', fontSize: font.md }}>
          {place !== undefined && <Text style={{ color: t.warning }}>#{place} </Text>}
          <Text style={{ color: t.accent }} accessibilityRole="link" onPress={() => openPage(teamPath(team.id))}>
            {team.name}
          </Text>
        </Text>
        {team.staff.map((s) => (
          <Text key={s.id} selectable style={{ color: t.mutedStrong, fontSize: font.sm }}>
            {teamRoleLabel(s.role)}: {fullName(s.user)}
            {[s.email, s.phone].filter(Boolean).map((c) => ` · ${c}`).join('')}
          </Text>
        ))}
        <Text style={{ color: t.text }}>
          {team.roster.length} {team.roster.length === 1 ? 'player' : 'players'}
          {team.roster.length > 0 && ': '}
          {team.roster.map((m) => [fullName(m.player), describe(m.birthDate)].filter(Boolean).join(', ')).join('; ')}
        </Text>
        {!!a.notes && (
          <View style={{ backgroundColor: t.warningBg, borderRadius: radius.md, padding: 8 }}>
            <Text style={{ color: t.warningInk }}>
              <Text style={{ fontWeight: '700' }}>From the coach: </Text>
              {a.notes}
            </Text>
          </View>
        )}
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 4 }}>
          {a.status === 'pending' ? (
            <>
              <Button label="Approve" onPress={() => run(`yes-${a.id}`, () => api.answerApplication(a.id, 'approve'), `${team.name} approved.`)} busy={busy === `yes-${a.id}`} />
              <Button label="Decline" kind="secondary" onPress={() => run(`no-${a.id}`, () => api.answerApplication(a.id, 'decline'), `${team.name} declined.`)} busy={busy === `no-${a.id}`} />
            </>
          ) : (
            <Button label="Take out" kind="secondary" onPress={() => takeOut(a)} busy={busy === `out-${a.id}`} />
          )}
        </View>
      </View>
    );
  };

  return (
    <View style={{ marginTop: 12, padding: 12, borderRadius: radius.md, backgroundColor: t.chip, gap: 8 }}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
        <Text style={{ fontSize: font.lg, fontWeight: '800', color: t.heading }}>{divisionName} teams</Text>
        <Button label="Close" kind="secondary" onPress={onClose} />
      </View>
      {note && <Message text={note.text} kind={note.kind} />}
      {!list ? (
        <ActivityIndicator />
      ) : (
        <>
          <Text style={{ color: t.heading, fontWeight: '700', marginTop: 4 }}>Waiting for an answer ({waiting.length})</Text>
          {waiting.length === 0 && <Text style={{ color: t.muted }}>No teams are waiting.</Text>}
          {waiting.map((a, i) => card(a, i + 1))}
          <Text style={{ color: t.heading, fontWeight: '700', marginTop: 12 }}>Approved ({approved.length})</Text>
          {approved.length === 0 && <Text style={{ color: t.muted }}>No teams yet.</Text>}
          {approved.map((a) => card(a))}
        </>
      )}
    </View>
  );
}
