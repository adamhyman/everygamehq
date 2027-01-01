// When an event is, as its form asks: the date and time it starts, to the time and date it ends, typed in like
// 12/31/2026 and 2:00 PM, and its time zone. It can end on a later date, for up to MAX_EVENT_DAYS.
import { useRef, useState } from 'react';
import { Pressable, Text, TextInput, View } from 'react-native';

import { font, radius, useTheme } from '../theme';
import { showDate, toIsoDate, typeDate, type Repeat } from './api';
import { addDays, parseTime, timeLabel, weekdayOf } from './CoachScheduleScreen';
import { zoneName } from './timezones';
import { Choice, Field, Message, TimeZoneField } from './ui';

const DAY = 24 * 60;
// As the server allows (scheduling/times.py).
export const MAX_EVENT_DAYS = 14;

const dayNumber = (iso: string) => Date.parse(`${iso}T00:00:00Z`) / 86_400_000;

// Like "2 days, 20 hours".
function lengthLabel(minutes: number) {
  const parts: [number, string][] = [[Math.floor(minutes / DAY), 'day'], [Math.floor((minutes % DAY) / 60), 'hour'], [minutes % 60, 'minute']];
  return parts
    .filter(([n]) => n)
    .map(([n, unit]) => `${n} ${unit}${n === 1 ? '' : 's'}`)
    .join(', ');
}

export type EventTimesValue = { date: string; start: number; end: number };

/** What's typed in for an event's times. read() gives the times to save, or what's wrong with them. */
export function useEventTimes(event?: EventTimesValue) {
  const [startDate, setStartDate] = useState(event ? showDate(event.date) : '');
  const [startTime, setStartTime] = useState(event ? timeLabel(event.start) : '');
  const [endTime, setEndTime] = useState(event ? timeLabel(event.end) : '');
  const [endDate, setEndDate] = useState(event ? showDate(addDays(event.date, Math.floor(event.end / DAY))) : '');
  // Where it started when last looked at, so moving the start can move the end with it.
  const lastStart = useRef(event ? { date: event.date, start: event.start } : null);

  const parseStart = () => {
    const date = toIsoDate(startDate);
    const start = parseTime(startTime);
    return date && start !== null ? { date, start } : null;
  };

  const read = (): EventTimesValue | string => {
    const date = toIsoDate(startDate);
    const lastDate = endDate.trim() ? toIsoDate(endDate) : date;
    const start = parseTime(startTime);
    const endsAt = parseTime(endTime);
    if (!date) return 'Enter the date as MM/DD/YYYY.';
    if (!lastDate) return 'Enter the end date as MM/DD/YYYY.';
    if (start === null || endsAt === null) return 'Enter the start and end times, like 2:00 PM.';
    const end = (dayNumber(lastDate) - dayNumber(date)) * DAY + endsAt;
    if (end <= start) return 'The event has to end after it starts.';
    if (end - start > MAX_EVENT_DAYS * DAY) return `An event can be at most ${MAX_EVENT_DAYS} days long. For longer, add it more than once.`;
    return { date, start, end };
  };

  // Once the start is changed, the end moves with it, so the event stays as long. With no end date yet, it's the
  // start's.
  const startChanged = () => {
    const now = parseStart();
    if (!now) return;
    const before = lastStart.current;
    lastStart.current = now;
    const lastDate = endDate.trim() ? toIsoDate(endDate) : null;
    const endsAt = parseTime(endTime);
    if (!before || !lastDate || endsAt === null) {
      if (!endDate.trim()) setEndDate(showDate(now.date));
      return;
    }
    const moved = (dayNumber(now.date) - dayNumber(before.date)) * DAY + now.start - before.start;
    if (!moved) return;
    const end = (dayNumber(lastDate) - dayNumber(before.date)) * DAY + endsAt + moved;
    const endDay = Math.floor(end / DAY);
    setEndDate(showDate(addDays(before.date, endDay)));
    setEndTime(timeLabel(end - endDay * DAY));
  };

  const value = read();
  return {
    startDate,
    startTime,
    endTime,
    endDate,
    setStartDate: (text: string) => setStartDate(typeDate(text)),
    setStartTime,
    setEndTime,
    setEndDate: (text: string) => setEndDate(typeDate(text)),
    startChanged,
    read,
    // How long it is, once its times make sense.
    length: typeof value === 'string' ? null : value.end - value.start,
  };
}

/** The row of an event's times, like "12/31/2026 2:00 PM to 4:00 PM 12/31/2026", and its time zone: usual unless
 * it's somewhere else. Past 24 hours, it warns that the event takes all that time, and suggests what to do instead
 * for something that meets part of each day. */
export function EventTimesField({
  times,
  zone,
  usual,
  onZone,
  instead,
}: {
  times: ReturnType<typeof useEventTimes>;
  zone: string;
  usual: string;
  onZone: (zone: string) => void;
  // How to add something that meets part of each day, like "add each day as its own event instead."
  instead: string;
}) {
  const { t } = useTheme();
  const [choosing, setChoosing] = useState(zone !== usual);
  const input = (label: string, value: string, onChangeText: (text: string) => void, placeholder: string, width: number, onBlur?: () => void) => (
    <TextInput
      accessibilityLabel={label}
      value={value}
      onChangeText={onChangeText}
      onBlur={onBlur}
      placeholder={placeholder}
      placeholderTextColor={t.muted}
      inputMode={placeholder.includes('/') ? 'numeric' : undefined}
      style={{ width, borderWidth: 1, borderColor: t.border, borderRadius: radius.md, padding: 10, fontSize: font.md, color: t.text, backgroundColor: t.background }}
    />
  );
  return (
    <View style={{ marginBottom: 12 }}>
      <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 4 }}>When</Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8 }}>
        <View style={{ flexDirection: 'row', gap: 8 }}>
          {input('Start date', times.startDate, times.setStartDate, 'MM/DD/YYYY', 130, times.startChanged)}
          {input('Start time', times.startTime, times.setStartTime, '2:00 PM', 105, times.startChanged)}
        </View>
        <Text style={{ color: t.mutedStrong }}>to</Text>
        <View style={{ flexDirection: 'row', gap: 8 }}>
          {input('End time', times.endTime, times.setEndTime, '4:00 PM', 105)}
          {input('End date', times.endDate, times.setEndDate, 'MM/DD/YYYY', 130)}
        </View>
        <Pressable onPress={() => setChoosing(!choosing)} accessibilityRole="button" accessibilityLabel="Time zone">
          <Text style={{ color: t.accent }}>{zone === usual ? 'Time zone' : zoneName(zone)}</Text>
        </Pressable>
      </View>
      {choosing && (
        <View style={{ marginTop: 12 }}>
          <TimeZoneField label="Time zone" value={zone} onChange={onZone} />
          {zone !== usual && (
            <Pressable
              onPress={() => {
                onZone(usual);
                setChoosing(false);
              }}
              accessibilityRole="button"
              style={{ marginTop: -4 }}
            >
              <Text style={{ color: t.accent }}>Use {zoneName(usual)}</Text>
            </Pressable>
          )}
        </View>
      )}
      {times.length !== null && times.length > DAY && (
        <View style={{ marginTop: 12 }}>
          <Message
            kind="info"
            text={`This event runs for ${lengthLabel(times.length)}, and takes all of your time until it ends. If it meets for part of each day, like a camp from 9 to 3, ${instead}`}
          />
        </View>
      )}
    </View>
  );
}

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

/** How a new event repeats, as typed in. read(firstDate) gives what to send: null for not repeating, or what's
 * wrong. */
export function useRepeat() {
  const [every, setEvery] = useState<'' | Repeat['every']>('');
  const [weekdays, setWeekdays] = useState<number[]>([]);
  const [until, setUntil] = useState('');
  const read = (firstDate: string | null): Repeat | null | string => {
    if (!every) return null;
    const last = toIsoDate(until);
    if (!last) return 'Enter the last date it repeats as MM/DD/YYYY.';
    // Always on the first date's weekday, as the server has it.
    const days = firstDate ? [...new Set([...weekdays, weekdayOf(firstDate)])].sort() : weekdays;
    return { every, weekdays: every === 'week' ? days : [], until: last };
  };
  return { every, setEvery, weekdays, setWeekdays, until, setUntil: (text: string) => setUntil(typeDate(text)), read };
}

/** Whether a new event repeats: every day, or every week on the weekdays picked (always the first date's), through a
 * date. firstDate is the event's date, once it's typed in. */
export function RepeatField({ repeat, firstDate }: { repeat: ReturnType<typeof useRepeat>; firstDate: string | null }) {
  const { t, styles } = useTheme();
  const first = firstDate ? weekdayOf(firstDate) : null;
  return (
    <View style={{ marginBottom: 12 }}>
      <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 4 }}>Repeats</Text>
      <Choice
        options={[
          { key: '' as const, label: "Doesn't repeat" },
          { key: 'day' as const, label: 'Every day' },
          { key: 'week' as const, label: 'Every week' },
        ]}
        value={repeat.every}
        onChange={repeat.setEvery}
      />
      {repeat.every === 'week' && (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginBottom: 12 }}>
          {WEEKDAYS.map((name, day) => {
            // Its first date's weekday is always on.
            const on = day === first || repeat.weekdays.includes(day);
            return (
              <Pressable
                key={name}
                disabled={day === first}
                onPress={() => repeat.setWeekdays(on ? repeat.weekdays.filter((d) => d !== day) : [...repeat.weekdays, day])}
                accessibilityRole="checkbox"
                accessibilityState={{ checked: on, disabled: day === first }}
                style={[styles.chip, on && styles.chipOn]}
              >
                <Text style={[styles.chipText, on && styles.chipTextOn]}>{name}</Text>
              </Pressable>
            );
          })}
        </View>
      )}
      {!!repeat.every && (
        <Field
          label="Until"
          value={repeat.until}
          onChangeText={repeat.setUntil}
          placeholder="MM/DD/YYYY"
          inputMode="numeric"
          hint="Adds one each time through this date, up to a year. Each can be changed or canceled on its own."
        />
      )}
    </View>
  );
}
