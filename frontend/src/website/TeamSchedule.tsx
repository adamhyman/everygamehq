// A team's schedule, on its page: practices, games, and other events. Families answer whether their player is
// coming; whoever keeps the schedule (its coaches and manager) adds, changes, and cancels events and sees every
// player's answer. The team is told about new events, changes to when or where, and cancellations.
import { useEffect, useState } from 'react';
import { ActivityIndicator, Text, View } from 'react-native';

import { useTheme } from '../theme';
import {
  api,
  ApiError,
  fullName,
  RSVP_ANSWERS,
  showDate,
  teamEventName,
  toIsoDate,
  typeDate,
  type RsvpAnswer,
  type TeamEvent,
  type TeamEventFields,
  type TeamEventKind,
  type TeamSchedule as Schedule,
} from './api';
import { longDate, MapLinks, parseTime, timeLabel } from './CoachScheduleScreen';
import { Button, Card, Choice, confirm, Field, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

const KINDS: { key: TeamEventKind; label: string }[] = [
  { key: 'practice', label: 'Practice' },
  { key: 'game', label: 'Game' },
  { key: 'other', label: 'Other' },
];

function EventForm({
  teamId,
  event,
  onSaved,
  onCancel,
}: {
  teamId: number;
  event?: TeamEvent;
  onSaved: (schedule: Schedule, message: string) => void;
  onCancel: () => void;
}) {
  const { t } = useTheme();
  const [kind, setKind] = useState<TeamEventKind>(event?.kind ?? 'practice');
  const [title, setTitle] = useState(event?.title ?? '');
  const [date, setDate] = useState(event ? showDate(event.date) : '');
  const [start, setStart] = useState(event ? timeLabel(event.start) : '');
  const [end, setEnd] = useState(event ? timeLabel(event.end) : '');
  const [arrive, setArrive] = useState(event?.arrive !== null && event?.arrive !== undefined ? timeLabel(event.arrive) : '');
  const [locationName, setLocationName] = useState(event?.locationName ?? '');
  const [address, setAddress] = useState(event?.address ?? '');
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
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
        <Field label="Place (optional)" value={locationName} onChangeText={setLocationName} maxLength={100} placeholder="Lincoln Gym" />
        <Field label="Address (optional)" value={address} onChangeText={setAddress} maxLength={200} placeholder="123 Main St" />
      </View>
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

export function TeamSchedule({ teamId }: { teamId: number }) {
  const { t } = useTheme();
  const [past, setPast] = useState(false);
  const [schedule, setSchedule] = useState<Schedule | null>(null);
  // The event being edited, or 'new' while adding one.
  const [editing, setEditing] = useState<number | 'new' | null>(null);
  // The event whose answers are open.
  const [showing, setShowing] = useState<number | null>(null);
  const [note, setNote] = useState<{ text: string; kind: 'error' | 'success' } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    setSchedule(null);
    api.teamSchedule(teamId, past).then(setSchedule, (e) => setNote({ text: errorText(e), kind: 'error' }));
  }, [teamId, past]);

  const run = async (key: string, action: () => Promise<Schedule>, done?: string) => {
    setBusy(key);
    setNote(null);
    try {
      const next = await action();
      // Changes answer with the upcoming events.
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

  const saved = (next: Schedule, message: string) => {
    setEditing(null);
    setPast(false);
    setSchedule(next);
    setNote({ text: message, kind: 'success' });
  };

  const answerLabel = (answer: string | null) => RSVP_ANSWERS.find((a) => a.key === answer)?.label ?? 'No answer';
  const row = { paddingVertical: 12, borderTopWidth: 1, borderTopColor: t.grid, gap: 4 };

  const card = (e: TeamEvent) => {
    const upcoming = !past && !e.canceled;
    const { going, maybe, not_going: notGoing, none } = e.counts;
    return (
      <View key={e.id} style={[row, e.canceled && { opacity: 0.6 }]}>
        <Text style={{ color: t.heading, fontWeight: '700', fontSize: 16, textDecorationLine: e.canceled ? 'line-through' : 'none' }}>
          {teamEventName(e)}
        </Text>
        {e.canceled && <Text style={{ color: '#c92a2a', fontWeight: '700' }}>Canceled</Text>}
        <Text style={{ color: t.text }}>
          {longDate(e.date)}, {timeLabel(e.start)} – {timeLabel(e.end)}
          {e.arrive !== null && e.arrive < e.start ? ` · Arrive by ${timeLabel(e.arrive)}` : ''}
        </Text>
        {!!(e.locationName || e.address) && (
          <Text style={{ color: t.mutedStrong }}>{[e.locationName, e.address].filter(Boolean).join(' · ')}</Text>
        )}
        {!!e.address && <MapLinks address={e.address} />}
        {!!e.notes && <Text style={{ color: t.text, lineHeight: 20 }}>{e.notes}</Text>}

        {upcoming &&
          e.yours.map((y) => (
            <View key={y.player.id} style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8, marginTop: 4 }}>
              <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 12 }}>{y.player.firstName}:</Text>
              <Choice<RsvpAnswer | ''>
                options={RSVP_ANSWERS}
                value={y.answer ?? ''}
                onChange={(answer) => answer && run(`rsvp-${e.id}-${y.player.id}`, () => api.rsvp(e.id, y.player.id, answer))}
              />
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
          <EventForm teamId={teamId} event={e} onSaved={saved} onCancel={() => setEditing(null)} />
        )}
      </View>
    );
  };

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
      {editing === 'new' && <EventForm teamId={teamId} onSaved={saved} onCancel={() => setEditing(null)} />}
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
