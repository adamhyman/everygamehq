// The Drills and Conditioning tabs on Practice: one sport's drills, each with a drawing and how it's done. Pick a kind
// of drill, then a drill, then record how many sets the player did on a day.
import { useState } from 'react';
import { Pressable, Text, View, useWindowDimensions } from 'react-native';

import { DrillPicture } from '../components/DrillPicture';
import { formatDate, startOfDay } from '../dates';
import { DRILL_CATEGORIES, DRILLS, type Drill, type DrillCategory, type DrillTab } from '../drills';
import { SPORTS, type Sport } from '../sports';
import { font, radius, useTheme } from '../theme';
import { api, fullName, type ApiDrillSession, type ApiUser, type SyncData } from './api';
import { Button, Card, confirm, DayField, Field, timeOnDay } from './ui';

// Records made here are new to the server, so they're sent with a made-up clientId.
const newClientId = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 8);

const setsText = (sets: number) => `${sets} set${sets === 1 ? '' : 's'}`;

export function DrillsPractice({
  tab,
  sport,
  player,
  you,
  sessions,
  save,
  busy,
}: {
  tab: DrillTab;
  sport: Sport;
  player: ApiUser;
  you: boolean;
  // This player's drill sessions in this sport.
  sessions: ApiDrillSession[];
  save: (changes: Parameters<typeof api.save>[0], message?: string | null) => Promise<SyncData | null>;
  busy: boolean;
}) {
  const { t } = useTheme();
  const { width } = useWindowDimensions();
  const [categoryKey, setCategoryKey] = useState<DrillCategory | null>(null);
  const [drillId, setDrillId] = useState<string | null>(null);
  const [day, setDay] = useState(() => startOfDay(Date.now()));
  const [sets, setSets] = useState('');

  const inCategory = (key: DrillCategory) => DRILLS.filter((d) => d.sports.includes(sport) &&d.category === key);
  // Only the kinds this sport has drills for.
  const categories = DRILL_CATEGORIES.filter((c) => c.tab === tab && inCategory(c.key).length);
  const category = categories.find((c) => c.key === categoryKey);
  const drill = DRILLS.find((d) => d.id === drillId);
  const total = (d: Drill) => sessions.filter((s) => s.drill === d.id).reduce((sum, s) => sum + s.sets, 0);
  const setsOk = /^\d+$/.test(sets) && Number(sets) > 0 && Number(sets) <= 1000;
  const whose = you ? 'you' : player.firstName || fullName(player);

  const open = (id: string | null) => {
    setDrillId(id);
    setDay(startOfDay(Date.now()));
    setSets('');
  };

  const record = async () => {
    if (!drill || !setsOk) return;
    const date = timeOnDay(day);
    const saved = await save(
      {
        drillSessions: [
          { clientId: newClientId(), playerId: player.id, sport, drill: drill.id, sets: Number(sets), date, updatedAt: Date.now() },
        ],
      },
      `Saved ${setsText(Number(sets))} of ${drill.name} on ${formatDate(date)} for ${whose}.`,
    );
    if (saved) setSets('');
  };

  const remove = async (s: ApiDrillSession) => {
    if (!(await confirm(`Delete ${setsText(s.sets)} from ${formatDate(s.date)}?`, 'Delete'))) return;
    await save({ drillSessions: [{ id: s.id, updatedAt: Date.now(), deleted: true }] });
  };

  const body = { color: t.mutedStrong, lineHeight: 22 };

  if (drill) {
    const history = sessions.filter((s) => s.drill === drill.id).sort((a, b) => b.date - a.date);
    return (
      <Card title={drill.name}>
        <View style={{ flexDirection: 'row', marginBottom: 12 }}>
          <Button label={`‹ ${category?.label ?? 'Back'}`} kind="secondary" onPress={() => open(null)} />
        </View>
        <View style={{ flexDirection: width >= 700 ? 'row' : 'column', gap: 20 }}>
          <DrillPicture drill={drill.id} width={Math.min(width - 72, 320)} />
          <View style={{ flex: 1, gap: 10 }}>
            <Text style={body}>{drill.description}</Text>
            <Text style={{ color: t.text, fontWeight: '700' }}>One set: {drill.set}</Text>
            {drill.steps.map((step, i) => (
              <View key={step} style={{ flexDirection: 'row', gap: 8 }}>
                <Text style={{ color: t.muted, fontWeight: '700', width: 18 }}>{i + 1}.</Text>
                <Text style={[body, { flex: 1 }]}>{step}</Text>
              </View>
            ))}
          </View>
        </View>

        <View style={{ borderTopWidth: 1, borderTopColor: t.grid, marginTop: 20, paddingTop: 16 }}>
          <Text style={{ fontSize: font.md, fontWeight: '700', color: t.heading, marginBottom: 12 }}>
            How many sets did {whose} do?
          </Text>
          <DayField day={day} onChange={setDay} />
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'flex-end', columnGap: 8, marginTop: 12 }}>
            <View style={{ maxWidth: 220, flexGrow: 1 }}>
              <Field label="Sets" value={sets} onChangeText={setSets} keyboardType="number-pad" placeholder="0" onSubmitEditing={record} />
            </View>
            <View style={{ marginBottom: 12 }}>
              <Button label="Save" onPress={record} busy={busy} disabled={!setsOk} />
            </View>
          </View>
          {sets !== '' && !setsOk && <Text style={{ color: t.dangerSolid, marginBottom: 8 }}>Enter a number of sets from 1 to 1000.</Text>}
        </View>

        <Text style={{ color: t.mutedStrong, fontWeight: '600', marginTop: 8 }}>
          {history.length ? `Total: ${setsText(total(drill))}` : `No sets recorded yet.`}
        </Text>
        {history.map((s) => (
          <View key={s.id} style={{ flexDirection: 'row', alignItems: 'center', paddingVertical: 8, borderTopWidth: 1, borderTopColor: t.grid }}>
            <Text style={{ flex: 1, color: t.text }}>{formatDate(s.date)}</Text>
            <Text style={{ color: t.text }}>{setsText(s.sets)}</Text>
            <Pressable
              onPress={() => remove(s)}
              hitSlop={8}
              accessibilityRole="button"
              accessibilityLabel={`Delete ${setsText(s.sets)} from ${formatDate(s.date)}`}
              style={{ paddingLeft: 14 }}
            >
              <Text style={{ color: t.muted }}>✕</Text>
            </Pressable>
          </View>
        ))}
      </Card>
    );
  }

  const allLabel = tab === 'drills' ? '‹ All drills' : '‹ All conditioning';
  const pad = Math.min(width, 860) - 32;

  if (!categories.length) {
    return (
      <Card title={`${SPORTS[sport].name} ${tab}: coming soon`}>
        <Text style={body}>We're still putting together {SPORTS[sport].name.toLowerCase()} {tab}.</Text>
      </Card>
    );
  }

  // First, a big button for each kind of drill: two across on a phone, more on a wider screen.
  if (!category) {
    const columns = width < 600 ? 2 : categories.length % 3 === 0 ? 3 : categories.length >= 4 && width >= 860 ? 4 : 2;
    const tile = (pad - (columns - 1) * 12) / columns;
    return (
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 12 }}>
        {categories.map((c) => {
          const drills = inCategory(c.key);
          const done = drills.reduce((sum, d) => sum + total(d), 0);
          return (
            <Pressable
              key={c.key}
              onPress={() => setCategoryKey(c.key)}
              accessibilityRole="button"
              accessibilityLabel={c.label}
              style={({ pressed }) => ({
                width: tile,
                backgroundColor: t.surface,
                borderRadius: radius.xl,
                borderWidth: 2,
                borderColor: t.grid,
                padding: 14,
                gap: 8,
                opacity: pressed ? 0.8 : 1,
              })}
            >
              {drills[0] && <DrillPicture drill={drills[0].id} width={tile - 32} />}
              <Text style={{ color: t.heading, fontWeight: '800', fontSize: font.xl }}>{c.label}</Text>
              <Text style={{ color: t.muted }}>
                {drills.length} drill{drills.length === 1 ? '' : 's'}
                {done ? ` · ${setsText(done)} done` : ''}
              </Text>
            </Pressable>
          );
        })}
      </View>
    );
  }

  // Then the drills of that kind: two across on a phone, more on a wider screen.
  const columns = width >= 860 ? 4 : width >= 600 ? 3 : 2;
  const tile = (pad - (columns - 1) * 12) / columns;
  return (
    <View style={{ gap: 10 }}>
      <View style={{ flexDirection: 'row' }}>
        <Button label={allLabel} kind="secondary" onPress={() => setCategoryKey(null)} />
      </View>
      <Text style={{ fontSize: font.lg, fontWeight: '700', color: t.heading }}>{category.label}</Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 12 }}>
        {inCategory(category.key).map((d) => {
          const done = total(d);
          return (
            <Pressable
              key={d.id}
              onPress={() => open(d.id)}
              accessibilityRole="button"
              accessibilityLabel={d.name}
              style={({ pressed }) => ({
                width: tile,
                backgroundColor: t.surface,
                borderRadius: radius.lg,
                borderWidth: 1,
                borderColor: t.grid,
                padding: 10,
                gap: 6,
                opacity: pressed ? 0.8 : 1,
              })}
            >
              <DrillPicture drill={d.id} width={tile - 22} />
              <Text style={{ color: t.heading, fontWeight: '700' }}>{d.name}</Text>
              <Text style={{ color: t.muted, fontSize: font.sm }}>{done ? `${setsText(done)} done` : d.set}</Text>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}
