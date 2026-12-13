// A team's schedule, on its page: practices, games, and other events. Families answer whether their player is
// coming; whoever keeps the schedule (its coaches and manager) adds, changes, and cancels events and sees every
// player's answer. The team is told about new events, changes to when or where, and cancellations. Each event also has
// a page of its own, /team-event/<id>, with the same answers and changes.
import { useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, Text, View } from 'react-native';

import { useTheme } from '../theme';
import {
  api,
  ApiError,
  fullName,
  teamEventPath,
  teamPath,
  RSVP_ANSWERS,
  showDate,
  teamEventName,
  toIsoDate,
  typeDate,
  type Place,
  type RsvpAnswer,
  type TeamEvent,
  type TeamEventFields,
  type TeamEventKind,
  type TeamSchedule as Schedule,
} from './api';
import { longDate, MapLinks, parseTime, timeLabel, todayIso } from './CoachScheduleScreen';
import { zoneName, zoneNote } from './timezones';
import { AddressField, Button, Card, Choice, confirm, EventZoneField, Field, Message, TimeZoneField } from './ui';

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
  onSaved,
  onCancel,
}: {
  teamId: number;
  // Where the team plays: its events' time zone, unless one is somewhere else.
  teamZone: string;
  event?: TeamEvent;
  places: Place[];
  onSaved: (schedule: Schedule, message: string) => void;
  onCancel: () => void;
}) {
  const { t, styles } = useTheme();
  const [kind, setKind] = useState<TeamEventKind>(event?.kind ?? 'practice');
  const [title, setTitle] = useState(event?.title ?? '');
  const [date, setDate] = useState(event ? showDate(event.date) : '');
  const [start, setStart] = useState(event ? timeLabel(event.start) : '');
  const [end, setEnd] = useState(event ? timeLabel(event.end) : '');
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
  const [opponent, setOpponent] = useState(event?.opponent ?? '');
  const [homeAway, setHomeAway] = useState<'home' | 'away' | ''>(event?.homeAway ?? '');
  const [notes, setNotes] = useState(event?.notes ?? '');
  const [repeatUntil, setRepeatUntil] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    const day = toIsoDate(date);
    const [startMinutes, endMinutes] = [parseTime(start), parseTime(end)];
    const arriveMinutes = arrive.trim() ? parseTime(arrive) : null;
    const until = repeatUntil.trim() ? toIsoDate(repeatUntil) : null;
    const problem = !day
      ? 'Enter the date as MM/DD/YYYY.'
      : startMinutes === null || endMinutes === null || (arrive.trim() && arriveMinutes === null)
        ? 'Enter times like 5:00 PM.'
        : repeatUntil.trim() && !until
          ? 'Enter the last date to repeat it as MM/DD/YYYY.'
          : null;
    if (problem) {
      setError(problem);
      return;
    }
    const fields: TeamEventFields = {
      kind,
      title,
      date: day!,
      start: startMinutes!,
      end: endMinutes!,
      arrive: arriveMinutes,
      timezone: zone === teamZone ? null : zone,
      locationName,
      address,
      opponent,
      homeAway: homeAway || null,
      notes,
      ...(until && { repeatUntil: until }),
    };
    setBusy(true);
    setError(null);
    try {
      const saved = await (event ? api.editTeamEvent(event.id, fields) : api.addTeamEvent(teamId, fields));
      onSaved(saved, event ? 'Saved. The team is told if its time or place changed.' : 'Added. The team has been told.');
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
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
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
        <Field label="Date" value={date} onChangeText={(v) => setDate(typeDate(v))} placeholder="MM/DD/YYYY" inputMode="numeric" />
        {time('Starts', start, setStart)}
        {time('Ends', end, setEnd)}
        {time('Arrive by (optional)', arrive, setArrive, 'If players should come early.')}
      </View>
      <EventZoneField value={zone} usual={teamZone} onChange={setZone} />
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
        </View>
      )}
      <Field label="Notes (optional)" value={notes} onChangeText={setNotes} multiline numberOfLines={3} maxLength={2000} placeholder="Wear white jerseys." />
      {!event && (
        <Field
          label="Repeat every week until (optional)"
          value={repeatUntil}
          onChangeText={(v) => setRepeatUntil(typeDate(v))}
          placeholder="MM/DD/YYYY"
          inputMode="numeric"
          hint="Adds one each week through this date, up to a year. Each can be changed or canceled on its own."
        />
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
      <Text style={{ color: t.muted, fontSize: 13, marginTop: -4, marginBottom: 12 }}>
        Its events' times are in this time zone, except ones you've put somewhere else.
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
  const single = eventId !== undefined;
  const [past, setPast] = useState(false);
  const [schedule, setSchedule] = useState<Schedule | null>(null);
  // The event being edited, or 'new' while adding one.
  const [editing, setEditing] = useState<number | 'new' | null>(null);
  // The event whose answers are open. On an event's own page, they start open.
  const [showing, setShowing] = useState<number | null>(eventId ?? null);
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

  const cancelEvent = async (e: TeamEvent) => {
    if (!(await confirm(`Cancel ${teamEventName(e).toLowerCase()} on ${longDate(e.date)}? The team will be told.`, 'Cancel it'))) return;
    run(`cancel-${e.id}`, () => api.cancelTeamEvent(e.id), 'Canceled. The team has been told.');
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
    const upcoming = !(single ? e.date < todayIso() : past) && !e.canceled && !schedule!.archived;
    const { going, maybe, not_going: notGoing, none } = e.counts;
    const name = (
      <Text style={{ color: t.heading, fontWeight: '700', fontSize: single ? 22 : 16, textDecorationLine: e.canceled ? 'line-through' : 'none' }}>
        {teamEventName(e)}
      </Text>
    );
    return (
      <View key={e.id} style={[row, single && i === 0 && { borderTopWidth: 0, paddingTop: 0 }, e.canceled && { opacity: 0.6 }]}>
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
        {e.canceled && <Text style={{ color: '#c92a2a', fontWeight: '700' }}>Canceled</Text>}
        <Text style={{ color: t.text }}>
          {longDate(e.date)}, {timeLabel(e.start)} – {timeLabel(e.end)}
          {zoneNote(e.timezone)}
          {e.arrive !== null && e.arrive < e.start ? ` · Arrive by ${timeLabel(e.arrive)}` : ''}
        </Text>
        {!!(e.locationName || e.address) && (
          <Text style={{ color: t.mutedStrong }}>{[e.locationName, e.address].filter(Boolean).join(' · ')}</Text>
        )}
        {!!e.address && <MapLinks address={e.address} />}
        {!!e.notes && <Text style={{ color: t.text, lineHeight: 20 }}>{e.notes}</Text>}

        {upcoming &&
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
                  <Text style={{ color: t.muted, fontSize: 13 }}>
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
                  <Text style={{ color: t.muted, fontSize: 13 }}>Your parents answer for you. Pick one to ask them.</Text>
                ))}
            </View>
          ))}
        {!e.canceled && (
          <Text style={{ color: t.muted, fontSize: 13, marginTop: 2 }}>
            {going} going · {maybe} maybe · {notGoing} can't go · {none} no answer
          </Text>
        )}

        {schedule!.youSchedule && (
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 4 }}>
            {!e.canceled && (
              <Button label={showing === e.id ? "Hide who's coming" : "Who's coming"} kind="secondary" onPress={() => setShowing(showing === e.id ? null : e.id)} />
            )}
            {upcoming && <Button label="Edit" kind="secondary" onPress={() => setEditing(e.id)} />}
            {upcoming && <Button label="Cancel event" kind="secondary" onPress={() => cancelEvent(e)} busy={busy === `cancel-${e.id}`} />}
          </View>
        )}
        {showing === e.id &&
          e.answers?.map((a) => (
            <Text key={a.player.id} style={{ color: t.text, fontSize: 13 }}>
              {fullName(a.player)}: <Text style={{ fontWeight: '600' }}>{answerLabel(a.answer)}</Text>
            </Text>
          ))}
        {editing === e.id && (
          <EventForm
            teamId={schedule!.team?.id ?? teamId!}
            teamZone={schedule!.timezone}
            event={e}
            places={schedule?.places ?? []}
            onSaved={saved}
            onCancel={() => setEditing(null)}
          />
        )}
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

  return (
    <Card title="Schedule">
      {note && <Message text={note.text} kind={note.kind} />}
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 4 }}>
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
          <TeamZone teamId={teamId!} zone={schedule.timezone} onSaved={(next) => saved(next, `Saved. Times are in ${zoneName(next.timezone)}.`)} />
        ))}
      {editing === 'new' && schedule && (
        <EventForm teamId={teamId!} teamZone={schedule.timezone} places={schedule.places ?? []} onSaved={saved} onCancel={() => setEditing(null)} />
      )}
      {!schedule ? (
        <ActivityIndicator />
      ) : schedule.events.length === 0 ? (
        <Text style={{ color: t.muted }}>{past ? 'No past events.' : 'Nothing on the schedule yet.'}</Text>
      ) : (
        schedule.events.map(card)
      )}
    </Card>
  );
}
