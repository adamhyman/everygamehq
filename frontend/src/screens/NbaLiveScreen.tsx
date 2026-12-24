import { useCallback, useEffect, useState } from 'react';
import { View, Text, ScrollView, Image, RefreshControl } from 'react-native';

import { NBA_LOGOS } from '../nbaLogos';
import { useTheme } from '../theme';
import { api, type NbaGame, type NbaTeam } from '../website/api';

// The server fetches new scores at most every 3 minutes, so asking more often wouldn't show anything new.
const REFRESH_MS = 3 * 60 * 1000;

const formatTime = (date: string | number) => new Date(date).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });

function TeamRow({ team, other, showScore }: { team: NbaTeam; other: NbaTeam; showScore: boolean }) {
  const { styles } = useTheme();
  const leading = team.score !== null && other.score !== null && team.score > other.score;
  return (
    <View style={styles.gameTeam}>
      <Image
        source={(team.id !== null && NBA_LOGOS[team.id]) || { uri: team.logo }}
        style={styles.gameLogo}
        resizeMode="contain"
      />
      <Text style={[styles.gameTeamName, leading && styles.gameLeading]} numberOfLines={1}>
        {team.name}
      </Text>
      {showScore && <Text style={[styles.gameScore, leading && styles.gameLeading]}>{team.score ?? '-'}</Text>}
    </View>
  );
}

function GameCard({ game }: { game: NbaGame }) {
  const { styles } = useTheme();
  const status =
    game.status === 'upcoming' ? formatTime(game.start) : game.status === 'final' ? 'Final' : game.description;
  return (
    <View style={styles.statCard}>
      <View style={styles.gameStatusRow}>
        {game.status === 'live' && (
          <View style={styles.liveBadge}>
            <Text style={styles.liveBadgeText}>LIVE</Text>
          </View>
        )}
        <Text style={styles.gameStatus}>{status}</Text>
      </View>
      <TeamRow team={game.away} other={game.home} showScore={game.status !== 'upcoming'} />
      <TeamRow team={game.home} other={game.away} showScore={game.status !== 'upcoming'} />
    </View>
  );
}

export function NbaLiveScreen() {
  const { t, styles } = useTheme();
  const [games, setGames] = useState<NbaGame[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [updated, setUpdated] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await api.nbaGames();
      setGames(res.games);
      setUpdated(res.updated);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't load games.");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const anyLive = games?.some((g) => g.status === 'live') ?? false;
  useEffect(() => {
    if (!anyLive) return;
    const id = setInterval(load, REFRESH_MS);
    return () => clearInterval(id);
  }, [anyLive, load]);

  const refresh = async () => {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  };

  return (
    <ScrollView
      contentContainerStyle={{ padding: 12, gap: 10 }}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={t.muted} />}
    >
      {error && <Text style={styles.warning}>{error}</Text>}
      {games === null && !error && <Text style={styles.hint}>Loading games…</Text>}
      {games?.length === 0 && <Text style={styles.hint}>No NBA games today.</Text>}
      {games?.map((g) => <GameCard key={g.id} game={g} />)}
      {updated !== null && (
        <Text style={styles.statSmall}>
          Updated {formatTime(updated)}
          {anyLive ? ' · refreshes every 3 min' : ''} · pull down to refresh
        </Text>
      )}
    </ScrollView>
  );
}
