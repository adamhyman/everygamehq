// A team's page, /team/<id>: where it plays, who runs it and how to reach them, and its roster. For its coaches,
// players, and families, and its league's admins; coaches and admins also see how to reach each player's family.
// Also the Teams section, listing the teams you play on, your children play on, or you help run.
import { useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, Text, View } from 'react-native';

import { SPORTS } from '../sports';
import { useTheme } from '../theme';
import { Avatar, GroupPhoto } from './ProfilePhoto';
import { api, ApiError, fullName, hasRole, leaguePath, pageRoleOf, teamPath, teamRoleLabel, type ApiUser, type MyTeam, type TeamPage } from './api';
import { Card, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

// Like "Westside Hoops · Winter 2027 · U12".
const whereItPlays = (team: Pick<TeamPage, 'league' | 'season' | 'division'>) =>
  [team.league?.name, team.season, team.division].filter(Boolean).join(' · ');

export function TeamScreen({ id, goTo }: { id: number; goTo: (path: string) => void }) {
  const { t } = useTheme();
  const [team, setTeam] = useState<TeamPage | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.team(id).then(setTeam, (e) => setError(errorText(e)));
  }, [id]);

  useEffect(() => {
    if (team && typeof document !== 'undefined') document.title = team.name;
  }, [team]);

  if (!team) {
    return (
      <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center' }}>
        <Card title="Team">{error ? <Message text={error} /> : <ActivityIndicator />}</Card>
      </View>
    );
  }

  const line = { color: t.mutedStrong, marginTop: 4, lineHeight: 20 };
  const row = { paddingVertical: 10, borderTopWidth: 1, borderTopColor: t.grid, gap: 2 };
  const reach = (c: { email?: string | null; phone?: string | null }) => [c.email, c.phone].filter(Boolean).join(' · ');

  return (
    <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Card>
        <GroupPhoto
          photo={team.photo}
          name={team.name}
          canChange={team.youRunIt}
          upload={(photo) => api.setTeamPhoto(team.id, photo)}
          remove={() => api.removeTeamPhoto(team.id)}
        />
        <Text style={{ fontSize: 26, fontWeight: '800', color: t.heading }}>{team.name}</Text>
        <Text style={line}>
          {SPORTS[team.sport].name}
          {whereItPlays(team) ? ` · ${whereItPlays(team)}` : ''}
        </Text>
        {team.league && (
          <Text style={[line, { color: t.accent }]} accessibilityRole="link" onPress={() => goTo(leaguePath(team.league!.slug))}>
            See the league
          </Text>
        )}
        {!team.announced && (
          <View style={{ marginTop: 12 }}>
            <Message text="This team isn't announced yet, so only the league's admins can see it." />
          </View>
        )}
      </Card>

      <Card title="Coaches">
        {team.staff.length === 0 && <Text style={{ color: t.muted }}>No coaches yet.</Text>}
        {team.staff.map((s) => (
          <View key={s.id} style={[row, { flexDirection: 'row', alignItems: 'center', gap: 12 }]}>
            <Avatar user={s.user} photo={s.photo} size={44} />
            <View style={{ flex: 1, gap: 2 }}>
              <Text style={{ color: t.heading, fontWeight: '700' }}>
                {/* A link to their coach page, when they have one. */}
                {s.user.username && hasRole(s.user, 'coach') ? (
                  <Text style={{ color: t.accent }} accessibilityRole="link" onPress={() => goTo(`/coach/${s.user.username}`)}>
                    {fullName(s.user)}
                  </Text>
                ) : (
                  fullName(s.user)
                )}{' '}
                <Text style={{ color: t.mutedStrong, fontWeight: '400' }}>· {teamRoleLabel(s.role)}</Text>
              </Text>
              {!!reach(s) && <Text selectable style={{ color: t.mutedStrong }}>{reach(s)}</Text>}
            </View>
          </View>
        ))}
      </Card>

      <Card title={`Roster (${team.roster.length})`}>
        {team.roster.length === 0 && <Text style={{ color: t.muted }}>No players yet.</Text>}
        {team.roster.map((m) => (
          <View key={m.id} style={[row, { flexDirection: 'row', alignItems: 'center', gap: 12 }]}>
            <Avatar user={m.player} photo={m.photo} size={44} />
            <View style={{ flex: 1, gap: 2 }}>
              {/* A link to their player page, when they have one. */}
              {pageRoleOf(m.player) === 'player' ? (
                <Text style={{ color: t.accent, fontWeight: '700' }} accessibilityRole="link" onPress={() => goTo(`/player/${m.player.username}`)}>
                  {fullName(m.player)}
                </Text>
              ) : (
                <Text style={{ color: t.heading, fontWeight: '700' }}>{fullName(m.player)}</Text>
              )}
              {m.contacts?.map((c, i) => (
                <Text key={i} selectable style={{ color: t.mutedStrong, fontSize: 13 }}>
                  {c.name}
                  {reach(c) ? ` · ${reach(c)}` : ''}
                </Text>
              ))}
              {m.contacts?.length === 0 && <Text style={{ color: t.muted, fontSize: 13 }}>No family contact yet.</Text>}
            </View>
          </View>
        ))}
      </Card>
    </View>
  );
}

// The Teams section: teams you play on, your children play on, or you help run.
export function TeamsScreen({ user, goTo }: { user: ApiUser; goTo: (path: string) => void }) {
  const { t } = useTheme();
  const [teams, setTeams] = useState<MyTeam[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.myTeams().then(setTeams, (e) => setError(errorText(e)));
  }, []);

  return (
    <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Text style={{ fontSize: 26, fontWeight: '800', color: t.heading }}>Teams</Text>
      <Card>
        {error && <Message text={error} />}
        {!teams && !error && <ActivityIndicator />}
        {teams?.length === 0 && (
          <Text style={{ color: t.muted, lineHeight: 20 }}>
            You're not on any teams yet. When a league puts you or your child on a team, or you start coaching one, it
            shows here.
          </Text>
        )}
        {teams?.map((team, i) => (
          <Pressable
            key={team.id}
            onPress={() => goTo(teamPath(team.id))}
            accessibilityRole="link"
            style={{ paddingVertical: 12, borderTopWidth: i ? 1 : 0, borderTopColor: t.grid, gap: 2 }}
          >
            <Text style={{ color: t.accent, fontWeight: '700', fontSize: 16 }}>{team.name}</Text>
            <Text style={{ color: t.mutedStrong }}>
              {SPORTS[team.sport].name}
              {whereItPlays(team) ? ` · ${whereItPlays(team)}` : ''}
            </Text>
            <Text style={{ color: t.text }}>
              {[
                team.yourRole && `You: ${teamRoleLabel(team.yourRole)}`,
                team.player && (team.player.id === user.id ? 'You play' : `${team.player.firstName} plays`),
              ]
                .filter(Boolean)
                .join(' · ')}
            </Text>
          </Pressable>
        ))}
      </Card>
    </View>
  );
}
