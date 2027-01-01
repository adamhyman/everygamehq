// The Home page: a welcome, requests waiting for your answer and what else is new, a card for you if you play and for
// each of your children, a coach's day, your next week, and a way into each part of the site.
import { Pressable, Text, View } from 'react-native';

import { font, radius, useTheme } from '../theme';
import { hasRole, type ApiUser } from './api';
import { canMessage } from './MessagesScreen';
import { CoachingDay } from './CoachingDay';
import { EventList } from './EventList';
import { canMarket } from './MarketingScreen';
import { NeedsYou } from './NotificationsScreen';
import { PlayerCards } from './PlayerCards';
import { hasSchedule } from './ScheduleScreen';
import { Button, Card } from './ui';

export type Section = 'home' | 'teams' | 'practice' | 'photos' | 'schedule' | 'messages' | 'notifications' | 'account';

// What each part of the site is for, as shown on Home.
function sectionsFor(user: ApiUser): { key: Section; label: string; about: string }[] {
  const coach = hasRole(user, 'coach');
  return [
    {
      key: 'teams',
      label: 'Teams',
      about: [
        user.organizationsRun?.length ? 'The organizations and leagues you run.' : user.leaguesRun?.length && 'The leagues you run.',
        coach ? 'The teams you coach or play on, with their rosters.' : 'Your teams and your children\'s, with their coaches and rosters.',
        'Record shooting practice, see how it changes over time, and see game stats.',
      ]
        .filter(Boolean)
        .join(' '),
    },
    ...(hasSchedule(user)
      ? [
          {
            key: 'schedule' as const,
            label: 'Calendar',
            about: coach
              ? 'Your hours, days off, locations, and events.'
              : 'Your team practices and games, and the events you signed up for.',
          },
        ]
      : []),
    ...(canMessage(user)
      ? [{ key: 'messages' as const, label: 'Messages', about: 'Conversations with coaches and families, and your team chats.' }]
      : []),
    { key: 'notifications', label: 'Notifications', about: 'Requests to answer and news about what you asked.' },
    {
      key: 'account',
      label: 'Account',
      about:
        hasRole(user, 'parent')
          ? 'Settings for you and your children: profiles, login, notifications, calendar links, and family.'
          : 'Your profile, login, notifications, calendar link, and family.',
    },
  ];
}

export function HomeScreen({
  user,
  unread,
  onUnreadChanged,
  open,
  goTo,
}: {
  user: ApiUser;
  unread: number;
  onUnreadChanged: (count: number) => void;
  open: (section: Section) => void;
  goTo: (path: string) => void;
}) {
  const { t } = useTheme();
  return (
    <View style={{ maxWidth: 860, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Text style={{ fontSize: font.xxl, fontWeight: '800', color: t.heading }}>
        {user.firstName ? `Hi, ${user.firstName}` : 'Welcome'}
      </Text>
      {user.staff && (
        <Card title="Staff">
          <Text style={{ color: t.mutedStrong, marginBottom: 12 }}>
            Reported photos, videos, and messages waiting for EveryGameHQ staff, and any account, with everything about it.
          </Text>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
            <Button label="Open Reports" onPress={() => goTo('/staff/reports')} />
            <Button label="Find an account" kind="secondary" onPress={() => goTo('/staff/accounts')} />
          </View>
        </Card>
      )}
      <NeedsYou user={user} unread={unread} onUnreadChanged={onUnreadChanged} seeAll={() => open('notifications')} />
      <PlayerCards user={user} goTo={goTo} />
      {hasRole(user, 'coach') && <CoachingDay goTo={goTo} />}
      {canMarket(user) && (
        <Card title="Marketing">
          <Text style={{ color: t.mutedStrong, marginBottom: 12 }}>
            Invite the families of players you've coached in the last year to your events, or send them news, chosen by
            age and by the events they came to, with their names filled in.
          </Text>
          <View style={{ flexDirection: 'row' }}>
            <Button label="Write a message" onPress={() => goTo('/marketing')} />
          </View>
        </Card>
      )}
      {hasSchedule(user) && (
        <Card title="Coming up">
          <EventList coach={hasRole(user, 'coach')} days={7} goTo={goTo} />
          <View style={{ flexDirection: 'row', marginTop: 12 }}>
            <Button label="See your calendar" kind="secondary" onPress={() => open('schedule')} />
          </View>
        </Card>
      )}
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 16 }}>
        {sectionsFor(user).map((s) => (
          <Pressable
            key={s.key}
            onPress={() => open(s.key)}
            accessibilityRole="link"
            style={({ hovered }: { hovered?: boolean; pressed: boolean }) => ({
              flexGrow: 1,
              flexBasis: 240,
              backgroundColor: t.surface,
              borderRadius: radius.lg,
              padding: 20,
              borderWidth: 1,
              borderColor: hovered ? t.accent : t.grid,
              gap: 6,
            })}
          >
            <Text style={{ fontSize: font.lg, fontWeight: '700', color: t.heading }}>{s.label}</Text>
            <Text style={{ color: t.mutedStrong }}>{s.about}</Text>
          </Pressable>
        ))}
      </View>
    </View>
  );
}
