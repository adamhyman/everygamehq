import { useEffect, useState } from 'react';
import { ActivityIndicator, Linking, Text, View } from 'react-native';

import { formatDate } from '../dates';
import { type Sport } from '../sports';
import { font, radius, useTheme } from '../theme';
import {
  ageOn,
  api,
  ApiError,
  fullName,
  pagePath,
  personPath,
  RELATIONSHIP_OPTIONS,
  RELATIONSHIPS,
  hasBeta,
  showDate,
  sportsLabel,
  toIsoDate,
  typeDate,
  USERNAME_RULES,
  validUsername,
  type ApiLink,
  type ApiUser,
  type ParentInvite,
  type Relationship,
  type SyncData,
  type YouthPerson,
} from './api';
import type { AccountTab } from './AccountScreen';
import { CalendarFeedLinks } from './CalendarFeed';
import { CloseAccount } from './CloseAccount';
import { NotificationSettings } from './NotificationSettingsScreen';
import { ProfilePhoto, showsProfilePhoto } from './ProfilePhoto';
import { useOpenPage } from './routes';
import { Button, Card, Checkbox, confirm, copy, Dropdown, Field, Message, NameLink, SportCheckboxes } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

// A parent or guardian adds their child, or edits one of their children. The server links a new youth to whoever
// added them. Their other parents are invited from the youth's page afterwards.
export function YouthForm({
  youth,
  link,
  onSaved,
  onCancel,
}: {
  youth?: ApiUser;
  // When editing, how this user is linked to the youth, which says how they're related.
  link?: ApiLink;
  onSaved: (data: SyncData, id: number) => void;
  onCancel?: () => void;
}) {
  const { t } = useTheme();
  const [firstName, setFirstName] = useState(youth?.firstName ?? '');
  const [lastName, setLastName] = useState(youth?.lastName ?? '');
  const [username, setUsername] = useState(youth?.username ?? '');
  const [birthDate, setBirthDate] = useState(youth?.birthDate ? showDate(youth.birthDate) : '');
  const [email, setEmail] = useState(youth?.email ?? '');
  const [phone, setPhone] = useState(youth?.phone ?? '');
  const [sports, setSports] = useState<Sport[]>(youth?.sports ?? []);
  const [canRsvp, setCanRsvp] = useState(youth?.canRsvp ?? false);
  // Youth trying out more than one sport say which they play. A new youth doesn't have the beta yet.
  const chooseSports = hasBeta(youth ?? null, 'multisport');
  const [relationship, setRelationship] = useState<Relationship | ''>(link?.relationship ?? '');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    if (!firstName.trim()) {
      setError('Enter a first name.');
      return;
    }
    if (username && !validUsername(username)) {
      setError(`Usernames are ${USERNAME_RULES.toLowerCase()}`);
      return;
    }
    setError(null);
    setBusy(true);
    if (!youth && !relationship) {
      setError("Choose how you're related to them.");
      return;
    }
    const isoBirthDate = toIsoDate(birthDate);
    if (!isoBirthDate) {
      setError('Enter the date of birth as MM/DD/YYYY.');
      return;
    }
    const fields = { firstName, lastName, username, birthDate: isoBirthDate, email, phone, ...(chooseSports && { sports }) };
    // Only their parents change it, once the player is added.
    const rsvpField = youth ? { canRsvp } : {};
    try {
      let id: number;
      let res;
      if (youth) {
        id = youth.id;
        const relationshipChanged = link && relationship && relationship !== link.relationship;
        res = await api.save({
          users: [{ id, type: 'youth', ...fields, ...rsvpField, updatedAt: Date.now() }],
          ...(relationshipChanged && { links: [{ id: link.id, relationship, updatedAt: Date.now() }] }),
        });
        const rejected = res.rejected.find((r) => (r.type === 'users' && r.id === id) || (r.type === 'links' && r.id === link?.id));
        if (rejected) {
          setError(rejected.reason);
          return;
        }
      } else {
        id = (await api.addYouth(fields, relationship || undefined)).user.id;
        res = await api.load();
      }
      onSaved(res.changes, id);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <View>
      <Message text={error} />
      <View style={{ marginBottom: 12 }}>
        <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 6 }}>How are you related to them?</Text>
        <Dropdown options={RELATIONSHIP_OPTIONS} value={relationship} onChange={setRelationship} label="How are you related to them?" />
      </View>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
        <Field label="First name" value={firstName} onChangeText={setFirstName} />
        <Field label="Last name" value={lastName} onChangeText={setLastName} />
        <Field
          label="Date of birth"
          value={birthDate}
          onChangeText={(text) => setBirthDate(typeDate(text))}
          placeholder="MM/DD/YYYY"
          inputMode="numeric"
          hint="At 18 they can switch to their own adult account."
        />
      </View>
      <Field
        label="Username (optional)"
        value={username}
        // Spaces can't be typed; capitals are kept lowercase.
        onChangeText={(text) => setUsername(text.replace(/\s/g, '').toLowerCase())}
        autoCapitalize="none"
        autoCorrect={false}
        maxLength={30}
        placeholder="e.g. sam_lee"
        hint={`Gives them a player page at /player/${username || 'sam_lee'}. ${USERNAME_RULES}`}
      />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
        <Field
          label="Player's email (optional)"
          value={email}
          onChangeText={setEmail}
          autoCapitalize="none"
          inputMode="email"
        />
        <Field
          label="Player's phone (optional)"
          value={phone}
          onChangeText={setPhone}
          inputMode="tel"
        />
      </View>
      {chooseSports && (
        <>
          <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 2 }}>Sports they play</Text>
          <SportCheckboxes value={sports} onChange={setSports} />
        </>
      )}
      {youth && (
        <View style={{ marginBottom: 12 }}>
          <Checkbox
            checked={canRsvp}
            label="Can sign up and RSVP on their own"
            detail="They can sign up for coaching and other events, and say whether they're going to their teams' practices and games. You always can for them."
            onPress={() => setCanRsvp((v) => !v)}
          />
        </View>
      )}
      <View style={{ flexDirection: 'row', gap: 8 }}>
        <Button label={youth ? 'Save changes' : 'Add player'} onPress={save} busy={busy} />
        {onCancel && <Button label="Cancel" kind="secondary" onPress={onCancel} />}
      </View>
    </View>
  );
}

// How someone is related to a youth, like "Grandparent".
function linkText(person: YouthPerson) {
  return RELATIONSHIPS.find((r) => r.key === person.relationship)?.label ?? 'Parent or guardian';
}

// This youth's parents and guardians, you included, and how to reach them.
function YouthPeople({ people, error, empty }: { people: YouthPerson[] | null; error: string | null; empty?: string }) {
  const { t } = useTheme();
  if (error) return <Message text={error} />;
  if (!people) return <ActivityIndicator style={{ alignSelf: 'flex-start', marginBottom: 10 }} />;
  if (people.length === 0 && empty) return <Text style={{ color: t.muted, marginBottom: 10 }}>{empty}</Text>;
  return (
    <View style={{ gap: 10, marginBottom: 10 }}>
      {people.map((p) => (
        <Text key={p.user.id} selectable style={{ color: t.mutedStrong, lineHeight: 20 }}>
          <NameLink person={p.user} /> · {linkText(p)}
          {p.you && ' (you)'}
          {'\n'}
          {[p.email, p.phone].filter(Boolean).join(' · ') || 'No email or phone.'}
        </Text>
      ))}
    </View>
  );
}

// Where an invite went, how they're related, and whether that email or phone already has an account.
function inviteText(invite: ParentInvite) {
  const address = invite.email ?? invite.phone;
  const related = RELATIONSHIPS.find((r) => r.key === invite.relationship)?.label;
  return [address, related, invite.hasAccount ? 'Has an account' : 'No account yet'].filter(Boolean).join(' · ');
}

// Invites this youth's parents or guardians by email or phone, and lists the invites they haven't accepted yet.
function ParentInvites({ youth, titleStyle }: { youth: ApiUser; titleStyle: object }) {
  const { t } = useTheme();
  const kid = youth.firstName || 'this player';
  const [invites, setInvites] = useState<ParentInvite[] | null>(null);
  const [address, setAddress] = useState('');
  const [relationship, setRelationship] = useState<Relationship | ''>('');
  const [text, setText] = useState<{ phone: string; message: string } | null>(null);
  const [note, setNote] = useState<{ text: string; kind: 'error' | 'success' } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = () =>
    api.parentInvites(youth.id).then(
      (res) => setInvites(res.invites),
      (e) => setNote({ text: errorText(e), kind: 'error' }),
    );

  useEffect(() => {
    load();
  }, [youth.id]);

  const run = async (key: string, action: () => Promise<void>) => {
    setNote(null);
    setBusy(key);
    try {
      await action();
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(null);
    }
  };

  // An email gets the invite from us. For a phone, you text it from your own phone. Sending an invite again
  // keeps how they're related.
  const send = (to: string, key: string) => {
    if (key === 'add' && !relationship) {
      setNote({ text: `Choose how they're related to ${kid}.`, kind: 'error' });
      return;
    }
    return run(key, async () => {
      setText(null);
      const res = await api.inviteParent(
        youth.id,
        to.includes('@') ? { email: to } : { phone: to },
        key === 'add' ? relationship || undefined : undefined,
      );
      if (res.message) setText({ phone: res.phone!, message: res.message });
      else setNote({ text: res.detail ?? 'Invite sent.', kind: 'success' });
      if (key === 'add') {
        setAddress('');
        setRelationship('');
      }
      await load();
    });
  };

  const cancel = async (invite: ParentInvite) => {
    if (!(await confirm(`Cancel the invite to ${invite.email ?? invite.phone}? Its link will stop working.`, 'Cancel invite')))
      return;
    run(`cancel-${invite.id}`, async () => {
      await api.cancelParentInvite(invite.id);
      await load();
    });
  };

  const copied = (ok: boolean) =>
    setNote(
      ok ? { text: 'Copied.', kind: 'success' } : { text: "Couldn't copy. Select the text and copy it instead.", kind: 'error' },
    );

  const body = { color: t.mutedStrong, marginBottom: 10, lineHeight: 20 };
  const quote = { backgroundColor: t.surface, color: t.text, padding: 12, borderRadius: radius.md, marginBottom: 10, lineHeight: 20 };
  // A youth who runs their own account asks a parent or guardian to link from it instead.
  const canAdd = !youth.claimed;
  if (!canAdd && invites?.length === 0) return null;

  return (
    <>
      <Text style={titleStyle}>Invite a parent or guardian</Text>
      <View
        style={{
          borderWidth: 1,
          borderColor: t.border,
          borderRadius: radius.md,
          padding: 14,
          marginBottom: 10,
          backgroundColor: t.background,
        }}
      >
        <Message text={note?.text ?? null} kind={note?.kind} />
        {canAdd && (
          <>
            <Text style={body}>Once they accept, they can see {kid}'s stats and manage their account.</Text>
            <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 6 }}>How are they related to {kid}?</Text>
            <Dropdown
              options={RELATIONSHIP_OPTIONS}
              value={relationship}
              onChange={setRelationship}
              label={`How are they related to ${kid}?`}
            />
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'flex-start', columnGap: 8 }}>
              <Field
                label="Their email or phone"
                value={address}
                onChangeText={setAddress}
                autoCapitalize="none"
                autoCorrect={false}
                hint="We email the invite to an email address. For a phone number, you text it from your phone."
                onSubmitEditing={() => address.trim() && send(address.trim(), 'add')}
              />
              <View style={{ marginTop: 24 }}>
                <Button
                  label="Invite"
                  onPress={() => send(address.trim(), 'add')}
                  busy={busy === 'add'}
                  disabled={!address.trim()}
                />
              </View>
            </View>
          </>
        )}
        {text && (
          <>
            <Text style={body}>Send this to {text.phone} from your phone:</Text>
            <Text selectable style={quote}>
              {text.message}
            </Text>
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 10 }}>
              <Button label="Copy message" onPress={() => copy(text.message).then(copied)} />
              <Button
                label="Open in Messages"
                kind="secondary"
                onPress={() => Linking.openURL(`sms:${text.phone}?&body=${encodeURIComponent(text.message)}`)}
              />
            </View>
          </>
        )}
        <Text style={{ color: t.mutedStrong, fontWeight: '600', marginTop: 4, marginBottom: 6 }}>Waiting to accept</Text>
        {!invites ? (
          <ActivityIndicator style={{ alignSelf: 'flex-start' }} />
        ) : invites.length === 0 ? (
          <Text style={{ color: t.muted }}>No invites waiting.</Text>
        ) : (
          <View style={{ gap: 12 }}>
            {invites.map((invite) => (
              <View key={invite.id}>
                <Text selectable style={{ color: t.text, lineHeight: 20 }}>
                  {inviteText(invite)}
                </Text>
                <Text style={{ color: t.muted, fontSize: font.sm, lineHeight: 18, marginBottom: 6 }}>
                  Invited by {fullName(invite.invitedBy)} on {formatDate(invite.sentAt)} ·{' '}
                  {invite.expired ? 'Expired' : `Expires ${formatDate(invite.expiresAt)}`}
                </Text>
                <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
                  <Button
                    label={invite.email ? 'Email again' : 'Text again'}
                    kind="secondary"
                    onPress={() => send((invite.email ?? invite.phone)!, `send-${invite.id}`)}
                    busy={busy === `send-${invite.id}`}
                  />
                  <Button
                    label="Cancel invite"
                    kind="danger"
                    onPress={() => cancel(invite)}
                    busy={busy === `cancel-${invite.id}`}
                  />
                </View>
              </View>
            ))}
          </View>
        )}
      </View>
    </>
  );
}

// One of your children, one tab at a time, laid out like your own account.
export function ManageYouth({
  youth,
  link,
  tab,
  onChanged,
}: {
  youth: ApiUser;
  link: ApiLink;
  tab: AccountTab;
  onChanged: (data: SyncData, note?: string | null) => void;
}) {
  const { t } = useTheme();
  const openPage = useOpenPage();
  const kid = youth.firstName || 'this player';
  const [editing, setEditing] = useState(false);
  const [loginUrl, setLoginUrl] = useState<string | null>(null);
  const [note, setNote] = useState<{ text: string; kind: 'error' | 'success' } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [people, setPeople] = useState<YouthPerson[] | null>(null);
  const [peopleError, setPeopleError] = useState<string | null>(null);

  // Loaded again when your own link changes, like editing how you're related.
  useEffect(() => {
    setPeopleError(null);
    api.youthPeople(youth.id).then(
      (res) => setPeople(res.people),
      (e) => setPeopleError(errorText(e)),
    );
  }, [youth.id, link.updatedAt]);

  const run = async (key: string, action: () => Promise<void>) => {
    setNote(null);
    setBusy(key);
    try {
      await action();
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(null);
    }
  };

  const stopJuniorCoach = async () => {
    if (!(await confirm(`Turn off Junior Coach for ${kid}? They'll stop coaching the players they coach now.`, 'Turn off'))) return;
    run('junior', async () => {
      await api.stopJuniorCoach(youth.id);
      onChanged((await api.load()).changes, `${kid} isn't a Junior Coach anymore.`);
    });
  };

  const makeLoginLink = () =>
    run('login', async () => {
      setLoginUrl((await api.loginLink(youth.id)).url);
    });

  const remove = async () => {
    // The youth's other parents and guardians are told when one of them removes the youth.
    const otherFamily = !!people?.some((p) => !p.you);
    const told = otherFamily ? ` ${kid}'s other parents and guardians will be notified that you removed them.` : '';
    if (!(await confirm(`Remove ${fullName(youth)} from your players? Their stats are kept.${told}`, 'Remove'))) return;
    run('remove', async () => {
      const res = await api.save({ links: [{ id: link.id, deleted: true, updatedAt: Date.now() }] });
      onChanged(res.changes);
    });
  };

  const copied = (ok: boolean) => setNote(ok ? { text: 'Copied.', kind: 'success' } : { text: "Couldn't copy. Select the text and copy it instead.", kind: 'error' });

  const closed = async () => onChanged((await api.load()).changes);

  const sectionTitle = { fontSize: font.md, fontWeight: '700' as const, color: t.heading, marginTop: 20, marginBottom: 6 };
  const body = { color: t.mutedStrong, marginBottom: 10, lineHeight: 20 };
  const quote = { backgroundColor: t.background, color: t.text, padding: 12, borderRadius: radius.md, marginBottom: 10, lineHeight: 20 };

  return (
    <View style={{ maxWidth: 720, width: '100%', gap: 16 }}>
      {note && <Message text={note.text} kind={note.kind} />}

      {tab === 'profile' && (
        <Card title="Profile">
          {showsProfilePhoto(youth) && <ProfilePhoto user={youth} managed canChange />}
          {editing ? (
            <YouthForm
              youth={youth}
              link={link}
              onCancel={() => setEditing(false)}
              onSaved={(data) => {
                setEditing(false);
                onChanged(data);
              }}
            />
          ) : (
            <>
              {youth.username && youth.hasPage && (
                <Text style={body}>
                  Player page:{' '}
                  <Text accessibilityRole="link" style={{ color: t.accent }} onPress={() => openPage(personPath('player', youth.username!))}>
                    {pagePath('player', youth.username)}
                  </Text>
                </Text>
              )}
              <Text style={body}>
                {[youth.email, youth.phone].filter(Boolean).join(' · ') || 'No email or phone.'}
                {youth.birthDate && `\nBorn ${showDate(youth.birthDate)} (age ${ageOn(youth.birthDate)})`}
                {(youth.sports?.length ?? 0) > 1 && `\nPlays ${sportsLabel(youth.sports)}`}
                {youth.juniorCoach && `\n${kid} is a Junior Coach.`}
              </Text>
              {youth.juniorCoach && (
                <View style={{ flexDirection: 'row', marginBottom: 12 }}>
                  <Button label="Turn off Junior Coach" kind="secondary" onPress={stopJuniorCoach} busy={busy === 'junior'} />
                </View>
              )}
              {youth.claimed ? (
                <Text style={body}>{kid} has set up their own account, so only they can change their profile.</Text>
              ) : (
                <View style={{ flexDirection: 'row' }}>
                  <Button label="Edit" kind="secondary" onPress={() => setEditing(true)} />
                </View>
              )}
            </>
          )}
        </Card>
      )}

      {tab === 'login' && (
        <>
          {!youth.deactivated && (
            <Card title={`Log ${kid} in on their device`}>
              <Text style={body}>
                Make a one-time link and send it to {kid}. It logs them in on the website or in the app, works once, and expires in 7 days. Opening it
                doesn't use it up; choosing Log in does.
              </Text>
              <View style={{ flexDirection: 'row' }}>
                <Button label="Make a login link" kind="secondary" onPress={makeLoginLink} busy={busy === 'login'} />
              </View>
              {loginUrl && (
                <>
                  <Text selectable style={[quote, { marginTop: 10 }]}>
                    {loginUrl}
                  </Text>
                  <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
                    <Button label="Copy link" onPress={() => copy(loginUrl).then(copied)} />
                    {youth.email && (
                      <Button
                        label={`Email to ${kid}`}
                        kind="secondary"
                        onPress={() =>
                          Linking.openURL(
                            `mailto:${youth.email}?subject=${encodeURIComponent('Your EveryGameHQ login')}&body=${encodeURIComponent(
                              `Open this link on your own phone or computer to log in to EveryGameHQ:\n${loginUrl}`,
                            )}`,
                          )
                        }
                      />
                  )}
                </View>
              </>
            )}
          </Card>
          )}
          <CloseAccount youth={youth} onDone={closed} />
        </>
      )}

      {tab === 'notifications' && <NotificationSettings user={youth} youthId={youth.id} />}

      {tab === 'calendar' && (
        <Card title={`A calendar link just for ${kid}`}>
          <Text style={body}>
            Your own calendar link, on the Calendar page, already has {kid}'s schedule. This one has only theirs, for {kid}'s phone or
            another family member.
          </Text>
          <CalendarFeedLinks person={youth} child />
        </Card>
      )}

      {tab === 'family' && (
        <>
          <Card title="Parents and guardians">
            <YouthPeople people={people} error={peopleError} />
            <ParentInvites youth={youth} titleStyle={sectionTitle} />
          </Card>
          <Card title="Remove">
            <Text style={body}>Stop seeing {kid} in your players. Their stats stay on their account.</Text>
            <View style={{ flexDirection: 'row' }}>
              <Button label="Remove from my players" kind="danger" onPress={remove} busy={busy === 'remove'} />
            </View>
          </Card>
        </>
      )}
    </View>
  );
}
