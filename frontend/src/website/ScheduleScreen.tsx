// The Calendar page: a coach's schedule, and a player's or parent's own calendar of their teams' practices and games
// and the events they, and the youth players they're a parent of, signed up for.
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
  TEAM_EVENT_COLOR,
  timeLabel,
  todayIso,
  WEEKDAYS,
  weekdayOf,
} from './CoachScheduleScreen';
import {
  api,
  ApiError,
  hasOwnCalendar,
  hasRole,
  teamEventName,
  WEB_URL,
  type ApiUser,
  type MyEvent,
  type MySchedule,
  type MyTeamEvent,
} from './api';
import { CalendarFeedCard } from './CalendarFeed';
import { zoneNote } from './timezones';
import { Button, Card, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

// "You and Kim", "Kim and Lee".
function whoLabel(event: { people: { name: string; isYou: boolean }[] }) {
  const names = event.people.map((p) => (p.isYou ? 'You' : p.name));
  return names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}` : names[0];
}

function EventDetails({ event }: { event: MyEvent }) {
  const { t } = useTheme();
  return (
    <View style={{ paddingVertical: 12, borderTopWidth: 1, borderTopColor: t.grid, gap: 2 }}>
      <Text style={{ fontSize: 16, fontWeight: '700', color: t.heading }}>{event.title}</Text>
      <Text style={{ color: t.text }}>
        {longDate(event.date)} · {timeLabel(event.start)} to {timeLabel(event.end)}
        {zoneNote(event.timezone)}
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

function TeamEventDetails({ event, goTo }: { event: MyTeamEvent; goTo?: (path: string) => void }) {
  const { t } = useTheme();
  const teamPath = `/team/${event.team.id}`;
  const who = event.people.length
    ? `${whoLabel(event)} ${event.people.length > 1 || event.people[0]?.isYou ? 'are' : 'is'} on the team`
    : null;
  return (
    <View style={{ paddingVertical: 12, borderTopWidth: 1, borderTopColor: t.grid, gap: 2, opacity: event.canceled ? 0.6 : 1 }}>
      <Text
        style={{ fontSize: 16, fontWeight: '700', color: t.heading, textDecorationLine: event.canceled ? 'line-through' : 'none' }}
      >
        {event.team.name}: {teamEventName(event)}
      </Text>
      {event.canceled && <Text style={{ color: '#c92a2a', fontWeight: '700' }}>Canceled</Text>}
      <Text style={{ color: t.text }}>
        {longDate(event.date)} · {timeLabel(event.start)} to {timeLabel(event.end)}
        {zoneNote(event.timezone)}
        {event.arrive !== null && event.arrive < event.start ? ` · Arrive by ${timeLabel(event.arrive)}` : ''}
      </Text>
      {(who || event.youRun) && (
        <Text style={{ color: t.mutedStrong }}>{[who, event.youRun ? 'You run this team' : null].filter(Boolean).join(' · ')}</Text>
      )}
      {!!event.locationName && <Text style={{ color: t.text, marginTop: 4 }}>{event.locationName}</Text>}
      {!!event.address && (
        <>
          <Text style={{ color: t.muted }}>{event.address}</Text>
          <MapLinks address={event.address} />
        </>
      )}
      <Pressable
        onPress={() => (goTo ? goTo(teamPath) : Linking.openURL(WEB_URL + teamPath))}
        accessibilityRole="link"
        style={{ marginTop: 6 }}
      >
        <Text style={{ color: t.accent }}>Team page (to say who's coming)</Text>
      </Pressable>
    </View>
  );
}

// One thing on a date: an event someone signed up for, or a team event.
type Entry = { key: string; date: string; start: number; label: string; color: string; canceled: boolean; node: React.ReactNode };

export function MyCalendar({ goTo }: { goTo?: (path: string) => void }) {
  const { t } = useTheme();
  const today = todayIso();
  const [month, setMonth] = useState(() => today.slice(0, 7)); // YYYY-MM
  const [events, setEvents] = useState<MySchedule | null>(null);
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

  const entries = useMemo<Entry[]>(() => {
    if (!events) return [];
    return [
      ...events.events.map((e) => ({
        key: `event-${e.id}`,
        date: e.date,
        start: e.start,
        label: e.title,
        color: '#1971c2',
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

  const moveMonth = (by: number) => {
    const [y, m] = month.split('-').map(Number);
    setMonth(isoDate(new Date(Date.UTC(y, m - 1 + by, 1))).slice(0, 7));
    setSelected(null);
  };

  const [year, monthNumber] = month.split('-').map(Number);
  // A picked date's events, or else what's coming up this month.
  const listed = selected
    ? byDate.get(selected) ?? []
    : entries.filter((e) => e.date >= today && e.date.startsWith(month));

  return (
    <Card title="My calendar">
      <Text style={{ color: t.mutedStrong, marginBottom: 12, lineHeight: 20 }}>
        Your teams' practices and games, and the events you and your children signed up for. Pick a date to see what's
        on.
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
                      key={e.key}
                      numberOfLines={1}
                      style={{
                        fontSize: 10,
                        marginTop: 2,
                        color: '#fff',
                        backgroundColor: e.color,
                        borderRadius: 3,
                        paddingHorizontal: 3,
                        opacity: e.canceled ? 0.5 : 1,
                        textDecorationLine: e.canceled ? 'line-through' : 'none',
                      }}
                    >
                      {e.label}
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
            listed.map((e) => e.node)
          ) : (
            <Text style={{ color: t.muted }}>{selected ? 'Nothing that day.' : 'Nothing coming up this month.'}</Text>
          )}
        </View>
      )}
    </Card>
  );
}

/** The Calendar page: a coach's hours, days off, events, and locations, and a player's or parent's own calendar. */
export function ScheduleScreen({ user, goTo }: { user: ApiUser; goTo?: (path: string) => void }) {
  const { t } = useTheme();
  const mine = hasOwnCalendar(user);
  const feed = (
    <View style={{ maxWidth: 860, width: '100%', alignSelf: 'center' }}>
      <CalendarFeedCard />
    </View>
  );
  if (hasRole(user, 'coach')) {
    return (
      <View style={{ gap: 16 }}>
        <CoachScheduleScreen user={user} myCalendar={mine ? <MyCalendar goTo={goTo} /> : undefined} goTo={goTo} />
        {feed}
      </View>
    );
  }
  return (
    <View style={{ maxWidth: 860, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Text style={{ fontSize: 26, fontWeight: '800', color: t.heading }}>Calendar</Text>
      <MyCalendar goTo={goTo} />
      <CalendarFeedCard />
    </View>
  );
}

/** Whether this user has a Calendar page at all. */
export const hasSchedule = (user: ApiUser) => hasRole(user, 'coach') || hasOwnCalendar(user);
