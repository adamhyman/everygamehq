// The Home page: a welcome, requests waiting for your answer and what else is new, a card for you if you play and for
// each of your children, a coach's day, your next week, and a way into each part of the site.
import { Pressable, Text, View } from 'react-native';

import { useTheme } from '../theme';
import { hasRole, type ApiUser } from './api';
import { CoachingDay } from './CoachingDay';
import { EventList } from './EventList';
import { NeedsYou } from './NotificationsScreen';
import { PlayerCards } from './PlayerCards';
import { hasSchedule } from './ScheduleScreen';
import { Button, Card } from './ui';

export type Section = 'home' | 'teams' | 'practice' | 'photos' | 'schedule' | 'notifications' | 'account';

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
      ]
        .filter(Boolean)
        .join(' '),
    },
    { key: 'practice', label: 'Practice', about: 'Record shooting practice and see how it changes over time.' },
    { key: 'photos', label: 'Photos', about: 'Upload photos and videos, and tag the people in them.' },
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
    { key: 'notifications', label: 'Notifications', about: 'Requests to answer and news about what you asked.' },
    {
      key: 'account',
      label: 'Account',
      about:
        coach || hasRole(user, 'parent')
          ? 'Your profile and family, and your players: adding them, and their stats and heat maps.'
          : 'Your profile, family, and friends, and your stats and heat maps.',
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
      <Text style={{ fontSize: 26, fontWeight: '800', color: t.heading }}>
        {user.firstName ? `Hi, ${user.firstName}` : 'Welcome'}
      </Text>
      <NeedsYou user={user} unread={unread} onUnreadChanged={onUnreadChanged} seeAll={() => open('notifications')} />
      <PlayerCards user={user} goTo={goTo} />
      {hasRole(user, 'coach') && <CoachingDay goTo={goTo} />}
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
              borderRadius: 12,
              padding: 20,
              borderWidth: 1,
              borderColor: hovered ? t.accent : t.grid,
              gap: 6,
            })}
          >
            <Text style={{ fontSize: 18, fontWeight: '700', color: t.heading }}>{s.label}</Text>
            <Text style={{ color: t.mutedStrong }}>{s.about}</Text>
          </Pressable>
        ))}
      </View>
    </View>
  );
}
