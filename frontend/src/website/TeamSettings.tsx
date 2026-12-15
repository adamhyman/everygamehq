// A coach's own team's Settings tab, for its coaches and team manager: its name, where it plays, and its photo. Its
// head coaches can also archive it (nothing about it changes until they unarchive it) or remove it.
import { useState } from 'react';
import { Text, View } from 'react-native';

import { useTheme } from '../theme';
import { GroupPhoto } from './ProfilePhoto';
import { api, ApiError, type TeamPage } from './api';
import { Button, Card, confirm, Field, Message, TimeZoneField } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

export function TeamSettings({ team, onChanged, onRemoved }: { team: TeamPage; onChanged: (team: TeamPage) => void; onRemoved: () => void }) {
  const { t } = useTheme();
  const [name, setName] = useState(team.name);
  const [zone, setZone] = useState(team.timezone ?? '');
  const [busy, setBusy] = useState<'save' | 'archive' | 'remove' | null>(null);
  const [note, setNote] = useState<{ text: string; kind: 'error' | 'success' } | null>(null);
  const [headError, setHeadError] = useState<string | null>(null);
  const changed = name.trim() !== team.name || zone !== team.timezone;

  const save = async () => {
    setBusy('save');
    setNote(null);
    try {
      onChanged(await api.updateOwnTeam(team.id, { name: name.trim(), timezone: zone }));
      setNote({ text: 'Saved.', kind: 'success' });
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(null);
    }
  };

  // What only head coaches do: archive or unarchive it, or remove it.
  const asHeadCoach = async (key: 'archive' | 'remove', action: () => Promise<void>) => {
    setBusy(key);
    setHeadError(null);
    try {
      await action();
    } catch (e) {
      setHeadError(errorText(e));
    } finally {
      setBusy(null);
    }
  };

  const archive = async () => {
    const question = `Archive ${team.name}? Invites and league applications waiting for an answer are taken back, its events leave everyone's calendars, and nothing about it can change until you unarchive it.`;
    if (await confirm(question, 'Archive')) asHeadCoach('archive', async () => onChanged(await api.archiveTeam(team.id)));
  };

  const unarchive = () => asHeadCoach('archive', async () => onChanged(await api.unarchiveTeam(team.id)));

  const remove = async () => {
    if (await confirm(`Remove ${team.name}? This can't be undone.`, 'Remove')) {
      asHeadCoach('remove', async () => {
        await api.removeTeam(team.id);
        onRemoved();
      });
    }
  };

  const hint = { color: t.muted, fontSize: 13, marginTop: -4, marginBottom: 12, lineHeight: 18 };
  if (team.archived) {
    return (
      <Card title="Archived">
        <Text style={[hint, { marginTop: 0 }]}>
          {team.name} is archived, so its settings can't change.{' '}
          {team.youManage ? 'Unarchive it to change them, or to use the team again.' : 'A head coach can unarchive it.'}
        </Text>
        <Message text={headError} />
        {team.youManage && (
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
            <Button label="Unarchive" onPress={unarchive} busy={busy === 'archive'} />
            <Button label="Remove team" kind="secondary" onPress={remove} busy={busy === 'remove'} />
          </View>
        )}
      </Card>
    );
  }

  return (
    <>
      <Card title="Team">
        <Field label="Team name" value={name} onChangeText={setName} maxLength={60} />
        <TimeZoneField label="Where the team plays" value={zone} onChange={setZone} />
        <Text style={hint}>Events you add are in this time zone, unless you put one somewhere else. Changing it doesn't move events already on the schedule.</Text>
        <Message text={note?.text ?? null} kind={note?.kind} />
        <Button label="Save" onPress={save} busy={busy === 'save'} disabled={!changed || !name.trim()} />
      </Card>

      <Card title="Photo">
        <Text style={[hint, { marginTop: 0 }]}>Shown at the top of the team's page.</Text>
        <GroupPhoto
          photo={team.photo}
          name={team.name}
          canChange
          upload={async (photo) => {
            const res = await api.setTeamPhoto(team.id, photo);
            onChanged({ ...team, photo: res.photo });
            return res;
          }}
          remove={async () => {
            const res = await api.removeTeamPhoto(team.id);
            onChanged({ ...team, photo: res.photo });
            return res;
          }}
        />
      </Card>

      {team.youManage && (
        <Card title="Archive or remove">
          <Text style={[hint, { marginTop: 0 }]}>
            Archive the team when it's done, like after its last season. Everyone who could see it still can, but nobody
            can join it, its schedule and photos can't change, and its events leave calendars. You can unarchive it
            later.
          </Text>
          <Text style={[hint, { marginTop: 0 }]}>
            Removing it can't be undone, and only works once it has no players and doesn't play in a league. Only head
            coaches can archive or remove it.
          </Text>
          <Message text={headError} />
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
            <Button label="Archive team" kind="secondary" onPress={archive} busy={busy === 'archive'} />
            <Button label="Remove team" kind="secondary" onPress={remove} busy={busy === 'remove'} />
          </View>
        </Card>
      )}
    </>
  );
}
