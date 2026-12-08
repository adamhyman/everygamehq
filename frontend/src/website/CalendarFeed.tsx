// Adding someone's EveryGameHQ calendar to Google, Apple, or Outlook Calendar, with a secret link those apps check
// for changes. On the Calendar page for your own, and on a child's page for their parents.
import { useEffect, useState } from 'react';
import { ActivityIndicator, Linking, Text, View } from 'react-native';

import { useTheme } from '../theme';
import { api, ApiError, type ApiUser, type CalendarFeed } from './api';
import { Button, Card, confirm, copy, Message } from './ui';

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

// The links and buttons. child is one of your children, for their calendar; left off for your own.
export function CalendarFeedLinks({ child }: { child?: ApiUser }) {
  const { t } = useTheme();
  const [feed, setFeed] = useState<CalendarFeed | null>(null);
  const [note, setNote] = useState<{ text: string; kind: 'error' | 'success' } | null>(null);
  const [busy, setBusy] = useState(false);
  const whose = child ? `${child.firstName || 'their'}'s` : 'your';

  useEffect(() => {
    api.calendarFeed(child?.id).then(setFeed, (e) => setNote({ text: errorText(e), kind: 'error' }));
  }, [child?.id]);

  const replace = async () => {
    const ok = await confirm(
      `Get a new link for ${whose} calendar? The old link stops working, so calendars using it stop updating until you add the new one.`,
      'Get a new link',
    );
    if (!ok) return;
    setBusy(true);
    setNote(null);
    try {
      setFeed(await api.newCalendarFeed(child?.id));
      setNote({ text: 'New link made. Add it to your calendar app again.', kind: 'success' });
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(false);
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
      <Text selectable style={{ color: t.text, backgroundColor: t.background, padding: 10, borderRadius: 8, marginBottom: 10 }}>
        {feed.url}
      </Text>
      <Text style={body}>
        {feed.lastFetched ? `A calendar app last checked it ${ago(feed.lastFetched)}.` : 'No calendar app has used this link yet.'} Anyone
        with the link can see {whose} schedule, so only share it with family.
      </Text>
      <View style={{ flexDirection: 'row' }}>
        <Button label="Get a new link" kind="secondary" onPress={replace} busy={busy} />
      </View>
    </View>
  );
}

export function CalendarFeedCard() {
  return (
    <Card title="Add to your calendar app">
      <CalendarFeedLinks />
    </Card>
  );
}
