// Cards on Home for you, if you play, and each child you're a parent or guardian of: their next event, their latest
// practice, and how their shooting has gone over the last few weeks.
import { useEffect, useState } from 'react';
import { Pressable, Text, View } from 'react-native';

import { startOfDay } from '../dates';
import { DRILLS } from '../drills';
import { practiceLine } from '../practice';
import { SPORTS, type Sport } from '../sports';
import { useTheme } from '../theme';
import {
  api,
  eventPath,
  fullName,
  hasRole,
  teamEventName,
  teamEventPath,
  type ApiUser,
  type MySchedule,
  type SyncData,
} from './api';
import { addDays, timeLabel, todayIso } from './CoachScheduleScreen';
import { shortDate } from './EventList';
import { momentOf, zoneNote } from './timezones';
import { Button, Card } from './ui';

const DAY = 86_400_000;
// How far ahead to look for someone's next event.
const AHEAD_DAYS = 90;
// The trend shows this many weeks, oldest first.
const WEEKS = 6;

type NextEvent = { key: string; name: string; date: string; start: number; timezone: string; place: string; path: string };

// "Today", "Tomorrow", or like "Sat, Dec 12".
function dayLabel(date: string) {
  const today = todayIso();
  if (date === today) return 'Today';
  if (date === addDays(today, 1)) return 'Tomorrow';
  return shortDate(date);
}

const percent = (made: number, attempts: number) => Math.round((100 * made) / attempts);

// The soonest event the person is going to that hasn't ended or been canceled.
function nextEventFor(personId: number, schedule: MySchedule): NextEvent | null {
  const now = Date.now();
  const theirs = (people: { id: number }[]) => people.some((p) => p.id === personId);
  const found: NextEvent[] = [
    ...schedule.events
      .filter((e) => !e.canceled && theirs(e.people) && momentOf(e.date, e.end, e.timezone) > now)
      .map((e) => ({
        key: `event-${e.id}`,
        name: e.title,
        date: e.date,
        start: e.start,
        timezone: e.timezone,
        place: e.locationName,
        path: eventPath(e),
      })),
    ...schedule.teamEvents
      .filter((e) => !e.canceled && theirs(e.people) && momentOf(e.date, e.end, e.timezone) > now)
      .map((e) => ({
        key: `team-${e.id}`,
        name: `${e.team.name}: ${teamEventName(e)}`,
        date: e.date,
        start: e.arrive !== null && e.arrive < e.start ? e.arrive : e.start,
        timezone: e.timezone,
        place: e.locationName,
        path: teamEventPath(e.id),
      })),
  ];
  found.sort((a, b) => momentOf(a.date, a.start, a.timezone) - momentOf(b.date, b.start, b.timezone));
  return found[0] ?? null;
}

// More people than this are shown as rows in one card, rather than a card each.
const MOST_CARDS = 3;

type Shots = SyncData['practiceSessions'];
type Drills = SyncData['drillSessions'];

// What's shown for one person.
type Summary = {
  id: number;
  name: string;
  // Undefined while the schedule loads, or if it couldn't.
  next: NextEvent | null | undefined;
  shots: Shots;
  drills: Drills;
  // The start of the latest day they recorded practice, or null if they never have.
  latest: number | null;
};

/** You, if you play, then your children. Shows nothing until it loads, or when there's nobody to show. A card each
 * for a few people; for a bigger family, a row each in one card, with the ones who have nothing to show on one line. */
export function PlayerCards({ user, goTo }: { user: ApiUser; goTo: (path: string) => void }) {
  const { t } = useTheme();
  const [data, setData] = useState<SyncData | null>(null);
  const [schedule, setSchedule] = useState<MySchedule | null>(null);

  useEffect(() => {
    api.load().then((r) => setData(r.changes), () => {});
    const today = todayIso();
    api.mySchedule(today, addDays(today, AHEAD_DAYS)).then(setSchedule, () => {});
  }, []);

  if (!data) return null;
  const users = new Map(data.users.map((u) => [u.id, u]));
  const children = data.links
    .filter((l) => l.managerId === user.id && l.role === 'parent' && !l.deleted && users.has(l.memberId))
    .map((l) => users.get(l.memberId)!)
    .sort((a, b) => fullName(a).localeCompare(fullName(b)));
  const me = hasRole(user, 'player') || user.type === 'youth' ? [users.get(user.id) ?? user] : [];
  const people: Summary[] = [...me, ...children].map((p) => {
    const shots = data.practiceSessions.filter((s) => s.playerId === p.id);
    const drills = data.drillSessions.filter((s) => s.playerId === p.id);
    const days = [...shots, ...drills].map((s) => startOfDay(s.date));
    return {
      id: p.id,
      name: p.id === user.id ? 'You' : fullName(p),
      next: schedule ? nextEventFor(p.id, schedule) : undefined,
      shots,
      drills,
      latest: days.length ? Math.max(...days) : null,
    };
  });
  if (!people.length) return null;
  const practice = (id: number) => goTo(`/practice?player=${id}`);

  if (people.length <= MOST_CARDS) {
    return (
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 16 }}>
        {people.map((p) => (
          <View key={p.id} style={{ flexGrow: 1, flexBasis: 240 }}>
            <Card title={p.name} grow>
              <NextSection next={p.next} goTo={goTo} />
              <PracticeSection person={p} top={p.next !== undefined} />
              <View style={{ flexGrow: 1 }} />
              <View style={{ flexDirection: 'row', marginTop: 14 }}>
                <Button label="Practice" kind="secondary" onPress={() => practice(p.id)} />
              </View>
            </Card>
          </View>
        ))}
      </View>
    );
  }

  const active = people.filter((p) => p.next || p.latest !== null);
  const quiet = people.filter((p) => !p.next && p.latest === null);
  return (
    <Card title="Your players">
      {active.map((p, i) => (
        <View
          key={p.id}
          style={{
            flexDirection: 'row',
            flexWrap: 'wrap',
            columnGap: 24,
            rowGap: 8,
            paddingVertical: 12,
            borderTopWidth: i ? 1 : 0,
            borderTopColor: t.grid,
          }}
        >
          <View style={{ flexBasis: 130, gap: 2 }}>
            <Text style={{ fontWeight: '700', fontSize: 16, color: t.heading }}>{p.name}</Text>
            <Pressable onPress={() => practice(p.id)} accessibilityRole="link">
              <Text style={{ color: t.accent }}>Practice</Text>
            </Pressable>
          </View>
          <View style={{ flexBasis: 220, flexGrow: 1 }}>
            <NextSection next={p.next} goTo={goTo} />
          </View>
          <View style={{ flexBasis: 220, flexGrow: 1 }}>
            <PracticeSection person={p} compact />
          </View>
        </View>
      ))}
      {quiet.length > 0 && (
        <Text style={{ color: t.muted, paddingTop: 12, borderTopWidth: active.length ? 1 : 0, borderTopColor: t.grid }}>
          Nothing coming up or recorded yet for{' '}
          {quiet.map((p, i) => (
            <Text key={p.id}>
              {i === 0 ? '' : i === quiet.length - 1 ? ' and ' : ', '}
              <Text style={{ color: t.accent }} accessibilityRole="link" onPress={() => practice(p.id)}>
                {p.name}
              </Text>
            </Text>
          ))}
          .
        </Text>
      )}
    </Card>
  );
}

function Heading({ text, top }: { text: string; top?: boolean }) {
  const { t } = useTheme();
  return <Text style={{ fontWeight: '700', color: t.heading, marginTop: top ? 10 : 0 }}>{text}</Text>;
}

function NextSection({ next, goTo }: { next: NextEvent | null | undefined; goTo: (path: string) => void }) {
  const { t } = useTheme();
  if (next === undefined) return null;
  return (
    <>
      <Heading text="Next" />
      {next ? (
        <>
          <Pressable onPress={() => goTo(next.path)} accessibilityRole="link">
            <Text style={{ color: t.accent, fontWeight: '600' }}>{next.name}</Text>
          </Pressable>
          <Text style={{ color: t.text }}>
            {dayLabel(next.date)}, {timeLabel(next.start)}
            {zoneNote(next.timezone)}
            {next.place ? ` · ${next.place}` : ''}
          </Text>
        </>
      ) : (
        <Text style={{ color: t.muted }}>Nothing on the calendar.</Text>
      )}
    </>
  );
}

// Their latest practice and shooting trend. top puts space above it, below what comes before.
function PracticeSection({ person, top, compact }: { person: Summary; top?: boolean; compact?: boolean }) {
  const { t } = useTheme();
  return (
    <>
      <Heading text="Latest practice" top={top} />
      {person.latest === null ? (
        <Text style={{ color: t.muted }}>None recorded yet.</Text>
      ) : (
        <LatestPractice day={person.latest} shots={person.shots} drills={person.drills} />
      )}
      <ShootingTrend shots={person.shots} compact={compact} />
    </>
  );
}

function LatestPractice({ day, shots, drills }: { day: number; shots: Shots; drills: Drills }) {
  const { t } = useTheme();
  const onDay = <T extends { date: number }>(list: T[]) => list.filter((s) => startOfDay(s.date) === day);
  const shotsThen = onDay(shots);
  // Sets of each drill that day, in the order they were first done.
  const sets = new Map<string, number>();
  for (const s of onDay(drills).sort((a, b) => a.date - b.date)) sets.set(s.drill, (sets.get(s.drill) ?? 0) + s.sets);
  const drillText = [...sets].map(([id, n]) => `${DRILLS.find((d) => d.id === id)?.name ?? 'A drill'} × ${n}`).join(', ');
  const today = startOfDay(Date.now());
  const when =
    day === today
      ? 'Today'
      : day === today - DAY
        ? 'Yesterday'
        : new Date(day).toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' });

  return (
    <>
      <Text style={{ color: t.mutedStrong }}>{when}</Text>
      {shotsThen.length > 0 && <Text style={{ color: t.text }}>Shooting: {practiceLine(shotsThen)}</Text>}
      {!!drillText && <Text style={{ color: t.text }}>Drills: {drillText}</Text>}
    </>
  );
}

// Shooting percentage each week for the last few weeks, for each sport they shot in, with how the last two weeks
// compare to the two before. compact makes the chart smaller and leaves out its heading.
function ShootingTrend({ shots, compact }: { shots: Shots; compact?: boolean }) {
  const { t } = useTheme();
  const today = startOfDay(Date.now());
  // Week 0 is the oldest; the last one ends today.
  const weekOf = (date: number) => WEEKS - 1 - Math.floor((today - startOfDay(date)) / (7 * DAY));
  const recent = shots.filter((s) => s.attempts > 0 && weekOf(s.date) >= 0 && weekOf(s.date) < WEEKS);
  const sports = (Object.keys(SPORTS) as Sport[]).filter((sport) => recent.some((s) => s.sport === sport));
  if (!sports.length) return null;
  const barHeight = compact ? 24 : 48;

  return (
    <>
      {sports.map((sport) => {
        const mine = recent.filter((s) => s.sport === sport);
        const weeks = Array.from({ length: WEEKS }, (_, i) => {
          const these = mine.filter((s) => weekOf(s.date) === i);
          const made = these.reduce((sum, s) => sum + s.made, 0);
          const attempts = these.reduce((sum, s) => sum + s.attempts, 0);
          return attempts ? { made, attempts } : null;
        });
        const total = (list: typeof weeks) => {
          const made = list.reduce((sum, w) => sum + (w?.made ?? 0), 0);
          const attempts = list.reduce((sum, w) => sum + (w?.attempts ?? 0), 0);
          return attempts ? percent(made, attempts) : null;
        };
        const lately = total(weeks.slice(-2));
        const before = total(weeks.slice(-4, -2));
        const sportName = sports.length > 1 ? ` (${SPORTS[sport].name})` : '';
        const summary =
          lately === null
            ? 'No shots in the last two weeks.'
            : before === null || lately === before
              ? `${lately}% the last two weeks${before === null ? '' : ', the same as the two weeks before'}.`
              : `${lately}% the last two weeks, ${lately > before ? 'up' : 'down'} from ${before}% the two weeks before.`;
        const chart = (
          <View
            style={{ flexDirection: 'row', alignItems: 'flex-end', gap: compact ? 3 : 6, marginTop: compact ? 4 : 8 }}
            accessibilityLabel={weeks
              .map((w, i) => `${['This week', 'Last week'][WEEKS - 1 - i] ?? `${WEEKS - 1 - i} weeks ago`}: ${w ? `${percent(w.made, w.attempts)}%` : 'none'}`)
              .join(', ')}
          >
            {weeks.map((w, i) => (
              <View key={i} style={{ alignItems: 'center', width: compact ? 10 : 34, gap: 2 }}>
                <View
                  style={{
                    width: compact ? 8 : 20,
                    height: w ? Math.max(2, (percent(w.made, w.attempts) / 100) * barHeight) : 2,
                    backgroundColor: w ? t.accent : t.grid,
                    borderRadius: compact ? 2 : 3,
                  }}
                />
                {!compact && <Text style={{ fontSize: 11, color: t.muted }}>{w ? `${percent(w.made, w.attempts)}%` : '–'}</Text>}
              </View>
            ))}
          </View>
        );
        if (compact) {
          return (
            <View key={sport} style={{ flexDirection: 'row', alignItems: 'flex-end', gap: 10, marginTop: 6 }}>
              {chart}
              <Text style={{ color: t.text, flexShrink: 1 }}>
                Shooting{sportName}: {summary}
              </Text>
            </View>
          );
        }
        return (
          <View key={sport}>
            <Text style={{ fontWeight: '700', color: t.heading, marginTop: 10 }}>
              Shooting{sportName}, last {WEEKS} weeks
            </Text>
            <Text style={{ color: t.text }}>{summary}</Text>
            {chart}
          </View>
        );
      })}
    </>
  );
}
