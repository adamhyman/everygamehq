// The Schedule page: a coach's schedule, and a player's or parent's own calendar of the events they, and the youth
// players they're a parent of, signed up for.
import { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, Linking, Pressable, Text, View } from 'react-native';

import { useTheme } from '../theme';
import {
  addDays,
  CoachScheduleScreen,
  longDate,
  MapLinks,
  MONTHS,
  isoDate,
  timeLabel,
  todayIso,
  WEEKDAYS,
  weekdayOf,
} from './CoachScheduleScreen';
import { api, ApiError, hasOwnCalendar, hasRole, type ApiUser, type MyEvent } from './api';
import { Button, Card, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

// "You and Kim", "Kim and Lee".
function whoLabel(event: MyEvent) {
  const names = event.people.map((p) => (p.isYou ? 'You' : p.name));
  return names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}` : names[0];
}

function EventDetails({ event }: { event: MyEvent }) {
  const { t } = useTheme();
  const deviceZone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  return (
    <View style={{ paddingVertical: 12, borderTopWidth: 1, borderTopColor: t.grid, gap: 2 }}>
      <Text style={{ fontSize: 16, fontWeight: '700', color: t.heading }}>{event.title}</Text>
      <Text style={{ color: t.text }}>
        {longDate(event.date)} · {timeLabel(event.start)} to {timeLabel(event.end)}
        {deviceZone && deviceZone !== event.timezone ? ` (${event.timezone.replace(/_/g, ' ')} time)` : ''}
      </Text>
      <Text style={{ color: t.mutedStrong }}>
        {whoLabel(event)} {event.people.length > 1 || event.people[0]?.isYou ? 'are' : 'is'} going · Coach {event.coachName}
      </Text>
      <Text style={{ color: t.text, marginTop: 4 }}>{event.locationName}</Text>
      {!!event.locationAddress && (
        <>
          <Text style={{ color: t.muted }}>{event.locationAddress}</Text>
          <MapLinks address={event.locationAddress} />
        </>
      )}
      {!!event.description && <Text style={{ color: t.mutedStrong, marginTop: 4, lineHeight: 20 }}>{event.description}</Text>}
      {event.signupUrl && (
        <Pressable onPress={() => Linking.openURL(event.signupUrl!)} accessibilityRole="link" style={{ marginTop: 6 }}>
          <Text style={{ color: t.accent }}>Event page (to cancel or sign up someone else)</Text>
        </Pressable>
      )}
    </View>
  );
}

export function MyCalendar() {
  const { t } = useTheme();
  const today = todayIso();
  const [month, setMonth] = useState(() => today.slice(0, 7)); // YYYY-MM
  const [events, setEvents] = useState<MyEvent[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);

  // Six weeks, starting on the Monday on or before the 1st.
  const gridStart = useMemo(() => addDays(`${month}-01`, -weekdayOf(`${month}-01`)), [month]);
  const gridDays = useMemo(() => Array.from({ length: 42 }, (_, i) => addDays(gridStart, i)), [gridStart]);

  const load = useCallback(async () => {
    setError(null);
    try {
      setEvents(await api.mySchedule(gridStart, addDays(gridStart, 41)));
    } catch (e) {
      setError(errorText(e));
    }
  }, [gridStart]);

  useEffect(() => {
    setEvents(null);
    load();
  }, [load]);

  const byDate = useMemo(() => {
    const map = new Map<string, MyEvent[]>();
    for (const e of events ?? []) map.set(e.date, [...(map.get(e.date) ?? []), e]);
    return map;
  }, [events]);

  const moveMonth = (by: number) => {
    const [y, m] = month.split('-').map(Number);
    setMonth(isoDate(new Date(Date.UTC(y, m - 1 + by, 1))).slice(0, 7));
    setSelected(null);
  };

  const [year, monthNumber] = month.split('-').map(Number);
  // A picked date's events, or else what's coming up this month.
  const listed = selected
    ? byDate.get(selected) ?? []
    : (events ?? []).filter((e) => e.date >= today && e.date.startsWith(month));

  return (
    <Card title="My calendar">
      <Text style={{ color: t.mutedStrong, marginBottom: 12, lineHeight: 20 }}>
        Events you've signed up for, and the ones your children are signed up for. Pick a date to see its events.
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
      {!events ? (
        error ? (
          <Button label="Try again" onPress={load} />
        ) : (
          <ActivityIndicator style={{ marginVertical: 24 }} />
        )
      ) : (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap' }}>
          {gridDays.map((date) => {
            const inMonth = date.startsWith(month);
            const past = date < today;
            const on = date === selected;
            const dayEvents = byDate.get(date) ?? [];
            return (
              <Pressable
                key={date}
                onPress={() => setSelected(on ? null : date)}
                accessibilityRole="button"
                accessibilityLabel={`${longDate(date)}, ${dayEvents.length} events`}
                style={{ width: `${100 / 7}%`, padding: 2 }}
              >
                <View
                  style={{
                    minHeight: 64,
                    borderRadius: 8,
                    padding: 4,
                    borderWidth: on ? 2 : 1,
                    borderColor: on ? t.accent : t.grid,
                    backgroundColor: t.background,
                    opacity: inMonth ? (past ? 0.5 : 1) : 0.35,
                  }}
                >
                  <Text style={{ fontWeight: date === today ? '800' : '600', color: t.text }}>{Number(date.slice(8))}</Text>
                  {dayEvents.slice(0, 2).map((e) => (
                    <Text
                      key={e.id}
                      numberOfLines={1}
                      style={{ fontSize: 10, marginTop: 2, color: '#fff', backgroundColor: '#1971c2', borderRadius: 3, paddingHorizontal: 3 }}
                    >
                      {e.title}
                    </Text>
                  ))}
                  {dayEvents.length > 2 && <Text style={{ fontSize: 10, color: t.muted }}>+{dayEvents.length - 2}</Text>}
                </View>
              </Pressable>
            );
          })}
        </View>
      )}
      {events && (
        <View style={{ marginTop: 16 }}>
          <Text style={{ fontSize: 16, fontWeight: '700', color: t.heading, marginBottom: 4 }}>
            {selected ? longDate(selected) : 'Coming up this month'}
          </Text>
          {listed.length ? (
            listed.map((e) => <EventDetails key={e.id} event={e} />)
          ) : (
            <Text style={{ color: t.muted }}>{selected ? 'Nothing that day.' : 'Nothing signed up for yet.'}</Text>
          )}
        </View>
      )}
    </Card>
  );
}

/** The Schedule page: a coach's hours, days off, events, and locations, and a player's or parent's own calendar. */
export function ScheduleScreen({ user }: { user: ApiUser }) {
  const { t } = useTheme();
  const mine = hasOwnCalendar(user);
  if (hasRole(user, 'coach')) return <CoachScheduleScreen user={user} myCalendar={mine ? <MyCalendar /> : undefined} />;
  return (
    <View style={{ maxWidth: 860, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Text style={{ fontSize: 26, fontWeight: '800', color: t.heading }}>Schedule</Text>
      <MyCalendar />
    </View>
  );
}

/** Whether this user has a Schedule page at all. */
export const hasSchedule = (user: ApiUser) => hasRole(user, 'coach') || hasOwnCalendar(user);
