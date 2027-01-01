// Where an organization's admins run it, at /org/<slug>/manage (or /orgs/<id>/manage before it has a link name):
// its photo, settings, who works for it, its locations, events, and teams. Also the list of organizations you run, at
// the top of Teams.
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, Text, View } from 'react-native';

import { SPORTS, type Sport } from '../sports';
import { font, useTheme } from '../theme';
import {
  api,
  ApiError,
  fullName,
  ORGANIZATION_ROLES,
  organizationPath,
  teamPath,
  USERNAME_RULES,
  validUsername,
  type ApiUser,
  type Apply,
  type CoachEvent,
  type CoachLocation,
  type MapPoint,
  type Organization,
  type OrganizationRole,
  type OrganizationStaff,
} from './api';
import { cancelOrDelete, EventForm, longDate } from './CoachScheduleScreen';
import { RunEventDetails } from './EventList';
import { GroupPhoto } from './ProfilePhoto';
import { showAddress } from './routes';
import { AddressField, Button, Card, Choice, confirm, Field, Message, NameLink, SportCheckboxes, sportNames, TimeZoneField } from './ui';
import { MessageFamilies } from './Outreach';

const SPORT_OPTIONS = (Object.keys(SPORTS) as Sport[]).map((key) => ({ key, label: SPORTS[key].name }));

// Its staff who can coach its events and teams.
const coachesOf = (org: Organization) => (org.staff ?? []).filter((s) => s.isCoach).map((s) => s.user);

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

type Note = { text: string; kind: 'error' | 'success' } | null;

function Settings({ org, onSaved }: { org: Organization; onSaved: (org: Organization) => void }) {
  const [name, setName] = useState(org.name);
  const [slug, setSlug] = useState(org.slug ?? '');
  const [description, setDescription] = useState(org.description);
  const [timezone, setTimezone] = useState(org.timezone);
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    // Link names follow the username rules. Before it has one, it can be left blank.
    if ((slug || org.slug) && !validUsername(slug)) {
      setNote({ text: `Link names are ${USERNAME_RULES.toLowerCase()}`, kind: 'error' });
      return;
    }
    setBusy(true);
    setNote(null);
    try {
      const saved = await api.updateOrganization(org.id, { name, description, timezone, ...(slug && { slug }) });
      onSaved(saved);
      const moved = saved.slug !== org.slug;
      setNote({
        text: moved
          ? `Saved. Its page is now ${organizationPath(saved)}${org.slug ? ', and the old address still works' : ''}.`
          : 'Saved.',
        kind: 'success',
      });
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title="Settings">
      {note && <Message text={note.text} kind={note.kind} />}
      <Field label="Name" value={name} onChangeText={setName} maxLength={120} />
      <Field
        label="Link name"
        value={slug}
        // Spaces can't be typed; capitals are kept lowercase.
        onChangeText={(text) => setSlug(text.replace(/\s/g, '').toLowerCase())}
        autoCapitalize="none"
        autoCorrect={false}
        maxLength={30}
        hint={`Its page is ${organizationPath({ id: org.id, slug: slug || null, name })}. If you change it, the old address keeps working. ${USERNAME_RULES}`}
      />
      <Field label="About the organization (optional)" value={description} onChangeText={setDescription} multiline numberOfLines={4} maxLength={5000} />
      <TimeZoneField label="Time zone of its new events and teams" value={timezone} onChange={setTimezone} />
      <View style={{ flexDirection: 'row', marginTop: 12 }}>
        <Button label="Save settings" onPress={save} busy={busy} />
      </View>
    </Card>
  );
}

function Staff({ org, user, onChanged }: { org: Organization; user: ApiUser; onChanged: (org: Organization) => void }) {
  const { t } = useTheme();
  const [identifier, setIdentifier] = useState('');
  const [role, setRole] = useState<OrganizationRole>('coach');
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const run = async (key: string, action: () => Promise<Organization>, done?: string) => {
    setBusy(key);
    setNote(null);
    try {
      onChanged(await action());
      if (done) setNote({ text: done, kind: 'success' });
      return true;
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
      return false;
    } finally {
      setBusy(null);
    }
  };

  const add = async () => {
    if (await run('add', () => api.addOrganizationStaff(org.id, identifier.trim(), role))) setIdentifier('');
  };

  const remove = async (s: OrganizationStaff) => {
    const you = s.user.id === user.id;
    const question = you ? `Leave ${org.name}? You'll no longer run it.` : `Take ${fullName(s.user)} off ${org.name}'s staff?`;
    if (!(await confirm(question, you ? 'Leave' : 'Remove'))) return;
    await run(`remove-${s.id}`, () => api.removeOrganizationStaff(s.id), you ? undefined : `${fullName(s.user)} was removed.`);
  };

  return (
    <Card title="Staff">
      <Text style={{ color: t.mutedStrong, marginBottom: 12, lineHeight: 20 }}>
        Admins run all of {org.name}: this page, its staff, and its leagues. Coaches work its events and teams.
      </Text>
      {note && <Message text={note.text} kind={note.kind} />}
      {(org.staff ?? []).map((s, i) => (
        <View key={s.id} style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8, paddingVertical: 10, borderTopWidth: i ? 1 : 0, borderTopColor: t.grid }}>
          <View style={{ flex: 1, minWidth: 200 }}>
            <NameLink person={s.user} />
            <Text style={{ color: t.mutedStrong, fontSize: font.sm, marginTop: 2 }}>{[s.email, s.phone].filter(Boolean).join(' · ')}</Text>
          </View>
          <Choice
            options={ORGANIZATION_ROLES}
            value={s.role}
            onChange={(next) => next !== s.role && run(`role-${s.id}`, () => api.changeOrganizationStaff(s.id, next))}
          />
          <Button label={s.user.id === user.id ? 'Leave' : 'Remove'} kind="secondary" onPress={() => remove(s)} busy={busy === `remove-${s.id}`} />
        </View>
      ))}
      <View style={{ marginTop: 16, paddingTop: 12, borderTopWidth: 1, borderTopColor: t.grid }}>
        <Field label="Add someone by email or username" value={identifier} onChangeText={setIdentifier} autoCapitalize="none" autoCorrect={false} />
        <Choice options={ORGANIZATION_ROLES} value={role} onChange={setRole} />
        <View style={{ flexDirection: 'row' }}>
          <Button label="Add" onPress={add} busy={busy === 'add'} disabled={!identifier.trim()} />
        </View>
      </View>
    </Card>
  );
}

function Locations({ org, locations, onChanged }: { org: Organization; locations: CoachLocation[]; onChanged: () => void }) {
  const { t } = useTheme();
  // The location being changed, or 'new' while one is added.
  const [editing, setEditing] = useState<number | 'new' | null>(null);
  const [name, setName] = useState('');
  const [address, setAddress] = useState('');
  // Where the address is, when it was picked from Google Maps' suggestions.
  const [point, setPoint] = useState<MapPoint | null>(null);
  const [sports, setSports] = useState<Sport[]>(['basketball']);
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState(false);

  const open = (place: CoachLocation | 'new') => {
    setEditing(place === 'new' ? 'new' : place.id);
    setName(place === 'new' ? '' : place.name);
    setAddress(place === 'new' ? '' : place.address);
    setPoint(null);
    setSports(place === 'new' ? ['basketball'] : place.sports);
    setNote(null);
  };

  const save = async () => {
    setBusy(true);
    setNote(null);
    try {
      if (editing === 'new') await api.addOrganizationLocation(org.id, name, address, sports, point);
      else await api.editOrganizationLocation(editing!, name, address, sports, point);
      setEditing(null);
      onChanged();
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(false);
    }
  };

  const remove = async (place: CoachLocation) => {
    if (!(await confirm(`Remove ${place.name}? Events there keep it.`, 'Remove'))) return;
    try {
      await api.removeOrganizationLocation(place.id);
      onChanged();
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    }
  };

  const form = (
    <View style={{ marginTop: 12 }}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
        <Field label="Place" value={name} onChangeText={setName} maxLength={100} placeholder="Westside Gym" />
        <AddressField
          label="Address"
          value={address}
          onChangeText={setAddress}
          onName={(found) => !name.trim() && setName(found)}
          onPoint={setPoint}
          organizationId={org.id}
          placeholder="123 Main St"
        />
      </View>
      {SPORT_OPTIONS.length > 1 && (
        <>
          <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 4 }}>Sports here</Text>
          <SportCheckboxes value={sports} onChange={setSports} />
        </>
      )}
      <View style={{ flexDirection: 'row', gap: 8 }}>
        <Button label={editing === 'new' ? 'Add location' : 'Save location'} onPress={save} busy={busy} disabled={!name.trim()} />
        <Button label="Cancel" kind="secondary" onPress={() => setEditing(null)} />
      </View>
    </View>
  );

  return (
    <Card title="Locations">
      <Text style={{ color: t.mutedStrong, marginBottom: 12, lineHeight: 20 }}>Where {org.name}'s events are, like its gym.</Text>
      {note && <Message text={note.text} kind={note.kind} />}
      {locations.map((place, i) =>
        editing === place.id ? (
          <View key={place.id}>{form}</View>
        ) : (
          <View key={place.id} style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8, paddingVertical: 10, borderTopWidth: i ? 1 : 0, borderTopColor: t.grid }}>
            <View style={{ flex: 1, minWidth: 200 }}>
              <Text style={{ color: t.heading, fontWeight: '600' }}>{place.name}</Text>
              <Text style={{ color: t.mutedStrong, fontSize: font.sm }}>{[place.address, sportNames(place.sports)].filter(Boolean).join(' · ')}</Text>
            </View>
            <Button label="Edit" kind="secondary" onPress={() => open(place)} />
            <Button label="Remove" kind="secondary" onPress={() => remove(place)} />
          </View>
        ),
      )}
      {editing === 'new' ? (
        form
      ) : (
        <View style={{ flexDirection: 'row', marginTop: 12 }}>
          <Button label="Add a location" onPress={() => open('new')} />
        </View>
      )}
    </Card>
  );
}

function Events({ org, locations, goTo }: { org: Organization; locations: CoachLocation[]; goTo: (path: string) => void }) {
  const { t } = useTheme();
  const [when, setWhen] = useState<'future' | 'past' | 'canceled'>('future');
  const [events, setEvents] = useState<CoachEvent[] | null>(null);
  const [editing, setEditing] = useState<number | 'new' | null>(null);
  const [note, setNote] = useState<Note>(null);
  const coaches = coachesOf(org);

  const load = useCallback(() => {
    api.organizationEvents(org.id, when === 'future' ? undefined : when).then(setEvents, (e) => setNote({ text: errorText(e), kind: 'error' }));
  }, [org.id, when]);
  useEffect(load, [load]);

  const saved = (message: string) => {
    if (editing === 'new') setWhen('future');
    setEditing(null);
    setNote({ text: message, kind: 'success' });
    load();
  };
  const failed = (text: string) => setNote({ text, kind: 'error' });

  const end = async (event: CoachEvent, apply: Apply) => {
    try {
      const how = await cancelOrDelete(event, apply);
      if (how) saved(how === 'deleted' ? 'Event deleted.' : 'Event canceled. Everyone signed up was told.');
    } catch (e) {
      failed(errorText(e));
    }
  };

  const restore = async (event: CoachEvent) => {
    if (!(await confirm(`Put ${event.title} on ${longDate(event.date)} back on? Everyone signed up is told.`, 'Put it back on'))) return;
    try {
      await api.restoreEvent(event.id);
      saved('Event back on. Everyone signed up was told.');
    } catch (e) {
      failed(errorText(e));
    }
  };

  const form = (event?: CoachEvent) => (
    <EventForm
      event={event}
      locations={locations}
      sports={[...new Set(locations.flatMap((l) => l.sports))]}
      coachZone={event?.timezone ?? org.timezone}
      organization={{ id: org.id, coaches }}
      onSaved={saved}
      onCancel={() => setEditing(null)}
      onEnded={(how) => saved(how === 'deleted' ? 'Event deleted.' : 'Event canceled. Everyone signed up was told.')}
    />
  );

  return (
    <Card title="Events">
      <Text style={{ color: t.mutedStrong, marginBottom: 12, lineHeight: 20 }}>
        Camps, clinics, and other events people sign up for. Each is run by one of {org.name}'s coaches, and is on the
        calendars of every coach working it.
      </Text>
      {note && <Message text={note.text} kind={note.kind} />}
      <Choice
        options={[
          { key: 'future', label: 'Upcoming' },
          { key: 'past', label: 'Past' },
          { key: 'canceled', label: 'Canceled' },
        ]}
        value={when}
        onChange={(next) => {
          setWhen(next);
          setEvents(null);
        }}
      />
      {editing === 'new' ? (
        form()
      ) : (
        <View style={{ flexDirection: 'row', marginBottom: 8 }}>
          <Button label="Add an event" onPress={() => setEditing('new')} />
        </View>
      )}
      {!events ? (
        <ActivityIndicator style={{ marginVertical: 16 }} />
      ) : events.length === 0 ? (
        <Text style={{ color: t.muted, marginTop: 8 }}>{when === 'future' ? 'No upcoming events.' : when === 'past' ? 'No past events.' : 'No canceled events.'}</Text>
      ) : (
        events.map((e) =>
          editing === e.id ? (
            <View key={e.id}>{form(e)}</View>
          ) : (
            <RunEventDetails
              key={e.id}
              event={e}
              coachZone={org.timezone}
              onEdit={() => {
                setEditing(e.id);
                setNote(null);
              }}
              onEnd={(apply) => end(e, apply)}
              onRestore={() => restore(e)}
              onChanged={saved}
              onError={failed}
              goTo={goTo}
            />
          ),
        )
      )}
    </Card>
  );
}

function Teams({ org, onChanged, goTo }: { org: Organization; onChanged: (org: Organization) => void; goTo: (path: string) => void }) {
  const { t } = useTheme();
  const coaches = coachesOf(org);
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState('');
  const [sport, setSport] = useState<Sport>('basketball');
  const [headCoachId, setHeadCoachId] = useState<number | null>(coaches.length === 1 ? coaches[0].id : null);
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState(false);

  const add = async () => {
    if (headCoachId === null) {
      setNote({ text: 'Choose the head coach.', kind: 'error' });
      return;
    }
    setBusy(true);
    setNote(null);
    try {
      onChanged(await api.addOrganizationTeam(org.id, name, sport, headCoachId));
      setAdding(false);
      setNote({ text: `${name.trim()} made. Its head coach was told.`, kind: 'success' });
      setName('');
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title="Teams">
      <Text style={{ color: t.mutedStrong, marginBottom: 12, lineHeight: 20 }}>
        Teams that play for {org.name} outside a league, like travel teams. Each head coach runs their team, and you can too.
      </Text>
      {note && <Message text={note.text} kind={note.kind} />}
      {org.teams.map((team, i) => (
        <Pressable
          key={team.id}
          onPress={() => goTo(teamPath(team.id))}
          accessibilityRole="link"
          style={{ paddingVertical: 10, borderTopWidth: i ? 1 : 0, borderTopColor: t.grid }}
        >
          <Text style={{ color: t.accent, fontWeight: '600', fontSize: font.md }}>{team.name}</Text>
          <Text style={{ color: t.mutedStrong, fontSize: font.sm }}>{[SPORTS[team.sport].name, team.archived && 'Archived'].filter(Boolean).join(' · ')}</Text>
        </Pressable>
      ))}
      {adding ? (
        <View style={{ marginTop: 12 }}>
          <Field label="Team name" value={name} onChangeText={setName} maxLength={60} placeholder="Westside 14U" />
          {SPORT_OPTIONS.length > 1 && <Choice options={SPORT_OPTIONS} value={sport} onChange={setSport} />}
          <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 6 }}>Head coach</Text>
          {coaches.length ? (
            <Choice options={coaches.map((c) => ({ key: String(c.id), label: fullName(c) }))} value={String(headCoachId)} onChange={(id) => setHeadCoachId(Number(id))} />
          ) : (
            <Text style={{ color: t.muted, marginBottom: 12 }}>Add a coach to the staff first.</Text>
          )}
          <View style={{ flexDirection: 'row', gap: 8 }}>
            <Button label="Make the team" onPress={add} busy={busy} disabled={!name.trim() || !coaches.length} />
            <Button label="Cancel" kind="secondary" onPress={() => setAdding(false)} />
          </View>
        </View>
      ) : (
        <View style={{ flexDirection: 'row', marginTop: 12 }}>
          <Button label="Make a team" onPress={() => setAdding(true)} />
        </View>
      )}
    </Card>
  );
}

export function OrganizationManageScreen({ orgKey, user, goTo }: { orgKey: number | string; user: ApiUser; goTo: (path: string) => void }) {
  const { t } = useTheme();
  const [org, setOrg] = useState<Organization | null>(null);
  const [locations, setLocations] = useState<CoachLocation[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.organization(orgKey).then(setOrg, (e) => setError(errorText(e)));
  }, [orgKey, user.id]);

  const loadLocations = useCallback(() => {
    if (org?.youRun) api.organizationLocations(org.id).then(setLocations, (e) => setError(errorText(e)));
  }, [org?.id, org?.youRun]);
  useEffect(loadLocations, [loadLocations]);

  useEffect(() => {
    if (!org) return;
    if (typeof document !== 'undefined') document.title = `Manage ${org.name}`;
    // Opened by its id or an old link name, or just renamed: show its current address instead.
    showAddress(`${organizationPath(org)}/manage`);
  }, [org]);

  if (!org || !org.youRun) {
    return (
      <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center' }}>
        <Card title="Manage organization">
          {error ? <Message text={error} /> : org ? <Message text="Only the organization's admins can manage it." /> : <ActivityIndicator />}
        </Card>
      </View>
    );
  }

  return (
    <View style={{ maxWidth: 860, width: '100%', alignSelf: 'center', gap: 16 }}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
        <Text style={{ fontSize: font.xxl, fontWeight: '800', color: t.heading }}>{org.name}</Text>
        <Button label="See its page" kind="secondary" onPress={() => goTo(organizationPath(org))} />
      </View>
      <Card title="Photo">
        <Text style={{ color: t.mutedStrong, marginBottom: 12 }}>Shown at the top of its page.</Text>
        <GroupPhoto
          photo={org.photo}
          name={org.name}
          canChange
          upload={(photo) => api.setOrganizationPhoto(org.id, photo)}
          remove={() => api.removeOrganizationPhoto(org.id)}
        />
      </Card>
      <Settings org={org} onSaved={setOrg} />
      <Staff org={org} user={user} onChanged={setOrg} />
      <Locations org={org} locations={locations} onChanged={loadLocations} />
      <Events org={org} locations={locations} goTo={goTo} />
      <Teams org={org} onChanged={setOrg} goTo={goTo} />
      <MessageFamilies organization={org} />
    </View>
  );
}

// The organizations you're an admin of, at the top of the Teams section. Shows nothing if you don't run any.
export function OrganizationsYouRun({ user, goTo }: { user: ApiUser; goTo: (path: string) => void }) {
  const { t } = useTheme();
  // Loaded again, so one renamed on its manage page shows its new name.
  const [orgs, setOrgs] = useState(user.organizationsRun ?? []);
  useEffect(() => {
    api.me().then((me) => setOrgs(me.organizationsRun ?? []), () => {});
  }, []);

  if (!orgs.length) return null;
  return (
    <Card title="Organizations you run">
      {orgs.map((o, i) => (
        <View key={o.id} style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8, paddingVertical: 10, borderTopWidth: i ? 1 : 0, borderTopColor: t.grid }}>
          <Text style={{ flex: 1, minWidth: 180, color: t.heading, fontSize: font.md, fontWeight: '600' }}>{o.name}</Text>
          <Button label="Manage" onPress={() => goTo(`${organizationPath(o)}/manage`)} />
          <Button label="Its page" kind="secondary" onPress={() => goTo(organizationPath(o))} />
        </View>
      ))}
    </Card>
  );
}
