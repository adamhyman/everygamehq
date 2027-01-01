// The Reports page, for EveryGameHQ staff: reported photos, videos, and messages waiting for review, what to do about
// each, the people stopped from sending messages, and what staff have done. Everyone else is told there's no such page.
import { useEffect, useState } from 'react';
import { ActivityIndicator, Text, View } from 'react-native';

import { font, radius, useTheme } from '../theme';
import {
  api,
  ApiError,
  fullName,
  type ApiUser,
  type ReportedMedia,
  type ReportedMessage,
  type ReportedPerson,
  type ReportsPage,
  type StaffMessage,
  type StaffPerson,
  type StaffReport,
} from './api';
import { MediaView } from './PhotosScreen';
import { Button, Card, Choice, confirm, Message, NameLink } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

const when = (ms: number) =>
  new Date(ms).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });

type Tab = 'photos' | 'messages' | 'people' | 'bans' | 'done';

// Their name, and whether their account is turned off.
function Person({ person }: { person: StaffPerson | null }) {
  const { t } = useTheme();
  if (!person) return <Text style={{ color: t.muted }}>a deleted account</Text>;
  return (
    <Text style={{ color: t.text }}>
      <NameLink person={person} />
      {!person.active && <Text style={{ color: t.danger }}> (turned off)</Text>}
    </Text>
  );
}

// Who reported it, when, why, and in their own words. A safety report stands out.
function Reports({ reports }: { reports: StaffReport[] }) {
  const { t } = useTheme();
  return (
    <View style={{ gap: 6, paddingTop: 8, borderTopWidth: 1, borderTopColor: t.grid }}>
      {reports.map((r) => (
        <Text key={r.id} style={{ color: t.text }}>
          <Person person={r.reportedBy} /> reported it {when(r.createdAt)}
          {r.reasonLabel ? (
            <Text style={{ fontWeight: '700', color: r.reason === 'safety' ? t.danger : t.text }}> · {r.reasonLabel}</Text>
          ) : null}
          {r.details ? `: "${r.details}"` : ''}
        </Text>
      ))}
    </View>
  );
}

export const isStaff = (user: ApiUser) => !!user.staff;

export function ReportsScreen({ user, goTo }: { user: ApiUser; goTo: (path: string) => void }) {
  const { t } = useTheme();
  const [page, setPage] = useState<ReportsPage | null>(null);
  const [tab, setTab] = useState<Tab>('photos');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  // The conversations around reported messages, once staff ask to read them.
  const [context, setContext] = useState<Record<number, StaffMessage[]>>({});

  useEffect(() => {
    if (isStaff(user)) api.staffReports().then(setPage, (e) => setError(errorText(e)));
  }, []);

  if (!isStaff(user)) {
    return (
      <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center' }}>
        <Card title="Reports">
          <Text style={{ color: t.text }}>No such page.</Text>
        </Card>
      </View>
    );
  }

  // Runs something that answers with the page.
  const run = async (key: string, action: () => Promise<ReportsPage>) => {
    setBusy(key);
    setError(null);
    try {
      setPage(await action());
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  };

  const reviewMedia = async (media: ReportedMedia, action: 'show' | 'keep' | 'turnOff') => {
    if (action === 'turnOff' && !(await confirm(`Keep it removed and turn off ${fullName(media.uploadedBy)}'s account? They won't be able to log in.`, 'Turn off')))
      return;
    run(`media-${media.id}-${action}`, () => api.reviewMedia(media.id, action));
  };

  const reviewMessage = async (message: ReportedMessage, action: 'keep' | 'remove' | 'ban' | 'turnOff') => {
    const name = message.sender ? fullName(message.sender) : 'them';
    const question = {
      keep: null,
      remove: null,
      ban: `Remove it and stop ${name} sending messages? They'll still be able to read their conversations, until you let them message again.`,
      turnOff: `Remove it and turn off ${name}'s account? They won't be able to log in.`,
    }[action];
    if (question && !(await confirm(question, action === 'ban' ? 'Stop them' : 'Turn off'))) return;
    run(`message-${message.id}-${action}`, () => api.reviewMessage(message.id, action));
  };

  const reviewPerson = async (reported: ReportedPerson, action: 'keep' | 'ban' | 'turnOff') => {
    const name = fullName(reported.person);
    const question = {
      keep: null,
      ban: `Stop ${name} sending messages? They'll still be able to read their conversations, until you let them message again.`,
      turnOff: `Turn off ${name}'s account? They won't be able to log in.`,
    }[action];
    if (question && !(await confirm(question, action === 'ban' ? 'Stop them' : 'Turn off'))) return;
    run(`person-${reported.id}-${action}`, () => api.reviewPerson(reported.id, action));
  };

  const readAround = async (message: ReportedMessage) => {
    setBusy(`context-${message.id}`);
    try {
      const res = await api.messageContext(message.id);
      setContext({ ...context, [message.id]: res.messages });
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  };

  const nothing = (text: string) => (
    <Card>
      <Text style={{ color: t.text }}>{text}</Text>
    </Card>
  );

  const counted = (label: string, n: number) => (n ? `${label} (${n})` : label);

  let shown;
  if (!page) shown = <ActivityIndicator />;
  else if (tab === 'photos')
    shown = !page.photos.length
      ? nothing('No reported photos or videos are waiting.')
      : page.photos.map((m) => (
          <Card key={m.id}>
            <View style={{ gap: 10 }}>
              <MediaView media={m} height={360} />
              {!!m.caption && <Text style={{ color: t.text }}>"{m.caption}"</Text>}
              <Text style={{ color: t.mutedStrong }}>
                Added {when(m.createdAt)} by <Person person={m.uploadedBy} />
                {m.team && (
                  <>
                    {' '}to{' '}
                    <Text style={{ color: t.accent }} onPress={() => goTo(`/team/${m.team!.id}`)}>
                      {m.team.name}
                    </Text>
                  </>
                )}
                {m.deleted && ' · they deleted it since'}
              </Text>
              {m.tagged.length > 0 && <Text style={{ color: t.mutedStrong }}>Tagged: {m.tagged.map(fullName).join(', ')}</Text>}
              <Reports reports={m.reports} />
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
                <Button label="Show it again" kind="secondary" busy={busy === `media-${m.id}-show`} onPress={() => reviewMedia(m, 'show')} />
                <Button label="Keep it removed" busy={busy === `media-${m.id}-keep`} onPress={() => reviewMedia(m, 'keep')} />
                {m.uploadedBy.active && (
                  <Button label="Turn off their account" kind="danger" busy={busy === `media-${m.id}-turnOff`} onPress={() => reviewMedia(m, 'turnOff')} />
                )}
              </View>
            </View>
          </Card>
        ));
  else if (tab === 'messages')
    shown = !page.messages.length
      ? nothing('No reported messages are waiting.')
      : page.messages.map((m) => (
          <Card key={m.id}>
            <View style={{ gap: 10 }}>
              <Text style={{ color: t.mutedStrong }}>
                In {m.conversation.title} · sent {when(m.createdAt)} by <Person person={m.sender} />
                {m.organization ? ` for ${m.organization.name}` : ''}
                {m.hidden && ' · hidden from everyone'}
                {m.removed && ' · removed'}
              </Text>
              <Text selectable style={{ color: t.text, fontSize: font.md, backgroundColor: t.chip, padding: 12, borderRadius: radius.md }}>
                {m.isPoll ? `Poll: ${m.text}` : m.text}
              </Text>
              <Reports reports={m.reports} />
              {context[m.id] ? (
                <View style={{ gap: 4, padding: 12, borderRadius: radius.md, borderWidth: 1, borderColor: t.grid }}>
                  {context[m.id].map((c) => (
                    <Text key={c.id} style={{ color: t.text, fontWeight: c.id === m.id ? '700' : '400' }}>
                      <Text style={{ color: t.mutedStrong }}>
                        {c.sender ? fullName(c.sender) : 'Deleted account'}, {when(c.createdAt)}
                        {c.removed ? ' (removed)' : ''}:{' '}
                      </Text>
                      {c.text}
                    </Text>
                  ))}
                </View>
              ) : (
                <View style={{ flexDirection: 'row' }}>
                  <Button label="Read the conversation around it" kind="secondary" busy={busy === `context-${m.id}`} onPress={() => readAround(m)} />
                </View>
              )}
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
                <Button label="Leave it up" kind="secondary" busy={busy === `message-${m.id}-keep`} onPress={() => reviewMessage(m, 'keep')} />
                <Button label="Remove it" busy={busy === `message-${m.id}-remove`} onPress={() => reviewMessage(m, 'remove')} />
                {m.sender?.active && (
                  <>
                    <Button label="Stop them messaging" kind="danger" busy={busy === `message-${m.id}-ban`} onPress={() => reviewMessage(m, 'ban')} />
                    <Button label="Turn off their account" kind="danger" busy={busy === `message-${m.id}-turnOff`} onPress={() => reviewMessage(m, 'turnOff')} />
                  </>
                )}
              </View>
            </View>
          </Card>
        ));
  else if (tab === 'people')
    shown = !page.people.length
      ? nothing('No reported people are waiting.')
      : page.people.map((p) => (
          <Card key={p.id}>
            <View style={{ gap: 10 }}>
              <Text style={{ color: t.text, fontSize: font.md }}>
                <Person person={p.person} />, reported from a conversation between the two of them
              </Text>
              <Reports reports={[p.report]} />
              <Text style={{ color: t.mutedStrong, fontWeight: '600' }}>Their messages there</Text>
              <View style={{ gap: 4, padding: 12, borderRadius: radius.md, borderWidth: 1, borderColor: t.grid }}>
                {p.messages.length ? (
                  p.messages.map((c) => (
                    <Text key={c.id} style={{ color: t.text }}>
                      <Text style={{ color: t.mutedStrong }}>
                        {when(c.createdAt)}
                        {c.removed ? ' (removed)' : ''}:{' '}
                      </Text>
                      {c.text}
                    </Text>
                  ))
                ) : (
                  <Text style={{ color: t.muted }}>They haven't sent any.</Text>
                )}
              </View>
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
                <Button label="Take no action" kind="secondary" busy={busy === `person-${p.id}-keep`} onPress={() => reviewPerson(p, 'keep')} />
                {p.person.active && (
                  <>
                    <Button label="Stop them messaging" kind="danger" busy={busy === `person-${p.id}-ban`} onPress={() => reviewPerson(p, 'ban')} />
                    <Button label="Turn off their account" kind="danger" busy={busy === `person-${p.id}-turnOff`} onPress={() => reviewPerson(p, 'turnOff')} />
                  </>
                )}
              </View>
            </View>
          </Card>
        ));
  else if (tab === 'bans')
    shown = !page.bans.length ? (
      nothing('Nobody is stopped from sending messages.')
    ) : (
      <Card>
        {page.bans.map((b, i) => (
          <View key={b.id} style={{ flexDirection: 'row', alignItems: 'center', gap: 12, paddingVertical: 10, borderTopWidth: i ? 1 : 0, borderTopColor: t.grid }}>
            <View style={{ flex: 1 }}>
              <Person person={b.person} />
              <Text style={{ color: t.muted, fontSize: font.sm }}>
                Stopped {when(b.createdAt)}
                {b.staff ? ` by ${fullName(b.staff)}` : ''}
              </Text>
            </View>
            <Button label="Let them message" kind="secondary" busy={busy === `ban-${b.id}`} onPress={() => run(`ban-${b.id}`, () => api.liftMessagingBan(b.id))} />
          </View>
        ))}
      </Card>
    );
  else
    shown = !page.done.length ? (
      nothing('Nothing yet.')
    ) : (
      <Card>
        {page.done.map((a, i) => (
          <View key={a.id} style={{ paddingVertical: 8, borderTopWidth: i ? 1 : 0, borderTopColor: t.grid }}>
            <Text style={{ color: t.text }}>
              <Text style={{ fontWeight: '700' }}>{a.staff ? fullName(a.staff) : 'Former staff'}</Text> · {a.label}
              {a.person && (
                <>
                  {' '}
                  · <Person person={a.person} />
                </>
              )}
            </Text>
            <Text style={{ color: t.muted, fontSize: font.sm }}>{when(a.createdAt)}</Text>
          </View>
        ))}
      </Card>
    );

  return (
    <View style={{ maxWidth: 860, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Text style={{ fontSize: font.xxl, fontWeight: '800', color: t.heading }}>Reports</Text>
      <Choice
        options={[
          { key: 'photos' as const, label: counted('Photos and videos', page?.photos.length ?? 0) },
          { key: 'messages' as const, label: counted('Messages', page?.messages.length ?? 0) },
          { key: 'people' as const, label: counted('People', page?.people.length ?? 0) },
          { key: 'bans' as const, label: counted('Stopped from messaging', page?.bans.length ?? 0) },
          { key: 'done' as const, label: 'Done' },
        ]}
        value={tab}
        onChange={setTab}
      />
      <Message text={error} />
      {shown}
    </View>
  );
}
