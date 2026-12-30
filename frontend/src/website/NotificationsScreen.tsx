// Your notifications: things to answer, like a player asking you to be their parent or guardian, an invite to follow a youth you were listed as the parent of, or a tag in a photo, and news about what you asked or about your child, like another parent removing them, or a coach canceling an event they signed up for. A youth's parent gets and answers the youth's.
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Image, Text, View } from 'react-native';

import { useTheme } from '../theme';
import {
  api,
  ApiError,
  fullName,
  leaguePath,
  mediaUrl,
  mediumDate,
  organizationPath,
  RELATIONSHIPS,
  repeatLabel,
  RSVP_ANSWERS,
  teamEventName,
  teamEventPath,
  teamPath,
  type ApiUser,
  type AppNotification,
  type TeamNotice,
} from './api';
import { howEarly, longDate, timeLabel, timeRange } from './CoachScheduleScreen';
import { APP_NAME } from './LegalScreen';
import { MediaView } from './PhotosScreen';
import { ReportForm } from './ReportForm';
import { useGoTo, useOpenPage } from './routes';
import { zoneNote } from './timezones';
import { Button, Card, confirm, Message, NameLink } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

const when = (ms: number) =>
  new Date(ms).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });

export function NotificationsScreen({ user, onUnreadChanged }: { user: ApiUser; onUnreadChanged: (count: number) => void }) {
  const { t } = useTheme();
  const [list, setList] = useState<AppNotification[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await api.notifications();
      setList(res.notifications);
      // Seen now, except requests still waiting for an answer.
      if (res.notifications.some((n) => !n.read)) await api.markNotificationsRead();
      onUnreadChanged((await api.notifications()).unread);
    } catch (e) {
      setError(errorText(e));
    }
  }, [onUnreadChanged]);

  useEffect(() => {
    load();
  }, [load, user.id]);

  // Answers a notification, then loads them again to show the outcome.
  const act = async (n: AppNotification, action: () => Promise<unknown>) => {
    setBusy(n.id);
    setError(null);
    try {
      await action();
      await load();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  };

  const body = { color: t.text, fontSize: 16, lineHeight: 22 };

  return (
    <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Text style={{ fontSize: 26, fontWeight: '800', color: t.heading }}>Notifications</Text>
      <Message text={error} />
      <Card>
        {!list ? (
          <ActivityIndicator />
        ) : list.length === 0 ? (
          <Text style={{ color: t.muted }}>Nothing yet.</Text>
        ) : (
          list.map((n, i) => (
            <View key={n.id} style={{ paddingVertical: 12, borderTopWidth: i ? 1 : 0, borderTopColor: t.grid, gap: 8 }}>
              <Item n={n} user={user} busy={busy === n.id} act={(action) => act(n, action)} />
              <Text style={{ color: t.muted, fontSize: 13 }}>{when(n.createdAt)}</Text>
            </View>
          ))
        )}
      </Card>
    </View>
  );
}

// How many waiting requests Home shows before sending you to the Notifications page.
const ON_HOME = 5;

/** Home's requests still waiting for your answer, which you answer right there, and how much else is new. Answered
 * ones stay, showing how they turned out, until you come back. With nothing waiting or new, it shows nothing. */
export function NeedsYou({
  user,
  unread,
  onUnreadChanged,
  seeAll,
}: {
  user: ApiUser;
  unread: number;
  onUnreadChanged: (count: number) => void;
  seeAll: () => void;
}) {
  const { t } = useTheme();
  const [list, setList] = useState<AppNotification[] | null>(null);
  const [answered, setAnswered] = useState<Set<number>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | null>(null);

  useEffect(() => {
    api.notifications(true).then((res) => setList(res.notifications), () => {});
  }, []);

  const act = async (n: AppNotification, action: () => Promise<unknown>) => {
    setBusy(n.id);
    setError(null);
    try {
      await action();
      setAnswered((done) => new Set(done).add(n.id));
      // Shown again as it is now, with how it turned out.
      const res = await api.notifications();
      setList((old) => old && old.map((o) => res.notifications.find((m) => m.id === o.id) ?? o));
      onUnreadChanged(res.unread);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  };

  if (!list) return null;
  const waiting = list.length - answered.size;
  const news = Math.max(0, unread - waiting);
  if (!list.length && !news) return null;
  const shown = list.slice(0, ON_HOME);
  const more = list.length - shown.length;
  return (
    <Card title={list.length ? 'Needs you' : undefined}>
      <Message text={error} />
      {shown.map((n, i) => (
        <View key={n.id} style={{ paddingVertical: 12, borderTopWidth: i ? 1 : 0, borderTopColor: t.grid, gap: 8 }}>
          <Item n={n} user={user} busy={busy === n.id} act={(action) => act(n, action)} />
          <Text style={{ color: t.muted, fontSize: 13 }}>{when(n.createdAt)}</Text>
        </View>
      ))}
      <View style={{ gap: 12, paddingTop: list.length ? 12 : 0, borderTopWidth: list.length ? 1 : 0, borderTopColor: t.grid }}>
        {(more > 0 || news > 0) && (
          <Text style={{ color: t.text, fontSize: 16 }}>
            {[
              more > 0 && `${more} more ${more === 1 ? 'request' : 'requests'} waiting`,
              news > 0 && `${news} new ${news === 1 ? 'notification' : 'notifications'}`,
            ]
              .filter(Boolean)
              .join(', and ')}
            .
          </Text>
        )}
        <View style={{ flexDirection: 'row' }}>
          <Button label="See notifications" kind={list.length ? 'secondary' : 'primary'} onPress={seeAll} />
        </View>
      </View>
    </Card>
  );
}

const Bold = ({ children }: { children: React.ReactNode }) => <Text style={{ fontWeight: '700' }}>{children}</Text>;

// You, or your child, by name.
const whom = (person: ApiUser, user: ApiUser, you = 'you') =>
  person.id === user.id ? you : `your child ${person.firstName || fullName(person)}`;

function Item({
  n,
  user,
  busy,
  act,
}: {
  n: AppNotification;
  user: ApiUser;
  busy: boolean;
  act: (action: () => Promise<unknown>) => void;
}) {
  const { t } = useTheme();
  const openPage = useOpenPage();
  const goTo = useGoTo();
  // Reporting the photo or video someone tagged them in.
  const [reporting, setReporting] = useState(false);
  const body = { color: t.text, fontSize: 16, lineHeight: 22 };
  const done = (ok: boolean, text: string) => <Text style={{ color: ok ? '#2b8a3e' : t.muted, fontWeight: '600' }}>{text}</Text>;
  const buttons = (yes: string, no: string, onYes: () => Promise<unknown>, onNo: () => Promise<unknown>) => (
    <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
      <Button label={yes} onPress={() => act(onYes)} busy={busy} />
      <Button label={no} kind="secondary" onPress={() => act(onNo)} disabled={busy} />
    </View>
  );

  const m = n.coachMessage;
  if (m) {
    const sender = m.from.organization ? { organizationId: m.from.organization.id } : { coachId: m.from.coach!.id };
    const stop = async () => {
      if (await confirm(`Stop getting messages and event invites from ${m.from.name}? You can start them again from the Contact Center on your Account page.`, 'Stop'))
        act(() => api.blockSender(sender));
    };
    return (
      <>
        {m.event ? (
          <Text style={body}>
            <Bold>{m.from.name}</Bold> invited you to <Bold>{m.event.title}</Bold>: {longDate(m.event.date)},{' '}
            {timeRange(m.event.date, m.event.start, m.event.end)}
            {zoneNote(m.event.timezone)}, at {m.event.locationName}.
          </Text>
        ) : (
          <Text style={body}>
            <Bold>{m.from.name}</Bold>: {m.subject}
          </Text>
        )}
        {!!m.text && <Text style={[body, { color: t.mutedStrong }]}>{m.text}</Text>}
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
          {m.event && <Button label="See it and sign up" onPress={() => openPage(m.event!.path)} />}
          {m.from.replyTo && (
            <Button
              label={`Reply to ${fullName(m.from.replyTo)}`}
              kind={m.event ? 'secondary' : 'primary'}
              onPress={() => goTo(`/messages/new?to=${m.from.replyTo!.id}`)}
            />
          )}
          {m.stopped ? (
            <Text style={{ color: t.muted, alignSelf: 'center' }}>You stopped messages from {m.from.name}.</Text>
          ) : (
            <Button label={`Stop messages from ${m.from.name}`} kind="secondary" onPress={stop} disabled={busy} />
          )}
        </View>
      </>
    );
  }

  const g = n.guardianRequest;
  if (g && n.kind === 'guardian_request') {
    const their = RELATIONSHIPS.find((r) => r.key === g.relationship)?.their ?? 'parent or guardian';
    return (
      <>
        <Text style={body}>
          <NameLink person={g.player} /> asked you to be their {their} on {APP_NAME}, so you can sign them up for
          coaching and events.
        </Text>
        {g.status === 'pending'
          ? buttons('Accept', 'Deny', () => api.answerGuardianRequest(g.id, 'accept'), () => api.answerGuardianRequest(g.id, 'deny'))
          : done(g.status === 'accepted', g.status === 'accepted' ? `Accepted. ${g.player.firstName} is on your Account page.` : g.status === 'canceled' ? 'They took it back.' : 'Denied.')}
      </>
    );
  }
  if (g) {
    return (
      <Text style={body}>
        <Bold>{fullName(g.parent)}</Bold> {g.status === 'accepted' ? 'accepted' : 'turned down'} your request to be your
        parent or guardian.
      </Text>
    );
  }

  const p = n.parentInvite;
  if (p) {
    const id = p.id;
    return (
      <>
        <Text style={body}>
          <Bold>{fullName(p.invitedBy)}</Bold> added <Bold>{fullName(p.youth)}</Bold> to {APP_NAME} and listed you as
          their parent. Accept to see and manage {p.youth.firstName ? `${p.youth.firstName}'s` : 'their'} account.
        </Text>
        {p.status === 'pending' && id !== null
          ? buttons('Accept', 'Decline', () => api.answerParentInvite(id, 'accept'), () => api.answerParentInvite(id, 'decline'))
          : done(
              p.status === 'accepted',
              p.status === 'accepted'
                ? `Accepted. ${p.youth.firstName} is on your Account page.`
                : p.status === 'declined'
                  ? 'Declined.'
                  : 'This invite is no longer valid.',
            )}
      </>
    );
  }

  const removed = n.parentRemoved;
  if (removed) {
    return (
      <Text style={body}>
        <Bold>{fullName(removed.removedBy)}</Bold> removed your child <Bold>{fullName(removed.youth)}</Bold> from their
        players, so they no longer see or manage {removed.youth.firstName ? `${removed.youth.firstName}'s` : 'their'}{' '}
        account.
      </Text>
    );
  }

  if (n.player && n.kind === 'removed_by_player') {
    return (
      <Text style={body}>
        <Bold>{fullName(n.player)}</Bold> removed you as their parent or guardian, so you no longer see or manage their
        account.
      </Text>
    );
  }

  const reg = n.registration;
  if (reg) {
    const player = reg.player.id === user.id ? 'You' : reg.player.firstName || fullName(reg.player);
    const league = <Bold>{reg.league.name}</Bold>;
    const where = (
      <>
        {league} {reg.season}
      </>
    );
    const texts: Partial<Record<AppNotification['kind'], React.ReactNode>> = {
      league_registered: (
        <>
          {player} {player === 'You' ? 'are' : 'is'} signed up for <Bold>{reg.division}</Bold> in {where}.
        </>
      ),
      league_waitlisted: (
        <>
          <Bold>{reg.division}</Bold> in {where} is full, so {player === 'You' ? 'you are' : `${player} is`} on its waitlist.
          {reg.status === 'waitlisted' ? ` ${player === 'You' ? 'You are' : 'They are'} #${reg.waitlistPosition} in line.` : ''}
        </>
      ),
      league_let_in: (
        <>
          A spot opened: {player} {player === 'You' ? 'are' : 'is'} now signed up for <Bold>{reg.division}</Bold> in {where}.
        </>
      ),
      league_moved: (
        <>
          {league} moved {player === 'You' ? 'you' : player} to <Bold>{reg.division}</Bold> for {reg.season}.
        </>
      ),
      league_withdrawn: (
        <>
          {league} withdrew {player === 'You' ? 'your' : `${player}'s`} sign-up for {reg.season}.
        </>
      ),
    };
    return <Text style={body}>{texts[n.kind]}</Text>;
  }

  const pic = n.pendingPhoto;
  if (pic && n.kind === 'profile_photo_request') {
    const kid = pic.youth.firstName || fullName(pic.youth);
    return (
      <>
        <Text style={body}>
          Your child <Bold>{kid}</Bold> chose a new profile picture. It's used once you approve it.
        </Text>
        <Image source={{ uri: mediaUrl(pic.photo) }} style={{ width: 96, height: 96, borderRadius: 48 }} accessibilityLabel={`${kid}'s new profile picture`} />
        {pic.status === 'pending'
          ? buttons('Approve', 'Decline', () => api.answerPhotoRequest(pic.id, 'approve'), () => api.answerPhotoRequest(pic.id, 'decline'))
          : done(pic.status === 'approved', { approved: 'Approved.', declined: 'Declined.', replaced: `${kid} chose another one since.` }[pic.status] ?? '')}
      </>
    );
  }
  if (pic && n.kind === 'profile_photo_answered') {
    return (
      <Text style={body}>
        {pic.status === 'approved' ? 'Your parent approved your new profile picture.' : "Your parent didn't approve your new profile picture."}
      </Text>
    );
  }

  const junior = n.juniorCoachRequest;
  if (junior && n.kind === 'junior_coach_request') {
    const kid = junior.youth.firstName || fullName(junior.youth);
    return (
      <>
        <Text style={body}>
          Your child <Bold>{kid}</Bold> asked to be a Junior Coach. They could coach younger players whose parents ask them
          to, and help coach teams. They can't add players. You can turn it off any time.
        </Text>
        {junior.status === 'pending'
          ? buttons('Approve', 'Decline', () => api.answerJuniorCoachRequest(junior.id, 'approve'), () => api.answerJuniorCoachRequest(junior.id, 'decline'))
          : done(junior.status === 'approved', { approved: 'Approved.', declined: 'Declined.', canceled: `${kid} took it back.` }[junior.status] ?? '')}
      </>
    );
  }
  if (junior && n.kind === 'junior_coach_answered') {
    return (
      <Text style={body}>
        {junior.status === 'approved'
          ? "Your parent approved: you're a Junior Coach. Teams can now add you as an assistant coach."
          : "Your parent didn't approve you being a Junior Coach for now."}
      </Text>
    );
  }

  const ask = n.eventAsk;
  if (ask) {
    const kid = ask.youth.firstName || fullName(ask.youth);
    const te = ask.teamEvent;
    const ce = ask.coachEvent;
    const rsvp = RSVP_ANSWERS.find((a) => a.key === ask.answer)?.label ?? '';
    const what = <Bold>{te ? teamEventName(te) : ce?.title}</Bold>;
    const on = te
      ? `${mediumDate(te.date)}, ${timeRange(te.date, te.start, te.end)}${zoneNote(te.timezone)}`
      : ce
        ? `${mediumDate(ce.date)} at ${timeLabel(ce.start)}${zoneNote(ce.timezone)}`
        : '';
    const see = (
      <Text
        style={{ color: t.accent, fontWeight: '600' }}
        accessibilityRole="link"
        onPress={() => openPage(te ? teamEventPath(te.id) : ce!.path)}
      >
        See the event
      </Text>
    );
    if (n.kind === 'event_ask') {
      const outcome: Record<string, string> = {
        approved: te ? `Approved. ${kid} is down as ${rsvp}.` : `Approved. ${kid} is signed up.`,
        declined: 'Declined.',
        canceled: `${kid} took it back.`,
        answered: 'Answered on the event page.',
        over: 'The event was canceled or already happened.',
      };
      return (
        <>
          <Text style={body}>
            {te ? (
              <>
                Your child <Bold>{kid}</Bold> asked you to RSVP <Bold>{rsvp}</Bold> for {what} ({te.team.name}): {on}.
              </>
            ) : (
              <>
                Your child <Bold>{kid}</Bold> asked you to sign them up for {what} with {ce?.coachName}: {on}.
                {ask.confirmAge ? ` We don't know ${kid}'s date of birth, so approving confirms they're the right age for it.` : ''}
              </>
            )}
          </Text>
          {see}
          {ask.status === 'pending'
            ? buttons('Approve', 'Decline', () => api.answerEventAsk(ask.id, 'approve'), () => api.answerEventAsk(ask.id, 'decline'))
            : done(ask.status === 'approved', outcome[ask.status] ?? '')}
        </>
      );
    }
    const approved = ask.status === 'approved';
    return (
      <>
        <Text style={body}>
          {te ? (
            approved ? (
              <>
                Your parent OK'd your answer for {what}: <Bold>{rsvp}</Bold>.
              </>
            ) : (
              <>Your parent didn't OK your answer for {what}.</>
            )
          ) : approved ? (
            <>Your parent signed you up for {what}.</>
          ) : (
            <>Your parent didn't sign you up for {what}.</>
          )}
        </Text>
        {see}
      </>
    );
  }

  const inv = n.teamInvite;
  if (inv && n.kind === 'team_invite') {
    const who = inv.player.id === user.id ? 'you' : inv.player.firstName || fullName(inv.player);
    return (
      <>
        <Text style={body}>
          <NameLink person={inv.invitedBy} /> asked {who} to join <Bold>{inv.team.name}</Bold>.
        </Text>
        <Text style={{ color: t.accent, fontWeight: '600' }} accessibilityRole="link" onPress={() => openPage(teamPath(inv.team.id))}>
          See the team
        </Text>
        {inv.status === 'pending'
          ? buttons('Say yes', 'No thanks', () => api.answerTeamInvite(inv.id, 'accept'), () => api.answerTeamInvite(inv.id, 'decline'))
          : done(inv.status === 'accepted', inv.status === 'accepted' ? `${who === 'you' ? 'You' : who} joined.` : inv.status === 'declined' ? 'Declined.' : 'The coach took it back.')}
      </>
    );
  }
  if (inv && n.kind === 'team_invite_answered') {
    const who = inv.player.firstName || fullName(inv.player);
    return (
      <Text style={body}>
        {inv.status === 'accepted' ? (
          <>
            <Bold>{who}</Bold> joined <Bold>{inv.team.name}</Bold>.
          </>
        ) : (
          <>
            <Bold>{who}</Bold> won't be joining <Bold>{inv.team.name}</Bold>.
          </>
        )}
      </Text>
    );
  }

  const app = n.teamApplication;
  if (app && n.kind === 'team_application') {
    return (
      <>
        <Text style={body}>
          <Bold>{app.team.name}</Bold> applied to play in <Bold>{app.division}</Bold> in {app.league.name} {app.season}.
        </Text>
        <Text style={{ color: t.accent, fontWeight: '600' }} accessibilityRole="link" onPress={() => openPage(`${leaguePath(app.league.slug)}/manage`)}>
          See its roster on the league's manage page
        </Text>
        {app.status === 'pending'
          ? buttons('Approve', 'Decline', () => api.answerApplication(app.id, 'approve'), () => api.answerApplication(app.id, 'decline'))
          : done(app.status === 'approved', app.status === 'approved' ? 'Approved.' : app.status === 'declined' ? 'Declined.' : 'Withdrawn.')}
      </>
    );
  }
  if (app && n.kind === 'team_application_answered') {
    const where = (
      <>
        <Bold>{app.division}</Bold> in {app.league.name} {app.season}
      </>
    );
    return (
      <Text style={body}>
        {app.status === 'approved' ? (
          <>
            {app.league.name} approved <Bold>{app.team.name}</Bold> to play in {where}.
          </>
        ) : app.status === 'declined' ? (
          <>
            {app.league.name} declined <Bold>{app.team.name}</Bold>'s application to {where}.
          </>
        ) : (
          <>
            {app.league.name} took <Bold>{app.team.name}</Bold> out of {where}.
          </>
        )}
      </Text>
    );
  }

  // Reports: on a team you run, answers to what you reported, and what EveryGameHQ removed.
  const link = (label: string, path: string) => (
    <Text style={{ color: t.accent, fontWeight: '600' }} accessibilityRole="link" onPress={() => openPage(path)}>
      {label}
    </Text>
  );
  if (n.kind === 'report_reviewed') return <Text style={body}>We looked into what you reported. Thanks for telling us.</Text>;
  const chat = n.chatMessage;
  if (chat && (n.kind === 'team_chat_reported' || n.kind === 'message_removed')) {
    const where = chat.team ? `${chat.team.name}'s chat` : 'a conversation';
    if (n.kind === 'message_removed')
      return (
        <>
          <Text style={body}>
            EveryGameHQ removed your message in <Bold>{where}</Bold> after it was reported:
          </Text>
          <Text style={{ color: t.mutedStrong, fontStyle: 'italic' }}>"{chat.text}"</Text>
          {link('Open the conversation', `/messages/${chat.conversationId}`)}
        </>
      );
    return (
      <>
        <Text style={body}>
          A message from <Bold>{chat.sender ? fullName(chat.sender) : 'someone'}</Bold> in <Bold>{where}</Bold> was reported. EveryGameHQ will
          look into it, and you can remove it yourself.
        </Text>
        {link('Open the chat', `/messages/${chat.conversationId}`)}
      </>
    );
  }
  if (n.kind === 'media_removed' && n.media)
    return (
      <Text style={body}>
        EveryGameHQ removed your {n.media.kind}
        {n.media.caption ? ` "${n.media.caption}"` : ''} after it was reported.
      </Text>
    );
  const tm = n.teamMedia;
  if (tm && n.kind === 'team_media_reported')
    return (
      <>
        <Text style={body}>
          A {tm.media.kind} on <Bold>{tm.team.name}</Bold>'s page was reported. It's hidden while EveryGameHQ looks into it.
        </Text>
        {link('Open the team', `/team/${tm.team.id}`)}
      </>
    );
  if (tm && n.kind === 'team_media_submitted') {
    return (
      <>
        <Text style={body}>
          <NameLink person={tm.media.uploadedBy} /> added a {tm.media.kind} to <Bold>{tm.team.name}</Bold>. It shows to the team once you
          approve it.
        </Text>
        <MediaView media={tm.media} height={200} />
        {tm.status === 'pending'
          ? buttons('Approve', 'Decline', () => api.answerTeamMedia(tm.id, 'approve'), () => api.answerTeamMedia(tm.id, 'decline'))
          : done(tm.status === 'approved', tm.status === 'approved' ? 'Approved.' : 'Declined.')}
      </>
    );
  }
  if (tm && n.kind === 'team_media_answered') {
    return (
      <>
        <Text style={body}>
          {tm.status === 'approved' ? (
            <>
              Your {tm.media.kind} is on <Bold>{tm.team.name}</Bold>'s page.
            </>
          ) : (
            <>
              A coach of <Bold>{tm.team.name}</Bold> didn't approve your {tm.media.kind} for the team's page.
            </>
          )}
        </Text>
        <Text style={{ color: t.accent, fontWeight: '600' }} accessibilityRole="link" onPress={() => openPage(teamPath(tm.team.id))}>
          See the team
        </Text>
      </>
    );
  }

  const ev = n.teamEvent;
  if (ev) {
    const when = `${mediumDate(ev.date)}, ${timeRange(ev.date, ev.start, ev.end)}${zoneNote(ev.timezone)}${ev.locationName ? ` at ${ev.locationName}` : ''}`;
    const what = <Bold>{teamEventName(ev)}</Bold>;
    const texts: Partial<Record<AppNotification['kind'], React.ReactNode>> = {
      team_event_added:
        ev.series ? (
          <>
            {ev.team.name} added {what} {repeatLabel(ev.series)} from {when}, through {mediumDate(ev.series.until)}.
          </>
        ) : (
          <>
            {ev.team.name} added {what}: {when}.
          </>
        ),
      // n.series: the change was to it and others in its series.
      team_event_changed: n.series ? (
        <>
          {ev.team.name} changed {what}, {repeatLabel(n.series)} from {mediumDate(ev.date)} on. It's now {timeRange(ev.date, ev.start, ev.end)}
          {zoneNote(ev.timezone)}
          {ev.locationName ? ` at ${ev.locationName}` : ''}.
        </>
      ) : (
        <>
          {ev.team.name} changed {what}. It's now {when}.
        </>
      ),
      team_event_canceled: n.series ? (
        <>
          {ev.team.name} canceled {what}, {repeatLabel(n.series)} from {mediumDate(ev.date)} on.
        </>
      ) : (
        <>
          {ev.team.name} canceled {what} on {mediumDate(ev.date)}.
        </>
      ),
    };
    return (
      <>
        <Text style={body}>{texts[n.kind]}</Text>
        {/* Several events of a series are best seen on the team's schedule. */}
        {n.series || (n.kind === 'team_event_added' && ev.series) ? (
          <Text style={{ color: t.accent, fontWeight: '600' }} accessibilityRole="link" onPress={() => openPage(teamPath(ev.team.id))}>
            See the schedule
          </Text>
        ) : (
          <Text style={{ color: t.accent, fontWeight: '600' }} accessibilityRole="link" onPress={() => openPage(teamEventPath(ev.id))}>
            See the event
          </Text>
        )}
      </>
    );
  }

  if (n.kind.startsWith('team_')) {
    const team = n.team;
    const old = n.oldTeam;
    const player = n.player ? (n.player.id === user.id ? 'You' : n.player.firstName || fullName(n.player)) : '';
    const is = player === 'You' ? 'are' : 'is';
    // Like "Blue (U12, Westside Hoops)".
    const named = (x: TeamNotice) => (
      <>
        <Bold>{x.name}</Bold>
        {x.league ? ` (${[x.division, x.league.name].filter(Boolean).join(', ')})` : ''}
      </>
    );
    const coaches = team?.coaches.length ? ` Coach: ${team.coaches.map(fullName).join(', ')}.` : '';
    const texts: Partial<Record<AppNotification['kind'], React.ReactNode>> = {
      team_placed: team && (
        <>
          {player} {is} on {named(team)}.{coaches}
        </>
      ),
      team_moved: team && old && (
        <>
          {player} moved from <Bold>{old.name}</Bold> to {named(team)}.{coaches}
        </>
      ),
      team_unplaced: old && (
        <>
          {player} {is} no longer on {named(old)}.{old.league ? ' The league will let you know about a new team.' : ''}
        </>
      ),
      team_coaching: team && <>You're helping run {named(team)}. Its roster is on its page.</>,
      team_player_joined: team && (
        <>
          {player} joined {named(team)}.
        </>
      ),
      team_player_left: team && (
        <>
          {player} left {named(team)}.
        </>
      ),
    };
    return (
      <>
        <Text style={body}>{texts[n.kind]}</Text>
        {team && (
          <Text style={{ color: t.accent, fontWeight: '600' }} accessibilityRole="link" onPress={() => openPage(teamPath(team.id))}>
            See the team
          </Text>
        )}
      </>
    );
  }

  const ce = n.coachEvent;
  if (ce) {
    const on = `${mediumDate(ce.date)} at ${timeLabel(ce.start)}${zoneNote(ce.timezone)}`;
    const c = n.canceledSignup;
    // Who runs it: the coach, or the organization.
    const runner = ce.organizationName ?? ce.coachName;
    return (
      <>
        <Text style={body}>
          {n.kind === 'event_signup_canceled' && c ? (
            <>
              <Bold>{c.canceledBy}</Bold> canceled {c.canceledBy === c.name ? 'their' : <><Bold>{c.name}</Bold>'s</>} spot
              in <Bold>{ce.title}</Bold> on {on}, {howEarly(ce, c.canceledAt)}.{' '}
              {c.signedUpBy === c.name ? `${c.name} had signed up` : `${c.signedUpBy} had signed them up`} on{' '}
              {when(c.signedUpAt)}.
            </>
          ) : n.kind === 'organization_event_coaching' ? (
            <>
              {runner} put you on <Bold>{ce.title}</Bold> on {on}. It's on your calendar, and that time is taken from your
              hours.
            </>
          ) : n.kind === 'event_changed' ? (
            n.series ? (
              <>
                {runner} changed <Bold>{ce.title}</Bold>, {repeatLabel(n.series)} from {mediumDate(ce.date)} on. It's now{' '}
                {timeRange(ce.date, ce.start, ce.end)}
                {zoneNote(ce.timezone)} at {ce.locationName}.
              </>
            ) : (
              <>
                {runner} changed <Bold>{ce.title}</Bold>. It's now {mediumDate(ce.date)}, {timeRange(ce.date, ce.start, ce.end)}
                {zoneNote(ce.timezone)} at {ce.locationName}.
              </>
            )
          ) : n.kind === 'event_restored' ? (
            <>
              {runner} put <Bold>{ce.title}</Bold> on {on} back on. Everyone who was signed up still has their spot.
            </>
          ) : n.series ? (
            <>
              {runner} canceled <Bold>{ce.title}</Bold>, {repeatLabel(n.series)} from {mediumDate(ce.date)} on.
            </>
          ) : (
            <>
              {runner} canceled <Bold>{ce.title}</Bold> on {on}.
            </>
          )}
        </Text>
        <Text style={{ color: t.accent, fontWeight: '600' }} accessibilityRole="link" onPress={() => openPage(ce.path)}>
          See the event
        </Text>
      </>
    );
  }

  const os = n.organizationStaff;
  if (os) {
    const org = os.organization;
    const as = os.role === 'admin' ? 'an admin' : 'a coach';
    return (
      <>
        <Text style={body}>
          {os.addedBy ? <NameLink person={os.addedBy} /> : 'Someone'} added you to <Bold>{org.name}</Bold>
          {os.role ? ` as ${as}.` : '. You\'re no longer on its staff.'}
          {os.role === 'admin' ? ' You can manage it, and run its leagues.' : ''}
        </Text>
        {os.role && (
          <Text
            style={{ color: t.accent, fontWeight: '600' }}
            accessibilityRole="link"
            onPress={() => openPage(os.role === 'admin' ? `${organizationPath(org)}/manage` : organizationPath(org))}
          >
            {os.role === 'admin' ? 'Manage it' : 'See its page'}
          </Text>
        )}
      </>
    );
  }

  const tag = n.mediaTag;
  if (tag?.media) {
    const media = tag.media;
    return (
      <>
        <Text style={body}>
          <Bold>{fullName(tag.taggedBy)}</Bold> tagged {whom(tag.person, user)} in a {media.kind}.
        </Text>
        <View style={{ maxWidth: 360 }}>
          <MediaView media={media} height={200} />
        </View>
        {!!media.caption && <Text style={{ color: t.mutedStrong }}>{media.caption}</Text>}
        {tag.status === 'pending'
          ? buttons('Accept tag', 'Decline', () => api.answerTag(tag.id, 'accept'), () => api.answerTag(tag.id, 'decline'))
          : done(tag.status === 'accepted', tag.status === 'accepted' ? 'Tag accepted.' : 'Tag declined.')}
        {!media.hidden &&
          (reporting ? (
            <ReportForm
              what={`this ${media.kind}`}
              note="It's hidden from everyone while EveryGameHQ reviews it."
              onReport={async (reason, details) => {
                await api.reportMedia(media.id, reason, details);
                setReporting(false);
                act(async () => {});
              }}
              onCancel={() => setReporting(false)}
            />
          ) : (
            <View style={{ flexDirection: 'row' }}>
              <Button label="Report" kind="danger" disabled={busy} onPress={() => setReporting(true)} />
            </View>
          ))}
      </>
    );
  }
  return null;
}
