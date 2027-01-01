// Adding someone's EveryGameHQ calendar to Google, Apple, or Outlook Calendar, with a secret link those apps check
// for changes. On the Calendar page for your own, and on a child's page for their parents.
import { useEffect, useState } from 'react';
import { ActivityIndicator, Linking, Text, View } from 'react-native';

import { SPORTS, type Sport } from '../sports';
import { radius, useTheme } from '../theme';
import { activeSports, api, ApiError, WEB_URL, type ApiUser, type CalendarFeed, type CalendarFeedApp } from './api';
import { Button, Card, Choice, confirm, copy, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

// webcal: opens Apple Calendar or Outlook, which subscribe to it.
const webcal = (url: string) => url.replace(/^https?:/, 'webcal:');
// Google adds a calendar from a link this way.
const googleUrl = (url: string) => `https://calendar.google.com/calendar/render?cid=${encodeURIComponent(webcal(url))}`;

// Like "3 hours ago".
function ago(time: number) {
  const minutes = Math.max(0, Math.round((Date.now() - time) / 60_000));
  if (minutes < 2) return 'just now';
  if (minutes < 60) return `${minutes} minutes ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 48) return `${hours} hour${hours === 1 ? '' : 's'} ago`;
  return `${Math.round(hours / 24)} days ago`;
}

const APP_NAMES: Record<CalendarFeedApp, string> = {
  google: 'Google Calendar',
  apple: 'Apple Calendar',
  outlook: 'Outlook',
  other: 'Another calendar app',
};

// When each calendar app last checked the link, like "Google Calendar last checked it 3 hours ago."
function lastChecked(feed: CalendarFeed) {
  if (feed.apps.length) return feed.apps.map((a) => `${APP_NAMES[a.app]} last checked it ${ago(a.lastFetched)}.`).join(' ');
  // Checked before each app was kept track of, or not in the last 30 days.
  if (feed.lastFetched) return `A calendar app last checked it ${ago(feed.lastFetched)}.`;
  return 'No calendar app has used this link yet.';
}

// Asks whether to put the sport's emoji before titles, naming the sports the person plays or coaches.
function emojiQuestion(sports: Sport[]) {
  if (sports.length === 1) return `Put ${SPORTS[sports[0]].emoji} before the title of each ${SPORTS[sports[0]].name.toLowerCase()} event?`;
  return `Put the sport's emoji (${sports.map((s) => SPORTS[s].emoji).join(', ')}) before the title of each event?`;
}

// The links and buttons. person is whose calendar it is: yours, or child, one of your children.
export function CalendarFeedLinks({ person, child }: { person: ApiUser; child?: boolean }) {
  const { t } = useTheme();
  const [feed, setFeed] = useState<CalendarFeed | null>(null);
  const [note, setNote] = useState<{ text: string; kind: 'error' | 'success' } | null>(null);
  const [busy, setBusy] = useState(false);
  const childId = child ? person.id : undefined;
  const whose = child ? `${person.firstName || 'their'}'s` : 'your';

  useEffect(() => {
    api.calendarFeed(childId).then(setFeed, (e) => setNote({ text: errorText(e), kind: 'error' }));
  }, [childId]);

  const replace = async () => {
    const ok = await confirm(
      `Get a new link for ${whose} calendar? The old link stops working, so calendars using it stop updating until you add the new one.`,
      'Get a new link',
    );
    if (!ok) return;
    setBusy(true);
    setNote(null);
    try {
      setFeed(await api.newCalendarFeed(childId));
      setNote({ text: 'New link made. Add it to your calendar app again.', kind: 'success' });
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(false);
    }
  };

  const setEmoji = async (on: boolean) => {
    setNote(null);
    try {
      setFeed(await api.setCalendarFeedEmoji(on, childId));
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    }
  };

  const body = { color: t.mutedStrong, marginBottom: 10, lineHeight: 20 };
  if (!feed) return note ? <Message text={note.text} kind={note.kind} /> : <ActivityIndicator />;
  return (
    <View>
      {note && <Message text={note.text} kind={note.kind} />}
      <Text style={body}>
        See {whose} practices, games, and events in Google, Apple, or Outlook Calendar. Changes show up there on their own: Apple and
        Outlook check about every hour, and Google can take up to a day, so last-minute changes still come as notifications here.
      </Text>
      <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 6 }}>{emojiQuestion(activeSports(person))}</Text>
      <Choice
        options={[
          { key: 'yes', label: 'Yes' },
          { key: 'no', label: 'No' },
        ]}
        value={feed.sportEmoji ? 'yes' : 'no'}
        onChange={(answer) => setEmoji(answer === 'yes')}
      />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 10 }}>
        <Button label="Apple or Outlook Calendar" onPress={() => Linking.openURL(webcal(feed.url))} />
        <Button label="Google Calendar" onPress={() => Linking.openURL(googleUrl(feed.url))} />
        <Button
          label="Copy link"
          kind="secondary"
          onPress={() =>
            copy(feed.url).then((ok) =>
              setNote(ok ? { text: 'Copied.', kind: 'success' } : { text: "Couldn't copy. Select the link and copy it instead.", kind: 'error' }),
            )
          }
        />
      </View>
      <Text style={body}>
        On an Android phone?{' '}
        <Text accessibilityRole="link" style={{ color: t.accent }} onPress={() => Linking.openURL(`${WEB_URL}/help/calendar-app#android-phones`)}>
          Here's how to add it
        </Text>
        .
      </Text>
      <Text selectable style={{ color: t.text, backgroundColor: t.background, padding: 10, borderRadius: radius.md, marginBottom: 10 }}>
        {feed.url}
      </Text>
      <Text style={body}>
        {lastChecked(feed)} Anyone
        with the link can see {whose} schedule, so only share it with family.
      </Text>
      <View style={{ flexDirection: 'row' }}>
        <Button label="Get a new link" kind="secondary" onPress={replace} busy={busy} />
      </View>
    </View>
  );
}

export function CalendarFeedCard({ user }: { user: ApiUser }) {
  return (
    <Card title="Add to your calendar app">
      <CalendarFeedLinks person={user} />
    </Card>
  );
}
