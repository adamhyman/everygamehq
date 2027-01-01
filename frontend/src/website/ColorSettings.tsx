// The Colors section of a calendar's Settings: sample days in light and dark mode, and a picker for each color.
// Colors are saved to the person's account, so their calendar looks the same on every phone and computer.
import { useCallback, useContext, useEffect, useRef, useState } from 'react';
import { Pressable, Text, View } from 'react-native';

import { DARK_THEME, LIGHT_THEME, useTheme, font, radius } from '../theme';
import { api, ApiError, type ApiUser } from './api';
import {
  CalendarColorsContext,
  inkOn,
  USUAL_CALENDAR_COLORS,
  useColorMode,
  type CalendarColorKey,
  type CalendarColors,
  type ColorMode,
} from './calendarColors';
import { type CalendarItem, ColorPicker, DayEvents, timeLabel } from './CoachScheduleScreen';
import { Button, Card, confirm, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

// Colors are saved this long after the last change, so dragging around the browser's color picker saves once.
const SAVE_AFTER_MS = 600;

/** Gives the calendar inside it the colors this person picked, and saves the ones they change. */
export function CalendarColorsProvider({
  user,
  onUserChanged,
  children,
}: {
  user: ApiUser;
  onUserChanged?: (user: ApiUser) => void;
  children: React.ReactNode;
}) {
  const [picked, setPicked] = useState<CalendarColors>(user.calendarColors ?? {});
  const [error, setError] = useState<string | null>(null);
  const waiting = useRef<CalendarColors | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const userChanged = useRef(onUserChanged);
  userChanged.current = onUserChanged;

  const save = useCallback(async () => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    const colors = waiting.current;
    if (!colors) return;
    waiting.current = null;
    try {
      userChanged.current?.(await api.setCalendarColors(colors));
    } catch (e) {
      setError(errorText(e));
    }
  }, []);

  // Leaving the page saves what's still waiting.
  useEffect(() => () => void save(), [save]);

  const change = useCallback(
    (colors: CalendarColors) => {
      setPicked(colors);
      setError(null);
      waiting.current = colors;
      if (timer.current) clearTimeout(timer.current);
      timer.current = setTimeout(save, SAVE_AFTER_MS);
    },
    [save],
  );

  return <CalendarColorsContext.Provider value={{ picked, change, error }}>{children}</CalendarColorsContext.Provider>;
}

// Colors to choose from for each, besides any color on the website. The usual one is first.
const PRESETS: Record<ColorMode, { day: string[]; available: string[]; event: string[] }> = {
  light: {
    day: ['#f8f9fa', '#ffffff', '#e9ecef', '#dee2e6', '#fff9db', '#e7f5ff', '#fff0f6', '#f3f0ff'],
    available: ['#d3f9d8', '#ebfbee', '#b2f2bb', '#c3fae8', '#d0ebff', '#fff3bf', '#ffe8cc', '#e5dbff'],
    event: ['#f08c00', '#1971c2', '#fcc419', '#e8590c', '#7048e8', '#0c8599', '#2f9e44', '#c2255c'],
  },
  dark: {
    day: ['#121416', '#000000', '#1f2326', '#2b3035', '#343a40', '#1b2a3a', '#2a1f33', '#2e2616'],
    available: ['#d3f9d8', '#b2f2bb', '#2b8a3e', '#2f9e44', '#087f5b', '#1864ab', '#5f3dc4', '#e67700'],
    event: ['#fab005', '#4dabf7', '#ffe066', '#ff922b', '#9775fa', '#3bc9db', '#69db7c', '#f783ac'],
  },
};

const MODES: { mode: ColorMode; title: string }[] = [
  { mode: 'light', title: 'Light mode' },
  { mode: 'dark', title: 'Dark mode' },
];

/** The Colors section. available: whether the calendar shows when they're available (coaches). signedUp: whether it
 * shows their family's sign-ups apart from the events they run (coaches who are also a player or parent). */
export function ColorSettings({ available, signedUp }: { available: boolean; signedUp: boolean }) {
  const { t } = useTheme();
  const { picked, change, error } = useContext(CalendarColorsContext);
  const current = useColorMode();
  const restore = async () => {
    if (!(await confirm('Go back to the default colors for light and dark mode?', 'Restore'))) return;
    change?.({});
    setOpen(null);
  };
  // The one color whose picker is open, like "dark-event".
  const [open, setOpen] = useState<string | null>(null);
  return (
    <Card title="Colors">
      <Text style={{ color: t.mutedStrong, marginBottom: 12, lineHeight: 20 }}>
        Pick the colors on your calendar. Light mode and dark mode each have their own; you're seeing {current} mode now.
        They're saved to your account, so they're the same on your phone and computer.
      </Text>
      <Message text={error ?? null} />
      {MODES.map(({ mode, title }) => (
        <ModeColors key={mode} mode={mode} title={title} available={available} signedUp={signedUp} open={open} onOpen={setOpen} />
      ))}
      <View style={{ alignItems: 'flex-start' }}>
        <Button label="Restore default colors" kind="secondary" onPress={restore} disabled={!Object.keys(picked).length} />
      </View>
    </Card>
  );
}

function ModeColors({
  mode,
  title,
  available,
  signedUp,
  open,
  onOpen,
}: {
  mode: ColorMode;
  title: string;
  available: boolean;
  signedUp: boolean;
  open: string | null;
  onOpen: (key: string | null) => void;
}) {
  const { t } = useTheme();
  const { picked, change } = useContext(CalendarColorsContext);
  const colors = { ...USUAL_CALENDAR_COLORS[mode], ...picked[mode] };
  // The samples are drawn on that mode's page, so they look as they will.
  const page = (mode === 'dark' ? DARK_THEME : LIGHT_THEME).t;
  const events: CalendarItem[] = [
    { key: 'event', start: 9 * 60, label: 'Shooting clinic', color: colors.event, canceled: false },
    { key: 'team', start: 17 * 60, label: 'Practice', color: colors.teamEvent, canceled: false },
    ...(signedUp ? [{ key: 'signedUp', start: 19 * 60, label: 'Skills camp', color: colors.signedUp, canceled: false }] : []),
  ];
  const rows: { key: CalendarColorKey; label: string; presets: string[] }[] = [
    { key: 'notAvailable', label: available ? "Days you're not available" : 'Days', presets: PRESETS[mode].day },
    ...(available ? [{ key: 'available' as const, label: 'Days you are available', presets: PRESETS[mode].available }] : []),
    { key: 'event', label: 'Events people sign up for', presets: PRESETS[mode].event },
    { key: 'teamEvent', label: 'Team events', presets: PRESETS[mode].event },
    ...(signedUp ? [{ key: 'signedUp' as const, label: "Your family's sign-ups", presets: PRESETS[mode].event }] : []),
  ];
  const pick = (key: CalendarColorKey, color: string) => change?.({ ...picked, [mode]: { ...picked[mode], [key]: color } });
  const changed = rows.some((row) => picked[mode]?.[row.key]);
  const reset = () => {
    const { [mode]: _, ...others } = picked;
    change?.(others);
    onOpen(null);
  };
  // Outside the month is the day it would be, faded.
  const outside = available ? colors.available : colors.notAvailable;
  return (
    <View style={{ marginTop: 8, marginBottom: 16 }}>
      <Text style={{ fontSize: font.md, fontWeight: '700', color: t.heading, marginBottom: 8 }}>{title}</Text>
      <View style={{ flexDirection: 'row', gap: 8, padding: 8, borderRadius: radius.md, backgroundColor: page.background, borderWidth: 1, borderColor: t.grid }}>
        <SampleDay label={available ? 'Not available' : 'A day'} day={14} background={colors.notAvailable} border={page.grid} caption={page.muted} events={events} />
        <SampleDay label="Outside the month" day={1} background={outside} faded border={page.grid} caption={page.muted} events={events} hours={available} />
        {available && (
          <SampleDay label="Available" day={15} background={colors.available} border={page.grid} caption={page.muted} events={events} hours />
        )}
      </View>
      <View style={{ marginTop: 8 }}>
        {rows.map((row) => {
          const id = `${mode}-${row.key}`;
          const isOpen = open === id;
          return (
            <View key={row.key} style={{ borderTopWidth: 1, borderTopColor: t.grid }}>
              <Pressable
                onPress={() => onOpen(isOpen ? null : id)}
                accessibilityRole="button"
                accessibilityState={{ expanded: isOpen }}
                accessibilityLabel={`${title}: ${row.label}, ${colors[row.key]}`}
                style={{ flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 10 }}
              >
                <View style={{ width: 24, height: 24, borderRadius: radius.sm, backgroundColor: colors[row.key], borderWidth: 1, borderColor: t.border }} />
                <Text style={{ flex: 1, color: t.text }}>{row.label}</Text>
                <Text style={{ color: t.accent }}>{isOpen ? 'Done' : 'Change'}</Text>
              </Pressable>
              {isOpen && <ColorPicker value={colors[row.key]} onChange={(color) => pick(row.key, color)} colors={row.presets} label="" />}
            </View>
          );
        })}
      </View>
      {changed && (
        <Pressable onPress={reset} accessibilityRole="button" style={{ alignSelf: 'flex-start', paddingVertical: 6 }}>
          <Text style={{ color: t.accent }}>Back to the usual colors</Text>
        </Pressable>
      )}
    </View>
  );
}

/** One made-up date's box, like the calendar's, with a few events in it. hours shows a coach's available hours. */
function SampleDay({
  label,
  day,
  background,
  border,
  caption,
  events,
  faded = false,
  hours = false,
}: {
  label: string;
  day: number;
  background: string;
  border: string;
  caption: string;
  events: CalendarItem[];
  faded?: boolean;
  hours?: boolean;
}) {
  return (
    <View style={{ flex: 1, minWidth: 0 }}>
      <View style={{ minHeight: 100, borderRadius: radius.md, padding: 4, borderWidth: 1, borderColor: border, backgroundColor: background, opacity: faded ? 0.35 : 1 }}>
        <Text style={{ fontWeight: '600', color: inkOn(background) }}>{day}</Text>
        {hours && (
          <Text numberOfLines={1} style={{ fontSize: font.tiny, color: inkOn(background, true), marginTop: 2 }}>
            {timeLabel(9 * 60, true)}–{timeLabel(17 * 60, true)}
          </Text>
        )}
        <DayEvents events={events} view="month" limit={events.length} background={background} />
      </View>
      <Text numberOfLines={2} style={{ fontSize: font.xs, color: caption, textAlign: 'center', marginTop: 4 }}>
        {label}
      </Text>
    </View>
  );
}
