// A coach's schedule: their locations, weekly hours that repeat (optionally at one or more locations), changes for single
// dates, events like clinics, and holidays off.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ActivityIndicator, Image, Linking, Modal, PixelRatio, Platform, Pressable, Text, View, type ImageSourcePropType } from 'react-native';

import { SPORTS, type Sport } from '../sports';
import { useTheme } from '../theme';
import {
  activeSports,
  agesLabel,
  api,
  ApiError,
  showDate,
  spotsLabel,
  toIsoDate,
  typeDate,
  USERNAME_RULES,
  validUsername,
  type ApiUser,
  type CoachSchedule,
  type CalendarDay,
  type CoachEvent,
  type CoachLocation,
  type EventSignup,
  type HolidayOption,
  type Ranges,
} from './api';
import { Button, Card, Checkbox, Choice, confirm, copy, Field, Message } from './ui';

// The grid shows half hours from 5 AM to 11 PM.
const FIRST_MINUTE = 5 * 60;
const STEP = 30;
const ROWS = (23 * 60 - FIRST_MINUTE) / STEP;

export const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
export const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

const ANY_COLOR = '#2f9e44';

type Section = 'mine' | 'calendar' | 'events' | 'locations';

// The app on Android, or the website in a browser on an Android phone.
const ON_ANDROID = Platform.OS === 'android' || (Platform.OS === 'web' && /android/i.test(navigator.userAgent));

// Searches for an address, which is added to the end. Both work in a browser and open the maps app on phones that have it.
// Android has no Apple Maps app, so it only gets Google Maps.
// Logos drawn at 29 x 30. Each comes at exactly 1, 2, and 3 times that, since browsers blur an image they shrink
// a lot (phones don't), so the screen gets the copy that matches its pixels.
const LOGO_SCALE = Math.min(3, Math.max(1, Math.round(PixelRatio.get()))) - 1;
const MAP_LINKS: { label: string; url: string; icon: ImageSourcePropType }[] = [
  {
    label: 'Google Maps',
    url: 'https://www.google.com/maps/search/?api=1&query=',
    icon: [
      require('../../assets/maps/google-maps-1x.png'),
      require('../../assets/maps/google-maps-2x.png'),
      require('../../assets/maps/google-maps-3x.png'),
    ][LOGO_SCALE],
  },
  ...(ON_ANDROID
    ? []
    : [
        {
          label: 'Apple Maps',
          url: 'https://maps.apple.com/?q=',
          icon: [
            require('../../assets/maps/apple-maps-1x.png'),
            require('../../assets/maps/apple-maps-2x.png'),
            require('../../assets/maps/apple-maps-3x.png'),
          ][LOGO_SCALE],
        },
      ]),
];

/** Google Maps and Apple Maps links for an address. */
export function MapLinks({ address }: { address: string }) {
  const { t } = useTheme();
  return (
    <View style={{ flexDirection: 'row', gap: 16, marginTop: 4 }}>
      {MAP_LINKS.map(({ label, url, icon }) => (
        <Pressable
          key={label}
          accessibilityRole="link"
          accessibilityLabel={`Open in ${label}`}
          onPress={() => Linking.openURL(url + encodeURIComponent(address))}
          style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}
        >
          <Image source={icon} style={{ width: 29, height: 30 }} accessibilityIgnoresInvertColors />
          <Text style={{ color: t.accent }}>{label}</Text>
        </Pressable>
      ))}
    </View>
  );
}

// The calendar holds everything about when the coach is available: dates, weekly hours, and days off.
const SECTIONS: { key: Section; label: string }[] = [
  { key: 'calendar', label: 'Availability' },
  { key: 'events', label: 'Events' },
  { key: 'locations', label: 'Locations' },
];

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

type Note = { text: string; kind: 'error' | 'success' } | null;

// Where a time is: sorted location ids, any of which works. Empty means any location.
type Places = number[];

const samePlaces = (a: Places, b: Places) => a.join() === b.join();

// Each half-hour row that's available, and where.
type Cells = Map<number, Places>;

function cellsFrom(ranges: Ranges): Cells {
  const cells: Cells = new Map();
  for (let row = 0; row < ROWS; row++) {
    const start = FIRST_MINUTE + row * STEP;
    const range = ranges.find(([s, e]) => s <= start && start + STEP <= e);
    if (range) cells.set(row, range[2] ?? []);
  }
  return cells;
}

function rangesFrom(cells: Cells): Ranges {
  const ranges: Ranges = [];
  for (const row of [...cells.keys()].sort((a, b) => a - b)) {
    const start = FIRST_MINUTE + row * STEP;
    const places = cells.get(row) ?? [];
    const last = ranges[ranges.length - 1];
    if (last && last[1] === start && samePlaces(last[2] ?? [], places)) last[1] = start + STEP;
    else ranges.push(places.length ? [start, start + STEP, places] : [start, start + STEP]);
  }
  return ranges;
}

export function timeLabel(minutes: number, short = false) {
  const h = Math.floor(minutes / 60) % 24;
  const m = minutes % 60;
  const hour = h % 12 || 12;
  const half = h < 12 ? (short ? 'a' : ' AM') : short ? 'p' : ' PM';
  return m || !short ? `${hour}:${String(m).padStart(2, '0')}${half}` : `${hour}${half}`;
}

/** Minutes after midnight from text like "2pm", "2:30 PM", or "14:00". Null if it isn't a time. */
export function parseTime(text: string) {
  const m = text.trim().toLowerCase().replace(/\s+/g, '').replace(/\./g, '').match(/^(\d{1,2})(?::(\d{2}))?(am?|pm?)?$/);
  if (!m) return null;
  let hour = Number(m[1]);
  const minute = m[2] ? Number(m[2]) : 0;
  if (minute > 59) return null;
  if (m[3]) {
    if (hour < 1 || hour > 12) return null;
    hour = (hour % 12) + (m[3].startsWith('p') ? 12 : 0);
  } else if (hour > 23) {
    return null;
  }
  return hour * 60 + minute;
}

// Dates as YYYY-MM-DD, worked out in UTC so the time zone can't shift the day.
export const isoDate = (d: Date) => d.toISOString().slice(0, 10);
export const addDays = (iso: string, days: number) => isoDate(new Date(Date.parse(`${iso}T00:00:00Z`) + days * 86_400_000));
export const weekdayOf = (iso: string) => (new Date(`${iso}T00:00:00Z`).getUTCDay() + 6) % 7; // Monday is 0
export const todayIso = () => {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
};
export const longDate = (iso: string) => {
  const [y, m, d] = iso.split('-').map(Number);
  return `${['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'][weekdayOf(iso)]}, ${MONTHS[m - 1]} ${d}, ${y}`;
};

/** Colors and names for "any location" and each of the coach's locations. withSport adds each one's sport, like
 * "Roxbury Park (Soccer)", for coaches of more than one sport. */
function usePlaces(locations: CoachLocation[], withSport = false) {
  const { t } = useTheme();
  return useMemo(() => {
    const colors = new Map<number | null, string>([[null, ANY_COLOR]]);
    locations.forEach((l, i) => colors.set(l.id, t.series[i % t.series.length]));
    const names = new Map<number | null, string>([[null, 'Any location']]);
    locations.forEach((l) => names.set(l.id, withSport ? `${l.name} (${SPORTS[l.sport].name})` : l.name));
    return {
      color: (id: number | null) => colors.get(id) ?? t.muted,
      name: (id: number | null) => names.get(id) ?? 'A removed location',
    };
  }, [locations, withSport, t]);
}

function rangesLabel(ranges: Ranges, name: (id: number | null) => string, withPlace: boolean) {
  return ranges
    .map(([s, e, l]) => `${timeLabel(s)} – ${timeLabel(e)}${withPlace && l !== undefined ? ` at ${l.map(name).join(' or ')}` : ''}`)
    .join(', ');
}

/** Choose which locations clicks on the grid mark: any location, or one or more of the coach's. */
function PlacePicker({
  locations,
  brush,
  onChange,
  color,
  name,
}: {
  locations: CoachLocation[];
  brush: Places;
  onChange: (places: Places) => void;
  color: (id: number | null) => string;
  name: (id: number | null) => string;
}) {
  const { t, styles } = useTheme();
  if (locations.length === 0) return null;
  const options = [null, ...locations.map((l) => l.id)].map((id) => ({ id, name: name(id) }));
  const toggle = (id: number) =>
    onChange(brush.includes(id) ? brush.filter((b) => b !== id) : [...brush, id].sort((a, b) => a - b));
  return (
    <View style={{ marginBottom: 12 }}>
      <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 6 }}>Mark times at (pick one or more)</Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        {options.map((o) => {
          const on = o.id === null ? brush.length === 0 : brush.includes(o.id);
          return (
            <Pressable
              key={String(o.id)}
              onPress={() => (o.id === null ? onChange([]) : toggle(o.id))}
              accessibilityRole="checkbox"
              accessibilityState={{ checked: on }}
              style={[styles.chip, { flexDirection: 'row', alignItems: 'center', gap: 6 }, on && styles.chipOn]}
            >
              <View style={{ width: 12, height: 12, borderRadius: 6, backgroundColor: color(o.id), borderWidth: 1, borderColor: '#fff' }} />
              <Text style={[styles.chipText, on && styles.chipTextOn]}>{o.name}</Text>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

/** Half-hour cells, one column per day. Click a cell to mark it at the chosen location (or clear it), or drag across cells. */
function SlotGrid({
  columns,
  brush,
  color,
  onChange,
}: {
  columns: { key: string; label: string; cells: Cells }[];
  brush: Places;
  color: (id: number | null) => string;
  onChange: (key: string, cells: Cells) => void;
}) {
  const { t } = useTheme();
  // While the mouse button is down: whether cells it passes over are cleared or marked.
  const painting = useRef<{ erase: boolean } | null>(null);

  useEffect(() => {
    // Phones have no hover, so cells are tapped one at a time there.
    if (Platform.OS !== 'web') return;
    const stop = () => (painting.current = null);
    window.addEventListener('mouseup', stop);
    window.addEventListener('touchend', stop);
    return () => {
      window.removeEventListener('mouseup', stop);
      window.removeEventListener('touchend', stop);
    };
  }, []);

  const paint = (column: (typeof columns)[number], row: number, erase: boolean) => {
    const current = column.cells.get(row);
    if (erase ? current === undefined : current !== undefined && samePlaces(current, brush)) return;
    const cells = new Map(column.cells);
    if (erase) cells.delete(row);
    else cells.set(row, brush);
    onChange(column.key, cells);
  };

  return (
    <View style={{ flexDirection: 'row', userSelect: 'none' } as object}>
      <View style={{ width: 44, marginTop: 24 }}>
        {Array.from({ length: ROWS }, (_, row) => (
          <View key={row} style={{ height: 18 }}>
            {row % 2 === 0 && (
              <Text style={{ fontSize: 11, color: t.muted, marginTop: -7 }}>{timeLabel(FIRST_MINUTE + row * STEP, true)}</Text>
            )}
          </View>
        ))}
      </View>
      {columns.map((column) => (
        <View key={column.key} style={{ flex: 1, minWidth: 34 }}>
          <Text style={{ height: 24, textAlign: 'center', fontWeight: '700', color: t.heading }}>{column.label}</Text>
          {Array.from({ length: ROWS }, (_, row) => {
            const on = column.cells.has(row);
            const places = column.cells.get(row) ?? [];
            return (
              <Pressable
                key={row}
                accessibilityRole="checkbox"
                accessibilityState={{ checked: on }}
                accessibilityLabel={`${column.label} ${timeLabel(FIRST_MINUTE + row * STEP)}`}
                onPressIn={() => {
                  // Clicking a cell already marked at these locations clears it; anything else marks it.
                  const erase = on && samePlaces(places, brush);
                  painting.current = { erase };
                  paint(column, row, erase);
                }}
                onHoverIn={() => {
                  if (painting.current) paint(column, row, painting.current.erase);
                }}
                style={{
                  height: 18,
                  marginHorizontal: 1,
                  // A stripe for each location the time is at.
                  flexDirection: 'row',
                  backgroundColor: on && places.length === 0 ? color(null) : t.background,
                  borderTopWidth: 1,
                  borderTopColor: row % 2 === 0 ? t.border : t.grid,
                }}
              >
                {places.map((id) => (
                  <View key={id} style={{ flex: 1, backgroundColor: color(id) }} />
                ))}
              </Pressable>
            );
          })}
        </View>
      ))}
    </View>
  );
}

function Legend({ cells, color, name }: { cells: Cells[]; color: (id: number | null) => string; name: (id: number | null) => string }) {
  const { t } = useTheme();
  const used = [...new Set(cells.flatMap((c) => [...c.values()].flatMap((places) => (places.length ? places : [null]))))];
  if (used.length < 2 && used[0] === null) return null;
  return (
    <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 12, marginTop: 10 }}>
      {used.map((id) => (
        <View key={String(id)} style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
          <View style={{ width: 12, height: 12, borderRadius: 3, backgroundColor: color(id) }} />
          <Text style={{ color: t.mutedStrong, fontSize: 13 }}>{name(id)}</Text>
        </View>
      ))}
    </View>
  );
}

// sports are the coach's. With more than one, each location says which they coach there.
function Locations({ locations, sports, onChanged }: { locations: CoachLocation[]; sports: Sport[]; onChanged: () => void }) {
  const { t } = useTheme();
  const [editing, setEditing] = useState<number | 'new' | null>(null);
  const [name, setName] = useState('');
  const [address, setAddress] = useState('');
  const [sport, setSport] = useState<Sport>(sports[0]);
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState(false);

  const open = (location: CoachLocation | 'new') => {
    setEditing(location === 'new' ? 'new' : location.id);
    setName(location === 'new' ? '' : location.name);
    setAddress(location === 'new' ? '' : location.address);
    setSport(location === 'new' ? sports[0] : location.sport);
    setNote(null);
  };

  const run = async (action: () => Promise<unknown>, done: string) => {
    setBusy(true);
    setNote(null);
    try {
      await action();
      setEditing(null);
      setNote({ text: done, kind: 'success' });
      onChanged();
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(false);
    }
  };

  const save = () =>
    run(
      () => (editing === 'new' ? api.addLocation(name, address, sport) : api.editLocation(editing as number, name, address, sport)),
      'Location saved.',
    );

  const remove = async (location: CoachLocation) => {
    if (!(await confirm(`Remove ${location.name}? Events there stay on your schedule, but your available times there are removed.`, 'Remove'))) return;
    run(() => api.removeLocation(location.id), `${location.name} removed.`);
  };

  const form = (
    <View style={{ marginTop: 12 }}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
        <Field label="Name" value={name} onChangeText={setName} placeholder="Roxbury Park" />
        <Field label="Address (optional)" value={address} onChangeText={setAddress} placeholder="471 S Roxbury Dr, Beverly Hills" />
      </View>
      {sports.length > 1 && (
        <>
          <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 4 }}>Sport you coach here</Text>
          <Choice options={sports.map((key) => ({ key, label: SPORTS[key].name }))} value={sport} onChange={setSport} />
        </>
      )}
      <View style={{ flexDirection: 'row', gap: 8 }}>
        <Button label="Save location" onPress={save} busy={busy} />
        <Button label="Cancel" kind="secondary" onPress={() => setEditing(null)} />
      </View>
    </View>
  );

  return (
    <Card title="Locations">
      {note && <Message text={note.text} kind={note.kind} />}
      <Text style={{ color: t.mutedStrong, marginBottom: 8, lineHeight: 20 }}>
        Where you coach. Your available times can be at one or more of these, and each event is at one.
      </Text>
      {locations.map((l) =>
        editing === l.id ? (
          <View key={l.id}>{form}</View>
        ) : (
          <View
            key={l.id}
            style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8, paddingVertical: 10, borderTopWidth: 1, borderTopColor: t.grid }}
          >
            <View style={{ flex: 1, minWidth: 200 }}>
              <Text style={{ fontSize: 16, fontWeight: '600', color: t.heading }}>{l.name}</Text>
              {sports.length > 1 && <Text style={{ color: t.muted, marginTop: 2 }}>{SPORTS[l.sport].name}</Text>}
              {!!l.address && (
                <>
                  <Text style={{ color: t.muted, marginTop: 2 }}>{l.address}</Text>
                  <MapLinks address={l.address} />
                </>
              )}
            </View>
            <Button label="Edit" kind="secondary" onPress={() => open(l)} />
            <Button label="Remove" kind="secondary" onPress={() => remove(l)} />
          </View>
        ),
      )}
      {editing === 'new' ? form : <View style={{ marginTop: 8 }}><Button label="+ Add a location" kind="secondary" onPress={() => open('new')} /></View>}
    </Card>
  );
}

function WeeklyHours({
  schedule,
  locations,
  withSport,
  onSaved,
}: {
  schedule: CoachSchedule;
  locations: CoachLocation[];
  // Whether to name each location's sport: for coaches of more than one sport.
  withSport: boolean;
  onSaved: (a: CoachSchedule) => void;
}) {
  const { t } = useTheme();
  const places = usePlaces(locations, withSport);
  const [cells, setCells] = useState(() =>
    Object.fromEntries(WEEKDAYS.map((_, day) => [String(day), cellsFrom(schedule.weekly[String(day)] ?? [])])),
  );
  const [brush, setBrush] = useState<Places>([]);
  const [dirty, setDirty] = useState(false);
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setBusy(true);
    setNote(null);
    try {
      const weekly = Object.fromEntries(Object.entries(cells).map(([day, c]) => [day, rangesFrom(c)]));
      onSaved(await api.saveCoachSchedule({ weekly }));
      setDirty(false);
      setNote({ text: 'Weekly hours saved.', kind: 'success' });
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title="Weekly hours">
      {note && <Message text={note.text} kind={note.kind} />}
      <Text style={{ color: t.mutedStrong, marginBottom: 12, lineHeight: 20 }}>
        Click or drag across the times you're usually available. These repeat every week.
        {locations.length > 0 && ' Pick one or more locations first to mark times there.'}
      </Text>
      <PlacePicker locations={locations} brush={brush} onChange={setBrush} color={places.color} name={places.name} />
      <SlotGrid
        columns={WEEKDAYS.map((label, day) => ({ key: String(day), label, cells: cells[String(day)] }))}
        brush={brush}
        color={places.color}
        onChange={(key, next) => {
          setCells((prev) => ({ ...prev, [key]: next }));
          setDirty(true);
          setNote(null);
        }}
      />
      <Legend cells={Object.values(cells)} color={places.color} name={places.name} />
      <View style={{ marginTop: 16 }}>
        <Button label="Save weekly hours" onPress={save} busy={busy} disabled={!dirty} />
      </View>
    </Card>
  );
}

function DayEditor({
  day,
  locations,
  withSport,
  onSaved,
  onClose,
}: {
  day: CalendarDay;
  locations: CoachLocation[];
  // Whether to name each location's sport: for coaches of more than one sport.
  withSport: boolean;
  onSaved: (day: CalendarDay) => void;
  onClose: () => void;
}) {
  const { t } = useTheme();
  const places = usePlaces(locations, withSport);
  const [cells, setCells] = useState(() => cellsFrom(day.ranges));
  const [brush, setBrush] = useState<Places>([]);
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const run = async (key: string, action: () => Promise<CalendarDay>) => {
    setBusy(key);
    setNote(null);
    try {
      const saved = await action();
      setCells(cellsFrom(saved.ranges));
      onSaved(saved);
      setNote({ text: 'Saved.', kind: 'success' });
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(null);
    }
  };

  return (
    <View style={{ marginTop: 16, padding: 16, borderRadius: 12, borderWidth: 1, borderColor: t.border }}>
      <Text style={{ fontSize: 17, fontWeight: '700', color: t.heading }}>{longDate(day.date)}</Text>
      <Text style={{ color: t.mutedStrong, marginTop: 4, marginBottom: 12, lineHeight: 20 }}>
        {day.holiday && `${day.holiday}. `}
        {day.changed ? 'You changed the hours for this date.' : 'Your usual hours for this date.'}{' '}
        {day.ranges.length ? `Available ${rangesLabel(day.ranges, places.name, locations.length > 0)}.` : 'Not available.'}
      </Text>
      {day.events.map((e) => (
        <Text key={e.id} style={{ color: t.text, marginBottom: 6 }}>
          📅 {e.title}, {timeLabel(e.start)} – {timeLabel(e.end)} at {e.locationName}
        </Text>
      ))}
      {day.events.length > 0 && (
        <Text style={{ color: t.muted, fontSize: 13, marginBottom: 12 }}>Event times aren't available, even if they're marked below.</Text>
      )}
      {note && <Message text={note.text} kind={note.kind} />}
      <PlacePicker locations={locations} brush={brush} onChange={setBrush} color={places.color} name={places.name} />
      <View style={{ maxWidth: 260 }}>
        <SlotGrid columns={[{ key: day.date, label: 'Available', cells }]} brush={brush} color={places.color} onChange={(_, next) => setCells(next)} />
      </View>
      <Legend cells={[cells]} color={places.color} name={places.name} />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 16 }}>
        <Button label="Save this date" onPress={() => run('save', () => api.setDateHours(day.date, rangesFrom(cells)))} busy={busy === 'save'} />
        <Button label="Unavailable all day" kind="secondary" onPress={() => run('off', () => api.setDateHours(day.date, []))} busy={busy === 'off'} />
        {day.changed && (
          <Button label="Use usual hours" kind="secondary" onPress={() => run('reset', () => api.clearDateHours(day.date))} busy={busy === 'reset'} />
        )}
        <Button label="Close" kind="secondary" onPress={onClose} />
      </View>
    </View>
  );
}

function SpecificDates({ version, locations, withSport }: { version: number; locations: CoachLocation[]; withSport: boolean }) {
  const { t } = useTheme();
  const today = todayIso();
  const [month, setMonth] = useState(() => today.slice(0, 7)); // YYYY-MM
  const [days, setDays] = useState<CalendarDay[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);

  // Six weeks, starting on the Monday on or before the 1st.
  const gridStart = useMemo(() => addDays(`${month}-01`, -weekdayOf(`${month}-01`)), [month]);

  const load = useCallback(async () => {
    setError(null);
    try {
      setDays((await api.coachScheduleCalendar(gridStart, 42)).days);
    } catch (e) {
      setError(errorText(e));
    }
  }, [gridStart]);

  useEffect(() => {
    setDays(null);
    load();
  }, [load, version]);

  const moveMonth = (by: number) => {
    const [y, m] = month.split('-').map(Number);
    setMonth(isoDate(new Date(Date.UTC(y, m - 1 + by, 1))).slice(0, 7));
    setSelected(null);
  };

  const [year, monthNumber] = month.split('-').map(Number);
  const selectedDay = days?.find((d) => d.date === selected);

  return (
    <Card title="Calendar">
      <Text style={{ color: t.mutedStrong, marginBottom: 12, lineHeight: 20 }}>
        Pick a date to add time, take time off, or work on a holiday. Changes for a date replace your weekly hours that day.
      </Text>
      <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 }}>
        <Pressable onPress={() => moveMonth(-1)} accessibilityRole="button" accessibilityLabel="Previous month" style={{ padding: 8 }}>
          <Text style={{ color: t.accent, fontSize: 18 }}>‹</Text>
        </Pressable>
        <Text style={{ fontSize: 17, fontWeight: '700', color: t.heading }}>
          {MONTHS[monthNumber - 1]} {year}
        </Text>
        <Pressable onPress={() => moveMonth(1)} accessibilityRole="button" accessibilityLabel="Next month" style={{ padding: 8 }}>
          <Text style={{ color: t.accent, fontSize: 18 }}>›</Text>
        </Pressable>
      </View>
      <Message text={error} />
      <View style={{ flexDirection: 'row' }}>
        {WEEKDAYS.map((d) => (
          <Text key={d} style={{ flex: 1, textAlign: 'center', color: t.muted, fontWeight: '600', fontSize: 12, marginBottom: 4 }}>
            {d}
          </Text>
        ))}
      </View>
      {!days ? (
        <ActivityIndicator style={{ marginVertical: 24 }} />
      ) : (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap' }}>
          {days.map((day) => {
            const inMonth = day.date.startsWith(month);
            const past = day.date < today;
            const on = day.date === selected;
            const available = day.ranges.length > 0;
            const summary = available
              ? `${timeLabel(day.ranges[0][0], true)}–${timeLabel(day.ranges[0][1], true)}${day.ranges.length > 1 ? ` +${day.ranges.length - 1}` : ''}`
              : day.holiday ?? (day.events.length ? '' : 'Off');
            return (
              <Pressable
                key={day.date}
                onPress={() => setSelected(day.date)}
                disabled={past}
                accessibilityRole="button"
                accessibilityLabel={`${longDate(day.date)}`}
                style={{ width: `${100 / 7}%`, padding: 2 }}
              >
                <View
                  style={{
                    minHeight: 64,
                    borderRadius: 8,
                    padding: 4,
                    borderWidth: on ? 2 : 1,
                    borderColor: on ? t.accent : t.grid,
                    backgroundColor: available ? (past ? t.chip : '#d3f9d8') : t.background,
                    opacity: inMonth ? (past ? 0.5 : 1) : 0.35,
                  }}
                >
                  <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
                    <Text style={{ fontWeight: day.date === today ? '800' : '600', color: available ? '#1f2326' : t.text }}>
                      {Number(day.date.slice(8))}
                    </Text>
                    {day.changed && <Text style={{ color: t.accent, fontSize: 10 }}>●</Text>}
                  </View>
                  {!!summary && (
                    <Text numberOfLines={1} style={{ fontSize: 10, color: available ? '#2b8a3e' : t.muted, marginTop: 2 }}>
                      {summary}
                    </Text>
                  )}
                  {day.events.slice(0, 2).map((e) => (
                    <Text
                      key={e.id}
                      numberOfLines={1}
                      style={{ fontSize: 10, marginTop: 2, color: '#fff', backgroundColor: '#1971c2', borderRadius: 3, paddingHorizontal: 3 }}
                    >
                      {e.title}
                    </Text>
                  ))}
                </View>
              </Pressable>
            );
          })}
        </View>
      )}
      <Text style={{ color: t.muted, fontSize: 12, marginTop: 8 }}>Green: available. Blue: events. ● You changed that date.</Text>
      {selectedDay && (
        <DayEditor
          key={selectedDay.date}
          day={selectedDay}
          locations={locations}
          withSport={withSport}
          onClose={() => setSelected(null)}
          onSaved={(saved) => setDays((prev) => prev && prev.map((d) => (d.date === saved.date ? saved : d)))}
        />
      )}
    </Card>
  );
}

export function StatusBadge({ event }: { event: Pick<CoachEvent, 'status' | 'available'> }) {
  const full = event.status === 'full';
  return (
    <Text
      style={{
        paddingHorizontal: 8,
        paddingVertical: 2,
        borderRadius: 10,
        overflow: 'hidden',
        fontSize: 12,
        fontWeight: '700',
        backgroundColor: full ? '#ffe3e3' : '#d3f9d8',
        color: full ? '#c92a2a' : '#2b8a3e',
      }}
    >
      {spotsLabel(event)}
    </Text>
  );
}

/** The event's sign-up link, and who's signed up, for its coach. */
function EventSignups({ event, onChanged, onError }: { event: CoachEvent; onChanged: (message: string) => void; onError: (text: string) => void }) {
  const { t } = useTheme();
  const [copied, setCopied] = useState(false);

  const remove = async (signup: EventSignup) => {
    if (!(await confirm(`Remove ${signup.name} from ${event.title}?`, 'Remove'))) return;
    try {
      await api.cancelSignup(event.id, signup.id);
      onChanged(`${signup.name} removed.`);
    } catch (e) {
      onError(errorText(e));
    }
  };

  return (
    <View style={{ marginTop: 8, gap: 6 }}>
      {event.signupUrl && (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 12 }}>
          <Text style={{ color: t.muted, flexShrink: 1 }} selectable>
            Sign-up link: {event.signupUrl}
          </Text>
          <Text
            accessibilityRole="button"
            style={{ color: t.accent }}
            onPress={() => copy(event.signupUrl!).then((ok) => (ok ? setCopied(true) : onError("Couldn't copy the link.")))}
          >
            {copied ? 'Copied' : 'Copy link'}
          </Text>
          <Text accessibilityRole="link" style={{ color: t.accent }} onPress={() => Linking.openURL(event.signupUrl!)}>
            Open
          </Text>
        </View>
      )}
      {(event.signups ?? []).map((s) => (
        <View key={s.id} style={{ flexDirection: 'row', alignItems: 'center', gap: 12, paddingLeft: 12 }}>
          <Text style={{ color: t.text, flexShrink: 1 }}>
            • {s.name}
            {s.signedUpBy !== s.name && <Text style={{ color: t.muted }}> (signed up by {s.signedUpBy})</Text>}
          </Text>
          <Text accessibilityRole="button" style={{ color: t.accent }} onPress={() => remove(s)}>
            Remove
          </Text>
        </View>
      ))}
    </View>
  );
}

// A whole number from a form field: null when blank, NaN when it isn't one.
const count = (text: string) => (!text.trim() ? null : /^\d{1,3}$/.test(text.trim()) ? Number(text) : NaN);

function EventForm({
  event,
  locations,
  onSaved,
  onCancel,
}: {
  event?: CoachEvent;
  locations: CoachLocation[];
  onSaved: (message: string) => void;
  onCancel: () => void;
}) {
  const { t, styles } = useTheme();
  const [title, setTitle] = useState(event?.title ?? '');
  const [slug, setSlug] = useState(event?.slug ?? '');
  const [date, setDate] = useState(event ? showDate(event.date) : '');
  const [start, setStart] = useState(event ? timeLabel(event.start) : '');
  const [end, setEnd] = useState(event ? timeLabel(event.end) : '');
  const [locationId, setLocationId] = useState<number | null>(event?.locationId ?? (locations.length === 1 ? locations[0].id : null));
  const [description, setDescription] = useState(event?.description ?? '');
  const [capacity, setCapacity] = useState(event?.capacity?.toString() ?? '');
  const [reserved, setReserved] = useState(event?.reserved ? String(event.reserved) : '');
  const [minAge, setMinAge] = useState(event?.minAge?.toString() ?? '');
  const [maxAge, setMaxAge] = useState(event?.maxAge?.toString() ?? '');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    const isoDay = toIsoDate(date);
    const startMinutes = parseTime(start);
    const endMinutes = parseTime(end);
    const numbers = { capacity: count(capacity), reserved: count(reserved) ?? 0, minAge: count(minAge), maxAge: count(maxAge) };
    const problem = !title.trim()
      ? 'Enter a title.'
      : !isoDay
        ? 'Enter the date as MM/DD/YYYY.'
        : startMinutes === null || endMinutes === null
          ? 'Enter the start and end times, like 2:00 PM.'
          : startMinutes % 15 || endMinutes % 15
            ? 'Times must be on the quarter hour, like 2:15 PM.'
            : endMinutes <= startMinutes
              ? 'The event has to end after it starts.'
              : locationId === null
                ? 'Choose a location.'
                : Object.values(numbers).some((n) => Number.isNaN(n))
                  ? 'Enter the number of people, reserved spots, and ages as whole numbers.'
                  : numbers.capacity !== null && numbers.reserved > numbers.capacity
                    ? "Reserved spots can't be more than the number of people."
                    : numbers.minAge !== null && numbers.maxAge !== null && numbers.minAge > numbers.maxAge
                      ? 'The youngest age has to be at or below the oldest age.'
                      : slug && !validUsername(slug)
                        ? `Link names are ${USERNAME_RULES.toLowerCase()}`
                        : null;
    if (problem) {
      setError(problem);
      return;
    }
    setBusy(true);
    setError(null);
    const fields = { title, slug: slug || null, description, date: isoDay!, start: startMinutes!, end: endMinutes!, locationId: locationId!, ...numbers };
    try {
      if (event) await api.editEvent(event.id, fields);
      else await api.addEvent(fields);
      onSaved(event ? 'Event saved.' : 'Event added.');
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <View style={{ marginTop: 12, padding: 16, borderRadius: 12, borderWidth: 1, borderColor: t.border }}>
      <Message text={error} />
      <Field label="Title" value={title} onChangeText={setTitle} placeholder="Basketball Skills Clinic" />
      <Field
        label="Link name (optional)"
        value={slug}
        // Spaces can't be typed; capitals are kept lowercase.
        onChangeText={(text) => setSlug(text.replace(/\s/g, '').toLowerCase())}
        autoCapitalize="none"
        autoCorrect={false}
        maxLength={30}
        placeholder="e.g. summer-camp-2027"
        hint={`Gives the sign-up page a link like /event/${slug || 'summer-camp-2027'}. ${USERNAME_RULES}`}
      />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
        <Field label="Date" value={date} onChangeText={(text) => setDate(typeDate(text))} placeholder="MM/DD/YYYY" inputMode="numeric" />
        <Field label="Starts" value={start} onChangeText={setStart} placeholder="2:00 PM" />
        <Field label="Ends" value={end} onChangeText={setEnd} placeholder="4:00 PM" />
      </View>
      <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 6 }}>Location</Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
        {locations.map((l) => (
          <Pressable
            key={l.id}
            onPress={() => setLocationId(l.id)}
            accessibilityRole="radio"
            accessibilityState={{ selected: locationId === l.id }}
            style={[styles.chip, locationId === l.id && styles.chipOn]}
          >
            <Text style={[styles.chipText, locationId === l.id && styles.chipTextOn]}>{l.name}</Text>
          </Pressable>
        ))}
      </View>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
        <Field
          label="Number of people (optional)"
          value={capacity}
          onChangeText={setCapacity}
          inputMode="numeric"
          placeholder="No limit"
          hint="Everyone who can come, including reserved spots."
        />
        <Field
          label="Reserved spots"
          value={reserved}
          onChangeText={setReserved}
          inputMode="numeric"
          placeholder="0"
          hint="Held for people who aren't on EveryGameHQ."
        />
      </View>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
        <Field label="Youngest age (optional)" value={minAge} onChangeText={setMinAge} inputMode="numeric" placeholder="12" />
        <Field label="Oldest age (optional)" value={maxAge} onChangeText={setMaxAge} inputMode="numeric" placeholder="14" />
      </View>
      <Field label="Description (optional)" value={description} onChangeText={setDescription} multiline placeholder="Bring water and a ball." />
      <View style={{ flexDirection: 'row', gap: 8 }}>
        <Button label={event ? 'Save event' : 'Add event'} onPress={save} busy={busy} />
        <Button label="Cancel" kind="secondary" onPress={onCancel} />
      </View>
    </View>
  );
}

function Events({ locations, version, onChanged }: { locations: CoachLocation[]; version: number; onChanged: () => void }) {
  const { t } = useTheme();
  const [events, setEvents] = useState<CoachEvent[] | null>(null);
  const [editing, setEditing] = useState<number | 'new' | null>(null);
  const [note, setNote] = useState<Note>(null);

  useEffect(() => {
    api.events().then(setEvents, (e) => setNote({ text: errorText(e), kind: 'error' }));
  }, [version]);

  const saved = (message: string) => {
    setEditing(null);
    setNote({ text: message, kind: 'success' });
    onChanged();
  };

  const remove = async (event: CoachEvent) => {
    if (!(await confirm(`Delete ${event.title} on ${showDate(event.date)}?`, 'Delete'))) return;
    try {
      await api.deleteEvent(event.id);
      saved('Event deleted.');
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    }
  };

  return (
    <Card title="Events">
      {note && <Message text={note.text} kind={note.kind} />}
      <Text style={{ color: t.mutedStrong, marginBottom: 8, lineHeight: 20 }}>
        Clinics, camps, and other sessions at a set time and place. Their times come off your availability.
      </Text>
      {!events ? (
        <ActivityIndicator />
      ) : (
        <>
          {events.length === 0 && editing !== 'new' && <Text style={{ color: t.muted, marginBottom: 8 }}>No upcoming events.</Text>}
          {events.map((e) =>
            editing === e.id ? (
              <EventForm key={e.id} event={e} locations={locations} onSaved={saved} onCancel={() => setEditing(null)} />
            ) : (
              <View key={e.id} style={{ paddingVertical: 10, borderTopWidth: 1, borderTopColor: t.grid }}>
                <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8 }}>
                  <View style={{ flex: 1, minWidth: 220 }}>
                    <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8 }}>
                      <Text style={{ fontSize: 16, fontWeight: '600', color: t.heading }}>{e.title}</Text>
                      <StatusBadge event={e} />
                    </View>
                    <Text style={{ color: t.mutedStrong, marginTop: 2 }}>
                      {longDate(e.date)}, {timeLabel(e.start)} – {timeLabel(e.end)} at {e.locationName}
                    </Text>
                    <Text style={{ color: t.mutedStrong, marginTop: 2 }}>
                      {[
                        e.capacity === null ? 'No limit' : `${e.capacity} people`,
                        e.reserved ? `${e.reserved} reserved` : null,
                        `${e.taken} signed up`,
                        agesLabel(e),
                      ]
                        .filter(Boolean)
                        .join(' · ')}
                    </Text>
                    {!!e.description && <Text style={{ color: t.muted, marginTop: 2 }}>{e.description}</Text>}
                  </View>
                  <Button label="Edit" kind="secondary" onPress={() => setEditing(e.id)} />
                  <Button label="Delete" kind="secondary" onPress={() => remove(e)} />
                </View>
                <EventSignups event={e} onChanged={saved} onError={(text) => setNote({ text, kind: 'error' })} />
              </View>
            ),
          )}
        </>
      )}
      {editing === 'new' ? (
        <EventForm locations={locations} onSaved={saved} onCancel={() => setEditing(null)} />
      ) : locations.length === 0 ? (
        <Text style={{ color: t.muted, marginTop: 8 }}>Add a location first, then you can add events there.</Text>
      ) : (
        <View style={{ marginTop: 8 }}>
          <Button label="+ Add an event" kind="secondary" onPress={() => { setEditing('new'); setNote(null); }} />
        </View>
      )}
    </Card>
  );
}

const HOLIDAY_GROUPS: { group: HolidayOption['group']; title: string; all?: string }[] = [
  { group: 'public', title: 'Public holidays', all: 'All public holidays' },
  { group: 'federal', title: 'Federal holidays', all: 'All federal holidays' },
  { group: 'other', title: 'Other holidays' },
];

function DaysOff({ schedule, onSaved }: { schedule: CoachSchedule; onSaved: (a: CoachSchedule) => void }) {
  const { t } = useTheme();
  const year = Number(todayIso().slice(0, 4));
  const [options, setOptions] = useState<HolidayOption[] | null>(null);
  const [chosen, setChosen] = useState(() => new Set(schedule.daysOff));
  const [dirty, setDirty] = useState(false);
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.holidays(year).then(setOptions, (e) => setNote({ text: errorText(e), kind: 'error' }));
  }, [year]);

  const update = (next: Set<string>) => {
    setChosen(next);
    setDirty(true);
    setNote(null);
  };
  // The festival waiting on an answer about its Chol HaMoed.
  const [asking, setAsking] = useState<{ festival: HolidayOption; extra: HolidayOption } | null>(null);
  const extraOf = (key: string) => options?.find((o) => o.partOf === key);

  const toggle = (key: string) => {
    const next = new Set(chosen);
    const extra = extraOf(key);
    if (next.has(key)) {
      next.delete(key);
      if (extra) next.delete(extra.key);
    } else if (extra) {
      setAsking({ festival: options!.find((o) => o.key === key)!, extra });
      return;
    } else {
      next.add(key);
    }
    update(next);
  };

  const answer = (includeExtra: boolean) => {
    if (!asking) return;
    const next = new Set(chosen);
    next.add(asking.festival.key);
    if (includeExtra) next.add(asking.extra.key);
    else next.delete(asking.extra.key);
    setAsking(null);
    update(next);
  };

  const save = async () => {
    setBusy(true);
    try {
      onSaved(await api.saveCoachSchedule({ daysOff: [...chosen] }));
      setDirty(false);
      setNote({ text: 'Days off saved.', kind: 'success' });
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(false);
    }
  };

  // "Apr 2–3, 8–9": runs of days in a row are joined, and each month is named once.
  const dateText = (dates: string[]) => {
    const runs: string[][] = [];
    for (const iso of dates) {
      const last = runs[runs.length - 1];
      if (last && addDays(last[last.length - 1], 1) === iso) last.push(iso);
      else runs.push([iso]);
    }
    let month = '';
    return runs
      .map((run) => {
        const first = run[0];
        const end = run[run.length - 1];
        const label = (iso: string, withMonth: boolean) =>
          `${withMonth ? `${MONTHS[Number(iso.slice(5, 7)) - 1].slice(0, 3)} ` : ''}${Number(iso.slice(8))}`;
        const firstLabel = label(first, first.slice(5, 7) !== month);
        month = end.slice(5, 7);
        return run.length === 1 ? firstLabel : `${firstLabel}–${label(end, end.slice(5, 7) !== first.slice(5, 7))}`;
      })
      .join(', ');
  };

  if (!options) {
    return <Card title="Days off">{note ? <Message text={note.text} kind={note.kind} /> : <ActivityIndicator />}</Card>;
  }

  const heading = { fontSize: 15, fontWeight: '700' as const, color: t.heading, marginTop: 16, marginBottom: 4 };

  return (
    <Card title="Days off">
      {note && <Message text={note.text} kind={note.kind} />}
      <Text style={{ color: t.mutedStrong, lineHeight: 20 }}>
        You won't be available on the days you check, every year. Dates shown are for {year}.
      </Text>
      {HOLIDAY_GROUPS.map(({ group, title, all }) => {
        // Chol HaMoed isn't listed on its own; it's offered when its festival is checked.
        const inGroup = options.filter((o) => o.group === group && !o.partOf);
        const allChosen = inGroup.every((o) => chosen.has(o.key));
        return (
          <View key={group}>
            <Text style={heading}>{title}</Text>
            {all && (
              <Checkbox
                checked={allChosen}
                label={all}
                onPress={() => {
                  const next = new Set(chosen);
                  for (const o of inGroup) {
                    if (allChosen) next.delete(o.key);
                    else next.add(o.key);
                  }
                  update(next);
                }}
              />
            )}
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 16, paddingLeft: all ? 30 : 0 }}>
              {inGroup.map((o) => {
                const extra = extraOf(o.key);
                const withExtra = !!extra && chosen.has(o.key) && chosen.has(extra.key);
                return (
                  <Checkbox
                    key={o.key}
                    inColumns
                    checked={chosen.has(o.key)}
                    label={withExtra ? `${o.name}, with Chol HaMoed` : o.name}
                    detail={dateText(withExtra ? [...o.dates, ...extra.dates].sort() : o.dates)}
                    onPress={() => toggle(o.key)}
                  />
                );
              })}
            </View>
          </View>
        );
      })}
      <Text style={{ color: t.muted, fontSize: 12, marginTop: 8 }}>
        When a public or federal holiday falls on a weekend, the weekday it's observed is off too.
      </Text>
      <View style={{ marginTop: 16 }}>
        <Button label="Save days off" onPress={save} busy={busy} disabled={!dirty} />
      </View>
      <Modal visible={!!asking} transparent animationType="fade" onRequestClose={() => setAsking(null)}>
        <View style={{ flex: 1, backgroundColor: t.backdrop, justifyContent: 'center', alignItems: 'center', padding: 24 }}>
          {asking && (
            <View style={{ backgroundColor: t.surface, borderRadius: 14, padding: 20, maxWidth: 440, width: '100%' }}>
              <Text accessibilityRole="header" style={{ fontSize: 18, fontWeight: '700', color: t.heading }}>
                Include Chol HaMoed?
              </Text>
              <Text style={{ color: t.text, lineHeight: 22, marginTop: 10 }}>
                You'll be off for the Yom Tov days of {asking.festival.name} ({dateText(asking.festival.dates)} in {year}). Do you
                also want the days of Chol HaMoed off ({dateText(asking.extra.dates)})?
              </Text>
              <View style={{ gap: 8, marginTop: 16 }}>
                <Button label="Yes, include Chol HaMoed" onPress={() => answer(true)} />
                <Button label="No, just Yom Tov" kind="secondary" onPress={() => answer(false)} />
                <Button label="Cancel" kind="secondary" onPress={() => setAsking(null)} />
              </View>
            </View>
          )}
        </View>
      </Modal>
    </Card>
  );
}

// myCalendar: for a coach who's also a player or parent, their own calendar, as the first section.
export function CoachScheduleScreen({ user, myCalendar }: { user: ApiUser; myCalendar?: React.ReactNode }) {
  const { t } = useTheme();
  const [schedule, setSchedule] = useState<CoachSchedule | null>(null);
  const [locations, setLocations] = useState<CoachLocation[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Bumped after changes that affect other sections, so they reload.
  const [version, setVersion] = useState(0);
  // Bumped when locations change, which can change the weekly hours, so that grid starts over.
  const [weeklyKey, setWeeklyKey] = useState(0);
  const [section, setSection] = useState<Section>(myCalendar ? 'mine' : 'calendar');
  const deviceZone = Intl.DateTimeFormat().resolvedOptions().timeZone;

  const load = useCallback(async () => {
    setError(null);
    try {
      const [a, l] = await Promise.all([api.coachSchedule(), api.locations()]);
      setSchedule(a);
      setLocations(l);
    } catch (e) {
      setError(errorText(e));
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const changed = () => setVersion((v) => v + 1);

  const saved = (next: CoachSchedule) => {
    setSchedule(next);
    changed();
  };

  // Removing a location also changes the weekly hours, so reload everything.
  const locationsChanged = async () => {
    await load();
    setWeeklyKey((k) => k + 1);
    changed();
  };

  if (!schedule || !locations) {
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

  return (
    <View style={{ maxWidth: 860, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Text style={{ fontSize: 26, fontWeight: '800', color: t.heading }}>Schedule</Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 12, display: section === 'mine' ? 'none' : 'flex' }}>
        <Text style={{ color: t.mutedStrong }}>Times are in {schedule.timezone.replace(/_/g, ' ')}.</Text>
        {deviceZone && deviceZone !== schedule.timezone && (
          <Button
            label={`Use ${deviceZone.replace(/_/g, ' ')}`}
            kind="secondary"
            onPress={() => api.saveCoachSchedule({ timezone: deviceZone }).then(saved, (e) => setError(errorText(e)))}
          />
        )}
      </View>
      <Message text={error} />
      <Choice options={myCalendar ? [{ key: 'mine', label: 'My calendar' }, ...SECTIONS] : SECTIONS} value={section} onChange={setSection} />
      {/* Hidden rather than removed, so switching sections keeps unsaved changes. */}
      {myCalendar && <View style={{ display: section === 'mine' ? 'flex' : 'none' }}>{myCalendar}</View>}
      <View style={{ gap: 16, display: section === 'calendar' ? 'flex' : 'none' }}>
        <SpecificDates version={version} locations={locations} withSport={activeSports(user).length > 1} />
        <WeeklyHours key={weeklyKey} schedule={schedule} locations={locations} withSport={activeSports(user).length > 1} onSaved={saved} />
        <DaysOff schedule={schedule} onSaved={saved} />
      </View>
      <View style={{ display: section === 'events' ? 'flex' : 'none' }}>
        <Events locations={locations} version={version} onChanged={changed} />
      </View>
      <View style={{ display: section === 'locations' ? 'flex' : 'none' }}>
        <Locations locations={locations} sports={activeSports(user)} onChanged={locationsChanged} />
      </View>
    </View>
  );
}
