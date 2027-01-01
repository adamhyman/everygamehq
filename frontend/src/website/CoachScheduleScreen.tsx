// A coach's schedule: their locations, weekly hours that repeat (optionally at one or more locations), changes for single
// dates, events like clinics, and holidays off.
import AsyncStorage from '@react-native-async-storage/async-storage';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Image,
  Linking,
  Modal,
  PixelRatio,
  Platform,
  Pressable,
  ScrollView,
  Text,
  TextInput,
  View,
  type ImageSourcePropType,
} from 'react-native';

import { SPORTS, type Sport } from '../sports';
import { font, radius, useTheme } from '../theme';
import {
  activeSports,
  api,
  ApiError,
  APPLY_OPTIONS,
  eventPath,
  fullName,
  hasOwnCalendar,
  parsePrice,
  priceText,
  repeatLabel,
  showDate,
  teamPath,
  spotsLabel,
  teamEventName,
  teamEventPath,
  toIsoDate,
  typeDate,
  USERNAME_RULES,
  validUsername,
  WEB_URL,
  type ApiUser,
  type Apply,
  type CoachSchedule,
  type CalendarDay,
  type CanceledSignup,
  type CoachEvent,
  type CoachLocation,
  type EventFields,
  type EventSeries,
  type EventSignup,
  type HolidayOption,
  type MapPoint,
  type Ranges,
  type TravelBlock,
} from './api';
import { CalendarFeedCard } from './CalendarFeed';
import { inkOn, useCalendarColors } from './calendarColors';
import { momentOf, nowIn, zoneName, zoneNote } from './timezones';
import { EventTimesField, RepeatField, useEventTimes, useRepeat, type EventTimesValue } from './EventTimes';
import { AddressField, Button, Card, Checkbox, Choice, confirm, copy, Field, Message, PriceField, SportCheckboxes, sportNames } from './ui';

// The grid shows half hours from 5 AM to 11 PM.
const FIRST_MINUTE = 5 * 60;
const STEP = 30;
const ROWS = (23 * 60 - FIRST_MINUTE) / STEP;
// Pixels for each half hour: compact for the week's hours. One date's grid is taller, so its events' names fit, by
// as much as each coach picks; it's remembered on their device.
const ROW_HEIGHT = 18;
type GridSize = '18' | '20' | '22' | '24';
const GRID_SIZES: { key: GridSize; label: string }[] = [
  { key: '18', label: 'S' },
  { key: '20', label: 'M' },
  { key: '22', label: 'L' },
  { key: '24', label: 'XL' },
];
const GRID_SIZE_KEY = 'dayGridSize';

// How tall a month's date boxes are, and so how many events each lists before "+N". Each person picks; it's
// remembered on their device.
type MonthSize = 'S' | 'M' | 'L' | 'XL';
const MONTH_SIZES: { key: MonthSize; label: string; events: number; height: number }[] = [
  { key: 'S', label: 'S', events: 2, height: 64 },
  { key: 'M', label: 'M', events: 3, height: 82 },
  { key: 'L', label: 'L', events: 4, height: 100 },
  { key: 'XL', label: 'XL', events: 6, height: 136 },
];
const MONTH_SIZE_KEY = 'monthGridSize';

/** The month grid size picked on this device: its picker, how many events a date's box lists, and its height. */
export function useMonthSize() {
  const { t } = useTheme();
  const [size, setSize] = useState<MonthSize>('S');

  useEffect(() => {
    AsyncStorage.getItem(MONTH_SIZE_KEY).then(
      (saved) => MONTH_SIZES.some((s) => s.key === saved) && setSize(saved as MonthSize),
      () => {},
    );
  }, []);

  const pick = (next: MonthSize) => {
    setSize(next);
    AsyncStorage.setItem(MONTH_SIZE_KEY, next).catch(() => {});
  };

  const { events, height } = MONTH_SIZES.find((s) => s.key === size)!;
  const picker = (
    <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8, marginTop: 12 }}>
      <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 12 }}>Grid size</Text>
      <Choice options={MONTH_SIZES} value={size} onChange={pick} />
    </View>
  );
  return { picker, events, height };
}

// Whether a calendar shows a month, a week of date boxes, or a week with each event at its time of day (timeline,
// being tried out). Each person picks; it's remembered on their device.
export type CalendarView = 'month' | 'week' | 'timeline';
const CALENDAR_VIEWS: { key: CalendarView; label: string }[] = [
  { key: 'month', label: 'Month' },
  { key: 'week', label: 'Week' },
  { key: 'timeline', label: 'Week (Beta)' },
];
const CALENDAR_VIEW_KEY = 'calendarView';
// A week's date boxes list every event, so they're all one height.
const WEEK_BOX_HEIGHT = 160;

/** The month or week a calendar shows, starting with today's: the dates in it (from start, length days), its title, the
 * arrows' move, and the Month / Week toggle. selected is the picked date, if any, so a week shows the one it's in. */
export function useCalendarPage(selected: string | null) {
  const today = todayIso();
  const [view, setView] = useState<CalendarView>('month');
  const [focus, setFocus] = useState(today); // A date in the month or week shown.

  useEffect(() => {
    AsyncStorage.getItem(CALENDAR_VIEW_KEY).then(
      (saved) => CALENDAR_VIEWS.some((v) => v.key === saved) && setView(saved as CalendarView),
      () => {},
    );
  }, []);

  const month = focus.slice(0, 7); // YYYY-MM
  const pick = (next: CalendarView) => {
    setView(next);
    AsyncStorage.setItem(CALENDAR_VIEW_KEY, next).catch(() => {});
    // From a month, show the week of the picked date, or else of today if it's in that month.
    if (view === 'month' && next !== 'month') setFocus(selected ?? (today.startsWith(month) ? today : focus));
  };

  // A month is six weeks, starting on the Monday on or before the 1st; a week starts on a Monday.
  const start = view === 'month' ? addDays(`${month}-01`, -weekdayOf(`${month}-01`)) : addDays(focus, -weekdayOf(focus));
  const length = view === 'month' ? 42 : 7;

  const move = (by: number) => {
    if (view !== 'month') return setFocus(addDays(focus, 7 * by));
    const [y, m] = month.split('-').map(Number);
    setFocus(isoDate(new Date(Date.UTC(y, m - 1 + by, 1))));
  };

  const title = view === 'month' ? `${MONTHS[Number(month.slice(5)) - 1]} ${month.slice(0, 4)}` : weekTitle(start);
  const toggle = (
    <View style={{ alignItems: 'flex-end', marginBottom: -4 }}>
      <Choice options={CALENDAR_VIEWS} value={view} onChange={pick} />
    </View>
  );
  return { view, month, start, length, move, title, toggle };
}

// Like "Dec 7 – 13, 2026", "Nov 30 – Dec 6, 2026", or "Dec 28, 2026 – Jan 3, 2027".
function weekTitle(start: string) {
  const end = addDays(start, 6);
  const [y1, m1, d1] = start.split('-').map(Number);
  const [y2, m2, d2] = end.split('-').map(Number);
  const short = (m: number) => MONTHS[m - 1].slice(0, 3);
  if (y1 !== y2) return `${short(m1)} ${d1}, ${y1} – ${short(m2)} ${d2}, ${y2}`;
  return `${short(m1)} ${d1} – ${m1 === m2 ? '' : `${short(m2)} `}${d2}, ${y2}`;
}

/** The previous and next arrows around a calendar's title. */
export function CalendarHeader({ page }: { page: ReturnType<typeof useCalendarPage> }) {
  const { t } = useTheme();
  const unit = page.view === 'month' ? 'month' : 'week';
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 }}>
      <Pressable onPress={() => page.move(-1)} accessibilityRole="button" accessibilityLabel={`Previous ${unit}`} style={{ padding: 8 }}>
        <Text style={{ color: t.accent, fontSize: font.lg }}>‹</Text>
      </Pressable>
      <Text style={{ fontSize: font.lg, fontWeight: '700', color: t.heading }}>{page.title}</Text>
      <Pressable onPress={() => page.move(1)} accessibilityRole="button" accessibilityLabel={`Next ${unit}`} style={{ padding: 8 }}>
        <Text style={{ color: t.accent, fontSize: font.lg }}>›</Text>
      </Pressable>
    </View>
  );
}

// Something on a calendar date: an event, a team event, or a sign-up. Its end is only used in the Week (Beta) view.
export type CalendarItem = { key: string; start: number; end?: number; label: string; color: string; canceled: boolean };

/** A date's events in its box, each with its start time: in a month, the first few and then "+N"; in a week, all of
 * them.
 * background is the box's color, so "+N" is easy to read on it. */
export function DayEvents({
  events,
  view,
  limit,
  background,
}: {
  events: CalendarItem[];
  view: CalendarView;
  limit: number;
  background: string;
}) {
  const week = view === 'week';
  const shown = week ? events : events.slice(0, limit);
  return (
    <>
      {shown.map((e) => (
        <Text
          key={e.key}
          numberOfLines={week ? 3 : 1}
          style={{
            fontSize: week ? 11 : 10,
            marginTop: 2,
            color: inkOn(e.color),
            backgroundColor: e.color,
            borderRadius: radius.sm,
            paddingHorizontal: 3,
            opacity: e.canceled ? 0.5 : 1,
            textDecorationLine: e.canceled ? 'line-through' : 'none',
          }}
        >
          <Text style={{ fontWeight: '700' }}>{timeLabel(e.start, true)} </Text>
          {e.label}
        </Text>
      ))}
      {shown.length < events.length && <Text style={{ fontSize: font.tiny, color: inkOn(background, true) }}>+{events.length - shown.length}</Text>}
    </>
  );
}

// The Week (Beta) view: pixels for each hour, how much of the day shows before scrolling, and the hour it opens at.
const HOUR_HEIGHT = 48;
const TIMELINE_HEIGHT = 600;
const TIMELINE_OPENS_AT = 7;
const HOURS = Array.from({ length: 24 }, (_, h) => h);

/** Lanes for events that overlap, side by side: each goes in the first lane that's free by its start. Events are
 * sorted by start. */
function laneLayout(events: { start: number; end: number }[]) {
  const ends: number[] = [];
  const lanes = events.map((e) => {
    const lane = ends.findIndex((end) => end <= e.start);
    if (lane === -1) return ends.push(e.end) - 1;
    ends[lane] = e.end;
    return lane;
  });
  return { lanes, count: Math.max(1, ends.length) };
}

// A date in the Week (Beta) view: its events, the times a coach is available and the time it takes them to get
// between events somewhere else (if the calendar shows them), and whether it can be picked.
export type TimelineDay = {
  date: string;
  events: CalendarItem[];
  available?: [number, number][];
  travel?: TravelBlock[];
  disabled?: boolean;
};

// The line across today at the time it is now.
const NOW_RED = '#e03131';

/** The Week (Beta) view: a column for each date, with each event at its time of day. Picking a date shows it, as in
 * the other views. */
export function WeekTimeline({
  days,
  selected,
  onSelect,
  zone,
}: {
  days: TimelineDay[];
  selected: string | null;
  onSelect: (date: string) => void;
  // The time zone its times are in, for the line at the time it is now. Left off: this device's.
  zone?: string;
}) {
  const { t } = useTheme();
  const colors = useCalendarColors();
  const today = todayIso();
  // Where the red line for now is, moved along every minute.
  const [now, setNow] = useState(() => nowIn(zone));
  useEffect(() => {
    setNow(nowIn(zone));
    const timer = setInterval(() => setNow(nowIn(zone)), 60 * 1000);
    return () => clearInterval(timer);
  }, [zone]);
  const scroller = useRef<React.ComponentRef<typeof ScrollView>>(null);
  const gutter = 44;
  // Right after switching from a month, its dates are still there until the week loads.
  const loaded = days.length === 7;

  useEffect(() => {
    if (!loaded) return;
    // A week with today in it opens an hour before now, so the red line shows; others at the usual hour.
    const showsNow = days.some((day) => day.date === now.date);
    const hour = showsNow ? Math.max(0, Math.min(now.minutes / 60 - 1, 24 - TIMELINE_HEIGHT / HOUR_HEIGHT)) : TIMELINE_OPENS_AT;
    scroller.current?.scrollTo({ y: hour * HOUR_HEIGHT - 10, animated: false });
  }, [loaded]);

  if (!loaded) return <ActivityIndicator style={{ marginVertical: 24 }} />;
  return (
    <View>
      <View style={{ flexDirection: 'row', paddingLeft: gutter }}>
        {days.map((day) => {
          const on = day.date === selected;
          const isToday = day.date === today;
          return (
            <Pressable
              key={day.date}
              onPress={() => onSelect(day.date)}
              disabled={day.disabled}
              accessibilityRole="button"
              accessibilityLabel={longDate(day.date)}
              style={{ flex: 1, alignItems: 'center', paddingVertical: 4, borderRadius: radius.md, backgroundColor: on ? t.chip : 'transparent' }}
            >
              <Text style={{ color: t.muted, fontSize: font.tiny, fontWeight: '600' }}>{WEEKDAYS[weekdayOf(day.date)].toUpperCase()}</Text>
              <View
                style={{
                  width: 34,
                  height: 34,
                  borderRadius: 17,
                  alignItems: 'center',
                  justifyContent: 'center',
                  backgroundColor: isToday ? t.accent : 'transparent',
                }}
              >
                <Text style={{ fontSize: font.xl, color: isToday ? '#fff' : day.disabled ? t.muted : t.heading }}>{Number(day.date.slice(8))}</Text>
              </View>
            </Pressable>
          );
        })}
      </View>
      <ScrollView ref={scroller} style={{ height: TIMELINE_HEIGHT, marginTop: 4, borderTopWidth: 1, borderTopColor: t.grid }} nestedScrollEnabled>
        <View style={{ flexDirection: 'row', height: 24 * HOUR_HEIGHT }}>
          <View style={{ width: gutter }}>
            {HOURS.slice(1).map((h) => (
              <Text
                key={h}
                style={{ position: 'absolute', top: h * HOUR_HEIGHT - 7, right: 6, fontSize: font.tiny, color: t.muted }}
              >
                {h % 12 || 12} {h < 12 ? 'AM' : 'PM'}
              </Text>
            ))}
          </View>
          {days.map((day) => (
            <TimelineColumn
              key={day.date}
              day={day}
              now={day.date === now.date ? now.minutes : null}
              background={colors.notAvailable}
              availableColor={colors.available}
              onPress={() => onSelect(day.date)}
            />
          ))}
        </View>
      </ScrollView>
    </View>
  );
}

function TimelineColumn({
  day,
  now,
  background,
  availableColor,
  onPress,
}: {
  day: TimelineDay;
  // On today: minutes after midnight it is now, for a red line across at that time.
  now: number | null;
  background: string;
  availableColor: string;
  onPress: () => void;
}) {
  const { t } = useTheme();
  const y = (minutes: number) => (minutes / 60) * HOUR_HEIGHT;
  // Something with no end, or one after midnight, shows as an hour, up to the end of the day.
  const events = day.events
    .map((e) => ({ ...e, end: Math.min(24 * 60, e.end && e.end > e.start ? e.end : e.start + 60) }))
    .sort((a, b) => a.start - b.start || a.end - b.end);
  const { lanes, count } = laneLayout(events);
  return (
    <Pressable
      onPress={onPress}
      disabled={day.disabled}
      accessibilityRole="button"
      accessibilityLabel={`${longDate(day.date)}, ${events.length} events`}
      style={{ flex: 1, minWidth: 0, backgroundColor: background, borderLeftWidth: 1, borderLeftColor: t.grid, opacity: day.disabled ? 0.5 : 1 }}
    >
      {day.available?.map(([start, end]) => (
        <View key={start} style={{ position: 'absolute', left: 0, right: 0, top: y(start), height: y(end - start), backgroundColor: availableColor }} />
      ))}
      {HOURS.slice(1).map((h) => (
        <View key={h} style={{ position: 'absolute', left: 0, right: 0, top: h * HOUR_HEIGHT, height: 1, backgroundColor: t.grid }} />
      ))}
      {day.travel?.map((b) => (
        <View
          key={`${b.fromId}-${b.toId}-${b.start}`}
          accessibilityLabel={`${b.minutes} minutes to get to the next event${b.tooClose ? ", which starts before you'd get there" : ''}`}
          style={{
            position: 'absolute',
            left: 2,
            right: 2,
            top: y(b.start),
            height: Math.max(14, y(b.end - b.start)),
            borderRadius: radius.sm,
            borderWidth: 1,
            borderStyle: 'dashed',
            borderColor: b.tooClose ? t.dangerSolid : t.swatchBorder,
            backgroundColor: b.tooClose ? 'rgba(224,49,49,0.12)' : 'rgba(134,142,150,0.15)',
            paddingHorizontal: 4,
            overflow: 'hidden',
          }}
        >
          <Text numberOfLines={1} style={{ fontSize: font.tiny, color: b.tooClose ? t.dangerSolid : t.mutedStrong }}>
            Travel {b.minutes} min{b.tooClose ? ' · too close' : ''}
          </Text>
        </View>
      ))}
      {events.map((e, i) => {
        const height = Math.max(18, y(e.end - e.start));
        return (
          <View
            key={e.key}
            style={{
              position: 'absolute',
              top: y(e.start),
              height,
              left: `${(lanes[i] * 100) / count}%`,
              width: `${100 / count}%`,
              padding: 1,
            }}
          >
            <View
              style={{
                flex: 1,
                backgroundColor: e.color,
                borderRadius: radius.sm,
                paddingHorizontal: 4,
                paddingVertical: 1,
                overflow: 'hidden',
                opacity: e.canceled ? 0.5 : 1,
              }}
            >
              <Text
                numberOfLines={height < 34 ? 1 : 2}
                style={{ color: inkOn(e.color), fontSize: font.tiny, fontWeight: '600', textDecorationLine: e.canceled ? 'line-through' : 'none' }}
              >
                {e.label}
              </Text>
              {height >= 34 && (
                <Text numberOfLines={1} style={{ color: inkOn(e.color), fontSize: font.tiny }}>
                  {timeLabel(e.start, true)} – {timeLabel(e.end, true)}
                </Text>
              )}
            </View>
          </View>
        );
      })}
      {now !== null && (
        <View
          pointerEvents="none"
          accessibilityLabel={`Now, ${timeLabel(now)}`}
          style={{ position: 'absolute', left: 0, right: 0, top: y(now) - 1, height: 2, backgroundColor: NOW_RED, zIndex: 2 }}
        >
          <View style={{ position: 'absolute', left: -5, top: -4, width: 10, height: 10, borderRadius: 5, backgroundColor: NOW_RED }} />
        </View>
      )}
    </Pressable>
  );
}

/** How tall a calendar's date boxes are: one height for a week, and the picked grid size for a month. */
export const dayBoxHeight = (view: CalendarView, monthHeight: number) => (view === 'week' ? WEEK_BOX_HEIGHT : monthHeight);

export const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
export const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

const ANY_COLOR = '#2f9e44';
// Colors to choose for a location. Greens come last, since "any location" is green. The same as the server's, which
// gives new locations the first one not in use.
const LOCATION_COLORS = ['#2a78d6', '#eb6834', '#eda100', '#e87ba4', '#6250d6', '#e34948', '#1baf7a', '#008300'];

type Section = 'calendar' | 'events' | 'settings';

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

// Availability is the calendar, where the coach changes single dates. Events lists everything on it: the events they
// run, their teams', and their family's sign-ups. Settings are what repeats: locations, weekly hours, and days off.
const SECTIONS: { key: Section; label: string }[] = [
  { key: 'calendar', label: 'Availability' },
  { key: 'events', label: 'Events' },
  { key: 'settings', label: 'Settings' },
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

// An event's end is minutes after midnight on its date, and can be on a later date: 1500 is 1 AM the next day.
const DAY = 24 * 60;

/** An event's times, like "2:00 PM – 4:00 PM", with the end's date when it's on a later one: "11:00 PM – Jan 1,
 * 1:00 AM". Ending at midnight is "12:00 AM", on the same date. */
export function timeRange(date: string, start: number, end: number, between = ' – ') {
  if (end <= DAY) return `${timeLabel(start)}${between}${timeLabel(end)}`;
  const [, m, d] = addDays(date, Math.floor(end / DAY)).split('-').map(Number);
  return `${timeLabel(start)}${between}${MONTHS[m - 1].slice(0, 3)} ${d}, ${timeLabel(end)}`;
}

/** The dates an event is on, with its times on each: 11 PM to 1 AM is 11 PM to midnight on the first, then midnight to
 * 1 AM on the next (day 2 of 2). */
export function eventDays(date: string, start: number, end: number) {
  const days = Math.max(1, Math.ceil(end / DAY));
  return Array.from({ length: days }, (_, i) => ({
    date: addDays(date, i),
    start: Math.max(start - i * DAY, 0),
    end: Math.min(end - i * DAY, DAY),
    day: i + 1,
    days,
  }));
}

// " (day 2 of 3)" for an event on more than one date.
export const dayOf = ({ day, days }: { day: number; days: number }) => (days > 1 ? ` (day ${day} of ${days})` : '');

/** Colors and names for "any location" and each of the coach's locations. withSport adds each one's sports, like
 * "Roxbury Park (Basketball, Soccer)", for coaches of more than one sport. */
function usePlaces(locations: CoachLocation[], withSport = false) {
  const { t } = useTheme();
  return useMemo(() => {
    const colors = new Map<number | null, string>([[null, ANY_COLOR]]);
    locations.forEach((l, i) => colors.set(l.id, l.color || t.series[i % t.series.length]));
    const names = new Map<number | null, string>([[null, 'Any location']]);
    locations.forEach((l) => names.set(l.id, withSport ? `${l.name} (${sportNames(l.sports)})` : l.name));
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
// Something already on a date, shown beside its hours: an event, or a team's practice or game.
// path is its page on the website.
type GridEvent = { key: string; start: number; end: number; label: string; color: string; path: string };

// Opens a page of the website: in the website itself, or from the app, in the browser.
const openPage = (path: string, goTo?: (path: string) => void) => (goTo ? goTo(path) : Linking.openURL(WEB_URL + path));

// The events in a column of their own, each at its time and opening its page. Ones at the same time sit side by side.
function EventColumn({ events, rowHeight, goTo }: { events: GridEvent[]; rowHeight: number; goTo?: (path: string) => void }) {
  const { t } = useTheme();
  const top = (minutes: number) => (Math.min(Math.max(minutes, FIRST_MINUTE), FIRST_MINUTE + ROWS * STEP) - FIRST_MINUTE) / STEP * rowHeight;
  const sorted = [...events].sort((a, b) => a.start - b.start || a.end - b.end);
  const { lanes, count } = laneLayout(sorted);
  const width = 100 / count;
  return (
    <View style={{ flex: 2, minWidth: 150 }}>
      <Text style={{ height: 24, textAlign: 'center', fontWeight: '700', color: t.heading }}>Events</Text>
      <View style={{ height: ROWS * rowHeight, borderLeftWidth: 1, borderLeftColor: t.grid }}>
        {sorted.map((e, i) => (
          <Pressable
            key={e.key}
            onPress={() => openPage(e.path, goTo)}
            accessibilityRole="link"
            accessibilityLabel={`${e.label}, ${timeLabel(e.start)} to ${timeLabel(e.end)}`}
            style={{
              position: 'absolute',
              top: top(e.start),
              height: Math.max(rowHeight, top(e.end) - top(e.start)),
              left: `${lanes[i] * width}%`,
              width: `${width}%`,
              padding: 1,
            }}
          >
            <View style={{ flex: 1, backgroundColor: e.color, borderRadius: radius.sm, paddingHorizontal: 4, paddingVertical: 1, overflow: 'hidden' }}>
              <Text style={{ color: inkOn(e.color), fontSize: font.tiny, fontWeight: '700' }} numberOfLines={1}>
                {timeLabel(e.start, true)}–{timeLabel(e.end, true)}
              </Text>
              <Text style={{ color: inkOn(e.color), fontSize: font.tiny }} numberOfLines={2}>
                {e.label}
              </Text>
            </View>
          </Pressable>
        ))}
      </View>
    </View>
  );
}

function SlotGrid({
  columns,
  brush,
  color,
  onChange,
  events,
  rowHeight = ROW_HEIGHT,
  goTo,
}: {
  columns: { key: string; label: string; cells: Cells }[];
  brush: Places;
  color: (id: number | null) => string;
  onChange: (key: string, cells: Cells) => void;
  // Shown in their own column, beside the hours.
  events?: GridEvent[];
  rowHeight?: number;
  goTo?: (path: string) => void;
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
          <View key={row} style={{ height: rowHeight }}>
            {row % 2 === 0 && (
              <Text style={{ fontSize: font.tiny, color: t.muted, marginTop: -7 }}>{timeLabel(FIRST_MINUTE + row * STEP, true)}</Text>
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
                  height: rowHeight,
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
      {!!events?.length && <EventColumn events={events} rowHeight={rowHeight} goTo={goTo} />}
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
          <View style={{ width: 12, height: 12, borderRadius: radius.sm, backgroundColor: color(id) }} />
          <Text style={{ color: t.mutedStrong, fontSize: font.sm }}>{name(id)}</Text>
        </View>
      ))}
    </View>
  );
}

/** Pick one of the colors, like a location's, or on the website, any color. */
export function ColorPicker({
  value,
  onChange,
  colors = LOCATION_COLORS,
  label = 'Color on your hours',
}: {
  value: string;
  onChange: (color: string) => void;
  colors?: string[];
  label?: string;
}) {
  const { t } = useTheme();
  const swatch = (color: string, selected: boolean) => ({
    width: 32,
    height: 32,
    borderRadius: 16,
    backgroundColor: color,
    borderWidth: 3,
    borderColor: selected ? t.heading : t.grid,
  });
  const custom = !colors.includes(value);
  return (
    <View style={{ marginBottom: 12 }}>
      {!!label && <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 6 }}>{label}</Text>}
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8 }}>
        {colors.map((color) => (
          <Pressable
            key={color}
            onPress={() => onChange(color)}
            accessibilityRole="radio"
            accessibilityState={{ selected: value === color }}
            accessibilityLabel={color}
            style={swatch(color, value === color)}
          />
        ))}
        {Platform.OS === 'web' && (
          // The browser's own color picker, for any other color.
          <label style={{ display: 'flex', alignItems: 'center', gap: 6, cursor: 'pointer' }}>
            <input
              type="color"
              value={value}
              onChange={(e) => onChange(e.target.value)}
              aria-label="Another color"
              style={{
                width: 32,
                height: 32,
                padding: 0,
                border: `3px solid ${custom ? t.heading : t.border}`,
                borderRadius: 16,
                background: 'none',
                cursor: 'pointer',
              }}
            />
            <span style={{ color: t.mutedStrong, fontFamily: 'inherit', fontSize: font.sm }}>Other</span>
          </label>
        )}
      </View>
    </View>
  );
}

// Travel times are typed in 5-minute steps, up to 8 hours, as the server takes them.
const travelKey = (a: number, b: number) => `${Math.min(a, b)}-${Math.max(a, b)}`;

/** How long it takes to get between each two of the coach's locations, so their free hours leave time to get from
 * one to the next, and an event too close to another somewhere else gets a warning. */
function TravelTimes({
  schedule,
  locations,
  onSaved,
}: {
  schedule: CoachSchedule;
  locations: CoachLocation[];
  onSaved: (schedule: CoachSchedule) => void;
}) {
  const { t } = useTheme();
  const [minutes, setMinutes] = useState<Record<string, string>>(() =>
    Object.fromEntries(schedule.travel.map(([a, b, m]) => [travelKey(a, b), String(m)])),
  );
  const [dirty, setDirty] = useState(false);
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState(false);
  // Google Maps' driving times, by pair, to fill in what's blank.
  const [suggested, setSuggested] = useState<Record<string, number>>({});
  const places = locations.map((l) => `${l.id}:${l.address}`).join('|');
  useEffect(() => {
    if (locations.length < 2) return;
    api.travelSuggestions().then(
      (found) => setSuggested(Object.fromEntries(found.suggestions.map(([a, b, m]) => [travelKey(a, b), m]))),
      () => {},
    );
  }, [places]);
  if (locations.length < 2) return null;

  const sorted = [...locations].sort((a, b) => a.name.localeCompare(b.name));
  const pairs = sorted.flatMap((a, i) => sorted.slice(i + 1).map((b) => [a, b] as const));

  const change = (key: string, text: string) => {
    setMinutes({ ...minutes, [key]: text });
    setDirty(true);
    setNote(null);
  };

  // Pairs left blank that Google Maps has a time for.
  const unfilled = pairs.map(([a, b]) => travelKey(a.id, b.id)).filter((key) => !minutes[key]?.trim() && suggested[key] !== undefined);
  const useAll = () => {
    setMinutes({ ...minutes, ...Object.fromEntries(unfilled.map((key) => [key, String(suggested[key])])) });
    setDirty(true);
    setNote(null);
  };

  const save = async () => {
    const travel: [number, number, number][] = [];
    for (const [a, b] of pairs) {
      const text = minutes[travelKey(a.id, b.id)]?.trim();
      if (!text) continue;
      const n = Number(text);
      if (!/^\d+$/.test(text) || n % 5 || n > 480) {
        setNote({ text: `Enter the minutes from ${a.name} to ${b.name} in 5-minute steps, like 15 or 30.`, kind: 'error' });
        return;
      }
      if (n) travel.push([Math.min(a.id, b.id), Math.max(a.id, b.id), n]);
    }
    setBusy(true);
    try {
      onSaved(await api.saveCoachSchedule({ travel }));
      setDirty(false);
      setNote({ text: 'Travel times saved.', kind: 'success' });
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title="Travel time">
      <Text style={{ color: t.mutedStrong, marginBottom: 8, lineHeight: 20 }}>
        How long it takes to get from one location to the other, either way. Your free hours leave that much time before
        and after an event somewhere else, and you'll be warned when you add an event too close to another. A team event
        counts as being at the location with the same name. Leave it blank for no travel time.
      </Text>
      {unfilled.length > 0 && (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8, marginBottom: 8 }}>
          <Text style={{ color: t.muted, flex: 1, minWidth: 200 }}>
            Suggested times are Google Maps' driving time with a quarter more for traffic, rounded up to 5 minutes. Check
            them before you save.
          </Text>
          <Button label={unfilled.length === 1 ? 'Use the suggestion' : 'Use all suggestions'} kind="secondary" onPress={useAll} />
        </View>
      )}
      <Message text={note?.text ?? null} kind={note?.kind} />
      {pairs.map(([a, b]) => {
        const key = travelKey(a.id, b.id);
        return (
          <View
            key={key}
            style={{ flexDirection: 'row', alignItems: 'center', gap: 8, paddingVertical: 8, borderTopWidth: 1, borderTopColor: t.grid }}
          >
            <View style={{ flex: 1 }}>
              <Text style={{ color: t.text }}>
                {a.name} ↔ {b.name}
              </Text>
              {suggested[key] !== undefined && String(suggested[key]) !== minutes[key]?.trim() && (
                <Text style={{ color: t.muted, fontSize: font.sm }}>
                  Suggested: about {suggested[key]} min by car{' '}
                  <Text style={{ color: t.accent, fontWeight: '600' }} accessibilityRole="button" onPress={() => change(key, String(suggested[key]))}>
                    Use
                  </Text>
                </Text>
              )}
            </View>
            <TextInput
              value={minutes[key] ?? ''}
              onChangeText={(text) => change(key, text)}
              inputMode="numeric"
              placeholder="0"
              placeholderTextColor={t.muted}
              accessibilityLabel={`Minutes between ${a.name} and ${b.name}`}
              style={{ width: 64, borderWidth: 1, borderColor: t.border, borderRadius: radius.md, padding: 8, fontSize: font.md, color: t.text, backgroundColor: t.background, textAlign: 'right' }}
            />
            <Text style={{ color: t.mutedStrong }}>min</Text>
          </View>
        );
      })}
      <View style={{ marginTop: 12 }}>
        <Button label="Save travel times" onPress={save} busy={busy} disabled={!dirty} />
      </View>
    </Card>
  );
}

// sports are the coach's. With more than one, each location says which of them they coach there.
function Locations({ locations, sports, onChanged }: { locations: CoachLocation[]; sports: Sport[]; onChanged: () => void }) {
  const { t } = useTheme();
  const [editing, setEditing] = useState<number | 'new' | null>(null);
  const [name, setName] = useState('');
  const [address, setAddress] = useState('');
  // Where the address is, when it was picked from Google Maps' suggestions.
  const [point, setPoint] = useState<MapPoint | null>(null);
  const [chosen, setChosen] = useState<Sport[]>(sports.slice(0, 1));
  // The location's sports before it was changed, which it keeps even if they're no longer the coach's.
  const [had, setHad] = useState<Sport[]>([]);
  const [color, setColor] = useState(LOCATION_COLORS[0]);
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState(false);

  const open = (location: CoachLocation | 'new') => {
    setEditing(location === 'new' ? 'new' : location.id);
    setName(location === 'new' ? '' : location.name);
    setAddress(location === 'new' ? '' : location.address);
    setPoint(null);
    setChosen(location === 'new' ? sports.slice(0, 1) : location.sports);
    setHad(location === 'new' ? [] : location.sports);
    // A new one starts with a color none of the others use.
    const used = new Set(locations.map((l) => l.color));
    setColor(
      location === 'new'
        ? LOCATION_COLORS.find((c) => !used.has(c)) ?? LOCATION_COLORS[locations.length % LOCATION_COLORS.length]
        : location.color || LOCATION_COLORS[0],
    );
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
      () =>
        editing === 'new'
          ? api.addLocation(name, address, chosen, color, point)
          : api.editLocation(editing as number, name, address, chosen, color, point),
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
        <AddressField
          label="Address (optional)"
          value={address}
          onChangeText={setAddress}
          onName={(found) => !name.trim() && setName(found)}
          onPoint={setPoint}
          placeholder="471 S Roxbury Dr, Beverly Hills"
        />
      </View>
      {sports.length > 1 && (
        <>
          <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 4 }}>Sports you coach here</Text>
          <Text style={{ color: t.muted, marginBottom: 4 }}>Your available times here are for all of them.</Text>
          <SportCheckboxes options={[...sports, ...had]} value={chosen} onChange={setChosen} />
        </>
      )}
      <ColorPicker value={color} onChange={setColor} />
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
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
                <View style={{ width: 14, height: 14, borderRadius: 7, backgroundColor: l.color || t.muted }} />
                <Text style={{ fontSize: font.md, fontWeight: '600', color: t.heading }}>{l.name}</Text>
              </View>
              {sports.length > 1 && <Text style={{ color: t.muted, marginTop: 2 }}>{sportNames(l.sports)}</Text>}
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
  gridSize,
  onGridSize,
  coachZone,
  goTo,
}: {
  day: CalendarDay;
  locations: CoachLocation[];
  // Whether to name each location's sport: for coaches of more than one sport.
  withSport: boolean;
  onSaved: (day: CalendarDay) => void;
  onClose: () => void;
  gridSize: GridSize;
  onGridSize: (size: GridSize) => void;
  // The coach's schedule's time zone, which the date's times are in.
  coachZone: string;
  goTo?: (path: string) => void;
}) {
  const { t } = useTheme();
  const colors = useCalendarColors();
  const places = usePlaces(locations, withSport);
  const [cells, setCells] = useState(() => cellsFrom(day.ranges));
  const [brush, setBrush] = useState<Places>([]);
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState<string | null>(null);
  // In the coach's time zone. Team events take time from when players arrive, as they do off the hours.
  const from = ({ start, arrive }: { start: number; arrive: number | null }) => (arrive !== null && arrive < start ? arrive : start);
  const gridEvents: GridEvent[] = [
    ...day.events.filter((e) => !e.canceled).map((e) => ({
      key: `event-${e.id}`,
      start: e.scheduleTimes.start,
      end: e.scheduleTimes.end,
      label: e.title + dayOf(e.scheduleTimes),
      color: colors.event,
      path: eventPath(e),
    })),
    ...day.teamEvents
      .filter((e) => !e.canceled)
      .map((e) => ({
        key: `team-${e.id}`,
        start: from(e.scheduleTimes),
        end: e.scheduleTimes.end,
        label: `${e.team.name}: ${teamEventName(e)}${dayOf(e.scheduleTimes)}`,
        color: colors.teamEvent,
        path: teamEventPath(e.id),
      })),
    ...day.signedUp.filter((e) => !e.canceled).map((e) => ({
      key: `signup-${e.id}`,
      start: e.scheduleTimes.start,
      end: e.scheduleTimes.end,
      label: `${whose(e.people)}: ${e.title}${dayOf(e.scheduleTimes)}`,
      color: colors.signedUp,
      path: eventPath(e),
    })),
  ];
  // Only what the coach runs takes their time. Their own and their children's teams and sign-ups are just to see.
  const takesTime = day.events.filter((e) => !e.canceled).length + day.teamEvents.filter((e) => e.youRun && !e.canceled).length;
  const justToSee = day.signedUp.filter((e) => !e.canceled).length + day.teamEvents.filter((e) => !e.youRun && !e.canceled).length;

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
    <View style={{ marginTop: 16, padding: 16, borderRadius: radius.lg, borderWidth: 1, borderColor: t.border }}>
      <Text style={{ fontSize: font.lg, fontWeight: '700', color: t.heading }}>{longDate(day.date)}</Text>
      <Text style={{ color: t.mutedStrong, marginTop: 4, marginBottom: 12, lineHeight: 20 }}>
        {day.holiday && `${day.holiday}. `}
        {day.changed ? 'You changed the hours for this date.' : 'Your usual hours for this date.'}{' '}
        {day.ranges.length ? `Available ${rangesLabel(day.ranges, places.name, locations.length > 0)}.` : 'Not available.'}
      </Text>
      {/* In the coach's time zone, then for one somewhere else, its own times there. */}
      {day.events.map((e) => (
        <Text
          key={e.id}
          style={{ color: t.text, marginBottom: 6, opacity: e.canceled ? 0.6 : 1, textDecorationLine: e.canceled ? 'line-through' : 'none' }}
        >
          📅 {e.title}{dayOf(e.scheduleTimes)}, {timeLabel(e.scheduleTimes.start)} – {timeLabel(e.scheduleTimes.end)} at {e.locationName}
          {e.timezone !== coachZone && ` (${timeRange(e.date, e.start, e.end)} ${zoneName(e.timezone)})`}
          {e.canceled && ' · Canceled'}
        </Text>
      ))}
      {day.teamEvents.map((e) => (
        <Text
          key={`team-${e.id}`}
          style={{ color: t.text, marginBottom: 6, opacity: e.canceled ? 0.6 : 1, textDecorationLine: e.canceled ? 'line-through' : 'none' }}
        >
          🏀 {e.team.name}: {teamEventName(e)}{dayOf(e.scheduleTimes)}, {timeLabel(from(e.scheduleTimes))} – {timeLabel(e.scheduleTimes.end)}
          {e.locationName ? ` at ${e.locationName}` : ''}
          {e.timezone !== coachZone && ` (${timeRange(e.date, from(e), e.end)} ${zoneName(e.timezone)})`}
          {e.people.length > 0 && ` · ${whose(e.people)}`}
          {e.canceled && ' · Canceled'}
        </Text>
      ))}
      {day.signedUp.map((e) => (
        <Text
          key={`signup-${e.id}`}
          style={{ color: t.text, marginBottom: 6, opacity: e.canceled ? 0.6 : 1, textDecorationLine: e.canceled ? 'line-through' : 'none' }}
        >
          ✅ {whose(e.people)}: {e.title}{dayOf(e.scheduleTimes)}, {timeLabel(e.scheduleTimes.start)} – {timeLabel(e.scheduleTimes.end)} at {e.locationName}
          {e.timezone !== coachZone && ` (${timeRange(e.date, e.start, e.end)} ${zoneName(e.timezone)})`} · Coach{' '}
          {e.coachName}
          {e.canceled && ' · Canceled'}
        </Text>
      ))}
      {(takesTime > 0 || justToSee > 0) && (
        <Text style={{ color: t.muted, fontSize: font.sm, marginBottom: 12 }}>
          {takesTime > 0 && "Times of the events and teams you run aren't available, even if they're marked below. "}
          {justToSee > 0 && "Your own and your children's teams and sign-ups don't change when you're available."}
        </Text>
      )}
      {note && <Message text={note.text} kind={note.kind} />}
      <PlacePicker locations={locations} brush={brush} onChange={setBrush} color={places.color} name={places.name} />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8 }}>
        <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 12 }}>Grid size</Text>
        <Choice options={GRID_SIZES} value={gridSize} onChange={onGridSize} />
      </View>
      <View style={{ maxWidth: gridEvents.length ? 460 : 260 }}>
        <SlotGrid
          columns={[{ key: day.date, label: 'Available', cells }]}
          brush={brush}
          color={places.color}
          onChange={(_, next) => setCells(next)}
          events={gridEvents}
          rowHeight={Number(gridSize)}
          goTo={goTo}
        />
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

function SpecificDates({
  version,
  locations,
  withSport,
  coachZone,
  family,
  goTo,
}: {
  version: number;
  locations: CoachLocation[];
  withSport: boolean;
  coachZone: string;
  // Whether the coach is also a player or parent, so their own and their children's teams and sign-ups are on it.
  family: boolean;
  goTo?: (path: string) => void;
}) {
  const { t } = useTheme();
  const colors = useCalendarColors();
  const today = todayIso();
  const [days, setDays] = useState<CalendarDay[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [gridSize, setGridSize] = useState<GridSize>('22');
  const monthSize = useMonthSize();
  const page = useCalendarPage(selected);
  const { view, month, start: gridStart, length } = page;

  useEffect(() => {
    AsyncStorage.getItem(GRID_SIZE_KEY).then(
      (saved) => GRID_SIZES.some((g) => g.key === saved) && setGridSize(saved as GridSize),
      () => {},
    );
  }, []);

  const pickGridSize = (size: GridSize) => {
    setGridSize(size);
    AsyncStorage.setItem(GRID_SIZE_KEY, size).catch(() => {});
  };

  // Only the latest load counts: switching between month and week quickly, an earlier answer can come back last.
  const latest = useRef(0);
  const load = useCallback(async () => {
    const asked = ++latest.current;
    setError(null);
    try {
      const found = (await api.coachScheduleCalendar(gridStart, length)).days;
      if (asked === latest.current) setDays(found);
    } catch (e) {
      if (asked === latest.current) setError(errorText(e));
    }
  }, [gridStart, length]);

  useEffect(() => {
    setDays(null);
    load();
  }, [load, version]);

  const move = (by: number) => {
    page.move(by);
    setSelected(null);
  };

  const selectedDay = days?.find((d) => d.date === selected);

  // In the coach's time zone, like their hours.
  const eventsOf = (day: CalendarDay): CalendarItem[] =>
    [
      ...day.events.map((e) => ({
        key: `event-${e.id}`,
        start: e.scheduleTimes.start,
        end: e.scheduleTimes.end,
        label: e.title + dayOf(e.scheduleTimes),
        color: colors.event,
        canceled: e.canceled,
      })),
      ...day.teamEvents.map((e) => ({
        key: `team-${e.id}`,
        start: e.scheduleTimes.start,
        end: e.scheduleTimes.end,
        label: teamEventName(e) + dayOf(e.scheduleTimes),
        color: colors.teamEvent,
        canceled: e.canceled,
      })),
      ...day.signedUp.map((e) => ({
        key: `signup-${e.id}`,
        start: e.scheduleTimes.start,
        end: e.scheduleTimes.end,
        label: e.title + dayOf(e.scheduleTimes),
        color: colors.signedUp,
        canceled: e.canceled,
      })),
    ].sort((a, b) => a.start - b.start);

  return (
    <Card title="Calendar">
      <Text style={{ color: t.mutedStrong, marginBottom: 12, lineHeight: 20 }}>
        Pick a date to add time, take time off, or work on a holiday. Changes for a date replace your weekly hours (in Settings) that day.
        {family && " Your own and your children's practices, games, and sign-ups are on it too, but don't change when you're available."}
      </Text>
      {page.toggle}
      <CalendarHeader page={{ ...page, move }} />
      <Message text={error} />
      {view !== 'timeline' && (
        <View style={{ flexDirection: 'row' }}>
          {WEEKDAYS.map((d) => (
            <Text key={d} style={{ flex: 1, textAlign: 'center', color: t.muted, fontWeight: '600', fontSize: font.xs, marginBottom: 4 }}>
              {d}
            </Text>
          ))}
        </View>
      )}
      {!days ? (
        <ActivityIndicator style={{ marginVertical: 24 }} />
      ) : view === 'timeline' ? (
        <WeekTimeline
          zone={coachZone}
          days={days.map((day) => ({
            date: day.date,
            events: eventsOf(day),
            available: day.openRanges.map(([start, end]) => [start, end]),
            travel: day.travel,
            disabled: day.date < today,
          }))}
          selected={selected}
          onSelect={setSelected}
        />
      ) : (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap' }}>
          {days.map((day) => {
            const inMonth = view !== 'month' || day.date.startsWith(month);
            const past = day.date < today;
            const on = day.date === selected;
            // What's left once there's time to get between locations, with times back to back joined up.
            const open = day.openRanges.reduce<[number, number][]>((joined, [start, end]) => {
              const last = joined[joined.length - 1];
              if (last && last[1] === start) last[1] = end;
              else joined.push([start, end]);
              return joined;
            }, []);
            const available = open.length > 0;
            const summary = available
              ? `${timeLabel(open[0][0], true)}–${timeLabel(open[0][1], true)}${open.length > 1 ? ` +${open.length - 1}` : ''}`
              : day.holiday ?? (day.events.length + day.teamEvents.length + day.signedUp.length ? '' : 'Off');
            const dayEvents = eventsOf(day);
            const background = available ? (past ? t.chip : colors.available) : colors.notAvailable;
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
                    minHeight: dayBoxHeight(view, monthSize.height),
                    borderRadius: radius.md,
                    padding: 4,
                    borderWidth: on ? 2 : 1,
                    borderColor: on ? t.accent : t.grid,
                    backgroundColor: background,
                    opacity: inMonth ? (past ? 0.5 : 1) : 0.35,
                  }}
                >
                  <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
                    <Text style={{ fontWeight: day.date === today ? '800' : '600', color: inkOn(background) }}>
                      {Number(day.date.slice(8))}
                    </Text>
                    {day.changed && <Text style={{ color: t.accent, fontSize: font.tiny }}>●</Text>}
                  </View>
                  {!!summary && (
                    <Text numberOfLines={1} style={{ fontSize: font.tiny, color: inkOn(background, true), marginTop: 2 }}>
                      {summary}
                    </Text>
                  )}
                  <DayEvents events={dayEvents} view={view} limit={monthSize.events} background={background} />
                </View>
              </Pressable>
            );
          })}
        </View>
      )}
      <ColorKey
        items={[
          { color: colors.available, label: 'Available' },
          { color: colors.event, label: 'Your events' },
          { color: colors.teamEvent, label: family ? "Your and your children's teams" : 'Your teams' },
          ...(family ? [{ color: colors.signedUp, label: 'You or your children signed up' }] : []),
        ]}
        note="● You changed that date."
      />
      {view === 'month' && monthSize.picker}
      {selectedDay && (
        <DayEditor
          key={selectedDay.date}
          day={selectedDay}
          locations={locations}
          withSport={withSport}
          goTo={goTo}
          gridSize={gridSize}
          onGridSize={pickGridSize}
          coachZone={coachZone}
          onClose={() => setSelected(null)}
          onSaved={(saved) => setDays((prev) => prev && prev.map((d) => (d.date === saved.date ? saved : d)))}
        />
      )}
    </Card>
  );
}

/** What each color on a calendar means, under it. */
export function ColorKey({ items, note }: { items: { color: string; label: string }[]; note?: string }) {
  const { t } = useTheme();
  return (
    <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', columnGap: 12, rowGap: 4, marginTop: 8 }}>
      {items.map((item) => (
        <View key={item.label} style={{ flexDirection: 'row', alignItems: 'center', gap: 4 }}>
          <View style={{ width: 10, height: 10, borderRadius: radius.sm, backgroundColor: item.color, borderWidth: 1, borderColor: t.border }} />
          <Text style={{ color: t.muted, fontSize: font.xs }}>{item.label}</Text>
        </View>
      ))}
      {!!note && <Text style={{ color: t.muted, fontSize: font.xs }}>{note}</Text>}
    </View>
  );
}

// Who in the family it's for, like "You, Kim".
const whose = (people: { name: string; isYou: boolean }[]) => people.map((p) => (p.isYou ? 'You' : p.name)).join(', ');

export function StatusBadge({ event }: { event: Pick<CoachEvent, 'status' | 'available'> }) {
  const { t } = useTheme();
  const full = event.status === 'full' || event.status === 'canceled';
  return (
    <Text
      style={{
        paddingHorizontal: 8,
        paddingVertical: 2,
        borderRadius: radius.pill,
        overflow: 'hidden',
        fontSize: font.xs,
        fontWeight: '700',
        backgroundColor: full ? t.dangerBg : t.successBg,
        color: full ? t.danger : t.success,
      }}
    >
      {spotsLabel(event)}
    </Text>
  );
}

/** The event's sign-up link, and who's signed up, for its coach. */
// Who's signed up, whether they've paid (for an event with a price), and who canceled. Without canChange (a coach
// working an organization's event), only to see.
export function EventSignups({
  event,
  onChanged,
  onError,
  canChange = true,
}: {
  event: CoachEvent;
  onChanged: (message: string) => void;
  onError: (text: string) => void;
  canChange?: boolean;
}) {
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

  const markPaid = async (signup: EventSignup, paid: boolean) => {
    try {
      await api.markSignupPaid(event.id, signup.id, paid);
      onChanged(paid ? `${signup.name} is marked paid.` : `${signup.name} is marked not paid.`);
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
        <View key={s.id} style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 12, paddingLeft: 12 }}>
          <Text style={{ color: t.text, flexShrink: 1 }}>
            • {s.name}
            {s.signedUpBy !== s.name && <Text style={{ color: t.muted }}> (signed up by {s.signedUpBy})</Text>}
            {!!event.price && (
              <Text style={{ color: s.paid ? t.success : t.warning, fontWeight: '600' }}> · {s.paid ? 'Paid' : 'Not paid'}</Text>
            )}
          </Text>
          {canChange && !!event.price && (
            <Text accessibilityRole="button" style={{ color: t.accent }} onPress={() => markPaid(s, !s.paid)}>
              {s.paid ? 'Mark not paid' : 'Mark paid'}
            </Text>
          )}
          {canChange && (
            <Text accessibilityRole="button" style={{ color: t.accent }} onPress={() => remove(s)}>
              Remove
            </Text>
          )}
        </View>
      ))}
      <Cancellations event={event} />
    </View>
  );
}

// Like "Dec 3 at 4:12 PM".
const momentLabel = (ms: number) =>
  new Date(ms).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });

// How long before the event's start someone canceled, like "2 days before the start", for deciding on refunds.
export function howEarly(event: Pick<CoachEvent, 'date' | 'start' | 'timezone'>, canceledAt: number) {
  const minutes = Math.floor((momentOf(event.date, event.start, event.timezone) - canceledAt) / 60000);
  if (minutes <= 0) return 'after the start';
  const [n, unit] = minutes < 60 ? [minutes, 'minute'] : minutes < 48 * 60 ? [Math.floor(minutes / 60), 'hour'] : [Math.floor(minutes / 1440), 'day'];
  return `${n} ${unit}${n === 1 ? '' : 's'} before the start`;
}

/** For the event's coach: the sign-ups that were canceled, newest first, with when, by whom, and how close to the
 * start, so they can decide on refunds. */
function Cancellations({ event }: { event: CoachEvent }) {
  const { t } = useTheme();
  const list = event.cancellations ?? [];
  if (!list.length) return null;
  const back = new Set((event.signups ?? []).map((s) => s.personId));
  const line = (c: CanceledSignup) =>
    [
      `${c.removed ? 'Removed' : 'Canceled'} by ${c.byYou ? 'you' : c.canceledBy} ${momentLabel(c.canceledAt)}`,
      howEarly(event, c.canceledAt),
      c.paid && 'had paid',
      c.signedUpBy === c.name ? `had signed up ${momentLabel(c.signedUpAt)}` : `signed up by ${c.signedUpBy} ${momentLabel(c.signedUpAt)}`,
      back.has(c.personId) && 'signed up again since',
    ]
      .filter(Boolean)
      .join(' · ');
  return (
    <View style={{ marginTop: 8, gap: 6 }}>
      <Text style={{ color: t.heading, fontWeight: '700' }}>Canceled ({list.length})</Text>
      {list.map((c) => (
        <View key={c.id} style={{ paddingLeft: 12 }}>
          <Text style={{ color: t.text }}>• {c.name}</Text>
          <Text style={{ color: t.muted, paddingLeft: 10, fontSize: font.sm }}>{line(c)}</Text>
        </View>
      ))}
    </View>
  );
}

/** Deletes an event nobody ever signed up for, or else cancels it, once the coach says so. What happened, or null if
 * they changed their mind. For one in a series, apply says which, as already chosen (see EndEventButton): deleting
 * several removes the ones nobody signed up for, and cancels the rest. */
export async function cancelOrDelete(event: CoachEvent, apply: Apply = 'one'): Promise<'deleted' | 'canceled' | null> {
  if (apply !== 'one') {
    await (event.canDelete ? api.deleteEvent(event.id, apply) : api.cancelEvent(event.id, apply));
    return event.canDelete ? 'deleted' : 'canceled';
  }
  if (event.canDelete) {
    if (!(await confirm(`Delete ${event.title} on ${longDate(event.date)}?`, 'Delete'))) return null;
    await api.deleteEvent(event.id);
    return 'deleted';
  }
  const going = event.taken === 1 ? 'The 1 person signed up is' : `The ${event.taken} people signed up are`;
  const after = event.taken
    ? ` ${going} told, and they stay on the list so you can sort out refunds.`
    : ' It stays on your Events tab, with who canceled.';
  if (!(await confirm(`Cancel ${event.title} on ${longDate(event.date)}?${after}`, 'Yes, cancel it'))) return null;
  await api.cancelEvent(event.id);
  return 'canceled';
}

// The button that does that.
export const endLabel = (event: CoachEvent) => (event.canDelete ? 'Delete event' : 'Cancel event');

/** The button that deletes or cancels an event. For one in a series, it first asks which: just it, it and the ones
 * after, or all of them. In a row that wraps, so the choices go underneath. */
export function EndEventButton({
  event,
  kind,
  busy,
  onPress,
}: {
  event: CoachEvent;
  kind: 'secondary' | 'danger';
  busy?: boolean;
  onPress: (apply: Apply) => void;
}) {
  const { t } = useTheme();
  const [asking, setAsking] = useState(false);
  const label = endLabel(event);
  return (
    <>
      <Button label={label} kind={kind} busy={busy} onPress={() => (event.series ? setAsking(!asking) : onPress('one'))} />
      {asking && (
        <View style={{ width: '100%', marginTop: 4 }}>
          <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 6 }}>
            {event.canDelete ? 'Delete which? Ones people signed up for are canceled instead, and they\'re told.' : 'Cancel which? Everyone signed up is told.'}
          </Text>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
            {APPLY_OPTIONS.map((o) => (
              <Button
                key={o.key}
                label={o.label}
                kind="danger"
                onPress={() => {
                  setAsking(false);
                  onPress(o.key);
                }}
              />
            ))}
            <Button label="Keep them" kind="secondary" onPress={() => setAsking(false)} />
          </View>
        </View>
      )}
    </>
  );
}

// A whole number from a form field: null when blank, NaN when it isn't one.
const count = (text: string) => (!text.trim() ? null : /^\d{1,3}$/.test(text.trim()) ? Number(text) : NaN);

export function EventForm({
  event,
  locations,
  sports,
  coachZone,
  organization,
  onSaved,
  onCancel,
  onEnded,
}: {
  event?: CoachEvent;
  // The coach's locations, or for an organization's event, the organization's, which are then the only places.
  locations: CoachLocation[];
  // The coach's sports. With more than one, each location is named with its sports, since two places can have the
  // same name, and a new place asks which it's for.
  sports: Sport[];
  // The coach's schedule's time zone: where their new events are, unless one is somewhere else. For an organization's
  // event, its time zone.
  coachZone: string;
  // For an organization's event: the organization, and its coaches, who can run it or help.
  organization?: { id: number; coaches: ApiUser[] };
  onSaved: (message: string) => void;
  onCancel: () => void;
  // With an event being edited, shows Delete, or Cancel once anyone has signed up.
  onEnded?: (how: 'deleted' | 'canceled') => void;
}) {
  const { t, styles } = useTheme();
  const [title, setTitle] = useState(event?.title ?? '');
  const [slug, setSlug] = useState(event?.slug ?? '');
  const times = useEventTimes(event);
  const [zone, setZone] = useState(event?.timezone ?? coachZone);
  const [locationId, setLocationId] = useState<number | null>(event?.locationId ?? (locations.length === 1 ? locations[0].id : null));
  // An event being edited at a place that isn't on the list, like one only for it, or a location that was removed. It
  // can stay there.
  const ownPlace = event && !locations.some((l) => l.id === event.locationId) ? event : null;
  // Whether the event is at one of the locations (or the place it's already at) or a new place.
  const [where, setWhere] = useState<'saved' | 'new'>(locations.length || ownPlace ? 'saved' : 'new');
  const [coachId, setCoachId] = useState<number | null>(event?.coach?.id ?? (organization?.coaches.length === 1 ? organization.coaches[0].id : null));
  const [otherCoachIds, setOtherCoachIds] = useState<number[]>(event?.otherCoaches?.map((c) => c.id) ?? []);
  const [placeName, setPlaceName] = useState('');
  const [placeAddress, setPlaceAddress] = useState('');
  const [placePoint, setPlacePoint] = useState<MapPoint | null>(null);
  // A new place's sports: ones the coach coaches, or for an organization, any sport, as for its other locations.
  const placeSports = organization ? (Object.keys(SPORTS) as Sport[]) : sports;
  const [newPlaceSports, setNewPlaceSports] = useState<Sport[]>([sports[0] ?? 'basketball']);
  // The event's sport, from its location's. An event keeps a sport since taken off its location.
  const chosenLocation = locations.find((l) => l.id === locationId);
  const sportChoices = [
    ...new Set<Sport>([
      ...(where === 'new' ? newPlaceSports : (chosenLocation?.sports ?? [])),
      ...(where === 'saved' && event && locationId === event.locationId ? [event.sport] : []),
    ]),
  ];
  const [sport, setSport] = useState<Sport | null>(event?.sport ?? null);
  const eventSport = sport && sportChoices.includes(sport) ? sport : sportChoices[0];
  // Whether a new place is added to the coach's (or organization's) locations, or is only for this event.
  const [savePlace, setSavePlace] = useState(true);
  const [description, setDescription] = useState(event?.description ?? '');
  const [capacity, setCapacity] = useState(event?.capacity?.toString() ?? '');
  const [reserved, setReserved] = useState(event?.reserved ? String(event.reserved) : '');
  const [minAge, setMinAge] = useState(event?.minAge?.toString() ?? '');
  const [maxAge, setMaxAge] = useState(event?.maxAge?.toString() ?? '');
  const [price, setPrice] = useState(priceText(event?.price ?? null));
  // At $0, "Free" unless they chose to show nothing.
  const [showFree, setShowFree] = useState(event?.price === 0 ? event.showFree : true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const repeat = useRepeat();
  // For a new series: whether families sign up for every date at once, like a camp, or for each on its own.
  const [signup, setSignup] = useState<EventSeries['signup']>('all');
  // For an event in a series: which ones a change is for, and when the series ends.
  const [apply, setApply] = useState<Apply>('one');
  const [until, setUntil] = useState(event?.series ? showDate(event.series.until) : '');
  const [ending, setEnding] = useState(false);
  const places = usePlaces(locations, sports.length > 1);

  const save = async () => {
    const when = times.read();
    const repeating = event || typeof when === 'string' ? null : repeat.read(when.date);
    const numbers = { capacity: count(capacity), reserved: count(reserved) ?? 0, minAge: count(minAge), maxAge: count(maxAge) };
    const problem = !title.trim()
      ? 'Enter a title.'
      : typeof when === 'string'
        ? when
        : typeof repeating === 'string'
          ? repeating
          : when.start % 15 || when.end % 15
          ? 'Times must be on the quarter hour, like 2:15 PM.'
          : where === 'saved' && locationId === null
            ? 'Choose a location.'
            : organization && coachId === null
              ? 'Choose the coach running it.'
              : where === 'new' && (!placeName.trim() || !placeAddress.trim())
                ? "Enter the place's name and address."
              : where === 'new' && !newPlaceSports.length
                ? 'Choose at least one sport for the place.'
                : Object.values(numbers).some((n) => Number.isNaN(n))
                  ? 'Enter the number of people, reserved spots, and ages as whole numbers.'
                  : Number.isNaN(parsePrice(price))
                    ? 'Enter the price in dollars, like 25 or 25.50, up to $100,000.'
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
    const place = where === 'saved' ? { locationId: locationId! } : { newLocation: { name: placeName, address: placeAddress, sports: newPlaceSports, save: savePlace, ...placePoint } };
    const fields: EventFields = {
      title,
      slug: slug || null,
      description,
      ...(when as EventTimesValue),
      timezone: zone,
      ...place,
      ...(eventSport && { sport: eventSport }),
      ...numbers,
      price: parsePrice(price),
      showFree: parsePrice(price) === 0 && showFree,
      ...(repeating && typeof repeating !== 'string' && { repeat: { ...repeating, signup } }),
    };
    const save = (f: EventFields) => {
      if (!organization) return event ? api.editEvent(event.id, f, apply) : api.addEvent(f);
      const withCoaches = { ...f, coachId: coachId!, otherCoachIds: otherCoachIds.filter((id) => id !== coachId) };
      return event ? api.editEvent(event.id, withCoaches, apply) : api.addOrganizationEvent(organization.id, withCoaches);
    };
    try {
      try {
        await save(fields);
      } catch (e) {
        // Too close to another event somewhere else to get there in time: they can save it anyway.
        if (!(e instanceof ApiError && e.status === 409 && (await confirm(`${e.message} Save it anyway?`, 'Save anyway')))) throw e;
        await save({ ...fields, travelOk: true });
      }
      onSaved(event ? 'Event saved.' : 'Event added.');
    } catch (e) {
      // Saving anyway was turned down.
      if (!(e instanceof ApiError && e.status === 409)) setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  // A later end adds the dates up to it, and an earlier one removes or cancels the ones after it.
  const changeEnd = async () => {
    const last = toIsoDate(until);
    if (!event?.series || !last) {
      setError('Enter the last date it repeats as MM/DD/YYYY.');
      return;
    }
    setEnding(true);
    setError(null);
    try {
      await api.changeEventSeriesEnd(event.series.id, last);
      onSaved(last > event.series.until ? 'Added the dates up to then.' : 'Ended it sooner. Anyone signed up for the dates after was told.');
    } catch (e) {
      setError(errorText(e));
    } finally {
      setEnding(false);
    }
  };

  const remove = async (which: Apply) => {
    if (!event || !onEnded) return;
    setDeleting(true);
    setError(null);
    try {
      const how = await cancelOrDelete(event, which);
      if (how) onEnded(how);
      else setDeleting(false);
    } catch (e) {
      setError(errorText(e));
      setDeleting(false);
    }
  };

  return (
    <View style={{ marginTop: 12, padding: 16, borderRadius: radius.lg, borderWidth: 1, borderColor: t.border }}>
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
      <EventTimesField times={times} zone={zone} usual={coachZone} onZone={setZone} instead="set it to repeat every day instead." />
      {!event && <RepeatField repeat={repeat} firstDate={toIsoDate(times.startDate)} />}
      {!event && !!repeat.every && (
        <>
          <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 4 }}>Families sign up for</Text>
          <Choice
            options={[
              { key: 'all' as const, label: 'The whole series at once' },
              { key: 'each' as const, label: 'Each date on its own' },
            ]}
            value={signup}
            onChange={setSignup}
          />
          <Text style={{ color: t.muted, fontSize: font.sm, marginTop: -6, marginBottom: 12 }}>
            {signup === 'all'
              ? 'Like a camp: signing up is for every date, until the first one starts.'
              : 'Like a weekly clinic: each date has its own sign-ups and spots.'}
          </Text>
        </>
      )}
      {event?.series && (
        <View style={{ marginBottom: 12 }}>
          <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 4 }}>
            Repeats {repeatLabel(event.series)}
            {event.series.signup === 'all' ? ', signed up for all at once' : ''}, until
          </Text>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8 }}>
            <TextInput
              accessibilityLabel="Repeats until"
              value={until}
              onChangeText={(v) => setUntil(typeDate(v))}
              placeholder="MM/DD/YYYY"
              placeholderTextColor={t.muted}
              inputMode="numeric"
              style={{ width: 130, borderWidth: 1, borderColor: t.border, borderRadius: radius.md, padding: 10, fontSize: font.md, color: t.text, backgroundColor: t.background }}
            />
            <Button label="Change the end" kind="secondary" onPress={changeEnd} busy={ending} disabled={toIsoDate(until) === event.series.until} />
          </View>
          <Text style={{ color: t.muted, fontSize: font.sm, marginTop: 4 }}>
            A later date adds the dates up to it. An earlier one removes the ones after it, or cancels them if anyone signed up.
          </Text>
        </View>
      )}
      {organization && (
        <>
          <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 6 }}>Coach running it</Text>
          {organization.coaches.length ? (
            <Choice options={organization.coaches.map((c) => ({ key: String(c.id), label: fullName(c) }))} value={String(coachId)} onChange={(id) => setCoachId(Number(id))} />
          ) : (
            <Text style={{ color: t.muted, marginBottom: 12 }}>Add a coach to the organization's staff first.</Text>
          )}
          {organization.coaches.length > 1 && (
            <>
              <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 6 }}>Other coaches working it (optional)</Text>
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
                {organization.coaches
                  .filter((c) => c.id !== coachId)
                  .map((c) => {
                    const on = otherCoachIds.includes(c.id);
                    return (
                      <Pressable
                        key={c.id}
                        onPress={() => setOtherCoachIds(on ? otherCoachIds.filter((id) => id !== c.id) : [...otherCoachIds, c.id])}
                        accessibilityRole="checkbox"
                        accessibilityState={{ checked: on }}
                        style={[styles.chip, on && styles.chipOn]}
                      >
                        <Text style={[styles.chipText, on && styles.chipTextOn]}>{fullName(c)}</Text>
                      </Pressable>
                    );
                  })}
              </View>
            </>
          )}
          <Text style={{ color: t.muted, fontSize: font.sm, marginTop: -6, marginBottom: 12 }}>
            It's on each of their calendars and takes their time, and they're told when they're put on it.
          </Text>
        </>
      )}
      <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 6 }}>Location</Text>
      {(locations.length > 0 || ownPlace) && (
        <Choice
          options={[
            { key: 'saved', label: ownPlace && !locations.length ? 'Where it is now' : organization ? 'One of its locations' : 'One of my locations' },
            { key: 'new', label: 'A new place' },
          ]}
          value={where}
          onChange={setWhere}
        />
      )}
      {where === 'new' ? (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
          <Field label="Place" value={placeName} onChangeText={setPlaceName} maxLength={100} placeholder="Lincoln Gym" />
          <AddressField
            label="Address"
            value={placeAddress}
            onChangeText={setPlaceAddress}
            onName={(found) => !placeName.trim() && setPlaceName(found)}
            onPoint={setPlacePoint}
            organizationId={organization?.id}
            placeholder="123 Main St"
          />
          {placeSports.length > 1 && (
            <View style={{ width: '100%' }}>
              <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 4 }}>{organization ? 'Sports here' : 'Sports you coach here'}</Text>
              <SportCheckboxes options={placeSports} value={newPlaceSports} onChange={setNewPlaceSports} />
            </View>
          )}
          <View style={{ width: '100%', marginBottom: 12 }}>
            <Checkbox
              label={organization ? "Save to the organization's locations" : 'Save to my locations'}
              checked={savePlace}
              onPress={() => setSavePlace(!savePlace)}
            />
            <Text style={{ color: t.muted, fontSize: font.sm }}>
              {!savePlace
                ? "It's only for this event."
                : organization
                  ? 'So it can be used again for its other events.'
                  : 'So you can use it again, and mark your available times there.'}
            </Text>
          </View>
        </View>
      ) : (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
          {ownPlace && (
            <Pressable
              onPress={() => setLocationId(ownPlace.locationId)}
              accessibilityRole="radio"
              accessibilityState={{ selected: locationId === ownPlace.locationId }}
              style={[styles.chip, locationId === ownPlace.locationId && styles.chipOn]}
            >
              <Text style={[styles.chipText, locationId === ownPlace.locationId && styles.chipTextOn]}>{ownPlace.locationName}</Text>
            </Pressable>
          )}
          {locations.map((l) => (
            <Pressable
              key={l.id}
              onPress={() => setLocationId(l.id)}
              accessibilityRole="radio"
              accessibilityState={{ selected: locationId === l.id }}
              style={[styles.chip, locationId === l.id && styles.chipOn]}
            >
              <Text style={[styles.chipText, locationId === l.id && styles.chipTextOn]}>{places.name(l.id)}</Text>
            </Pressable>
          ))}
        </View>
      )}
      {sportChoices.length > 1 && (
        <>
          <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 4 }}>Sport</Text>
          <Choice options={sportChoices.map((key) => ({ key, label: SPORTS[key].name }))} value={eventSport} onChange={setSport} />
        </>
      )}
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
      <PriceField
        label="Price per person (optional)"
        hint={`In dollars. Shown on the event page.${event?.series || repeat.every ? ' For each date.' : ''}`}
        value={price}
        onChange={setPrice}
        showFree={showFree}
        onShowFree={setShowFree}
        where="the event page"
      />
      <Field label="Description (optional)" value={description} onChangeText={setDescription} multiline placeholder="Bring water and a ball." />
      {event?.series && (
        <>
          <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 4 }}>Change</Text>
          <Choice options={APPLY_OPTIONS} value={apply} onChange={setApply} />
        </>
      )}
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        <Button label={event ? 'Save event' : 'Add event'} onPress={save} busy={busy} />
        <Button label="Cancel" kind="secondary" onPress={onCancel} />
        {event && onEnded && <EndEventButton event={event} kind="danger" onPress={remove} busy={deleting} />}
      </View>
    </View>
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

  const heading = { fontSize: font.md, fontWeight: '700' as const, color: t.heading, marginTop: 16, marginBottom: 4 };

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
      <Text style={{ color: t.muted, fontSize: font.xs, marginTop: 8 }}>
        When a public or federal holiday falls on a weekend, the weekday it's observed is off too.
      </Text>
      <View style={{ marginTop: 16 }}>
        <Button label="Save days off" onPress={save} busy={busy} disabled={!dirty} />
      </View>
      <Modal visible={!!asking} transparent animationType="fade" onRequestClose={() => setAsking(null)}>
        <View style={{ flex: 1, backgroundColor: t.backdrop, justifyContent: 'center', alignItems: 'center', padding: 24 }}>
          {asking && (
            <View style={{ backgroundColor: t.surface, borderRadius: radius.xl, padding: 20, maxWidth: 440, width: '100%' }}>
              <Text accessibilityRole="header" style={{ fontSize: font.lg, fontWeight: '700', color: t.heading }}>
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

// What the Events tab needs to list the coach's events and add or change the ones they run.
export type EventsTabProps = {
  locations: CoachLocation[];
  sports: Sport[];
  coachZone: string;
  // Changes when their events do, to load them again.
  version: number;
  onChanged: () => void;
};

// events is the Events tab, and colors the Settings tab's colors. goTo opens another page of the website, like an
// event's. Without it (in the phone app), the website opens.
export function CoachScheduleScreen({
  user,
  events,
  colors,
  goTo,
}: {
  user: ApiUser;
  events: (props: EventsTabProps) => React.ReactNode;
  colors: React.ReactNode;
  goTo?: (path: string) => void;
}) {
  const { t } = useTheme();
  const [schedule, setSchedule] = useState<CoachSchedule | null>(null);
  const [locations, setLocations] = useState<CoachLocation[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Bumped after changes that affect other sections, so they reload.
  const [version, setVersion] = useState(0);
  // Bumped when locations change, which can change the weekly hours, so that grid starts over.
  const [weeklyKey, setWeeklyKey] = useState(0);
  const [section, setSection] = useState<Section>('calendar');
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

  // An event can add a place to their locations.
  const eventsChanged = () => {
    load();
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
      <Text style={{ fontSize: font.xxl, fontWeight: '800', color: t.heading }}>Calendar</Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 12 }}>
        <Text style={{ color: t.mutedStrong }}>Times are in {zoneName(schedule.timezone)}.</Text>
        {deviceZone && deviceZone !== schedule.timezone && (
          <Button
            label={`Use ${zoneName(deviceZone)}`}
            kind="secondary"
            onPress={() => api.saveCoachSchedule({ timezone: deviceZone }).then(saved, (e) => setError(errorText(e)))}
          />
        )}
      </View>
      <Message text={error} />
      <Choice options={SECTIONS} value={section} onChange={setSection} />
      {/* Hidden rather than removed, so switching sections keeps unsaved changes. */}
      <View style={{ gap: 16, display: section === 'calendar' ? 'flex' : 'none' }}>
        <SpecificDates
          version={version}
          locations={locations}
          withSport={activeSports(user).length > 1}
          coachZone={schedule.timezone}
          family={hasOwnCalendar(user)}
          goTo={goTo}
        />
        <CalendarFeedCard user={user} />
      </View>
      <View style={{ display: section === 'events' ? 'flex' : 'none' }}>
        {events({ locations, sports: activeSports(user), coachZone: schedule.timezone, version, onChanged: eventsChanged })}
      </View>
      <View style={{ gap: 16, display: section === 'settings' ? 'flex' : 'none' }}>
        <Locations locations={locations} sports={activeSports(user)} onChanged={locationsChanged} />
        <TravelTimes key={`travel-${weeklyKey}`} schedule={schedule} locations={locations} onSaved={saved} />
        <WeeklyHours key={weeklyKey} schedule={schedule} locations={locations} withSport={activeSports(user).length > 1} onSaved={saved} />
        <DaysOff schedule={schedule} onSaved={saved} />
        {colors}
      </View>
    </View>
  );
}
