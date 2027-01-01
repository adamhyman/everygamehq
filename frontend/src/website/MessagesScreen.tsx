// Messages: conversations between adults, groups, and team chats (backend/messaging). New messages are checked for
// every few seconds while a conversation is open, and less often on the list.
import { useEffect, useRef, useState, type ComponentRef } from 'react';
import { ActivityIndicator, Platform, Pressable, ScrollView, Text, TextInput, View, useWindowDimensions } from 'react-native';

import { font, radius, useTheme } from '../theme';
import {
  api,
  ApiError,
  fullName,
  organizationPath,
  type ApiUser,
  type ChatMessage,
  type ChatRole,
  type CoachEventNotice,
  type Conversation,
  type ConversationPage,
  type MessagePeople,
  type NewConversation,
  type ReportReason,
} from './api';
import { longDate, timeRange } from './CoachScheduleScreen';
import { PollCard, PollForm } from './Polls';
import { ReportForm } from './ReportForm';
import { Button, Card, confirm, Field, Message } from './ui';

// How often an open conversation, and the list, check for new messages.
const CONVERSATION_EVERY = 4000;
const LIST_EVERY = 15000;

// Only adults have messages: a youth's parents and guardians get them for them.
export const canMessage = (user: ApiUser) => user.type === 'adult';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

// Told when messages are read here, so the unread count in the header or tab can be checked again.
const readListeners = new Set<() => void>();
export function onMessagesRead(listener: () => void) {
  readListeners.add(listener);
  return () => void readListeners.delete(listener);
}
const tellRead = () => readListeners.forEach((listener) => listener());

// Runs work every so often, while the page is showing in the browser.
function useEvery(ms: number, work: () => void) {
  const latest = useRef(work);
  latest.current = work;
  useEffect(() => {
    const id = setInterval(() => {
      if (Platform.OS === 'web' && document.visibilityState === 'hidden') return;
      latest.current();
    }, ms);
    return () => clearInterval(id);
  }, [ms]);
}

// When a message was sent: the time today, the day this week, and the date before that.
function when(ms: number) {
  const date = new Date(ms);
  const now = new Date();
  if (date.toDateString() === now.toDateString()) return date.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });
  if (now.getTime() - ms < 6 * 24 * 60 * 60 * 1000) return date.toLocaleDateString(undefined, { weekday: 'short' });
  return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
}

// The headings a team chat's members are listed under, in the order the server sends them. Other conversations
// have no roles, so one list.
const ROLE_HEADINGS: Record<ChatRole, string> = {
  coach: 'Coaches',
  manager: 'Team manager',
  admin: 'Admins',
  player: 'Players',
  family: 'Parents and guardians',
};

function groupByRole(members: NonNullable<Conversation['members']>) {
  const groups: { heading: string | null; people: typeof members }[] = [];
  for (const m of members) {
    const heading = m.role ? ROLE_HEADINGS[m.role] : null;
    const last = groups[groups.length - 1];
    if (last && last.heading === heading) last.people.push(m);
    else groups.push({ heading, people: [m] });
  }
  return groups;
}

const senderName = (m: ChatMessage) => (m.sender ? fullName(m.sender) : 'Former member');

// Who a message is from, as this person sees it: an organization's messages, to whoever it's with, are from the
// organization, with which of its admins wrote it.
const fromName = (m: ChatMessage, convo: Conversation) =>
  m.organization && !convo.asOrganization ? `${m.organization.name} · ${senderName(m)}` : senderName(m);

// The event a Marketing invite is for, under its note, with a link to its page where people sign up.
function EventInvite({ event, mine, spaced, goTo }: { event: CoachEventNotice; mine: boolean; spaced: boolean; goTo: (path: string) => void }) {
  const { t } = useTheme();
  const color = mine ? '#fff' : t.text;
  return (
    <View style={{ marginTop: spaced ? 8 : 0, padding: 10, borderRadius: radius.md, gap: 2, backgroundColor: mine ? 'rgba(255,255,255,0.15)' : t.surface }}>
      <Text style={{ color, fontWeight: '700' }}>{event.title}</Text>
      <Text style={{ color }}>
        {longDate(event.date)}, {timeRange(event.date, event.start, event.end)}, at {event.locationName}
      </Text>
      <Text
        accessibilityRole="link"
        onPress={() => goTo(event.path)}
        style={{ color: mine ? '#fff' : t.accent, fontWeight: '600', marginTop: 4, textDecorationLine: mine ? 'underline' : 'none' }}
      >
        {mine ? 'See it' : 'See it and sign up'}
      </Text>
    </View>
  );
}

function Badge({ count }: { count: number }) {
  const { t } = useTheme();
  return (
    <View style={{ minWidth: 22, height: 22, borderRadius: 11, paddingHorizontal: 6, backgroundColor: t.dangerSolid, alignItems: 'center', justifyContent: 'center' }}>
      <Text style={{ color: '#fff', fontSize: font.xs, fontWeight: '700' }}>{count > 99 ? '99+' : count}</Text>
    </View>
  );
}

export function MessagesScreen({ user, goTo }: { user: ApiUser; goTo: (path: string) => void }) {
  const { t } = useTheme();
  const [list, setList] = useState<Conversation[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = () =>
    api.conversations().then(
      (res) => {
        setList(res.conversations);
        setError(null);
      },
      (e) => setError(errorText(e)),
    );
  useEffect(() => {
    if (canMessage(user)) load();
  }, []);
  useEvery(LIST_EVERY, () => canMessage(user) && load());

  if (!canMessage(user)) {
    return (
      <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center' }}>
        <Card title="Messages">
          <Text style={{ color: t.text }}>Messages are for adults. Your parent or guardian gets messages for you.</Text>
        </Card>
      </View>
    );
  }

  return (
    <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center', gap: 16 }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
        <Text style={{ fontSize: font.xxl, fontWeight: '800', color: t.heading }}>Messages</Text>
        <Button label="New message" onPress={() => goTo('/messages/new')} />
      </View>
      <Message text={error} />
      {!list ? (
        <ActivityIndicator />
      ) : !list.length ? (
        <Card>
          <Text style={{ color: t.text }}>
            No conversations yet. Choose New message to write to a coach, a parent, or a player. Your teams' chats show
            here too once you're on a team.
          </Text>
        </Card>
      ) : (
        <View style={{ backgroundColor: t.surface, borderRadius: radius.lg, borderWidth: 1, borderColor: t.grid, overflow: 'hidden' }}>
          {list.map((c, i) => {
            const last = c.lastMessage;
            const preview = !last
              ? c.kind === 'team'
                ? 'Team chat. No messages yet.'
                : 'No messages yet.'
              : last.removed
                ? 'Message removed'
                : last.hidden
                  ? 'Message hidden while EveryGameHQ looks into a report'
                  : `${last.sender?.id === user.id ? 'You' : last.organization && !c.asOrganization ? last.organization.name : last.sender?.firstName || 'Former member'}: ${last.hasPoll ? 'Poll: ' : ''}${last.text || (last.marketing?.event ? `Invite to ${last.marketing.event.title}` : '')}`;
            return (
              <Pressable
                key={c.id}
                onPress={() => goTo(`/messages/${c.id}`)}
                accessibilityRole="link"
                accessibilityLabel={`${c.title}${c.unread ? `, ${c.unread} new` : ''}`}
                style={({ hovered }: { hovered?: boolean; pressed: boolean }) => ({
                  flexDirection: 'row',
                  alignItems: 'center',
                  gap: 12,
                  padding: 14,
                  borderTopWidth: i ? 1 : 0,
                  borderTopColor: t.grid,
                  backgroundColor: hovered ? t.chip : 'transparent',
                })}
              >
                <View style={{ flex: 1, gap: 2 }}>
                  <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
                    <Text numberOfLines={1} style={{ flexShrink: 1, fontSize: font.md, fontWeight: c.unread ? '800' : '600', color: t.heading }}>
                      {c.title}
                    </Text>
                    {c.kind === 'team' && <Text style={{ color: t.muted, fontSize: font.xs }}>Team chat</Text>}
                    {c.muted && <Text style={{ color: t.muted, fontSize: font.xs }}>Muted</Text>}
                  </View>
                  <Text numberOfLines={1} style={{ color: c.unread ? t.text : t.mutedStrong }}>
                    {preview}
                  </Text>
                </View>
                <View style={{ alignItems: 'flex-end', gap: 4 }}>
                  {last && <Text style={{ color: t.muted, fontSize: font.xs }}>{when(last.createdAt)}</Text>}
                  {c.unread > 0 && <Badge count={c.unread} />}
                </View>
              </Pressable>
            );
          })}
        </View>
      )}
    </View>
  );
}

// A conversation, by id or, for a team's chat, by the team's id.
export function ConversationScreen({
  id,
  teamId,
  user,
  goTo,
}: {
  id?: number;
  teamId?: number;
  user: ApiUser;
  goTo: (path: string) => void;
}) {
  const { t } = useTheme();
  const { height } = useWindowDimensions();
  const [convo, setConvo] = useState<Conversation | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [more, setMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<{ text: string; kind: 'error' | 'success' } | null>(null);
  const [draft, setDraft] = useState('');
  const [sending, setSending] = useState(false);
  const [selected, setSelected] = useState<number | null>(null);
  // The message being reported, and the ones you reported but chose to see anyway.
  const [reporting, setReporting] = useState<number | null>(null);
  const [shownAnyway, setShownAnyway] = useState<number[]>([]);
  const [showMembers, setShowMembers] = useState(false);
  const [renaming, setRenaming] = useState<string | null>(null);
  // Reporting the other person, in a conversation between two people.
  const [reportingPerson, setReportingPerson] = useState(false);
  const [asking, setAsking] = useState(false);
  const scroller = useRef<ComponentRef<typeof ScrollView>>(null);
  // Whether the newest messages are showing, so new ones scroll into view without pulling someone back from older ones.
  const atBottom = useRef(true);
  const lastRead = useRef(0);
  // When the server last looked, so the next check also gets older messages that changed since: removed, or whose
  // polls were answered or closed.
  const checkedAt = useRef(0);

  const newest = messages[messages.length - 1];

  // Marks what's showing read, if anyone else wrote anything newer than what was read.
  const markRead = (conversation: Conversation, shown: ChatMessage[]) => {
    const last = shown[shown.length - 1];
    if (!last || last.id <= lastRead.current) return;
    lastRead.current = last.id;
    api.readConversation(conversation.id, last.id).then(tellRead, () => {});
  };

  // Puts a message that changed in place of the one showing.
  // Stops this coach's Marketing messages, which only they send to many families at once; they can still message you.
  const stopMarketing = async (m: ChatMessage) => {
    if (!m.sender || !m.marketing) return;
    const { organizationId } = m.marketing;
    const coachId = m.sender.id;
    // An organization's, from any of its admins, or the coach's own.
    const same = (x: ChatMessage) =>
      !!x.marketing && (organizationId ? x.marketing.organizationId === organizationId : !x.marketing.organizationId && x.sender?.id === coachId);
    setNote(null);
    try {
      await api.blockSender({ ...(organizationId ? { organizationId } : { coachId }), stopMessages: true });
      setMessages((all) => all.map((x) => (x.marketing && same(x) ? { ...x, marketing: { ...x.marketing, stopped: true } } : x)));
      setNote({
        text: `You won't get messages like this from ${m.marketing.from} anymore. They can still message you themselves. To start them again, go to the Contact Center on your Account page.`,
        kind: 'success',
      });
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    }
  };

  const replace = (changed: ChatMessage[]) =>
    setMessages((prev) => prev.map((p) => changed.find((c) => c.id === p.id) ?? p));

  const show = (page: ConversationPage) => {
    checkedAt.current = page.checkedAt;
    setConvo(page.conversation);
    setMessages(page.messages);
    setMore(!!page.more);
    lastRead.current = page.conversation.members?.find((m) => m.user.id === user.id)?.lastRead ?? 0;
    markRead(page.conversation, page.messages);
  };

  useEffect(() => {
    (id ? api.conversation(id) : api.teamChat(teamId!)).then(show, (e) => setError(errorText(e)));
  }, [id, teamId]);

  useEffect(() => {
    if (convo && typeof document !== 'undefined') document.title = convo.title;
  }, [convo?.title]);

  // New messages since the newest one showing, and how far everyone has read.
  const check = async () => {
    if (!convo) return;
    try {
      const page = await api.conversation(convo.id, { after: newest?.id ?? 0, since: checkedAt.current });
      checkedAt.current = page.checkedAt;
      setConvo(page.conversation);
      if (page.changed.length) replace(page.changed);
      if (page.messages.length) {
        setMessages((prev) => [...prev, ...page.messages.filter((m) => !prev.some((p) => p.id === m.id))]);
        markRead(page.conversation, page.messages);
      }
    } catch {
      // Tried again shortly.
    }
  };
  useEvery(CONVERSATION_EVERY, check);

  const older = async () => {
    if (!convo || !messages.length) return;
    try {
      const page = await api.conversation(convo.id, { before: messages[0].id });
      atBottom.current = false;
      setMessages((prev) => [...page.messages, ...prev]);
      setMore(!!page.more);
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    }
  };

  const send = async () => {
    const text = draft.trim();
    if (!convo || !text || sending) return;
    setSending(true);
    setNote(null);
    try {
      const sent = await api.sendChatMessage(convo.id, text);
      setDraft('');
      atBottom.current = true;
      lastRead.current = sent.id;
      setMessages((prev) => [...prev, sent]);
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setSending(false);
    }
  };

  // Changes to the conversation, which comes back changed.
  const change = async (action: () => Promise<Conversation>, done?: string) => {
    setNote(null);
    try {
      setConvo(await action());
      if (done) setNote({ text: done, kind: 'success' });
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    }
  };

  const remove = async (m: ChatMessage) => {
    if (!(await confirm('Remove this message? Everyone will see that a message was removed.', 'Remove'))) return;
    try {
      replace([await api.removeChatMessage(m.id)]);
      setSelected(null);
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    }
  };

  const report = async (m: ChatMessage, reason: ReportReason, details: string) => {
    replace([await api.reportChatMessage(m.id, reason, details)]);
    setReporting(null);
    setSelected(null);
    setNote({ text: "Thanks for telling us. We'll look at it, and you won't see it unless you choose to.", kind: 'success' });
  };

  if (!convo) {
    return (
      <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center' }}>
        <Card title="Messages">{error ? <Message text={error} /> : <ActivityIndicator />}</Card>
      </View>
    );
  }

  const members = convo.members ?? [];
  const others = members.filter((m) => m.user.id !== user.id);
  const other = convo.kind === 'direct' ? others[0]?.user : undefined;
  const roleOf = new Map(members.map((m) => [m.user.id, m.roleLabel]));
  const showNames = convo.kind !== 'direct';
  // Who has seen your newest message, when it's the newest one.
  const seenBy =
    newest && newest.sender?.id === user.id ? others.filter((m) => m.lastRead >= newest.id).map((m) => m.user.firstName || fullName(m.user)) : [];

  const leave = async () => {
    if (!(await confirm(`Leave ${convo.title}? You won't see it anymore unless someone adds you again.`, 'Leave'))) return;
    try {
      await api.leaveConversation(convo.id);
      tellRead();
      goTo('/messages');
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    }
  };

  // Whoever an organization messages can block it.
  const organization = convo.kind === 'organization' && !convo.asOrganization ? convo.organization : null;
  const blockOrganization = async () => {
    if (!organization) return;
    if (convo.blocked) {
      await api.unblockOrganization(organization.id).catch(() => {});
      setConvo({ ...convo, blocked: false });
      setNote({ text: `${organization.name} can message you again.`, kind: 'success' });
      return;
    }
    if (!(await confirm(`Block ${organization.name}? It won't be able to message you. It won't be told.`, 'Block'))) return;
    await api.blockOrganization(organization.id).catch(() => {});
    setConvo({ ...convo, blocked: true });
    setNote({ text: `${organization.name} is blocked.`, kind: 'success' });
  };

  const block = async () => {
    if (!other) return;
    const name = fullName(other);
    if (convo.blocked) {
      await api.unblockMessages(other.id).catch(() => {});
      setConvo({ ...convo, blocked: false });
      setNote({ text: `${name} can message you again.`, kind: 'success' });
      return;
    }
    if (!(await confirm(`Block ${name}? They won't be able to message you one to one or add you to groups. They won't be told.`, 'Block'))) return;
    await api.blockMessages(other.id).catch(() => {});
    setConvo({ ...convo, blocked: true });
    setNote({ text: `${name} is blocked.`, kind: 'success' });
  };

  const subtitle =
    convo.kind === 'team'
      ? `Team chat · ${members.length} people${convo.coachesOnly ? ' · Only coaches post' : ''}`
      : convo.kind === 'group'
        ? `${members.length} people`
        : convo.kind === 'organization' && convo.organization
          ? convo.asOrganization
            ? `For ${convo.organization.name}: all its admins see this and answer as ${convo.organization.name}`
            : `Any of ${convo.organization.name}'s admins can answer`
          : null;

  return (
    <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center', gap: 12 }}>
      <View style={{ gap: 4 }}>
        <Pressable onPress={() => goTo('/messages')} accessibilityRole="link">
          <Text style={{ color: t.accent }}>‹ All messages</Text>
        </Pressable>
        <Text style={{ fontSize: font.xxl, fontWeight: '800', color: t.heading }}>{convo.title}</Text>
        {subtitle && (
          <Pressable onPress={() => setShowMembers(!showMembers)} accessibilityRole="button">
            <Text style={{ color: t.mutedStrong }}>
              {subtitle} · <Text style={{ color: t.accent }}>{showMembers ? 'Hide who' : "See who's in it"}</Text>
            </Text>
          </Pressable>
        )}
      </View>

      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        <Button
          label={convo.muted ? 'Unmute' : 'Mute'}
          kind="secondary"
          onPress={() =>
            change(
              () => api.changeConversation(convo.id, { muted: !convo.muted }),
              convo.muted ? "You'll be told about new messages again." : "You won't be told about new messages here.",
            )
          }
        />
        {convo.team && <Button label="Team page" kind="secondary" onPress={() => goTo(`/team/${convo.team!.id}`)} />}
        {convo.runsChat && (
          <Button
            label={convo.coachesOnly ? 'Let everyone post' : 'Only coaches post'}
            kind="secondary"
            onPress={() => change(() => api.changeConversation(convo.id, { coachesOnly: !convo.coachesOnly }))}
          />
        )}
        {convo.runsChat && convo.canPost && <Button label="New poll" kind="secondary" onPress={() => setAsking(true)} />}
        {convo.kind === 'group' && <Button label="Rename" kind="secondary" onPress={() => setRenaming(convo.name)} />}
        {convo.kind === 'group' && <Button label="Leave" kind="secondary" onPress={leave} />}
        {other && <Button label={convo.blocked ? 'Unblock' : 'Block'} kind="secondary" onPress={block} />}
        {organization && <Button label="Organization page" kind="secondary" onPress={() => goTo(organizationPath(organization))} />}
        {organization && <Button label={convo.blocked ? 'Unblock' : 'Block'} kind="secondary" onPress={blockOrganization} />}
        {other && <Button label="Report" kind="secondary" onPress={() => setReportingPerson(true)} />}
      </View>

      {reportingPerson && other && (
        <ReportForm
          what={fullName(other)}
          note="EveryGameHQ will see their messages here with your report."
          onReport={async (reason, details) => {
            const res = await api.reportPerson(convo.id, reason, details);
            setReportingPerson(false);
            setNote({ text: res.detail, kind: 'success' });
          }}
          onCancel={() => setReportingPerson(false)}
        />
      )}

      {asking && (
        <PollForm
          conversationId={convo.id}
          onCancel={() => setAsking(false)}
          onAsked={(asked) => {
            setAsking(false);
            atBottom.current = true;
            lastRead.current = asked.id;
            setMessages((prev) => [...prev, asked]);
          }}
        />
      )}

      {renaming !== null && (
        <Card>
          <Field label="Group name" value={renaming} onChangeText={setRenaming} maxLength={60} placeholder="Like Saturday carpool" />
          <View style={{ flexDirection: 'row', gap: 8 }}>
            <Button
              label="Save"
              onPress={async () => {
                await change(() => api.changeConversation(convo.id, { name: renaming }));
                setRenaming(null);
              }}
            />
            <Button label="Cancel" kind="secondary" onPress={() => setRenaming(null)} />
          </View>
        </Card>
      )}

      {showMembers && (
        <Card>
          {groupByRole(members).map(({ heading, people }) => (
            <View key={heading ?? 'all'} style={{ marginBottom: 8 }}>
              {heading && <Text style={{ color: t.heading, fontWeight: '700', marginBottom: 2 }}>{heading}</Text>}
              {people.map((m) => (
                <Text key={m.user.id} style={{ color: t.text, paddingVertical: 3 }}>
                  {m.user.id === user.id ? 'You' : fullName(m.user)}
                  {m.roleLabel && m.role !== 'player' ? <Text style={{ color: t.muted }}> · {m.roleLabel}</Text> : null}
                </Text>
              ))}
            </View>
          ))}
        </Card>
      )}

      <Message text={note?.text ?? null} kind={note?.kind} />

      <ScrollView
        ref={scroller}
        style={{
          height: Math.max(320, height - (Platform.OS === 'web' ? 360 : 300)),
          backgroundColor: t.surface,
          borderRadius: radius.lg,
          borderWidth: 1,
          borderColor: t.grid,
        }}
        contentContainerStyle={{ padding: 12, gap: 8 }}
        nestedScrollEnabled
        scrollEventThrottle={100}
        onScroll={(e) => {
          const { contentOffset, contentSize, layoutMeasurement } = e.nativeEvent;
          atBottom.current = contentOffset.y + layoutMeasurement.height >= contentSize.height - 40;
        }}
        onContentSizeChange={() => {
          if (atBottom.current) scroller.current?.scrollToEnd({ animated: false });
        }}
      >
        {more && (
          <View style={{ alignItems: 'center', marginBottom: 4 }}>
            <Button label="Earlier messages" kind="secondary" onPress={older} />
          </View>
        )}
        {!messages.length && (
          <Text style={{ color: t.muted, textAlign: 'center', marginVertical: 24 }}>
            {convo.kind === 'team' ? `Nothing in ${convo.title}'s chat yet.` : 'No messages yet. Say hello.'}
          </Text>
        )}
        {messages.map((m, i) => {
          const own = m.sender?.id === user.id && !!m.sender;
          // Yours, or for an organization's admins, sent for it by any of them.
          const mine = own || (convo.asOrganization && !!m.organization);
          const before = messages[i - 1];
          // A name over the first of someone's messages in a row.
          const named = showNames && !own && (!before || before.sender?.id !== m.sender?.id || before.removed);
          // A message you reported is only shown if you choose to.
          const concealed = !!m.youReported && !m.removed && !m.hidden && !shownAnyway.includes(m.id);
          const canRemove = !m.removed && (own || !!convo.runsChat);
          const canReport = !m.removed && !m.hidden && !mine && !m.youReported;
          const open = selected === m.id && (canRemove || canReport);
          const role = m.sender && !m.organization ? roleOf.get(m.sender.id) : null;
          return (
            <View key={m.id} style={{ alignItems: mine ? 'flex-end' : 'flex-start' }}>
              {named && (
                <Text style={{ color: t.mutedStrong, fontSize: font.xs, marginBottom: 2, marginHorizontal: 4 }}>
                  {fromName(m, convo)}
                  {role ? ` · ${role}` : ''}
                </Text>
              )}
              {concealed ? (
                <View style={{ paddingVertical: 8, paddingHorizontal: 12, borderRadius: radius.xl, borderWidth: 1, borderColor: t.grid }}>
                  <Text style={{ color: t.muted, fontStyle: 'italic' }}>
                    You reported this message.{' '}
                    <Text style={{ color: t.accent, fontStyle: 'normal' }} onPress={() => setShownAnyway([...shownAnyway, m.id])}>
                      Show it
                    </Text>
                  </Text>
                </View>
              ) : m.poll && !m.removed ? (
                <>
                  <PollCard message={m} user={user} onChanged={(changed) => replace([changed])} />
                  {(canRemove || canReport) && (
                    <Pressable onPress={() => setSelected(selected === m.id ? null : m.id)} accessibilityRole="button" hitSlop={6}>
                      <Text style={{ color: t.accent, fontSize: font.xs, marginTop: 4, marginHorizontal: 4 }}>{open ? 'Less' : 'More'}</Text>
                    </Pressable>
                  )}
                </>
              ) : (
                <Pressable
                  onPress={() => setSelected(selected === m.id ? null : m.id)}
                  accessibilityHint="Shows what you can do with this message"
                  style={{
                    maxWidth: '80%',
                    paddingVertical: 8,
                    paddingHorizontal: 12,
                    borderRadius: radius.xl,
                    backgroundColor: m.removed || m.hidden ? 'transparent' : mine ? t.primary : t.chip,
                    borderWidth: m.removed || m.hidden ? 1 : 0,
                    borderColor: t.grid,
                  }}
                >
                  {m.removed ? (
                    <Text style={{ color: t.muted, fontStyle: 'italic' }}>Message removed</Text>
                  ) : m.hidden ? (
                    <Text style={{ color: t.muted, fontStyle: 'italic' }}>Hidden while EveryGameHQ looks into a report</Text>
                  ) : (
                    <>
                      {!!m.text && (
                        <Text selectable style={{ color: mine ? '#fff' : t.text, fontSize: font.md }}>
                          {m.text}
                        </Text>
                      )}
                      {m.marketing?.event && <EventInvite event={m.marketing.event} mine={mine} spaced={!!m.text} goTo={goTo} />}
                    </>
                  )}
                </Pressable>
              )}
              <Text style={{ color: t.muted, fontSize: font.tiny, marginTop: 2, marginHorizontal: 4 }}>{when(m.createdAt)}</Text>
              {m.marketing && !m.removed && !m.hidden && (
                <Text style={{ color: t.muted, fontSize: font.xs, marginTop: 2, marginHorizontal: 4, maxWidth: '80%', textAlign: mine ? 'right' : 'left' }}>
                  {mine ? (
                    `Sent from Marketing to ${m.marketing.sentTo} ${m.marketing.sentTo === 1 ? 'person' : 'people'}, each in their own conversation.`
                  ) : (
                    <>
                      {`Sent to families of players ${m.marketing.from} has coached. `}
                      {m.marketing.stopped ? (
                        'You stopped messages like this.'
                      ) : (
                        <Text accessibilityRole="button" style={{ color: t.accent }} onPress={() => stopMarketing(m)}>
                          Stop messages like this
                        </Text>
                      )}
                    </>
                  )}
                </Text>
              )}
              {open && (
                <View style={{ flexDirection: 'row', gap: 8, marginTop: 4 }}>
                  {canRemove && <Button label="Remove" kind="secondary" onPress={() => remove(m)} />}
                  {canReport && <Button label="Report" kind="secondary" onPress={() => setReporting(m.id)} />}
                </View>
              )}
              {reporting === m.id && (
                <View style={{ marginTop: 6, width: '100%', alignItems: mine ? 'flex-end' : 'flex-start' }}>
                  <ReportForm
                    what={`this message from ${fromName(m, convo)}`}
                    note="You won't see it unless you choose to, and once two people report it, nobody will while EveryGameHQ looks into it."
                    onReport={(reason, details) => report(m, reason, details)}
                    onCancel={() => setReporting(null)}
                  />
                </View>
              )}
            </View>
          );
        })}
        {seenBy.length > 0 && (
          <Text style={{ color: t.muted, fontSize: font.xs, textAlign: 'right' }}>
            {convo.kind === 'direct' ? 'Seen' : `Seen by ${seenBy.join(', ')}`}
          </Text>
        )}
      </ScrollView>

      {convo.canPost ? (
        <View style={{ flexDirection: 'row', alignItems: 'flex-end', gap: 8 }}>
          <TextInput
            value={draft}
            onChangeText={setDraft}
            placeholder="Write a message"
            placeholderTextColor={t.muted}
            accessibilityLabel="Message"
            multiline
            maxLength={5000}
            // On the website, Enter sends and Shift+Enter starts a new line.
            onKeyPress={(e) => {
              const key = e.nativeEvent as unknown as { key: string; shiftKey?: boolean };
              if (Platform.OS === 'web' && key.key === 'Enter' && !key.shiftKey) {
                (e as unknown as { preventDefault: () => void }).preventDefault();
                send();
              }
            }}
            style={{
              flex: 1,
              minHeight: 44,
              maxHeight: 140,
              borderWidth: 1,
              borderColor: t.border,
              borderRadius: radius.md,
              padding: 10,
              fontSize: font.md,
              color: t.text,
              backgroundColor: t.background,
            }}
          />
          <Button label="Send" onPress={send} busy={sending} disabled={!draft.trim()} />
        </View>
      ) : (
        <Message text={convo.cantPost} kind="info" />
      )}
    </View>
  );
}

// Starting a conversation. With to, it opens the one with that person straight away; with player, the group with all
// of that youth's parents and guardians.
export function NewMessageScreen({
  user,
  to,
  player,
  goTo,
  redirect,
}: {
  user: ApiUser;
  to: number | null;
  player: number | null;
  goTo: (path: string) => void;
  redirect: (path: string) => void;
}) {
  const { t } = useTheme();
  const [known, setKnown] = useState<MessagePeople | null>(null);
  const [query, setQuery] = useState('');
  const [found, setFound] = useState<MessagePeople['people'] | null>(null);
  const [chosen, setChosen] = useState<ApiUser[]>([]);
  const [name, setName] = useState('');
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const start = async (what: NewConversation) => {
    setBusy(true);
    setError(null);
    try {
      const made = await api.startConversation(what);
      redirect(`/messages/${made.id}`);
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  };

  useEffect(() => {
    if (!canMessage(user)) return;
    if (to) start({ userId: to });
    else if (player) start({ playerId: player });
    else api.messagePeople().then(setKnown, (e) => setError(errorText(e)));
  }, [to, player]);

  // Finds people by name as you type.
  useEffect(() => {
    const q = query.trim();
    if (q.length < 2) {
      setFound(null);
      return;
    }
    const timer = setTimeout(() => api.messagePeople(q).then((res) => setFound(res.people), () => {}), 250);
    return () => clearTimeout(timer);
  }, [query]);

  if (!canMessage(user)) return <MessagesScreen user={user} goTo={goTo} />;
  if (to || player) {
    return (
      <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center' }}>
        <Card title="New message">{error ? <Message text={error} /> : <ActivityIndicator />}</Card>
      </View>
    );
  }

  const isChosen = (u: ApiUser) => chosen.some((c) => c.id === u.id);
  const toggle = (u: ApiUser) => setChosen(isChosen(u) ? chosen.filter((c) => c.id !== u.id) : [...chosen, u]);
  const people = found ?? known?.people ?? [];

  const send = () => {
    const ids = chosen.map((c) => c.id);
    const first = text.trim() || undefined;
    start(ids.length === 1 ? { userId: ids[0], text: first } : { userIds: ids, name: name.trim() || undefined, text: first });
  };

  return (
    <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center', gap: 16 }}>
      <View style={{ gap: 4 }}>
        <Pressable onPress={() => goTo('/messages')} accessibilityRole="link">
          <Text style={{ color: t.accent }}>‹ All messages</Text>
        </Pressable>
        <Text style={{ fontSize: font.xxl, fontWeight: '800', color: t.heading }}>New message</Text>
      </View>
      <Message text={error} />

      {!!known?.families?.length && (
        <Card title="Message a player's parents and guardians">
          <Text style={{ color: t.mutedStrong, marginBottom: 8 }}>
            Starts a group with all of them. Anyone added as their parent or guardian later isn't added to it.
          </Text>
          {known.families.map((f) => (
            <Pressable
              key={f.player.id}
              onPress={() => start({ playerId: f.player.id })}
              accessibilityRole="button"
              disabled={busy}
              style={{ paddingVertical: 10, borderTopWidth: 1, borderTopColor: t.grid }}
            >
              <Text style={{ color: t.accent, fontWeight: '600' }}>{fullName(f.player)}'s parents and guardians</Text>
              <Text style={{ color: t.mutedStrong }}>{f.guardians.map(fullName).join(', ')}</Text>
            </Pressable>
          ))}
        </Card>
      )}

      <Card title="To">
        {chosen.length > 0 && (
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
            {chosen.map((c) => (
              <Pressable
                key={c.id}
                onPress={() => toggle(c)}
                accessibilityRole="button"
                accessibilityLabel={`Remove ${fullName(c)}`}
                style={{ backgroundColor: t.chip, borderRadius: radius.xl, paddingVertical: 6, paddingHorizontal: 12 }}
              >
                <Text style={{ color: t.text }}>{fullName(c)} ✕</Text>
              </Pressable>
            ))}
          </View>
        )}
        <Field
          label="Find someone"
          value={query}
          onChangeText={setQuery}
          placeholder="Name or username"
          autoCapitalize="none"
          autoCorrect={false}
          hint={found ? undefined : 'Or choose from the people on your teams below.'}
        />
        {found && !found.length && <Text style={{ color: t.muted }}>Nobody found. Players under 18 can't be messaged; message their parents instead.</Text>}
        {!found && known && !known.people.length && <Text style={{ color: t.muted }}>Search for anyone on EveryGameHQ by name.</Text>}
        {!known && !found && <ActivityIndicator />}
        {people.map((p) => (
          <Pressable
            key={p.user.id}
            onPress={() => toggle(p.user)}
            accessibilityRole="checkbox"
            accessibilityState={{ checked: isChosen(p.user) }}
            style={{ flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 10, borderTopWidth: 1, borderTopColor: t.grid }}
          >
            <Text style={{ fontSize: font.lg, color: isChosen(p.user) ? t.accent : t.muted }}>{isChosen(p.user) ? '☑' : '☐'}</Text>
            <View style={{ flex: 1 }}>
              <Text style={{ color: t.text, fontWeight: '600' }}>{fullName(p.user)}</Text>
              {p.about.length > 0 && <Text style={{ color: t.mutedStrong }}>{p.about.join(' · ')}</Text>}
            </View>
          </Pressable>
        ))}
      </Card>

      {chosen.length > 0 && (
        <Card>
          {chosen.length > 1 && (
            <Field label="Group name (optional)" value={name} onChangeText={setName} maxLength={60} placeholder="Like Saturday carpool" />
          )}
          <Field label="Message" value={text} onChangeText={setText} multiline numberOfLines={4} maxLength={5000} />
          <Button label={chosen.length > 1 ? 'Start the group' : 'Send'} onPress={send} busy={busy} />
        </Card>
      )}
    </View>
  );
}
