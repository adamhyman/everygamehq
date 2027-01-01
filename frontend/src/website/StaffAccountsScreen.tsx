// The Accounts page, for EveryGameHQ staff: find any account by name, email, phone, username, or id, and see
// everything about it at a glance. Everyone else is told there's no such page.
import { useEffect, useState, type ReactNode } from 'react';
import { ActivityIndicator, Pressable, Text, View } from 'react-native';

import { font, radius, useTheme } from '../theme';
import { api, ApiError, fullName, type ApiUser, type FoundAccount, type StaffAccountPage, type StaffPerson } from './api';
import { Card, Field, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

const when = (ms: number) =>
  new Date(ms).toLocaleString(undefined, { month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' });
const day = (ms: number) => new Date(ms).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });


const ROLE_NAMES: Record<string, string> = { player: 'Player', coach: 'Coach', parent: 'Parent / Guardian' };

// What kind of account it is, like "Youth player" or "Coach, parent".
function kindOf(person: ApiUser & { juniorCoach?: boolean }) {
  if (person.type === 'youth') return person.juniorCoach ? 'Youth player, Junior Coach' : 'Youth player';
  const roles = person.roles.map((r) => ROLE_NAMES[r] ?? r);
  return roles.length ? `Adult: ${roles.join(', ').toLowerCase()}` : 'Adult, no roles';
}

export function StaffAccountsScreen({ user, id, goTo }: { user: ApiUser; id: number | null; goTo: (path: string) => void }) {
  const { t } = useTheme();
  const [q, setQ] = useState('');
  const [found, setFound] = useState<FoundAccount[] | null>(null);
  const [page, setPage] = useState<StaffAccountPage | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Searches as staff type, once they pause.
  useEffect(() => {
    if (!user.staff) return;
    if (!q.trim()) return setFound(null);
    let current = true;
    const timer = setTimeout(() => {
      api.staffFindAccounts(q.trim()).then(
        (res) => current && setFound(res.accounts),
        (e) => current && setError(errorText(e)),
      );
    }, 300);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [q]);

  useEffect(() => {
    if (user.staff && id) api.staffAccount(id).then(setPage, (e) => setError(errorText(e)));
  }, []);

  if (!user.staff) {
    return (
      <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center' }}>
        <Card title="Accounts">
          <Text style={{ color: t.text }}>No such page.</Text>
        </Card>
      </View>
    );
  }

  const open = (accountId: number) => goTo(`/staff/accounts/${accountId}`);

  return (
    <View style={{ maxWidth: 960, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Text style={{ fontSize: font.xxl, fontWeight: '800', color: t.heading }}>Accounts</Text>
      <Field
        label="Find an account"
        placeholder="Name, email, phone, username, or id"
        value={q}
        onChangeText={setQ}
        autoCapitalize="none"
        autoCorrect={false}
        hint={id ? undefined : 'Looking at an account is kept with what staff do.'}
      />
      <Message text={error} />
      {found && (
        <Card>
          {found.length ? (
            found.map((a, i) => (
              <Pressable
                key={a.id}
                onPress={() => open(a.id)}
                accessibilityRole="link"
                style={{ paddingVertical: 10, borderTopWidth: i ? 1 : 0, borderTopColor: t.grid }}
              >
                <Text style={{ color: t.accent, fontWeight: '700' }}>
                  {fullName(a)}
                  {!a.active && <Text style={{ color: t.danger, fontWeight: '400' }}> (turned off)</Text>}
                </Text>
                <Text style={{ color: t.muted, fontSize: font.sm }}>
                  {[kindOf(a), a.username && `@${a.username}`, a.email, a.phone, `joined ${day(a.joinedAt)}`, `#${a.id}`]
                    .filter(Boolean)
                    .join(' · ')}
                </Text>
              </Pressable>
            ))
          ) : (
            <Text style={{ color: t.text }}>No accounts match.</Text>
          )}
        </Card>
      )}
      {id && !page && !error && <ActivityIndicator />}
      {page && <AccountView page={page} open={open} goTo={goTo} />}
    </View>
  );
}

// A label and what it is, on one line.
function Row({ label, children }: { label: string; children: ReactNode }) {
  const { t } = useTheme();
  return (
    <View style={{ flexDirection: 'row', gap: 12, paddingVertical: 4 }}>
      <Text style={{ color: t.muted, width: 130 }}>{label}</Text>
      <Text style={{ color: t.text, flex: 1 }}>{children}</Text>
    </View>
  );
}

// A number with what it counts, for the at-a-glance row.
function Count({ n, label, warn }: { n: number; label: string; warn?: boolean }) {
  const { t } = useTheme();
  return (
    <View style={{ minWidth: 110, padding: 12, borderRadius: radius.md, backgroundColor: t.chip, flexGrow: 1 }}>
      <Text style={{ fontSize: font.xl, fontWeight: '800', color: warn && n ? t.danger : t.heading }}>{n}</Text>
      <Text style={{ color: t.mutedStrong, fontSize: font.sm }}>{label}</Text>
    </View>
  );
}

function None({ text }: { text: string }) {
  const { t } = useTheme();
  return <Text style={{ color: t.muted }}>{text}</Text>;
}

function AccountView({ page, open, goTo }: { page: StaffAccountPage; open: (id: number) => void; goTo: (path: string) => void }) {
  const { t } = useTheme();
  const { account: a, state, family, teams, events, photos, messages, practice } = page;
  const openReports = page.reports.filter((r) => r.open).length;

  // Someone else's name, opening their account here.
  const Person = ({ person }: { person: StaffPerson | null }) =>
    person ? (
      <Text accessibilityRole="link" style={{ color: t.accent, fontWeight: '600' }} onPress={() => open(person.id)}>
        {fullName(person)}
        {!person.active && <Text style={{ color: t.danger, fontWeight: '400' }}> (turned off)</Text>}
      </Text>
    ) : (
      <Text style={{ color: t.muted }}>a deleted account</Text>
    );

  const team = (row: { id: number; name: string }) => (
    <Text accessibilityRole="link" style={{ color: t.accent }} onPress={() => goTo(`/team/${row.id}`)}>
      {row.name}
    </Text>
  );

  const contact = (value: string | null, verified: boolean) =>
    value ? (
      <>
        {value}
        <Text style={{ color: verified ? t.muted : t.danger }}>{verified ? ' · verified' : ' · not verified'}</Text>
      </>
    ) : (
      <Text style={{ color: t.muted }}>None</Text>
    );

  const stateText = state.on
    ? null
    : state.by === 'everygamehq'
      ? 'Turned off by EveryGameHQ'
      : state.by === 'self'
        ? `Turned off by them${state.at ? ` ${day(state.at)}` : ''}`
        : `Turned off by a parent${state.at ? ` ${day(state.at)}` : ''}`;

  const twoColumns = { flexDirection: 'row' as const, flexWrap: 'wrap' as const, gap: 16 };
  const column = { flexGrow: 1, flexBasis: 380 };

  return (
    <View style={{ gap: 16 }}>
      <Card>
        <View style={{ gap: 10 }}>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'baseline', columnGap: 12 }}>
            <Text style={{ fontSize: font.xxl, fontWeight: '800', color: t.heading }}>{fullName(a)}</Text>
            <Text style={{ color: t.muted }}>
              #{a.id}
              {a.username ? ` · @${a.username}` : ''}
            </Text>
          </View>
          <Text style={{ color: t.mutedStrong }}>
            {kindOf(a)}
            {a.staff ? ' · EveryGameHQ staff' : ''}
            {a.djangoAdmin ? ' · Django admin' : ''}
          </Text>
          {stateText && (
            <Text style={{ color: t.danger, fontWeight: '700' }}>
              {stateText}
              {state.by === 'parent' && state.byPerson && (
                <>
                  {' '}(<Person person={state.byPerson} />)
                </>
              )}
              {state.deleteAfter ? ` · deleted for good ${day(state.deleteAfter)}` : ''}
            </Text>
          )}
          {page.ban && (
            <Text style={{ color: t.danger, fontWeight: '700' }}>
              Stopped from messaging {day(page.ban.createdAt)}
              {page.ban.staff ? ` by ${fullName(page.ban.staff)}` : ''}
            </Text>
          )}
          {a.hasPage && a.username && (
            <Text style={{ color: t.accent }} accessibilityRole="link" onPress={() => goTo(`/${a.roles.includes('coach') ? 'coach' : 'player'}/${a.username}`)}>
              Their public page
            </Text>
          )}
        </View>
      </Card>

      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 10 }}>
        <Count n={openReports} label="Open reports" warn />
        <Count n={teams.playing.filter((m) => !m.leftAt).length + teams.running.length} label="Teams now" />
        <Count n={events.signups} label="Event sign-ups" />
        <Count n={photos.uploaded} label="Photos and videos" />
        <Count n={messages.sent} label="Messages sent" />
        <Count n={practice.stats + practice.practiceSessions + practice.drillSessions} label="Stats and practice" />
      </View>

      <View style={twoColumns}>
        <View style={[column, { gap: 16 }]}>
          <Card title="Account">
            <Row label="Email">{contact(a.email, a.emailVerified)}</Row>
            <Row label="Phone">{contact(a.phone, a.phoneVerified)}</Row>
            <Row label="Date of birth">{a.birthDate ? `${a.birthDate} (${a.age})` : <None text="Not given" />}</Row>
            <Row label="Time zone">{a.timezone ?? <None text="Not known" />}</Row>
            <Row label="Joined">{when(a.joinedAt)}</Row>
            <Row label="Added by">{a.createdBy ? <Person person={a.createdBy} /> : <None text="Themselves" />}</Row>
            <Row label="Last logged in">{a.lastLogin ? when(a.lastLogin) : <None text="Not since this was kept" />}</Row>
            <Row label="Logged in now">{a.loggedIn ? 'Yes' : 'No'}</Row>
            {a.type === 'youth' && <Row label="Runs own account">{a.claimed ? 'Yes' : 'No, a parent does'}</Row>}
            {a.type === 'youth' && <Row label="Answers for self">{a.canRsvp ? 'Yes' : 'No, parents RSVP'}</Row>}
            <Row label="Phones">
              {page.devices.length ? (
                page.devices.map((d) => `${d.platform || 'Phone'}, last used ${day(d.usedAt)}`).join('\n')
              ) : (
                <None text="No app logged in" />
              )}
            </Row>
            <Row label="Calendar feed">{page.calendarFeed ? 'Made' : 'None'}</Row>
            {a.betaFeatures.length > 0 && <Row label="Trying out">{a.betaFeatures.join(', ')}</Row>}
          </Card>

          <Card title="Family">
            <Row label="Parents">
              {family.parents.length ? (
                family.parents.map((p, i) => (
                  <Text key={p.person.id}>
                    {i ? '\n' : ''}
                    <Person person={p.person} />
                    {p.relationship ? ` (${p.relationship.toLowerCase()})` : ''}
                  </Text>
                ))
              ) : (
                <None text="None" />
              )}
            </Row>
            <Row label="Children">
              {family.children.length ? (
                family.children.map((c, i) => (
                  <Text key={c.person.id}>
                    {i ? '\n' : ''}
                    <Person person={c.person} />
                    {c.relationship ? ` (they're their ${c.relationship.toLowerCase()})` : ''}
                  </Text>
                ))
              ) : (
                <None text="None" />
              )}
            </Row>
            {family.requests.length > 0 && (
              <Row label="Waiting to link">
                {family.requests.map((r, i) => (
                  <Text key={i}>
                    {i ? '\n' : ''}
                    <Person person={r.player} /> asked <Person person={r.parent} />, {day(r.createdAt)}
                  </Text>
                ))}
              </Row>
            )}
          </Card>

          <Card title="Teams and groups">
            <Row label="Plays on">
              {teams.playing.length ? (
                teams.playing.map((m, i) => (
                  <Text key={`${m.id}-${m.joinedAt}`} style={{ color: m.leftAt ? t.muted : t.text }}>
                    {i ? '\n' : ''}
                    {team(m)} · joined {day(m.joinedAt)}
                    {m.leftAt ? `, left ${day(m.leftAt)}` : ''}
                  </Text>
                ))
              ) : (
                <None text="No teams" />
              )}
            </Row>
            <Row label="Runs">
              {teams.running.length ? (
                teams.running.map((s, i) => (
                  <Text key={s.id}>
                    {i ? '\n' : ''}
                    {team(s)} · {s.role.toLowerCase()}
                  </Text>
                ))
              ) : (
                <None text="No teams" />
              )}
            </Row>
            {teams.past.length > 0 && (
              <Row label="Used to run">
                {teams.past.map((s, i) => (
                  <Text key={s.id}>
                    {i ? '\n' : ''}
                    {team(s)} · {s.role.toLowerCase()}
                  </Text>
                ))}
              </Row>
            )}
            <Row label="Organizations">
              {page.organizations.length ? (
                page.organizations.map((o, i) => (
                  <Text key={o.id}>
                    {i ? '\n' : ''}
                    <Text style={{ color: t.accent }} onPress={() => goTo(`/orgs/${o.id}`)}>
                      {o.name}
                    </Text>{' '}
                    · {o.role.toLowerCase()}
                  </Text>
                ))
              ) : (
                <None text="None" />
              )}
            </Row>
            <Row label="Leagues run">
              {page.leagues.length ? (
                page.leagues.map((l, i) => (
                  <Text key={l.slug}>
                    {i ? '\n' : ''}
                    <Text style={{ color: t.accent }} onPress={() => goTo(`/league/${l.slug}`)}>
                      {l.name}
                    </Text>
                  </Text>
                ))
              ) : (
                <None text="None" />
              )}
            </Row>
          </Card>

          <Card title="Events and leagues">
            <Row label="Coaching">
              {events.coaching} events, {events.coachingUpcoming} coming up
            </Row>
            <Row label="Signed up for">
              {events.recentSignups.length ? (
                events.recentSignups.map((s, i) => (
                  <Text key={s.id}>
                    {i ? '\n' : ''}
                    <Text style={{ color: t.accent }} onPress={() => goTo(`/events/${s.id}`)}>
                      {s.title}
                    </Text>{' '}
                    · {s.date}
                    {s.signedUpBy.id !== a.id && (
                      <>
                        {' '}· by <Person person={s.signedUpBy} />
                      </>
                    )}
                  </Text>
                ))
              ) : (
                <None text="Nothing" />
              )}
              {events.signups > events.recentSignups.length && <None text={`\nand ${events.signups - events.recentSignups.length} more`} />}
            </Row>
            <Row label="League sign-ups">
              {events.registrations.length ? (
                events.registrations.map((r, i) => `${i ? '\n' : ''}${r.league}, ${r.season} (${r.division}) · ${r.status.toLowerCase()}`).join('')
              ) : (
                <None text="None" />
              )}
            </Row>
          </Card>
        </View>

        <View style={[column, { gap: 16 }]}>
          <Card title={`Reports about them${page.reports.length ? ` (${page.reports.length})` : ''}`}>
            {page.reports.length ? (
              page.reports.map((r, i) => (
                <View key={`${r.about}-${r.id}`} style={{ paddingVertical: 6, borderTopWidth: i ? 1 : 0, borderTopColor: t.grid }}>
                  <Text style={{ color: t.text }}>
                    <Text style={{ fontWeight: '700', color: r.reason === 'safety' ? t.danger : t.text }}>{r.reasonLabel || 'Reported'}</Text>
                    {' '}· {r.about === 'person' ? 'them' : `a ${r.about}`}
                    {r.open ? <Text style={{ color: t.danger }}> · waiting</Text> : <Text style={{ color: t.muted }}> · looked into</Text>}
                  </Text>
                  {!!r.details && <Text style={{ color: t.text }}>"{r.details}"</Text>}
                  <Text style={{ color: t.muted, fontSize: font.sm }}>
                    By <Person person={r.reportedBy} />, {when(r.createdAt)}
                  </Text>
                </View>
              ))
            ) : (
              <None text="Nothing they've added or sent has been reported." />
            )}
            <Text style={{ color: t.muted, marginTop: 8 }}>They've made {page.reportsMade} reports themselves.</Text>
          </Card>

          <Card title="Photos and messages">
            <Row label="Photos and videos">
              {photos.uploaded} added
              {photos.deleted ? `, ${photos.deleted} deleted` : ''}
              {photos.hidden ? <Text style={{ color: t.danger }}>, {photos.hidden} hidden by reports</Text> : null}
            </Row>
            <Row label="Tagged in">{photos.taggedIn}</Row>
            <Row label="Conversations">{messages.conversations}</Row>
            <Row label="Messages sent">
              {messages.sent}
              {messages.removed ? `, ${messages.removed} removed` : ''}
            </Row>
            <Row label="They blocked">
              {messages.blocked.length ? messages.blocked.map((p, i) => <Text key={p.id}>{i ? ', ' : ''}<Person person={p} /></Text>) : <None text="Nobody" />}
            </Row>
            <Row label="Blocked by">
              {messages.blockedBy.length ? messages.blockedBy.map((p, i) => <Text key={p.id}>{i ? ', ' : ''}<Person person={p} /></Text>) : <None text="Nobody" />}
            </Row>
          </Card>

          <Card title="Stats and practice">
            <Row label="Game stats">{practice.stats}</Row>
            <Row label="Shooting practice">{practice.practiceSessions}</Row>
            <Row label="Drills">{practice.drillSessions}</Row>
          </Card>

          <Card title="Emails and texts sent to them">
            <Row label="Notifications">
              {page.notifications.total}, {page.notifications.unread} unread
            </Row>
            {page.emails.length || page.texts.length ? (
              [...page.emails.map((e) => ({ ...e, text: false })), ...page.texts.map((x) => ({ ...x, subject: 'Text', text: true }))]
                .sort((x, y) => y.sentAt - x.sentAt)
                .map((m, i) => (
                  <View key={i} style={{ paddingVertical: 6, borderTopWidth: 1, borderTopColor: t.grid }}>
                    <Text style={{ color: t.text }}>
                      {m.text ? `Text: ${m.type.toLowerCase()}` : m.subject}
                      {m.status !== 'sent' && <Text style={{ color: t.danger }}> · {m.status}</Text>}
                    </Text>
                    {!!m.error && <Text style={{ color: t.danger, fontSize: font.sm }}>{m.error}</Text>}
                    <Text style={{ color: t.muted, fontSize: font.sm }}>
                      {m.text ? 'Text' : m.type} · {when(m.sentAt)}
                    </Text>
                  </View>
                ))
            ) : (
              <None text="Nothing sent yet." />
            )}
          </Card>

          <Card title="What staff have done">
            {page.staffActions.length ? (
              page.staffActions.map((s, i) => (
                <View key={s.id} style={{ paddingVertical: 6, borderTopWidth: i ? 1 : 0, borderTopColor: t.grid }}>
                  <Text style={{ color: t.text }}>
                    <Text style={{ fontWeight: '700' }}>{s.staff ? fullName(s.staff) : 'Former staff'}</Text> · {s.label}
                  </Text>
                  <Text style={{ color: t.muted, fontSize: font.sm }}>{when(s.createdAt)}</Text>
                </View>
              ))
            ) : (
              <None text="Nothing yet." />
            )}
          </Card>
        </View>
      </View>
    </View>
  );
}
