// /league/<slug>/manage: where a league's admins change its settings and set up seasons and their divisions.
import { useEffect, useState } from 'react';
import { ActivityIndicator, Text, View } from 'react-native';

import { SPORTS } from '../sports';
import { font, radius, useTheme } from '../theme';
import {
  api,
  ApiError,
  costLabel,
  DIVISION_METHODS,
  divisionRange,
  fullName,
  gradeLabel,
  LEAGUE_GENDERS,
  parsePrice,
  priceText,
  leaguePath,
  MEMBERS_SEE,
  mediumDate,
  placementValue,
  showCurrentLeagueAddress,
  showDate,
  TEAM_MODES,
  toIsoDate,
  typeDate,
  USERNAME_RULES,
  validUsername,
  type Division,
  type DivisionFields,
  type DivisionMethod,
  type League,
  type Registration,
  type Season,
  type SeasonFields,
} from './api';
import { parseTime, timeLabel } from './CoachScheduleScreen';
import { registrationLabel, seasonDates } from './LeagueScreen';
import { zoneName } from './timezones';
import { PlacementBoard } from './PlacementBoard';
import { TeamApplications } from './TeamApplications';
import { GroupPhoto } from './ProfilePhoto';
import { Button, Card, Checkbox, Choice, confirm, Dropdown, EventZoneField, Field, Message, PriceField } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

type Note = { text: string; kind: 'error' | 'success' } | null;

const label = { fontWeight: '600' as const, marginBottom: 4 };

function Settings({ league, onSaved }: { league: League; onSaved: (league: League) => void }) {
  const { t } = useTheme();
  const [name, setName] = useState(league.name);
  const [slug, setSlug] = useState(league.slug);
  const [description, setDescription] = useState(league.description);
  const [teamMode, setTeamMode] = useState(league.teamMode);
  const [gender, setGender] = useState(league.gender);
  const [showScores, setShowScores] = useState(league.showScores);
  const [showStandings, setShowStandings] = useState(league.showStandings);
  const [membersSee, setMembersSee] = useState(league.membersSee);
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    // Link names follow the username rules.
    if (!validUsername(slug)) {
      setNote({ text: `Link names are ${USERNAME_RULES.toLowerCase()}`, kind: 'error' });
      return;
    }
    setBusy(true);
    setNote(null);
    try {
      const saved = await api.updateLeague(league.slug, { name, slug, description, teamMode, gender, showScores, showStandings, membersSee });
      onSaved(saved);
      setNote({
        text: saved.slug !== league.slug ? `Saved. The league's page is now ${leaguePath(saved.slug)}, and the old address still works.` : 'Saved.',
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
      <Text style={{ color: t.mutedStrong, marginBottom: 12 }}>Sport: {SPORTS[league.sport].name}. EveryGameHQ sets a league's sport.</Text>
      <Field label="Name" value={name} onChangeText={setName} maxLength={120} />
      <Field
        label="Link name"
        value={slug}
        // Spaces can't be typed; capitals are kept lowercase.
        onChangeText={(text) => setSlug(text.replace(/\s/g, '').toLowerCase())}
        autoCapitalize="none"
        autoCorrect={false}
        maxLength={30}
        hint={`The league's page is ${leaguePath(slug || '…')}. If you change it, the old address keeps working. ${USERNAME_RULES}`}
      />
      <Field label="About the league (optional)" value={description} onChangeText={setDescription} multiline numberOfLines={4} maxLength={5000} />
      <Text style={[label, { color: t.mutedStrong }]}>Teams</Text>
      <Choice options={TEAM_MODES} value={teamMode} onChange={setTeamMode} />
      <Text style={[label, { color: t.mutedStrong }]}>What people in the league see</Text>
      <Dropdown options={MEMBERS_SEE} value={membersSee} onChange={setMembersSee} label="What people in the league see" />
      <Text style={{ color: t.muted, fontSize: font.sm, marginTop: -8, marginBottom: 12, lineHeight: 18 }}>
        People in the league are families who signed up, and its teams' players, families, and coaches. Anyone else
        sees only the divisions; admins see everything.
      </Text>
      <Text style={[label, { color: t.mutedStrong }]}>Who can play</Text>
      <Choice options={LEAGUE_GENDERS} value={gender} onChange={setGender} />
      <Checkbox checked={showScores} label="Show game scores" detail="Each division can decide otherwise." onPress={() => setShowScores((v) => !v)} />
      <Checkbox checked={showStandings} label="Show standings" detail="Each division can decide otherwise." onPress={() => setShowStandings((v) => !v)} />
      <View style={{ flexDirection: 'row', marginTop: 12 }}>
        <Button label="Save settings" onPress={save} busy={busy} />
      </View>
    </Card>
  );
}

// A date typed as MM/DD/YYYY, as YYYY-MM-DD, or null when left blank. Undefined when it isn't a date.
function typedDate(text: string): string | null | undefined {
  if (!text.trim()) return null;
  return toIsoDate(text) ?? undefined;
}

function SeasonForm({
  league,
  season,
  onSaved,
  onCancel,
}: {
  league: League;
  season?: Season;
  onSaved: () => void;
  onCancel: () => void;
}) {
  const { t } = useTheme();
  const shown = (iso: string | null | undefined) => (iso ? showDate(iso) : '');
  const [name, setName] = useState(season?.name ?? '');
  const [start, setStart] = useState(shown(season?.startDate));
  const [end, setEnd] = useState(shown(season?.endDate));
  const [opens, setOpens] = useState(shown(season?.registrationOpens));
  const [opensAt, setOpensAt] = useState(season?.registrationOpensAt == null ? '' : timeLabel(season.registrationOpensAt));
  // A new season plays where the latest one did, or for the first, where the organization is.
  const usualZone = season?.timezone ?? league.seasons[0]?.timezone ?? league.timezone;
  const [zone, setZone] = useState(usualZone);
  const [closes, setCloses] = useState(shown(season?.registrationCloses));
  const [cutoff, setCutoff] = useState(shown(season?.ageCutoff));
  const [fee, setFee] = useState(priceText(season?.registrationFee ?? null));
  // At $0, "Free" unless they chose to show nothing.
  const [showFree, setShowFree] = useState(season?.registrationFee === 0 ? season.showFree : true);
  // A new season divides players like the latest one, until changed.
  const [method, setMethod] = useState<DivisionMethod>(season?.divisionMethod ?? league.seasons[0]?.divisionMethod ?? 'age');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const byAge = method === 'age';
  // Division ranges are in the method's terms, so it's fixed once the season has any.
  const fixed = !!season?.divisions.length;

  const save = async () => {
    const dates = [start, end, opens, closes, byAge ? cutoff : ''].map(typedDate);
    if (dates.includes(undefined)) {
      setError('Enter dates as MM/DD/YYYY.');
      return;
    }
    const [startDate, endDate, registrationOpens, registrationCloses, ageCutoff] = dates as (string | null)[];
    if (!startDate || !endDate) {
      setError('Enter the dates the season starts and ends.');
      return;
    }
    const registrationOpensAt = opensAt.trim() ? parseTime(opensAt) : null;
    if (opensAt.trim() && registrationOpensAt === null) {
      setError('Enter the time sign-ups open, like 9:00 AM.');
      return;
    }
    if (registrationOpensAt !== null && !registrationOpens) {
      setError('Enter the date sign-ups open, to open them at a time.');
      return;
    }
    const registrationFee = parsePrice(fee);
    if (Number.isNaN(registrationFee)) {
      setError('Enter the registration fee in dollars, like 120 or 120.50, up to $100,000.');
      return;
    }
    const fields: SeasonFields = {
      name,
      startDate,
      endDate,
      timezone: zone,
      registrationOpens,
      registrationOpensAt,
      registrationCloses,
      divisionMethod: method,
      ageCutoff,
      registrationFee,
      showFree: registrationFee === 0 && showFree,
    };
    setBusy(true);
    setError(null);
    try {
      await (season ? api.editSeason(season.id, fields) : api.addSeason(league.slug, fields));
      onSaved();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const dateField = (text: string, value: string, set: (v: string) => void, hint?: string) => (
    <Field label={text} value={value} onChangeText={(v) => set(typeDate(v))} placeholder="MM/DD/YYYY" inputMode="numeric" hint={hint} />
  );

  return (
    <View style={{ marginTop: 12 }}>
      <Message text={error} />
      <Field label="Season name" value={name} onChangeText={setName} maxLength={60} placeholder="Winter 2027" />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
        {dateField('Starts', start, setStart)}
        {dateField('Ends', end, setEnd)}
      </View>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
        <View style={{ width: '100%' }}>
          <EventZoneField value={zone} usual={usualZone} onChange={setZone} />
        </View>
        {dateField('Sign-ups open (optional)', opens, setOpens, 'Leave blank to open them now.')}
        <Field
          label="At (optional)"
          value={opensAt}
          onChangeText={setOpensAt}
          placeholder="9:00 AM"
          hint={`${zoneName(zone)}. Leave blank to open them at the start of the day.`}
        />
        {dateField('Sign-ups close (optional)', closes, setCloses, 'Leave blank to keep them open.')}
      </View>
      <PriceField
        label="Registration fee (optional)"
        hint="In dollars, for each player. Shown on the league page."
        value={fee}
        onChange={setFee}
        showFree={showFree}
        onShowFree={setShowFree}
        where="the league page"
      />
      <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 4 }}>Divide players by</Text>
      {fixed ? (
        <Text style={{ color: t.text, marginBottom: 12, lineHeight: 20 }}>
          {DIVISION_METHODS.find((m) => m.key === method)!.label}. This season's divisions are set up this way, so remove
          them to divide players another way.
        </Text>
      ) : (
        <Choice options={DIVISION_METHODS} value={method} onChange={setMethod} />
      )}
      {byAge && dateField('Age cutoff date', cutoff, setCutoff, "Players' ages are counted on this date.")}
      <View style={{ flexDirection: 'row', gap: 8 }}>
        <Button label="Save season" onPress={save} busy={busy} />
        <Button label="Cancel" kind="secondary" onPress={onCancel} />
      </View>
    </View>
  );
}

// What the low and high of a division's range are called, for each way of dividing players.
const RANGE_LABELS: Record<DivisionMethod, [string, string, string?]> = {
  age: ['Youngest age', 'Oldest age'],
  birth_year: ['Earliest birth year', 'Latest birth year'],
  grade: ['Lowest grade', 'Highest grade', 'K for kindergarten.'],
};

type Shown = 'league' | 'show' | 'hide';
const shownFrom = (setting: boolean | null): Shown => (setting === null ? 'league' : setting ? 'show' : 'hide');
const shownTo = (shown: Shown) => (shown === 'league' ? null : shown === 'show');

function DivisionForm({
  league,
  season,
  division,
  onSaved,
  onCancel,
}: {
  league: League;
  season: Season;
  division?: Division;
  onSaved: () => void;
  onCancel: () => void;
}) {
  const { t } = useTheme();
  const method = season.divisionMethod;
  const shown = (n: number | null | undefined) => (n === null || n === undefined ? '' : method === 'grade' ? gradeLabel(n) : String(n));
  const [name, setName] = useState(division?.name ?? '');
  const [low, setLow] = useState(shown(division?.low));
  const [high, setHigh] = useState(shown(division?.high));
  const [spots, setSpots] = useState(division?.spots ? String(division.spots) : '');
  const [scores, setScores] = useState(shownFrom(division?.scoresSetting ?? null));
  const [standings, setStandings] = useState(shownFrom(division?.standingsSetting ?? null));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [lowLabel, highLabel, hint] = RANGE_LABELS[method];

  // A number, null when blank, or undefined when it isn't one. Grades also take K.
  const parse = (text: string): number | null | undefined => {
    const value = text.trim();
    if (!value) return null;
    if (method === 'grade' && value.toLowerCase() === 'k') return 0;
    return /^\d+$/.test(value) ? Number(value) : undefined;
  };

  const save = async () => {
    const [lowValue, highValue] = [parse(low), parse(high)];
    if (lowValue === undefined || highValue === undefined) {
      setError(method === 'grade' ? 'Enter grades as numbers, or K for kindergarten.' : 'Enter whole numbers.');
      return;
    }
    const spotsValue = spots.trim() ? Number(spots) : null;
    if (spotsValue !== null && !/^\d+$/.test(spots.trim())) {
      setError('Enter the number of spots as a whole number, or leave it blank for no limit.');
      return;
    }
    const fields: DivisionFields = {
      name,
      low: lowValue,
      high: highValue,
      spots: spotsValue,
      showScores: shownTo(scores),
      showStandings: shownTo(standings),
    };
    setBusy(true);
    setError(null);
    try {
      await (division ? api.editDivision(division.id, fields) : api.addDivision(season.id, fields));
      onSaved();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const shownOptions = (leagueShows: boolean) => [
    { key: 'league' as const, label: `League setting (${leagueShows ? 'shown' : 'hidden'})` },
    { key: 'show' as const, label: 'Show' },
    { key: 'hide' as const, label: 'Hide' },
  ];

  return (
    <View style={{ marginTop: 8, marginBottom: 8 }}>
      <Message text={error} />
      <Field label="Division name" value={name} onChangeText={setName} maxLength={60} placeholder="U12" />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
        <Field label={`${lowLabel} (optional)`} value={low} onChangeText={setLow} inputMode={method === 'grade' ? 'text' : 'numeric'} hint={hint} />
        <Field label={`${highLabel} (optional)`} value={high} onChangeText={setHigh} inputMode={method === 'grade' ? 'text' : 'numeric'} hint={hint} />
      </View>
      <Field
        label={league.teamMode === 'applications' ? 'Team spots (optional)' : 'Player spots (optional)'}
        value={spots}
        onChangeText={setSpots}
        inputMode="numeric"
        hint="How many can join. Leave blank for no limit."
      />
      <Text style={[label, { color: t.mutedStrong }]}>Game scores</Text>
      <Choice options={shownOptions(league.showScores)} value={scores} onChange={setScores} />
      <Text style={[label, { color: t.mutedStrong }]}>Standings</Text>
      <Choice options={shownOptions(league.showStandings)} value={standings} onChange={setStandings} />
      <View style={{ flexDirection: 'row', gap: 8 }}>
        <Button label="Save division" onPress={save} busy={busy} />
        <Button label="Cancel" kind="secondary" onPress={onCancel} />
      </View>
    </View>
  );
}

// What a sign-up was placed by, like "Age 11 on Aug 31, 2026", "Born 2015", or "Grade K".
function placedBy(league: League, season: Season, r: Pick<Registration, 'birthDate' | 'grade'>) {
  const value = placementValue(season.divisionMethod, season, r.birthDate ?? null, r.grade ?? null);
  if (value === null) return null;
  if (season.divisionMethod === 'age') return `Age ${value} on ${mediumDate(season.ageCutoff!)}`;
  if (season.divisionMethod === 'birth_year') return `Born ${value}`;
  return `Grade ${gradeLabel(value)}`;
}

// Everyone signed up for a season, by division, with each division's waitlist in order. Admins let people in from
// the waitlist, move them to another division, or withdraw them, and the family is told each time. With a
// registration fee, admins also mark who has paid.
function SeasonSignUps({ league, season, onChanged }: { league: League; season: Season; onChanged: () => void }) {
  const { t } = useTheme();
  const [open, setOpen] = useState(false);
  const [list, setList] = useState<Registration[] | null>(null);
  const [moving, setMoving] = useState<number | null>(null);
  const [note, setNote] = useState<Note>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = () => api.registrations(season.id).then(setList, (e) => setNote({ text: errorText(e), kind: 'error' }));
  useEffect(() => {
    if (open) load();
  }, [open, season]);

  const run = async (key: string, action: () => Promise<unknown>, done: string) => {
    setBusy(key);
    setNote(null);
    try {
      await action();
      setMoving(null);
      setNote({ text: done, kind: 'success' });
      onChanged();
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    } finally {
      setBusy(null);
    }
  };

  const withdraw = async (r: Registration) => {
    const name = r.player.firstName || 'this player';
    if (!(await confirm(`Withdraw ${name} from ${season.name}? Their family will be told.`, 'Withdraw'))) return;
    run(`withdraw-${r.id}`, () => api.withdrawRegistration(r.id), `${name} withdrawn.`);
  };

  if (!open) {
    return (
      <View style={{ flexDirection: 'row', marginTop: 12 }}>
        <Button label="See sign-ups" kind="secondary" onPress={() => setOpen(true)} />
      </View>
    );
  }

  const person = (r: Registration) => {
    const name = r.player.firstName || 'This player';
    const details = [placedBy(league, season, r), r.gender === 'male' ? 'Male' : r.gender === 'female' ? 'Female' : null].filter(Boolean);
    const by = r.registeredBy;
    return (
      <View key={r.id} style={{ paddingVertical: 10, borderTopWidth: 1, borderTopColor: t.grid, gap: 4 }}>
        <Text style={{ color: t.heading, fontWeight: '700', fontSize: font.md }}>
          {fullName(r.player)}
          {r.status === 'waitlisted' && <Text style={{ color: t.warning }}> · #{r.waitlistPosition} on the waitlist</Text>}
          {!!season.registrationFee && (
            <Text style={{ color: r.paid ? t.success : t.warning, fontWeight: '600' }}> · {r.paid ? 'Paid' : 'Not paid'}</Text>
          )}
        </Text>
        {details.length > 0 && <Text style={{ color: t.mutedStrong }}>{details.join(' · ')}</Text>}
        {by && (
          <Text style={{ color: t.muted, fontSize: font.sm }}>
            Signed up by {by.name}
            {[by.email, by.phone].filter(Boolean).map((c) => ` · ${c}`).join('')}
          </Text>
        )}
        {!!r.notes && (
          <View style={{ backgroundColor: t.warningBg, borderRadius: radius.md, padding: 8, marginTop: 2 }}>
            <Text style={{ color: t.warningInk }}>
              <Text style={{ fontWeight: '700' }}>Requests: </Text>
              {r.notes}
            </Text>
          </View>
        )}
        {moving === r.id ? (
          <View style={{ marginTop: 4 }}>
            <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 4 }}>Move {name} to</Text>
            <Choice
              options={season.divisions.filter((d) => d.id !== r.divisionId).map((d) => ({ key: String(d.id), label: d.name }))}
              value=""
              onChange={(id) =>
                run(`move-${r.id}`, () => api.updateRegistration(r.id, { divisionId: Number(id) }), `${name} moved to ${season.divisions.find((d) => String(d.id) === id)?.name}.`)
              }
            />
            <View style={{ flexDirection: 'row' }}>
              <Button label="Cancel" kind="secondary" onPress={() => setMoving(null)} />
            </View>
          </View>
        ) : (
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 4 }}>
            {r.status === 'waitlisted' && (
              <Button label="Let in" onPress={() => run(`let-in-${r.id}`, () => api.updateRegistration(r.id, { status: 'registered' }), `${name} is in.`)} busy={busy === `let-in-${r.id}`} />
            )}
            {!!season.registrationFee && (
              <Button
                label={r.paid ? 'Mark not paid' : 'Mark paid'}
                kind="secondary"
                onPress={() =>
                  run(`paid-${r.id}`, () => api.updateRegistration(r.id, { paid: !r.paid }), r.paid ? `${name} is marked not paid.` : `${name} is marked paid.`)
                }
                busy={busy === `paid-${r.id}`}
              />
            )}
            {season.divisions.length > 1 && <Button label="Move" kind="secondary" onPress={() => setMoving(r.id)} />}
            <Button label="Withdraw" kind="secondary" onPress={() => withdraw(r)} busy={busy === `withdraw-${r.id}`} />
          </View>
        )}
      </View>
    );
  };

  return (
    <View style={{ marginTop: 16 }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
        <Text style={{ fontWeight: '700', color: t.heading }}>Sign-ups</Text>
        <Button label="Hide sign-ups" kind="secondary" onPress={() => setOpen(false)} />
      </View>
      {note && <Message text={note.text} kind={note.kind} />}
      {!list ? (
        <ActivityIndicator />
      ) : list.length === 0 ? (
        <Text style={{ color: t.muted, marginTop: 8 }}>Nobody has signed up yet.</Text>
      ) : (
        season.divisions.map((d) => {
          const registered = list.filter((r) => r.divisionId === d.id && r.status === 'registered');
          const waiting = list
            .filter((r) => r.divisionId === d.id && r.status === 'waitlisted')
            .sort((a, b) => a.waitlistPosition! - b.waitlistPosition!);
          return (
            <View key={d.id} style={{ marginTop: 12 }}>
              <Text style={{ color: t.heading, fontWeight: '700', fontSize: font.md }}>
                {d.name}{' '}
                <Text style={{ color: t.mutedStrong, fontWeight: '400', fontSize: font.sm }}>
                  {registered.length}
                  {d.spots !== null ? ` of ${d.spots}` : ''} signed up{waiting.length ? `, ${waiting.length} on the waitlist` : ''}
                </Text>
              </Text>
              {registered.map(person)}
              {waiting.length > 0 && <Text style={{ color: t.warning, fontWeight: '700', marginTop: 8 }}>Waitlist</Text>}
              {waiting.map(person)}
            </View>
          );
        })
      )}
    </View>
  );
}

// What's being edited: a season ('new' to add one), or a division in a season ('new' to add one).
type Editing = { season: number | 'new' } | { division: number | 'new'; seasonId: number } | null;

function Seasons({ league, onChanged }: { league: League; onChanged: () => void }) {
  const { t } = useTheme();
  const [editing, setEditing] = useState<Editing>(null);
  // The division whose teams are open.
  const [teamsOf, setTeamsOf] = useState<number | null>(null);
  const [note, setNote] = useState<Note>(null);

  const saved = (text: string) => {
    setEditing(null);
    setNote({ text, kind: 'success' });
    onChanged();
  };

  const removeSeason = async (season: Season) => {
    if (!(await confirm(`Remove ${season.name} and its divisions?`, 'Remove'))) return;
    try {
      await api.removeSeason(season.id);
      saved(`${season.name} removed.`);
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    }
  };

  const removeDivision = async (division: Division) => {
    if (!(await confirm(`Remove the ${division.name} division?`, 'Remove'))) return;
    try {
      await api.removeDivision(division.id);
      saved(`${division.name} removed.`);
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
    }
  };

  const isEditing = (key: Editing) => JSON.stringify(editing) === JSON.stringify(key);
  const shownLabel = (d: Division) =>
    [d.showScores ? 'Scores shown' : 'Scores hidden', d.showStandings ? 'standings shown' : 'standings hidden'].join(', ');
  const row = { flexDirection: 'row' as const, flexWrap: 'wrap' as const, alignItems: 'center' as const, gap: 8, paddingVertical: 8, borderTopWidth: 1, borderTopColor: t.grid };

  return (
    <Card title="Seasons">
      {note && <Message text={note.text} kind={note.kind} />}
      {isEditing({ season: 'new' }) ? (
        <SeasonForm league={league} onSaved={() => saved('Season added.')} onCancel={() => setEditing(null)} />
      ) : (
        <View style={{ flexDirection: 'row', marginBottom: 8 }}>
          <Button label="Add a season" onPress={() => setEditing({ season: 'new' })} />
        </View>
      )}
      {league.seasons.length === 0 && <Text style={{ color: t.muted, marginTop: 8 }}>No seasons yet.</Text>}
      {league.seasons.map((season) => (
        <View key={season.id} style={{ marginTop: 16, paddingTop: 12, borderTopWidth: 1, borderTopColor: t.border }}>
          {isEditing({ season: season.id }) ? (
            <SeasonForm league={league} season={season} onSaved={() => saved('Season saved.')} onCancel={() => setEditing(null)} />
          ) : (
            <>
              <Text style={{ fontSize: font.lg, fontWeight: '700', color: t.heading }}>{season.name}</Text>
              <Text style={{ color: t.text, marginTop: 2 }}>{seasonDates(season)}</Text>
              <Text style={{ color: t.mutedStrong, marginTop: 2 }}>
                {registrationLabel(season)}
                {season.ageCutoff ? ` · Ages counted on ${mediumDate(season.ageCutoff)}` : ''}
                {costLabel(season.registrationFee, season.showFree) ? ` · Registration fee: ${costLabel(season.registrationFee, season.showFree)}` : ''}
              </Text>
              <View style={{ flexDirection: 'row', gap: 8, marginTop: 8 }}>
                <Button label="Edit season" kind="secondary" onPress={() => setEditing({ season: season.id })} />
                <Button label="Remove" kind="secondary" onPress={() => removeSeason(season)} />
              </View>
            </>
          )}

          <Text style={{ fontWeight: '700', color: t.heading, marginTop: 16, marginBottom: 4 }}>Divisions</Text>
          {season.divisions.length === 0 && !isEditing({ division: 'new', seasonId: season.id }) && (
            <Text style={{ color: t.muted, marginBottom: 8 }}>No divisions yet.</Text>
          )}
          {season.divisions.map((d) =>
            isEditing({ division: d.id, seasonId: season.id }) ? (
              <DivisionForm key={d.id} league={league} season={season} division={d} onSaved={() => saved('Division saved.')} onCancel={() => setEditing(null)} />
            ) : teamsOf === d.id && league.teamMode === 'applications' ? (
              <TeamApplications
                key={d.id}
                divisionId={d.id}
                divisionName={d.name}
                describe={(birthDate) => placedBy(league, season, { birthDate, grade: null })}
                onChanged={onChanged}
                onClose={() => setTeamsOf(null)}
              />
            ) : teamsOf === d.id ? (
              <PlacementBoard key={d.id} divisionId={d.id} describe={(p) => placedBy(league, season, p)} onClose={() => setTeamsOf(null)} />
            ) : (
              <View key={d.id} style={row}>
                <View style={{ flex: 1, minWidth: 200 }}>
                  <Text style={{ color: t.heading, fontWeight: '600' }}>{d.name}</Text>
                  <Text style={{ color: t.mutedStrong, marginTop: 2 }}>{divisionRange(season.divisionMethod, season, d)}</Text>
                  <Text style={{ color: t.muted, fontSize: font.sm, marginTop: 2 }}>
                    {d.spots === null
                      ? 'No limit'
                      : `${d.spots} ${league.teamMode === 'applications' ? 'team ' : ''}spots (${d.spotsLeft! > 0 ? `${d.spotsLeft} left` : 'full'})`}
                    {' · '}
                    {shownLabel(d)}
                  </Text>
                </View>
                <Button label={league.teamMode === 'applications' && d.waitlisted ? `Teams (${d.waitlisted} waiting)` : 'Teams'} onPress={() => setTeamsOf(d.id)} />
                <Button label="Edit" kind="secondary" onPress={() => setEditing({ division: d.id, seasonId: season.id })} />
                <Button label="Remove" kind="secondary" onPress={() => removeDivision(d)} />
              </View>
            ),
          )}
          {isEditing({ division: 'new', seasonId: season.id }) ? (
            <DivisionForm league={league} season={season} onSaved={() => saved('Division added.')} onCancel={() => setEditing(null)} />
          ) : (
            <View style={{ flexDirection: 'row', marginTop: 8 }}>
              <Button label="Add a division" kind="secondary" onPress={() => setEditing({ division: 'new', seasonId: season.id })} />
            </View>
          )}
          {season.divisions.length > 0 && <SeasonSignUps league={league} season={season} onChanged={onChanged} />}
        </View>
      ))}
    </Card>
  );
}

export function LeagueManageScreen({ slug, goTo }: { slug: string; goTo: (path: string) => void }) {
  const { t } = useTheme();
  const [league, setLeague] = useState<League | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = () => api.league(slug).then(setLeague, (e) => setError(errorText(e)));
  useEffect(() => {
    load();
  }, [slug]);

  useEffect(() => {
    if (league && typeof document !== 'undefined') document.title = `Manage ${league.name}`;
    if (league) showCurrentLeagueAddress(slug, league, '/manage');
  }, [league]);

  if (!league || !league.youRun) {
    return (
      <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center' }}>
        <Card title="Manage league">
          {error ? <Message text={error} /> : league ? <Message text="Only the league's admins can manage it." /> : <ActivityIndicator />}
        </Card>
      </View>
    );
  }

  return (
    <View style={{ maxWidth: 860, width: '100%', alignSelf: 'center', gap: 16 }}>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
        <Text style={{ fontSize: font.xxl, fontWeight: '800', color: t.heading }}>{league.name}</Text>
        <Button label="See the league page" kind="secondary" onPress={() => goTo(leaguePath(league.slug))} />
      </View>
      <Card title="Photo">
        <Text style={{ color: t.mutedStrong, marginBottom: 12 }}>Shown at the top of the league's page.</Text>
        <GroupPhoto
          photo={league.photo}
          name={league.name}
          canChange
          upload={(photo) => api.setLeaguePhoto(league.slug, photo)}
          remove={() => api.removeLeaguePhoto(league.slug)}
        />
      </Card>
      <Settings league={league} onSaved={setLeague} />
      <Seasons league={league} onChanged={load} />
    </View>
  );
}
