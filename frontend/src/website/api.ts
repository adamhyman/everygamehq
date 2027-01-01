// The Django API, as the parents and coaches website uses it.
import AsyncStorage from '@react-native-async-storage/async-storage';
import Constants from 'expo-constants';
import { Platform } from 'react-native';

import { SPORTS, type Sport } from '../sports';
import type { CalendarColors } from './calendarColors';
import { deviceZone } from './timezones';

// On a phone, localhost is the phone itself, so while developing use the computer Expo is serving from.
const devHost = Platform.OS !== 'web' && __DEV__ ? Constants.expoConfig?.hostUri?.split(':')[0] : undefined;

// Set EXPO_PUBLIC_API_URL when building for the web; while developing, Django runs on port 8000.
export const API_URL = (process.env.EXPO_PUBLIC_API_URL ?? `http://${devHost ?? 'localhost'}:8000`).replace(/\/+$/, '');

// The website's address, for links people send to others. The phone app has none of its own.
export const WEB_URL = Platform.OS === 'web' ? window.location.origin : 'https://www.everygamehq.com';

// Matches the server: anyone younger signs up through a parent or guardian.
export const OWN_ACCOUNT_AGE = 18;

const TOKEN_KEY = 'portal-token';

export type UserType = 'adult' | 'youth';

// An adult can be any or all of these. A youth is a player, added by a parent or guardian.
export type Role = 'player' | 'coach' | 'parent';
export const ROLES: { key: Role; label: string }[] = [
  { key: 'player', label: 'Player' },
  { key: 'coach', label: 'Coach' },
  { key: 'parent', label: 'Parent / Guardian' },
];
// What each account type is for, shown when signing up and on Account's Profile.
export const ROLE_DESCRIPTIONS: Record<Role, string> = {
  player: 'RSVP and sign up for events yourself, join teams, and track your own stats and practice.',
  parent: 'Add your children as players, sign them up for events and RSVP for them, and track their stats and practice.',
  coach: 'Create events and teams, set your coaching hours and locations, record stats for your players, and message their families.',
};

// Ids are numbers the server assigns.
export type ApiUser = {
  id: number;
  firstName: string;
  lastName: string;
  type: UserType;
  roles: Role[];
  // Their pages are /player/<username> and /coach/<username>. Null until they pick one.
  username: string | null;
  email?: string | null;
  phone?: string | null;
  emailVerified?: boolean;
  phoneVerified?: boolean;
  claimed?: boolean;
  // As YYYY-MM-DD: a youth's, and your own. Null on an adult account made before everyone was asked for one.
  birthDate?: string | null;
  // Whether their /player and /coach pages are shown: only adults of 18 or over have them.
  hasPage?: boolean;
  // A youth's: whether they sign up for events and RSVP themselves. Only their parents change it.
  canRsvp?: boolean;
  // The sports a player plays, in the order src/sports.ts lists them. Empty unless they have the multisport beta.
  sports?: Sport[];
  updatedAt?: number;
  // On your own account, and on youth you manage: features they see while they're being tried out.
  betaFeatures?: BetaFeature[];
  // Only on your own account: where you live, like America/Denver, or null until it's set from your device.
  timezone?: string | null;
  // Only on your own account: the colors you picked for your calendar.
  calendarColors?: CalendarColors;
  // Your own account, as a coach: whether your coach page shows your email and phone number to people logged in.
  coachPageEmail?: boolean;
  coachPagePhone?: boolean;
  // Only on your own account: the leagues you run, as one of their admins or their organization's.
  leaguesRun?: { slug: string; name: string }[];
  // Only on your own account: the organizations you're an admin of.
  organizationsRun?: OrganizationRef[];
  // A youth of 16 or older whose parent let them coach. They also have the coach role.
  juniorCoach?: boolean;
  // Only on your own account, for a youth: a new profile picture, or a Junior Coach request, waiting for a parent.
  photoWaiting?: boolean;
  juniorCoachWaiting?: boolean;
  // A youth's account that's turned off, and when it'll be deleted for good (milliseconds), if it will.
  deactivated?: boolean;
  deleteAfter?: number | null;
  // Only on your own account: EveryGameHQ staff, who see the Reports page.
  staff?: boolean;
};

// Matches the server's User.BetaFeature. They're turned on per account in the admin.
export type BetaFeature = 'multisport';

export const hasBeta = (user: ApiUser | null, feature: BetaFeature) => !!user?.betaFeatures?.includes(feature);

// Matches the server's User.active_sports: the sports they picked, with the multisport beta, or otherwise basketball.
export const activeSports = (user: ApiUser): Sport[] =>
  hasBeta(user, 'multisport') && user.sports?.length ? user.sports : ['basketball'];

// For a parent or guardian: how they're related to the youth. It only describes them; all can do the same things.
// Family who haven't said yet have none, and are shown as a parent or guardian.
export type Relationship =
  | 'father'
  | 'mother'
  | 'stepfather'
  | 'stepmother'
  | 'guardian'
  | 'grandfather'
  | 'grandmother'
  | 'aunt'
  | 'uncle'
  | 'older_brother'
  | 'older_sister'
  | 'family_member';
export const RELATIONSHIPS: { key: Relationship; label: string; their: string }[] = [
  { key: 'father', label: 'Father', their: 'father' },
  { key: 'mother', label: 'Mother', their: 'mother' },
  { key: 'stepfather', label: 'Stepfather', their: 'stepfather' },
  { key: 'stepmother', label: 'Stepmother', their: 'stepmother' },
  { key: 'guardian', label: 'Guardian', their: 'guardian' },
  { key: 'grandfather', label: 'Grandfather', their: 'grandfather' },
  { key: 'grandmother', label: 'Grandmother', their: 'grandmother' },
  { key: 'aunt', label: 'Aunt', their: 'aunt' },
  { key: 'uncle', label: 'Uncle', their: 'uncle' },
  { key: 'older_brother', label: 'Older brother', their: 'older brother' },
  { key: 'older_sister', label: 'Older sister', their: 'older sister' },
  { key: 'family_member', label: 'Family member', their: 'family' },
];
// The relationship dropdown, which starts on "Choose one" until they pick.
export const RELATIONSHIP_OPTIONS: { key: Relationship | ''; label: string }[] = [{ key: '', label: 'Choose one' }, ...RELATIONSHIPS];

// How family is related to them, like "You are their grandparent".
export function yourLinkText(link: Pick<ApiLink, 'relationship'>) {
  const their = RELATIONSHIPS.find((r) => r.key === link.relationship)?.their ?? 'parent or guardian';
  return their === 'family' ? 'You are family' : `You are their ${their}`;
}

// What turning off an account would do: what needs someone else first, the children who go with it, and how many days
// an account turned off to be deleted waits before it's deleted for good.
export type AccountDeactivation = { problems: string[]; alsoTurnedOff: ApiUser[]; graceDays: number };

// One of a youth player's parents or guardians.
export type YouthPerson = Pick<ApiLink, 'relationship'> & {
  user: ApiUser;
  email: string | null;
  phone: string | null;
  you: boolean;
};

// A parent or guardian (manager) of a player (member). Coaches aren't linked: who they coach comes from their teams
// and events.
export type ApiLink = {
  id: number;
  managerId: number;
  memberId: number;
  relationship: Relationship | null;
  updatedAt: number;
  deleted: boolean;
};

// Something a player did in a game. src/sports.ts says what each sport's kinds and outcomes are.
export type ApiStat = {
  id: number;
  clientId: string | null;
  playerId: number;
  sport: Sport;
  kind: string;
  x: number | null;
  y: number | null;
  outcome: string | null;
  detail: Record<string, unknown>;
  date: number;
};

export type SyncData = {
  users: ApiUser[];
  links: ApiLink[];
  stats: ApiStat[];
  drillSessions: ApiDrillSession[];
  practiceLocations: ApiPracticeLocation[];
  practiceSessions: ApiPracticeSession[];
  // Your parents and guardians, and the coaches who coach you now.
  followers: ApiUser[];
};

// A player's practice place, like "Home driveway". Their coaches and parents can add them too.
export type ApiPracticeLocation = {
  id: number;
  clientId: string | null;
  playerId: number;
  sport: Sport;
  name: string;
  customShots: { id: string; name: string }[];
};

// Makes and attempts from one spot, or one of the location's custom shots, on one day.
export type ApiPracticeSession = {
  id: number;
  playerId: number;
  locationId: number;
  sport: Sport;
  shot: string;
  made: number;
  attempts: number;
  date: number;
};

// How many sets of one drill (an id from src/drills.ts) a player did.
export type ApiDrillSession = {
  id: number;
  playerId: number;
  sport: Sport;
  drill: string;
  sets: number;
  date: number;
};

export type Rejected = { type: string; id: number | null; clientId: string | null; reason: string };

export type YouthFields = {
  firstName: string;
  lastName: string;
  birthDate: string;
  email: string;
  phone: string;
};

// An invite out to a youth's parent or guardian that hasn't been accepted, as their other parents see it.
export type ParentInvite = {
  id: number;
  // One of the two: where the invite went.
  email: string | null;
  phone: string | null;
  // How the inviter said they're related to the youth, given to them when they accept. Null if not said.
  relationship: Relationship | null;
  // Whether the address already belongs to someone's account, so they can log in rather than sign up.
  hasAccount: boolean;
  invitedBy: ApiUser;
  sentAt: number;
  expiresAt: number;
  expired: boolean;
};

export type InviteInfo = {
  youth: ApiUser;
  invitedBy: ApiUser;
  email: string | null;
  phone: string | null;
  hasAccount: boolean;
};

export type PageRole = 'player' | 'coach';

// A team on someone's page, with when they were on it (from and to are dates; to is null while they still are).
export type HistoryTeam = {
  id: number;
  name: string;
  sport: Sport;
  league: { slug: string; name: string } | null;
  season: string | null;
  division: string | null;
  from: string;
  to: string | null;
  // Whether you can open its page.
  canOpen: boolean;
  // Their roles on it.
  roles: (TeamRole | 'player')[];
};

// What /player/<username> or /coach/<username> shows. A youth's last name is just an initial.
export type ProfilePage = {
  user: ApiUser;
  role: PageRole;
  // Their profile picture's address (see mediaUrl), or null.
  photo: string | null;
  // Player pages: whether you can open their stats (you, their parents and guardians, and coaches who coach them now).
  canSeeStats?: boolean;
  // Player pages: how you're related to them, if you're family.
  yourLink?: Pick<ApiLink, 'relationship'> | null;
  // Player pages: whether you coach them now, on a team or at your events in the last six weeks.
  youCoach?: boolean;
  // Coach pages: their upcoming events.
  events?: CoachEvent[];
  // Coach pages: teams with public pages they've coached. Newest first.
  coachedTeams?: HistoryTeam[];
  // For someone logged in: teams you were on with them, at the same time. Newest first. Each says your roles, or
  // your children's (by name) on a coach's page.
  sharedTeams?: (HistoryTeam & { you: { name: string | null; role: TeamRole | 'player' }[] })[];
  // Photos and videos they're tagged in as this role, once the tag is accepted. Newest first.
  photos: Media[];
  // Coach pages, for a logged-in parent: their children, and whether this coach coaches them now.
  children?: { id: number; name: string; coached: boolean }[];
  // Coach pages, for people logged in: how to reach them, if they chose to show it.
  email?: string;
  phone?: string;
};

// A player under GUARDIAN_REQUEST_AGE asking someone to be their parent or guardian here.
export type GuardianRequest = {
  id: number;
  status: 'pending' | 'accepted' | 'denied' | 'canceled';
  player: ApiUser;
  parent: ApiUser;
  relationship: Relationship | '';
  createdAt: number;
};

// Matches the server: players younger than this can add a parent or guardian.
export const GUARDIAN_REQUEST_AGE = 19;

export type MediaTag = {
  id: number;
  status: 'pending' | 'accepted' | 'declined';
  // Which of their pages it shows on once accepted. Null for someone who is neither, like a parent.
  role: PageRole | null;
  person: ApiUser;
  taggedBy: ApiUser;
  // Left off when the tag is listed with its photo.
  media?: Media;
};

// An uploaded photo or video. Anyone can see it unless it's deleted, or hidden after being reported.
export type Media = {
  id: number;
  kind: 'photo' | 'video';
  caption: string;
  // What it's of. Only people with this sport can be tagged in it.
  sport: Sport;
  uploadedBy: ApiUser;
  createdAt: number;
  hidden: boolean;
  // A path on the API, or null while it's hidden. Use mediaUrl() to show it.
  fileUrl: string | null;
  tags?: MediaTag[];
};

export const mediaUrl = (path: string) => API_URL + path;

// Someone you can tag, which of their pages a tag can show on (with both, you choose one), and the sports they can
// be tagged in.
export type Taggable = { id: number; name: string; isYou: boolean; roles: PageRole[]; sports: Sport[] };

// Something to answer, or news about something you asked. Each kind fills in one of the objects.
// media_tag: someone tagged you (or your child) in a photo or video.
// guardian_request: a player asks you to be their parent or guardian. guardian_request_answered: they answered you.
// parent_invite: a parent or guardian listed your email or phone as a youth's parent's.
// parent_removed: another of your youth's parents or guardians removed them from their players.
// removed_by_player: a player of 18 or older removed you as their parent or guardian.
// league_*: about your (or your child's) league sign-up: signed up, on the waitlist, let in from it, moved to another
// division, or withdrawn by the league.
// team_placed, team_moved, team_unplaced: a league announced its teams, and your (or your child's) team changed.
// team_coaching: you're running a team. team_player_joined, team_player_left: your team's roster changed.
// team_invite: a coach asks you (or your child) to join their team. team_invite_answered: your invite was answered.
// team_application: a team applied to your league. team_application_answered: a league answered your team.
// team_event_added, team_event_changed, team_event_canceled: news about your team's schedule.
// team_media_submitted: a photo was added to a team you coach, to approve. team_media_answered: yours was answered.
// profile_photo_request, junior_coach_request: your child chose a new profile picture, or asked to be a Junior Coach,
// to approve. profile_photo_answered, junior_coach_answered: your parent answered.
// event_ask: your child asks you to RSVP for a team event, or sign them up for a coach's event, to approve.
// event_ask_answered: your parent answered. event_signed_up: a parent signed you (or your child, player) up for a
// coach's event, or your child signed themselves up.
// event_spot_canceled: someone else in the family, or whoever runs it, canceled your (or your child's) spot in a
// coach's event.
// event_canceled, event_restored, event_changed: a coach's or organization's event you or your child are going to was
// canceled, put back on, or changed when or where it is.
// organization_staff: an organization's admin added you to its staff.
// organization_event_coaching: an organization's admin put you on one of its events, to run it or help.
// Today's NBA games on NBA Live (backend/nba/scores.py): the NBA's day, which starts at 6 AM Eastern.
export type NbaGameStatus = 'live' | 'upcoming' | 'final' | 'other';
// id is Highlightly's, which the app's own copies of the logos go by (nbaLogos.ts).
export type NbaTeam = { id: number | null; name: string; logo: string; score: number | null };
export type NbaGame = {
  id: number;
  start: string;
  status: NbaGameStatus;
  // Like "Second quarter" or "Finished".
  description: string;
  away: NbaTeam;
  home: NbaTeam;
};

export type AppNotification = {
  id: number;
  kind:
    | 'media_tag'
    | 'guardian_request'
    | 'guardian_request_answered'
    | 'parent_invite'
    | 'parent_removed'
    | 'removed_by_player'
    | 'league_registered'
    | 'league_waitlisted'
    | 'league_let_in'
    | 'league_moved'
    | 'league_withdrawn'
    | 'team_placed'
    | 'team_moved'
    | 'team_unplaced'
    | 'team_coaching'
    | 'team_player_joined'
    | 'team_player_left'
    | 'team_invite'
    | 'team_invite_answered'
    | 'team_application'
    | 'team_application_answered'
    | 'team_event_added'
    | 'team_event_changed'
    | 'team_event_canceled'
    | 'team_media_submitted'
    | 'team_media_answered'
    | 'profile_photo_request'
    | 'profile_photo_answered'
    | 'junior_coach_request'
    | 'junior_coach_answered'
    | 'event_signup_canceled'
    | 'event_canceled'
    | 'event_restored'
    | 'event_changed'
    | 'event_ask'
    | 'event_ask_answered'
    | 'event_signed_up'
    | 'event_spot_canceled'
    | 'organization_staff'
    | 'organization_event_coaching'
    | 'team_chat_reported'
    | 'team_media_reported'
    | 'report_reviewed'
    | 'message_removed'
    | 'media_removed';
  read: boolean;
  createdAt: number;
  mediaTag: MediaTag | null;
  guardianRequest: GuardianRequest | null;
  parentInvite: ParentInviteNotice | null;
  parentRemoved: { youth: ApiUser; removedBy: ApiUser } | null;
  registration: RegistrationNotice | null;
  team: TeamNotice | null;
  oldTeam: TeamNotice | null;
  player: ApiUser | null;
  teamInvite: TeamInvite | null;
  teamApplication: TeamApplicationNotice | null;
  teamEvent: TeamEventNotice | null;
  // A change or cancellation of more than one event in this series, from teamEvent on.
  series: EventSeries | null;
  teamMedia: TeamMediaNotice | null;
  pendingPhoto: { id: number; status: 'pending' | 'approved' | 'declined' | 'replaced'; youth: ApiUser; photo: string } | null;
  juniorCoachRequest: { id: number; status: 'pending' | 'approved' | 'declined' | 'canceled'; youth: ApiUser } | null;
  coachEvent: CoachEventNotice | null;
  canceledSignup: CanceledSignup | null;
  eventAsk: EventAsk | null;
  // For event_signed_up, who did it: a parent, or the player. series is set when it was for every date of it, from coachEvent on.
  signedUpBy: ApiUser | null;
  // role is what you are there now: null once you're off its staff.
  organizationStaff: { organization: OrganizationRef; addedBy: ApiUser | null; role: OrganizationRole | null } | null;
  // A message in a conversation that was reported, or that EveryGameHQ removed. text is only for whoever sent it.
  chatMessage: { id: number; conversationId: number; team: { id: number; name: string } | null; sender: ApiUser | null; text: string } | null;
  // A photo or video of yours that EveryGameHQ removed.
  media: { id: number; kind: 'photo' | 'video'; caption: string } | null;
};

// Who a message is from: a coach, or an organization (sent by one of its admins). replyTo is who wrote it, to
// answer in Messages.
export type MessageSender = { name: string; coach: ApiUser | null; organization: OrganizationRef | null; replyTo: ApiUser | null };

// Which of the players coached in the last year a message is for. Ages are on the day it's sent; noAge includes
// players with no date of birth when an age is chosen. eventIds: only players who came to any of these events.
export type MessageFilters = {
  minAge?: number;
  maxAge?: number;
  noAge?: boolean;
  eventIds?: number[];
  players?: 'all' | 'youth' | 'adults';
};

// A message, or an invite to an event (event set, subject empty, text optional), from a coach or organization to the
// families of players they coached in the last year.
export type CoachMessage = {
  id: number;
  // How it was sent: by email, or as a message in Messages.
  via: MessageVia;
  subject: string;
  text: string;
  from: MessageSender;
  event: CoachEventNotice | null;
  // How many people got it.
  sentTo: number;
  createdAt: number;
  // null for a draft.
  sentAt: number | null;
  // Only for its sender: what adult players get instead of text, who it's for, and the event it invites to.
  adultText?: string;
  filters?: MessageFilters;
  eventId?: number | null;
};

// Who a message or invite would go to: each player coached in the last year, and who gets it for them (a youth's
// parents and guardians, or an adult player themselves). An empty to means nobody gets it for that player. people is
// each person it goes to, with their fill-ins (adult: an adult player, who gets the adult version), and fill the
// event's. noBirthDate: how many players the ages leave out for having no date of birth. notReached: by email, how many
// of the people won't get it, having turned off emails from coaches or not verified an email address; as a message, how
// many won't be told about it until they open EveryGameHQ (no phone app, emails about messages off, or they muted the
// conversation).
export type Audience = {
  players: { player: ApiUser; to: string[] }[];
  recipients: number;
  people: { name: string; adult: boolean; fill: Record<string, string> }[];
  fill: Record<string, string>;
  noBirthDate: number;
  notReached: number;
};

// What writing a message needs: the events it can invite to, the ones in the last year whose players it can be for,
// and how many more can be sent this week (nextAt: when the next one can, once the limit is reached). canMessage:
// whether it can be sent as a message in Messages, not only by email (not for organizations, or anyone EveryGameHQ
// stopped from messaging).
export type MessageBuilder = {
  upcoming: (CoachEventNotice & { minAge: number | null; maxAge: number | null })[];
  past: (CoachEventNotice & { minAge: number | null; maxAge: number | null })[];
  weeklyLimit: number;
  sentThisWeek: number;
  nextAt: number | null;
  canMessage: boolean;
};

// How a message from the Marketing page is sent: by email, or into each person's conversation with the coach in
// Messages.
export type MessageVia = 'email' | 'message';

// A message as written in the Message Builder. With draft, it's saved, not sent.
export type MessageDraft = {
  organizationId?: number;
  eventId?: number;
  via: MessageVia;
  subject: string;
  text: string;
  adultText: string;
  filters: MessageFilters;
  draft?: boolean;
};

// A coach or organization you stopped messages from: the ones they send as messages in EveryGameHQ, by email, or both.
export type BlockedSender = {
  id: number;
  name: string;
  coach: ApiUser | null;
  organization: OrganizationRef | null;
  messages: boolean;
  emails: boolean;
};

// The Contact Center: who can reach you, and how. players are you and your children, by id. Each sender can send
// messages and event invites about the players in players (coached in the last year), sees your email and phone on
// the rosters of teams, or both; stopped says which of theirs you stopped, as messages or by email. A league's admins see your email
// and phone for its players on a team, or ones you signed up.
export type ContactSender = {
  name: string;
  coach: ApiUser | null;
  organization: OrganizationRef | null;
  players: number[];
  teams: { id: number; name: string }[];
  stopped: { id: number; messages: boolean; emails: boolean } | null;
};
export type ContactCenter = {
  players: { id: number; firstName: string; you: boolean }[];
  senders: ContactSender[];
  leagues: { slug: string; name: string; players: number[] }[];
};

// What an email's stop link stops: messages from name, to the email or phone in to (partly hidden).
// via: which of the sender's this stops, the ones sent as messages or by email, or null for both.
export type StopInfo = { name: string; to: string | null; via: 'message' | 'email' | null; stopped: boolean };

// Why someone reports something (backend/moderation/reasons.py).
export type ReportReason = 'bullying' | 'not_for_kids' | 'spam' | 'safety' | 'other';
export const REPORT_REASONS: { key: ReportReason; label: string }[] = [
  { key: 'bullying', label: 'Bullying or harassment' },
  { key: 'not_for_kids', label: 'Not appropriate for kids' },
  { key: 'spam', label: 'Spam or a scam' },
  { key: 'safety', label: "Threatens someone's safety" },
  { key: 'other', label: 'Something else' },
];

// The Reports page, for EveryGameHQ staff (backend/moderation). People's active is whether their account is on.
export type StaffPerson = ApiUser & { active: boolean };

export type ReportedMedia = {
  id: number;
  kind: 'photo' | 'video';
  caption: string;
  // A link that shows it while it's hidden, for an hour.
  fileUrl: string;
  uploadedBy: StaffPerson;
  createdAt: number;
  deleted: boolean;
  tagged: ApiUser[];
  // The team page it was added to, if it was.
  team: { id: number; name: string } | null;
  reports: StaffReport[];
};

// reason is blank on reports made before people chose one; details are their own words.
export type StaffReport = { id: number; reportedBy: StaffPerson; reason: ReportReason | ''; reasonLabel: string | null; details: string; createdAt: number };

// A message as staff see it: what it said, even when it's removed or hidden.
export type StaffMessage = {
  id: number;
  sender: StaffPerson | null;
  // Sent for an organization, by sender, one of its admins.
  organization: OrganizationRef | null;
  text: string;
  isPoll: boolean;
  removed: boolean;
  hidden: boolean;
  createdAt: number;
};

export type ReportedMessage = StaffMessage & {
  conversation: { id: number; kind: ConversationKind; title: string; team: { id: number; name: string } | null };
  reports: StaffReport[];
};

// Someone reported from a conversation between two people, with the messages they sent there.
export type ReportedPerson = { id: number; person: StaffPerson; conversationId: number; report: StaffReport; messages: StaffMessage[] };

// Someone stopped from sending messages, and who stopped them.
export type MessagingBan = { id: number; person: StaffPerson; staff: ApiUser | null; createdAt: number };

// Something staff did, newest first.
export type StaffAction = {
  id: number;
  action: string;
  label: string;
  staff: ApiUser | null;
  person: StaffPerson | null;
  mediaId: number | null;
  messageId: number | null;
  createdAt: number;
};

export type ReportsPage = {
  photos: ReportedMedia[];
  messages: ReportedMessage[];
  people: ReportedPerson[];
  bans: MessagingBan[];
  done: StaffAction[];
  waiting: number;
};

// An account in staff's search results.
export type FoundAccount = StaffPerson & { email: string | null; phone: string | null; joinedAt: number };

// A report about something of theirs, or about them: a photo or video they added, a message they sent, or them.
export type AccountReport = {
  id: number;
  about: 'photo' | 'video' | 'message' | 'person';
  reason: string;
  reasonLabel: string | null;
  details: string;
  reportedBy: StaffPerson | null;
  createdAt: number;
  open: boolean;
};

type TeamRow = { id: number; name: string };

// Everything about an account, for EveryGameHQ staff (backend/moderation/accounts.py).
export type StaffAccountPage = {
  account: FoundAccount & {
    emailVerified: boolean;
    phoneVerified: boolean;
    birthDate: string | null;
    age: number | null;
    timezone: string | null;
    claimed: boolean;
    canRsvp: boolean;
    createdBy: StaffPerson | null;
    // Null when they haven't logged in since it started being kept.
    lastLogin: number | null;
    loggedIn: boolean;
    betaFeatures: string[];
    staff: boolean;
    djangoAdmin: boolean;
  };
  // Who turned it off, if it's off: themselves, a parent (byPerson), or EveryGameHQ.
  state: { on: boolean; by: 'self' | 'parent' | 'everygamehq' | null; byPerson?: StaffPerson | null; at: number | null; deleteAfter: number | null };
  ban: { staff: ApiUser | null; createdAt: number } | null;
  devices: { platform: string; addedAt: number; usedAt: number }[];
  calendarFeed: boolean;
  family: {
    parents: { person: StaffPerson; relationship: string | null }[];
    children: { person: StaffPerson; relationship: string | null }[];
    requests: { player: StaffPerson; parent: StaffPerson; createdAt: number }[];
  };
  teams: {
    playing: (TeamRow & { joinedAt: number; leftAt: number | null })[];
    running: (TeamRow & { role: string })[];
    past: (TeamRow & { role: string })[];
  };
  organizations: (TeamRow & { role: string })[];
  leagues: { slug: string; name: string }[];
  events: {
    coaching: number;
    coachingUpcoming: number;
    signups: number;
    recentSignups: { id: number; title: string; date: string; signedUpBy: StaffPerson }[];
    registrations: { league: string; season: string; division: string; status: string; createdAt: number }[];
  };
  photos: { uploaded: number; deleted: number; hidden: number; taggedIn: number };
  messages: { conversations: number; sent: number; removed: number; blocked: StaffPerson[]; blockedBy: StaffPerson[] };
  practice: { stats: number; practiceSessions: number; drillSessions: number };
  reports: AccountReport[];
  reportsMade: number;
  notifications: { total: number; unread: number };
  emails: { subject: string; type: string; status: string; error: string; sentAt: number }[];
  texts: { type: string; status: string; error: string; sentAt: number }[];
  staffActions: StaffAction[];
};

// Conversations between adults (backend/messaging): two people, a group, or a team's chat, whose members come from its
// roster. Youth are never in them.
export type ConversationKind = 'direct' | 'group' | 'team' | 'organization';

// The people, and organizations, you blocked in Messages.
export type MessageBlocks = { blocked: ApiUser[]; organizations: OrganizationRef[] };

// sender is null once their account is turned off or deleted. A removed message's text is empty.
export type ChatMessage = {
  id: number;
  conversationId: number;
  sender: ApiUser | null;
  text: string;
  removed: boolean;
  // Hidden from everyone while EveryGameHQ reviews it, after two people reported it.
  hidden: boolean;
  // Only in an opened conversation: whether you reported it, so it's only shown if you choose.
  youReported?: boolean;
  createdAt: number;
  // Whether it's a poll, whose question is its text. poll is only sent with an opened conversation's messages.
  hasPoll: boolean;
  poll?: ChatPoll | null;
  // Sent from the Marketing page to many families, each in their own conversation: who it's from, how many got it,
  // the event it invites to, and for whoever got it, whether they've stopped that coach's Marketing messages.
  marketing: { from: string; organizationId: number | null; sentTo: number; event: CoachEventNotice | null; stopped?: boolean } | null;
  // Sent for an organization, by sender, one of its admins, in a conversation between it and someone.
  organization: OrganizationRef | null;
};

// A question in a team's chat with one answer for each player on the team, given by the player or, for a youth, any of
// their parents and guardians. votedBy is who answered for them, when it wasn't them. yours: the players you answer
// for, and what each answered (null for not yet), while it's open.
export type ChatPoll = {
  id: number;
  options: { id: number; text: string; votes: { player: ApiUser; votedBy: ApiUser | null }[] }[];
  notVoted: ApiUser[];
  yours: { player: ApiUser; optionId: number | null }[];
  closesAt: number | null;
  closed: boolean;
  canClose: boolean;
};

// In a team's chat, who someone is there. Elsewhere role is null.
export type ChatRole = 'coach' | 'manager' | 'admin' | 'player' | 'family';

export type Conversation = {
  id: number;
  kind: ConversationKind;
  // What to call it: the other person, the group's name, "<player>'s parents and guardians", or the team's name.
  title: string;
  name: string;
  team: { id: number; name: string } | null;
  player: ApiUser | null;
  // For an organization and someone: the organization. asOrganization: whether you answer here for it, as one of its
  // admins, who all share the conversation.
  organization: OrganizationRef | null;
  asOrganization: boolean;
  coachesOnly: boolean;
  muted: boolean;
  unread: number;
  lastMessage: ChatMessage | null;
  lastMessageAt: number | null;
  canPost: boolean;
  // Why you can't post, when you can't.
  cantPost: string | null;
  // Only when it's opened: who's in it and the newest message each has seen, whether you choose who posts in a
  // team's chat and can remove anyone's message there, and for two people, whether you blocked the other (or for an
  // organization and you, whether you blocked the organization).
  members?: { user: ApiUser; role: ChatRole | null; roleLabel: string | null; lastRead: number }[];
  runsChat?: boolean;
  blocked?: boolean;
};

// An opened conversation: its newest messages, oldest first, and whether there are older ones (null when asking for
// new ones).
// changed: older messages removed, or whose polls were answered or closed, since the checkedAt sent as since.
export type ConversationPage = {
  conversation: Conversation;
  messages: ChatMessage[];
  more: boolean | null;
  changed: ChatMessage[];
  checkedAt: number;
};

// Who to message: people found by name, or the people in your team chats, with who they are on which team, and the
// youth whose parents and guardians you can message as a group.
export type MessagePeople = {
  people: { user: ApiUser; about: string[] }[];
  families?: { player: ApiUser; guardians: ApiUser[] }[];
};

// Starting a conversation: with one person, a group, or all of a youth's parents and guardians.
export type NewConversation = ({ userId: number } | { userIds: number[]; name?: string } | { playerId: number; name?: string }) & {
  text?: string;
};

// A youth asking a parent to RSVP answer for a team event, or to sign them up for a coach's event. over: the event
// was canceled or happened before anyone answered. answered: a parent answered on the event's page instead.
// confirmAge: approving confirms the youth's age fits the coach's event.
export type EventAsk = {
  id: number;
  status: 'pending' | 'approved' | 'declined' | 'canceled' | 'answered' | 'over';
  youth: ApiUser;
  answer: RsvpAnswer | null;
  teamEvent: TeamEventNotice | null;
  coachEvent: CoachEventNotice | null;
  confirmAge: boolean;
};

// A coach's event, as a notification about it shows it.
export type CoachEventNotice = {
  id: number;
  title: string;
  date: string;
  start: number;
  end: number;
  timezone: string;
  locationName: string;
  path: string;
  coachName: string;
  // For an organization's event, its name.
  organizationName: string | null;
};

// An invite to be a youth's parent, as shown on Notifications. id is null once it can't be answered.
export type ParentInviteNotice = {
  id: number | null;
  status: 'pending' | 'accepted' | 'declined' | 'expired';
  youth: ApiUser;
  invitedBy: ApiUser;
};

// Usernames and event link names, matching the server's rules.
export const USERNAME_RULES = '3 to 30 letters, numbers, underscores (_), or hyphens (-). No spaces.';
export const validUsername = (text: string) => /^[a-z0-9_-]{3,30}$/i.test(text);

// An event's page on the website: /event/<link name> if it has one, or /events/<id>.
export const eventPath = (event: Pick<CoachEvent, 'id' | 'slug'>) => (event.slug ? `/event/${event.slug}` : `/events/${event.id}`);

// Which page someone has, if any: a player page for players and youth, else a coach page for coaches. Both need a
// username.
export function pageRoleOf(user: ApiUser): PageRole | null {
  if (!user.username || !user.hasPage) return null;
  if (user.type === 'youth' || hasRole(user, 'player')) return 'player';
  return hasRole(user, 'coach') ? 'coach' : null;
}

export const personPath = (role: PageRole, username: string) => `/${role}/${username}`;

// The full link to someone's page, to share.
export const pagePath = (role: PageRole, username: string) => WEB_URL + personPath(role, username);

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

let token: string | null = null;
let onSignedOut = () => {};

export async function loadToken() {
  try {
    token = await AsyncStorage.getItem(TOKEN_KEY);
  } catch {
    token = null;
  }
  return token;
}

export async function saveToken(value: string | null) {
  token = value;
  try {
    if (value) await AsyncStorage.setItem(TOKEN_KEY, value);
    else await AsyncStorage.removeItem(TOKEN_KEY);
  } catch {
    // Still logged in for this visit.
  }
}

// While developing, the test coach from seed_test_users, logged in as when there's no saved session.
export const TEST_LOGIN = __DEV__ ? { identifier: 'coach@everygamehq.test', code: '000000' } : null;

// While developing, the accounts from seed_test_users, to switch between. They log in with TEST_LOGIN's code.
export const TEST_ACCOUNTS = __DEV__
  ? [
      { identifier: 'coach@everygamehq.test', label: 'Coach' },
      { identifier: 'coach2@everygamehq.test', label: 'Coach2' },
      { identifier: 'staff@everygamehq.test', label: 'Staff' },
      { identifier: 'parent@everygamehq.test', label: 'Parent' },
      { identifier: 'grandparent@everygamehq.test', label: 'Grandparent' },
      { identifier: 'kid@everygamehq.test', label: 'Youth' },
      { identifier: 'player@everygamehq.test', label: 'Player' },
      { identifier: 'parent2@everygamehq.test', label: 'Parent2' },
      { identifier: 'youth2@everygamehq.test', label: 'Youth2' },
      { identifier: 'parent3@everygamehq.test', label: 'Parent3' },
      { identifier: 'coachms@everygamehq.test', label: 'CoachMS' },
      { identifier: 'parentms@everygamehq.test', label: 'ParentMS' },
      { identifier: 'youthms@everygamehq.test', label: 'YouthMS' },
      { identifier: 'youthms2@everygamehq.test', label: 'YouthMS2' },
      { identifier: 'juniorcoach@everygamehq.test', label: 'JuniorCoach' },
    ]
  : [];

// Saves this device's time zone as where someone lives, for those who logged in before it was asked. It's only the
// default for what they set up, like a team, so it doesn't hold up loading.
function withTimezone(user: ApiUser) {
  const zone = deviceZone();
  if (user.timezone !== null || !zone) return user;
  api.setTimezone(zone).catch(() => {});
  return { ...user, timezone: zone };
}

// The saved login, checked with the server. While developing, logs in as the test account when there isn't one.
export async function restoreSession(): Promise<ApiUser | null> {
  if (await loadToken()) {
    try {
      return withTimezone(await api.me());
    } catch {
      // A rejected token is cleared by the API client; otherwise the server is unreachable, so log in again.
    }
  }
  if (TEST_LOGIN) {
    try {
      const session = await api.verifyCode(TEST_LOGIN.identifier, TEST_LOGIN.code);
      await saveToken(session.token);
      return session.user;
    } catch {
      // No test accounts on this server: run seed_test_users.
    }
  }
  return null;
}

// Called when the server stops accepting the saved token, e.g. after logging out on another device.
export function whenSignedOut(listener: () => void) {
  onSignedOut = listener;
}

async function call<T>(path: string, body?: unknown, method?: 'PUT' | 'PATCH' | 'DELETE'): Promise<T> {
  let res: Response;
  try {
    res = await fetch(API_URL + path, {
      method: method ?? (body === undefined ? 'GET' : 'POST'),
      // A file upload sets its own content type, with the boundary between its parts.
      headers: {
        ...(body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
        ...(token ? { Authorization: `Token ${token}` } : {}),
      },
      body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("Couldn't reach the server. Check your connection and try again.", 0);
  }
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (res.status === 401 && token) {
      await saveToken(null);
      onSignedOut();
    }
    throw new ApiError(data.error ?? data.detail ?? `Something went wrong (${res.status}).`, res.status);
  }
  return data as T;
}

// welcomeBack is set when logging in turned your account back on: whether it was going to be deleted.
type Session = { token: string; user: ApiUser; welcomeBack?: { wasDeleting: boolean } | null };

// Minutes after midnight in the coach's time zone: [[540, 720]] is 9 AM to noon.
// A third item names locations: [540, 720, [3, 5]] is 9 AM to noon at location 3 or 5.
export type TimeRange = [number, number] | [number, number, number[]];
export type Ranges = TimeRange[];

// A league's choices. Its sport is set by EveryGameHQ; its admins choose the rest.
export type TeamMode = 'league_teams' | 'applications';
export type DivisionMethod = 'age' | 'birth_year' | 'grade';
export type LeagueGender = 'male' | 'female' | 'coed';
export const TEAM_MODES: { key: TeamMode; label: string }[] = [
  { key: 'league_teams', label: 'The league makes the teams' },
  { key: 'applications', label: 'Teams apply to join' },
];
export const DIVISION_METHODS: { key: DivisionMethod; label: string }[] = [
  { key: 'age', label: 'Age on a cutoff date' },
  { key: 'birth_year', label: 'Birth year' },
  { key: 'grade', label: 'School grade' },
];
export type MembersSee = 'divisions' | 'teams' | 'rosters';
export const MEMBERS_SEE: { key: MembersSee; label: string }[] = [
  { key: 'divisions', label: 'Only the names of divisions' },
  { key: 'teams', label: 'Names of teams and coaches in all divisions' },
  { key: 'rosters', label: 'Names of teams, coaches, and players in all divisions' },
];
export const LEAGUE_GENDERS: { key: LeagueGender; label: string }[] = [
  { key: 'coed', label: 'Coed' },
  { key: 'male', label: 'Boys or men only' },
  { key: 'female', label: 'Girls or women only' },
];

// A group of players in a season, by ages, birth years, or grades from low to high (null leaves that end open).
export type Division = {
  id: number;
  name: string;
  low: number | null;
  high: number | null;
  // How many can join: players when the league makes the teams, or teams when teams apply. Null for no limit.
  spots: number | null;
  // Below zero when admins let in more than the spots.
  spotsLeft: number | null;
  // How many are waiting for a spot: players on the waitlist, or teams waiting for an answer when teams apply.
  waitlisted: number;
  // The teams playing in it, once announced or approved, as much as you see of them (see League.youSee): their names
  // and coaches, and with rosters, their players.
  teams: { id: number; name: string; coaches: ApiUser[]; players?: ApiUser[] }[];
  // What the league's admins chose: true or false, or null to follow the league.
  scoresSetting: boolean | null;
  standingsSetting: boolean | null;
  // What's actually shown.
  showScores: boolean;
  showStandings: boolean;
};

// Dates are YYYY-MM-DD.
export type Season = {
  id: number;
  name: string;
  startDate: string;
  endDate: string;
  registrationOpens: string | null;
  // The time sign-ups open on that date, in minutes after midnight in timezone, or null for the start of the day.
  registrationOpensAt: number | null;
  registrationCloses: string | null;
  // Where it plays, like America/Los_Angeles: what its sign-up dates and time are in. Kept with the season, so changing
  // the organization's time zone doesn't move it.
  timezone: string;
  // How players are put in its divisions. Fixed once it has divisions.
  divisionMethod: DivisionMethod;
  // The date ages are counted on, when divisions go by age.
  ageCutoff: string | null;
  // What signing up a player costs, in cents (US dollars); only shown, and paid outside EveryGameHQ. Null shows no
  // fee, and so does 0 unless showFree says to show "Free".
  registrationFee: number | null;
  showFree: boolean;
  registrationOpen: boolean;
  divisions: Division[];
};

export type League = {
  slug: string;
  name: string;
  description: string;
  // The photo at the top of its page, as a path on the API (use mediaUrl() to show it), or null.
  photo: string | null;
  sport: Sport;
  teamMode: TeamMode;
  gender: LeagueGender;
  showScores: boolean;
  showStandings: boolean;
  // What people in the league see of its teams. youSee is what you see: everything for its admins, membersSee for
  // people in the league, and only divisions for everyone else.
  membersSee: MembersSee;
  youSee: MembersSee;
  youRun: boolean;
  // The club or group that runs it, and its time zone, where the league's first season starts out.
  organization: OrganizationRef;
  timezone: string;
  seasons: Season[];
  // Logged in: who you can sign up (yourself if you play, and your children), and their sign-ups in this league.
  youCanRegister?: Registerable[];
  yourRegistrations?: Registration[];
};

export type OrganizationRef = { id: number; slug: string | null; name: string };

// An organization's public page: a club or rec department behind leagues, events like camps, and teams.
export type Organization = OrganizationRef & {
  description: string;
  // Where it is, like America/Chicago: its events' time zone, unless one is somewhere else.
  timezone: string;
  // The photo at the top of its page, as a path on the API (use mediaUrl() to show it), or null.
  photo: string | null;
  youRun: boolean;
  leagues: { slug: string; name: string; sport: Sport; photo: string | null }[];
  // Its upcoming events that aren't canceled.
  events: CoachEvent[];
  // Its teams outside any league. youCanOpen: whether you can see the team's page. Its admins also see archived ones.
  teams: { id: number; name: string; sport: Sport; youCanOpen: boolean; archived: boolean }[];
  // Only for its admins: who works for it.
  staff?: OrganizationStaff[];
};

// Admins run all of an organization, including its leagues. Coaches work its events and teams.
export type OrganizationRole = 'admin' | 'coach';
export const ORGANIZATION_ROLES: { key: OrganizationRole; label: string }[] = [
  { key: 'admin', label: 'Admin' },
  { key: 'coach', label: 'Coach' },
];
// isCoach: they have a coach account, so they can coach its events and teams.
export type OrganizationStaff = { id: number; user: ApiUser; role: OrganizationRole; email: string | null; phone: string | null; isCoach: boolean };
export type OrganizationSettings = Partial<Pick<Organization, 'name' | 'description' | 'timezone'>> & { slug?: string };

// /org/<link name>, or before it has one, /orgs/<id>.
export const organizationPath = (org: OrganizationRef) => (org.slug ? `/org/${org.slug}` : `/orgs/${org.id}`);

export type Registerable = { id: number; name: string; type: UserType; birthDate: string | null; isYou: boolean };

// A player signed up for a season. Admins also get what the player was placed by, the notes, and who signed them up.
export type Registration = {
  id: number;
  seasonId: number;
  divisionId: number;
  player: ApiUser;
  status: 'registered' | 'waitlisted';
  // 1 for the first on the waitlist; null when they aren't on it.
  waitlistPosition: number | null;
  createdAt: number;
  // The league's admins marked the registration fee paid. Payment happens outside EveryGameHQ.
  paid: boolean;
  birthDate?: string | null;
  grade?: number | null;
  gender?: 'male' | 'female' | null;
  notes?: string;
  registeredBy?: { name: string; email: string | null; phone: string | null };
};

export type RegistrationFields = {
  playerId: number;
  divisionId: number;
  birthDate?: string;
  grade?: number;
  gender?: 'male' | 'female';
  notes: string;
};

// Who runs a team.
export type TeamRole = 'head_coach' | 'assistant' | 'manager';
export const TEAM_ROLES: { key: TeamRole; label: string }[] = [
  { key: 'head_coach', label: 'Head coach' },
  { key: 'assistant', label: 'Assistant coach' },
  { key: 'manager', label: 'Team manager' },
];
export const teamRoleLabel = (role: TeamRole) => TEAM_ROLES.find((r) => r.key === role)!.label;

export type TeamStaff = { id: number; user: ApiUser; role: TeamRole; email?: string | null; phone?: string | null };

// A division's teams and sign-ups as its league's admins arrange them. Each player has their draft team (only admins
// see it) and the team last announced (everyone else sees it). changes counts what announcing would change.
export type BoardPlayer = Registration & { draftTeamId: number | null; teamId: number | null };
export type Board = {
  division: { id: number; name: string };
  teams: { id: number; name: string; announced: boolean; staff: TeamStaff[] }[];
  players: BoardPlayer[];
  changes: number;
};

export type Contact = { name: string; email: string | null; phone: string | null };

// A team's page. Coaches and league admins also get each player's contacts.
export type TeamPage = {
  id: number;
  name: string;
  // The photo at the top of its page, as a path on the API (use mediaUrl() to show it), or null.
  photo: string | null;
  sport: Sport;
  league: { slug: string; name: string } | null;
  season: string | null;
  division: string | null;
  announced: boolean;
  // photo is each one's profile picture as a path on the API (use mediaUrl() to show it), or null.
  staff: (TeamStaff & { photo: string | null })[];
  // canRemove: you can take them off (a head coach of a coach's own team), or take your own player off.
  roster: { id: number; player: ApiUser; photo: string | null; contacts?: Contact[]; canRemove?: boolean }[];
  youRunIt: boolean;
  // Whether you can change its name, coaches, and players: a league's admins, or a coach's own team's head coaches.
  youManage: boolean;
  // A coach's own team: where it plays, the leagues it plays in, its invites waiting for an answer (for families, just
  // their own), and, for its head coaches, its applications to leagues.
  independent?: boolean;
  // Archived by its head coaches: it stays as it was, but nothing about it changes and its events leave calendars.
  archived?: boolean;
  timezone?: string;
  playsIn?: TeamApplication[];
  invites?: TeamInvite[];
  applications?: TeamApplication[];
  // Whether anyone with the link sees its public page, and how much of its schedule that shows.
  publicPage: boolean;
  publicSchedule: PublicSchedule;
  // Whether you're in its chat, and how many of its messages are waiting for you.
  inChat: boolean;
  chatUnread: number;
};

// How much of a team's schedule its public page shows: none, days and times, or where too.
export type PublicSchedule = 'hidden' | 'times' | 'places';

// A team's public page, for anyone with the link who isn't on it: where it plays and its coaches, never its players.
export type PublicTeamPage = Pick<TeamPage, 'id' | 'name' | 'photo' | 'sport' | 'league' | 'season' | 'division'> & {
  publicView: true;
  archived: boolean;
  playsIn: Pick<TeamApplication, 'league' | 'season' | 'division'>[];
  // Without how to reach them.
  staff: (TeamStaff & { photo: string | null })[];
  publicSchedule: PublicSchedule;
};

// A coach asking a player to join their own team. A youth's family, or an adult player, answers.
export type TeamInvite = {
  id: number;
  status: 'pending' | 'accepted' | 'declined' | 'canceled';
  player: ApiUser;
  team: TeamNotice;
  invitedBy: ApiUser;
};

// A coach's own team asking to play in a league's division. League admins also get the team, its coaches, and roster.
export type TeamApplication = {
  id: number;
  status: 'pending' | 'approved' | 'declined' | 'withdrawn';
  league: { slug: string; name: string };
  season: string;
  divisionId: number;
  division: string;
  notes: string;
  createdAt: number;
  team?: { id: number; name: string; staff: TeamStaff[]; roster: { player: ApiUser; birthDate: string | null }[] };
};

// A practice, game, or other event on a team's schedule. Times are minutes after midnight where it happens.
export type TeamEventKind = 'practice' | 'game' | 'other';
export type RsvpAnswer = 'going' | 'maybe' | 'not_going';
export const RSVP_ANSWERS: { key: RsvpAnswer; label: string }[] = [
  { key: 'going', label: 'Going' },
  { key: 'maybe', label: 'Maybe' },
  { key: 'not_going', label: "Can't go" },
];
export type TeamEvent = {
  id: number;
  kind: TeamEventKind;
  title: string;
  date: string;
  start: number;
  end: number;
  // The time zone its times are in: the team's, or its own if it's somewhere else.
  timezone: string;
  // When players should be there, if before the start.
  arrive: number | null;
  locationName: string;
  address: string;
  opponent: string;
  homeAway: 'home' | 'away' | null;
  notes: string;
  canceled: boolean;
  // The series it was added in, to repeat.
  series: EventSeries | null;
  // Left out on a team's public page.
  counts?: Record<RsvpAnswer | 'none', number>;
  // Your players on the team and their answers. askParent: it's you, and your parents answer for you. asked: what
  // you asked them to answer, while you wait.
  yours: { player: ApiUser; answer: RsvpAnswer | null; askParent: boolean; asked: RsvpAnswer | null }[];
  // For whoever keeps the schedule: every player's answer.
  answers?: { player: ApiUser; answer: RsvpAnswer | null }[];
};
// A coach's day, for Home: the first day within a week with something they run on it, or a null date. Team events
// come with every player's answer.
export type CoachingDay = {
  date: string | null;
  events: CoachEvent[];
  teamEvents: (TeamEvent & {
    counts: Record<RsvpAnswer | 'none', number>;
    answers: { player: ApiUser; answer: RsvpAnswer | null }[];
    team: { id: number; name: string };
  })[];
};
export type Place = { name: string; address: string };
// timezone is where the team plays. places: for whoever keeps the schedule, their own coaching locations and places
// already on the team's schedule. savesPlaces: whether they can save a new place to their own locations, as coaches can.
// archived: the team is archived, so its schedule can't change and nobody answers for its events.
// On a team event's own page, events is just that event, and team says whose it is.
export type TeamSchedule = {
  youSchedule: boolean;
  archived: boolean;
  timezone: string;
  events: TeamEvent[];
  places?: Place[];
  savesPlaces?: boolean;
  team?: { id: number; name: string };
};
// timezone is where it happens; null is the team's.
export type TeamEventFields = Pick<
  TeamEvent,
  'kind' | 'title' | 'date' | 'start' | 'end' | 'arrive' | 'locationName' | 'address' | 'opponent' | 'homeAway' | 'notes'
> & { timezone: string | null; repeat?: Repeat; saveLocation?: boolean };

// Like "Practice", "Game vs. Lincoln (away)", or an event's title.
export function teamEventName(e: Pick<TeamEvent, 'kind' | 'title' | 'opponent' | 'homeAway'>) {
  if (e.kind === 'game') {
    const where = e.homeAway ? ` (${e.homeAway})` : '';
    return e.opponent ? `Game vs. ${e.opponent}${where}` : `Game${where}`;
  }
  return e.title || (e.kind === 'practice' ? 'Practice' : 'Event');
}

// An event as a notification shows it, with its series if it was added to repeat.
export type TeamEventNotice = Pick<TeamEvent, 'id' | 'kind' | 'title' | 'date' | 'start' | 'end' | 'timezone' | 'locationName' | 'opponent' | 'homeAway' | 'canceled' | 'series'> & {
  team: TeamNotice;
};

// How events added together repeat: every day, or every week on some weekdays (0 is Monday), through until.
export type Repeat = { every: 'day' | 'week'; weekdays: number[]; until: string };
// signup, for a coach's events: whether people sign up for each date on its own, or for every date at once, like a
// camp.
export type EventSeries = Repeat & { id: number; signup: 'each' | 'all' };

// Which events in a series a change or cancellation is for: just the one, it and the ones after, or all of them
// (that haven't started or been canceled).
export type Apply = 'one' | 'following' | 'all';
export const APPLY_OPTIONS: { key: Apply; label: string }[] = [
  { key: 'one', label: 'Just this one' },
  { key: 'following', label: 'This and the ones after' },
  { key: 'all', label: 'All of them' },
];

const WEEKDAY_NAMES = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

// Like "every day" or "every Monday and Wednesday".
export function repeatLabel({ every, weekdays }: Pick<Repeat, 'every' | 'weekdays'>) {
  if (every === 'day') return 'every day';
  const names = weekdays.map((d) => WEEKDAY_NAMES[d]);
  return `every ${names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}` : names[0] ?? 'week'}`;
}

// A photo or video on a team's page. Ones waiting for approval are seen by the team's coaches and whoever added them.
export type TeamMediaPost = { id: number; status: 'pending' | 'approved' | 'declined'; media: Media; postedBy: ApiUser; canRemove: boolean };
// A team's Photos section: whether you approve its photos, and whether you can add one.
export type TeamMediaPage = { youApprove: boolean; youCanAdd: boolean; media: TeamMediaPost[] };
// A team photo as a notification shows it.
export type TeamMediaNotice = { id: number; status: TeamMediaPost['status']; team: TeamNotice; media: Media };

// An application as a notification shows it.
export type TeamApplicationNotice = Pick<TeamApplication, 'id' | 'status' | 'league' | 'season' | 'division'> & { team: TeamNotice };

// One of your teams: one you help run (yourRole), or one you or your child (player) play on.
export type MyTeam = Pick<TeamPage, 'id' | 'name' | 'sport' | 'league' | 'season' | 'division'> & {
  yourRole: TeamRole | null;
  player: ApiUser | null;
  archived: boolean;
};

// A team as a notification shows it.
export type TeamNotice = { id: number; name: string; league: { slug: string; name: string } | null; division: string | null; coaches: ApiUser[] };

export const teamPath = (id: number) => `/team/${id}`;
// A team event's own page.
export const teamEventPath = (id: number) => `/team-event/${id}`;

// A registration as a notification shows it.
export type RegistrationNotice = {
  id: number;
  status: 'registered' | 'waitlisted' | 'withdrawn';
  waitlistPosition: number | null;
  player: ApiUser;
  league: { slug: string; name: string };
  season: string;
  division: string;
};

export type LeagueSettings = Partial<Pick<League, 'name' | 'slug' | 'description' | 'membersSee' | 'teamMode' | 'gender' | 'showScores' | 'showStandings'>>;
export type SeasonFields = Pick<
  Season,
  | 'name'
  | 'startDate'
  | 'endDate'
  | 'timezone'
  | 'registrationOpens'
  | 'registrationOpensAt'
  | 'registrationCloses'
  | 'divisionMethod'
  | 'ageCutoff'
  | 'registrationFee'
  | 'showFree'
>;
export type DivisionFields = {
  name: string;
  low: number | null;
  high: number | null;
  spots: number | null;
  showScores: boolean | null;
  showStandings: boolean | null;
};

// Like "12 spots left", "3 team spots left", "Full · 4 on the waitlist", or "Full · 2 teams waiting". Null when
// there's no limit.
export function divisionSpotsLabel(teamMode: TeamMode, d: Pick<Division, 'spotsLeft' | 'waitlisted'>) {
  if (d.spotsLeft === null) return null;
  if (d.spotsLeft <= 0 && teamMode === 'applications' && d.waitlisted) {
    return `Full · ${d.waitlisted} ${d.waitlisted === 1 ? 'team' : 'teams'} waiting`;
  }
  if (d.spotsLeft <= 0) return d.waitlisted ? `Full · ${d.waitlisted} on the waitlist` : 'Full';
  const kind = teamMode === 'applications' ? 'team ' : '';
  return `${d.spotsLeft} ${kind}${d.spotsLeft === 1 ? 'spot' : 'spots'} left`;
}

// What a player is placed by, matching the server: their age on the season's cutoff date, their birth year, or
// their grade. Null when it isn't known yet.
export function placementValue(method: DivisionMethod, season: Pick<Season, 'ageCutoff'>, birthDate: string | null, grade: number | null) {
  if (method === 'grade') return grade;
  if (!birthDate) return null;
  if (method === 'birth_year') return Number(birthDate.slice(0, 4));
  return season.ageCutoff ? ageOn(birthDate, new Date(`${season.ageCutoff}T12:00:00`)) : null;
}

export const fitsDivision = (d: Pick<Division, 'low' | 'high'>, value: number) =>
  (d.low === null || value >= d.low) && (d.high === null || value <= d.high);

export const leaguePath = (slug: string) => `/league/${slug}`;

// After opening a league by a link name it had before being renamed, shows its current address instead.
export function showCurrentLeagueAddress(opened: string, league: { slug: string }, suffix = '') {
  if (opened.toLowerCase() !== league.slug && Platform.OS === 'web') {
    window.history.replaceState(null, '', leaguePath(league.slug) + suffix);
  }
}

const MONTH_NAMES = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

// Like "Jan 9, 2027".
export function mediumDate(iso: string) {
  const [year, month, day] = iso.split('-').map(Number);
  return `${MONTH_NAMES[month - 1]} ${day}, ${year}`;
}

// Grade 0 is kindergarten.
export const gradeLabel = (grade: number) => (grade === 0 ? 'K' : String(grade));

// Who a division is for, like "Ages 10–11 on Aug 31, 2026", "Born 2014–2015", or "Grades K–2".
export function divisionRange(method: DivisionMethod, season: Pick<Season, 'ageCutoff'>, d: Pick<Division, 'low' | 'high'>) {
  const { low, high } = d;
  if (low === null && high === null) return 'Open to all';
  if (method === 'birth_year') {
    if (low !== null && high !== null) return low === high ? `Born in ${low}` : `Born ${low}–${high}`;
    return low !== null ? `Born in ${low} or later` : `Born in ${high} or earlier`;
  }
  const show = method === 'grade' ? gradeLabel : String;
  const [one, many] = method === 'grade' ? ['Grade', 'Grades'] : ['Age', 'Ages'];
  let range;
  if (low !== null && high !== null) range = low === high ? `${one} ${show(low)}` : `${many} ${show(low)}–${show(high)}`;
  else if (low !== null) range = `${many} ${show(low)} and up`;
  else range = `${many} ${show(high!)} and under`;
  return method === 'age' && season.ageCutoff ? `${range} on ${mediumDate(season.ageCutoff)}` : range;
}

// sport is the one they coach there: one of the coach's sports.
// color is how its times show on the coach's hours, like #2a78d6.
// Where something is on the map.
export type MapPoint = { latitude: number; longitude: number };

// A place or address matching what someone typed: main is its name or street address, secondary the rest.
export type PlaceSuggestion = { placeId: string; text: string; main: string; secondary: string | null };

// sports are the ones coached there, at least one; its hours are for all of them.
export type CoachLocation = { id: number; name: string; address: string; sports: Sport[]; color: string; archived: boolean };

export type CoachEvent = {
  id: number;
  title: string;
  // The "Link name": optional, unique across the site. The event's page is /event/<slug> instead of /events/<id>.
  slug: string | null;
  description: string;
  date: string;
  start: number;
  end: number;
  // The time zone its times are in: the coach's, or its own if it's somewhere else.
  timezone: string;
  locationId: number;
  locationName: string;
  locationAddress: string;
  // What it's for: one of its location's sports when it was made or last changed.
  sport: Sport;
  // How many people can come; null for no limit.
  capacity: number | null;
  // Spots held for people who aren't on EveryGameHQ.
  reserved: number;
  // Ages allowed on the event's date; either can be null.
  minAge: number | null;
  maxAge: number | null;
  // What each person pays, in cents (US dollars), for each date of a series; only shown, and paid outside
  // EveryGameHQ. Null shows no price, and so does 0 unless showFree says to show "Free".
  price: number | null;
  showFree: boolean;
  taken: number;
  // Spots left; null for no limit.
  available: number | null;
  status: 'open' | 'full' | 'canceled';
  // The coach canceled it: it stays on calendars, crossed out. canceledAt is in milliseconds.
  canceled: boolean;
  canceledAt: number | null;
  // The website page where people sign up; null if the server doesn't know the website's address.
  signupUrl: string | null;
  // The series it was added in, to repeat.
  series: EventSeries | null;
  // For an organization's event: the organization, which runs it, and the coaches working it. Null for a coach's own.
  organization: OrganizationRef | null;
  coach?: ApiUser;
  otherCoaches?: ApiUser[];
  // Only for whoever runs it, and the coaches working it: who's signed up, whose sign-ups were canceled, and whether it can still be deleted (nobody
  // ever signed up) rather than canceled.
  signups?: EventSignup[];
  cancellations?: CanceledSignup[];
  canDelete?: boolean;
};

// paid: whoever runs the event marked them paid. Payment happens outside EveryGameHQ.
export type EventSignup = { id: number; personId: number; name: string; signedUpBy: string; paid: boolean };

// A sign-up someone canceled, or whoever runs the event removed (removed). paid: they'd been marked paid. byYou: you
// canceled it. Times are in milliseconds.
export type CanceledSignup = {
  id: number;
  personId: number;
  name: string;
  signedUpBy: string;
  signedUpAt: number;
  canceledBy: string;
  removed: boolean;
  paid: boolean;
  byYou: boolean;
  canceledAt: number;
};

export type EventFields = Pick<
  CoachEvent,
  'title' | 'slug' | 'description' | 'date' | 'start' | 'end' | 'capacity' | 'reserved' | 'minAge' | 'maxAge' | 'price' | 'showFree'
> & { timezone: string | null; sport?: Sport; travelOk?: boolean; repeat?: Repeat & { signup: EventSeries['signup'] } } &
  // One of the coach's (or organization's) locations, or a new place, which is added to them unless save is false.
  ({ locationId: number } | { newLocation: { name: string; address: string; sports?: Sport[]; save?: boolean } & Partial<MapPoint> });

// An organization's event: at one of its locations (or a new place, added to them unless save is false), run by one of
// its coaches, with others helping.
export type OrganizationEventFields = EventFields & { coachId: number; otherCoachIds: number[] };

// The event as its sign-up page shows it. people is who the logged-in user can sign up.
export type EventPage = CoachEvent & {
  coachName: string;
  past: boolean;
  // Sign-ups close when it starts, or for a series signed up for at once, when its first date does.
  started: boolean;
  // For one in a series: every date of it.
  seriesDates: { id: number; date: string; start: number; end: number; canceled: boolean; path: string }[];
  // You can edit it: its coach, or for an organization's event, the organization's admins.
  youRun: boolean;
  // askParent: it's you, and your parents sign you up. asked: you asked them to, and are waiting. paid: whoever runs
  // it marked them paid; null when they aren't signed up.
  people?: {
    id: number;
    name: string;
    isYou: boolean;
    age: number | null;
    signupId: number | null;
    paid: boolean | null;
    askParent: boolean;
    asked: boolean;
  }[];
};

// An event on your own calendar. people is who's going: you, or youth players you're a parent of.
export type MyEvent = CoachEvent & {
  coachName: string;
  people: { id: number; name: string; isYou: boolean; signupId: number; paid: boolean }[];
};

export type CoachSchedule = {
  timezone: string;
  // Monday is "0", Sunday is "6".
  weekly: Record<string, Ranges>;
  daysOff: string[];
  // Minutes to get between two of their locations, either way: [locationId, locationId, minutes], smaller id first.
  travel: [number, number, number][];
};

// The time to get from one of a coach's events to the next one somewhere else, from when the first ends. tooClose
// says the next one starts before they'd get there.
export type TravelBlock = { start: number; end: number; minutes: number; fromId: number; toId: number; tooClose: boolean };

export type ScheduleTimes = { start: number; end: number; day: number; days: number };

// A coach's date. events are the ones they run. teamEvents are the practices, games, and other events of the teams
// they run, and of the teams they and their children play on, canceled ones included. signedUp are the events they and
// their children signed up for. Only events they run, and their teams' that aren't canceled, take time out of ranges.
// Each keeps its own times, and scheduleTimes are those in the coach's time zone, on this date: the same unless it's
// somewhere else. One on more than one date there is listed on each, as day 2 of 3 and so on, with its times that
// date: from 0 after the first, and to 1440 before the last.
export type CalendarDay = {
  date: string;
  ranges: Ranges;
  // The ranges with time taken out to get to and from their events somewhere else: when they can really be booked.
  openRanges: Ranges;
  travel: TravelBlock[];
  holiday: string | null;
  changed: boolean;
  events: (CoachEvent & { scheduleTimes: ScheduleTimes })[];
  teamEvents: (MyTeamEvent & { scheduleTimes: ScheduleTimes & { arrive: number | null } })[];
  signedUp: (MyEvent & { scheduleTimes: ScheduleTimes })[];
};

// A team's event as a calendar shows it.
export type CalendarTeamEvent = Pick<
  TeamEvent,
  'id' | 'kind' | 'title' | 'date' | 'start' | 'end' | 'timezone' | 'arrive' | 'locationName' | 'address' | 'opponent' | 'homeAway' | 'canceled'
> & { team: { id: number; name: string } };

// people is who on the team is yours (you, or your children); youRun says you're one of its coaches or its manager.
export type MyTeamEvent = CalendarTeamEvent & { people: { id: number; name: string; isYou: boolean }[]; youRun: boolean };

export type MySchedule = { events: MyEvent[]; teamEvents: MyTeamEvent[] };

// A calendar feed: the secret link calendar apps subscribe to, and when one last checked it (milliseconds), or null.
// apps: when each calendar app last checked this link, in the last 30 days, most recent first.
export type CalendarFeedApp = 'google' | 'apple' | 'outlook' | 'other';
export type CalendarFeed = {
  url: string;
  lastFetched: number | null;
  apps: { app: CalendarFeedApp; lastFetched: number }[];
  sportEmoji: boolean;
};

export type HolidayOption = {
  key: string;
  name: string;
  group: 'public' | 'federal' | 'other';
  dates: string[];
  // The festival this goes with, like Chol HaMoed with Passover. It can only be taken off along with it.
  partOf: string | null;
};

export type NewAccount = {
  firstName: string;
  lastName: string;
  roles: Role[];
  phone: string;
  // Only from a parent invite sent by email, so the account keeps that address.
  email?: string;
  // YYYY-MM-DD.
  birthDate: string;
};

const photoPath = (userId?: number) => `/api/auth/photo/${userId === undefined ? '' : `?userId=${userId}`}`;

type SyncResponse ={ cursor: number; changes: SyncData; rejected: Rejected[] };

// How someone is told about notifications outside EveryGameHQ (backend/accounts/notify.py). Everything is on the
// Notifications page either way.
export type NotificationCategory = {
  key: string;
  label: string;
  about: string;
  // Whether it's emailed.
  email: boolean;
  // Null for categories that are never texted.
  text: boolean | null;
  // Whether it's pushed to their phones with the app.
  push: boolean;
};
// When texts wait until morning, in minutes after midnight where they live. One that ends before it starts runs
// overnight. weekend: other times for Friday and Saturday nights. urgent: news about an event starting before they
// end, or within 2 hours after, is texted anyway.
export type SilentHours = { start: number; end: number; weekend: { start: number; end: number } | null; urgent: boolean };
export type NotificationSettings = {
  firstName: string;
  categories: NotificationCategory[];
  silentHours: SilentHours | null;
  timezone: string;
  // False for a youth looking at their own: their parents choose.
  canChange: boolean;
  email: string | null;
  emailVerified: boolean;
  phone: string | null;
  phoneVerified: boolean;
  // How many phones get their pushes.
  pushDevices: number;
};
export type NotificationSettingsChange = {
  notifications?: { email?: Record<string, boolean>; text?: Record<string, boolean>; push?: Record<string, boolean> };
  silentHours?: SilentHours | null;
};
const notificationSettingsPath = (youthId?: number) =>
  youthId ? `/api/auth/youth/${youthId}/notification-settings/` : '/api/auth/notification-settings/';
const deactivationPath = (youthId?: number) => (youthId ? `/api/auth/youth/${youthId}/deactivation/` : '/api/auth/deactivation/');

export const api = {
  // Signing up texts a login code to the phone; verifyCode with it finishes signing up.
  register: (account: NewAccount) => call<{ detail: string; identifier: string }>('/api/auth/register/', account),
  // Sends a login code to an email or phone number.
  requestCode: (identifier: string) => call<{ detail: string }>('/api/auth/code/', { identifier }),
  // timezone: the device's, which becomes where they live if it isn't known yet.
  verifyCode: (identifier: string, code: string) => call<Session>('/api/auth/code/verify/', { identifier, code, timezone: deviceZone() }),
  // A one-time login link a parent made for their youth player.
  redeemLoginLink: (token: string) => call<Session>('/api/auth/login-links/use/', { token, timezone: deviceZone() }),
  me: () => call<ApiUser>('/api/auth/me/'),
  setTimezone: (timezone: string) => call<ApiUser>('/api/auth/me/', { timezone }, 'PUT'),
  setCalendarColors: (calendarColors: CalendarColors) => call<ApiUser>('/api/auth/me/', { calendarColors }, 'PUT'),
  setCoachPageContact: (shown: { coachPageEmail: boolean; coachPagePhone: boolean }) => call<ApiUser>('/api/auth/me/', shown, 'PUT'),
  // Yours, or with a youth's id, your child's.
  notificationSettings: (youthId?: number) => call<NotificationSettings>(notificationSettingsPath(youthId)),
  saveNotificationSettings: (changes: NotificationSettingsChange, youthId?: number) =>
    call<NotificationSettings>(notificationSettingsPath(youthId), changes, 'PUT'),
  // Yours, or with a youth's id, your child's: what turning it off would do, and turning it off, to be deleted later or
  // not. You turn yours back on by logging in; parents turn a youth's back on.
  accountDeactivation: (youthId?: number) => call<AccountDeactivation>(deactivationPath(youthId)),
  deactivateAccount: (deleteLater: boolean, youthId?: number) => call<void>(deactivationPath(youthId), { delete: deleteLater }),
  reactivateYouth: (youthId: number) => call<ApiUser>(`/api/auth/youth/${youthId}/reactivation/`, {}),
  // Once, on an adult account made before everyone was asked for a date of birth.
  setBirthDate: (birthDate: string) => call<ApiUser>('/api/auth/me/', { birthDate }, 'PUT'),
  // Your profile picture as a data URI, or null. With a userId, your child's, if they're a youth.
  photo: (userId?: number) => call<{ photo: string | null }>(photoPath(userId)),
  // A youth's own new picture waits for a parent: waiting is true, and photo is still their current one.
  setPhoto: (photo: FormData, userId?: number) => call<{ photo: string | null; waiting?: boolean }>(photoPath(userId), photo, 'PUT'),
  answerPhotoRequest: (id: number, answer: 'approve' | 'decline') => call<unknown>(`/api/auth/photo-requests/${id}/`, { answer }),
  askJuniorCoach: () => call<ApiUser>('/api/auth/junior-coach/', {}),
  // Turns Junior Coach off, or takes back the request: your own, or with userId, your child's.
  stopJuniorCoach: (userId?: number) =>
    call<ApiUser>(`/api/auth/junior-coach/${userId === undefined ? '' : `?userId=${userId}`}`, undefined, 'DELETE'),
  answerJuniorCoachRequest: (id: number, answer: 'approve' | 'decline') => call<unknown>(`/api/auth/junior-coach-requests/${id}/`, { answer }),
  answerEventAsk: (id: number, answer: 'approve' | 'decline') => call<EventAsk>(`/api/auth/event-asks/${id}/`, { answer }),
  removePhoto: (userId?: number) => call<{ photo: string | null }>(photoPath(userId), undefined, 'DELETE'),
  changeAccountType: (roles: Role[]) => call<ApiUser>('/api/auth/account-type/', { roles }),
  verifyEmailStart: () => call<{ detail: string }>('/api/auth/verify-email/start/', {}),
  verifyEmailConfirm: (code: string) => call<ApiUser>('/api/auth/verify-email/confirm/', { code }),
  // Logging out also stops pushes to all of your phones.
  logout: () => call<void>('/api/auth/logout/', {}),
  // This phone's push token, once they let the app send notifications.
  addPushDevice: (token: string, platform: string) => call<void>('/api/auth/push-devices/', { token, platform }),
  // Everything this user can see. The website keeps nothing between visits, so it always asks from the start.
  load: () => call<SyncResponse>('/api/sync/', { cursor: 0, changes: {} }),
  // Saves changes and answers with everything this user can see, as saved.
  save: (changes: Partial<Record<'users' | 'links' | 'practiceLocations' | 'practiceSessions' | 'drillSessions', object[]>>) => call<SyncResponse>('/api/sync/', { cursor: 0, changes }),
  // Accounts can only be made online, so a youth gets their id from the server right away.
  // Only parents and guardians add youth. relationship: how they're related to them.
  addYouth: (fields: YouthFields, relationship?: Relationship) =>
    call<{ user: ApiUser; link: ApiLink }>('/api/auth/youth/', { ...fields, relationship }),
  // Invites, or invites again, a youth's parent or guardian at one address.
  // With no relationship, sending again keeps the one chosen before.
  inviteParent: (youthId: number, address: { email: string } | { phone: string }, relationship?: Relationship) =>
    call<{ detail?: string; phone?: string; message?: string; url?: string }>('/api/auth/parent-invites/', {
      youthId,
      ...address,
      ...(relationship && { relationship }),
    }),
  parentInvites: (youthId: number) => call<{ invites: ParentInvite[] }>(`/api/auth/youth/${youthId}/parent-invites/`),
  cancelParentInvite: (id: number) => call<void>(`/api/auth/parent-invites/${id}/cancel/`, {}),
  inviteInfo: (inviteToken: string) => call<InviteInfo>('/api/auth/parent-invites/info/', { token: inviteToken }),
  acceptInvite: (inviteToken: string) => call<{ youth: ApiUser }>('/api/auth/parent-invites/accept/', { token: inviteToken }),
  answerParentInvite: (id: number, answer: 'accept' | 'decline') =>
    call<{ youth: ApiUser }>(`/api/auth/parent-invites/${id}/`, { answer }),
  coachSchedule: () => call<CoachSchedule>('/api/coach-schedule/'),
  saveCoachSchedule: (changes: Partial<CoachSchedule>) => call<CoachSchedule>('/api/coach-schedule/', changes, 'PUT'),
  coachScheduleCalendar: (start: string, days: number) =>
    call<{ timezone: string; days: CalendarDay[] }>(`/api/coach-schedule/calendar/?start=${start}&days=${days}`),
  setDateHours: (date: string, ranges: Ranges) => call<CalendarDay>(`/api/coach-schedule/dates/${date}/`, { ranges }, 'PUT'),
  clearDateHours: (date: string) => call<CalendarDay>(`/api/coach-schedule/dates/${date}/`, undefined, 'DELETE'),
  locations: () => call<CoachLocation[]>('/api/locations/'),
  // Google Maps' driving time between each pair of your locations with addresses, as [locationId, locationId, minutes].
  // available is false when the server can't ask Google Maps.
  // Places and addresses matching what's typed, from Google Maps, and the full address of the one picked with where it
  // is. Both carry the same session token, so Google bills the typing and the pick as one lookup. available is false
  // without Google Maps. Suggestions favor places near your locations (or organizationId's, when adding one for it), or
  // with none on the map, in region, a country like US.
  placeSuggestions: (input: string, session: string, region: string | null, organizationId?: number) =>
    call<{ available: boolean; suggestions: PlaceSuggestion[] }>(
      `/api/places/autocomplete/?${new URLSearchParams({
        input,
        session,
        ...(region && { region }),
        ...(organizationId && { organization: String(organizationId) }),
      })}`,
    ),
  placeAddress: (placeId: string, session: string) =>
    call<{ address: string; latitude: number | null; longitude: number | null }>(
      `/api/places/${encodeURIComponent(placeId)}/?session=${encodeURIComponent(session)}`,
    ),
  travelSuggestions: () => call<{ available: boolean; suggestions: [number, number, number][] }>('/api/locations/travel-suggestions/'),
  // point: where an address picked from Google Maps' suggestions is, saved with it.
  addLocation: (name: string, address: string, sports: Sport[], color: string, point?: MapPoint | null) =>
    call<CoachLocation>('/api/locations/', { name, address, sports, color, ...point }),
  editLocation: (id: number, name: string, address: string, sports: Sport[], color: string, point?: MapPoint | null) =>
    call<CoachLocation>(`/api/locations/${id}/`, { name, address, sports, color, ...point }, 'PUT'),
  removeLocation: (id: number) => call<void>(`/api/locations/${id}/`, undefined, 'DELETE'),
  league: (slug: string) => call<League>(`/api/leagues/${encodeURIComponent(slug)}/`),
  updateLeague: (slug: string, settings: LeagueSettings) => call<League>(`/api/leagues/${encodeURIComponent(slug)}/`, settings, 'PUT'),
  setLeaguePhoto: (slug: string, photo: FormData) => call<{ photo: string | null }>(`/api/leagues/${encodeURIComponent(slug)}/photo/`, photo, 'PUT'),
  removeLeaguePhoto: (slug: string) => call<{ photo: string | null }>(`/api/leagues/${encodeURIComponent(slug)}/photo/`, undefined, 'DELETE'),
  addSeason: (slug: string, fields: SeasonFields) => call<Season>(`/api/leagues/${encodeURIComponent(slug)}/seasons/`, fields),
  editSeason: (id: number, fields: SeasonFields) => call<Season>(`/api/seasons/${id}/`, fields, 'PUT'),
  removeSeason: (id: number) => call<void>(`/api/seasons/${id}/`, undefined, 'DELETE'),
  addDivision: (seasonId: number, fields: DivisionFields) => call<Division>(`/api/seasons/${seasonId}/divisions/`, fields),
  editDivision: (id: number, fields: DivisionFields) => call<Division>(`/api/divisions/${id}/`, fields, 'PUT'),
  removeDivision: (id: number) => call<void>(`/api/divisions/${id}/`, undefined, 'DELETE'),
  signUpForSeason: (seasonId: number, fields: RegistrationFields) => call<Registration>(`/api/seasons/${seasonId}/registrations/`, fields),
  registrations: (seasonId: number) => call<Registration[]>(`/api/seasons/${seasonId}/registrations/`),
  updateRegistration: (id: number, fields: { divisionId?: number; status?: 'registered'; paid?: boolean }) =>
    call<Registration>(`/api/registrations/${id}/`, fields, 'PUT'),
  withdrawRegistration: (id: number) => call<void>(`/api/registrations/${id}/`, undefined, 'DELETE'),
  board: (divisionId: number) => call<Board>(`/api/divisions/${divisionId}/board/`),
  addTeam: (divisionId: number, name: string) => call<Board>(`/api/divisions/${divisionId}/teams/`, { name }),
  renameTeam: (id: number, name: string) => call<Board>(`/api/teams/${id}/`, { name }, 'PUT'),
  removeTeam: (id: number) => call<void>(`/api/teams/${id}/`, undefined, 'DELETE'),
  addTeamStaff: (teamId: number, identifier: string, role: TeamRole) => call<Board>(`/api/teams/${teamId}/staff/`, { identifier, role }),
  removeTeamStaff: (id: number) => call<Board>(`/api/team-staff/${id}/`, undefined, 'DELETE'),
  placePlayer: (registrationId: number, teamId: number | null) => call<Board>(`/api/registrations/${registrationId}/placement/`, { teamId }, 'PUT'),
  announceDivision: (divisionId: number) => call<Board & { announced: number }>(`/api/divisions/${divisionId}/announce/`, {}),
  // The team's page, or its public page for anyone not on it, if it has one.
  team: (id: number) => call<TeamPage | PublicTeamPage>(`/api/teams/${id}/`),
  setTeamPublic: (id: number, settings: { publicPage: boolean; publicSchedule: PublicSchedule }) =>
    call<TeamPage>(`/api/teams/${id}/public/`, settings, 'PUT'),
  setTeamPhoto: (id: number, photo: FormData) => call<{ photo: string | null }>(`/api/teams/${id}/photo/`, photo, 'PUT'),
  removeTeamPhoto: (id: number) => call<{ photo: string | null }>(`/api/teams/${id}/photo/`, undefined, 'DELETE'),
  myTeams: () => call<MyTeam[]>('/api/teams/'),
  createTeam: (name: string, sport: Sport) => call<TeamPage>('/api/teams/', { name, sport }),
  // The same changes as a league's, for a coach's own team, which answer with the team's page.
  // A coach's own team's coaches and team manager change its name and where it plays.
  updateOwnTeam: (id: number, settings: { name: string; timezone: string }) => call<TeamPage>(`/api/teams/${id}/`, settings, 'PUT'),
  // A coach's own team's head coaches archive it, and unarchive it.
  archiveTeam: (id: number) => call<TeamPage>(`/api/teams/${id}/archive/`, {}),
  unarchiveTeam: (id: number) => call<TeamPage>(`/api/teams/${id}/archive/`, undefined, 'DELETE'),
  addOwnTeamStaff: (teamId: number, identifier: string, role: TeamRole) => call<TeamPage>(`/api/teams/${teamId}/staff/`, { identifier, role }),
  removeOwnTeamStaff: (id: number) => call<TeamPage>(`/api/team-staff/${id}/`, undefined, 'DELETE'),
  invitable: (teamId: number) => call<{ id: number; name: string; player: ApiUser }[]>(`/api/teams/${teamId}/invitable/`),
  invitePlayer: (teamId: number, who: { playerId: number } | { identifier: string }) => call<TeamPage>(`/api/teams/${teamId}/invites/`, who),
  answerTeamInvite: (id: number, answer: 'accept' | 'decline') => call<TeamInvite>(`/api/team-invites/${id}/`, { answer }),
  cancelTeamInvite: (id: number) => call<TeamPage>(`/api/team-invites/${id}/`, undefined, 'DELETE'),
  removeTeamMember: (id: number) => call<void>(`/api/team-members/${id}/`, undefined, 'DELETE'),
  applyToDivision: (teamId: number, divisionId: number, notes: string) => call<TeamPage>(`/api/teams/${teamId}/applications/`, { divisionId, notes }),
  answerApplication: (id: number, answer: 'approve' | 'decline') => call<TeamApplication>(`/api/team-applications/${id}/`, { answer }, 'PUT'),
  withdrawApplication: (id: number) => call<void>(`/api/team-applications/${id}/`, undefined, 'DELETE'),
  divisionApplications: (divisionId: number) => call<TeamApplication[]>(`/api/divisions/${divisionId}/applications/`),
  teamEvent: (id: number) => call<TeamSchedule>(`/api/team-events/${id}/`),
  teamSchedule: (teamId: number, past = false) => call<TeamSchedule>(`/api/teams/${teamId}/events/${past ? '?past=1' : ''}`),
  addTeamEvent: (teamId: number, fields: TeamEventFields) => call<TeamSchedule>(`/api/teams/${teamId}/events/`, fields),
  // apply: for an event in a series, which ones the change is for.
  editTeamEvent: (id: number, fields: TeamEventFields, apply: Apply = 'one') => call<TeamSchedule>(`/api/team-events/${id}/`, { ...fields, apply }, 'PUT'),
  setTeamTimezone: (teamId: number, timezone: string) => call<TeamSchedule>(`/api/teams/${teamId}/timezone/`, { timezone }, 'PUT'),
  cancelTeamEvent: (id: number, apply: Apply = 'one') => call<TeamSchedule>(`/api/team-events/${id}/?apply=${apply}`, undefined, 'DELETE'),
  // A later end adds the dates up to it; an earlier one cancels the ones after it.
  changeSeriesEnd: (id: number, until: string) => call<TeamSchedule>(`/api/event-series/${id}/`, { until }, 'PUT'),
  teamMedia: (teamId: number) => call<TeamMediaPage>(`/api/teams/${teamId}/media/`),
  addTeamMedia: (teamId: number, form: FormData) => call<TeamMediaPage>(`/api/teams/${teamId}/media/`, form),
  answerTeamMedia: (id: number, answer: 'approve' | 'decline') => call<TeamMediaPage>(`/api/team-media/${id}/`, { answer }, 'PUT'),
  removeTeamMedia: (id: number) => call<TeamMediaPage>(`/api/team-media/${id}/`, undefined, 'DELETE'),
  coachingDay: () => call<CoachingDay>('/api/coaching-day/'),
  rsvp: (eventId: number, playerId: number, answer: RsvpAnswer) => call<TeamSchedule>(`/api/team-events/${eventId}/rsvp/`, { playerId, answer }, 'PUT'),
  // For a youth whose parents answer for them: ask them to RSVP, or take it back.
  askRsvp: (eventId: number, answer: RsvpAnswer) => call<TeamSchedule>(`/api/team-events/${eventId}/ask/`, { answer }, 'PUT'),
  takeBackRsvpAsk: (eventId: number) => call<TeamSchedule>(`/api/team-events/${eventId}/ask/`, undefined, 'DELETE'),
  // Upcoming ones, the past ones, or every canceled one.
  events: (when: 'future' | 'past' | 'canceled' = 'future') =>
    call<CoachEvent[]>(when === 'future' ? '/api/events/' : `/api/events/?when=${when}`),
  // apply: for an event in a series, which ones it's for.
  cancelEvent: (id: number, apply: Apply = 'one') => call<CoachEvent>(`/api/events/${id}/cancel/?apply=${apply}`, {}),
  restoreEvent: (id: number) => call<CoachEvent>(`/api/events/${id}/restore/`, {}),
  addEvent: (fields: EventFields) => call<CoachEvent>('/api/events/', fields),
  editEvent: (id: number, fields: EventFields, apply: Apply = 'one') => call<CoachEvent>(`/api/events/${id}/`, { ...fields, apply }, 'PUT'),
  // Deleting several removes the ones nobody signed up for, and cancels the rest.
  deleteEvent: (id: number, apply: Apply = 'one') => call<void>(`/api/events/${id}/?apply=${apply}`, undefined, 'DELETE'),
  // A later end adds the dates up to it; an earlier one removes or cancels the ones after it.
  changeEventSeriesEnd: (id: number, until: string) => call<void>(`/api/event-series/${id}/`, { until }, 'PUT'),
  // By id, from /orgs/12, or by link name, from /org/westside.
  organization: (key: number | string) =>
    call<Organization>(typeof key === 'number' ? `/api/organizations/${key}/` : `/api/organizations/link/${encodeURIComponent(key)}/`),
  updateOrganization: (id: number, settings: OrganizationSettings) => call<Organization>(`/api/organizations/${id}/`, settings, 'PUT'),
  setOrganizationPhoto: (id: number, photo: FormData) => call<{ photo: string | null }>(`/api/organizations/${id}/photo/`, photo, 'PUT'),
  removeOrganizationPhoto: (id: number) => call<{ photo: string | null }>(`/api/organizations/${id}/photo/`, undefined, 'DELETE'),
  addOrganizationStaff: (id: number, identifier: string, role: OrganizationRole) =>
    call<Organization>(`/api/organizations/${id}/staff/`, { identifier, role }),
  changeOrganizationStaff: (staffId: number, role: OrganizationRole) => call<Organization>(`/api/organization-staff/${staffId}/`, { role }, 'PUT'),
  removeOrganizationStaff: (staffId: number) => call<Organization>(`/api/organization-staff/${staffId}/`, undefined, 'DELETE'),
  organizationLocations: (id: number) => call<CoachLocation[]>(`/api/organizations/${id}/locations/`),
  addOrganizationLocation: (id: number, name: string, address: string, sports: Sport[], point?: MapPoint | null) =>
    call<CoachLocation>(`/api/organizations/${id}/locations/`, { name, address, sports, ...point }),
  editOrganizationLocation: (locationId: number, name: string, address: string, sports: Sport[], point?: MapPoint | null) =>
    call<CoachLocation>(`/api/organization-locations/${locationId}/`, { name, address, sports, ...point }, 'PUT'),
  removeOrganizationLocation: (locationId: number) => call<void>(`/api/organization-locations/${locationId}/`, undefined, 'DELETE'),
  // Its events from today on, or the past ones or canceled ones, newest first. Changed with editEvent and the rest.
  organizationEvents: (id: number, when?: 'past' | 'canceled') =>
    call<CoachEvent[]>(`/api/organizations/${id}/events/${when ? `?when=${when}` : ''}`),
  addOrganizationEvent: (id: number, fields: OrganizationEventFields) => call<CoachEvent>(`/api/organizations/${id}/events/`, fields),
  addOrganizationTeam: (id: number, name: string, sport: Sport, headCoachId: number) =>
    call<Organization>(`/api/organizations/${id}/teams/`, { name, sport, headCoachId }),
  // By id, from /events/123, or by link name, from /event/summer-camp.
  eventPage: (key: number | string) =>
    call<EventPage>(typeof key === 'number' ? `/api/events/${key}/page/` : `/api/events/link/${encodeURIComponent(key)}/`),
  signUp: (eventId: number, personId: number, confirmAge: boolean) =>
    call<EventPage>(`/api/events/${eventId}/signups/`, { personId, confirmAge }),
  cancelSignup: (eventId: number, signupId: number) => call<void>(`/api/events/${eventId}/signups/${signupId}/`, undefined, 'DELETE'),
  // For whoever runs the event.
  markSignupPaid: (eventId: number, signupId: number, paid: boolean) =>
    call<EventSignup>(`/api/events/${eventId}/signups/${signupId}/`, { paid }, 'PUT'),
  // For a youth whose parents sign them up: ask them to, or take it back.
  askSignUp: (eventId: number) => call<EventPage>(`/api/events/${eventId}/ask/`, {}, 'PUT'),
  takeBackSignUpAsk: (eventId: number) => call<EventPage>(`/api/events/${eventId}/ask/`, undefined, 'DELETE'),
  mySchedule: (start: string, end: string) => call<MySchedule>(`/api/schedule/?start=${start}&end=${end}`),
  // The canceled events and team events on your calendar, from a year ago to a year from now.
  canceledSchedule: () => call<MySchedule>('/api/schedule/?canceled=1'),
  // personId: a child of yours, for theirs; left off for your own.
  calendarFeed: (personId?: number) => call<CalendarFeed>(`/api/calendar-feed/${personId ? `?person=${personId}` : ''}`),
  newCalendarFeed: (personId?: number) => call<CalendarFeed>('/api/calendar-feed/', personId ? { person: personId } : {}),
  setCalendarFeedEmoji: (sportEmoji: boolean, personId?: number) =>
    call<CalendarFeed>('/api/calendar-feed/', { sportEmoji, ...(personId ? { person: personId } : {}) }, 'PATCH'),
  holidays: (year: number) => call<HolidayOption[]>(`/api/coach-schedule/holidays/?year=${year}`),
  profilePage: (role: PageRole, username: string) => call<ProfilePage>(`/api/people/${role}/${encodeURIComponent(username)}/`),
  // A player under 19 asks someone, by username, to be their parent or guardian; they answer on Notifications.
  guardianRequests: () => call<{ requests: GuardianRequest[] }>('/api/guardian-requests/'),
  // Messages and event invites to the families of players coached in the last year: as a coach, or with an
  // organizationId, as that organization (its admins only). An invite's organization is its event's.
  audience: (to: { organizationId?: number; eventId?: number; filters?: MessageFilters; via?: MessageVia }) =>
    call<Audience>('/api/outreach/audience/', to),
  messageBuilder: (organizationId?: number) =>
    call<MessageBuilder>(`/api/outreach/builder/${organizationId ? `?organizationId=${organizationId}` : ''}`),
  sentMessages: (organizationId?: number) =>
    call<{ messages: CoachMessage[]; drafts: CoachMessage[] }>(`/api/outreach/messages/${organizationId ? `?organizationId=${organizationId}` : ''}`),
  // Sends it, or with draft, saves it. With id, it's a draft saved before.
  sendMessage: (message: MessageDraft, id?: number) =>
    id ? call<CoachMessage>(`/api/outreach/messages/${id}/`, message, 'PUT') : call<CoachMessage>('/api/outreach/messages/', message),
  deleteDraft: (id: number) => call<void>(`/api/outreach/messages/${id}/`, undefined, 'DELETE'),
  contactCenter: () => call<ContactCenter>('/api/outreach/contacts/'),
  blockedSenders: () => call<{ blocked: BlockedSender[] }>('/api/outreach/blocked/'),
  // stopMessages and stopEmails stop (true) or start again (false) only the ones sent that way; with neither, both stop.
  blockSender: (sender: ({ coachId: number } | { organizationId: number }) & { stopMessages?: boolean; stopEmails?: boolean }) => call<{ blocked: BlockedSender[] }>('/api/outreach/blocked/', sender),
  unblockSender: (id: number) => call<{ blocked: BlockedSender[] }>(`/api/outreach/blocked/${id}/`, undefined, 'DELETE'),
  // No login: the page an email's stop link opens says who it's from; stopping needs a tap, since email apps open links.
  stopInfo: (token: string) => call<StopInfo>(`/api/outreach/stop/?token=${encodeURIComponent(token)}`),
  stopMessages: (token: string) => call<StopInfo>('/api/outreach/stop/', { token }),
  staffReports: () => call<ReportsPage>('/api/staff/reports/'),
  staffWaiting: () => call<{ waiting: number }>('/api/staff/reports/waiting/'),
  // show: it wasn't a problem; keep: it stays removed; turnOff: it stays removed and its uploader's account is turned off.
  reviewMedia: (mediaId: number, action: 'show' | 'keep' | 'turnOff') => call<ReportsPage>(`/api/staff/media/${mediaId}/`, { action }),
  // keep: leave it up; remove; ban: remove it and stop them sending messages; turnOff: remove it and turn off their account.
  reviewMessage: (messageId: number, action: 'keep' | 'remove' | 'ban' | 'turnOff') =>
    call<ReportsPage>(`/api/staff/messages/${messageId}/`, { action }),
  // The messages around a reported one. Staff reading them is kept.
  messageContext: (messageId: number) => call<{ messages: StaffMessage[] }>(`/api/staff/messages/${messageId}/context/`),
  // keep: take no action; ban: stop them sending messages; turnOff: turn off their account.
  reviewPerson: (reportId: number, action: 'keep' | 'ban' | 'turnOff') => call<ReportsPage>(`/api/staff/person-reports/${reportId}/`, { action }),
  liftMessagingBan: (banId: number) => call<ReportsPage>(`/api/staff/bans/${banId}/`, undefined, 'DELETE'),
  // By name, email, phone, username, or id.
  staffFindAccounts: (q: string) => call<{ accounts: FoundAccount[] }>(`/api/staff/accounts/?q=${encodeURIComponent(q)}`),
  // Staff looking is kept.
  staffAccount: (id: number) => call<StaffAccountPage>(`/api/staff/accounts/${id}/`),
  conversations: () => call<{ conversations: Conversation[] }>('/api/conversations/'),
  unreadMessages: () => call<{ unread: number }>('/api/conversations/unread/'),
  startConversation: (start: NewConversation) => call<Conversation>('/api/conversations/', start),
  // Without a query, the people in your team chats and the families you can message.
  messagePeople: (q = '') => call<MessagePeople>(`/api/conversations/people/${q ? `?q=${encodeURIComponent(q)}` : ''}`),
  // The newest messages, or with before the ones before that message, or with after the ones since, and with since
  // (the last checkedAt) the older ones that changed.
  conversation: (id: number, page: { before?: number; after?: number; since?: number } = {}) =>
    call<ConversationPage>(
      `/api/conversations/${id}/${
        page.before ? `?before=${page.before}` : page.after !== undefined ? `?after=${page.after}${page.since ? `&since=${page.since}` : ''}` : ''
      }`,
    ),
  teamChat: (teamId: number) => call<ConversationPage>(`/api/conversations/team/${teamId}/`),
  changeConversation: (id: number, change: { muted?: boolean; coachesOnly?: boolean; name?: string }) =>
    call<Conversation>(`/api/conversations/${id}/`, change, 'PATCH'),
  sendChatMessage: (conversationId: number, text: string) =>
    call<ChatMessage>(`/api/conversations/${conversationId}/messages/`, { text }),
  readConversation: (id: number, messageId: number) => call<{ lastRead: number }>(`/api/conversations/${id}/read/`, { messageId }),
  leaveConversation: (id: number) => call<void>(`/api/conversations/${id}/leave/`, {}),
  addToConversation: (id: number, userIds: number[]) => call<Conversation>(`/api/conversations/${id}/members/`, { userIds }),
  // closesAt: milliseconds, or null for a poll that stays open until it's closed.
  askPoll: (conversationId: number, poll: { question: string; options: string[]; closesAt: number | null }) =>
    call<ChatMessage>(`/api/conversations/${conversationId}/polls/`, poll),
  // optionId null takes the player's answer back.
  answerPoll: (pollId: number, playerId: number, optionId: number | null) =>
    call<ChatMessage>(`/api/polls/${pollId}/vote/`, { playerId, optionId }),
  closePoll: (pollId: number) => call<ChatMessage>(`/api/polls/${pollId}/close/`, {}),
  removeChatMessage: (id: number) => call<ChatMessage>(`/api/messages/${id}/`, undefined, 'DELETE'),
  // In a conversation between two people, reports the other one.
  reportPerson: (conversationId: number, reason: ReportReason, details: string) =>
    call<{ detail: string }>(`/api/conversations/${conversationId}/report/`, { reason, details }),
  reportChatMessage: (id: number, reason: ReportReason, details: string) => call<ChatMessage>(`/api/messages/${id}/report/`, { reason, details }),
  messageBlocks: () => call<MessageBlocks>('/api/message-blocks/'),
  blockMessages: (userId: number) => call<MessageBlocks>('/api/message-blocks/', { userId }),
  unblockMessages: (userId: number) => call<MessageBlocks>(`/api/message-blocks/${userId}/`, undefined, 'DELETE'),
  blockOrganization: (organizationId: number) => call<MessageBlocks>('/api/message-blocks/', { organizationId }),
  unblockOrganization: (organizationId: number) =>
    call<MessageBlocks>(`/api/message-blocks/organization/${organizationId}/`, undefined, 'DELETE'),
  requestGuardian: (username: string, relationship: Relationship) =>
    call<GuardianRequest>('/api/guardian-requests/', { username, relationship }),
  answerGuardianRequest: (id: number, answer: 'accept' | 'deny') =>
    call<GuardianRequest>(`/api/guardian-requests/${id}/`, { answer }),
  cancelGuardianRequest: (id: number) => call<GuardianRequest>(`/api/guardian-requests/${id}/`, undefined, 'DELETE'),
  // waiting: only the requests still waiting for your answer.
  notifications: (waiting = false) =>
    call<{ notifications: AppNotification[]; unread: number }>(`/api/notifications/${waiting ? '?waiting=1' : ''}`),
  markNotificationsRead: () => call<void>('/api/notifications/read/', {}),
  // Live first, then upcoming, then finished. Everyone shares one copy, fetched at most every 3 minutes.
  nbaGames: () => call<{ games: NbaGame[]; updated: string }>('/api/nba/games/'),
  media: () => call<{ uploads: Media[]; tagged: Media[] }>('/api/media/'),
  taggable: () => call<Taggable[]>('/api/media/taggable/'),
  // form has file, caption, and tags (user ids, comma-separated).
  uploadMedia: (form: FormData) => call<Media>('/api/media/', form),
  deleteMedia: (id: number) => call<void>(`/api/media/${id}/`, undefined, 'DELETE'),
  // role is only needed for someone who is both a player and a coach.
  tagPerson: (mediaId: number, userId: number, role?: PageRole) => call<Media>(`/api/media/${mediaId}/tags/`, { userId, role }),
  answerTag: (tagId: number, answer: 'accept' | 'decline') => call<MediaTag>(`/api/media-tags/${tagId}/`, { answer }),
  removeTag: (tagId: number) => call<void>(`/api/media-tags/${tagId}/`, undefined, 'DELETE'),
  reportMedia: (mediaId: number, reason: ReportReason, details: string) =>
    call<{ detail: string }>(`/api/media/${mediaId}/report/`, { reason, details }),
  youthPeople: (youthId: number) => call<{ people: YouthPerson[] }>(`/api/auth/youth/${youthId}/people/`),
  loginLink: (userId: number) => call<{ url: string; expiresAt: number }>('/api/auth/login-links/', { userId }),
};

// Dates of birth are typed as MM/DD/YYYY and sent as YYYY-MM-DD. Returns null if it isn't a date.
export function toIsoDate(text: string) {
  const m = text.trim().match(/^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$/) ?? text.trim().match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!m) return null;
  const [year, month, day] = m[3]?.length === 4 ? [m[3], m[1], m[2]] : [m[1], m[2], m[3]];
  const iso = `${year}-${month.padStart(2, '0')}-${day.padStart(2, '0')}`;
  const d = new Date(`${iso}T00:00:00Z`);
  return isNaN(d.getTime()) || d.toISOString().slice(0, 10) !== iso ? null : iso;
}

// Adds the slashes as a date is typed: 05032010 becomes 05/03/2010, and 5/3/ becomes 05/03/.
export function typeDate(text: string) {
  if (!/^[\d/]*$/.test(text)) return text;
  const parts = text.split('/');
  const digits = parts
    .map((p, i) => (i < parts.length - 1 && p.length === 1 ? '0' + p : p))
    .join('')
    .slice(0, 8);
  let out = digits.slice(0, 2);
  if (digits.length > 2 || (digits.length === 2 && text.endsWith('/'))) out += '/' + digits.slice(2, 4);
  if (digits.length > 4 || (digits.length === 4 && text.endsWith('/'))) out += '/' + digits.slice(4);
  return out;
}

export function showDate(iso: string) {
  const [year, month, day] = iso.split('-');
  return `${month}/${day}/${year}`;
}

export function ageOn(iso: string, today = new Date()) {
  const [year, month, day] = iso.split('-').map(Number);
  const hadBirthday = today.getMonth() + 1 > month || (today.getMonth() + 1 === month && today.getDate() >= day);
  return today.getFullYear() - year - (hadBirthday ? 0 : 1);
}

export function agesLabel({ minAge, maxAge }: Pick<CoachEvent, 'minAge' | 'maxAge'>) {
  if (minAge !== null && maxAge !== null) return `Ages ${minAge} – ${maxAge}`;
  if (minAge !== null) return `Ages ${minAge} and up`;
  return maxAge !== null ? `Ages ${maxAge} and under` : null;
}

// "$25" or "$25.50", from cents.
export function money(cents: number) {
  const dollars = Math.floor(cents / 100).toLocaleString('en-US');
  return cents % 100 ? `$${dollars}.${String(cents % 100).padStart(2, '0')}` : `$${dollars}`;
}

// A price as it's typed in a form: "25" or "25.50", or blank for none.
export const priceText = (cents: number | null) => (cents === null ? '' : money(cents).slice(1).replace(/,/g, ''));

// Cents from a typed price like "25", "$25.50", or "1,200": null when it's blank, NaN when it isn't an amount.
export function parsePrice(text: string) {
  const value = text.trim().replace(/^\$/, '').replace(/,/g, '').trim();
  if (!value) return null;
  const m = value.match(/^(\d{1,6})(?:\.(\d{1,2}))?$/);
  if (!m) return NaN;
  const cents = Number(m[1]) * 100 + Number((m[2] ?? '').padEnd(2, '0'));
  return cents <= 10_000_000 ? cents : NaN;
}

// What something costs: "$25", or "Free" for 0 when it says so. Null when no price is shown.
export function costLabel(cents: number | null, showFree: boolean) {
  if (cents === null || (cents === 0 && !showFree)) return null;
  return cents === 0 ? 'Free' : money(cents);
}

// An event's price: "$25", "$50 a day" for a series signed up for all at once, or "Free". Null when none is shown.
export function priceLabel(event: Pick<CoachEvent, 'price' | 'showFree' | 'series'>) {
  const cost = costLabel(event.price, event.showFree);
  return cost && event.price && event.series?.signup === 'all' ? `${cost} a day` : cost;
}

// "Open · 4 spots left", "Full", or just "Open" with no limit.
export function spotsLabel(event: Pick<CoachEvent, 'status' | 'available'>) {
  if (event.status === 'canceled') return 'Canceled';
  if (event.status === 'full') return 'Full';
  if (event.available === null) return 'Open';
  return `Open · ${event.available} ${event.available === 1 ? 'spot' : 'spots'} left`;
}

export const hasRole = (user: ApiUser, role: Role) => user.roles?.includes(role) ?? false;

// Players and parents have their own calendar: the events they, and their children, signed up for.
export const hasOwnCalendar = (user: ApiUser) => user.type === 'youth' || hasRole(user, 'player') || hasRole(user, 'parent');

// Like "Basketball and Soccer", or empty when none are picked.
export const sportsLabel = (sports: Sport[] = []) => {
  const names = sports.map((s) => SPORTS[s].name);
  return names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}` : names.join('');
};

export const rolesLabel = (user: ApiUser) =>
  user.type === 'youth' ? 'Youth player' : ROLES.filter((r) => hasRole(user, r.key)).map((r) => r.label).join(', ') || 'None';

export const fullName =(u: Pick<ApiUser, 'firstName' | 'lastName'>) => `${u.firstName} ${u.lastName}`.trim() || 'No name';
