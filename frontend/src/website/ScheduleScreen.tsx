// The Calendar page: a coach's schedule, and a player's or parent's own calendar of their teams' practices and games
// and the events they, and the youth players they're a parent of, signed up for.
import { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, Pressable, Text, View } from 'react-native';

import { useTheme } from '../theme';
import {
  addDays,
  CalendarHeader,
  type CalendarItem,
  CoachScheduleScreen,
  dayBoxHeight,
  DayEvents,
  EVENT_COLOR,
  longDate,
  TEAM_EVENT_COLOR,
  todayIso,
  useCalendarPage,
  useMonthSize,
  WEEKDAYS,
} from './CoachScheduleScreen';
import {
  api,
  ApiError,
  hasOwnCalendar,
  hasRole,
  teamEventName,
  type ApiUser,
  type MySchedule,
} from './api';
import { CalendarFeedCard } from './CalendarFeed';
import { CoachComingUp, EventDetails, MyComingUp, TeamEventDetails } from './ComingUp';
import { Button, Card, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

// One thing on a date: an event someone signed up for, or a team event.
type Entry = CalendarItem & { date: string; node: React.ReactNode };

export function MyCalendar({ goTo }: { goTo?: (path: string) => void }) {
  const { t } = useTheme();
  const today = todayIso();
  const [events, setEvents] = useState<MySchedule | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const monthSize = useMonthSize();
  const page = useCalendarPage(selected);
  const { view, month, start: gridStart, length } = page;
  const gridDays = useMemo(() => Array.from({ length }, (_, i) => addDays(gridStart, i)), [gridStart, length]);

  const load = useCallback(async () => {
    setError(null);
    try {
      setEvents(await api.mySchedule(gridStart, addDays(gridStart, length - 1)));
    } catch (e) {
      setError(errorText(e));
    }
  }, [gridStart, length]);

  useEffect(() => {
    setEvents(null);
    load();
  }, [load]);

  const entries = useMemo<Entry[]>(() => {
    if (!events) return [];
    return [
      ...events.events.map((e) => ({
        key: `event-${e.id}`,
        date: e.date,
        start: e.start,
        label: e.title,
        color: EVENT_COLOR,
        canceled: false,
        node: <EventDetails key={`event-${e.id}`} event={e} />,
      })),
      ...events.teamEvents.map((e) => ({
        key: `team-${e.id}`,
        date: e.date,
        start: e.start,
        label: teamEventName(e),
        color: TEAM_EVENT_COLOR,
        canceled: e.canceled,
        node: <TeamEventDetails key={`team-${e.id}`} event={e} goTo={goTo} />,
      })),
    ].sort((a, b) => a.date.localeCompare(b.date) || a.start - b.start);
  }, [events, goTo]);

  const byDate = useMemo(() => {
    const map = new Map<string, Entry[]>();
    for (const e of entries) map.set(e.date, [...(map.get(e.date) ?? []), e]);
    return map;
  }, [entries]);

  const move = (by: number) => {
    page.move(by);
    setSelected(null);
  };

  const picked = selected ? byDate.get(selected) ?? [] : [];

  return (
    <Card title="My calendar">
      <Text style={{ color: t.mutedStrong, marginBottom: 12, lineHeight: 20 }}>
        Your teams' practices and games, and the events you and your children signed up for. Pick a date to see what's
        on.
      </Text>
      {page.toggle}
      <CalendarHeader page={{ ...page, move }} />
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
            const inMonth = view === 'week' || date.startsWith(month);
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
                    minHeight: dayBoxHeight(view, monthSize.height),
                    borderRadius: 8,
                    padding: 4,
                    borderWidth: on ? 2 : 1,
                    borderColor: on ? t.accent : t.grid,
                    backgroundColor: t.background,
                    opacity: inMonth ? (past ? 0.5 : 1) : 0.35,
                  }}
                >
                  <Text style={{ fontWeight: date === today ? '800' : '600', color: t.text }}>{Number(date.slice(8))}</Text>
                  <DayEvents events={dayEvents} view={view} limit={monthSize.events} />
                </View>
              </Pressable>
            );
          })}
        </View>
      )}
      {view === 'month' && monthSize.picker}
      {/* A picked date's events, or else the next two weeks, whichever month or week the grid shows. */}
      {selected && events && (
        <View style={{ marginTop: 16 }}>
          <Text style={{ fontSize: 16, fontWeight: '700', color: t.heading, marginBottom: 4 }}>{longDate(selected)}</Text>
          {picked.length ? picked.map((e) => e.node) : <Text style={{ color: t.muted }}>Nothing that day.</Text>}
        </View>
      )}
      {/* Kept while a date is picked, so it doesn't load again. */}
      <View style={{ marginTop: 16, display: selected ? 'none' : 'flex' }}>
        <Text style={{ fontSize: 16, fontWeight: '700', color: t.heading, marginBottom: 4 }}>Coming up</Text>
        <MyComingUp goTo={goTo} />
      </View>
    </Card>
  );
}

/** The Calendar page: a coach's hours, days off, events, and locations, with their own and their children's teams and
 * sign-ups if they're also a player or parent; or a player's or parent's own calendar. */
export function ScheduleScreen({ user, goTo }: { user: ApiUser; goTo?: (path: string) => void }) {
  const { t } = useTheme();
  if (hasRole(user, 'coach')) {
    return (
      <CoachScheduleScreen user={user} comingUp={(version) => <CoachComingUp version={version} goTo={goTo} />} goTo={goTo} />
    );
  }
  return (
    <View style={{ maxWidth: 860, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Text style={{ fontSize: 26, fontWeight: '800', color: t.heading }}>Calendar</Text>
      <MyCalendar goTo={goTo} />
      <CalendarFeedCard user={user} />
    </View>
  );
}

/** Whether this user has a Calendar page at all. */
export const hasSchedule = (user: ApiUser) => hasRole(user, 'coach') || hasOwnCalendar(user);
