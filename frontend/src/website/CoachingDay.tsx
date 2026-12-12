// A coach's day on Home: who's signed up for the events they run, and who's coming to their teams' practices and
// games, with the players who haven't answered yet. On a day with nothing, the next day within a week that has something.
import { useEffect, useState } from 'react';
import { Pressable, Text, View } from 'react-native';

import { useTheme } from '../theme';
import { api, eventPath, fullName, spotsLabel, teamEventName, teamEventPath, type CoachingDay as Day, type RsvpAnswer } from './api';
import { addDays, longDate, timeLabel, todayIso } from './CoachScheduleScreen';
import { zoneNote } from './timezones';
import { Card } from './ui';

// "Today", "Tomorrow", or the date.
function dayTitle(date: string) {
  const today = todayIso();
  if (date === today) return 'Today';
  if (date === addDays(today, 1)) return 'Tomorrow';
  return longDate(date);
}

const ANSWER_LABELS: { key: RsvpAnswer | 'none'; label: string }[] = [
  { key: 'going', label: 'going' },
  { key: 'maybe', label: 'maybe' },
  { key: 'not_going', label: "can't go" },
  { key: 'none', label: 'no answer' },
];

/** Shows nothing until it loads, or when the coach has nothing coming up in the next week. */
export function CoachingDay({ goTo }: { goTo: (path: string) => void }) {
  const { t } = useTheme();
  const [day, setDay] = useState<Day | null>(null);

  useEffect(() => {
    api.coachingDay().then(setDay, () => {});
  }, []);

  if (!day?.date) return null;

  const title = (text: string, path: string) => (
    <Pressable onPress={() => goTo(path)} accessibilityRole="link">
      <Text style={{ fontSize: 16, fontWeight: '700', color: t.accent }}>{text}</Text>
    </Pressable>
  );
  const names = (people: { firstName: string; lastName: string }[]) => people.map(fullName).join(', ');

  const rows = [
    ...day.events.map((e) => ({
      key: `event-${e.id}`,
      start: e.start,
      node: (
        <>
          {title(e.title, eventPath(e))}
          <Text style={{ color: t.text }}>
            {timeLabel(e.start)} to {timeLabel(e.end)}
            {zoneNote(e.timezone)} · {e.locationName}
          </Text>
          <Text style={{ color: t.mutedStrong }}>
            {e.taken} signed up · {spotsLabel(e)}
            {e.cancellations?.length ? ` · ${e.cancellations.length} canceled` : ''}
          </Text>
          {!!e.signups?.length && <Text style={{ color: t.text }}>{e.signups.map((s) => s.name).join(', ')}</Text>}
        </>
      ),
    })),
    ...day.teamEvents.map((e) => {
      const answered = (key: RsvpAnswer | null) => e.answers.filter((a) => a.answer === key).map((a) => a.player);
      const waiting = answered(null);
      const maybe = answered('maybe');
      const notGoing = answered('not_going');
      const from = e.arrive !== null && e.arrive < e.start ? e.arrive : e.start;
      return {
        key: `team-${e.id}`,
        start: from,
        node: (
          <>
            {title(`${e.team.name}: ${teamEventName(e)}`, teamEventPath(e.id))}
            <Text style={{ color: t.text }}>
              {from < e.start ? `Arrive by ${timeLabel(from)}, starts ${timeLabel(e.start)}` : timeLabel(e.start)}
              {zoneNote(e.timezone)}
              {e.locationName ? ` · ${e.locationName}` : ''}
            </Text>
            <Text style={{ color: t.mutedStrong }}>
              {ANSWER_LABELS.filter((a) => e.counts[a.key] > 0)
                .map((a) => `${e.counts[a.key]} ${a.label}`)
                .join(' · ') || 'No players on the team yet'}
            </Text>
            {waiting.length > 0 && (
              <Text style={{ color: '#c92a2a' }}>
                <Text style={{ fontWeight: '700' }}>No answer yet:</Text> {names(waiting)}
              </Text>
            )}
            {notGoing.length > 0 && (
              <Text style={{ color: t.text }}>
                <Text style={{ fontWeight: '700' }}>Can't go:</Text> {names(notGoing)}
              </Text>
            )}
            {maybe.length > 0 && (
              <Text style={{ color: t.text }}>
                <Text style={{ fontWeight: '700' }}>Maybe:</Text> {names(maybe)}
              </Text>
            )}
          </>
        ),
      };
    }),
  ].sort((a, b) => a.start - b.start);

  return (
    <Card title={dayTitle(day.date)}>
      {day.date !== todayIso() && <Text style={{ color: t.muted, marginBottom: 4 }}>Nothing today.</Text>}
      {rows.map((r, i) => (
        <View key={r.key} style={{ paddingVertical: 12, borderTopWidth: i ? 1 : 0, borderTopColor: t.grid, gap: 2 }}>
          {r.node}
        </View>
      ))}
    </Card>
  );
}
