// An organization's public page, /org/<slug> or /orgs/<id>: what it is, its leagues, its upcoming events, and its
// teams outside any league. Anyone can see it.
import { useEffect, useState } from 'react';
import { ActivityIndicator, Image, Pressable, Text, View } from 'react-native';

import { SPORTS } from '../sports';
import { useTheme } from '../theme';
import { agesLabel, api, priceLabel, ApiError, eventPath, leaguePath, mediaUrl, organizationPath, teamPath, type ApiUser, type Organization } from './api';
import { longDate, StatusBadge, timeRange } from './CoachScheduleScreen';
import { zoneNote } from './timezones';
import { Button, Card, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

export function OrganizationScreen({
  orgKey,
  user,
  goTo,
}: {
  // Its id, from /orgs/<id>, or its link name, from /org/<slug>.
  orgKey: number | string;
  user: ApiUser | null;
  goTo: (path: string) => void;
}) {
  const { t } = useTheme();
  const [org, setOrg] = useState<Organization | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Again after logging in, for which teams you can open.
  useEffect(() => {
    api.organization(orgKey).then(setOrg, (e) => setError(errorText(e)));
  }, [orgKey, user?.id]);

  useEffect(() => {
    if (!org || typeof window === 'undefined') return;
    if (typeof document !== 'undefined') document.title = org.name;
    // Opened by its id (once it has a link name) or an old link name: show its current address instead.
    const current = organizationPath(org);
    if (window.location.pathname.replace(/\/+$/, '') !== current) window.history.replaceState(null, '', current);
  }, [org]);

  if (!org) {
    return (
      <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center' }}>
        <Card title="Organization">{error ? <Message text={error} /> : <ActivityIndicator />}</Card>
      </View>
    );
  }

  const line = { color: t.mutedStrong, marginTop: 4, lineHeight: 20 };
  // Its admins also get archived teams, for its manage page.
  const teams = org.teams.filter((team) => !team.archived);
  const row = { flexDirection: 'row' as const, flexWrap: 'wrap' as const, alignItems: 'center' as const, gap: 8, paddingVertical: 10, borderTopWidth: 1, borderTopColor: t.grid };

  return (
    <View style={{ maxWidth: 720, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Card>
        {!!org.photo && (
          <Image
            source={{ uri: mediaUrl(org.photo) }}
            resizeMode="contain"
            style={{ width: '100%', height: 260, borderRadius: 8, backgroundColor: t.chip, marginBottom: 12 }}
            accessibilityLabel={`Photo of ${org.name}`}
          />
        )}
        <Text style={{ fontSize: 26, fontWeight: '800', color: t.heading }}>{org.name}</Text>
        {!!org.description && <Text style={[line, { color: t.text, marginTop: 12 }]}>{org.description}</Text>}
        {org.youRun && (
          <View style={{ marginTop: 12, flexDirection: 'row' }}>
            <Button label="Manage organization" kind="secondary" onPress={() => goTo(`${organizationPath(org)}/manage`)} />
          </View>
        )}
      </Card>

      {org.leagues.length > 0 && (
        <Card title={org.leagues.length === 1 ? 'League' : 'Leagues'}>
          {org.leagues.map((league) => (
            <Pressable key={league.slug} onPress={() => goTo(leaguePath(league.slug))} accessibilityRole="link" style={row}>
              {!!league.photo && (
                <Image source={{ uri: mediaUrl(league.photo) }} style={{ width: 48, height: 48, borderRadius: 6, backgroundColor: t.chip }} />
              )}
              <View style={{ flex: 1, minWidth: 160 }}>
                <Text style={{ color: t.accent, fontWeight: '700', fontSize: 16 }}>{league.name}</Text>
                <Text style={line}>{SPORTS[league.sport].name}</Text>
              </View>
            </Pressable>
          ))}
        </Card>
      )}

      <Card title="Upcoming events">
        {org.events.length ? (
          org.events.map((e) => {
            const ages = agesLabel(e);
            return (
              <Pressable key={e.id} onPress={() => goTo(eventPath(e))} accessibilityRole="link" style={row}>
                <View style={{ flex: 1, minWidth: 200 }}>
                  <Text style={{ color: t.accent, fontWeight: '700', fontSize: 16 }}>{e.title}</Text>
                  <Text style={line}>
                    {longDate(e.date)}, {timeRange(e.date, e.start, e.end)}
                    {zoneNote(e.timezone)}
                  </Text>
                  <Text style={line}>
                    {e.locationName}
                    {ages ? ` · ${ages}` : ''}
                    {priceLabel(e) ? ` · ${priceLabel(e)}` : ''}
                  </Text>
                </View>
                <StatusBadge event={e} />
              </Pressable>
            );
          })
        ) : (
          <Text style={{ color: t.muted }}>No upcoming events.</Text>
        )}
      </Card>

      {teams.length > 0 && (
        <Card title="Teams">
          {teams.map((team) => {
            const name = (
              <>
                <Text style={{ color: team.youCanOpen ? t.accent : t.heading, fontWeight: '700', fontSize: 16 }}>{team.name}</Text>
                <Text style={line}>{SPORTS[team.sport].name}</Text>
              </>
            );
            return team.youCanOpen ? (
              <Pressable key={team.id} onPress={() => goTo(teamPath(team.id))} accessibilityRole="link" style={row}>
                <View style={{ flex: 1 }}>{name}</View>
              </Pressable>
            ) : (
              <View key={team.id} style={row}>
                <View style={{ flex: 1 }}>{name}</View>
              </View>
            );
          })}
        </Card>
      )}
    </View>
  );
}
