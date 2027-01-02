// A team's schedule, on its page: practices, games, and other events. Families answer whether their player is
// coming; whoever keeps the schedule (its coaches and manager) adds, changes, and cancels events and sees every
// player's answer. The team is told about new events, changes to when or where, and cancellations. Each event also has
// a page of its own, /team-event/<id>, with the same answers and changes.
import { useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, Text, TextInput, View } from 'react-native';

import { font, radius, useTheme } from '../theme';
import {
  api,
  ApiError,
  APPLY_OPTIONS,
  fullName,
  mediumDate,
  repeatLabel,
  teamEventPath,
  teamPath,
  RSVP_ANSWERS,
  showDate,
  teamEventName,
  toIsoDate,
  typeDate,
  type Apply,
  type Place,
  type RsvpAnswer,
  type TeamEvent,
  type TeamEventFields,
  type TeamEventKind,
  type TeamSchedule as Schedule,
} from './api';
import { addDays, longDate, MapLinks, parseTime, timeLabel, timeRange, todayIso } from './CoachScheduleScreen';
import { EventTimesField, RepeatField, useEventTimes, useRepeat, type EventTimesValue } from './EventTimes';
import { useCalendarColors } from './calendarColors';
import { DateTile, weekdayName } from './EventList';
import { momentOf, zoneName, zoneNote } from './timezones';
import { AddressField, Button, Card, Checkbox, Choice, confirm, Field, Message, TextButton, TimeZoneField } from './ui';

// How many days ahead a team's upcoming events show at first.
const SOON_DAYS = 30;

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

const KINDS: { key: TeamEventKind; label: string }[] = [
  { key: 'practice', label: 'Practice' },
  { key: 'game', label: 'Game' },
  { key: 'other', label: 'Other' },
];

function EventForm({
  teamId,
  teamZone,
  event,
  places,
  savesPlaces,
  onSaved,
  onCancel,
}: {
  teamId: number;
  // Where the team plays: its events' time zone, unless one is somewhere else.
  teamZone: string;
  event?: TeamEvent;
  places: Place[];
  // Whether a new place can be saved to their own locations: for coaches.
  savesPlaces: boolean;
  onSaved: (schedule: Schedule, message: string) => void;
  onCancel: () => void;
}) {
  const { t, styles } = useTheme();
  const [kind, setKind] = useState<TeamEventKind>(event?.kind ?? 'practice');
  const [title, setTitle] = useState(event?.title ?? '');
  const times = useEventTimes(event);
  const [arrive, setArrive] = useState(event?.arrive !== null && event?.arrive !== undefined ? timeLabel(event.arrive) : '');
  const [zone, setZone] = useState(event?.timezone ?? teamZone);
  const [locationName, setLocationName] = useState(event?.locationName ?? '');
  const [address, setAddress] = useState(event?.address ?? '');
  const samePlace = (p: Place) => p.name === locationName && p.address === address;
  // Whether it's at a saved place or a new one. An event at a place that isn't saved opens on new.
  const [where, setWhere] = useState<'saved' | 'new'>(
    places.length && (!event?.locationName || places.some((p) => p.name === event.locationName && p.address === event.address))
      ? 'saved'
      : 'new',
  );
  // Whether a new place is also added to their own locations, to use again on their events and other teams.
  const [savePlace, setSavePlace] = useState(false);
  const [opponent, setOpponent] = useState(event?.opponent ?? '');
  const [homeAway, setHomeAway] = useState<'home' | 'away' | ''>(event?.homeAway ?? '');
  const [notes, setNotes] = useState(event?.notes ?? '');
  const repeat = useRepeat();
  // For an event in a series: which ones a change is for, and when the series ends.
  const [apply, setApply] = useState<Apply>('one');
  const [until, setUntil] = useState(event?.series ? showDate(event.series.until) : '');
  const [ending, setEnding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    const when = times.read();
    const arriveMinutes = arrive.trim() ? parseTime(arrive) : null;
    const repeating = event || typeof when === 'string' ? null : repeat.read(when.date);
    const problem =
      typeof when === 'string'
        ? when
        : arrive.trim() && arriveMinutes === null
          ? 'Enter the time players arrive like 5:00 PM.'
          : typeof repeating === 'string'
            ? repeating
            : null;
    if (problem) {
      setError(problem);
      return;
    }
    const fields: TeamEventFields = {
      kind,
      title,
      ...(when as EventTimesValue),
      arrive: arriveMinutes,
      timezone: zone,
      locationName,
      address,
      opponent,
      homeAway: homeAway || null,
      notes,
      saveLocation: savesPlaces && where === 'new' && savePlace,
      ...(repeating && typeof repeating !== 'string' && { repeat: repeating }),
    };
    setBusy(true);
    setError(null);
    try {
      const saved = await (event ? api.editTeamEvent(event.id, fields, apply) : api.addTeamEvent(teamId, fields));
      onSaved(saved, event ? 'Saved. The team is told if its time or place changed.' : 'Added. The team has been told.');
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  // A later end adds the dates up to it, and an earlier one cancels the ones after it.
  const changeEnd = async () => {
    const last = toIsoDate(until);
    if (!event?.series || !last) {
      setError('Enter the last date it repeats as MM/DD/YYYY.');
      return;
    }
    setEnding(true);
    setError(null);
    try {
      const saved = await api.changeSeriesEnd(event.series.id, last);
      onSaved(
        saved,
        last > event.series.until ? 'Added the dates up to then. The team has been told.' : 'Canceled the dates after then. The team has been told.',
      );
    } catch (e) {
      setError(errorText(e));
    } finally {
      setEnding(false);
    }
  };

  const label = { color: t.mutedStrong, fontWeight: '600' as const, marginBottom: 4 };
  const time = (text: string, value: string, set: (v: string) => void, hint?: string) => (
    <Field label={text} value={value} onChangeText={set} placeholder="5:00 PM" hint={hint} />
  );
  return (
    <View style={{ marginTop: 12, paddingTop: 12, borderTopWidth: 1, borderTopColor: t.grid }}>
      <Message text={error} />
      <Choice options={KINDS} value={kind} onChange={setKind} />
      {kind === 'game' && (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
          <Field label="Opponent (optional)" value={opponent} onChangeText={setOpponent} maxLength={100} placeholder="Lincoln Lions" />
          <View style={{ minWidth: 200 }}>
            <Text style={label}>Home or away</Text>
            <Choice
              options={[
                { key: 'home' as const, label: 'Home' },
                { key: 'away' as const, label: 'Away' },
              ]}
              value={homeAway}
              onChange={setHomeAway}
            />
          </View>
        </View>
      )}
      <Field
        label={kind === 'other' ? 'Title' : 'Title (optional)'}
        value={title}
        onChangeText={setTitle}
        maxLength={120}
        placeholder={kind === 'other' ? 'Team photos' : kind === 'game' ? 'Semifinal' : 'Shooting practice'}
      />
      <EventTimesField
        times={times}
        zone={zone}
        usual={teamZone}
        onZone={setZone}
        instead="set it to repeat every day instead."
      />
      {!event && <RepeatField repeat={repeat} firstDate={toIsoDate(times.startDate)} />}
      {event?.series && (
        <View style={{ marginBottom: 12 }}>
          <Text style={label}>Repeats {repeatLabel(event.series)}, until</Text>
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
            A later date adds the dates up to it. An earlier one cancels the ones after it.
          </Text>
        </View>
      )}
      {time('Players arrive (optional)', arrive, setArrive, 'On the start date, if players should come early.')}
      <Text style={label}>Place (optional)</Text>
      {places.length > 0 && (
        <Choice
          options={[
            { key: 'saved' as const, label: 'A saved place' },
            { key: 'new' as const, label: 'A new place' },
          ]}
          value={where}
          onChange={(next) => {
            setWhere(next);
            // Start fresh, rather than keep one picked from the other.
            setLocationName('');
            setAddress('');
          }}
        />
      )}
      {where === 'saved' ? (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
          {places.map((p) => (
            <Pressable
              key={`${p.name}|${p.address}`}
              onPress={() => {
                // Picking it again clears it, since the place is optional.
                setLocationName(samePlace(p) ? '' : p.name);
                setAddress(samePlace(p) ? '' : p.address);
              }}
              accessibilityRole="radio"
              accessibilityState={{ selected: samePlace(p) }}
              accessibilityHint={p.address || undefined}
              style={[styles.chip, samePlace(p) && styles.chipOn]}
            >
              <Text style={[styles.chipText, samePlace(p) && styles.chipTextOn]}>{p.name}</Text>
            </Pressable>
          ))}
        </View>
      ) : (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
          <Field label="Place" value={locationName} onChangeText={setLocationName} maxLength={100} placeholder="Lincoln Gym" />
          <AddressField
            label="Address"
            value={address}
            onChangeText={setAddress}
            onName={(found) => !locationName.trim() && setLocationName(found)}
            placeholder="123 Main St"
          />
          {savesPlaces && (
            <View style={{ width: '100%', marginBottom: 12 }}>
              <Checkbox label="Save to my locations" checked={savePlace} onPress={() => setSavePlace(!savePlace)} />
              <Text style={{ color: t.muted, fontSize: font.sm }}>
                {savePlace
                  ? 'So you can use it again on your own events and other teams, and mark your available times there.'
                  : "It's still offered for this team's other events."}
              </Text>
            </View>
          )}
        </View>
      )}
      <Field label="Notes (optional)" value={notes} onChangeText={setNotes} multiline numberOfLines={3} maxLength={2000} placeholder="Wear white jerseys." />
      {event?.series && (
        <>
          <Text style={label}>Change</Text>
          <Choice options={APPLY_OPTIONS} value={apply} onChange={setApply} />
        </>
      )}
      <View style={{ flexDirection: 'row', gap: 8 }}>
        <Button label={event ? 'Save' : 'Add to the schedule'} onPress={save} busy={busy} />
        <Button label="Cancel" kind="secondary" onPress={onCancel} />
      </View>
    </View>
  );
}

// Where the team plays, for whoever keeps its schedule to change.
function TeamZone({ teamId, zone, onSaved }: { teamId: number; zone: string; onSaved: (schedule: Schedule) => void }) {
  const { t } = useTheme();
  const [changing, setChanging] = useState(false);
  const [value, setValue] = useState(zone);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      onSaved(await api.setTeamTimezone(teamId, value));
      setChanging(false);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  if (!changing) {
    return (
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 8 }}>
        <Text style={{ color: t.mutedStrong }}>The team plays in {zoneName(zone)}.</Text>
        <Pressable
          onPress={() => {
            setValue(zone);
            setChanging(true);
          }}
          accessibilityRole="button"
        >
          <Text style={{ color: t.accent }}>Change</Text>
        </Pressable>
      </View>
    );
  }
  return (
    <View style={{ marginBottom: 8 }}>
      <Message text={error} />
      <TimeZoneField label="Where the team plays" value={value} onChange={setValue} />
      <Text style={{ color: t.muted, fontSize: font.sm, marginTop: -4, marginBottom: 12 }}>
        Events you add are in this time zone, unless you put one somewhere else. Changing it doesn't move events already on the schedule.
      </Text>
      <View style={{ flexDirection: 'row', gap: 8 }}>
        <Button label="Save" onPress={save} busy={busy} />
        <Button label="Cancel" kind="secondary" onPress={() => setChanging(false)} />
      </View>
    </View>
  );
}

// zoneInSettings: where the team plays is changed in its Settings tab (a coach's own team), not here.
/** A team event's page: the event, as the team's schedule shows it, with a link back to its team. */
export function TeamEventScreen({ id, goTo }: { id: number; goTo: (path: string) => void }) {
  return (
    <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center', gap: 16 }}>
      <TeamSchedule eventId={id} goTo={goTo} />
    </View>
  );
}

// teamId: the team's whole schedule. eventId instead: only that event, for its own page, with whose it is. goTo opens
// an event's page from its name.
export function TeamSchedule({
  teamId,
  eventId,
  zoneInSettings = false,
  goTo,
}: {
  teamId?: number;
  eventId?: number;
  zoneInSettings?: boolean;
  goTo?: (path: string) => void;
}) {
  const { t } = useTheme();
  const colors = useCalendarColors();
  const single = eventId !== undefined;
  const [past, setPast] = useState(false);
  // Upcoming lists start with the next 30 days (SOON_DAYS), until someone asks to see the rest.
  const [showAll, setShowAll] = useState(false);
  const [schedule, setSchedule] = useState<Schedule | null>(null);
  // The event being edited, or 'new' while adding one.
  const [editing, setEditing] = useState<number | 'new' | null>(null);
  // The event whose answers are open. On an event's own page, they start open.
  const [showing, setShowing] = useState<number | null>(eventId ?? null);
  // An event in a series being canceled, while asking which.
  const [cancelling, setCancelling] = useState<number | null>(null);
  const [note, setNote] = useState<{ text: string; kind: 'error' | 'success' } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  // The whole schedule, or the one event, as it is now.
  const fetch = () => (single ? api.teamEvent(eventId) : api.teamSchedule(teamId!, past));

  useEffect(() => {
    setSchedule(null);
    fetch().then(setSchedule, (e) => setNote({ text: errorText(e), kind: 'error' }));
  }, [teamId, eventId, past]);

  const run = async (key: string, action: () => Promise<Schedule>, done?: string) => {
    setBusy(key);
    setNote(null);
    try {
      // Changes answer with the team's upcoming events, so an event's own page loads it again.
      const next = single ? (await action(), await fetch()) : await action();
      setPast(false);
      setSchedule(next);
      if (done) setNote({ text: done, kind: 'success' });
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(null);
    }
  };

  const cancelEvent = async (e: TeamEvent, apply?: Apply) => {
    // One in a series asks which to cancel.
    if (e.series && !apply) return setCancelling(e.id);
    setCancelling(null);
    if (!apply && !(await confirm(`Cancel ${teamEventName(e).toLowerCase()} on ${longDate(e.date)}? The team will be told.`, 'Cancel it'))) return;
    run(`cancel-${e.id}`, () => api.cancelTeamEvent(e.id, apply), 'Canceled. The team has been told.');
  };

  const saved = async (next: Schedule, message: string) => {
    setEditing(null);
    setPast(false);
    setSchedule(single ? await fetch().catch(() => next) : next);
    setNote({ text: message, kind: 'success' });
  };

  const answerLabel = (answer: string | null) => RSVP_ANSWERS.find((a) => a.key === answer)?.label ?? 'No answer';
  const row = { paddingVertical: 12, borderTopWidth: 1, borderTopColor: t.grid, gap: 4 };

  const card = (e: TeamEvent, i: number) => {
    const over = momentOf(e.date, e.end, e.timezone) <= Date.now();
    // Answers close when it starts.
    const started = momentOf(e.date, e.start, e.timezone) <= Date.now();
    const upcoming = !(single ? over : past) && !e.canceled && !schedule!.archived;
    const name = (
      <Text style={{ color: t.heading, fontWeight: '700', fontSize: single ? font.xl : font.md, textDecorationLine: e.canceled ? 'line-through' : 'none' }}>
        {teamEventName(e)}
      </Text>
    );
    const heading = (
      <>
        {single && schedule!.team && (
          <Text
            accessibilityRole="link"
            style={{ color: t.accent, fontWeight: '600' }}
            onPress={() => goTo?.(teamPath(schedule!.team!.id))}
          >
            {schedule!.team.name}
          </Text>
        )}
        {!single && goTo ? (
          <Pressable onPress={() => goTo(teamEventPath(e.id))} accessibilityRole="link">
            {name}
          </Pressable>
        ) : (
          name
        )}
      </>
    );
    const rest = (
      <>
        {e.canceled && <Text style={{ color: t.danger, fontWeight: '700' }}>Canceled</Text>}
        <Text style={{ color: t.text }}>
          {single ? `${longDate(e.date)}, ` : `${weekdayName(e.date, 'long')} · `}
          {timeRange(e.date, e.start, e.end)}
          {zoneNote(e.timezone)}
          {e.arrive !== null && e.arrive < e.start ? ` · Arrive by ${timeLabel(e.arrive)}` : ''}
        </Text>
        {e.series && (
          <Text style={{ color: t.mutedStrong }}>
            Repeats {repeatLabel(e.series)} through {mediumDate(e.series.until)}
          </Text>
        )}
        {!!(e.locationName || e.address) && (
          <Text style={{ color: t.mutedStrong }}>{[e.locationName, e.address].filter(Boolean).join(' · ')}</Text>
        )}
        {!!e.address && <MapLinks address={e.address} />}
        {!!e.notes && <Text style={{ color: t.text, lineHeight: 20 }}>{e.notes}</Text>}

        {upcoming &&
          !started &&
          e.yours.map((y) => (
            <View key={y.player.id} style={{ marginTop: 4 }}>
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8 }}>
                <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 12 }}>{y.player.firstName}:</Text>
                <Choice<RsvpAnswer | ''>
                  options={RSVP_ANSWERS}
                  // A youth whose parents answer for them sees what they asked for, while they wait.
                  value={y.asked ?? y.answer ?? ''}
                  onChange={(answer) =>
                    answer &&
                    (y.askParent
                      ? answer !== y.asked && run(`rsvp-${e.id}-${y.player.id}`, () => api.askRsvp(e.id, answer), 'Asked your parents. You\'ll hear when they answer.')
                      : run(`rsvp-${e.id}-${y.player.id}`, () => api.rsvp(e.id, y.player.id, answer)))
                  }
                />
              </View>
              {y.askParent &&
                (y.asked ? (
                  <Text style={{ color: t.muted, fontSize: font.sm }}>
                    Waiting for a parent to OK "{answerLabel(y.asked)}"
                    {y.answer ? ` (now: ${answerLabel(y.answer)})` : ''}.{' '}
                    <Text
                      style={{ color: t.accent, fontWeight: '600' }}
                      accessibilityRole="link"
                      onPress={() => run(`rsvp-${e.id}-${y.player.id}`, () => api.takeBackRsvpAsk(e.id))}
                    >
                      Take it back
                    </Text>
                  </Text>
                ) : (
                  <Text style={{ color: t.muted, fontSize: font.sm }}>Your parents answer for you. Pick one to ask them.</Text>
                ))}
            </View>
          ))}
        {!e.canceled && e.counts && (
          <Text style={{ color: t.muted, fontSize: font.sm, marginTop: 2 }}>
            {(
              [
                ['going', 'going'],
                ['maybe', 'maybe'],
                ['not_going', "can't go"],
                ['none', 'no answer'],
              ] as const
            )
              .filter(([key]) => e.counts![key] > 0)
              .map(([key, label]) => `${e.counts![key]} ${label}`)
              .join(' · ') || 'No players on the team yet'}
          </Text>
        )}

        {schedule!.youSchedule && (
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 16, rowGap: 4, marginTop: 4, alignItems: 'center' }}>
            {!e.canceled && <TextButton label={showing === e.id ? "Hide who's coming" : "Who's coming"} onPress={() => setShowing(showing === e.id ? null : e.id)} />}
            {upcoming && <TextButton label="Edit" onPress={() => setEditing(e.id)} />}
            {upcoming && <TextButton label="Cancel event" danger onPress={() => cancelEvent(e)} busy={busy === `cancel-${e.id}`} />}
          </View>
        )}
        {cancelling === e.id && (
          <View style={{ marginTop: 4 }}>
            <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 6 }}>Cancel which? The team will be told.</Text>
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
              {APPLY_OPTIONS.map((o) => (
                <Button key={o.key} label={o.label} kind="danger" onPress={() => cancelEvent(e, o.key)} />
              ))}
              <Button label="Keep them" kind="secondary" onPress={() => setCancelling(null)} />
            </View>
          </View>
        )}
        {showing === e.id &&
          e.answers?.map((a) => (
            <Text key={a.player.id} style={{ color: t.text, fontSize: font.sm }}>
              {fullName(a.player)}: <Text style={{ fontWeight: '600' }}>{answerLabel(a.answer)}</Text>
            </Text>
          ))}
        {editing === e.id && (
          <EventForm
            teamId={schedule!.team?.id ?? teamId!}
            teamZone={schedule!.timezone}
            event={e}
            places={schedule?.places ?? []}
            savesPlaces={!!schedule?.savesPlaces}
            onSaved={saved}
            onCancel={() => setEditing(null)}
          />
        )}
      </>
    );
    const tile = <DateTile date={e.date} color={colors.teamEvent} faded={e.canceled} large={single} />;
    // In a list, the date beside everything about the event; on its own page, beside its name, with the rest below
    // at full width so answering has room.
    return single ? (
      <View key={e.id} style={[row, i === 0 && { borderTopWidth: 0, paddingTop: 0 }, e.canceled && { opacity: 0.6 }]}>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 16, marginBottom: 8 }}>
          {tile}
          <View style={{ flex: 1, gap: 2 }}>{heading}</View>
        </View>
        {rest}
      </View>
    ) : (
      <View key={e.id} style={[row, { flexDirection: 'row', alignItems: 'flex-start', gap: 12 }, e.canceled && { opacity: 0.6 }]}>
        {tile}
        <View style={{ flex: 1, gap: 4 }}>
          {heading}
          {rest}
        </View>
      </View>
    );
  };

  if (single) {
    return (
      <Card>
        {note && <Message text={note.text} kind={note.kind} />}
        {schedule ? schedule.events.map(card) : !note && <ActivityIndicator />}
      </Card>
    );
  }

  // Upcoming events after the next 30 days wait behind a button.
  const soonEnd = addDays(todayIso(), SOON_DAYS);
  const soonCount = schedule ? schedule.events.filter((e) => e.date <= soonEnd).length : 0;
  const shown = !schedule ? [] : past || showAll ? schedule.events : schedule.events.filter((e) => e.date <= soonEnd);
  const later = schedule && !past && !showAll ? schedule.events.length - shown.length : 0;

  return (
    <Card title="Schedule">
      {note && <Message text={note.text} kind={note.kind} />}
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 4, justifyContent: 'space-between', alignItems: 'flex-start' }}>
        <Choice
          options={[
            { key: 'upcoming' as const, label: 'Upcoming' },
            { key: 'past' as const, label: 'Past' },
          ]}
          value={past ? 'past' : 'upcoming'}
          onChange={(v) => setPast(v === 'past')}
        />
        {schedule?.youSchedule && editing !== 'new' && !past && <Button label="Add an event" onPress={() => setEditing('new')} />}
      </View>
      {schedule?.youSchedule &&
        (zoneInSettings ? (
          <Text style={{ color: t.mutedStrong, marginBottom: 8 }}>The team plays in {zoneName(schedule.timezone)}. You can change it in Settings.</Text>
        ) : (
          <TeamZone teamId={teamId!} zone={schedule.timezone} onSaved={(next) => saved(next, `Saved. Events you add are in ${zoneName(next.timezone)}.`)} />
        ))}
      {editing === 'new' && schedule && (
        <EventForm teamId={teamId!} teamZone={schedule.timezone} places={schedule.places ?? []} savesPlaces={!!schedule.savesPlaces} onSaved={saved} onCancel={() => setEditing(null)} />
      )}
      {!schedule ? (
        <ActivityIndicator />
      ) : schedule.events.length === 0 ? (
        <Text style={{ color: t.muted }}>{past ? 'No past events.' : 'Nothing on the schedule yet.'}</Text>
      ) : (
        <>
          {shown.length === 0 && <Text style={{ color: t.muted }}>Nothing in the next {SOON_DAYS} days.</Text>}
          {shown.map(card)}
          {later > 0 && (
            <View style={{ flexDirection: 'row', marginTop: 8 }}>
              <Button
                label={`Show all upcoming events (${later} more after ${longDate(soonEnd)})`}
                kind="secondary"
                onPress={() => setShowAll(true)}
              />
            </View>
          )}
          {showAll && !past && soonCount < schedule.events.length && (
            <View style={{ flexDirection: 'row', marginTop: 8 }}>
              <Button label={`Show only the next ${SOON_DAYS} days`} kind="secondary" onPress={() => setShowAll(false)} />
            </View>
          )}
        </>
      )}
    </Card>
  );
}
