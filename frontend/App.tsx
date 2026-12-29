// EveryGameHQ on phones: the website's pages, with tabs for its main parts and NBA Live. Teams has Practice in it, and
// Inbox has Messages and Notifications. Pages opened from links,
// like a team or an event, go on top of the tab, and Back returns to the one before.
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { BackHandler, Linking, Pressable, ScrollView, Text, View, useColorScheme } from 'react-native';
import { SafeAreaProvider, SafeAreaView } from 'react-native-safe-area-context';
import { StatusBar } from 'expo-status-bar';
import { GestureHandlerRootView } from 'react-native-gesture-handler';

import { onPush, pushThatOpenedApp, registerForPush } from './src/push';
import { DARK_THEME, LIGHT_THEME, ThemeContext } from './src/theme';
import { Logo } from './src/components/Logo';
import { type Tab, TabIcon } from './src/components/TabIcon';
import { NbaLiveScreen } from './src/screens/NbaLiveScreen';
import { api, ApiError, fullName, restoreSession, saveToken, whenSignedOut, type ApiUser } from './src/website/api';
import { HELP_PATH } from './src/website/HelpScreen';
import { APP_NAME, LEGAL_PATHS } from './src/website/LegalScreen';
import { Page } from './src/website/Page';
import type { Section } from './src/website/HomeScreen';
import { canMessage, onMessagesRead } from './src/website/MessagesScreen';
import { GoToContext, routeFromPath, type Route } from './src/website/routes';
import { hasSchedule } from './src/website/ScheduleScreen';
import { TestAccountBar } from './src/website/TestAccounts';
import { Button, Message } from './src/website/ui';

const TABS: { key: Tab; label: string }[] = [
  { key: 'home', label: 'Home' },
  { key: 'teams', label: 'Teams' },
  { key: 'schedule', label: 'Calendar' },
  { key: 'inbox', label: 'Inbox' },
  { key: 'nbaLive', label: 'NBA Live' },
  { key: 'account', label: 'Account' },
];

// The tab each part of the site is in, if it's in one.
const TAB_OF: Partial<Record<Section, Tab>> = {
  home: 'home',
  teams: 'teams',
  practice: 'teams',
  schedule: 'schedule',
  messages: 'inbox',
  notifications: 'inbox',
  account: 'account',
};

// What each tab opens on.
const tabRoute = (tab: Tab): Route => ({ page: 'section', section: tab === 'inbox' ? 'messages' : tab === 'nbaLive' ? 'home' : tab });

// A page opened on top of the tab. The id tells apart two openings of the same page.
type Opened = { id: number; route: Route };
let nextId = 1;

// A parent's login link opens the app at .../login?token=..., like everygamehq://login?token=abc, or in Expo Go
// exp://192.168.1.20:8081/--/login?token=abc.
function loginTokenFrom(url: string | null | undefined) {
  const m = url?.match(/\/login\/?\?(?:[^#]*&)?token=([^&#]+)/);
  return m ? decodeURIComponent(m[1]) : null;
}

// The website address a link to the app is for: everygamehq://team/5, exp://192.168.1.20:8081/--/team/5, or
// https://www.everygamehq.com/team/5 are all /team/5.
function pathFrom(url: string) {
  const expo = url.indexOf('/--/');
  if (expo >= 0) return url.slice(expo + 3);
  const web = url.match(/^https?:\/\/[^/?#]+(.*)$/i);
  if (web) return web[1] || '/';
  const app = url.match(/^[a-z][a-z0-9+.-]*:\/\/(.*)$/i);
  return app ? `/${app[1]}` : null;
}

export default function App() {
  const theme = useColorScheme() === 'dark' ? DARK_THEME : LIGHT_THEME;
  const { t } = theme;
  const [user, setUser] = useState<ApiUser | null>(null);
  const [ready, setReady] = useState(false);
  const [tab, setTab] = useState<Tab>('home');
  // The page the tab shows, like Practice in Teams, or Notifications in Inbox.
  const [tabPage, setTabPage] = useState<Route>(tabRoute('home'));
  const [stack, setStack] = useState<Opened[]>([]);
  const [unread, setUnread] = useState(0);
  const [unreadMessages, setUnreadMessages] = useState(0);
  // How using a login link went, until you move on.
  const [linkNote, setLinkNote] = useState<{ text: string; kind: 'success' | 'error' } | null>(null);

  const goTo = useCallback((path: string) => {
    const route = routeFromPath(path);
    setLinkNote(null);
    const inTab = route.page === 'section' ? TAB_OF[route.section] : undefined;
    if (inTab) {
      setTab(inTab);
      setTabPage(route);
      setStack([]);
    } else {
      setStack((prev) => [...prev, { id: nextId++, route }]);
    }
  }, []);

  const redirect = (path: string) => {
    setStack((prev) => prev.slice(0, -1));
    goTo(path);
  };

  // A tab opens as it was left, without the pages that were on top of it.
  const selectTab = (next: Tab) => {
    setLinkNote(null);
    // Tapping the tab you're on goes back to where it opens.
    if (next !== tab || !stack.length) setTabPage(tabRoute(next));
    setTab(next);
    setStack([]);
  };

  const back = () => setStack((prev) => prev.slice(0, -1));

  // Logs in as the youth a parent's login link is for. Says whether it worked.
  const logInWithLink = async (token: string) => {
    try {
      const session = await api.redeemLoginLink(token);
      await saveToken(session.token);
      setUser(session.user);
      setLinkNote({ text: `You're logged in as ${fullName(session.user)}.`, kind: 'success' });
      return true;
    } catch (e) {
      setLinkNote({ text: e instanceof ApiError ? e.message : 'Something went wrong.', kind: 'error' });
      return false;
    }
  };

  // Links to the app, whether one started it or arrived while it was open.
  const openLink = (url: string | null | undefined) => {
    const path = url && pathFrom(url);
    if (!path) return;
    const route = routeFromPath(path);
    // Expo Go starts the app with a link of its own, which is for Home.
    if (route.page === 'section' && route.section === 'home') return;
    goTo(path);
  };

  useEffect(() => {
    whenSignedOut(() => setUser(null));
    (async () => {
      const url = await Linking.getInitialURL().catch(() => null);
      const token = loginTokenFrom(url);
      if (!token || !(await logInWithLink(token))) setUser(await restoreSession());
      setReady(true);
      if (!token) openLink(url);
      // A notification tapped to start the app opens its page.
      const pushed = pushThatOpenedApp();
      if (pushed) goTo(pushed);
    })();
    const subscription = Linking.addEventListener('url', ({ url }) => {
      const token = loginTokenFrom(url);
      if (token) {
        logInWithLink(token);
        setStack([]);
        setTab('home');
        setTabPage(tabRoute('home'));
      } else {
        openLink(url);
      }
    });
    return () => subscription.remove();
  }, []);

  // Android's back button goes back a page, then to Home, then leaves the app.
  useEffect(() => {
    const subscription = BackHandler.addEventListener('hardwareBackPress', () => {
      if (stack.length) back();
      else if (user && tab !== 'home') selectTab('home');
      else return false;
      return true;
    });
    return () => subscription.remove();
  }, [stack.length, tab, user]);

  // The calendar is only for coaches and people with their own calendar.
  useEffect(() => {
    if (user && tab === 'schedule' && !hasSchedule(user)) selectTab('home');
  }, [user, tab]);

  // The count on the Inbox tab: new notifications and messages, checked again as you move around, when a notification
  // comes in, every half a minute, and when messages are read.
  const onUnreadChanged = useCallback((count: number) => setUnread(count), []);
  const checkUnread = () => {
    api.notifications().then((res) => setUnread(res.unread), () => {});
    api.unreadMessages().then((res) => setUnreadMessages(res.unread), () => setUnreadMessages(0));
  };
  useEffect(() => {
    if (user) checkUnread();
  }, [user?.id, tab, stack.length]);
  useEffect(() => {
    if (!user) return;
    const timer = setInterval(checkUnread, 30000);
    const stop = onMessagesRead(checkUnread);
    return () => {
      clearInterval(timer);
      stop();
    };
  }, [user?.id]);

  // Notifications pushed to this phone, once someone's logged in; tapping one opens its page.
  useEffect(() => {
    if (user) registerForPush();
  }, [user?.id]);
  useEffect(() => onPush(goTo, checkUnread), []);

  const logOut = async () => {
    await api.logout().catch(() => {});
    await saveToken(null);
    setUser(null);
    setStack([]);
    setTab('home');
    setTabPage(tabRoute('home'));
  };

  const pageProps = { user, ready, setUser, goTo, redirect, unread, onUnreadChanged, onLogOut: logOut };
  const tabs = TABS.filter((s) => s.key !== 'schedule' || (user && hasSchedule(user))).map((s) =>
    // Youth have no messages, so their Inbox is just Notifications.
    s.key === 'inbox' && user && !canMessage(user) ? { ...s, label: 'Notifications' } : s,
  );
  const top = stack[stack.length - 1];

  // Help and the legal pages, from Account or from logging in.
  const footer = (
    <View style={{ alignItems: 'center', gap: 16, marginTop: 32 }}>
      {user && <Button label="Log out" kind="secondary" onPress={logOut} />}
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'center', gap: 16 }}>
        {[
          { label: 'Help', path: HELP_PATH },
          { label: 'Privacy Policy', path: LEGAL_PATHS.privacy },
          { label: 'Terms of Service', path: LEGAL_PATHS.terms },
        ].map((link) => (
          <Pressable key={link.path} onPress={() => goTo(link.path)} accessibilityRole="link">
            <Text style={{ color: t.accent }}>{link.label}</Text>
          </Pressable>
        ))}
      </View>
    </View>
  );

  const scroll = (key: string | number, shown: boolean, content: ReactNode) => (
    <ScrollView
      key={key}
      style={{ display: shown ? 'flex' : 'none' }}
      contentContainerStyle={{ padding: 16, paddingBottom: 32 }}
      keyboardShouldPersistTaps="handled"
      automaticallyAdjustKeyboardInsets
    >
      {linkNote && shown && (
        <View style={{ marginBottom: 16 }}>
          <Message text={linkNote.text} kind={linkNote.kind} />
        </View>
      )}
      {content}
    </ScrollView>
  );

  // The tab itself, kept underneath the pages opened on top of it so going back finds it as it was.
  let root;
  if (user && tab === 'nbaLive')
    root = (
      <View key="nbaLive" style={{ flex: 1, display: top ? 'none' : 'flex' }}>
        <NbaLiveScreen />
      </View>
    );
  else
    root = scroll(
      user ? tab : 'login',
      !top,
      <>
        {!user && (
          <View style={{ alignItems: 'center', gap: 8, marginTop: 24, marginBottom: 24 }}>
            <Logo height={64} />
            <Text style={{ fontSize: 24, fontWeight: '800', color: t.heading }}>{APP_NAME}</Text>
          </View>
        )}
        <Page route={user ? tabPage : tabRoute('home')} {...pageProps} />
        {ready && (!user || tab === 'account') && footer}
      </>,
    );

  return (
    <ThemeContext.Provider value={theme}>
      <GoToContext.Provider value={goTo}>
        <GestureHandlerRootView style={{ flex: 1 }}>
          <SafeAreaProvider>
            <SafeAreaView style={{ flex: 1, backgroundColor: t.background }} edges={['top', 'left', 'right']}>
              <StatusBar style={theme === DARK_THEME ? 'light' : 'dark'} />
              {ready && <TestAccountBar user={user} onSignedIn={setUser} />}
              {/* Pages have their own headings, so there's no title bar: just a way back from pages opened on top of a tab. */}
              {top && (
                <Pressable
                  onPress={back}
                  accessibilityRole="button"
                  accessibilityLabel="Back"
                  hitSlop={8}
                  style={{ alignSelf: 'flex-start', paddingHorizontal: 16, paddingVertical: 10 }}
                >
                  <Text style={{ color: t.accent, fontSize: 17 }}>‹ Back</Text>
                </Pressable>
              )}
              <View style={{ flex: 1 }}>
                {root}
                {stack.map((opened) => scroll(opened.id, opened === top, <Page route={opened.route} {...pageProps} />))}
              </View>
            </SafeAreaView>
            {user && (
              <SafeAreaView edges={['bottom', 'left', 'right']} style={{ backgroundColor: t.surface, borderTopWidth: 1, borderTopColor: t.grid }}>
                <View style={{ flexDirection: 'row' }}>
                  {tabs.map(({ key, label }) => {
                    const on = tab === key && !top;
                    const color = on ? t.accent : t.muted;
                    const count = unread + unreadMessages;
                    const badge = key === 'inbox' && count > 0;
                    return (
                      <Pressable
                        key={key}
                        onPress={() => selectTab(key)}
                        style={{ flex: 1, alignItems: 'center', paddingTop: 8, paddingBottom: 6, gap: 2 }}
                        accessibilityRole="tab"
                        accessibilityLabel={badge ? `${label}, ${count} new` : label}
                        accessibilityState={{ selected: on }}
                      >
                        <View>
                          <TabIcon tab={key} color={color} />
                          {badge && (
                            <View
                              style={{
                                position: 'absolute',
                                top: -4,
                                right: -10,
                                minWidth: 18,
                                height: 18,
                                borderRadius: 9,
                                paddingHorizontal: 4,
                                backgroundColor: '#e03131',
                                alignItems: 'center',
                                justifyContent: 'center',
                              }}
                            >
                              <Text style={{ color: '#fff', fontSize: 11, fontWeight: '700' }}>{count > 99 ? '99+' : count}</Text>
                            </View>
                          )}
                        </View>
                        <Text numberOfLines={1} adjustsFontSizeToFit style={{ fontSize: 10, color, fontWeight: on ? '700' : '500' }}>
                          {label}
                        </Text>
                      </Pressable>
                    );
                  })}
                </View>
              </SafeAreaView>
            )}
          </SafeAreaProvider>
        </GestureHandlerRootView>
      </GoToContext.Provider>
    </ThemeContext.Provider>
  );
}
