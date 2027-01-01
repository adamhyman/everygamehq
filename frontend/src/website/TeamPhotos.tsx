// A team's Photos section, below its roster: photos and videos its players, their families, and its coaches add.
// The team's coaches and manager approve the rest before the team sees them; until then, only they and whoever added
// one see it.
import { useEffect, useState } from 'react';
import { ActivityIndicator, Image, Text, View } from 'react-native';
import * as ImagePicker from 'expo-image-picker';

import { font, radius, useTheme } from '../theme';
import { api, ApiError, fullName, type TeamMediaPage, type TeamMediaPost } from './api';
import { MediaView } from './PhotosScreen';
import { Button, Card, confirm, Field, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

export function TeamPhotos({ teamId, teamName }: { teamId: number; teamName: string }) {
  const { t } = useTheme();
  const [page, setPage] = useState<TeamMediaPage | null>(null);
  const [picked, setPicked] = useState<ImagePicker.ImagePickerAsset | null>(null);
  const [caption, setCaption] = useState('');
  const [note, setNote] = useState<{ text: string; kind: 'error' | 'success' } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    api.teamMedia(teamId).then(setPage, (e) => setNote({ text: errorText(e), kind: 'error' }));
  }, [teamId]);

  const run = async (key: string, action: () => Promise<TeamMediaPage>, done?: string) => {
    setBusy(key);
    setNote(null);
    try {
      setPage(await action());
      if (done) setNote({ text: done, kind: 'success' });
      return true;
    } catch (e) {
      setNote({ text: errorText(e), kind: 'error' });
      return false;
    } finally {
      setBusy(null);
    }
  };

  const choose = async () => {
    setNote(null);
    const result = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images', 'videos'], quality: 1 });
    if (!result.canceled) setPicked(result.assets[0]);
  };

  const upload = async () => {
    if (!picked) return;
    const form = new FormData();
    // In a browser the picker gives a File; on a phone, a file address the upload reads from.
    if (picked.file) form.append('file', picked.file);
    else form.append('file', { uri: picked.uri, name: picked.fileName ?? 'upload', type: picked.mimeType ?? 'application/octet-stream' } as unknown as Blob);
    form.append('caption', caption);
    const added = await run(
      'upload',
      () => api.addTeamMedia(teamId, form),
      page?.youApprove ? 'Added.' : "Added. It shows to the team once a coach approves it.",
    );
    if (added) {
      setPicked(null);
      setCaption('');
    }
  };

  const remove = async (post: TeamMediaPost) => {
    if (!(await confirm(`Take this ${post.media.kind} off ${teamName}'s page?`, 'Take it off'))) return;
    run(`remove-${post.id}`, () => api.removeTeamMedia(post.id), 'Taken off.');
  };

  if (!page) {
    return <Card title="Photos">{note ? <Message text={note.text} kind={note.kind} /> : <ActivityIndicator />}</Card>;
  }

  const waiting = page.media.filter((p) => p.status === 'pending');
  const shown = page.media.filter((p) => p.status === 'approved');
  const tile = { flexGrow: 1, flexBasis: 260, maxWidth: 420, gap: 6 };

  const item = (post: TeamMediaPost) => (
    <View key={post.id} style={tile}>
      <MediaView media={post.media} />
      {!!post.media.caption && <Text style={{ color: t.text }}>{post.media.caption}</Text>}
      <Text style={{ color: t.muted, fontSize: font.sm }}>From {fullName(post.postedBy)}</Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        {post.status === 'pending' && page.youApprove && (
          <>
            <Button label="Approve" onPress={() => run(`yes-${post.id}`, () => api.answerTeamMedia(post.id, 'approve'), 'Approved. The team can see it now.')} busy={busy === `yes-${post.id}`} />
            <Button label="Decline" kind="secondary" onPress={() => run(`no-${post.id}`, () => api.answerTeamMedia(post.id, 'decline'), 'Declined.')} busy={busy === `no-${post.id}`} />
          </>
        )}
        {post.canRemove && post.status !== 'pending' && (
          <Button label="Take off" kind="secondary" onPress={() => remove(post)} busy={busy === `remove-${post.id}`} />
        )}
        {post.canRemove && post.status === 'pending' && !page.youApprove && (
          <Button label="Take back" kind="secondary" onPress={() => remove(post)} busy={busy === `remove-${post.id}`} />
        )}
      </View>
    </View>
  );

  return (
    <Card title="Photos">
      {note && <Message text={note.text} kind={note.kind} />}
      {page.youCanAdd &&
        (picked ? (
          <View style={{ marginBottom: 16 }}>
            {picked.type === 'video' ? (
              <Text style={{ color: t.mutedStrong, marginBottom: 8 }}>Video chosen: {picked.fileName ?? 'video'}</Text>
            ) : (
              <Image source={{ uri: picked.uri }} resizeMode="contain" style={{ width: '100%', height: 220, borderRadius: radius.md, backgroundColor: t.chip, marginBottom: 8 }} />
            )}
            <Field label="Caption (optional)" value={caption} onChangeText={setCaption} maxLength={500} placeholder="Win against the Hawks" />
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
              <Button label="Add to the team's photos" onPress={upload} busy={busy === 'upload'} />
              <Button label="Choose another" kind="secondary" onPress={choose} />
              <Button label="Cancel" kind="secondary" onPress={() => setPicked(null)} />
            </View>
          </View>
        ) : (
          <View style={{ marginBottom: 16, gap: 6 }}>
            <View style={{ flexDirection: 'row' }}>
              <Button label="Add a photo or video" onPress={choose} />
            </View>
            {!page.youApprove && <Text style={{ color: t.muted, fontSize: font.sm }}>A coach approves it before the team sees it.</Text>}
          </View>
        ))}

      {waiting.length > 0 && (
        <View style={{ marginBottom: 16, gap: 8 }}>
          <Text style={{ color: t.warning, fontWeight: '700' }}>
            {page.youApprove ? `Waiting for your approval (${waiting.length})` : 'Waiting for a coach to approve'}
          </Text>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 16 }}>{waiting.map(item)}</View>
        </View>
      )}

      {shown.length === 0 && waiting.length === 0 && <Text style={{ color: t.muted }}>No photos yet.</Text>}
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 16 }}>{shown.map(item)}</View>
    </Card>
  );
}
