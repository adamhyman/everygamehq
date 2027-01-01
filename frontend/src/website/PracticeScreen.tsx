// Practice on the website. Pick a sport, if your players play more than one, then a player. Shooting (not for soccer): pick a place, tap a spot on the court, then tap Make or Miss for
// each shot; its Analytics page shows shooting results over time, as in the app's Practice Charts. Drills and
// Conditioning: pick a drill, see how it's done, and record how many sets. Game stats: the stats and heat map from
// games recorded in the app. Coaches and parents record for their youth players; players record for themselves.
// Workouts are still to come.
import { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, Pressable, Text, View } from 'react-native';

import { DEFAULT_COLORS } from '../court/colors';
import { type Rotation } from '../court/geometry';
import { PracticeCourt } from '../court/PracticeCourt';
import { formatDate, startOfDay } from '../dates';
import { practiceLine, practiceShots } from '../practice';
import { PracticeChartsScreen } from '../screens/PracticeChartsScreen';
import { SPORTS, type Sport } from '../sports';
import { font, radius, useTheme } from '../theme';
import { activeSports, api, ApiError, fullName, hasBeta, hasRole, type ApiPracticeSession, type ApiUser, type SyncData } from './api';
import { DrillsPractice } from './DrillsPractice';
import { GameStats } from './GameStats';
import { Button, Card, Choice, confirm, DayField, Field, Message, timeOnDay } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

// Records made here are new to the server, so they're sent with a made-up clientId.
const newClientId = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 8);

type Tab = 'shooting' | 'drills' | 'conditioning' | 'workouts' | 'stats';

// A tab with `sports` is only shown for those sports.
const TABS: { key: Tab; label: string; sports?: Sport[] }[] = [
  { key: 'shooting', label: 'Shooting', sports: ['basketball'] },
  { key: 'drills', label: 'Drills' },
  { key: 'conditioning', label: 'Conditioning', sports: ['basketball', 'soccer', 'karate', 'krav_maga'] },
  { key: 'workouts', label: 'Workouts' },
  { key: 'stats', label: 'Game stats', sports: ['basketball'] },
];

// The pages under Shooting: recording shots, and seeing how they've gone over time.
type ShootingPage = 'record' | 'analytics';

const SHOOTING_PAGES: { key: ShootingPage; label: string }[] = [
  { key: 'record', label: 'Record shots' },
  { key: 'analytics', label: 'Analytics' },
];

// Shown when naming a custom shot, for sports with shots.
const SHOT_EXAMPLES: Partial<Record<Sport, string>> = {
  basketball: 'Left-hand floater',
  soccer: 'Penalty kick',
};

// What the tabs that aren't built yet will hold.
const COMING_SOON: Partial<Record<Tab, string>> = {
  workouts: 'Saved lists of shooting, drills, and conditioning to do together, which coaches can give to their players.',
};

// playerId: a player to open it on, as Home's cards do with /practice?player=<id>.
export function PracticeScreen({ user, playerId: startPlayer = null }: { user: ApiUser; playerId?: number | null }) {
  const { t } = useTheme();
  const [data, setData] = useState<SyncData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [tabKey, setTab] = useState<Tab>('shooting');
  const [shootingPage, setShootingPage] = useState<ShootingPage>('record');
  const [playerId, setPlayerId] = useState<number | null>(startPlayer);
  const [sportKey, setSportKey] = useState<Sport | null>(null);
  const [locationId, setLocationId] = useState<number | null>(null);
  const [shot, setShot] = useState<string | null>(null);
  const [rotation, setRotation] = useState<Rotation>(180);
  // This round's shots, not saved yet: true for a make.
  const [taps, setTaps] = useState<boolean[]>([]);
  // The name being typed for a new location or custom shot; null when not adding one.
  const [newLocation, setNewLocation] = useState<string | null>(null);
  const [newShot, setNewShot] = useState<string | null>(null);
  // Results typed in all at once, like the app's Add results; null when the form is closed.
  const [entry, setEntry] = useState<{ day: number; made: string; attempts: string } | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      setData((await api.load()).changes);
    } catch (e) {
      setError(errorText(e));
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  // You, if you play, then your children and the players you coach now: everyone else the server sends.
  const players = useMemo(() => {
    if (!data) return [];
    const theirs = data.users.filter((u) => u.id !== user.id).sort((a, b) => fullName(a).localeCompare(fullName(b)));
    const me = hasRole(user, 'player') || user.type === 'youth' ? [data.users.find((u) => u.id === user.id) ?? user] : [];
    return [...me, ...theirs];
  }, [data, user]);

  // A player's sports that you see too: only people with the multi-sport beta see anything but basketball.
  const sportsOf = (p: ApiUser): Sport[] => {
    const shared = activeSports(p).filter((s) => s === 'basketball' || hasBeta(user, 'multisport'));
    return shared.length ? shared : ['basketball'];
  };
  // Every sport any of the players plays, then the players who play the one picked.
  const sports = (Object.keys(SPORTS) as Sport[]).filter((s) => players.some((p) => sportsOf(p).includes(s)));
  const chosen = players.find((p) => p.id === playerId);
  const sport = sportKey && sports.includes(sportKey) ? sportKey : (chosen && sportsOf(chosen)[0]) ?? sports[0] ?? 'basketball';
  const inSport = players.filter((p) => sportsOf(p).includes(sport));
  const tabs = TABS.filter((x) => !x.sports || x.sports.includes(sport));
  const tab = tabs.some((x) => x.key === tabKey) ? tabKey : tabs[0].key;
  const player = inSport.find((p) => p.id === playerId) ?? inSport[0];
  const spots = practiceShots(sport);
  const locations = (data?.practiceLocations ?? [])
    .filter((l) => l.playerId === player?.id && l.sport === sport)
    .sort((a, b) => a.name.localeCompare(b.name));
  const location = locations.find((l) => l.id === locationId) ?? locations[0];
  const here = (data?.practiceSessions ?? []).filter((s) => s.locationId === location?.id);
  const shotOptions = [...spots, ...(location?.customShots ?? [])];
  const current = shotOptions.find((s) => s.id === shot);
  const history = current ? here.filter((s) => s.shot === current.id).sort((a, b) => b.date - a.date) : [];
  const practiced = shotOptions.filter((s) => here.some((x) => x.shot === s.id));
  const made = taps.filter(Boolean).length;
  const entryComplete = !!entry && /^\d+$/.test(entry.made) && /^\d+$/.test(entry.attempts);
  const entryTooMany = entryComplete && Number(entry.made) > Number(entry.attempts);
  const canSaveEntry = entryComplete && Number(entry.attempts) > 0 && !entryTooMany;

  // The app's charts use text ids.
  const chartLocations = useMemo(
    () => locations.map((l) => ({ id: String(l.id), name: l.name, customShots: l.customShots })),
    [data, player?.id, sport],
  );
  const chartSessions = useMemo(
    () =>
      (data?.practiceSessions ?? [])
        .filter((s) => s.playerId === player?.id && s.sport === sport)
        .map((s) => ({ id: String(s.id), locationId: String(s.locationId), shot: s.shot, made: s.made, attempts: s.attempts, date: s.date })),
    [data, player?.id, sport],
  );

  // Changing player, sport, place, or spot would put this round's shots in the wrong place, so ask first.
  const leaveRound = async (next: () => void) => {
    if (taps.length && !(await confirm(`Throw away ${taps.length} unsaved shot${taps.length === 1 ? '' : 's'}?`, 'Throw away'))) return;
    setTaps([]);
    setEntry(null);
    setNote(null);
    next();
  };

  const save = async (changes: Parameters<typeof api.save>[0], message: string | null = null) => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.save(changes);
      if (res.rejected.length) {
        setError(res.rejected[0].reason);
        return null;
      }
      setData(res.changes);
      setNote(message);
      return res.changes;
    } catch (e) {
      setError(errorText(e));
      return null;
    } finally {
      setBusy(false);
    }
  };

  const addLocation = async () => {
    const name = newLocation?.trim();
    if (!name || !player) return;
    const clientId = newClientId();
    const saved = await save({ practiceLocations: [{ clientId, playerId: player.id, sport, name, customShots: [], updatedAt: Date.now() }] });
    if (!saved) return;
    setNewLocation(null);
    setLocationId(saved.practiceLocations.find((l) => l.clientId === clientId)?.id ?? null);
    setShot(null);
  };

  const addCustomShot = async () => {
    const name = newShot?.trim();
    if (!name || !location) return;
    const id = newClientId();
    const customShots = [...location.customShots, { id, name }];
    const saved = await save({
      practiceLocations: [{ id: location.id, playerId: location.playerId, name: location.name, customShots, updatedAt: Date.now() }],
    });
    if (!saved) return;
    setNewShot(null);
    setShot(id);
  };

  const saveRound = async () => {
    if (!location || !current || !taps.length) return;
    const now = Date.now();
    const saved = await save(
      { practiceSessions: [{ clientId: newClientId(), locationId: location.id, shot: current.id, made, attempts: taps.length, date: now, updatedAt: now }] },
      `Saved ${made} of ${taps.length} from ${current.name} for ${player.id === user.id ? 'you' : player.firstName || fullName(player)}.`,
    );
    if (saved) setTaps([]);
  };

  const saveEntry = async () => {
    if (!entry || !canSaveEntry || !location || !current) return;
    const now = Date.now();
    const date = timeOnDay(entry.day);
    const saved = await save(
      {
        practiceSessions: [
          { clientId: newClientId(), locationId: location.id, shot: current.id, made: Number(entry.made), attempts: Number(entry.attempts), date, updatedAt: now },
        ],
      },
      `Saved ${entry.made} of ${entry.attempts} from ${current.name} on ${formatDate(date)} for ${player.id === user.id ? 'you' : player.firstName || fullName(player)}.`,
    );
    if (saved) setEntry(null);
  };

  const deleteSession = async (s: ApiPracticeSession) => {
    if (!(await confirm(`Delete ${practiceLine([s])} from ${formatDate(s.date)}?`, 'Delete'))) return;
    await save({ practiceSessions: [{ id: s.id, updatedAt: Date.now(), deleted: true }] });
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
          <ActivityIndicator size="large" />
        )}
      </View>
    );
  }

  const label = { color: t.mutedStrong, fontWeight: '600' as const, marginBottom: 6 };
  const body = { color: t.mutedStrong, lineHeight: 20 };

  return (
    <View style={{ maxWidth: 860, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Text style={{ fontSize: font.xxl, fontWeight: '800', color: t.heading }}>Practice</Text>
      {!player ? (
        <Card>
          <Text style={body}>No players yet. Add a youth player on your Account page, then record their practice here.</Text>
        </Card>
      ) : (
        <>
          <Message text={error} />
          <Message text={note} kind="success" />
          {sports.length > 1 && (
            <View>
              <Text style={label}>Sport</Text>
              <Choice
                options={sports.map((s) => ({ key: s, label: SPORTS[s].name }))}
                value={sport}
                onChange={(key) =>
                  leaveRound(() => {
                    setSportKey(key as Sport);
                    setLocationId(null);
                    setShot(null);
                  })
                }
              />
            </View>
          )}
          <View>
            <Text style={label}>Player</Text>
            <Choice
              options={inSport.map((p) => ({ key: String(p.id), label: p.id === user.id ? 'You' : fullName(p) }))}
              value={String(player.id)}
              onChange={(key) =>
                leaveRound(() => {
                  setPlayerId(Number(key));
                  setLocationId(null);
                  setShot(null);
                })
              }
            />
          </View>
          <Choice options={tabs} value={tab} onChange={setTab} />
          {tab === 'shooting' && <Choice options={SHOOTING_PAGES} value={shootingPage} onChange={setShootingPage} />}
          {COMING_SOON[tab] ? (
            <Card title={`${TABS.find((x) => x.key === tab)!.label}: coming soon`}>
              <Text style={body}>{COMING_SOON[tab]}</Text>
            </Card>
          ) : tab === 'stats' ? (
            <GameStats key={player.id} player={player} stats={data.stats.filter((s) => s.playerId === player.id)} />
          ) : tab === 'drills' || tab === 'conditioning' ? (
            <DrillsPractice
              key={`${player.id}-${sport}-${tab}`}
              tab={tab}
              sport={sport}
              player={player}
              you={player.id === user.id}
              sessions={(data.drillSessions ?? []).filter((s) => s.playerId === player.id && s.sport === sport)}
              save={save}
              busy={busy}
            />
          ) : shootingPage === 'analytics' ? (
            <View style={{ height: 900 }}>
              <PracticeChartsScreen
                locations={chartLocations}
                sessions={chartSessions}
                selected={location ? String(location.id) : null}
                setSelected={(id) => setLocationId(Number(id))}
              />
            </View>
          ) : (
            <>
            <View>
              <Text style={label}>Where</Text>
              {locations.length > 0 && (
                <Choice
                  options={locations.map((l) => ({ key: String(l.id), label: l.name }))}
                  value={String(location?.id)}
                  onChange={(key) =>
                    leaveRound(() => {
                      setLocationId(Number(key));
                      setShot(null);
                    })
                  }
                />
              )}
              {newLocation === null ? (
                <Button label="+ Add a location" kind="secondary" onPress={() => setNewLocation('')} />
              ) : (
                <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'flex-end', columnGap: 8 }}>
                  <Field label="New location" value={newLocation} onChangeText={setNewLocation} placeholder="e.g. Home driveway" autoFocus onSubmitEditing={addLocation} />
                  <View style={{ flexDirection: 'row', gap: 8, marginBottom: 12 }}>
                    <Button label="Add" onPress={addLocation} busy={busy} disabled={!newLocation.trim()} />
                    <Button label="Cancel" kind="secondary" onPress={() => setNewLocation(null)} />
                  </View>
                </View>
              )}
            </View>

            {!location ? (
              <Text style={body}>Add a location, like "Home driveway" or "School court", to get started.</Text>
            ) : (
              <>
                {spots.length > 0 && (
                  <View style={{ alignItems: 'center', gap: 10 }}>
                    <PracticeCourt
                      colors={DEFAULT_COLORS}
                      rotation={rotation}
                      selected={shot}
                      onSelect={(id) => leaveRound(() => setShot((prev) => (prev === id ? null : id)))}
                    />
                    <Button label="Rotate court" kind="secondary" onPress={() => setRotation((r) => ((r + 90) % 360) as Rotation)} />
                  </View>
                )}
                <View>
                  <Text style={label}>{spots.length ? 'Or pick a shot' : 'Shot'}</Text>
                  {shotOptions.length > 0 && (
                    <Choice
                      options={shotOptions.map((s) => ({ key: s.id, label: s.name }))}
                      value={shot ?? ''}
                      onChange={(id) => leaveRound(() => setShot(id))}
                    />
                  )}
                  {newShot === null ? (
                    <Button label="+ Custom shot" kind="secondary" onPress={() => setNewShot('')} />
                  ) : (
                    <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'flex-end', columnGap: 8 }}>
                      <Field label="Custom shot" value={newShot} onChangeText={setNewShot} placeholder={`e.g. ${SHOT_EXAMPLES[sport]}`} autoFocus onSubmitEditing={addCustomShot} />
                      <View style={{ flexDirection: 'row', gap: 8, marginBottom: 12 }}>
                        <Button label="Add" onPress={addCustomShot} busy={busy} disabled={!newShot.trim()} />
                        <Button label="Cancel" kind="secondary" onPress={() => setNewShot(null)} />
                      </View>
                    </View>
                  )}
                </View>

                {current ? (
                  <Card title={current.name}>
                    <Text style={[body, { marginBottom: 12 }]}>
                      {location.name} · Total {practiceLine(history)}
                    </Text>
                    <View style={{ flexDirection: 'row', gap: 12 }}>
                      <ShotButton label="Make" color="#2f9e44" onPress={() => setTaps((prev) => [...prev, true])} />
                      <ShotButton label="Miss" color="#e03131" onPress={() => setTaps((prev) => [...prev, false])} />
                    </View>
                    <Text style={{ fontSize: font.xl, fontWeight: '800', color: t.heading, textAlign: 'center', marginVertical: 12 }}>
                      {taps.length ? `${made} of ${taps.length} (${Math.round((100 * made) / taps.length)}%)` : 'Tap Make or Miss for each shot'}
                    </Text>
                    {taps.length > 0 && (
                      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 8 }}>
                        <Button label={`Save ${taps.length} shot${taps.length === 1 ? '' : 's'}`} onPress={saveRound} busy={busy} />
                        <Button label="Undo last" kind="secondary" onPress={() => setTaps((prev) => prev.slice(0, -1))} />
                      </View>
                    )}
                    {entry === null ? (
                      <View style={{ flexDirection: 'row', marginBottom: 8 }}>
                        <Button
                          label="+ Add results"
                          kind="secondary"
                          onPress={() => {
                            setNote(null);
                            setEntry({ day: startOfDay(Date.now()), made: '', attempts: '' });
                          }}
                        />
                      </View>
                    ) : (
                      <View style={{ borderTopWidth: 1, borderTopColor: t.grid, paddingTop: 12, marginBottom: 8 }}>
                        <DayField day={entry.day} onChange={(day) => setEntry({ ...entry, day })} />
                        <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 8, marginTop: 12 }}>
                          <Field
                            label="Made"
                            value={entry.made}
                            onChangeText={(made) => setEntry({ ...entry, made })}
                            keyboardType="number-pad"
                            placeholder="0"
                            autoFocus
                          />
                          <Field
                            label="Attempts"
                            value={entry.attempts}
                            onChangeText={(attempts) => setEntry({ ...entry, attempts })}
                            keyboardType="number-pad"
                            placeholder="0"
                            onSubmitEditing={saveEntry}
                          />
                        </View>
                        {entryTooMany && <Text style={{ color: t.dangerSolid, marginBottom: 8 }}>Made can't be more than attempts.</Text>}
                        <View style={{ flexDirection: 'row', gap: 8 }}>
                          <Button label="Save" onPress={saveEntry} busy={busy} disabled={!canSaveEntry} />
                          <Button label="Cancel" kind="secondary" onPress={() => setEntry(null)} />
                        </View>
                      </View>
                    )}
                    {history.length === 0 && <Text style={{ color: t.muted, marginTop: 8 }}>No results yet at {location.name}.</Text>}
                    {history.map((s) => (
                      <View
                        key={s.id}
                        style={{ flexDirection: 'row', alignItems: 'center', paddingVertical: 8, borderTopWidth: 1, borderTopColor: t.grid }}
                      >
                        <Text style={{ flex: 1, color: t.text }}>{formatDate(s.date)}</Text>
                        <Text style={{ color: t.text }}>{practiceLine([s])}</Text>
                        <Pressable
                          onPress={() => deleteSession(s)}
                          hitSlop={8}
                          accessibilityRole="button"
                          accessibilityLabel={`Delete result from ${formatDate(s.date)}`}
                          style={{ paddingLeft: 14 }}
                        >
                          <Text style={{ color: t.muted }}>✕</Text>
                        </Pressable>
                      </View>
                    ))}
                  </Card>
                ) : (
                  <Card title={location.name}>
                    {practiced.length === 0 && (
                      <Text style={body}>
                        {spots.length
                          ? 'Tap a spot on the court or pick a shot to record makes and misses.'
                          : `Add a shot, like "${SHOT_EXAMPLES[sport]}", to record makes and misses.`}
                      </Text>
                    )}
                    {practiced.map((s) => (
                      <Pressable
                        key={s.id}
                        onPress={() => setShot(s.id)}
                        style={{ flexDirection: 'row', paddingVertical: 8, borderTopWidth: 1, borderTopColor: t.grid }}
                      >
                        <Text style={{ flex: 1, color: t.text }}>{s.name}</Text>
                        <Text style={{ color: t.text }}>{practiceLine(here.filter((x) => x.shot === s.id))}</Text>
                      </Pressable>
                    ))}
                  </Card>
                )}
              </>
            )}
            </>
          )}
        </>
      )}
    </View>
  );
}

function ShotButton({ label, color, onPress }: { label: string; color: string; onPress: () => void }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      style={({ pressed }) => ({ flex: 1, backgroundColor: color, opacity: pressed ? 0.75 : 1, borderRadius: radius.lg, paddingVertical: 20, alignItems: 'center' })}
    >
      <Text style={{ color: '#fff', fontSize: font.xl, fontWeight: '800' }}>{label}</Text>
    </Pressable>
  );
}
