// The Home page: a welcome, what's waiting on your Notifications page, and a way into each part of the site.
import { Pressable, Text, View } from 'react-native';

import { useTheme } from '../theme';
import { hasRole, type ApiUser } from './api';
import { hasSchedule } from './ScheduleScreen';
import { Button, Card } from './ui';

export type Section = 'home' | 'players' | 'teams' | 'practice' | 'photos' | 'schedule' | 'leagues' | 'notifications' | 'account';

// What each part of the site is for, as shown on Home.
function sectionsFor(user: ApiUser): { key: Section; label: string; about: string }[] {
  const coach = hasRole(user, 'coach');
  return [
    {
      key: 'players',
      label: 'Players',
      about: coach || hasRole(user, 'parent') ? 'Stats and heat maps for your players, and adding new ones.' : 'Your stats and heat maps.',
    },
    { key: 'teams', label: 'Teams', about: coach ? 'The teams you coach or play on, with their rosters.' : 'Your teams and your children\'s, with their coaches and rosters.' },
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
    ...(user.leaguesRun?.length
      ? [{ key: 'leagues' as const, label: 'Leagues', about: 'Seasons and divisions for the leagues you run.' }]
      : []),
    { key: 'notifications', label: 'Notifications', about: 'Requests to answer and news about what you asked.' },
    { key: 'account', label: 'My account', about: 'Your profile, username, and family.' },
  ];
}

export function HomeScreen({ user, unread, open }: { user: ApiUser; unread: number; open: (section: Section) => void }) {
  const { t } = useTheme();
  return (
    <View style={{ maxWidth: 860, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Text style={{ fontSize: 26, fontWeight: '800', color: t.heading }}>
        {user.firstName ? `Hi, ${user.firstName}` : 'Welcome'}
      </Text>
      {unread > 0 && (
        <Card>
          <View style={{ gap: 12 }}>
            <Text style={{ color: t.text, fontSize: 16 }}>
              You have {unread} {unread === 1 ? 'notification' : 'notifications'} waiting.
            </Text>
            <Button label="See notifications" onPress={() => open('notifications')} />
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
