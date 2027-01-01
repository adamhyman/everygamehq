// The Home page: a welcome with today's date; then requests waiting for your answer and what else is new, a coach's
// day, your next week, and a card for you if you play and for each of your children; and beside them on wide screens
// (below them on narrow ones) shortcuts to each part of the site and the tools for coaches and staff.
import { Pressable, Text, View, useWindowDimensions } from 'react-native';

import { TabIcon, type Icon } from '../components/TabIcon';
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

// Each part of the site, in a word or two, for Home's shortcuts.
function sectionsFor(user: ApiUser): { key: Section; label: string; about: string; icon: Icon }[] {
  const coach = hasRole(user, 'coach');
  const runs = !!(user.organizationsRun?.length || user.leaguesRun?.length);
  return [
    {
      key: 'teams',
      label: 'Teams',
      about: runs ? 'Your teams, leagues, and practice' : coach ? 'Your teams, rosters, and practice' : 'Rosters, coaches, practice, and stats',
      icon: 'teams',
    },
    ...(hasSchedule(user)
      ? [
          {
            key: 'schedule' as const,
            label: 'Calendar',
            about: coach ? 'Your hours, locations, and events' : 'Practices, games, and sign-ups',
            icon: 'schedule' as const,
          },
        ]
      : []),
    ...(canMessage(user)
      ? [{ key: 'messages' as const, label: 'Messages', about: 'Coaches, families, and team chats', icon: 'messages' as const }]
      : []),
    { key: 'notifications', label: 'Notifications', about: 'Requests and news', icon: 'inbox' },
    {
      key: 'account',
      label: 'Account',
      about: hasRole(user, 'parent') ? 'Settings for you and your children' : 'Profile, login, and settings',
      icon: 'account',
    },
  ];
}

// Wide enough for Home's second column.
const TWO_COLUMNS = 960;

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
  const wide = useWindowDimensions().width >= TWO_COLUMNS;
  const today = new Date().toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' });

  // What's happening: what needs an answer, the coach's day, the week ahead, and each player.
  const main = (
    <>
      <NeedsYou user={user} unread={unread} onUnreadChanged={onUnreadChanged} seeAll={() => open('notifications')} />
      {hasRole(user, 'coach') && <CoachingDay goTo={goTo} />}
      {hasSchedule(user) && (
        <Card title="Coming up" action={{ label: 'See your calendar', onPress: () => open('schedule') }}>
          <EventList coach={hasRole(user, 'coach')} days={7} goTo={goTo} />
        </Card>
      )}
      <PlayerCards user={user} goTo={goTo} />
    </>
  );

  // Ways into the rest of the site, and the tools for coaches and staff.
  const side = (
    <>
      <Card title="Shortcuts">
        <View style={{ marginHorizontal: -8 }}>
          {sectionsFor(user).map((s) => (
            <Pressable
              key={s.key}
              onPress={() => open(s.key)}
              accessibilityRole="link"
              accessibilityLabel={s.label}
              style={({ hovered }: { hovered?: boolean; pressed: boolean }) => ({
                flexDirection: 'row',
                alignItems: 'center',
                gap: 12,
                paddingVertical: 8,
                paddingHorizontal: 8,
                borderRadius: radius.md,
                backgroundColor: hovered ? t.chip : 'transparent',
              })}
            >
              <View style={{ width: 36, height: 36, borderRadius: radius.md, backgroundColor: t.chip, alignItems: 'center', justifyContent: 'center' }}>
                <TabIcon tab={s.icon} color={t.accent} />
              </View>
              <View style={{ flex: 1 }}>
                <Text style={{ fontSize: font.md, fontWeight: '600', color: t.heading }}>{s.label}</Text>
                <Text style={{ fontSize: font.sm, color: t.muted }} numberOfLines={1}>
                  {s.about}
                </Text>
              </View>
              {s.key === 'notifications' && unread > 0 && (
                <View style={{ minWidth: 22, height: 22, borderRadius: radius.pill, paddingHorizontal: 6, backgroundColor: t.dangerSolid, alignItems: 'center', justifyContent: 'center' }}>
                  <Text style={{ color: '#fff', fontSize: font.xs, fontWeight: '700' }}>{unread > 99 ? '99+' : unread}</Text>
                </View>
              )}
            </Pressable>
          ))}
        </View>
      </Card>
      {canMarket(user) && (
        <Card title="Marketing">
          <Text style={{ color: t.mutedStrong, marginBottom: 12 }}>
            Invite the families of players you've coached in the last year to your events, or send them news.
          </Text>
          <Button label="Write a message" onPress={() => goTo('/marketing')} />
        </Card>
      )}
      {user.staff && (
        <Card title="Staff">
          <Text style={{ color: t.mutedStrong, marginBottom: 12 }}>
            Reported photos, videos, and messages, and any account, with everything about it.
          </Text>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
            <Button label="Open Reports" onPress={() => goTo('/staff/reports')} />
            <Button label="Find an account" kind="secondary" onPress={() => goTo('/staff/accounts')} />
          </View>
        </Card>
      )}
    </>
  );

  return (
    <View style={{ maxWidth: 1120, width: '100%', alignSelf: 'center', gap: 20 }}>
      <View style={{ gap: 2 }}>
        <Text style={{ fontSize: font.xxl, fontWeight: '800', color: t.heading }}>
          {user.firstName ? `Hi, ${user.firstName}` : 'Welcome'}
        </Text>
        <Text style={{ fontSize: font.md, color: t.muted }}>{today}</Text>
      </View>
      {wide ? (
        <View style={{ flexDirection: 'row', gap: 20, alignItems: 'flex-start' }}>
          <View style={{ flex: 1, minWidth: 0, gap: 16 }}>{main}</View>
          <View style={{ width: 360, gap: 16 }}>{side}</View>
        </View>
      ) : (
        <View style={{ gap: 16 }}>
          {main}
          {side}
        </View>
      )}
    </View>
  );
}
