// The parents and coaches website: the Expo app's web build shows this instead of the phone app.
import { useCallback, useEffect, useState } from 'react';
import { Pressable, ScrollView, Text, View, useColorScheme, useWindowDimensions } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { GestureHandlerRootView } from 'react-native-gesture-handler';

import { Logo } from '../components/Logo';
import { TabIcon, type Icon } from '../components/TabIcon';
import { DARK_THEME, LIGHT_THEME, ThemeContext, WEB_FONT, font, radius } from '../theme';
import { api, restoreSession, saveToken, whenSignedOut, type ApiUser } from './api';
import { HELP_PATH, helpTitle } from './HelpScreen';
import { type Section } from './HomeScreen';
import { APP_NAME, BRAND_NAME, LEGAL_PATHS } from './LegalScreen';
import { canMarket } from './MarketingScreen';
import { canMessage, onMessagesRead } from './MessagesScreen';
import { Page } from './Page';
import { GoToContext, routeFromPath, SECTION_PATHS, SECTION_TITLES } from './routes';
import { hasSchedule } from './ScheduleScreen';
import { TestAccountBar } from './TestAccounts';
import { Button } from './ui';

// The website's typeface, Inter, served with the website (public/fonts), for all its text. Until it
// loads, or if it can't, text shows in the system font.
if (typeof document !== 'undefined' && !document.getElementById('web-font')) {
  const style = document.createElement('style');
  style.id = 'web-font';
  style.textContent = `
    @font-face { font-family: 'Inter'; src: url('/fonts/inter.woff2') format('woff2'); font-weight: 100 900; font-display: swap; }
    body, body * { font-family: ${WEB_FONT} !important; }
    body { -webkit-font-smoothing: antialiased; -moz-osx-font-smoothing: grayscale; }
  `;
  document.head.appendChild(style);
}

// Narrower than this, the header shows icons instead of names.
const PHONE_WIDTH = 700;

// The address in the browser, with what comes after the path.
const currentAddress = () => window.location.pathname + window.location.search;

export default function Website() {
  const theme = useColorScheme() === 'dark' ? DARK_THEME : LIGHT_THEME;
  const { t } = theme;
  const [user, setUser] = useState<ApiUser | null>(null);
  const [ready, setReady] = useState(false);
  const [route, setRoute] = useState(() => routeFromPath(currentAddress()));
  const [unread, setUnread] = useState(0);
  const [unreadMessages, setUnreadMessages] = useState(0);
  // For EveryGameHQ staff: how many reports are waiting.
  const [waitingReports, setWaitingReports] = useState(0);
  // Reports and Accounts share the header's Staff link.
  const staffPage = route.page === 'reports' || route.page === 'staffAccounts';
  // The part of the site in the header that's open, if it's one of them.
  // Links to notification settings, the Contact Center, and the app icon open the Account page.
  const view =
    route.page === 'section'
      ? route.section === 'practice'
        ? 'teams'
        : route.section
      : route.page === 'notificationSettings' || route.page === 'contactCenter' || route.page === 'appIcon'
        ? 'account'
        : route.page === 'conversation' || route.page === 'teamChat' || route.page === 'newMessage'
          ? 'messages'
          : null;

  // Each page has its own address, so it can be linked to and the back button works.
  useEffect(() => {
    const onPop = () => setRoute(routeFromPath(currentAddress()));
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  const goTo = useCallback((path: string) => {
    window.history.pushState(null, '', path);
    setRoute(routeFromPath(currentAddress()));
    window.scrollTo?.(0, 0);
  }, []);

  const redirect = (path: string) => {
    window.history.replaceState(null, '', path);
    setRoute(routeFromPath(currentAddress()));
  };

  const show = (next: Section) => goTo(SECTION_PATHS[next]);

  // Schedule is only for coaches and people with their own calendar; anyone else goes Home.
  useEffect(() => {
    if (user && view === 'schedule' && !hasSchedule(user)) redirect('/');
  }, [user, view]);

  useEffect(() => {
    whenSignedOut(() => setUser(null));
    restoreSession().then((u) => {
      setUser(u);
      setReady(true);
    });
  }, []);

  // The count on the Notifications link, checked again as you move around the site.
  const onUnreadChanged = useCallback((count: number) => setUnread(count), []);
  useEffect(() => {
    if (!user) return;
    api.notifications().then((res) => setUnread(res.unread), () => {});
  }, [user?.id, route]);

  // The count of waiting reports on staff's Staff link, checked as they move around and every minute.
  useEffect(() => {
    if (!user?.staff) return setWaitingReports(0);
    const check = () => void api.staffWaiting().then((res) => setWaitingReports(res.waiting), () => {});
    check();
    const timer = setInterval(check, 60000);
    return () => clearInterval(timer);
  }, [user?.id, route]);

  // The count on the Messages link: checked as you move around, every half a minute, and when messages are read.
  useEffect(() => {
    if (!user || !canMessage(user)) return setUnreadMessages(0);
    const check = () => {
      if (document.visibilityState !== 'hidden') api.unreadMessages().then((res) => setUnreadMessages(res.unread), () => {});
    };
    check();
    const timer = setInterval(check, 30000);
    const stop = onMessagesRead(check);
    return () => {
      clearInterval(timer);
      stop();
    };
  }, [user?.id, route]);

  useEffect(() => {
    const title =
      route.page === 'legal'
        ? route.legal === 'privacy'
          ? 'Privacy Policy'
          : 'Terms of Service'
        : route.page === 'help'
          ? helpTitle(route.slug)
          : route.page === 'notificationSettings'
            ? 'Notification settings'
            : route.page === 'appIcon'
            ? 'App icon'
            : route.page === 'contactCenter'
            ? 'Contact Center'
            : route.page === 'marketing'
            ? 'Marketing'
            : route.page === 'reports'
            ? 'Reports'
            : route.page === 'staffAccounts'
            ? 'Accounts'
            : route.page === 'loginLink'
            ? 'Log in'
            : route.page === 'stopMessages'
            ? 'Stop messages'
            : view
            ? SECTION_TITLES[view]
            : null;
    document.title = title ? `${title} · ${APP_NAME}` : APP_NAME;
  }, [route]);

  const logOut = async () => {
    await api.logout().catch(() => {});
    await saveToken(null);
    setUser(null);
    goTo('/');
  };

  // On phones the header's links are icons, in a row of their own under the logo.
  const phone = useWindowDimensions().width < PHONE_WIDTH;
  const navIcon = (icon: Icon, label: string, selected: boolean, onPress: () => void, count = 0) => (
    <Pressable
      key={icon}
      onPress={onPress}
      accessibilityRole="link"
      accessibilityLabel={count ? `${label}, ${count} new` : label}
      accessibilityState={{ selected }}
      style={{ flex: 1, alignItems: 'center', paddingTop: 6, paddingBottom: 8, borderBottomWidth: 2, borderBottomColor: selected ? t.accent : 'transparent' }}
    >
      <TabIcon tab={icon} color={selected ? t.accent : t.mutedStrong} />
      {count > 0 && (
        <View
          style={{
            position: 'absolute',
            top: 0,
            left: '50%',
            marginLeft: 6,
            minWidth: 18,
            height: 18,
            borderRadius: radius.pill,
            paddingHorizontal: 4,
            backgroundColor: t.dangerSolid,
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          <Text style={{ color: '#fff', fontSize: font.tiny, fontWeight: '700' }}>{count > 99 ? '99+' : count}</Text>
        </View>
      )}
    </Pressable>
  );
  const showNav = !!user && route.page !== 'invite' && route.page !== 'loginLink';

  const navLink = (key: Section, label: string) => (
    <Pressable
      onPress={() => show(key)}
      accessibilityRole="link"
      accessibilityState={{ selected: view === key }}
      style={{
        paddingVertical: 6,
        borderBottomWidth: 2,
        borderBottomColor: view === key ? t.accent : 'transparent',
      }}
    >
      <Text style={{ color: view === key ? t.heading : t.mutedStrong, fontWeight: '600' }}>{label}</Text>
    </Pressable>
  );

  return (
    <ThemeContext.Provider value={theme}>
      <GestureHandlerRootView style={{ flex: 1 }}>
        <SafeAreaProvider>
          <View style={{ flex: 1, backgroundColor: t.background }}>
            {ready && <TestAccountBar user={user} onSignedIn={setUser} />}
            {phone ? (
              <View style={{ backgroundColor: t.surface, borderBottomWidth: 1, borderBottomColor: t.grid }}>
                <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 12, paddingTop: 10, paddingBottom: showNav ? 4 : 10 }}>
                  <Pressable onPress={() => show('home')} accessibilityRole="link" style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
                    <Logo height={34} />
                    <Text style={{ fontSize: font.lg, fontWeight: '800', color: t.heading }}>{APP_NAME}</Text>
                  </Pressable>
                  {showNav && (
                    <Text accessibilityRole="button" onPress={logOut} style={{ color: t.accent, fontWeight: '600', padding: 6 }}>
                      Log out
                    </Text>
                  )}
                </View>
                {showNav && user && (
                  <View style={{ flexDirection: 'row', paddingHorizontal: 4 }}>
                    {navIcon('home', 'Home', view === 'home', () => show('home'))}
                    {navIcon('teams', 'Teams', view === 'teams', () => show('teams'))}
                    {hasSchedule(user) && navIcon('schedule', 'Calendar', view === 'schedule', () => show('schedule'))}
                    {canMessage(user) && navIcon('messages', 'Messages', view === 'messages', () => show('messages'), unreadMessages)}
                    {navIcon('inbox', 'Notifications', view === 'notifications', () => show('notifications'), unread)}
                    {navIcon('account', 'Account', view === 'account', () => show('account'))}
                    {canMarket(user) && navIcon('marketing', 'Marketing', route.page === 'marketing', () => goTo('/marketing'))}
                    {user.staff && navIcon('staff', 'Staff', staffPage, () => goTo('/staff/reports'), waitingReports)}
                  </View>
                )}
              </View>
            ) : (
              <View
                style={{
                  flexDirection: 'row',
                  flexWrap: 'wrap',
                  gap: 8,
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  paddingHorizontal: 16,
                  paddingVertical: 12,
                  backgroundColor: t.surface,
                  borderBottomWidth: 1,
                  borderBottomColor: t.grid,
                }}
              >
                <Pressable
                  onPress={() => show('home')}
                  accessibilityRole="link"
                  style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}
                >
                  <Logo height={44} />
                  <Text style={{ fontSize: font.xl, fontWeight: '800', color: t.heading }}>{APP_NAME}</Text>
                </Pressable>
                {user && route.page !== 'invite' && route.page !== 'loginLink' && (
                  <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', columnGap: 16, rowGap: 8 }}>
                    {navLink('home', 'Home')}
                    {navLink('teams', 'Teams')}
                    {hasSchedule(user) && navLink('schedule', 'Calendar')}
                    {canMessage(user) && navLink('messages', unreadMessages ? `Messages (${unreadMessages})` : 'Messages')}
                    {navLink('notifications', unread ? `Notifications (${unread})` : 'Notifications')}
                    {navLink('account', 'Account')}
                    {canMarket(user) && (
                      <Pressable
                        onPress={() => goTo('/marketing')}
                        accessibilityRole="link"
                        accessibilityState={{ selected: route.page === 'marketing' }}
                        style={{
                          paddingVertical: 6,
                          borderBottomWidth: 2,
                          borderBottomColor: route.page === 'marketing' ? t.accent : 'transparent',
                        }}
                      >
                        <Text style={{ color: route.page === 'marketing' ? t.heading : t.mutedStrong, fontWeight: '600' }}>Marketing</Text>
                      </Pressable>
                    )}
                    {user.staff && (
                      <Pressable
                        onPress={() => goTo('/staff/reports')}
                        accessibilityRole="link"
                        accessibilityState={{ selected: staffPage }}
                        style={{ paddingVertical: 6, borderBottomWidth: 2, borderBottomColor: staffPage ? t.accent : 'transparent' }}
                      >
                        <Text style={{ color: staffPage ? t.heading : t.mutedStrong, fontWeight: '600' }}>
                          {waitingReports ? `Staff (${waitingReports})` : 'Staff'}
                        </Text>
                      </Pressable>
                    )}
                    <Button label="Log out" kind="secondary" onPress={logOut} />
                  </View>
                )}
              </View>
            )}
            <ScrollView contentContainerStyle={{ padding: 16, paddingVertical: 24, maxWidth: 1120, width: '100%', alignSelf: 'center' }}>
              <GoToContext.Provider value={goTo}>
                <Page
                  route={route}
                  user={user}
                  ready={ready}
                  setUser={setUser}
                  goTo={goTo}
                  redirect={redirect}
                  unread={unread}
                  onUnreadChanged={onUnreadChanged}
                  onLogOut={logOut}
                />
              </GoToContext.Provider>
              <View
                style={{
                  flexDirection: 'row',
                  flexWrap: 'wrap',
                  justifyContent: 'center',
                  gap: 16,
                  marginTop: 48,
                  paddingTop: 16,
                  borderTopWidth: 1,
                  borderTopColor: t.grid,
                }}
              >
                <Text style={{ color: t.muted }}>© 2026 {BRAND_NAME}</Text>
                <Pressable onPress={() => goTo(HELP_PATH)} accessibilityRole="link">
                  <Text style={{ color: t.accent }}>Help</Text>
                </Pressable>
                <Pressable onPress={() => goTo(LEGAL_PATHS.privacy)} accessibilityRole="link">
                  <Text style={{ color: t.accent }}>Privacy Policy</Text>
                </Pressable>
                <Pressable onPress={() => goTo(LEGAL_PATHS.terms)} accessibilityRole="link">
                  <Text style={{ color: t.accent }}>Terms of Service</Text>
                </Pressable>
              </View>
            </ScrollView>
          </View>
        </SafeAreaProvider>
      </GestureHandlerRootView>
    </ThemeContext.Provider>
  );
}
