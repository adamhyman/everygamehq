// Every page has an address, like /team/5, used the same way on the website and in the app: the website shows it in
// the browser, and the app opens it from links in its pages and from links people tap on their phone.
import { createContext, useContext } from 'react';
import { Linking, Platform } from 'react-native';

import { WEB_URL, type PageRole, type Role } from './api';
import type { Section } from './HomeScreen';
import type { LegalPage } from './LegalScreen';

// Each part of the site in the header has its own address, so it can be bookmarked and reloaded.
export const SECTION_PATHS: Record<Section, string> = {
  home: '/',
  teams: '/teams',
  practice: '/practice',
  photos: '/photos',
  schedule: '/calendar',
  messages: '/messages',
  notifications: '/notifications',
  account: '/account',
};

export const SECTION_TITLES: Record<Section, string | null> = {
  home: null,
  teams: 'Teams',
  practice: 'Practice',
  photos: 'Photos',
  schedule: 'Calendar',
  messages: 'Messages',
  notifications: 'Notifications',
  account: 'Account',
};

export type Route =
  // player: for Practice, a player to open it on.
  | { page: 'section'; section: Section; player?: number | null }
  | { page: 'legal'; legal: LegalPage }
  // slug is '' for the list of articles.
  | { page: 'help'; slug: string }
  // An event's sign-up page, by id or by the link name its coach gave it.
  | { page: 'event'; key: number | string }
  | { page: 'person'; role: PageRole; username: string }
  // A league's page, or the page its admins manage it from.
  | { page: 'league'; slug: string; manage: boolean }
  // An organization's page by id, or by link name once it has one, or the page its admins manage it from.
  | { page: 'org'; key: number | string; manage: boolean }
  | { page: 'team'; id: number }
  | { page: 'teamEvent'; id: number }
  // A conversation, a team's chat, or starting one: with to, with that person, or with player, with all of that
  // youth's parents and guardians.
  | { page: 'conversation'; id: number }
  | { page: 'teamChat'; teamId: number }
  | { page: 'newMessage'; to: number | null; player: number | null }
  // For EveryGameHQ staff: reported photos and messages.
  | { page: 'reports' }
  // For EveryGameHQ staff: finding an account, or with id, everything about it.
  | { page: 'staffAccounts'; id: number | null }
  | { page: 'invite'; token: string }
  // Logging in with the one-time link a parent made for their child.
  | { page: 'loginLink'; token: string }
  // How you're told about notifications, or with youthId, one of your children.
  | { page: 'notificationSettings'; youthId: number | null }
  // Choosing the app's icon, in the phone app.
  | { page: 'appIcon' }
  | { page: 'contactCenter' }
  // Coaches and organizations' admins writing messages and event invites to families: as the organization, and
  // inviting to an event, when they're set.
  | { page: 'marketing'; organizationId: number | null; eventId: number | null }
  // Sign-up, maybe with the account type picked.
  | { page: 'signup'; role: Role | null }
  // Stopping messages from a coach or organization, from the link in a message's email. No login needed.
  | { page: 'stopMessages'; token: string };

// One value from a query string like "token=abc&as=parent".
function queryValue(query: string, name: string) {
  for (const pair of query.split('&')) {
    const [key, value = ''] = pair.split('=');
    if (decodeURIComponent(key) === name) return decodeURIComponent(value.replace(/\+/g, ' '));
  }
  return null;
}

// The page an address is for, like /team/5?x=y#z. Any address that isn't a page shows Home.
export function routeFromPath(address: string): Route {
  const [pathname, query = ''] = address.split('#')[0].split('?');
  const path = pathname.replace(/\/+$/, '') || '/';
  let m;
  if (path === '/privacy') return { page: 'legal', legal: 'privacy' };
  if (path === '/terms') return { page: 'legal', legal: 'terms' };
  if ((m = path.match(/^\/help(?:\/([^/]+))?$/))) return { page: 'help', slug: decodeURIComponent(m[1] ?? '') };
  if ((m = path.match(/^\/events\/(\d+)$/))) return { page: 'event', key: Number(m[1]) };
  if ((m = path.match(/^\/event\/([^/]+)$/))) return { page: 'event', key: decodeURIComponent(m[1]) };
  if ((m = path.match(/^\/(player|coach)\/([^/]+)$/))) return { page: 'person', role: m[1] as PageRole, username: decodeURIComponent(m[2]) };
  if ((m = path.match(/^\/league\/([^/]+)(\/manage)?$/))) return { page: 'league', slug: decodeURIComponent(m[1]), manage: !!m[2] };
  if ((m = path.match(/^\/orgs\/(\d+)(\/manage)?$/))) return { page: 'org', key: Number(m[1]), manage: !!m[2] };
  if ((m = path.match(/^\/org\/([^/]+)(\/manage)?$/))) return { page: 'org', key: decodeURIComponent(m[1]), manage: !!m[2] };
  if ((m = path.match(/^\/team\/(\d+)$/))) return { page: 'team', id: Number(m[1]) };
  if ((m = path.match(/^\/team-event\/(\d+)$/))) return { page: 'teamEvent', id: Number(m[1]) };
  if ((m = path.match(/^\/team\/(\d+)\/chat$/))) return { page: 'teamChat', teamId: Number(m[1]) };
  if ((m = path.match(/^\/messages\/(\d+)$/))) return { page: 'conversation', id: Number(m[1]) };
  if (path === '/messages/new') {
    const number = (name: string) => Number(queryValue(query, name)) || null;
    return { page: 'newMessage', to: number('to'), player: number('player') };
  }
  if ((m = path.match(/^\/account\/notifications(?:\/(\d+))?$/))) return { page: 'notificationSettings', youthId: m[1] ? Number(m[1]) : null };
  if (path === '/account/app-icon') return { page: 'appIcon' };
  if (path === '/staff/reports') return { page: 'reports' };
  if ((m = path.match(/^\/staff\/accounts(?:\/(\d+))?$/))) return { page: 'staffAccounts', id: m[1] ? Number(m[1]) : null };
  if (path === '/account/contact-center') return { page: 'contactCenter' };
  if (path === '/marketing')
    return { page: 'marketing', organizationId: Number(queryValue(query, 'org')) || null, eventId: Number(queryValue(query, 'event')) || null };
  const token = path === '/invite' ? queryValue(query, 'token') : null;
  if (token) return { page: 'invite', token };
  const loginToken = path === '/login' ? queryValue(query, 'token') : null;
  if (loginToken) return { page: 'loginLink', token: loginToken };
  const stopToken = path === '/stop-messages' ? queryValue(query, 'token') : null;
  if (stopToken) return { page: 'stopMessages', token: stopToken };
  if (path === '/signup') {
    const role = queryValue(query, 'as');
    return { page: 'signup', role: role === 'player' || role === 'parent' || role === 'coach' ? role : null };
  }
  // The calendar's address before it was renamed.
  if (path === '/schedule') return { page: 'section', section: 'schedule' };
  // Players became part of Account.
  if (path === '/players') return { page: 'section', section: 'account' };
  // Leagues you run moved to the top of Teams.
  if (path === '/leagues') return { page: 'section', section: 'teams' };
  if (path === '/practice') return { page: 'section', section: 'practice', player: Number(queryValue(query, 'player')) || null };
  const section = (Object.keys(SECTION_PATHS) as Section[]).find((key) => SECTION_PATHS[key] === path);
  return { page: 'section', section: section ?? 'home' };
}

// Opens a page by its address. The website and the app each provide their own; anything outside them opens the website.
export const GoToContext = createContext<(path: string) => void>((path) => void Linking.openURL(WEB_URL + path));

export const useGoTo = () => useContext(GoToContext);

// Opens a page from a link in another: on the website in a new tab, so this one stays open, and in the app on top of it.
export function useOpenPage() {
  const goTo = useGoTo();
  return Platform.OS === 'web' ? (path: string) => void Linking.openURL(path) : goTo;
}

// In the browser, shows a page's current address in place of the one it was opened by, like an old link name.
export function showAddress(path: string) {
  if (Platform.OS !== 'web') return;
  if (window.location.pathname.replace(/\/+$/, '') !== path) window.history.replaceState(null, '', path);
}
