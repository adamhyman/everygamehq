// What's coming up in the next two weeks, under a calendar: a short row for each thing, opening to its details.
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Linking, Pressable, Text, View } from 'react-native';

import { useTheme } from '../theme';
import {
  addDays,
  EVENT_COLOR,
  longDate,
  MapLinks,
  MONTHS,
  SIGNED_UP_COLOR,
  TEAM_EVENT_COLOR,
  timeLabel,
  todayIso,
  weekdayOf,
} from './CoachScheduleScreen';
import {
  api,
  ApiError,
  eventPath,
  spotsLabel,
  teamEventName,
  teamPath,
  WEB_URL,
  type CoachEvent,
  type MyEvent,
  type MyTeamEvent,
} from './api';
import { momentOf, zoneNote } from './timezones';
import { Button, Message } from './ui';

const DAYS = 14;

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

// Opens a page of the website: in the website itself, or from the app, in the browser.
const openPage = (path: string, goTo?: (path: string) => void) => (goTo ? goTo(path) : Linking.openURL(WEB_URL + path));

// "You and Kim", "Kim and Lee".
export function whoLabel(event: { people: { name: string; isYou: boolean }[] }) {
  const names = event.people.map((p) => (p.isYou ? 'You' : p.name));
  return names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}` : names[0];
}

// Like "Tue, Dec 9".
const shortDate = (iso: string) =>
  `${['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'][weekdayOf(iso)]}, ${MONTHS[Number(iso.slice(5, 7)) - 1].slice(0, 3)} ${Number(iso.slice(8))}`;

export function EventDetails({ event }: { event: MyEvent }) {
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

export function TeamEventDetails({ event, goTo }: { event: MyTeamEvent; goTo?: (path: string) => void }) {
  const { t } = useTheme();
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
      <Pressable onPress={() => openPage(teamPath(event.team.id), goTo)} accessibilityRole="link" style={{ marginTop: 6 }}>
        <Text style={{ color: t.accent }}>Team page (to say who's coming)</Text>
      </Pressable>
    </View>
  );
}

// An event the coach runs.
function RunEventDetails({ event, goTo }: { event: CoachEvent; goTo?: (path: string) => void }) {
  const { t } = useTheme();
  return (
    <View style={{ paddingVertical: 12, borderTopWidth: 1, borderTopColor: t.grid, gap: 2 }}>
      <Text style={{ fontSize: 16, fontWeight: '700', color: t.heading }}>{event.title}</Text>
      <Text style={{ color: t.text }}>
        {longDate(event.date)} · {timeLabel(event.start)} to {timeLabel(event.end)}
        {zoneNote(event.timezone)}
      </Text>
      <Text style={{ color: t.mutedStrong }}>
        You run this · {event.taken} signed up · {spotsLabel(event)}
      </Text>
      <Text style={{ color: t.text, marginTop: 4 }}>{event.locationName}</Text>
      {!!event.locationAddress && (
        <>
          <Text style={{ color: t.muted }}>{event.locationAddress}</Text>
          <MapLinks address={event.locationAddress} />
        </>
      )}
      <Pressable onPress={() => openPage(eventPath(event), goTo)} accessibilityRole="link" style={{ marginTop: 6 }}>
        <Text style={{ color: t.accent }}>Event page</Text>
      </Pressable>
    </View>
  );
}

// One thing coming up: its row, and its details when it's opened. Times are where it happens.
type Upcoming = {
  key: string;
  date: string;
  start: number;
  end: number;
  timezone: string;
  label: string;
  who: string | null;
  color: string;
  canceled: boolean;
  details: React.ReactNode;
};

const signedUp = (e: MyEvent): Upcoming => ({
  key: `event-${e.id}`,
  date: e.date,
  start: e.start,
  end: e.end,
  timezone: e.timezone,
  label: e.title,
  who: whoLabel(e),
  color: EVENT_COLOR,
  canceled: false,
  details: <EventDetails event={e} />,
});

const teamEvent = (e: MyTeamEvent, goTo?: (path: string) => void): Upcoming => ({
  key: `team-${e.id}`,
  date: e.date,
  start: e.start,
  end: e.end,
  timezone: e.timezone,
  label: `${e.team.name}: ${teamEventName(e)}`,
  who: e.people.length ? whoLabel(e) : null,
  color: TEAM_EVENT_COLOR,
  canceled: e.canceled,
  details: <TeamEventDetails event={e} goTo={goTo} />,
});

function UpcomingList({ items, error, onRetry }: { items: Upcoming[] | null; error: string | null; onRetry: () => void }) {
  const { t } = useTheme();
  const [open, setOpen] = useState<string | null>(null);
  if (!items) {
    return error ? (
      <>
        <Message text={error} />
        <Button label="Try again" onPress={onRetry} />
      </>
    ) : (
      <ActivityIndicator style={{ marginVertical: 16 }} />
    );
  }
  // What hasn't finished yet, soonest first.
  const now = Date.now();
  const shown = items
    .map((item) => ({ item, starts: momentOf(item.date, item.start, item.timezone) }))
    .filter(({ item }) => momentOf(item.date, item.end, item.timezone) > now)
    .sort((a, b) => a.starts - b.starts)
    .map(({ item }) => item);
  if (!shown.length) return <Text style={{ color: t.muted }}>Nothing in the next two weeks.</Text>;
  return (
    <View>
      {shown.map((item) => {
        const isOpen = open === item.key;
        return (
          <View key={item.key} style={{ borderTopWidth: 1, borderTopColor: t.grid }}>
            <Pressable
              onPress={() => setOpen(isOpen ? null : item.key)}
              accessibilityRole="button"
              accessibilityState={{ expanded: isOpen }}
              style={{ flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 10 }}
            >
              <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: item.color, opacity: item.canceled ? 0.5 : 1 }} />
              <View style={{ flex: 1 }}>
                <Text
                  numberOfLines={1}
                  style={{
                    color: t.text,
                    fontWeight: '600',
                    opacity: item.canceled ? 0.6 : 1,
                    textDecorationLine: item.canceled ? 'line-through' : 'none',
                  }}
                >
                  {item.label}
                </Text>
                <Text numberOfLines={1} style={{ color: t.muted, fontSize: 13 }}>
                  {shortDate(item.date)} · {timeLabel(item.start)}
                  {zoneNote(item.timezone)}
                  {item.who ? ` · ${item.who}` : ''}
                  {item.canceled ? ' · Canceled' : ''}
                </Text>
              </View>
              <Text style={{ color: t.muted, fontSize: 16 }}>{isOpen ? '▾' : '▸'}</Text>
            </Pressable>
            {isOpen && <View style={{ paddingLeft: 20 }}>{item.details}</View>}
          </View>
        );
      })}
    </View>
  );
}

/** A player's or parent's next two weeks: their teams' events, and the events they and their children signed up for. */
export function MyComingUp({ goTo }: { goTo?: (path: string) => void }) {
  const [items, setItems] = useState<Upcoming[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const today = todayIso();
      const found = await api.mySchedule(today, addDays(today, DAYS - 1));
      setItems([...found.events.map(signedUp), ...found.teamEvents.map((e) => teamEvent(e, goTo))]);
    } catch (e) {
      setError(errorText(e));
    }
  }, [goTo]);

  useEffect(() => {
    load();
  }, [load]);

  return <UpcomingList items={items} error={error} onRetry={load} />;
}

/** A coach's next two weeks: the events they run, their teams' events (and their own and their children's), and the
 * events they and their children signed up for. version changes when their events do, to load it again. */
export function CoachComingUp({ version, goTo }: { version: number; goTo?: (path: string) => void }) {
  const [items, setItems] = useState<Upcoming[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const { days } = await api.coachScheduleCalendar(todayIso(), DAYS);
      setItems(
        days.flatMap((day) => [
          ...day.events.map(
            (e): Upcoming => ({
              key: `run-${e.id}`,
              date: e.date,
              start: e.start,
              end: e.end,
              timezone: e.timezone,
              label: e.title,
              who: `${e.taken} signed up`,
              color: EVENT_COLOR,
              canceled: false,
              details: <RunEventDetails event={e} goTo={goTo} />,
            }),
          ),
          ...day.teamEvents.map((e) => teamEvent(e, goTo)),
          ...day.signedUp.map((e) => ({ ...signedUp(e), color: SIGNED_UP_COLOR })),
        ]),
      );
    } catch (e) {
      setError(errorText(e));
    }
  }, [goTo]);

  useEffect(() => {
    load();
  }, [load, version]);

  return <UpcomingList items={items} error={error} onRetry={load} />;
}
