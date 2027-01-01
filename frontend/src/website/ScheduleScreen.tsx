// The Calendar page: a coach's schedule, and a player's or parent's own calendar of their teams' practices and games
// and the events they, and the youth players they're a parent of, signed up for.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, Text, View } from 'react-native';

import { font, radius, useTheme } from '../theme';
import {
  addDays,
  CalendarHeader,
  type CalendarItem,
  CoachScheduleScreen,
  ColorKey,
  dayBoxHeight,
  dayOf,
  DayEvents,
  eventDays,
  longDate,
  todayIso,
  useCalendarPage,
  useMonthSize,
  WEEKDAYS,
  WeekTimeline,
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
import { inkOn, useCalendarColors } from './calendarColors';
import { CalendarColorsProvider, ColorSettings } from './ColorSettings';
import { EventDetails, EventList, TeamEventDetails } from './EventList';
import { Button, Card, Choice, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

// One thing on a date: an event someone signed up for, or a team event.
type Entry = CalendarItem & { date: string; node: React.ReactNode };

export function MyCalendar({ goTo }: { goTo?: (path: string) => void }) {
  const { t } = useTheme();
  const colors = useCalendarColors();
  const today = todayIso();
  const [events, setEvents] = useState<MySchedule | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const monthSize = useMonthSize();
  const page = useCalendarPage(selected);
  const { view, month, start: gridStart, length } = page;
  const gridDays = useMemo(() => Array.from({ length }, (_, i) => addDays(gridStart, i)), [gridStart, length]);

  // Only the latest load counts: switching between month and week quickly, an earlier answer can come back last.
  const latest = useRef(0);
  const load = useCallback(async () => {
    const asked = ++latest.current;
    setError(null);
    try {
      const found = await api.mySchedule(gridStart, addDays(gridStart, length - 1));
      if (asked === latest.current) setEvents(found);
    } catch (e) {
      if (asked === latest.current) setError(errorText(e));
    }
  }, [gridStart, length]);

  useEffect(() => {
    setEvents(null);
    load();
  }, [load]);

  const entries = useMemo<Entry[]>(() => {
    if (!events) return [];
    return [
      // One on more than one date is on each, with its times that date.
      ...events.events.flatMap((e) =>
        eventDays(e.date, e.start, e.end).map((d) => ({
          key: `event-${e.id}-${d.day}`,
          date: d.date,
          start: d.start,
          end: d.end,
          label: e.title + dayOf(d),
          color: colors.event,
          canceled: e.canceled,
          node: <EventDetails key={`event-${e.id}`} event={e} />,
        })),
      ),
      ...events.teamEvents.flatMap((e) =>
        eventDays(e.date, e.start, e.end).map((d) => ({
          key: `team-${e.id}-${d.day}`,
          date: d.date,
          start: d.start,
          end: d.end,
          label: teamEventName(e) + dayOf(d),
          color: colors.teamEvent,
          canceled: e.canceled,
          node: <TeamEventDetails key={`team-${e.id}`} event={e} goTo={goTo} />,
        })),
      ),
    ].sort((a, b) => a.date.localeCompare(b.date) || a.start - b.start);
  }, [events, goTo, colors.event, colors.teamEvent]);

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
      {view !== 'timeline' && (
        <View style={{ flexDirection: 'row' }}>
          {WEEKDAYS.map((d) => (
            <Text key={d} style={{ flex: 1, textAlign: 'center', color: t.muted, fontWeight: '600', fontSize: font.xs, marginBottom: 4 }}>
              {d}
            </Text>
          ))}
        </View>
      )}
      {!events ? (
        error ? (
          <Button label="Try again" onPress={load} />
        ) : (
          <ActivityIndicator style={{ marginVertical: 24 }} />
        )
      ) : view === 'timeline' ? (
        <WeekTimeline
          days={gridDays.map((date) => ({ date, events: byDate.get(date) ?? [] }))}
          selected={selected}
          onSelect={(date) => setSelected(date === selected ? null : date)}
        />
      ) : (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap' }}>
          {gridDays.map((date) => {
            const inMonth = view !== 'month' || date.startsWith(month);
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
                    borderRadius: radius.md,
                    padding: 4,
                    borderWidth: on ? 2 : 1,
                    borderColor: on ? t.accent : t.grid,
                    backgroundColor: colors.notAvailable,
                    opacity: inMonth ? (past ? 0.5 : 1) : 0.35,
                  }}
                >
                  <Text style={{ fontWeight: date === today ? '800' : '600', color: inkOn(colors.notAvailable) }}>{Number(date.slice(8))}</Text>
                  <DayEvents events={dayEvents} view={view} limit={monthSize.events} background={colors.notAvailable} />
                </View>
              </Pressable>
            );
          })}
        </View>
      )}
      <ColorKey
        items={[
          { color: colors.event, label: 'Signed up' },
          { color: colors.teamEvent, label: 'Team events' },
        ]}
      />
      {view === 'month' && monthSize.picker}
      {/* A picked date's events. */}
      {selected && events && (
        <View style={{ marginTop: 16 }}>
          <Text style={{ fontSize: font.md, fontWeight: '700', color: t.heading, marginBottom: 4 }}>{longDate(selected)}</Text>
          {picked.length ? picked.map((e) => e.node) : <Text style={{ color: t.muted }}>Nothing that day.</Text>}
        </View>
      )}
    </Card>
  );
}

/** The Calendar page: a coach's hours, days off, events, and locations, with their own and their children's teams and
 * sign-ups if they're also a player or parent; or a player's or parent's own calendar. Either has the colors they
 * picked, and onUserChanged gets their account once new ones are saved. */
export function ScheduleScreen({
  user,
  onUserChanged,
  goTo,
}: {
  user: ApiUser;
  onUserChanged?: (user: ApiUser) => void;
  goTo?: (path: string) => void;
}) {
  return (
    <CalendarColorsProvider user={user} onUserChanged={onUserChanged}>
      {hasRole(user, 'coach') ? (
        <CoachScheduleScreen
          user={user}
          events={(props) => (
            <Card title="Events">
              <EventList coach edit={props} goTo={goTo} />
            </Card>
          )}
          colors={<ColorSettings available signedUp={hasOwnCalendar(user)} />}
          goTo={goTo}
        />
      ) : (
        <FamilyCalendar user={user} goTo={goTo} />
      )}
    </CalendarColorsProvider>
  );
}

// A player's or parent's calendar has the calendar itself, the list of their events, and its Settings.
const SECTIONS: { key: 'calendar' | 'events' | 'settings'; label: string }[] = [
  { key: 'calendar', label: 'Calendar' },
  { key: 'events', label: 'Events' },
  { key: 'settings', label: 'Settings' },
];

function FamilyCalendar({ user, goTo }: { user: ApiUser; goTo?: (path: string) => void }) {
  const { t } = useTheme();
  const [section, setSection] = useState<'calendar' | 'events' | 'settings'>('calendar');
  return (
    <View style={{ maxWidth: 860, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Text style={{ fontSize: font.xxl, fontWeight: '800', color: t.heading }}>Calendar</Text>
      <Choice options={SECTIONS} value={section} onChange={setSection} />
      {/* Hidden rather than removed, so going back to the calendar doesn't load it again. */}
      <View style={{ gap: 16, display: section === 'calendar' ? 'flex' : 'none' }}>
        <MyCalendar goTo={goTo} />
        <CalendarFeedCard user={user} />
      </View>
      <View style={{ display: section === 'events' ? 'flex' : 'none' }}>
        <Card title="Events">
          <EventList coach={false} goTo={goTo} />
        </Card>
      </View>
      {section === 'settings' && <ColorSettings available={false} signedUp={false} />}
    </View>
  );
}

/** Whether this user has a Calendar page at all. */
export const hasSchedule = (user: ApiUser) => hasRole(user, 'coach') || hasOwnCalendar(user);
