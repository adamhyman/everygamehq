import { useEffect, useState } from 'react';
import { Text, View } from 'react-native';

import { type Sport } from '../sports';
import { font, radius, useTheme } from '../theme';
import {
  ageOn,
  api,
  ApiError,
  fullName,
  GUARDIAN_REQUEST_AGE,
  hasBeta,
  hasRole,
  pagePath,
  personPath,
  RELATIONSHIP_OPTIONS,
  rolesLabel,
  showDate,
  sportsLabel,
  USERNAME_RULES,
  validUsername,
  type ApiLink,
  type ApiUser,
  type GuardianRequest,
  type Relationship,
  type Role,
  type SyncData,
} from './api';
import type { AccountTab } from './AccountScreen';
import { AppIconChoice } from './AppIconScreen';
import { CalendarFeedCard } from './CalendarFeed';
import { CloseAccount } from './CloseAccount';
import { ContactCenter } from './ContactCenter';
import { NotificationSettings } from './NotificationSettingsScreen';
import { ProfilePhoto, showsProfilePhoto } from './ProfilePhoto';
import { useOpenPage } from './routes';
import { DEFAULT_ZONE, zoneName } from './timezones';
import { Button, Card, Checkbox, confirm, Dropdown, Field, Message, RoleCheckboxes, SportCheckboxes, TimeZoneField } from './ui';

// Matches the server: a youth this old, with a verified email or phone, may switch to an adult account. A player this
// old, with an adult account, may remove their parents and guardians.
const ADULT_ACCOUNT_AGE = 18;
// Matches the server: a youth this old can ask to be a Junior Coach.
const JUNIOR_COACH_AGE = 16;

// What a youth still needs before switching to an adult account; empty when they can switch.
function youthNeeds(user: ApiUser) {
  if (user.type !== 'youth') return [];
  const age = user.birthDate ? ageOn(user.birthDate) : null;
  const verified = !!(user.email && user.emailVerified) || !!(user.phone && user.phoneVerified);
  const needs: string[] = [];
  if (age === null) needs.push('your parent to add your date of birth');
  else if (age < ADULT_ACCOUNT_AGE) needs.push(`to be ${ADULT_ACCOUNT_AGE}`);
  if (!verified) needs.push(user.email ? 'to verify your email (under Login)' : 'a parent to add your email address, for you to verify');
  return needs;
}

// The pages a username gives, from 18: a player page for players, and a coach page for coaches.
const pageRoles = (user: ApiUser) =>
  user.hasPage ? (['player', 'coach'] as const).filter((role) => hasRole(user, role)) : [];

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
  const { t } = useTheme();
  return (
    <Text
      style={{
        alignSelf: 'flex-start',
        marginTop: 4,
        paddingHorizontal: 8,
        paddingVertical: 2,
        borderRadius: radius.pill,
        fontSize: font.xs,
        fontWeight: '700',
        backgroundColor: ok ? t.successBg : t.warningBg,
        color: ok ? t.success : t.warning,
      }}
    >
      {text}
    </Text>
  );
}

// onCodeSent gets the new email once a code to verify it is on its way.
function Profile({
  user,
  onSaved,
  onCodeSent,
}: {
  user: ApiUser;
  onSaved: (user: ApiUser) => void;
  onCodeSent: (email: string) => void;
}) {
  const { t } = useTheme();
  const openPage = useOpenPage();
  const [editing, setEditing] = useState(false);
  const [firstName, setFirstName] = useState(user.firstName);
  const [lastName, setLastName] = useState(user.lastName);
  const [username, setUsername] = useState(user.username ?? '');
  const [email, setEmail] = useState(user.email ?? '');
  const [phone, setPhone] = useState(user.phone ?? '');
  // A youth's boxes start empty: checking one switches them to an adult account. (A Junior Coach has the coach role.)
  const startingRoles = user.type === 'youth' ? [] : (user.roles ?? []);
  const [roles, setRoles] = useState<Role[]>(startingRoles);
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
  const rolesChanged = roles.join() !== startingRoles.join();

  const startEditing = () => {
    setFirstName(user.firstName);
    setLastName(user.lastName);
    setUsername(user.username ?? '');
    setEmail(user.email ?? '');
    setPhone(user.phone ?? '');
    setRoles(startingRoles);
    setSports(user.sports ?? []);
    setNote(null);
    setEditing(true);
  };

  const save = async () => {
    if (youth) {
      // A youth's only change is switching to an adult account; a parent or coach edits the rest.
      if (!switching) return setEditing(false);
      setBusy(true);
      setNote(null);
      try {
        onSaved(await api.changeAccountType(roles));
        setEditing(false);
        setNote({ text: 'Saved.', kind: 'success' });
      } catch (e) {
        setNote({ text: errorText(e), kind: 'error' });
      } finally {
        setBusy(false);
      }
      return;
    }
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
    if (!roles.length) {
      setNote({ text: 'Check Player, Coach, Parent / Guardian, or more than one.', kind: 'error' });
      return;
    }
    setBusy(true);
    setNote(null);
    try {
      // The account type first: it's the change most likely to be refused.
      if (rolesChanged) onSaved(await api.changeAccountType(roles));
      const res = await api.save({
        users: [{ id: user.id, firstName, lastName, username, email, phone, ...(picksSports && { sports }), updatedAt: Date.now() }],
      });
      const rejected = res.rejected.find((r) => r.id === user.id);
      if (rejected) {
        setNote({ text: rejected.reason, kind: 'error' });
        return;
      }
      const saved = await api.me();
      if (saved.email && !saved.emailVerified && saved.email !== user.email) {
        // The profile is saved even if the code can't be sent; "Verify your email" has a button to ask for one.
        try {
          await api.verifyEmailStart();
          onCodeSent(saved.email);
        } catch {}
      }
      onSaved(saved);
      setEditing(false);
      setNote({ text: 'Saved.', kind: 'success' });
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(false);
    }
  };

  const text = { color: t.text, fontSize: font.md };
  const body = { color: t.mutedStrong, marginBottom: 12, lineHeight: 20 };
  const empty = <Text style={{ color: t.muted, fontSize: font.md }}>Not added</Text>;

  return (
    <Card title="Profile">
      {showsProfilePhoto(user) && <ProfilePhoto user={user} />}
      {note && <Message text={note.text} kind={note.kind} />}
      {editing ? (
        <>
          {/* A youth only gets here to switch to an adult account; a parent or coach edits the rest of their profile. */}
          {!youth && (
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
                  hint={
                    email.trim() && email.trim().toLowerCase() !== (user.email ?? '')
                      ? "We'll email a code to the new address, for you to verify it."
                      : undefined
                  }
                />
                <Field label="Phone" value={phone} onChangeText={setPhone} inputMode="tel" autoComplete="tel" />
              </View>
              {picksSports && (
                <>
                  <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 2 }}>{sportsQuestion}</Text>
                  <SportCheckboxes value={sports} onChange={setSports} />
                </>
              )}
            </>
          )}
          <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 2 }}>Account type{youth ? '' : ' (check all that apply)'}</Text>
          {youth && <Text style={body}>You're a youth player. To switch to your own adult account, check what you are:</Text>}
          <RoleCheckboxes value={roles} onChange={setRoles} />
          {youth && switching && (
            <Text style={body}>
              Your coaches and parents will still see your stats, but they won't manage your account anymore. You'll log in
              with a code sent to your email or phone. You can't switch back. Afterwards, you can remove a parent or guardian
              under Family.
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
                  return (
                    <Text key={role} style={{ color: t.muted, fontSize: font.sm, marginTop: 4 }}>
                      Your {role} page:{' '}
                      <Text accessibilityRole="link" style={{ color: t.accent }} onPress={() => openPage(personPath(role, user.username!))}>
                        {pagePath(role, user.username!)}
                      </Text>
                    </Text>
                  );
                })}
                {!user.hasPage && (
                  <Text style={{ color: t.muted, fontSize: font.sm, marginTop: 4 }}>Public player and coach pages are only for people 18 and over.</Text>
                )}
              </>
            ) : (
              <Text style={{ color: t.muted, fontSize: font.md }}>{user.hasPage ? 'Not added. Pick one to get your own page.' : 'Not added.'}</Text>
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
            <Text style={text}>
              {rolesLabel(user)}
              {user.juniorCoach ? ' · Junior Coach' : ''}
            </Text>
          </Row>
          {youth && (
            <Row label="Junior Coach">
              <JuniorCoach user={user} onChanged={onSaved} />
            </Row>
          )}
          {picksSports && <Row label="Sports">{user.sports?.length ? <Text style={text}>{sportsLabel(user.sports)}</Text> : empty}</Row>}
          {user.type === 'youth' && (
            <Row label="Date of birth">
              <Text style={text}>{user.birthDate ? `${showDate(user.birthDate)} (age ${ageOn(user.birthDate)})` : 'Not added'}</Text>
            </Row>
          )}
          {youth && (
            <Text style={[body, { marginTop: 4 }]}>
              Ask a parent to change your name, username, email, phone number, or sports.
              {needs.length > 0 &&
                ` At ${ADULT_ACCOUNT_AGE} you can switch to your own Player, Coach, or Parent account. You'll need ${needs.join(' and ')}.`}
            </Text>
          )}
          {(!youth || needs.length === 0) && (
            <View style={{ marginTop: 12 }}>
              <Button label={youth ? 'Switch to an adult account' : 'Edit profile'} kind="secondary" onPress={startEditing} />
            </View>
          )}
        </>
      )}
    </Card>
  );
}

// A youth of 16 or older asks to be a Junior Coach, and a parent approves; they, or a parent, can turn it off.
function JuniorCoach({ user, onChanged }: { user: ApiUser; onChanged: (user: ApiUser) => void }) {
  const { t } = useTheme();
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState(false);
  const age = user.birthDate ? ageOn(user.birthDate) : null;

  const run = async (action: () => Promise<ApiUser>, done: string) => {
    setBusy(true);
    setNote(null);
    try {
      onChanged(await action());
      setNote({ text: done, kind: 'success' });
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(false);
    }
  };

  const turnOff = async () => {
    if (!(await confirm("Stop being a Junior Coach? You'll stop coaching the players you coach now.", 'Stop'))) return;
    run(() => api.stopJuniorCoach(), "You're not a Junior Coach anymore.");
  };

  const line = { color: t.text, fontSize: font.md, lineHeight: 22 };
  const muted = { color: t.mutedStrong, lineHeight: 20, marginTop: 4 };
  return (
    <View>
      {note && <Message text={note.text} kind={note.kind} />}
      {user.juniorCoach ? (
        <>
          <Text style={line}>You're a Junior Coach.</Text>
          <Text style={muted}>
            Teams can add you as an assistant coach.
          </Text>
          <View style={{ flexDirection: 'row', marginTop: 8 }}>
            <Button label="Stop being a Junior Coach" kind="secondary" onPress={turnOff} busy={busy} />
          </View>
        </>
      ) : user.juniorCoachWaiting ? (
        <>
          <Text style={line}>Waiting for a parent to approve.</Text>
          <View style={{ flexDirection: 'row', marginTop: 8 }}>
            <Button label="Take back" kind="secondary" onPress={() => run(() => api.stopJuniorCoach(), 'Taken back.')} busy={busy} />
          </View>
        </>
      ) : age !== null && age >= JUNIOR_COACH_AGE ? (
        <>
          <Text style={muted}>
            As a Junior Coach, you can coach younger players whose parents ask you to, and help coach teams. A parent
            approves it first.
          </Text>
          <View style={{ flexDirection: 'row', marginTop: 8 }}>
            <Button label="Ask to be a Junior Coach" onPress={() => run(() => api.askJuniorCoach(), 'Your parent has been asked.')} busy={busy} />
          </View>
        </>
      ) : (
        <Text style={muted}>At {JUNIOR_COACH_AGE}, you can ask to be a Junior Coach and coach younger players.</Text>
      )}
    </View>
  );
}

// Players under 19 can add a parent or guardian, who can then sign them up for coaching and events.
export const canAddGuardian = (user: ApiUser) =>
  user.type === 'adult' && hasRole(user, 'player') && !!user.birthDate && ageOn(user.birthDate) < GUARDIAN_REQUEST_AGE;

function Guardians({ user }: { user: ApiUser }) {
  const { t } = useTheme();
  const [sent, setSent] = useState<GuardianRequest[] | null>(null);
  const [username, setUsername] = useState('');
  const [relationship, setRelationship] = useState<Relationship | ''>('');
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

  const invite = () => {
    if (!relationship) {
      setNote({ text: 'Choose how they are related to you.', kind: 'error' });
      return;
    }
    return run('invite', async () => {
      const res = await api.requestGuardian(username.trim(), relationship);
      setUsername('');
      return `Invitation sent to ${res.parent.firstName || fullName(res.parent)}. They'll see it on their Notifications page.`;
    });
  };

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
          <Text style={{ flex: 1, minWidth: 160, color: t.text, fontSize: font.md }}>{fullName(r.parent)}</Text>
          <Text style={{ color: t.muted }}>Waiting for them</Text>
          <Button label="Take back" kind="secondary" onPress={() => takeBack(r)} busy={busy === `cancel-${r.id}`} />
        </View>
      ))}
      <Text style={{ color: t.mutedStrong, fontWeight: '600', marginTop: 8, marginBottom: 6 }}>How are they related to you?</Text>
      <Dropdown options={RELATIONSHIP_OPTIONS} value={relationship} onChange={setRelationship} label="How are they related to you?" />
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

// sent is whether a code has gone to this email, so it asks for the code.
function VerifyEmail({
  user,
  sent,
  onCodeSent,
  onVerified,
}: {
  user: ApiUser;
  sent: boolean;
  onCodeSent: (email: string) => void;
  onVerified: (user: ApiUser) => void;
}) {
  const { t } = useTheme();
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
      onCodeSent(user.email!);
      setNote({ text: 'We sent a new code.', kind: 'success' });
    });

  const confirm = () => run(async () => onVerified(await api.verifyEmailConfirm(code)));

  return (
    <Card title="Verify your email">
      {note && <Message text={note.text} kind={note.kind} />}
      <Text style={{ color: t.mutedStrong, marginBottom: 12, lineHeight: 20 }}>
        {sent
          ? `Enter the code we emailed to ${user.email}. It expires in 15 minutes. Check your spam folder if you don't see it.`
          : `Confirm that ${user.email} is yours, so you can get emails and log in with it.`}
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

// Your parents and guardians, and the coaches who coach you now. From 18, with your own adult account, you can remove
// a parent or guardian.
function Followers({ user }: { user: ApiUser }) {
  const { t } = useTheme();
  const [followers, setFollowers] = useState<ApiUser[] | null>(null);
  const [links, setLinks] = useState<ApiLink[]>([]);
  const [busy, setBusy] = useState<number | null>(null);
  const [note, setNote] = useState<Note>(null);

  const show = (changes: SyncData) => {
    setFollowers(changes.followers);
    setLinks(changes.links.filter((l) => l.memberId === user.id && !l.deleted));
  };

  useEffect(() => {
    api.load().then(
      (res) => show(res.changes),
      () => setFollowers([]),
    );
  }, []);

  const canRemove = user.type === 'adult' && !!user.birthDate && ageOn(user.birthDate) >= ADULT_ACCOUNT_AGE;
  const remove = async (f: ApiUser, link: ApiLink) => {
    const message = `Remove ${fullName(f)} as your parent or guardian? They won't see your stats or manage your account anymore.`;
    if (!(await confirm(message, 'Remove'))) return;
    setBusy(link.id);
    setNote(null);
    try {
      const res = await api.save({ links: [{ id: link.id, deleted: true, updatedAt: Date.now() }] });
      show(res.changes);
      const rejected = res.rejected.find((r) => r.id === link.id);
      setNote(rejected ? { text: rejected.reason, kind: 'error' } : { text: `${fullName(f)} was removed.`, kind: 'success' });
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(null);
    }
  };

  if (!followers?.length && !note) return null;
  return (
    <Card title="Following you">
      {note && <Message text={note.text} kind={note.kind} />}
      <Text style={{ color: t.mutedStrong, marginBottom: 8, lineHeight: 20 }}>
        Your parents and guardians, and the coaches who coach you now, can see your stats and record for you.
      </Text>
      {followers?.map((f) => {
        const family = canRemove ? links.find((l) => l.managerId === f.id) : undefined;
        return (
          <View key={f.id} style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8, paddingVertical: 4 }}>
            <Text style={{ flex: 1, minWidth: 160, color: t.text, fontSize: font.md }}>
              {fullName(f)} · {rolesLabel(f)}
            </Text>
            {family && <Button label="Remove" kind="secondary" onPress={() => remove(f, family)} busy={busy === family.id} />}
          </View>
        );
      })}
    </Card>
  );
}

// Whether a coach's page shows their email and phone number, to people who are logged in. Each box saves when it's
// changed.
function CoachPageContact({ user, onSaved }: { user: ApiUser; onSaved: (user: ApiUser) => void }) {
  const { t } = useTheme();
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState(false);

  const change = async (shown: { coachPageEmail: boolean; coachPagePhone: boolean }) => {
    if (busy) return;
    setBusy(true);
    setNote(null);
    try {
      onSaved(await api.setCoachPageContact(shown));
      setNote({ text: 'Saved.', kind: 'success' });
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(false);
    }
  };

  const email = !!user.coachPageEmail;
  const phone = !!user.coachPagePhone;
  return (
    <Card title="On your coach page">
      <Text style={{ color: t.mutedStrong, marginBottom: 8, lineHeight: 20 }}>
        Show how to reach you on your coach page. Only people who are logged in see it.
        {!user.username && ' Pick a username under Profile to get your page.'}
      </Text>
      {note && <Message text={note.text} kind={note.kind} />}
      {user.email ? (
        <Checkbox checked={email} label="Show my email" detail={user.email} onPress={() => change({ coachPageEmail: !email, coachPagePhone: phone })} />
      ) : (
        <Text style={{ color: t.muted, paddingVertical: 6 }}>Add an email under Profile to show it.</Text>
      )}
      {user.phone ? (
        <Checkbox checked={phone} label="Show my phone number" detail={user.phone} onPress={() => change({ coachPageEmail: email, coachPagePhone: !phone })} />
      ) : (
        <Text style={{ color: t.muted, paddingVertical: 6 }}>Add a phone number under Profile to show it.</Text>
      )}
    </Card>
  );
}

// Logging out, which the website also has in its header and the app at the bottom of Account.
function LogOut({ onLogOut }: { onLogOut: () => void }) {
  const { t } = useTheme();
  return (
    <Card title="Log out">
      <Text style={{ color: t.mutedStrong, marginBottom: 12, lineHeight: 20 }}>
        Logs you out on every phone and computer you're logged in on. Log back in with a code sent to your email or phone.
      </Text>
      <View style={{ flexDirection: 'row' }}>
        <Button label="Log out" kind="secondary" onPress={onLogOut} />
      </View>
    </Card>
  );
}

// Where they live: the time zone for what they set up, like a team. Events show their own.
function TimeZone({ user, onSaved }: { user: ApiUser; onSaved: (user: ApiUser) => void }) {
  const { t } = useTheme();
  const zone = user.timezone ?? DEFAULT_ZONE;
  const [changing, setChanging] = useState(false);
  const [value, setValue] = useState(zone);
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setBusy(true);
    setNote(null);
    try {
      onSaved(await api.setTimezone(value));
      setChanging(false);
      setNote({ text: 'Saved.', kind: 'success' });
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title="Time zone">
      {note && <Message text={note.text} kind={note.kind} />}
      {changing ? (
        <>
          <TimeZoneField label="Where you live" value={value} onChange={setValue} />
          <View style={{ flexDirection: 'row', gap: 8 }}>
            <Button label="Save" onPress={save} busy={busy} />
            <Button label="Cancel" kind="secondary" onPress={() => setChanging(false)} />
          </View>
        </>
      ) : (
        <>
          <Text style={{ color: t.text, fontSize: font.md, marginBottom: 4 }}>{zoneName(zone)}</Text>
          <Text style={{ color: t.mutedStrong, marginBottom: 12, lineHeight: 20 }}>
            Teams and schedules you set up start in this time zone. Each event shows its own.
            {hasRole(user, 'coach') && ' Your coaching hours can be somewhere else: their time zone is at the top of the Calendar page.'}
          </Text>
          <Button
            label="Change"
            kind="secondary"
            onPress={() => {
              setValue(zone);
              setNote(null);
              setChanging(true);
            }}
          />
        </>
      )}
    </Card>
  );
}

// Your own account, one tab at a time: what the Account page shows when you pick yourself.
export function YourAccount({
  user,
  tab,
  onUserChanged,
  onLogOut,
}: {
  user: ApiUser;
  tab: AccountTab;
  onUserChanged: (user: ApiUser) => void;
  onLogOut: () => void;
}) {
  const { t } = useTheme();
  // The email the last code to verify it went to.
  const [codeSentTo, setCodeSentTo] = useState<string | null>(null);
  return (
    <View style={{ maxWidth: 720, width: '100%', gap: 16 }}>
      {(tab === 'profile' || tab === 'login') && user.email && !user.emailVerified && (
        <VerifyEmail
          key={user.email}
          user={user}
          sent={codeSentTo === user.email}
          onCodeSent={setCodeSentTo}
          onVerified={onUserChanged}
        />
      )}
      {tab === 'profile' && (
        <>
          <Profile user={user} onSaved={onUserChanged} onCodeSent={setCodeSentTo} />
          {user.hasPage && hasRole(user, 'coach') && <CoachPageContact user={user} onSaved={onUserChanged} />}
        </>
      )}
      {tab === 'login' && (
        <>
          <LogOut onLogOut={onLogOut} />
          {user.type === 'youth' ? (
            <Card title="Deactivate or delete your account">
              <Text style={{ color: t.mutedStrong, lineHeight: 20 }}>
                Ask a parent or guardian to deactivate or delete your account. They can, from their Account page.
              </Text>
            </Card>
          ) : (
            <CloseAccount onDone={onLogOut} />
          )}
        </>
      )}
      {tab === 'notifications' && <NotificationSettings user={user} youthId={null} />}
      {tab === 'contacts' && <ContactCenter />}
      {tab === 'calendar' && (
        <>
          <TimeZone user={user} onSaved={onUserChanged} />
          <CalendarFeedCard user={user} />
        </>
      )}
      {tab === 'family' && (
        <>
          {canAddGuardian(user) && <Guardians user={user} />}
          <Followers user={user} />
        </>
      )}
      {tab === 'app' && <AppIconChoice />}
    </View>
  );
}
