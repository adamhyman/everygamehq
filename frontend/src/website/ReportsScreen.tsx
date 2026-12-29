// The Reports page, for EveryGameHQ staff: reported photos and videos waiting for review, what to do about each, and
// what staff have done. Everyone else is told there's no such page.
import { useEffect, useState } from 'react';
import { ActivityIndicator, Text, View } from 'react-native';

import { useTheme } from '../theme';
import { api, ApiError, fullName, type ApiUser, type ReportedMedia, type ReportsPage, type StaffPerson } from './api';
import { MediaView } from './PhotosScreen';
import { Button, Card, Choice, confirm, Message, NameLink } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

const when = (ms: number) =>
  new Date(ms).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });

// Their name, and whether their account is turned off.
function Person({ person }: { person: StaffPerson }) {
  const { t } = useTheme();
  return (
    <Text style={{ color: t.text }}>
      <NameLink person={person} />
      {!person.active && <Text style={{ color: '#c92a2a' }}> (turned off)</Text>}
    </Text>
  );
}

export const isStaff = (user: ApiUser) => !!user.staff;

export function ReportsScreen({ user, goTo }: { user: ApiUser; goTo: (path: string) => void }) {
  const { t } = useTheme();
  const [page, setPage] = useState<ReportsPage | null>(null);
  const [tab, setTab] = useState<'photos' | 'done'>('photos');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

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

  const review = async (media: ReportedMedia, action: 'show' | 'keep' | 'turnOff') => {
    if (action === 'turnOff') {
      const name = fullName(media.uploadedBy);
      if (!(await confirm(`Keep it removed and turn off ${name}'s account? They won't be able to log in.`, 'Turn off'))) return;
    }
    setBusy(`${media.id}-${action}`);
    setError(null);
    try {
      setPage(await api.reviewMedia(media.id, action));
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  };

  return (
    <View style={{ maxWidth: 860, width: '100%', alignSelf: 'center', gap: 16 }}>
      <Text style={{ fontSize: 26, fontWeight: '800', color: t.heading }}>Reports</Text>
      <Choice
        options={[
          { key: 'photos' as const, label: page?.photos.length ? `Photos and videos (${page.photos.length})` : 'Photos and videos' },
          { key: 'done' as const, label: 'Done' },
        ]}
        value={tab}
        onChange={setTab}
      />
      <Message text={error} />
      {!page ? (
        <ActivityIndicator />
      ) : tab === 'photos' ? (
        !page.photos.length ? (
          <Card>
            <Text style={{ color: t.text }}>No reported photos or videos are waiting.</Text>
          </Card>
        ) : (
          page.photos.map((m) => (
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
                <View style={{ gap: 6, paddingTop: 8, borderTopWidth: 1, borderTopColor: t.grid }}>
                  {m.reports.map((r) => (
                    <Text key={r.id} style={{ color: t.text }}>
                      <Person person={r.reportedBy} /> reported it {when(r.createdAt)}
                      {r.reason ? `: "${r.reason}"` : ', with no reason'}
                    </Text>
                  ))}
                </View>
                <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
                  <Button label="Show it again" kind="secondary" busy={busy === `${m.id}-show`} onPress={() => review(m, 'show')} />
                  <Button label="Keep it removed" busy={busy === `${m.id}-keep`} onPress={() => review(m, 'keep')} />
                  {m.uploadedBy.active && (
                    <Button label="Turn off their account" kind="danger" busy={busy === `${m.id}-turnOff`} onPress={() => review(m, 'turnOff')} />
                  )}
                </View>
              </View>
            </Card>
          ))
        )
      ) : !page.done.length ? (
        <Card>
          <Text style={{ color: t.text }}>Nothing yet.</Text>
        </Card>
      ) : (
        <Card>
          {page.done.map((a, i) => (
            <View key={a.id} style={{ paddingVertical: 8, borderTopWidth: i ? 1 : 0, borderTopColor: t.grid }}>
              <Text style={{ color: t.text }}>
                <Text style={{ fontWeight: '700' }}>{a.staff ? fullName(a.staff) : 'Former staff'}</Text> · {a.label}
                {a.person && (
                  <>
                    {' '}
                    of <Person person={a.person} />
                  </>
                )}
              </Text>
              <Text style={{ color: t.muted, fontSize: 13 }}>{when(a.createdAt)}</Text>
            </View>
          ))}
        </Card>
      )}
    </View>
  );
}
