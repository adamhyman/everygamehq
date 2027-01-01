// /marketing: coaches, and organizations' admins, writing messages and event invites to the families of players
// they've coached in the last year (backend/outreach). The Message Builder chooses who by age, by the events they
// came to, and youth or adults, and fills in each family's names; drafts are kept until they're sent.
import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, Text, View } from 'react-native';

import { formatDate } from '../dates';
import { font, radius, useTheme } from '../theme';
import {
  api,
  ApiError,
  fullName,
  hasRole,
  type ApiUser,
  type Audience,
  type CoachMessage,
  type MessageBuilder,
  type MessageDraft,
  type MessageFilters,
  type MessageVia,
  type OrganizationRef,
} from './api';
import { longDate, timeRange } from './CoachScheduleScreen';
import { Button, Card, Checkbox, Choice, confirm, Dropdown, Field, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

// Coaches send as themselves, and organizations' admins as the organization.
export const canMarket = (user: ApiUser) => hasRole(user, 'coach') || !!user.organizationsRun?.length;

// What can be filled in, with what each is. The event ones are for an invite.
const FILL_INS = [
  { key: 'first name', about: 'Their first name' },
  { key: 'player', about: "Their child's first name, or “you” for an adult player" },
  { key: 'event link', about: "The event's page", event: true },
  { key: 'event day', about: 'Like Saturday, January 9', event: true },
  { key: 'event time', about: 'Like 8:00 AM to 10:00 AM', event: true },
];

// The text with its fill-ins replaced, as the server does it (backend/outreach/fill.py).
const fillIn = (text: string, values: Record<string, string>) =>
  text.replace(/\{([^{}]*)\}/g, (found, name: string) => values[name.toLowerCase().split(/\s+/).filter(Boolean).join(' ')] ?? found);

const people = (n: number) => `${n} ${n === 1 ? 'person' : 'people'}`;

// An age typed in, or undefined for none.
const ageOf = (text: string) => (/^\d{1,3}$/.test(text.trim()) ? Number(text.trim()) : undefined);

// Who it goes to: how many people, and a list by player that opens.
function Recipients({
  audience,
  invite,
  from,
  via,
  sender,
}: {
  audience: Audience | null;
  invite: boolean;
  from: string;
  via: MessageVia;
  // Who it's from, as "you" or the organization's name.
  sender: string;
}) {
  const { t } = useTheme();
  const [open, setOpen] = useState(false);
  if (!audience) return <ActivityIndicator style={{ alignSelf: 'flex-start', marginBottom: 10 }} />;
  const { players, recipients, noBirthDate, notReached } = audience;
  return (
    <View style={{ marginBottom: 12 }}>
      {players.length === 0 ? (
        <Text style={{ color: t.muted, lineHeight: 20 }}>
          {invite
            ? `Nobody to invite: the players ${from} coached in the last year who fit are signed up already, or there are none.`
            : `Nobody fits. Messages go to the families of players ${from} coached in the last year, on a team or at an event.`}
        </Text>
      ) : (
        <Text style={{ color: t.mutedStrong, lineHeight: 20 }}>
          Goes to {people(recipients)}: the parents and guardians of {players.length} {players.length === 1 ? 'player' : 'players'}, or
          the players themselves if they're adults.{' '}
          <Text accessibilityRole="button" style={{ color: t.accent }} onPress={() => setOpen((v) => !v)}>
            {open ? 'Hide who' : 'See who'}
          </Text>
        </Text>
      )}
      {!!notReached && (
        <Text style={{ color: t.muted, lineHeight: 20, marginTop: 4 }}>
          {via === 'message'
            ? `${notReached} of ${recipients} won't be told about it: they don't have the app, turned off emails about messages, or muted their conversation with ${sender}. They'll see it next time they open EveryGameHQ.`
            : `${notReached} of ${recipients} won't get it: they turned off emails from coaches, or haven't verified an email address.`}
        </Text>
      )}
      {!!noBirthDate && (
        <Text style={{ color: t.muted, lineHeight: 20, marginTop: 4 }}>
          {noBirthDate} {noBirthDate === 1 ? "player isn't" : "players aren't"} included because nobody added their date of birth.
        </Text>
      )}
      {open &&
        players.map(({ player, to }) => (
          <Text key={player.id} style={{ color: t.text, lineHeight: 22, marginTop: 4 }}>
            {fullName(player)}
            <Text style={{ color: t.muted }}>
              {' · '}
              {to.length ? `to ${to.join(', ')}` : invite ? 'already invited, or no one to send it to' : 'no one to send it to'}
            </Text>
          </Text>
        ))}
    </View>
  );
}

// The message as one person will get it, a person at a time.
function Preview({ audience, subject, text, adultText }: { audience: Audience; subject: string; text: string; adultText: string }) {
  const { t } = useTheme();
  const [index, setIndex] = useState(0);
  const { people: everyone } = audience;
  if (everyone.length === 0 || !text.trim()) return null;
  const person = everyone[index % everyone.length];
  const values = { ...audience.fill, ...person.fill };
  return (
    <View style={{ borderWidth: 1, borderColor: t.grid, borderRadius: radius.md, padding: 14, marginBottom: 12, gap: 6 }}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
        <Text style={{ color: t.muted, fontWeight: '600' }}>
          What {person.name} gets{person.adult ? ' (an adult player)' : ''}
        </Text>
        {everyone.length > 1 && (
          <Text accessibilityRole="button" style={{ color: t.accent }} onPress={() => setIndex((i) => i + 1)}>
            Next person ({(index % everyone.length) + 1} of {everyone.length})
          </Text>
        )}
      </View>
      {!!subject.trim() && <Text style={{ color: t.heading, fontWeight: '700' }}>{fillIn(subject, values)}</Text>}
      <Text style={{ color: t.text, lineHeight: 22 }}>{fillIn(person.adult && adultText.trim() ? adultText : text, values)}</Text>
    </View>
  );
}

type Selection = { start: number; end: number };

// Writing a message or invite, choosing who it's for, and seeing it as each person will. draft: one saved before.
function Builder({
  organization,
  builder,
  draft,
  eventId,
  onSaved,
  onDone,
}: {
  organization?: OrganizationRef;
  builder: MessageBuilder;
  draft: CoachMessage | null;
  eventId: number | null;
  onSaved: () => void;
  onDone: (note: string) => void;
}) {
  const { t } = useTheme();
  const startEvent = draft ? (draft.eventId ?? null) : eventId;
  const [invite, setInvite] = useState(startEvent !== null);
  const [chosenVia, setVia] = useState<MessageVia>(draft?.via ?? 'message');
  const via: MessageVia = builder.canMessage ? chosenVia : 'email';
  const asMessage = via === 'message';
  const [event, setEvent] = useState<number | null>(startEvent ?? builder.upcoming[0]?.id ?? null);
  const [subject, setSubject] = useState(draft?.subject ?? '');
  const [text, setText] = useState(draft?.text ?? '');
  const [adultText, setAdultText] = useState(draft?.adultText ?? '');
  const filters = draft?.filters ?? {};
  const [players, setPlayers] = useState<NonNullable<MessageFilters['players']>>(filters.players ?? 'all');
  const [minAge, setMinAge] = useState(filters.minAge?.toString() ?? '');
  const [maxAge, setMaxAge] = useState(filters.maxAge?.toString() ?? '');
  const [noAge, setNoAge] = useState(!!filters.noAge);
  const [came, setCame] = useState<number[]>(filters.eventIds ?? []);
  const [allPast, setAllPast] = useState(false);
  const [audience, setAudience] = useState<Audience | null>(null);
  const [draftId, setDraftId] = useState(draft?.id);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState<'send' | 'save' | null>(null);
  // Where fill-ins go: the field last typed in, at its cursor.
  const [field, setField] = useState<'text' | 'adultText'>('text');
  const selection = useRef<Record<'text' | 'adultText', Selection | null>>({ text: null, adultText: null });

  const invitingTo = invite ? builder.upcoming.find((e) => e.id === event) : undefined;
  const chosen: MessageFilters = {
    ...(ageOf(minAge) !== undefined && { minAge: ageOf(minAge) }),
    ...(ageOf(maxAge) !== undefined && { maxAge: ageOf(maxAge) }),
    ...(noAge && { noAge }),
    ...(came.length && { eventIds: came }),
    players,
  };
  const about = invitingTo ? { eventId: invitingTo.id } : { ...(organization && { organizationId: organization.id }) };
  const key = JSON.stringify([about, chosen, via]);

  // Who it goes to, again once the choices stop changing.
  useEffect(() => {
    let current = true;
    setAudience(null);
    const timer = setTimeout(() => {
      api.audience({ ...about, filters: chosen, via }).then(
        (found) => {
          if (!current) return;
          setAudience(found);
          setError(null);
        },
        (e) => current && setError(errorText(e)),
      );
    }, 300);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [key]);

  const chooseEvent = (id: number) => {
    setEvent(id);
    // Its ages, when none are chosen yet.
    const found = builder.upcoming.find((e) => e.id === id);
    if (found && !minAge && !maxAge) {
      if (found.minAge !== null) setMinAge(String(found.minAge));
      if (found.maxAge !== null) setMaxAge(String(found.maxAge));
    }
  };

  const insert = (name: string) => {
    const value = field === 'text' ? text : adultText;
    const at = selection.current[field] ?? { start: value.length, end: value.length };
    const added = `{${name}}`;
    const next = value.slice(0, at.start) + added + value.slice(at.end);
    selection.current[field] = { start: at.start + added.length, end: at.start + added.length };
    (field === 'text' ? setText : setAdultText)(next);
  };

  const body = (): MessageDraft => ({ ...about, via, subject: invitingTo || asMessage ? '' : subject, text, adultText, filters: chosen });

  const save = async () => {
    setError(null);
    setNote(null);
    setBusy('save');
    try {
      const saved = await api.sendMessage({ ...body(), draft: true }, draftId);
      setDraftId(saved.id);
      setNote('Draft saved.');
      onSaved();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  };

  const send = async () => {
    if (!audience) return;
    const what = invitingTo ? `an invite to ${invitingTo.title}` : 'this message';
    if (!(await confirm(`Send ${what} to ${people(audience.recipients)}? It can't be taken back.`, 'Send'))) return;
    setError(null);
    setNote(null);
    setBusy('send');
    try {
      const sent = await api.sendMessage(body(), draftId);
      onDone(`Sent to ${people(sent.sentTo)}.`);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  };

  const left = builder.weeklyLimit - builder.sentThisWeek;
  const from = organization ? `${organization.name} has` : "you've";
  const past = allPast ? builder.past : builder.past.slice(0, 8);
  const hasAdults = !!audience?.people.some((p) => p.adult);
  const fieldProps = (which: 'text' | 'adultText') => ({
    onFocus: () => setField(which),
    onSelectionChange: (e: { nativeEvent: { selection: Selection } }) => {
      selection.current[which] = e.nativeEvent.selection;
    },
  });

  return (
    <View>
      <Message text={error} />
      <Message kind="success" text={note} />

      <Text style={{ fontSize: font.md, fontWeight: '700', color: t.heading, marginBottom: 8 }}>What it is</Text>
      <Choice
        options={[
          { key: 'news', label: 'News' },
          { key: 'invite', label: 'Invite to an event' },
        ]}
        value={invite ? 'invite' : 'news'}
        onChange={(v) => setInvite(v === 'invite')}
      />
      {invite &&
        (builder.upcoming.length === 0 ? (
          <Text style={{ color: t.muted, marginBottom: 12 }}>
            No upcoming events to invite to. Add one on your Calendar{organization ? ` or ${organization.name}'s page` : ''} first.
          </Text>
        ) : (
          <>
            <Dropdown
              label="Event"
              options={builder.upcoming.map((e) => ({ key: String(e.id), label: `${e.title} · ${longDate(e.date)}` }))}
              value={String(event ?? '')}
              onChange={(v) => chooseEvent(Number(v))}
            />
            {invitingTo && (
              <Text style={{ color: t.muted, marginTop: -6, marginBottom: 12 }}>
                {longDate(invitingTo.date)}, {timeRange(invitingTo.date, invitingTo.start, invitingTo.end)}, at {invitingTo.locationName}.
                Players already signed up, and families already invited, are left out.
              </Text>
            )}
          </>
        ))}

      <Text style={{ fontSize: font.md, fontWeight: '700', color: t.heading, marginBottom: 8, marginTop: 4 }}>Who it's for</Text>
      <Choice
        options={[
          { key: 'all', label: 'All players' },
          { key: 'youth', label: 'Youth players (to their parents)' },
          { key: 'adults', label: 'Adult players' },
        ]}
        value={players}
        onChange={setPlayers}
      />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
        <Field label="Youngest age" value={minAge} onChangeText={setMinAge} keyboardType="number-pad" maxLength={3} placeholder="Any" />
        <Field label="Oldest age" value={maxAge} onChangeText={setMaxAge} keyboardType="number-pad" maxLength={3} placeholder="Any" />
      </View>
      {(!!minAge.trim() || !!maxAge.trim()) && (
        <Checkbox checked={noAge} label="Include players with no date of birth" onPress={() => setNoAge((v) => !v)} />
      )}
      {builder.past.length > 0 && (
        <View style={{ marginTop: 8, marginBottom: 8 }}>
          <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 2 }}>Came to</Text>
          <Text style={{ color: t.muted, fontSize: font.sm, marginBottom: 4 }}>
            Choose events to send it only to players who came to any of them. None chosen is everyone {from} coached.
          </Text>
          {past.map((e) => (
            <Checkbox
              key={e.id}
              checked={came.includes(e.id)}
              label={e.title}
              detail={longDate(e.date)}
              onPress={() => setCame((ids) => (ids.includes(e.id) ? ids.filter((id) => id !== e.id) : [...ids, e.id]))}
            />
          ))}
          {builder.past.length > past.length && (
            <Text accessibilityRole="button" style={{ color: t.accent, marginTop: 4 }} onPress={() => setAllPast(true)}>
              Show all {builder.past.length} events
            </Text>
          )}
        </View>
      )}
      <Recipients audience={audience} invite={!!invitingTo} from={from} via={via} sender={organization ? organization.name : 'you'} />

      {builder.canMessage && (
        <>
          <Text style={{ fontSize: font.md, fontWeight: '700', color: t.heading, marginBottom: 8, marginTop: 4 }}>Send as</Text>
          <Choice
            options={[
              { key: 'message', label: 'Message in EveryGameHQ' },
              { key: 'email', label: 'Email' },
            ]}
            value={via}
            onChange={setVia}
          />
          <Text style={{ color: t.muted, marginTop: -4, marginBottom: 12, lineHeight: 20 }}>
            {asMessage
              ? organization
                ? `Each family gets it in their conversation with ${organization.name} in Messages, where they can reply. All of ${organization.name}'s admins see their replies and answer as ${organization.name}. They're told it's waiting as they chose for messages, and that it went to other families too.`
                : "Each family gets it in their conversation with you in Messages, where they can reply. They're told it's waiting as they chose for messages, and that it went to other families too."
              : 'Each family gets it by email, with a link to reply to you in Messages.'}
          </Text>
        </>
      )}

      <Text style={{ fontSize: font.md, fontWeight: '700', color: t.heading, marginBottom: 8, marginTop: 4 }}>Message</Text>
      {!invitingTo && !asMessage && (
        <Field label="Subject" value={subject} onChangeText={setSubject} maxLength={120} placeholder="Summer camp sign-ups are open" />
      )}
      <Field
        label={invitingTo ? 'Note (optional)' : 'Message'}
        value={text}
        onChangeText={setText}
        multiline
        numberOfLines={8}
        maxLength={5000}
        placeholder={
          invitingTo
            ? 'Hi {first name},\n\nI\'m running a clinic {event day} from {event time}. It would be great if {player} can come!\n\nThanks,\nCoach'
            : 'Hi {first name},\n\n…'
        }
        hint={
          invitingTo
            ? asMessage
              ? `Under it, they see ${invitingTo.title} with a button to its page, where they sign up.`
              : `Their email has a button to ${invitingTo.title}'s page, where they sign up.`
            : undefined
        }
        {...fieldProps('text')}
      />
      {hasAdults && (
        <Field
          label="For adult players (optional)"
          value={adultText}
          onChangeText={setAdultText}
          multiline
          numberOfLines={4}
          maxLength={5000}
          hint="Adult players get the message themselves, with {player} as “you”. Write something else for them here."
          {...fieldProps('adultText')}
        />
      )}
      <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 6 }}>
        Fill in{hasAdults ? (field === 'text' ? ' (in the message)' : ' (for adult players)') : ''}
      </Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
        {FILL_INS.filter((f) => !f.event || invitingTo).map((f) => (
          <Pressable
            key={f.key}
            onPress={() => insert(f.key)}
            accessibilityRole="button"
            accessibilityHint={f.about}
            style={{ borderWidth: 1, borderColor: t.border, borderRadius: radius.xl, paddingHorizontal: 10, paddingVertical: 5 }}
          >
            <Text style={{ color: t.text }}>
              {`{${f.key}}`}
              <Text style={{ color: t.muted }}> · {f.about}</Text>
            </Text>
          </Pressable>
        ))}
      </View>
      {audience && <Preview audience={audience} subject={invitingTo || asMessage ? '' : subject} text={text} adultText={adultText} />}

      <Text style={{ color: t.muted, marginBottom: 10 }}>
        {left > 0
          ? `${organization ? organization.name : 'You'} can send ${left} more ${left === 1 ? 'message or invite' : 'messages and invites'} this week. Families can stop your messages at any time.`
          : `${organization ? organization.name : 'You'} sent ${builder.weeklyLimit} this week, the most there can be${builder.nextAt ? `. The next can go out ${formatDate(builder.nextAt)}` : ''}.`}
      </Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        <Button
          label={invitingTo ? 'Send invites' : 'Send'}
          onPress={send}
          busy={busy === 'send'}
          disabled={!!busy || left <= 0 || !audience?.recipients || (invite && !invitingTo) || (!invitingTo && ((!asMessage && !subject.trim()) || !text.trim()))}
        />
        <Button label="Save draft" kind="secondary" onPress={save} busy={busy === 'save'} disabled={!!busy} />
      </View>
    </View>
  );
}

// Sent messages, or drafts, newest first. Drafts open in the builder.
function MessageList({
  title,
  messages,
  onOpen,
  onDelete,
}: {
  title: string;
  messages: CoachMessage[];
  onOpen?: (message: CoachMessage) => void;
  onDelete?: (message: CoachMessage) => void;
}) {
  const { t } = useTheme();
  const [open, setOpen] = useState<number | null>(null);
  if (messages.length === 0) return null;
  return (
    <Card title={title}>
      {messages.map((m, i) => (
        <View key={m.id} style={{ paddingVertical: 8, borderTopWidth: i ? 1 : 0, borderTopColor: t.grid }}>
          <Pressable onPress={() => setOpen(open === m.id ? null : m.id)} accessibilityRole="button">
            <Text style={{ color: t.text, fontWeight: '600' }}>
              {m.event ? `Invite to ${m.event.title}` : m.subject || (m.via === 'message' && m.text ? m.text.split('\n')[0] : 'No subject yet')}
            </Text>
            <Text style={{ color: t.muted, marginTop: 2 }}>
              {m.sentAt ? `${formatDate(m.sentAt)} · to ${people(m.sentTo)}` : `Started ${formatDate(m.createdAt)}`}
              {m.via === 'message' ? ' · in Messages' : ' · by email'}
            </Text>
            {open === m.id && !!m.text && <Text style={{ color: t.mutedStrong, marginTop: 6, lineHeight: 20 }}>{m.text}</Text>}
          </Pressable>
          {(onOpen || onDelete) && (
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 8 }}>
              {onOpen && <Button label="Open" kind="secondary" onPress={() => onOpen(m)} />}
              {onDelete && <Button label="Delete" kind="secondary" onPress={() => onDelete(m)} />}
            </View>
          )}
        </View>
      ))}
    </Card>
  );
}

export function MarketingScreen({
  user,
  organizationId,
  eventId,
}: {
  user: ApiUser;
  organizationId: number | null;
  eventId: number | null;
}) {
  const { t } = useTheme();
  const coach = hasRole(user, 'coach');
  const orgs = user.organizationsRun ?? [];
  // Who it's from: an organization's id, or 0 for the coach themselves.
  const [from, setFrom] = useState(() => (organizationId && orgs.some((o) => o.id === organizationId) ? organizationId : coach ? 0 : (orgs[0]?.id ?? 0)));
  const organization = orgs.find((o) => o.id === from);
  const [builder, setBuilder] = useState<MessageBuilder | null>(null);
  const [lists, setLists] = useState<{ messages: CoachMessage[]; drafts: CoachMessage[] }>({ messages: [], drafts: [] });
  const [draft, setDraft] = useState<CoachMessage | null>(null);
  // Starts the builder over, after sending or opening a draft.
  const [round, setRound] = useState(0);
  const [startEvent, setStartEvent] = useState(eventId);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    const id = organization?.id;
    api.messageBuilder(id).then(setBuilder, (e) => setError(errorText(e)));
    api.sentMessages(id).then(setLists, () => {});
  }, [organization?.id]);
  useEffect(load, [load]);

  if (!canMarket(user)) {
    return (
      <View style={{ maxWidth: 860, width: '100%', alignSelf: 'center' }}>
        <Card title="Marketing">
          <Text style={{ color: t.mutedStrong }}>Coaches and organizations' admins send messages and event invites here.</Text>
        </Card>
      </View>
    );
  }

  const restart = (next: CoachMessage | null) => {
    setDraft(next);
    setStartEvent(null);
    setRound((r) => r + 1);
  };

  const deleteDraft = async (m: CoachMessage) => {
    if (!(await confirm('Delete this draft?', 'Delete'))) return;
    try {
      await api.deleteDraft(m.id);
      if (draft?.id === m.id) restart(null);
      load();
    } catch (e) {
      setError(errorText(e));
    }
  };

  return (
    <View style={{ maxWidth: 860, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Text style={{ fontSize: font.xxl, fontWeight: '800', color: t.heading }}>Marketing</Text>
      <Text style={{ color: t.mutedStrong, lineHeight: 20, marginTop: -8 }}>
        Send news and event invites to the families of players {organization ? `${organization.name} has` : "you've"} coached in
        the last year, on a team or at an event. They get it on Notifications and by email, with their names filled in, and can
        reply to you in Messages.
      </Text>
      <Message text={error} />
      <Message kind="success" text={note} />
      {(coach ? 1 : 0) + orgs.length > 1 && (
        <Choice
          options={[...(coach ? [{ key: '0', label: 'From you' }] : []), ...orgs.map((o) => ({ key: String(o.id), label: `From ${o.name}` }))]}
          value={String(from)}
          onChange={(v) => {
            setFrom(Number(v));
            setBuilder(null);
            restart(null);
          }}
        />
      )}
      <Card title={draft ? 'Message Builder · draft' : 'Message Builder'}>
        {builder ? (
          <Builder
            key={`${from}-${round}`}
            organization={organization}
            builder={builder}
            draft={draft}
            eventId={startEvent}
            onSaved={load}
            onDone={(sent) => {
              setNote(sent);
              restart(null);
              load();
            }}
          />
        ) : (
          <ActivityIndicator style={{ alignSelf: 'flex-start' }} />
        )}
      </Card>
      <MessageList
        title="Drafts"
        messages={lists.drafts}
        onOpen={(m) => {
          setNote(null);
          restart(m);
        }}
        onDelete={deleteDraft}
      />
      <MessageList title="Sent" messages={lists.messages} />
    </View>
  );
}
