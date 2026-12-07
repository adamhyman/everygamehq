// A league's public page, /league/<slug>: what it is, its seasons, and each season's divisions. Anyone can see it.
// The league's admins also get a link to manage it. Also the Leagues section, listing the leagues you run.
import { useEffect, useState } from 'react';
import { ActivityIndicator, Text, View } from 'react-native';

import { SPORTS } from '../sports';
import { useTheme } from '../theme';
import {
  api,
  ApiError,
  divisionRange,
  divisionSpotsLabel,
  LEAGUE_GENDERS,
  leaguePath,
  mediumDate,
  type ApiUser,
  type League,
  type Season,
} from './api';
import { Button, Card, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

// Like "Sign-ups open until Dec 15, 2026" or "Sign-ups open Dec 1, 2026".
export function registrationLabel(season: Season) {
  const { registrationOpens: opens, registrationCloses: closes } = season;
  if (season.registrationOpen) return closes ? `Sign-ups open until ${mediumDate(closes)}` : 'Sign-ups open';
  if (opens && new Date(`${opens}T00:00:00`) > new Date()) return `Sign-ups open ${mediumDate(opens)}`;
  return 'Sign-ups closed';
}

export const seasonDates = (season: Season) => `${mediumDate(season.startDate)} – ${mediumDate(season.endDate)}`;

export function LeagueScreen({ slug, goTo }: { slug: string; goTo: (path: string) => void }) {
  const { t } = useTheme();
  const [league, setLeague] = useState<League | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.league(slug).then(setLeague, (e) => setError(errorText(e)));
  }, [slug]);

  useEffect(() => {
    if (league && typeof document !== 'undefined') document.title = league.name;
  }, [league]);

  if (!league) {
    return (
      <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center' }}>
        <Card title="League">{error ? <Message text={error} /> : <ActivityIndicator />}</Card>
      </View>
    );
  }

  const line = { color: t.mutedStrong, marginTop: 4, lineHeight: 20 };
  const gender = LEAGUE_GENDERS.find((g) => g.key === league.gender)!.label;

  return (
    <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Card>
        <Text style={{ fontSize: 26, fontWeight: '800', color: t.heading }}>{league.name}</Text>
        <Text style={line}>
          {SPORTS[league.sport].name} · {gender}
        </Text>
        {!!league.description && <Text style={[line, { color: t.text, marginTop: 12 }]}>{league.description}</Text>}
        {league.youRun && (
          <View style={{ marginTop: 12 }}>
            <Button label="Manage league" kind="secondary" onPress={() => goTo(`${leaguePath(league.slug)}/manage`)} />
          </View>
        )}
      </Card>

      {league.seasons.length === 0 && (
        <Card>
          <Text style={{ color: t.muted }}>No seasons yet.</Text>
        </Card>
      )}
      {league.seasons.map((season) => (
        <Card key={season.id} title={season.name}>
          <Text style={{ color: t.text }}>{seasonDates(season)}</Text>
          <Text style={[line, { fontWeight: '600', color: season.registrationOpen ? '#2b8a3e' : t.mutedStrong }]}>
            {registrationLabel(season)}
          </Text>
          {season.divisions.length > 0 && (
            <View style={{ marginTop: 12 }}>
              {season.divisions.map((d) => {
                const spots = divisionSpotsLabel(league.teamMode, d);
                return (
                  <View key={d.id} style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, paddingVertical: 8, borderTopWidth: 1, borderTopColor: t.grid }}>
                    <Text style={{ color: t.heading, fontWeight: '700', minWidth: 120 }}>{d.name}</Text>
                    <Text style={{ flex: 1, minWidth: 160, color: t.mutedStrong }}>{divisionRange(league.divisionMethod, season, d)}</Text>
                    {spots && <Text style={{ color: spots === 'Full' ? '#c92a2a' : '#2b8a3e', fontWeight: '600' }}>{spots}</Text>}
                  </View>
                );
              })}
            </View>
          )}
        </Card>
      ))}
    </View>
  );
}

// The Leagues section: the leagues you're an admin of.
export function LeaguesScreen({ user, goTo }: { user: ApiUser; goTo: (path: string) => void }) {
  const { t } = useTheme();
  // Loaded again, so a league renamed on its manage page shows its new name.
  const [leagues, setLeagues] = useState(user.leaguesRun ?? []);
  useEffect(() => {
    api.me().then((me) => setLeagues(me.leaguesRun ?? []), () => {});
  }, []);

  return (
    <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Text style={{ fontSize: 26, fontWeight: '800', color: t.heading }}>Leagues</Text>
      <Card title="Leagues you run">
        {leagues.length === 0 && <Text style={{ color: t.muted }}>You don't run any leagues.</Text>}
        {leagues.map((l) => (
          <View key={l.slug} style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 8, paddingVertical: 10, borderTopWidth: 1, borderTopColor: t.grid }}>
            <Text style={{ flex: 1, minWidth: 180, color: t.heading, fontSize: 16, fontWeight: '600' }}>{l.name}</Text>
            <Button label="Manage" onPress={() => goTo(`${leaguePath(l.slug)}/manage`)} />
            <Button label="League page" kind="secondary" onPress={() => goTo(leaguePath(l.slug))} />
          </View>
        ))}
      </Card>
    </View>
  );
}
