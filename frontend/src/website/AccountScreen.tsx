import { useEffect, useState } from 'react';
import { Linking, Platform, Text, View } from 'react-native';

import { type Sport } from '../sports';
import { useTheme } from '../theme';
import {
  ageOn,
  api,
  ApiError,
  fullName,
  GUARDIAN_REQUEST_AGE,
  hasBeta,
  hasRole,
  pagePath,
  RELATIONSHIPS,
  rolesLabel,
  showDate,
  sportsLabel,
  USERNAME_RULES,
  validUsername,
  type ApiUser,
  type Friend,
  type Friendship,
  type GuardianRequest,
  type Relationship,
  type Role,
} from './api';
import { ProfilePhoto } from './ProfilePhoto';
import { Button, Card, Choice, confirm, Field, Message, RoleCheckboxes, SportCheckboxes } from './ui';

// Matches the server: a youth this old, with a verified email or phone, may switch to an adult account.
const ADULT_ACCOUNT_AGE = 14;

// What a youth still needs before switching to an adult account; empty when they can switch.
function youthNeeds(user: ApiUser) {
  if (user.type !== 'youth') return [];
  const age = user.birthDate ? ageOn(user.birthDate) : null;
  const verified = !!(user.email && user.emailVerified) || !!(user.phone && user.phoneVerified);
  const needs: string[] = [];
  if (age === null) needs.push('your coach or parent to add your date of birth');
  else if (age < ADULT_ACCOUNT_AGE) needs.push(`to be ${ADULT_ACCOUNT_AGE}`);
  if (!verified) needs.push(user.email ? 'to verify your email (below)' : 'an email address, verified');
  return needs;
}

// The pages a username gives: a player page for players and youth, and a coach page for coaches.
const pageRoles = (user: ApiUser) =>
  (['player', 'coach'] as const).filter((role) => (role === 'player' && user.type === 'youth') || hasRole(user, role));

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

type Note = { text: string; kind: 'error' | 'success' } | null;

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  const { t } = useTheme();
  return (
    <View style={{ flexDirection: 'row', flexWrap: 'wrap', paddingVertical: 10, borderTopWidth: 1, borderTopColor: t.grid }}>
      <Text style={{ width: 160, color: t.muted, fontWeight: '600' }}>{label}</Text>
      <View style={{ flex: 1, minWidth: 200 }}>{children}</View>
    </View>
  );
}

function Badge({ ok, text }: { ok: boolean; text: string }) {
  return (
    <Text
      style={{
        alignSelf: 'flex-start',
        marginTop: 4,
        paddingHorizontal: 8,
        paddingVertical: 2,
        borderRadius: 10,
        fontSize: 12,
        fontWeight: '700',
        backgroundColor: ok ? '#d3f9d8' : '#fff3bf',
        color: ok ? '#2b8a3e' : '#8a5a00',
      }}
    >
      {text}
    </Text>
  );
}

function Profile({ user, onSaved }: { user: ApiUser; onSaved: (user: ApiUser) => void }) {
  const { t } = useTheme();
  const [editing, setEditing] = useState(false);
  const [firstName, setFirstName] = useState(user.firstName);
  const [lastName, setLastName] = useState(user.lastName);
  const [username, setUsername] = useState(user.username ?? '');
  const [email, setEmail] = useState(user.email ?? '');
  const [phone, setPhone] = useState(user.phone ?? '');
  const [roles, setRoles] = useState<Role[]>(user.roles ?? []);
  const [sports, setSports] = useState<Sport[]>(user.sports ?? []);
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState(false);

  const youth = user.type === 'youth';
  const needs = youthNeeds(user);
  // Players and coaches trying out more than one sport say which they play or coach.
  const plays = youth || hasRole(user, 'player');
  const coaches = hasRole(user, 'coach');
  const picksSports = hasBeta(user, 'multisport') && (plays || coaches);
  const sportsQuestion = `Sports you ${[plays && 'play', coaches && 'coach'].filter(Boolean).join(' or ')}`;
  // A youth checking any box switches to an adult account.
  const switching = youth && roles.length > 0;
  const rolesChanged = roles.join() !== (user.roles ?? []).join();

  const startEditing = () => {
    setFirstName(user.firstName);
    setLastName(user.lastName);
    setUsername(user.username ?? '');
    setEmail(user.email ?? '');
    setPhone(user.phone ?? '');
    setRoles(user.roles ?? []);
    setSports(user.sports ?? []);
    setNote(null);
    setEditing(true);
  };

  const save = async () => {
    if (user.phone && !phone.trim()) {
      setNote({ text: 'Keep a phone number on your account. You can change it, but not remove it.', kind: 'error' });
      return;
    }
    if (!email.trim() && !phone.trim()) {
      setNote({ text: 'Keep an email or phone number, so you can log in.', kind: 'error' });
      return;
    }
    if (username && !validUsername(username)) {
      setNote({ text: `Usernames are ${USERNAME_RULES.toLowerCase()}`, kind: 'error' });
      return;
    }
    if (!youth && !roles.length) {
      setNote({ text: 'Check Player, Coach, Parent, or more than one.', kind: 'error' });
      return;
    }
    setBusy(true);
    setNote(null);
    try {
      // The account type first: it's the change most likely to be refused, like a youth not old enough yet.
      if (rolesChanged && (switching || !youth)) onSaved(await api.changeAccountType(roles));
      const res = await api.save({
        users: [{ id: user.id, firstName, lastName, username, email, phone, ...(picksSports && { sports }), updatedAt: Date.now() }],
      });
      const rejected = res.rejected.find((r) => r.id === user.id);
      if (rejected) {
        setNote({ text: rejected.reason, kind: 'error' });
        return;
      }
      onSaved(await api.me());
      setEditing(false);
      setNote({ text: 'Saved.', kind: 'success' });
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(false);
    }
  };

  const text = { color: t.text, fontSize: 16 };
  const body = { color: t.mutedStrong, marginBottom: 12, lineHeight: 20 };
  const empty = <Text style={{ color: t.muted, fontSize: 16 }}>Not added</Text>;

  return (
    <Card title="Profile">
      <ProfilePhoto user={user} />
      {note && <Message text={note.text} kind={note.kind} />}
      {editing ? (
        <>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
            <Field label="First name" value={firstName} onChangeText={setFirstName} autoComplete="given-name" />
            <Field label="Last name" value={lastName} onChangeText={setLastName} autoComplete="family-name" />
          </View>
          <Field
            label="Username"
            value={username}
            // Spaces can't be typed; capitals are kept lowercase.
            onChangeText={(text) => setUsername(text.replace(/\s/g, '').toLowerCase())}
            autoCapitalize="none"
            autoCorrect={false}
            autoComplete="username"
            maxLength={30}
            placeholder="e.g. sam_lee"
            hint={`Your page's address ends with it. ${USERNAME_RULES}`}
          />
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
            <Field
              label="Email"
              value={email}
              onChangeText={setEmail}
              autoCapitalize="none"
              inputMode="email"
              autoComplete="email"
              hint={email.trim().toLowerCase() !== (user.email ?? '') ? "You'll need to verify the new address." : undefined}
            />
            <Field label="Phone" value={phone} onChangeText={setPhone} inputMode="tel" autoComplete="tel" />
          </View>
          {picksSports && (
            <>
              <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 2 }}>{sportsQuestion}</Text>
              <SportCheckboxes value={sports} onChange={setSports} />
            </>
          )}
          <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 2 }}>Account type{youth ? '' : ' (check all that apply)'}</Text>
          {youth && needs.length > 0 ? (
            <Text style={body}>
              At {ADULT_ACCOUNT_AGE} you can switch to your own Player, Coach, or Parent account. You'll need {needs.join(' and ')}.
            </Text>
          ) : (
            <>
              {youth && <Text style={body}>You're a youth player. To switch to your own adult account, check what you are:</Text>}
              <RoleCheckboxes value={roles} onChange={setRoles} />
            </>
          )}
          {youth && switching && (
            <Text style={body}>
              Your coaches and parents will still see your stats, but they won't manage your account anymore. You'll log in
              with a code sent to your email or phone. You can't switch back.
            </Text>
          )}
          <View style={{ flexDirection: 'row', gap: 8 }}>
            <Button label="Save" onPress={save} busy={busy} />
            <Button label="Cancel" kind="secondary" onPress={() => setEditing(false)} />
          </View>
        </>
      ) : (
        <>
          <Row label="Name">
            <Text style={text}>{fullName(user)}</Text>
          </Row>
          <Row label="Username">
            {user.username ? (
              <>
                <Text style={text}>{user.username}</Text>
                {pageRoles(user).map((role) => {
                  const url = pagePath(role, user.username!);
                  return (
                    <Text key={role} style={{ color: t.muted, fontSize: 13, marginTop: 4 }}>
                      Your {role} page:{' '}
                      {/* On the website, a link that opens in a new tab. The app only knows the path, so it's plain text there. */}
                      {Platform.OS === 'web' ? (
                        <Text accessibilityRole="link" style={{ color: t.accent }} onPress={() => Linking.openURL(url)}>
                          {url}
                        </Text>
                      ) : (
                        <Text selectable>{url}</Text>
                      )}
                    </Text>
                  );
                })}
              </>
            ) : (
              <Text style={{ color: t.muted, fontSize: 16 }}>Not added. Pick one to get your own page.</Text>
            )}
          </Row>
          <Row label="Email">
            {user.email ? (
              <>
                <Text style={text}>{user.email}</Text>
                <Badge ok={!!user.emailVerified} text={user.emailVerified ? 'Verified' : 'Not verified'} />
              </>
            ) : (
              empty
            )}
          </Row>
          <Row label="Phone">{user.phone ? <Text style={text}>{user.phone}</Text> : empty}</Row>
          <Row label="Account type">
            <Text style={text}>{rolesLabel(user)}</Text>
          </Row>
          {picksSports && <Row label="Sports">{user.sports?.length ? <Text style={text}>{sportsLabel(user.sports)}</Text> : empty}</Row>}
          {user.type === 'youth' && (
            <Row label="Date of birth">
              <Text style={text}>{user.birthDate ? `${showDate(user.birthDate)} (age ${ageOn(user.birthDate)})` : 'Not added'}</Text>
            </Row>
          )}
          <View style={{ marginTop: 12 }}>
            <Button label="Edit profile" kind="secondary" onPress={startEditing} />
          </View>
        </>
      )}
    </Card>
  );
}

function Friends({ user }: { user: ApiUser }) {
  const { t } = useTheme();
  const [list, setList] = useState<{ friends: Friend[]; sent: Friendship[] } | null>(null);
  const [username, setUsername] = useState('');
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = () => api.friends().then(setList, (e) => setNote({ text: errorText(e), kind: 'error' }));

  useEffect(() => {
    load();
  }, [user.id]);

  const run = async (key: string, action: () => Promise<string>) => {
    setBusy(key);
    setNote(null);
    try {
      setNote({ text: await action(), kind: 'success' });
      await load();
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(null);
    }
  };

  const ask = () =>
    run('ask', async () => {
      const sent = await api.requestFriend({ username: username.trim() });
      setUsername('');
      return sent.fromApproved
        ? `Friend request sent to ${sent.to.firstName || fullName(sent.to)}.`
        : 'Your parent will be asked to approve it first.';
    });

  const unfriend = async (f: Friend) => {
    if (!(await confirm(`Remove ${fullName(f)} from your friends?`, 'Remove'))) return;
    run(`end-${f.friendshipId}`, async () => {
      await api.endFriendship(f.friendshipId);
      return `${fullName(f)} is no longer your friend.`;
    });
  };

  const takeBack = (f: Friendship) =>
    run(`end-${f.id}`, async () => {
      await api.endFriendship(f.id);
      return 'Request taken back.';
    });

  const row = { flexDirection: 'row' as const, flexWrap: 'wrap' as const, alignItems: 'center' as const, gap: 8, paddingVertical: 8, borderTopWidth: 1, borderTopColor: t.grid };

  return (
    <Card title="Friends">
      {note && <Message text={note.text} kind={note.kind} />}
      <Text style={{ color: t.mutedStrong, marginBottom: 8, lineHeight: 20 }}>
        Friends can tag each other in photos and videos. Requests to you show up on your Notifications page.
      </Text>
      {list?.friends.length === 0 && <Text style={{ color: t.muted, marginBottom: 8 }}>No friends yet.</Text>}
      {list?.friends.map((f) => (
        <View key={f.id} style={row}>
          <Text style={{ flex: 1, minWidth: 160, color: t.text, fontSize: 16 }}>{fullName(f)}</Text>
          <Button label="Remove" kind="secondary" onPress={() => unfriend(f)} busy={busy === `end-${f.friendshipId}`} />
        </View>
      ))}
      {list?.sent.map((f) => (
        <View key={f.id} style={row}>
          <Text style={{ flex: 1, minWidth: 160, color: t.text, fontSize: 16 }}>{fullName(f.to)}</Text>
          <Text style={{ color: t.muted }}>{f.fromApproved ? 'Waiting for them' : 'Waiting for your parent'}</Text>
          <Button label="Take back" kind="secondary" onPress={() => takeBack(f)} busy={busy === `end-${f.id}`} />
        </View>
      ))}
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'flex-end', columnGap: 8, marginTop: 8 }}>
        <Field
          label="Add a friend by username"
          value={username}
          onChangeText={(text) => setUsername(text.replace(/\s/g, '').toLowerCase())}
          autoCapitalize="none"
          autoCorrect={false}
          placeholder="e.g. sam_lee"
          onSubmitEditing={ask}
        />
        <View style={{ marginBottom: 12 }}>
          <Button label="Send request" onPress={ask} busy={busy === 'ask'} disabled={!username.trim()} />
        </View>
      </View>
    </Card>
  );
}

// Players under 19 can add a parent or guardian, who can then sign them up for coaching and events.
const canAddGuardian = (user: ApiUser) =>
  user.type === 'adult' && hasRole(user, 'player') && !!user.birthDate && ageOn(user.birthDate) < GUARDIAN_REQUEST_AGE;

function Guardians({ user }: { user: ApiUser }) {
  const { t } = useTheme();
  const [sent, setSent] = useState<GuardianRequest[] | null>(null);
  const [username, setUsername] = useState('');
  const [relationship, setRelationship] = useState<Relationship>('parent');
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = () => api.guardianRequests().then((res) => setSent(res.requests), (e) => setNote({ text: errorText(e), kind: 'error' }));

  useEffect(() => {
    load();
  }, [user.id]);

  const run = async (key: string, action: () => Promise<string>) => {
    setBusy(key);
    setNote(null);
    try {
      setNote({ text: await action(), kind: 'success' });
      await load();
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(null);
    }
  };

  const invite = () =>
    run('invite', async () => {
      const res = await api.requestGuardian(username.trim(), relationship);
      setUsername('');
      return `Invitation sent to ${res.parent.firstName || fullName(res.parent)}. They'll see it on their Notifications page.`;
    });

  const takeBack = (r: GuardianRequest) =>
    run(`cancel-${r.id}`, async () => {
      await api.cancelGuardianRequest(r.id);
      return 'Invitation taken back.';
    });

  const row = { flexDirection: 'row' as const, flexWrap: 'wrap' as const, alignItems: 'center' as const, gap: 8, paddingVertical: 8, borderTopWidth: 1, borderTopColor: t.grid };

  return (
    <Card title="Parents and guardians">
      {note && <Message text={note.text} kind={note.kind} />}
      <Text style={{ color: t.mutedStrong, marginBottom: 8, lineHeight: 20 }}>
        Add a parent or guardian so they can sign you up for coaching, leagues, and events. Once they accept, they can
        also see your stats and record for you.
      </Text>
      {sent?.map((r) => (
        <View key={r.id} style={row}>
          <Text style={{ flex: 1, minWidth: 160, color: t.text, fontSize: 16 }}>{fullName(r.parent)}</Text>
          <Text style={{ color: t.muted }}>Waiting for them</Text>
          <Button label="Take back" kind="secondary" onPress={() => takeBack(r)} busy={busy === `cancel-${r.id}`} />
        </View>
      ))}
      <Text style={{ color: t.mutedStrong, fontWeight: '600', marginTop: 8, marginBottom: 6 }}>How are they related to you?</Text>
      <Choice options={RELATIONSHIPS} value={relationship} onChange={setRelationship} />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'flex-end', columnGap: 8 }}>
        <Field
          label="Their username"
          value={username}
          onChangeText={(text) => setUsername(text.replace(/\s/g, '').toLowerCase())}
          autoCapitalize="none"
          autoCorrect={false}
          placeholder="e.g. pat_lee"
          onSubmitEditing={invite}
        />
        <View style={{ marginBottom: 12 }}>
          <Button label="Send invitation" onPress={invite} busy={busy === 'invite'} disabled={!username.trim()} />
        </View>
      </View>
    </Card>
  );
}

function VerifyEmail({ user, onVerified }: { user: ApiUser; onVerified: (user: ApiUser) => void }) {
  const { t } = useTheme();
  const [sent, setSent] = useState(false);
  const [code, setCode] = useState('');
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState(false);

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setNote(null);
    try {
      await action();
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(false);
    }
  };

  const send = () =>
    run(async () => {
      await api.verifyEmailStart();
      setSent(true);
      setNote({ text: `We emailed a code to ${user.email}. It expires in 15 minutes.`, kind: 'success' });
    });

  const confirm = () => run(async () => onVerified(await api.verifyEmailConfirm(code)));

  return (
    <Card title="Verify your email">
      {note && <Message text={note.text} kind={note.kind} />}
      <Text style={{ color: t.mutedStrong, marginBottom: 12, lineHeight: 20 }}>
        Confirm that {user.email} is yours, so it can be used to reach you.
      </Text>
      {sent ? (
        <>
          <Field label="Code" value={code} onChangeText={setCode} inputMode="numeric" autoComplete="one-time-code" onSubmitEditing={confirm} />
          <View style={{ flexDirection: 'row', gap: 8 }}>
            <Button label="Verify" onPress={confirm} busy={busy} />
            <Button label="Send a new code" kind="secondary" onPress={send} />
          </View>
        </>
      ) : (
        <Button label="Email me a code" onPress={send} busy={busy} />
      )}
    </Card>
  );
}

export function AccountScreen({
  user,
  onUserChanged,
  heading = true,
}: {
  user: ApiUser;
  onUserChanged: (user: ApiUser) => void;
  // The app already titles each tab.
  heading?: boolean;
}) {
  const { t } = useTheme();
  const [followers, setFollowers] = useState<ApiUser[] | null>(null);

  useEffect(() => {
    api.load().then(
      (res) => setFollowers(res.changes.followers),
      () => setFollowers([]),
    );
  }, []);

  return (
    <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center', gap: 16 }}>
      {heading && <Text style={{ fontSize: 26, fontWeight: '800', color: t.heading }}>My account</Text>}
      <Profile user={user} onSaved={onUserChanged} />
      {user.email && !user.emailVerified && <VerifyEmail user={user} onVerified={onUserChanged} />}
      {canAddGuardian(user) && <Guardians user={user} />}
      <Friends user={user} />
      {followers && followers.length > 0 && (
        <Card title="Following you">
          <Text style={{ color: t.mutedStrong, marginBottom: 8, lineHeight: 20 }}>
            These coaches and parents can see your stats and record for you.
          </Text>
          {followers.map((f) => (
            <Text key={f.id} style={{ color: t.text, fontSize: 16, paddingVertical: 4 }}>
              {fullName(f)} · {rolesLabel(f)}
            </Text>
          ))}
        </Card>
      )}
    </View>
  );
}
