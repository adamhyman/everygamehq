// A player's basketball game stats and heat map, on Practice, from what's recorded in the app. Youth players' aren't
// shown on the website.
import { useMemo, useState } from 'react';
import { Text, View } from 'react-native';

import { type Rotation } from '../court/geometry';
import { type FreeThrow, type Player, type Rebound, type ReboundKind, type Shot, type ShotResult } from '../model';
import { HeatMapScreen } from '../screens/HeatMapScreen';
import { StatsScreen } from '../screens/StatsScreen';
import { useTheme } from '../theme';
import { fullName, type ApiStat, type ApiUser } from './api';
import { Card, Choice } from './ui';

type StatsView = 'stats' | 'heat';

const VIEWS: { key: StatsView; label: string }[] = [
  { key: 'stats', label: 'Stats' },
  { key: 'heat', label: 'Heat map' },
];

// Basketball stats in the shapes the phone app's screens use, with text ids since the server's are numbers.
function basketballRecords(stats: ApiStat[]) {
  const shots: Shot[] = [];
  const freeThrows: FreeThrow[] = [];
  const rebounds: Rebound[] = [];
  for (const s of stats) {
    if (s.sport !== 'basketball') continue;
    const base = { id: String(s.id), playerId: String(s.playerId), date: s.date };
    if (s.kind === 'shot') shots.push({ ...base, x: s.x ?? 0, y: s.y ?? 0, result: s.outcome as ShotResult });
    else if (s.kind === 'free_throw') freeThrows.push({ ...base, made: s.outcome === 'made' });
    else if (s.kind === 'rebound') rebounds.push({ ...base, kind: (s.outcome as ReboundKind | null) ?? undefined });
  }
  return { shots, freeThrows, rebounds };
}

export function GameStats({ player, stats }: { player: ApiUser; stats: ApiStat[] }) {
  const { t } = useTheme();
  const [view, setView] = useState<StatsView>('stats');
  const [rotation, setRotation] = useState<Rotation>(0);
  const records = useMemo(() => basketballRecords(stats), [stats]);

  if (player.type === 'youth') {
    return (
      <Card>
        <Text style={{ color: t.mutedStrong, lineHeight: 20 }}>Stats and heat maps aren't shown for youth players.</Text>
      </Card>
    );
  }
  const shown: Player = { id: String(player.id), name: fullName(player) };
  return (
    <View>
      <Choice options={VIEWS} value={view} onChange={setView} />
      {view === 'stats' ? (
        <StatsScreen players={[shown]} shots={records.shots} freeThrows={records.freeThrows} rebounds={records.rebounds} />
      ) : (
        <View style={{ height: 760, maxWidth: 520 }}>
          <HeatMapScreen
            players={[shown]}
            shots={records.shots}
            selected={shown.id}
            setSelected={() => {}}
            rotation={rotation}
            rotateCourt={() => setRotation((r) => ((r + 90) % 360) as Rotation)}
          />
        </View>
      )}
    </View>
  );
}
