// An event's sign-up page: /events/123, or /event/<link name> if the coach gave it one. Anyone can see it; logging in lets you sign up yourself or your children (coaches can't sign up the players they coach). Its coach can edit, cancel, or delete it here too, and put a canceled one back on.
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Text, View } from 'react-native';

import { font, useTheme } from '../theme';
import { activeSports, agesLabel, api, money, priceLabel, ApiError, fullName, mediumDate, organizationPath, repeatLabel, type ApiUser, type CoachLocation, type EventPage } from './api';
import { AuthScreen } from './AuthScreen';
import { useCalendarColors } from './calendarColors';
import { EventForm, EventSignups, longDate, MapLinks, StatusBadge, timeRange } from './CoachScheduleScreen';
import { DateTile } from './EventList';
import { showAddress } from './routes';
import { zoneName } from './timezones';
import { Button, Card, confirm, Facts, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

type Person = NonNullable<EventPage['people']>[number];

export function EventScreen({
  eventKey,
  user,
  onSignedIn,
  goTo,
}: {
  // The id, or the link name.
  eventKey: number | string;
  user: ApiUser | null;
  onSignedIn: (user: ApiUser) => void;
  goTo: (path: string) => void;
}) {
  const { t } = useTheme();
  const colors = useCalendarColors();
  const [event, setEvent] = useState<EventPage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  // The coach's places and time zone, which the form needs, while they edit the event.
  const [editing, setEditing] = useState<{ locations: CoachLocation[]; coachZone: string } | null>(null);
  const [opening, setOpening] = useState(false);
  // The address the page loads from. Changing the event's link name changes it.
  const [pageKey, setPageKey] = useState(eventKey);

  const load = useCallback(() => {
    api.eventPage(pageKey).then(setEvent, (e) => setError(errorText(e)));
  }, [pageKey]);

  // Again after logging in, to get who you can sign up.
  useEffect(load, [load, user?.id]);

  if (!event) {
    return (
      <View style={{ maxWidth: 560, width: '100%', alignSelf: 'center' }}>
        <Card title="Event">{error ? <Message text={error} /> : <ActivityIndicator />}</Card>
      </View>
    );
  }

  const ages = agesLabel(event);
  const price = priceLabel(event);
  // A series signed up for all at once costs its price for each date that's still on.
  const dates = event.series?.signup === 'all' ? event.seriesDates.filter((d) => !d.canceled).length : 1;
  const fits = (age: number) => (event.minAge === null || age >= event.minAge) && (event.maxAge === null || age <= event.maxAge);
  const rank = (p: Person) => (p.signupId !== null ? 0 : p.age !== null && !fits(p.age) ? 2 : 1);

  const run = async (person: Person, action: () => Promise<unknown>, done: string) => {
    setBusy(person.id);
    setError(null);
    setNote(null);
    try {
      await action();
      setNote(done);
      load();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  };

  const signUp = async (person: Person) => {
    // Without a date of birth the server can't check the age, so the person signing up confirms it.
    const confirmAge = !!ages && person.age === null;
    if (confirmAge && !(await confirm(`Confirm that ${person.isYou ? 'you' : person.name} will be ${ages!.toLowerCase()} on ${longDate(event.date)}.`, 'Yes, sign up'))) return;
    run(person, () => api.signUp(event.id, person.id, confirmAge), `${person.isYou ? "You're" : `${person.name} is`} signed up.`);
  };

  const cancel = async (person: Person) => {
    if (!(await confirm(`Cancel ${person.isYou ? 'your' : `${person.name}'s`} spot at ${event.title}?`, 'Cancel spot'))) return;
    run(person, () => api.cancelSignup(event.id, person.signupId!), `${person.isYou ? 'Your' : `${person.name}'s`} spot is cancelled.`);
  };

  const restore = async () => {
    if (!(await confirm(`Put ${event.title} on ${longDate(event.date)} back on? Everyone signed up is told.`, 'Put it back on'))) return;
    setOpening(true);
    setError(null);
    try {
      await api.restoreEvent(event.id);
      setNote('Event back on. Everyone signed up was told.');
      load();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setOpening(false);
    }
  };

  const startEditing = async () => {
    setOpening(true);
    setError(null);
    setNote(null);
    try {
      const [schedule, locations] = await Promise.all([api.coachSchedule(), api.locations()]);
      setEditing({ locations, coachZone: schedule.timezone });
    } catch (e) {
      setError(errorText(e));
    } finally {
      setOpening(false);
    }
  };

  const saved = async (message: string) => {
    setEditing(null);
    setNote(message);
    // Reloaded by id, since the link name may have changed; the address then shows the new one.
    try {
      const found = await api.eventPage(event.id);
      setEvent(found);
      const key = found.slug ?? found.id;
      if (key !== pageKey) {
        showAddress(found.slug ? `/event/${encodeURIComponent(found.slug)}` : `/events/${found.id}`);
        setPageKey(key);
      }
    } catch (e) {
      setError(errorText(e));
    }
  };

  const line = { color: t.mutedStrong, marginTop: 4, lineHeight: 20 };

  return (
    <View style={{ maxWidth: 560, width: '100%', alignSelf: 'center', gap: 16 }}>
      {(error || note) && (
        <View>
          <Message text={error} />
          {note && <Message kind="success" text={note} />}
        </View>
      )}
      {editing ? (
        <Card title="Edit this event">
          <EventForm
            event={event}
            locations={editing.locations}
            sports={user ? activeSports(user) : []}
            coachZone={editing.coachZone}
            onSaved={saved}
            onCancel={() => setEditing(null)}
            // A deleted event's page is gone, so back to their calendar.
            onEnded={(how) => (how === 'deleted' ? goTo('/calendar') : saved('Event canceled. Everyone signed up was told.'))}
          />
        </Card>
      ) : (
        <Card>
          <View style={{ flexDirection: 'row', alignItems: 'flex-start', gap: 16 }}>
            <DateTile date={event.date} color={colors.event} faded={event.canceled} large />
            <View style={{ flex: 1, gap: 6 }}>
              <Text style={{ fontSize: font.xxl, fontWeight: '800', color: t.heading, textDecorationLine: event.canceled ? 'line-through' : 'none' }}>
                {event.title}
              </Text>
              <View style={{ flexDirection: 'row' }}>
                <StatusBadge event={event} />
              </View>
            </View>
            {event.youRun &&
              (event.canceled ? (
                <Button label="Put it back on" kind="secondary" onPress={restore} busy={opening} />
              ) : event.organization ? (
                // Its organization's events are changed on its manage page.
                <Button label="Edit" kind="secondary" onPress={() => goTo(`${organizationPath(event.organization!)}/manage`)} />
              ) : (
                <Button label="Edit" kind="secondary" onPress={startEditing} busy={opening} />
              ))}
          </View>
          <View style={{ marginTop: 20 }}>
            <Facts
              items={[
                {
                  label: 'When',
                  value: (
                    <Text style={{ fontSize: font.md, color: t.text }}>
                      {longDate(event.date)}
                      {'\n'}
                      {timeRange(event.date, event.start, event.end)}{' '}
                      <Text style={{ color: t.muted }}>({zoneName(event.timezone)})</Text>
                    </Text>
                  ),
                },
                {
                  label: 'Where',
                  value: (
                    <View>
                      <Text style={{ fontSize: font.md, color: t.text }}>{event.locationName}</Text>
                      {!!event.locationAddress && <Text style={{ color: t.mutedStrong }}>{event.locationAddress}</Text>}
                      {!!event.locationAddress && <MapLinks address={event.locationAddress} />}
                    </View>
                  ),
                },
                {
                  label: event.otherCoaches?.length ? 'Coaches' : 'Coach',
                  value: (
                    <Text style={{ fontSize: font.md, color: t.text }}>
                      {[event.coachName, ...(event.otherCoaches ?? []).map(fullName)].join(', ')}
                      {event.organization && (
                        <>
                          {'\n'}
                          <Text style={{ color: t.accent, fontWeight: '600' }} accessibilityRole="link" onPress={() => goTo(organizationPath(event.organization!))}>
                            {event.organization.name}
                          </Text>
                        </>
                      )}
                    </Text>
                  ),
                },
                // agesLabel says "Ages 9 – 13"; the label already says Ages.
                ...(ages ? [{ label: 'Ages', value: ages.replace(/^Ages /, '') }] : []),
                ...(price
                  ? [{ label: 'Price', value: `${price}${event.price && dates > 1 ? `, ${money(event.price * dates)} for all ${dates} dates` : ''}` }]
                  : []),
              ]}
            />
          </View>
          {event.series && event.seriesDates.length > 1 && (
            <View style={{ marginTop: 16 }}>
              <Text style={line}>
                {event.series.signup === 'all'
                  ? `Signing up is for all ${event.seriesDates.filter((d) => !d.canceled).length} dates, ${repeatLabel(event.series)}:`
                  : `Also ${repeatLabel(event.series)}. Each date has its own sign-ups:`}
              </Text>
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
                {event.seriesDates.map((d) =>
                  d.id === event.id || event.series!.signup === 'all' ? (
                    <Text key={d.id} style={[line, d.id === event.id && { fontWeight: '700' }, d.canceled && { textDecorationLine: 'line-through' }]}>
                      {mediumDate(d.date)}
                    </Text>
                  ) : (
                    <Text
                      key={d.id}
                      accessibilityRole="link"
                      onPress={() => goTo(d.path)}
                      style={[line, { color: t.accent }, d.canceled && { textDecorationLine: 'line-through' }]}
                    >
                      {mediumDate(d.date)}
                    </Text>
                  ),
                )}
              </View>
            </View>
          )}
          {!!event.description && (
            <View style={{ marginTop: 20, paddingTop: 16, borderTopWidth: 1, borderTopColor: t.grid }}>
              <Text style={{ color: t.text, fontSize: font.md, lineHeight: 24 }}>{event.description}</Text>
            </View>
          )}
        </Card>
      )}
      {event.youRun && !event.canceled && !event.started && (
        <Card title="Invite past players">
          <Text style={{ color: t.mutedStrong, lineHeight: 20, marginBottom: 12 }}>
            Send this event to the families of players {event.organization ? `${event.organization.name} has` : "you've"} coached
            in the last year, who aren't signed up, chosen by age and by the events they came to. Each family is invited once.
          </Text>
          <View style={{ flexDirection: 'row' }}>
            <Button
              label="Invite past players"
              kind="secondary"
              onPress={() => goTo(`/marketing?event=${event.id}${event.organization ? `&org=${event.organization.id}` : ''}`)}
            />
          </View>
        </Card>
      )}
      {event.signups && (
        <Card title={`Signed up (${event.signups.length})`}>
          {event.signups.length === 0 && <Text style={{ color: t.muted }}>No one has signed up yet.</Text>}
          <EventSignups
            event={event}
            canChange={event.youRun}
            onChanged={(message) => {
              setError(null);
              setNote(message);
              load();
            }}
            onError={setError}
          />
        </Card>
      )}
      {event.canceled ? (
        <Message kind="info" text={`${event.coachName} canceled this event.`} />
      ) : event.past ? (
        <Message kind="info" text="This event has already happened." />
      ) : event.started ? (
        <Message kind="info" text={`Sign-ups closed when this ${event.series?.signup === 'all' ? 'series' : 'event'} started.`} />
      ) : !user || !event.people ? (
        <AuthScreen onSignedIn={onSignedIn} intro="Log in or create an account to sign up." />
      ) : (
        <Card title="Who's going?">
          {event.people.length === 0 && (
            <Text style={{ color: t.muted, lineHeight: 20 }}>
              Only players can sign up. Add your children on your{' '}
              <Text accessibilityRole="link" style={{ color: t.accent }} onPress={() => goTo('/account')}>
                Account
              </Text>{' '}
              page, or add Player to your account to sign yourself up.
            </Text>
          )}
          {[...event.people]
            // Those signed up, then those who can sign up, then those who can't go.
            .sort((a, b) => rank(a) - rank(b))
            .map((p) => {
              const outOfRange = p.age !== null && !fits(p.age);
              return (
                <View
                  key={p.id}
                  style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8, paddingVertical: 10, borderTopWidth: 1, borderTopColor: t.grid }}
                >
                  <View style={{ flex: 1, minWidth: 160 }}>
                    <Text style={{ fontSize: font.md, fontWeight: '600', color: t.heading }}>
                      {p.name}
                      {p.isYou && <Text style={{ color: t.muted, fontWeight: '400' }}> (you)</Text>}
                    </Text>
                    {p.signupId !== null ? (
                      <Text style={{ color: t.success, marginTop: 2 }}>
                        Signed up
                        {!!event.price && (
                          <Text style={{ color: p.paid ? t.success : t.warning }}> · {p.paid ? 'Paid' : 'Not paid yet'}</Text>
                        )}
                      </Text>
                    ) : p.asked ? (
                      <Text style={{ color: t.muted, marginTop: 2 }}>Waiting for a parent to sign you up</Text>
                    ) : outOfRange ? (
                      <Text style={{ color: t.muted, marginTop: 2 }}>
                        Will be {p.age}, so can't go ({ages!.toLowerCase()})
                      </Text>
                    ) : null}
                  </View>
                  {p.askParent && p.signupId !== null ? (
                    <Text style={{ color: t.muted }}>Ask a parent to cancel your spot.</Text>
                  ) : p.askParent && p.asked ? (
                    <Button
                      label="Take it back"
                      kind="secondary"
                      onPress={() => run(p, () => api.takeBackSignUpAsk(event.id), 'Taken back.')}
                      busy={busy === p.id}
                    />
                  ) : p.askParent ? (
                    <Button
                      label="Ask a parent to sign me up"
                      onPress={() => run(p, () => api.askSignUp(event.id), "Asked your parents. You'll hear when they answer.")}
                      busy={busy === p.id}
                      disabled={outOfRange || event.status === 'full'}
                    />
                  ) : p.signupId !== null ? (
                    <Button label="Cancel spot" kind="secondary" onPress={() => cancel(p)} busy={busy === p.id} />
                  ) : outOfRange ? null : (
                    <Button label="Sign up" onPress={() => signUp(p)} busy={busy === p.id} disabled={event.status === 'full'} />
                  )}
                </View>
              );
            })}
          {event.status === 'full' && <Text style={{ color: t.muted, marginTop: 8 }}>This event is full.</Text>}
        </Card>
      )}
    </View>
  );
}
