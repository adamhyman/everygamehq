// The page for an address, the same on the website and in the app. Each shows it inside its own header and navigation.
import { ActivityIndicator, Platform } from 'react-native';

import { type ApiUser } from './api';
import { AccountScreen } from './AccountScreen';
import { AddBirthDate, needsBirthDate } from './AddBirthDate';
import { AuthScreen } from './AuthScreen';
import { EventScreen } from './EventScreen';
import { HelpScreen } from './HelpScreen';
import { HomeScreen } from './HomeScreen';
import { InviteScreen } from './InviteScreen';
import { LeagueManageScreen } from './LeagueManageScreen';
import { LeagueScreen } from './LeagueScreen';
import { LegalScreen } from './LegalScreen';
import { LoginLinkScreen } from './LoginLinkScreen';
import { MarketingScreen } from './MarketingScreen';
import { ConversationScreen, MessagesScreen, NewMessageScreen } from './MessagesScreen';
import { NotificationsScreen } from './NotificationsScreen';
import { OrganizationManageScreen } from './OrganizationManageScreen';
import { OrganizationScreen } from './OrganizationScreen';
import { StopMessagesScreen } from './Outreach';
import { PersonScreen } from './PersonScreen';
import { PhotosScreen } from './PhotosScreen';
import { SECTION_PATHS, type Route } from './routes';
import { hasSchedule, ScheduleScreen } from './ScheduleScreen';
import { Inbox, StaffTools, TeamsAndPractice } from './Tabbed';
import { TeamEventScreen } from './TeamSchedule';
import { TeamScreen } from './TeamScreen';

export function Page({
  route,
  user,
  ready,
  setUser,
  goTo,
  redirect,
  unread,
  onUnreadChanged,
  onLogOut,
}: {
  route: Route;
  user: ApiUser | null;
  // Whether the saved login has been checked yet.
  ready: boolean;
  setUser: (user: ApiUser) => void;
  goTo: (path: string) => void;
  // Shows another page in place of this one, as when an invitation is done with.
  redirect: (path: string) => void;
  unread: number;
  onUnreadChanged: (count: number) => void;
  onLogOut: () => void;
}) {
  if (route.page === 'legal') return <LegalScreen page={route.legal} />;
  if (route.page === 'help') return <HelpScreen slug={route.slug} goTo={goTo} />;
  if (route.page === 'stopMessages') return <StopMessagesScreen token={route.token} />;
  if (!ready) return <ActivityIndicator size="large" style={{ marginTop: 48 }} />;
  if (route.page === 'person')
    return (
      <PersonScreen
        key={`${route.role}/${route.username}`}
        role={route.role}
        username={route.username}
        user={user}
        goTo={goTo}
        onOpenAccount={() => goTo(SECTION_PATHS.account)}
      />
    );
  if (route.page === 'org') {
    if (!route.manage) return <OrganizationScreen key={route.key} orgKey={route.key} user={user} goTo={goTo} />;
    if (user) return <OrganizationManageScreen key={route.key} orgKey={route.key} user={user} goTo={goTo} />;
    return <AuthScreen onSignedIn={setUser} intro="Log in to manage your organization." />;
  }
  if (route.page === 'league') {
    if (!route.manage) return <LeagueScreen key={route.slug} slug={route.slug} user={user} onSignedIn={setUser} goTo={goTo} />;
    if (user) return <LeagueManageScreen key={route.slug} slug={route.slug} goTo={goTo} />;
    return <AuthScreen onSignedIn={setUser} intro="Log in to manage your league." />;
  }
  // A team's page, or its public page for anyone not on it, logged in or not. Logging in loads it again.
  if (route.page === 'team') return <TeamScreen key={`${route.id}-${user?.id}`} id={route.id} user={user} onSignedIn={setUser} goTo={goTo} />;
  if (route.page === 'event') return <EventScreen key={route.key} eventKey={route.key} user={user} onSignedIn={setUser} goTo={goTo} />;
  if (route.page === 'invite') return <InviteScreen token={route.token} user={user} onSignedIn={setUser} onDone={() => redirect('/')} />;
  if (route.page === 'loginLink')
    return <LoginLinkScreen key={route.token} token={route.token} user={user} onSignedIn={setUser} onDone={() => redirect('/')} />;
  if (!user) {
    const signUp = route.page === 'signup';
    return (
      <AuthScreen
        onSignedIn={(u) => {
          if (signUp) redirect('/');
          setUser(u);
        }}
        startWith={signUp ? 'register' : 'login'}
        role={signUp ? route.role : null}
      />
    );
  }
  // Everyone needs a date of birth: adult accounts made before it was asked for add theirs first.
  if (needsBirthDate(user)) return <AddBirthDate onSaved={setUser} />;
  if (route.page === 'teamEvent') return <TeamEventScreen key={route.id} id={route.id} goTo={goTo} />;
  if (route.page === 'conversation') return <ConversationScreen key={route.id} id={route.id} user={user} goTo={goTo} />;
  if (route.page === 'teamChat') return <ConversationScreen key={`team-${route.teamId}`} teamId={route.teamId} user={user} goTo={goTo} />;
  if (route.page === 'reports') return <StaffTools key={user.id} user={user} goTo={goTo} start="reports" account={null} />;
  if (route.page === 'staffAccounts')
    return <StaffTools key={`${user.id}-${route.id}`} user={user} goTo={goTo} start="accounts" account={route.id} />;
  if (route.page === 'marketing')
    return (
      <MarketingScreen
        key={`${user.id}-${route.organizationId}-${route.eventId}`}
        user={user}
        organizationId={route.organizationId}
        eventId={route.eventId}
      />
    );
  if (route.page === 'newMessage')
    return <NewMessageScreen key={`${route.to}-${route.player}`} user={user} to={route.to} player={route.player} goTo={goTo} redirect={redirect} />;
  const account = { user, onUserChanged: setUser, onLogOut };
  // Older links to these settings open them on the Account page.
  if (route.page === 'notificationSettings')
    return <AccountScreen key={`${user.id}-${route.youthId}`} {...account} startPerson={route.youthId} startTab="notifications" />;
  if (route.page === 'appIcon') return <AccountScreen key={user.id} {...account} startTab="app" />;
  if (route.page === 'contactCenter') return <AccountScreen key={user.id} {...account} startTab="contacts" />;
  const section = route.page === 'section' ? route.section : 'home';
  if (section === 'account') return <AccountScreen key={user.id} {...account} />;
  // In the app, Messages and Notifications share the Inbox tab.
  if ((section === 'messages' || section === 'notifications') && Platform.OS !== 'web')
    return <Inbox key={user.id} user={user} goTo={goTo} start={section} unread={unread} onUnreadChanged={onUnreadChanged} />;
  if (section === 'messages') return <MessagesScreen key={user.id} user={user} goTo={goTo} />;
  if (section === 'notifications') return <NotificationsScreen key={user.id} user={user} onUnreadChanged={onUnreadChanged} />;
  if (section === 'photos') return <PhotosScreen key={user.id} user={user} />;
  if (section === 'teams' || section === 'practice') {
    const player = route.page === 'section' ? (route.player ?? null) : null;
    return <TeamsAndPractice key={`${user.id}-${section}-${player}`} user={user} goTo={goTo} start={section} player={player} />;
  }
  if (section === 'schedule' && hasSchedule(user)) return <ScheduleScreen key={user.id} user={user} onUserChanged={setUser} goTo={goTo} />;
  return (
    <HomeScreen
      key={user.id}
      user={user}
      unread={unread}
      onUnreadChanged={onUnreadChanged}
      open={(s) => goTo(SECTION_PATHS[s])}
      goTo={goTo}
    />
  );
}
