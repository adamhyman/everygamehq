// The parents and coaches website: the Expo app's web build shows this instead of the shot tracker.
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, Text, View, useColorScheme } from 'react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { GestureHandlerRootView } from 'react-native-gesture-handler';

import { DARK_THEME, LIGHT_THEME, ThemeContext } from '../theme';
import { api, restoreSession, saveToken, TEST_ACCOUNTS, TEST_LOGIN, whenSignedOut, type ApiUser, type PageRole, type Role } from './api';
import { AccountScreen } from './AccountScreen';
import { AuthScreen } from './AuthScreen';
import { EventScreen } from './EventScreen';
import { HELP_PATH, HelpScreen, helpSlugFromUrl, helpTitle } from './HelpScreen';
import { HomeScreen, type Section } from './HomeScreen';
import { InviteScreen } from './InviteScreen';
import { LeagueManageScreen } from './LeagueManageScreen';
import { LeagueScreen } from './LeagueScreen';
import { OrganizationManageScreen } from './OrganizationManageScreen';
import { OrganizationScreen } from './OrganizationScreen';
import { NotificationsScreen } from './NotificationsScreen';
import { PersonScreen } from './PersonScreen';
import { AddBirthDate, needsBirthDate } from './AddBirthDate';
import { PhotosScreen } from './PhotosScreen';
import { hasSchedule, ScheduleScreen } from './ScheduleScreen';
import { PracticeScreen } from './PracticeScreen';
import { TeamEventScreen } from './TeamSchedule';
import { TeamScreen, TeamsScreen } from './TeamScreen';
import { APP_NAME, BRAND_NAME, LEGAL_PATHS, LegalScreen, legalPageFromUrl, type LegalPage } from './LegalScreen';
import { Button } from './ui';

// Each part of the site in the header has its own address, so it can be bookmarked and reloaded.
const SECTION_PATHS: Record<Section, string> = {
  home: '/',
  teams: '/teams',
  practice: '/practice',
  photos: '/photos',
  schedule: '/calendar',
  notifications: '/notifications',
  account: '/account',
};

const SECTION_TITLES: Record<Section, string | null> = {
  home: null,
  teams: 'Teams',
  practice: 'Practice',
  photos: 'Photos',
  schedule: 'Calendar',
  notifications: 'Notifications',
  account: 'Account',
};

// The part of the site this address is for. Any other address shows Home.
function sectionFromUrl(): Section {
  if (typeof window === 'undefined') return 'home';
  const path = window.location.pathname.replace(/\/+$/, '') || '/';
  // The calendar's address before it was renamed.
  if (path === '/schedule') return 'schedule';
  // Players became part of Account.
  if (path === '/players') return 'account';
  // Leagues you run moved to the top of Teams.
  if (path === '/leagues') return 'teams';
  return (Object.keys(SECTION_PATHS) as Section[]).find((key) => SECTION_PATHS[key] === path) ?? 'home';
}

function inviteTokenFromUrl() {
  if (typeof window === 'undefined') return null;
  if (window.location.pathname.replace(/\/+$/, '') !== '/invite') return null;
  return new URLSearchParams(window.location.search).get('token');
}

// The sign-up page, /signup, optionally with ?as=parent (or player, coach) to pick the account type.
function signUpRoleFromUrl(): Role | null | undefined {
  if (typeof window === 'undefined') return undefined;
  if (window.location.pathname.replace(/\/+$/, '') !== '/signup') return undefined;
  const role = new URLSearchParams(window.location.search).get('as');
  return role === 'player' || role === 'parent' || role === 'coach' ? role : null;
}

// An event's sign-up link: /events/123, or /event/<link name> if the coach gave it one.
function eventKeyFromUrl(): number | string | null {
  if (typeof window === 'undefined') return null;
  const byId = window.location.pathname.match(/^\/events\/(\d+)\/?$/);
  if (byId) return Number(byId[1]);
  const byName = window.location.pathname.match(/^\/event\/([^/]+)\/?$/);
  return byName ? decodeURIComponent(byName[1]) : null;
}

// A league's page, /league/<slug>, or the page its admins manage it from, /league/<slug>/manage.
function leagueFromUrl(): { slug: string; manage: boolean } | null {
  if (typeof window === 'undefined') return null;
  const m = window.location.pathname.match(/^\/league\/([^/]+)(\/manage)?\/?$/);
  return m ? { slug: decodeURIComponent(m[1]), manage: !!m[2] } : null;
}

// An organization's page: /orgs/123, or /org/<link name> once it has one. Its admins manage it from the same
// address with /manage on the end.
function organizationFromUrl(): { key: number | string; manage: boolean } | null {
  if (typeof window === 'undefined') return null;
  const byId = window.location.pathname.match(/^\/orgs\/(\d+)(\/manage)?\/?$/);
  if (byId) return { key: Number(byId[1]), manage: !!byId[2] };
  const byName = window.location.pathname.match(/^\/org\/([^/]+)(\/manage)?\/?$/);
  return byName ? { key: decodeURIComponent(byName[1]), manage: !!byName[2] } : null;
}

// A team's page: /team/<id>.
function teamFromUrl(): number | null {
  if (typeof window === 'undefined') return null;
  const m = window.location.pathname.match(/^\/team\/(\d+)\/?$/);
  return m ? Number(m[1]) : null;
}

// A team event's page: /team-event/<id>.
function teamEventFromUrl(): number | null {
  if (typeof window === 'undefined') return null;
  const m = window.location.pathname.match(/^\/team-event\/(\d+)\/?$/);
  return m ? Number(m[1]) : null;
}

// Someone's page: /player/<username> or /coach/<username>.
function personFromUrl(): { role: PageRole; username: string } | null {
  if (typeof window === 'undefined') return null;
  const m = window.location.pathname.match(/^\/(player|coach)\/([^/]+)\/?$/);
  return m ? { role: m[1] as PageRole, username: decodeURIComponent(m[2]) } : null;
}

export default function Website() {
  const theme = useColorScheme() === 'dark' ? DARK_THEME : LIGHT_THEME;
  const { t } = theme;
  const [user, setUser] = useState<ApiUser | null>(null);
  const [ready, setReady] = useState(false);
  const [inviteToken, setInviteToken] = useState(inviteTokenFromUrl);
  const [view, setView] = useState(sectionFromUrl);
  const [legalPage, setLegalPage] = useState<LegalPage | null>(legalPageFromUrl);
  const [helpSlug, setHelpSlug] = useState(helpSlugFromUrl);
  const [eventKey, setEventKey] = useState(eventKeyFromUrl);
  const [person, setPerson] = useState(personFromUrl);
  const [league, setLeague] = useState(leagueFromUrl);
  const [org, setOrg] = useState(organizationFromUrl);
  const [teamId, setTeamId] = useState(teamFromUrl);
  const [teamEventId, setTeamEventId] = useState(teamEventFromUrl);
  const [unread, setUnread] = useState(0);
  // Pages with their own address, which the nav links leave.
  const ownPage = !!(legalPage || helpSlug !== null || eventKey !== null || person || league || org || teamId !== null || teamEventId !== null);

  // The legal and help pages have their own addresses, so they can be linked to and the back button works.
  useEffect(() => {
    const onPop = () => {
      setLegalPage(legalPageFromUrl());
      setHelpSlug(helpSlugFromUrl());
      setEventKey(eventKeyFromUrl());
      setPerson(personFromUrl());
      setLeague(leagueFromUrl());
      setOrg(organizationFromUrl());
      setTeamId(teamFromUrl());
      setTeamEventId(teamEventFromUrl());
      setView(sectionFromUrl());
    };
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  const goTo = (path: string) => {
    window.history.pushState(null, '', path);
    setLegalPage(legalPageFromUrl());
    setHelpSlug(helpSlugFromUrl());
    setEventKey(eventKeyFromUrl());
    setPerson(personFromUrl());
    setLeague(leagueFromUrl());
    setOrg(organizationFromUrl());
    setTeamId(teamFromUrl());
    setTeamEventId(teamEventFromUrl());
    setView(sectionFromUrl());
    window.scrollTo?.(0, 0);
  };

  const show = (next: Section) => goTo(SECTION_PATHS[next]);

  // Schedule is only for coaches and people with their own calendar; anyone else goes Home.
  useEffect(() => {
    if (user && view === 'schedule' && !ownPage && !hasSchedule(user)) {
      window.history.replaceState(null, '', '/');
      setView('home');
    }
  }, [user, view, ownPage]);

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
  }, [user?.id, view, eventKey, person]);

  useEffect(() => {
    if (typeof document === 'undefined') return;
    const title =
      legalPage === 'privacy'
        ? 'Privacy Policy'
        : legalPage === 'terms'
          ? 'Terms of Service'
          : helpSlug !== null
            ? helpTitle(helpSlug)
            : ownPage
              ? null
              : SECTION_TITLES[view];
    document.title = title ? `${title} · ${APP_NAME}` : APP_NAME;
  }, [legalPage, helpSlug, ownPage, view]);

  const logOut = async () => {
    await api.logout().catch(() => {});
    await saveToken(null);
    setUser(null);
    goTo('/');
  };

  // While developing: logs in as one of the test accounts, which use a fixed code.
  const [switchError, setSwitchError] = useState<string | null>(null);
  const logInAs = async (identifier: string) => {
    setSwitchError(null);
    try {
      const session = await api.verifyCode(identifier, TEST_LOGIN!.code);
      await saveToken(session.token);
      setUser(session.user);
    } catch {
      setSwitchError('Not found. Run: uv run manage.py seed_test_users');
    }
  };

  const inviteDone = () => {
    window.history.replaceState(null, '', '/');
    setInviteToken(null);
  };

  let page;
  if (legalPage) page = <LegalScreen page={legalPage} />;
  else if (helpSlug !== null) page = <HelpScreen slug={helpSlug} goTo={goTo} />;
  else if (!ready) page = <ActivityIndicator size="large" style={{ marginTop: 48 }} />;
  else if (person)
    page = (
      <PersonScreen
        key={`${person.role}/${person.username}`}
        role={person.role}
        username={person.username}
        user={user}
        onSignedIn={setUser}
        goTo={goTo}
        onOpenAccount={() => show('account')}
      />
    );
  else if (org && !org.manage) page = <OrganizationScreen key={org.key} orgKey={org.key} user={user} goTo={goTo} />;
  else if (org && user) page = <OrganizationManageScreen key={org.key} orgKey={org.key} user={user} goTo={goTo} />;
  else if (org) page = <AuthScreen onSignedIn={setUser} intro="Log in to manage your organization." />;
  else if (league && !league.manage) page = <LeagueScreen key={league.slug} slug={league.slug} user={user} onSignedIn={setUser} goTo={goTo} />;
  else if (league && user) page = <LeagueManageScreen key={league.slug} slug={league.slug} goTo={goTo} />;
  else if (league) page = <AuthScreen onSignedIn={setUser} intro="Log in to manage your league." />;
  // A team's page, or its public page for anyone not on it, logged in or not. Logging in loads it again.
  else if (teamId !== null)
    page = <TeamScreen key={`${teamId}-${user?.id}`} id={teamId} user={user} onSignedIn={setUser} goTo={goTo} />;
  else if (eventKey !== null) page = <EventScreen key={eventKey} eventKey={eventKey} user={user} onSignedIn={setUser} goTo={goTo} />;
  else if (inviteToken) page = <InviteScreen token={inviteToken} user={user} onSignedIn={setUser} onDone={inviteDone} />;
  else if (!user) {
    const signUpRole = signUpRoleFromUrl();
    page = (
      <AuthScreen
        onSignedIn={(u) => {
          if (signUpRole !== undefined) window.history.replaceState(null, '', '/');
          setUser(u);
        }}
        startWith={signUpRole === undefined ? 'login' : 'register'}
        role={signUpRole ?? null}
      />
    );
  }
  // Everyone needs a date of birth: adult accounts made before it was asked for add theirs first.
  else if (needsBirthDate(user)) page = <AddBirthDate onSaved={setUser} />;
  else if (view === 'account') page = <AccountScreen key={user.id} user={user} onUserChanged={setUser} />;
  else if (view === 'notifications') page = <NotificationsScreen key={user.id} user={user} onUnreadChanged={onUnreadChanged} />;
  else if (view === 'photos') page = <PhotosScreen key={user.id} user={user} />;
  else if (view === 'practice') page = <PracticeScreen key={user.id} user={user} />;
  else if (view === 'schedule' && hasSchedule(user)) page = <ScheduleScreen key={user.id} user={user} onUserChanged={setUser} goTo={goTo} />;
  else if (teamEventId !== null) page = <TeamEventScreen key={teamEventId} id={teamEventId} goTo={goTo} />;
  else if (view === 'teams') page = <TeamsScreen key={user.id} user={user} goTo={goTo} />;
  else page = <HomeScreen key={user.id} user={user} unread={unread} onUnreadChanged={onUnreadChanged} open={show} goTo={goTo} />;

  const navLink = (key: typeof view, label: string) => (
    <Pressable
      onPress={() => show(key)}
      accessibilityRole="link"
      accessibilityState={{ selected: !ownPage && view === key }}
      style={{
        paddingVertical: 6,
        borderBottomWidth: 2,
        borderBottomColor: !ownPage && view === key ? t.accent : 'transparent',
      }}
    >
      <Text style={{ color: !ownPage && view === key ? t.heading : t.mutedStrong, fontWeight: '600' }}>{label}</Text>
    </Pressable>
  );

  return (
    <ThemeContext.Provider value={theme}>
      <GestureHandlerRootView style={{ flex: 1 }}>
        <SafeAreaProvider>
          <View style={{ flex: 1, backgroundColor: t.background }}>
            {TEST_ACCOUNTS.length > 0 && ready && (
              <View
                style={{
                  flexDirection: 'row',
                  flexWrap: 'wrap',
                  alignItems: 'center',
                  gap: 6,
                  paddingHorizontal: 16,
                  paddingVertical: 6,
                  backgroundColor: '#fff3bf',
                }}
              >
                <Text style={{ color: '#8a5a00', fontWeight: '700', fontSize: 13 }}>Development · Log in as:</Text>
                {TEST_ACCOUNTS.map((a) => {
                  const on = user?.email === a.identifier;
                  return (
                    <Pressable
                      key={a.identifier}
                      onPress={() => logInAs(a.identifier)}
                      accessibilityRole="button"
                      accessibilityState={{ selected: on }}
                      style={{ paddingHorizontal: 8, paddingVertical: 3, borderRadius: 10, backgroundColor: on ? '#8a5a00' : '#ffe8a1' }}
                    >
                      <Text style={{ color: on ? '#fff' : '#8a5a00', fontSize: 13, fontWeight: '600' }}>{a.label}</Text>
                    </Pressable>
                  );
                })}
                {switchError && <Text style={{ color: '#c92a2a', fontSize: 13 }}>{switchError}</Text>}
              </View>
            )}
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
              <Pressable onPress={() => show('home')} accessibilityRole="link">
                <Text style={{ fontSize: 20, fontWeight: '800', color: t.heading }}>
                  <Text style={{ color: '#e8590c' }}>●</Text> {APP_NAME}
                </Text>
              </Pressable>
              {user && !inviteToken && (
                <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', columnGap: 16, rowGap: 8 }}>
                  {navLink('home', 'Home')}
                  {navLink('teams', 'Teams')}
                  {navLink('practice', 'Practice')}
                  {hasSchedule(user) && navLink('schedule', 'Calendar')}
                  {navLink('notifications', unread ? `Notifications (${unread})` : 'Notifications')}
                  {navLink('account', 'Account')}
                  <Button label="Log out" kind="secondary" onPress={logOut} />
                </View>
              )}
            </View>
            <ScrollView contentContainerStyle={{ padding: 16, paddingVertical: 24, maxWidth: 1120, width: '100%', alignSelf: 'center' }}>
              {page}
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
