// A division's teams, for its league's admins: make teams, add their coaches, and place sign-ups on them by picking a
// player and then the team they go to. It's a draft that only admins see, until they announce the division's teams.
import { useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, Text, View } from 'react-native';

import { font, radius, useTheme } from '../theme';
import { api, ApiError, fullName, TEAM_ROLES, teamRoleLabel, type Board, type BoardPlayer, type TeamRole } from './api';
import { Button, Choice, confirm, Field, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

type Note = { text: string; kind: 'error' | 'success' } | null;

export function PlacementBoard({
  divisionId,
  describe,
  onClose,
}: {
  divisionId: number;
  // What a player is placed by, like "Age 11 on Aug 31, 2026".
  describe: (player: BoardPlayer) => string | null;
  onClose: () => void;
}) {
  const { t } = useTheme();
  const [board, setBoard] = useState<Board | null>(null);
  // The player picked to move.
  const [picked, setPicked] = useState<number | null>(null);
  const [newTeam, setNewTeam] = useState('');
  // The team whose "add a coach" form is open, and what's typed in it.
  const [addingStaff, setAddingStaff] = useState<number | null>(null);
  const [identifier, setIdentifier] = useState('');
  const [role, setRole] = useState<TeamRole>('head_coach');
  const [renaming, setRenaming] = useState<{ id: number; name: string } | null>(null);
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    api.board(divisionId).then(setBoard, (e) => setNote({ text: errorText(e), kind: 'error' }));
  }, [divisionId]);

  // Runs a change that answers with the board as it is now.
  const run = async (key: string, action: () => Promise<Board | void>, done?: string) => {
    setBusy(key);
    setNote(null);
    try {
      const next = await action();
      setBoard(next ?? (await api.board(divisionId)));
      if (done) setNote({ text: done, kind: 'success' });
      return true;
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
      return false;
    } finally {
      setBusy(null);
    }
  };

  if (!board) return <View style={{ marginTop: 12 }}>{note ? <Message text={note.text} kind={note.kind} /> : <ActivityIndicator />}</View>;

  const teamName = (id: number | null) => board.teams.find((team) => team.id === id)?.name;
  const everAnnounced = board.teams.some((team) => team.announced);

  const moveTo = (teamId: number | null) => {
    const player = picked;
    setPicked(null);
    if (player !== null) run(`move-${player}`, () => api.placePlayer(player, teamId));
  };

  const announce = async () => {
    const message = everAnnounced
      ? `Announce the changes to ${board.division.name}'s teams? Families of players whose team changed, and their coaches, will be told.`
      : `Announce ${board.division.name}'s teams? Families will be told their child's team, and coaches their roster.`;
    if (!(await confirm(message, 'Announce'))) return;
    run('announce', () => api.announceDivision(board.division.id), 'Announced. Families and coaches have been told.');
  };

  const addTeam = async () => {
    if (await run('add-team', () => api.addTeam(board.division.id, newTeam))) setNewTeam('');
  };

  const addStaff = async (teamId: number) => {
    if (await run(`staff-${teamId}`, () => api.addTeamStaff(teamId, identifier, role))) {
      setAddingStaff(null);
      setIdentifier('');
    }
  };

  const removeTeam = async (id: number, name: string) => {
    if (!(await confirm(`Remove ${name}?`, 'Remove'))) return;
    run(`remove-${id}`, () => api.removeTeam(id).then(() => undefined), `${name} removed.`);
  };

  // What announcing would change for this player.
  const change = (p: BoardPlayer) => {
    if (p.draftTeamId === p.teamId) return null;
    if (p.teamId === null) return 'New';
    if (p.draftTeamId === null) return `Coming off ${teamName(p.teamId)}`;
    return `Moving from ${teamName(p.teamId)}`;
  };

  const card = (p: BoardPlayer) => {
    const on = picked === p.id;
    const details = [describe(p), p.gender === 'male' ? 'Male' : p.gender === 'female' ? 'Female' : null].filter(Boolean);
    const changing = change(p);
    return (
      <Pressable
        key={p.id}
        onPress={() => setPicked(on ? null : p.id)}
        accessibilityRole="button"
        accessibilityState={{ selected: on }}
        style={{
          padding: 8,
          borderRadius: radius.md,
          borderWidth: 2,
          borderColor: on ? t.accent : t.grid,
          backgroundColor: t.background,
          gap: 2,
          opacity: busy === `move-${p.id}` ? 0.5 : 1,
        }}
      >
        <Text style={{ color: t.heading, fontWeight: '700' }}>{fullName(p.player)}</Text>
        {details.length > 0 && <Text style={{ color: t.mutedStrong, fontSize: font.sm }}>{details.join(' · ')}</Text>}
        {!!p.notes && (
          <Text style={{ color: t.warningInk, backgroundColor: t.warningBg, borderRadius: radius.sm, padding: 4, fontSize: font.sm }}>
            <Text style={{ fontWeight: '700' }}>Requests: </Text>
            {p.notes}
          </Text>
        )}
        {changing && <Text style={{ color: t.primary, fontSize: font.xs, fontWeight: '700' }}>{changing}</Text>}
      </Pressable>
    );
  };

  const column = (teamId: number | null, children: React.ReactNode) => {
    const players = board.players.filter((p) => p.draftTeamId === teamId);
    const pickedPlayer = board.players.find((p) => p.id === picked);
    const team = board.teams.find((x) => x.id === teamId);
    return (
      <View key={teamId ?? 'unplaced'} style={{ flexGrow: 1, flexBasis: 220, maxWidth: 360, borderWidth: 1, borderColor: t.grid, borderRadius: radius.md, padding: 10, gap: 8 }}>
        {renaming && renaming.id === teamId ? (
          <View>
            <Field label="Team name" value={renaming.name} onChangeText={(name) => setRenaming({ id: teamId, name })} maxLength={60} />
            <View style={{ flexDirection: 'row', gap: 8 }}>
              <Button
                label="Save"
                onPress={async () => {
                  if (await run(`rename-${teamId}`, () => api.renameTeam(teamId, renaming.name))) setRenaming(null);
                }}
                busy={busy === `rename-${teamId}`}
              />
              <Button label="Cancel" kind="secondary" onPress={() => setRenaming(null)} />
            </View>
          </View>
        ) : (
          <Text style={{ color: t.heading, fontWeight: '800', fontSize: font.md }}>
            {team ? team.name : 'Not on a team'} <Text style={{ color: t.muted, fontWeight: '400' }}>({players.length})</Text>
          </Text>
        )}
        {children}
        {pickedPlayer && pickedPlayer.draftTeamId !== teamId && (
          <Button label={`Move ${pickedPlayer.player.firstName || 'here'} here`} onPress={() => moveTo(teamId)} />
        )}
        {players.map(card)}
        {players.length === 0 && <Text style={{ color: t.muted, fontSize: font.sm }}>{team ? 'No players yet.' : 'Everyone is on a team.'}</Text>}
      </View>
    );
  };

  return (
    <View style={{ marginTop: 12, padding: 12, borderRadius: radius.md, backgroundColor: t.chip, gap: 12 }}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
        <Text style={{ fontSize: font.lg, fontWeight: '800', color: t.heading }}>{board.division.name} teams</Text>
        <View style={{ flexDirection: 'row', gap: 8 }}>
          <Button
            label={everAnnounced ? `Announce changes${board.changes ? ` (${board.changes})` : ''}` : 'Announce teams'}
            onPress={announce}
            busy={busy === 'announce'}
            disabled={board.changes === 0}
          />
          <Button label="Close" kind="secondary" onPress={onClose} />
        </View>
      </View>
      <Text style={{ color: t.mutedStrong, lineHeight: 20 }}>
        Pick a player, then pick the team they go to. Only league admins see these teams until you announce them; then
        families and coaches are told. Players on the waitlist aren't shown until you let them in.
      </Text>
      {note && <Message text={note.text} kind={note.kind} />}

      <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'flex-end', columnGap: 8 }}>
        <View style={{ flexGrow: 1, maxWidth: 360 }}>
          <Field label="New team" value={newTeam} onChangeText={setNewTeam} maxLength={60} placeholder="Blue" onSubmitEditing={addTeam} />
        </View>
        <View style={{ marginBottom: 12 }}>
          <Button label="Add team" onPress={addTeam} busy={busy === 'add-team'} disabled={!newTeam.trim()} />
        </View>
      </View>

      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 12, alignItems: 'flex-start' }}>
        {column(null, null)}
        {board.teams.map((team) =>
          column(
            team.id,
            <View style={{ gap: 4 }}>
              {!team.announced && <Text style={{ color: t.warning, fontSize: font.xs, fontWeight: '700' }}>Not announced yet</Text>}
              {team.staff.map((s) => (
                <View key={s.id} style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
                  <Text style={{ flex: 1, color: t.text, fontSize: font.sm }}>
                    {teamRoleLabel(s.role)}: {fullName(s.user)}
                  </Text>
                  <Pressable onPress={() => run(`unstaff-${s.id}`, () => api.removeTeamStaff(s.id))} accessibilityRole="button" accessibilityLabel={`Remove ${fullName(s.user)}`}>
                    <Text style={{ color: t.muted, fontSize: font.sm }}>Remove</Text>
                  </Pressable>
                </View>
              ))}
              {team.staff.length === 0 && <Text style={{ color: t.muted, fontSize: font.sm }}>No coach yet.</Text>}
              {addingStaff === team.id ? (
                <View>
                  <Field label="Email or username" value={identifier} onChangeText={setIdentifier} autoCapitalize="none" />
                  <Choice options={TEAM_ROLES} value={role} onChange={setRole} />
                  <View style={{ flexDirection: 'row', gap: 8 }}>
                    <Button label="Add" onPress={() => addStaff(team.id)} busy={busy === `staff-${team.id}`} disabled={!identifier.trim()} />
                    <Button label="Cancel" kind="secondary" onPress={() => setAddingStaff(null)} />
                  </View>
                </View>
              ) : (
                <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6 }}>
                  <Button label="Add coach" kind="secondary" onPress={() => setAddingStaff(team.id)} />
                  <Button label="Rename" kind="secondary" onPress={() => setRenaming({ id: team.id, name: team.name })} />
                  <Button label="Remove" kind="secondary" onPress={() => removeTeam(team.id, team.name)} busy={busy === `remove-${team.id}`} />
                </View>
              )}
            </View>,
          ),
        )}
      </View>
    </View>
  );
}
