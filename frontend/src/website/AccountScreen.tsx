// The Account page: you, your children, and the players you coach now, with their profiles, stats, and heat maps.
import { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, Pressable, Text, View, useWindowDimensions } from 'react-native';

import { type FreeThrow, type Player, type Rebound, type ReboundKind, type Shot, type ShotResult } from '../model';
import { useTheme } from '../theme';
import { type Rotation } from '../court/geometry';
import { StatsScreen } from '../screens/StatsScreen';
import { HeatMapScreen } from '../screens/HeatMapScreen';
import { api, ApiError, fullName, hasRole, yourLinkText, type ApiLink, type ApiStat, type ApiUser, type SyncData } from './api';
import { ManageYouth, YouthForm } from './ManageYouth';
import { Button, Card, Choice, Message } from './ui';
import { YourAccount } from './YourAccount';

// link is set for your children; it's null for you and for the players you coach.
type Entry = { user: ApiUser; link: ApiLink | null; label: string };

// You, and your children who are youth, open on Account, the profile; everyone else on Stats.
type Section = 'account' | 'stats' | 'heat';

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

export function AccountScreen({ user, onUserChanged }: { user: ApiUser; onUserChanged: (user: ApiUser) => void }) {
  const { t } = useTheme();
  const { width } = useWindowDimensions();
  const wide = width >= 860;
  const [data, setData] = useState<SyncData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [slow, setSlow] = useState(false);
  const [selected, setSelected] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [section, setSection] = useState<Section>('account');
  const [rotation, setRotation] = useState<Rotation>(0);

  const load = useCallback(async () => {
    setError(null);
    // The free server sleeps when nobody's used it for a while and takes up to a minute to wake.
    const timer = setTimeout(() => setSlow(true), 4000);
    try {
      setData((await api.load()).changes);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Something went wrong.');
    } finally {
      clearTimeout(timer);
      setSlow(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const entries = useMemo<Entry[]>(() => {
    if (!data) return [];
    const users = new Map(data.users.map((u) => [u.id, u]));
    const mine = data.links.filter((l) => l.managerId === user.id && !l.deleted && users.has(l.memberId));
    const children = new Set(mine.map((l) => l.memberId));
    // Everyone else you see is someone you coach now, on a team or at your events.
    const coached = data.users.filter((u) => u.id !== user.id && !children.has(u.id));
    const list: Entry[] = [
      ...mine.map((l) => ({ user: users.get(l.memberId)!, link: l, label: yourLinkText(l) })),
      ...coached.map((u) => ({ user: u, link: null, label: 'You coach them' })),
    ].sort((a, b) => fullName(a.user).localeCompare(fullName(b.user)));
    list.unshift({ user, link: null, label: 'You' });
    return list;
  }, [data, user]);

  const records = useMemo(() => data && basketballRecords(data.stats), [data]);

  // Parents and guardians add their children. Coaches don't add players: who they coach comes from their teams and events.
  const canAdd = hasRole(user, 'parent');
  // With nobody else to pick, there's no list: the page is just your own account.
  const listed = entries.length > 1 || canAdd;
  const current = entries.find((e) => e.user.id === selected) ?? (wide || !listed ? entries[0] : undefined);

  const select = (id: number) => {
    setSelected(id);
    setAdding(false);
    setNote(null);
    setSection('account');
  };

  const changed = (next: SyncData, message?: string | null) => {
    setData(next);
    setNote(message ?? null);
  };

  if (!data) {
    return (
      <View style={{ alignItems: 'center', padding: 48, gap: 12 }}>
        {error ? (
          <>
            <Message text={error} />
            <Button label="Try again" onPress={load} />
          </>
        ) : (
          <>
            <ActivityIndicator size="large" />
            {slow && <Text style={{ color: t.muted }}>Waking up the server. This can take up to a minute.</Text>}
          </>
        )}
      </View>
    );
  }

  const list = (
    <View style={{ gap: 8 }}>
      <Text style={{ fontSize: 13, fontWeight: '700', color: t.muted, textTransform: 'uppercase', letterSpacing: 0.5 }}>
        Players
      </Text>
      {entries.length === 0 && (
        <Text style={{ color: t.muted, lineHeight: 20 }}>
          {canAdd ? 'No players yet. Add your first one.' : 'No players yet. A parent can add you.'}
        </Text>
      )}
      {entries.map((e) => {
        const on = current?.user.id === e.user.id && !adding;
        return (
          <Pressable
            key={e.user.id}
            onPress={() => select(e.user.id)}
            accessibilityRole="button"
            accessibilityState={{ selected: on }}
            style={({ hovered }: { pressed: boolean; hovered?: boolean }) => ({
              padding: 12,
              borderRadius: 10,
              backgroundColor: on ? '#1971c2' : hovered ? t.chip : t.surface,
              borderWidth: 1,
              borderColor: on ? '#1971c2' : t.grid,
            })}
          >
            <Text style={{ fontSize: 16, fontWeight: '600', color: on ? '#fff' : t.heading }}>{fullName(e.user)}</Text>
            <Text style={{ fontSize: 13, color: on ? '#d0ebff' : t.muted, marginTop: 2 }}>
              {e.label}
            </Text>
          </Pressable>
        );
      })}
      {canAdd && (
        <Button
          label="+ Add a youth player"
          kind={adding ? 'primary' : 'secondary'}
          onPress={() => {
            setAdding(true);
            setNote(null);
          }}
        />
      )}
    </View>
  );

  let detail = null;
  if (adding) {
    detail = (
      <Card title="Add a youth player">
        <YouthForm
          onCancel={() => setAdding(false)}
          onSaved={(next, id) => {
            changed(next);
            setAdding(false);
            setSelected(id);
            setSection('account');
          }}
        />
      </Card>
    );
  } else if (current) {
    const player: Player = { id: String(current.user.id), name: fullName(current.user) };
    const me = current.user.id === user.id;
    const youth = current.user.type === 'youth';
    const hasStats = !youth && (!me || hasRole(user, 'player') || data.stats.some((s) => s.playerId === user.id));
    // Youth players' stats and heat maps aren't shown on the website.
    const sections: { key: Section; label: string }[] = [
      ...(me || youth ? [{ key: 'account' as const, label: 'Account' }] : []),
      ...(hasStats ? [{ key: 'stats' as const, label: 'Stats' }, { key: 'heat' as const, label: 'Heat map' }] : []),
    ];
    const shown = sections.some((s) => s.key === section) ? section : sections[0]?.key;
    detail = (
      <View style={{ gap: 12 }}>
        {!wide && listed && (
          <Pressable onPress={() => setSelected(null)} accessibilityRole="button">
            <Text style={{ color: t.accent }}>‹ All players</Text>
          </Pressable>
        )}
        <Text style={{ fontSize: 26, fontWeight: '800', color: t.heading }}>{player.name}</Text>
        {sections.length > 1 && <Choice options={sections} value={shown!} onChange={setSection} />}
        {!shown && <Text style={{ color: t.muted, lineHeight: 20 }}>Stats and heat maps aren't shown for youth players.</Text>}
        {shown === 'stats' && (
          <StatsScreen players={[player]} shots={records!.shots} freeThrows={records!.freeThrows} rebounds={records!.rebounds} />
        )}
        {shown === 'heat' && (
          <View style={{ height: 760, maxWidth: 520 }}>
            <HeatMapScreen
              players={[player]}
              shots={records!.shots}
              selected={player.id}
              setSelected={() => {}}
              rotation={rotation}
              rotateCourt={() => setRotation((r) => ((r + 90) % 360) as Rotation)}
            />
          </View>
        )}
        {shown === 'account' && me && <YourAccount user={user} onUserChanged={onUserChanged} />}
        {shown === 'account' && current.link && <ManageYouth youth={current.user} link={current.link} onChanged={changed} />}
      </View>
    );
  }

  const showList = listed && (wide || (!current && !adding));
  return (
    <View style={{ flexDirection: wide ? 'row' : 'column', gap: 24, alignItems: 'flex-start' }}>
      {showList && <View style={{ width: wide ? 280 : '100%' }}>{list}</View>}
      {detail && (
        <View style={{ flex: 1, width: wide ? undefined : '100%', minWidth: 0 }}>
          <Message text={note} kind="success" />
          {detail}
        </View>
      )}
    </View>
  );
}
