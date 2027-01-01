// The Account page: settings for you and each of your children, in the same tabs for each. Stats and heat maps are
// on Practice; settings for a team, organization, league, or a coach's hours are on their own pages.
import { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, Pressable, Text, View, useWindowDimensions } from 'react-native';

import { font, radius, useTheme } from '../theme';
import { api, ApiError, fullName, hasRole, yourLinkText, type ApiLink, type ApiUser, type SyncData } from './api';
import { canChooseAppIcon } from './AppIconScreen';
import { ManageYouth, YouthForm } from './ManageYouth';
import { Button, Card, Choice, Message } from './ui';
import { canAddGuardian, YourAccount } from './YourAccount';

// link is set for your children; it's null for you.
type Entry = { user: ApiUser; link: ApiLink | null; label: string };

export type AccountTab = 'profile' | 'login' | 'notifications' | 'contacts' | 'calendar' | 'family' | 'app';

export function AccountScreen({
  user,
  onUserChanged,
  onLogOut,
  startPerson,
  startTab = 'profile',
}: {
  user: ApiUser;
  onUserChanged: (user: ApiUser) => void;
  onLogOut: () => void;
  // Who and which tab it opens on, as from a link to someone's notification settings.
  startPerson?: number | null;
  startTab?: AccountTab;
}) {
  const { t } = useTheme();
  const { width } = useWindowDimensions();
  const wide = width >= 860;
  const [data, setData] = useState<SyncData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [slow, setSlow] = useState(false);
  const [selected, setSelected] = useState<number | null>(startPerson ?? null);
  const [adding, setAdding] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [tab, setTab] = useState<AccountTab>(startTab);

  const load = useCallback(async () => {
    setError(null);
    // The free server sleeps when nobody's used it for a while and takes up to a minute to wake.
    const timer = setTimeout(() => setSlow(true), 4000);
    try {
      setData((await api.load()).changes);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Something went wrong.');
    } finally {
      clearTimeout(timer);
      setSlow(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const entries = useMemo<Entry[]>(() => {
    if (!data) return [];
    const users = new Map(data.users.map((u) => [u.id, u]));
    const mine = data.links.filter((l) => l.managerId === user.id && !l.deleted && users.has(l.memberId));
    const list: Entry[] = mine
      .map((l) => {
        const child = users.get(l.memberId)!;
        return { user: child, link: l, label: yourLinkText(l) + (child.deactivated ? ' · Deactivated' : '') };
      })
      .sort((a, b) => fullName(a.user).localeCompare(fullName(b.user)));
    list.unshift({ user, link: null, label: 'You' });
    return list;
  }, [data, user]);

  // Parents and guardians add their children.
  const canAdd = hasRole(user, 'parent');
  // With nobody else to pick, there's no list: the page is just your own account.
  const listed = entries.length > 1 || canAdd;
  const current = entries.find((e) => e.user.id === selected) ?? (wide || !listed ? entries[0] : undefined);

  const select = (id: number) => {
    setSelected(id);
    setAdding(false);
    setNote(null);
  };

  const changed = (next: SyncData, message?: string | null) => {
    setData(next);
    setNote(message ?? null);
  };

  if (!data) {
    return (
      <View style={{ alignItems: 'center', padding: 48, gap: 12 }}>
        {error ? (
          <>
            <Message text={error} />
            <Button label="Try again" onPress={load} />
          </>
        ) : (
          <>
            <ActivityIndicator size="large" />
            {slow && <Text style={{ color: t.muted }}>Waking up the server. This can take up to a minute.</Text>}
          </>
        )}
      </View>
    );
  }

  const list = (
    <View style={{ gap: 8 }}>
      <Text style={{ fontSize: font.sm, fontWeight: '700', color: t.muted, textTransform: 'uppercase', letterSpacing: 0.5 }}>
        Accounts
      </Text>
      {entries.map((e) => {
        const on = current?.user.id === e.user.id && !adding;
        return (
          <Pressable
            key={e.user.id}
            onPress={() => select(e.user.id)}
            accessibilityRole="button"
            accessibilityState={{ selected: on }}
            style={({ hovered }: { pressed: boolean; hovered?: boolean }) => ({
              padding: 12,
              borderRadius: radius.md,
              backgroundColor: on ? t.primary : hovered ? t.chip : t.surface,
              borderWidth: 1,
              borderColor: on ? t.primary : t.grid,
            })}
          >
            <Text style={{ fontSize: font.md, fontWeight: '600', color: on ? '#fff' : t.heading }}>{fullName(e.user)}</Text>
            <Text style={{ fontSize: font.sm, color: on ? '#d0ebff' : t.muted, marginTop: 2 }}>
              {e.label}
            </Text>
          </Pressable>
        );
      })}
      {canAdd && (
        <Button
          label="+ Add a youth player"
          kind={adding ? 'primary' : 'secondary'}
          onPress={() => {
            setAdding(true);
            setNote(null);
          }}
        />
      )}
    </View>
  );

  let detail = null;
  if (adding) {
    detail = (
      <Card title="Add a youth player">
        <YouthForm
          onCancel={() => setAdding(false)}
          onSaved={(next, id) => {
            changed(next);
            setAdding(false);
            setSelected(id);
            setTab('profile');
          }}
        />
      </Card>
    );
  } else if (current) {
    const me = current.user.id === user.id;
    // Family is where players add a parent or guardian and see who follows them, and where parents see a child's.
    const family = !me || canAddGuardian(user) || data.followers.length > 0;
    const tabs: { key: AccountTab; label: string }[] = [
      { key: 'profile', label: 'Profile' },
      { key: 'login', label: 'Login' },
      { key: 'notifications', label: 'Notifications' },
      // Messages from coaches go to adults: a youth's go to their parents, whose Contact Center lists them.
      ...(me && user.type !== 'youth' ? [{ key: 'contacts' as const, label: 'Contact Center' }] : []),
      { key: 'calendar', label: 'Calendar' },
      ...(family ? [{ key: 'family' as const, label: 'Family' }] : []),
      ...(me && canChooseAppIcon ? [{ key: 'app' as const, label: 'App' }] : []),
    ];
    const shown = tabs.some((s) => s.key === tab) ? tab : 'profile';
    detail = (
      <View style={{ gap: 12 }}>
        {!wide && listed && (
          <Pressable onPress={() => setSelected(null)} accessibilityRole="button">
            <Text style={{ color: t.accent }}>‹ All accounts</Text>
          </Pressable>
        )}
        <Text style={{ fontSize: font.xxl, fontWeight: '800', color: t.heading }}>{fullName(current.user)}</Text>
        <Choice options={tabs} value={shown} onChange={setTab} />
        {me && <YourAccount user={user} tab={shown} onUserChanged={onUserChanged} onLogOut={onLogOut} />}
        {current.link && (
          <ManageYouth key={current.user.id} youth={current.user} link={current.link} tab={shown} onChanged={changed} />
        )}
      </View>
    );
  }

  const showList = listed && (wide || (!current && !adding));
  return (
    <View style={{ flexDirection: wide ? 'row' : 'column', gap: 24, alignItems: 'flex-start' }}>
      {showList && <View style={{ width: wide ? 280 : '100%' }}>{list}</View>}
      {detail && (
        <View style={{ flex: 1, width: wide ? undefined : '100%', minWidth: 0 }}>
          <Message text={note} kind="success" />
          {detail}
        </View>
      )}
    </View>
  );
}
