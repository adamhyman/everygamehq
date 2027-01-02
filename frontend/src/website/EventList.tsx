// The list of someone's events: a short row for each, opening to its details. It's everyone's Events tab on their
// Calendar, and their next week on Home.
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Linking, Pressable, Text, View } from 'react-native';

import { font, radius, useTheme } from '../theme';
import { useCalendarColors, type EventColorKey } from './calendarColors';
import {
  addDays,
  cancelOrDelete,
  EndEventButton,
  EventForm,
  EventSignups,
  longDate,
  MapLinks,
  MONTHS,
  StatusBadge,
  timeLabel,
  timeRange,
  todayIso,
  weekdayOf,
  type EventsTabProps,
} from './CoachScheduleScreen';
import {
  agesLabel,
  priceLabel,
  api,
  ApiError,
  eventPath,
  fullName,
  teamEventName,
  teamEventPath,
  teamPath,
  WEB_URL,
  type Apply,
  type CoachEvent,
  type MyEvent,
  type MySchedule,
  type MyTeamEvent,
} from './api';
import { momentOf, zoneNote } from './timezones';
import { Button, Choice, confirm, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

// Opens a page of the website: in the website itself, or from the app, in the browser.
const openPage = (path: string, goTo?: (path: string) => void) => (goTo ? goTo(path) : Linking.openURL(WEB_URL + path));

// "You and Kim", "Kim and Lee".
export function whoLabel(event: { people: { name: string; isYou: boolean }[] }) {
  const names = event.people.map((p) => (p.isYou ? 'You' : p.name));
  return names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}` : names[0];
}

// Like "Tue, Dec 9".
export const shortDate = (iso: string) =>
  `${['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'][weekdayOf(iso)]}, ${MONTHS[Number(iso.slice(5, 7)) - 1].slice(0, 3)} ${Number(iso.slice(8))}`;

export function EventDetails({ event }: { event: MyEvent }) {
  const { t } = useTheme();
  return (
    <View style={{ paddingVertical: 12, borderTopWidth: 1, borderTopColor: t.grid, gap: 2, opacity: event.canceled ? 0.6 : 1 }}>
      <Text
        style={{ fontSize: font.md, fontWeight: '700', color: t.heading, textDecorationLine: event.canceled ? 'line-through' : 'none' }}
      >
        {event.title}
      </Text>
      {event.canceled && <Text style={{ color: t.danger, fontWeight: '700' }}>Canceled by the coach</Text>}
      <Text style={{ color: t.text }}>
        {longDate(event.date)} · {timeRange(event.date, event.start, event.end, ' to ')}
        {zoneNote(event.timezone)}
      </Text>
      <Text style={{ color: t.mutedStrong }}>
        {whoLabel(event)} {event.people.length > 1 || event.people[0]?.isYou ? 'are' : 'is'}{' '}
        {event.canceled ? 'signed up' : 'going'} · Coach {event.coachName}
        {priceLabel(event) ? ` · ${priceLabel(event)}` : ''}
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
          <Text style={{ color: t.accent }}>{event.canceled ? 'Event page' : 'Event page (to cancel or sign up someone else)'}</Text>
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
        style={{ fontSize: font.md, fontWeight: '700', color: t.heading, textDecorationLine: event.canceled ? 'line-through' : 'none' }}
      >
        {event.team.name}: {teamEventName(event)}
      </Text>
      {event.canceled && <Text style={{ color: t.danger, fontWeight: '700' }}>Canceled</Text>}
      <Text style={{ color: t.text }}>
        {longDate(event.date)} · {timeRange(event.date, event.start, event.end, ' to ')}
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
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 16, marginTop: 6 }}>
        <Pressable onPress={() => openPage(teamEventPath(event.id), goTo)} accessibilityRole="link">
          <Text style={{ color: t.accent }}>{event.canceled ? 'Event page' : "Event page (to say who's coming)"}</Text>
        </Pressable>
        <Pressable onPress={() => openPage(teamPath(event.team.id), goTo)} accessibilityRole="link">
          <Text style={{ color: t.accent }}>Team page</Text>
        </Pressable>
      </View>
    </View>
  );
}

// An event the coach runs, with what they can change: its details, who's signed up, and who canceled. Without onEdit
// and onEnd (deleting or canceling it, or putting a canceled one back on), it's changed on their Calendar instead.
// With seeOnly (an organization's event a coach works), nothing can be changed: its admins change it. Also how an
// organization's admins see its events.
export function RunEventDetails({
  event,
  seeOnly = false,
  coachZone,
  onEdit,
  onEnd,
  onRestore,
  onChanged,
  onError,
  goTo,
}: {
  event: CoachEvent;
  seeOnly?: boolean;
  coachZone?: string;
  onEdit?: () => void;
  // For one in a series, which ones (see EndEventButton).
  onEnd?: (apply: Apply) => void;
  onRestore?: () => void;
  onChanged: (message: string) => void;
  onError: (text: string) => void;
  goTo?: (path: string) => void;
}) {
  const { t } = useTheme();
  const org = event.organization;
  if (seeOnly) onEdit = onEnd = onRestore = undefined;
  return (
    <View style={{ paddingVertical: 12, borderTopWidth: 1, borderTopColor: t.grid, gap: 2 }}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8 }}>
        <Pressable onPress={() => openPage(eventPath(event), goTo)} accessibilityRole="link">
          <Text style={{ fontSize: font.md, fontWeight: '700', color: t.accent }}>{event.title}</Text>
        </Pressable>
        <StatusBadge event={event} />
      </View>
      <Text style={{ color: t.text }}>
        {longDate(event.date)} · {timeRange(event.date, event.start, event.end, ' to ')}
        {zoneNote(event.timezone, coachZone)}
      </Text>
      <Text style={{ color: t.mutedStrong }}>
        {[
          org ? `For ${org.name}` : 'You run this',
          event.capacity === null ? 'No limit' : `${event.capacity} people`,
          event.reserved ? `${event.reserved} reserved` : null,
          `${event.taken} signed up`,
          agesLabel(event),
          priceLabel(event),
        ]
          .filter(Boolean)
          .join(' · ')}
      </Text>
      <Text style={{ color: t.text, marginTop: 4 }}>{event.locationName}</Text>
      {!!event.locationAddress && (
        <>
          <Text style={{ color: t.muted }}>{event.locationAddress}</Text>
          <MapLinks address={event.locationAddress} />
        </>
      )}
      {!!event.description && <Text style={{ color: t.mutedStrong, marginTop: 4, lineHeight: 20 }}>{event.description}</Text>}
      {event.canceled
        ? onRestore && (
            <View style={{ flexDirection: 'row', gap: 8, marginTop: 8 }}>
              <Button label="Put it back on" kind="secondary" onPress={onRestore} />
            </View>
          )
        : onEdit &&
          onEnd && (
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 8 }}>
              <Button label="Edit" kind="secondary" onPress={onEdit} />
              <EndEventButton event={event} kind="secondary" onPress={onEnd} />
            </View>
          )}
      {org && (
        <Text style={{ color: t.muted, marginTop: 4 }}>
          {[event.coach && `Run by ${fullName(event.coach)}`, event.otherCoaches?.length && `with ${event.otherCoaches.map(fullName).join(', ')}`]
            .filter(Boolean)
            .join(' ')}
          .{seeOnly ? ` ${org.name}'s admins change it.` : ''}
        </Text>
      )}
      <EventSignups event={event} onChanged={onChanged} onError={onError} canChange={!seeOnly} />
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
  // Where it is: the place's name, or blank if it has none.
  place: string;
  who: string | null;
  // Which calendar color it has.
  color: EventColorKey;
  canceled: boolean;
  details: React.ReactNode;
  // Shown instead of the row, like the form for changing it.
  replacedBy?: React.ReactNode;
};

const signedUp = (e: MyEvent): Upcoming => ({
  key: `event-${e.id}`,
  date: e.date,
  start: e.start,
  end: e.end,
  timezone: e.timezone,
  label: e.title,
  place: e.locationName,
  who: whoLabel(e),
  color: 'event',
  canceled: e.canceled,
  details: <EventDetails event={e} />,
});

const teamEvent = (e: MyTeamEvent, goTo?: (path: string) => void): Upcoming => ({
  key: `team-${e.id}`,
  date: e.date,
  start: e.start,
  end: e.end,
  timezone: e.timezone,
  label: `${e.team.name}: ${teamEventName(e)}`,
  place: e.locationName,
  who: e.people.length ? whoLabel(e) : null,
  color: 'teamEvent',
  canceled: e.canceled,
  details: <TeamEventDetails event={e} goTo={goTo} />,
});

function UpcomingList({
  items,
  error,
  onRetry,
  show,
  empty,
  zone,
}: {
  items: Upcoming[] | null;
  error: string | null;
  onRetry: () => void;
  // What hasn't finished yet, soonest first; everything, soonest first; or everything, newest first.
  show: 'unfinished' | 'soonest' | 'newest';
  // What's said when there's nothing.
  empty: string;
  // Times in another time zone than this say which. Left off: the device's.
  zone?: string;
}) {
  const { t } = useTheme();
  const colors = useCalendarColors();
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
  const now = Date.now();
  const shown = items
    .map((item) => ({ item, starts: momentOf(item.date, item.start, item.timezone) }))
    .filter(({ item }) => show !== 'unfinished' || momentOf(item.date, item.end, item.timezone) > now)
    .sort((a, b) => (show === 'newest' ? b.starts - a.starts : a.starts - b.starts))
    .map(({ item }) => item);
  if (!shown.length) return <Text style={{ color: t.muted }}>{empty}</Text>;
  return (
    <View>
      {shown.map((item) => {
        const isOpen = open === item.key;
        if (item.replacedBy) return <View key={item.key}>{item.replacedBy}</View>;
        return (
          <View key={item.key} style={{ borderTopWidth: 1, borderTopColor: t.grid }}>
            <Pressable
              onPress={() => setOpen(isOpen ? null : item.key)}
              accessibilityRole="button"
              accessibilityState={{ expanded: isOpen }}
              style={{ flexDirection: 'row', alignItems: 'center', gap: 12, paddingVertical: 10 }}
            >
              <DateTile date={item.date} color={colors[item.color]} faded={!!item.canceled} />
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
                <Text numberOfLines={1} style={{ color: t.muted, fontSize: font.sm }}>
                  {weekdayName(item.date)} · {timeLabel(item.start)}
                  {zoneNote(item.timezone, zone)}
                  {item.who ? ` · ${item.who}` : ''}
                  {item.canceled ? ' · Canceled' : ''}
                </Text>
                {!!item.place && (
                  <Text numberOfLines={1} style={{ color: t.muted, fontSize: font.sm }}>
                    {item.place}
                  </Text>
                )}
              </View>
              <Text style={{ color: t.muted, fontSize: font.md }}>{isOpen ? '▾' : '▸'}</Text>
            </Pressable>
            {isOpen && <View style={{ paddingLeft: 58 }}>{item.details}</View>}
          </View>
        );
      })}
    </View>
  );
}

// The day of the week, like "Sat", for a date like 2027-01-02.
export const weekdayName = (date: string, form: 'short' | 'long' = 'short') => localDate(date).toLocaleDateString(undefined, { weekday: form });
const localDate = (date: string) => {
  const [y, m, d] = date.split('-').map(Number);
  return new Date(y, m - 1, d);
};

// A date as a small calendar page: the month over the day, with the event's color along the top. large is for an
// event's own page.
export function DateTile({ date, color, faded = false, large = false }: { date: string; color: string; faded?: boolean; large?: boolean }) {
  const { t } = useTheme();
  const day = localDate(date);
  return (
    <View
      style={{ width: large ? 68 : 46, borderRadius: large ? radius.lg : radius.md, backgroundColor: t.chip, overflow: 'hidden', alignItems: 'center', opacity: faded ? 0.5 : 1 }}
    >
      <View style={{ alignSelf: 'stretch', height: large ? 6 : 4, backgroundColor: color }} />
      <Text style={{ fontSize: large ? font.xs : font.tiny, fontWeight: '700', color: t.mutedStrong, marginTop: large ? 5 : 3, textTransform: 'uppercase' }}>
        {day.toLocaleDateString(undefined, { month: 'short' })}
      </Text>
      <Text style={{ fontSize: large ? font.xxl : font.xl, fontWeight: '700', color: t.heading, lineHeight: large ? 34 : 26, marginBottom: large ? 6 : 4 }}>
        {day.getDate()}
      </Text>
    </View>
  );
}

type Note = { text: string; kind: 'error' | 'success' } | null;

/** Someone's events: their teams', the ones they and their children signed up for, and for a coach, the ones they run.
 * With edit (a coach's Events tab), they add and change the ones they run here; on Home they only see who signed up.
 * With days, only that many days from today, as on Home; otherwise upcoming ones, the past year's, or the canceled
 * ones. Canceled events are in the others too, crossed out. */
export function EventList({
  coach,
  edit,
  days,
  goTo,
}: {
  coach: boolean;
  edit?: EventsTabProps;
  days?: number;
  goTo?: (path: string) => void;
}) {
  const { t } = useTheme();
  const [when, setWhen] = useState<'future' | 'past' | 'canceled'>('future');
  const [found, setFound] = useState<{ run: CoachEvent[]; family: MySchedule } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<number | 'new' | null>(null);
  const [note, setNote] = useState<Note>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const today = todayIso();
      const [start, end] =
        days !== undefined ? [today, addDays(today, days - 1)] : when === 'past' ? [addDays(today, -366), addDays(today, -1)] : [today, addDays(today, 365)];
      const [run, family] = await Promise.all([
        coach ? api.events(days !== undefined ? 'future' : when) : Promise.resolve([]),
        when === 'canceled' && days === undefined ? api.canceledSchedule() : api.mySchedule(start, end),
      ]);
      // The events they run aren't limited to a year, only to the days Home shows.
      setFound({ run: days !== undefined ? run.filter((e) => e.date <= end) : run, family });
    } catch (e) {
      setError(errorText(e));
    }
  }, [coach, days, when]);

  useEffect(() => {
    load();
  }, [load, edit?.version]);

  const saved = (message: string) => {
    // A new event is most likely upcoming, so show the upcoming ones.
    if (editing === 'new') setWhen('future');
    setEditing(null);
    setNote({ text: message, kind: 'success' });
    if (edit) edit.onChanged();
    else load();
  };
  const failed = (text: string) => setNote({ text, kind: 'error' });

  const end = async (event: CoachEvent, apply: Apply) => {
    try {
      const how = await cancelOrDelete(event, apply);
      if (how) saved(how === 'deleted' ? 'Event deleted.' : 'Event canceled. Everyone signed up was told.');
    } catch (e) {
      failed(errorText(e));
    }
  };

  const restore = async (event: CoachEvent) => {
    if (!(await confirm(`Put ${event.title} on ${longDate(event.date)} back on? Everyone signed up is told.`, 'Put it back on'))) return;
    try {
      await api.restoreEvent(event.id);
      saved('Event back on. Everyone signed up was told.');
    } catch (e) {
      failed(errorText(e));
    }
  };

  const runIds = new Set(found?.run.map((e) => e.id));
  const items =
    found &&
    [
      ...found.run.map(
        (e): Upcoming => ({
          key: `run-${e.id}`,
          date: e.date,
          start: e.start,
          end: e.end,
          timezone: e.timezone,
          label: e.title,
          place: e.locationName,
          who: `${e.taken} signed up`,
          color: 'event',
          canceled: e.canceled,
          details: (
            <RunEventDetails
              event={e}
              seeOnly={!!e.organization}
              coachZone={edit?.coachZone}
              onEdit={
                edit &&
                (() => {
                  setEditing(e.id);
                  setNote(null);
                })
              }
              onEnd={edit && ((apply) => end(e, apply))}
              onRestore={edit && (() => restore(e))}
              onChanged={saved}
              onError={failed}
              goTo={goTo}
            />
          ),
          replacedBy:
            edit && editing === e.id ? (
              <EventForm
                event={e}
                locations={edit.locations}
                sports={edit.sports}
                coachZone={edit.coachZone}
                onSaved={saved}
                onCancel={() => setEditing(null)}
                onEnded={(how) => saved(how === 'deleted' ? 'Event deleted.' : 'Event canceled. Everyone signed up was told.')}
              />
            ) : undefined,
        }),
      ),
      ...found.family.teamEvents.map((e) => teamEvent(e, goTo)),
      // A coach's own events are listed once, as ones they run, and what their family signed up for has its own color.
      ...found.family.events
        .filter((e) => !runIds.has(e.id))
        .map((e) => (coach ? { ...signedUp(e), color: 'signedUp' as const } : signedUp(e))),
    ];

  return (
    <>
      {note && <Message text={note.text} kind={note.kind} />}
      {days === undefined && (
        <Text style={{ color: t.mutedStrong, marginBottom: 8, lineHeight: 20 }}>
          {edit
            ? "Clinics, camps, and other sessions you run at a set time and place. Their times come off your availability. Your teams' events, and events your family signed up for, are here too."
            : "Your teams' practices and games, and the events you and your children signed up for."}
        </Text>
      )}
      {edit &&
        (editing === 'new' ? (
          <EventForm
            locations={edit.locations}
            sports={edit.sports}
            coachZone={edit.coachZone}
            onSaved={saved}
            onCancel={() => setEditing(null)}
          />
        ) : (
          <View style={{ marginBottom: 12 }}>
            <Button
              label="+ Add an event"
              kind="secondary"
              onPress={() => {
                setEditing('new');
                setNote(null);
              }}
            />
          </View>
        ))}
      {days === undefined && (
        <Choice
          options={[
            { key: 'future', label: 'Upcoming' },
            { key: 'past', label: 'Past' },
            { key: 'canceled', label: 'Canceled' },
          ]}
          value={when}
          onChange={(value) => {
            setFound(null);
            setWhen(value);
          }}
        />
      )}
      <UpcomingList
        items={items}
        error={error}
        onRetry={load}
        show={days !== undefined ? 'unfinished' : when === 'future' ? 'soonest' : 'newest'}
        empty={
          days !== undefined
            ? `Nothing in the next ${days === 7 ? 'week' : `${days} days`}.`
            : { future: 'No upcoming events.', past: 'No past events.', canceled: 'No canceled events.' }[when]
        }
        zone={edit?.coachZone}
      />
    </>
  );
}
