// Parts of the site that share one place: Teams with Practice, in the app, Messages with Notifications (Inbox), and
// for EveryGameHQ staff, Reports with Accounts.
import { useEffect, useState, type ReactNode } from 'react';
import { View } from 'react-native';

import { api, type ApiUser } from './api';
import { canMessage, MessagesScreen, onMessagesRead } from './MessagesScreen';
import { NotificationsScreen } from './NotificationsScreen';
import { PracticeScreen } from './PracticeScreen';
import { ReportsScreen } from './ReportsScreen';
import { showAddress, SECTION_PATHS } from './routes';
import { StaffAccountsScreen } from './StaffAccountsScreen';
import { TeamsScreen } from './TeamScreen';
import { Choice } from './ui';

function Tabs<T extends string>({ options, value, onChange, children }: {
  options: { key: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
  children: ReactNode;
}) {
  return (
    <View style={{ gap: 4 }}>
      <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center' }}>
        <Choice options={options} value={value} onChange={onChange} />
      </View>
      {children}
    </View>
  );
}

// Teams, and Practice: recording practice, how it's going, and game stats. Each keeps its own address.
export function TeamsAndPractice({
  user,
  goTo,
  start,
  player,
}: {
  user: ApiUser;
  goTo: (path: string) => void;
  start: 'teams' | 'practice';
  // A player to open Practice on, from Home's cards.
  player: number | null;
}) {
  const [tab, setTab] = useState(start);
  const choose = (next: 'teams' | 'practice') => {
    setTab(next);
    showAddress(SECTION_PATHS[next]);
  };
  return (
    <Tabs
      options={[
        { key: 'teams' as const, label: 'Teams' },
        { key: 'practice' as const, label: 'Practice' },
      ]}
      value={tab}
      onChange={choose}
    >
      {tab === 'teams' ? <TeamsScreen user={user} goTo={goTo} /> : <PracticeScreen user={user} playerId={player} />}
    </Tabs>
  );
}

// The app's Inbox: Messages and Notifications, each with how many are new. Youth have no messages, so just
// Notifications.
export function Inbox({
  user,
  goTo,
  start,
  unread,
  onUnreadChanged,
}: {
  user: ApiUser;
  goTo: (path: string) => void;
  start: 'messages' | 'notifications';
  unread: number;
  onUnreadChanged: (count: number) => void;
}) {
  const [tab, setTab] = useState(canMessage(user) ? start : 'notifications');
  const [unreadMessages, setUnreadMessages] = useState(0);
  useEffect(() => {
    if (!canMessage(user)) return;
    const check = () => void api.unreadMessages().then((res) => setUnreadMessages(res.unread), () => {});
    check();
    return onMessagesRead(check);
  }, [tab]);

  const notifications = <NotificationsScreen key={user.id} user={user} onUnreadChanged={onUnreadChanged} />;
  if (!canMessage(user)) return notifications;
  return (
    <Tabs
      options={[
        { key: 'messages' as const, label: unreadMessages ? `Messages (${unreadMessages})` : 'Messages' },
        { key: 'notifications' as const, label: unread ? `Notifications (${unread})` : 'Notifications' },
      ]}
      value={tab}
      onChange={setTab}
    >
      {tab === 'messages' ? <MessagesScreen user={user} goTo={goTo} /> : notifications}
    </Tabs>
  );
}

// For EveryGameHQ staff: Reports, and Accounts (with account, the one being looked at). Each keeps its own address.
export function StaffTools({
  user,
  goTo,
  start,
  account,
}: {
  user: ApiUser;
  goTo: (path: string) => void;
  start: 'reports' | 'accounts';
  account: number | null;
}) {
  const [tab, setTab] = useState(start);
  const choose = (next: 'reports' | 'accounts') => {
    setTab(next);
    showAddress(next === 'reports' ? '/staff/reports' : account ? `/staff/accounts/${account}` : '/staff/accounts');
  };
  return (
    <Tabs
      options={[
        { key: 'reports' as const, label: 'Reports' },
        { key: 'accounts' as const, label: 'Accounts' },
      ]}
      value={tab}
      onChange={choose}
    >
      {tab === 'reports' ? <ReportsScreen user={user} goTo={goTo} /> : <StaffAccountsScreen user={user} id={account} goTo={goTo} />}
    </Tabs>
  );
}
