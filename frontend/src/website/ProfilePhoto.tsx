// Photos people choose: profile pictures (your own on your Account page, or a youth player's you manage), and the photo at
// the top of a league's or team's page. Shrunk to a JPEG before upload, so it's quick to send; the server then cleans it
// up like any uploaded photo.
import { useEffect, useState } from 'react';
import { ActivityIndicator, Image, Platform, Text, View } from 'react-native';
import * as ImagePicker from 'expo-image-picker';
import { ImageManipulator, SaveFormat } from 'expo-image-manipulator';

import { radius, useTheme } from '../theme';
import { api, mediaUrl, type ApiUser } from './api';
import { Button, confirm, Message } from './ui';

const SIZE = 96;

// Phone photos are several megabytes. 400 pixels wide is plenty for a profile picture, which is cropped square;
// a league's or team's photo is shown wider, and kept in its own shape.
const PROFILE = { width: 400, aspect: [1, 1] as [number, number], compress: 0.8 };
const GROUP = { width: 1000, compress: 0.7 };

// The chosen photo as a file upload, or null if they didn't choose one.
async function pickPhoto(source: 'camera' | 'library', size: { width: number; aspect?: [number, number]; compress: number } = PROFILE) {
  if (source === 'camera' && !(await ImagePicker.requestCameraPermissionsAsync()).granted) {
    throw new Error("EveryGameHQ can't use the camera. You can allow it in your phone's Settings.");
  }
  const options: ImagePicker.ImagePickerOptions = { mediaTypes: ['images'], allowsEditing: true, aspect: size.aspect, quality: 1 };
  const result = source === 'camera' ? await ImagePicker.launchCameraAsync(options) : await ImagePicker.launchImageLibraryAsync(options);
  if (result.canceled) return null;
  const image = await ImageManipulator.manipulate(result.assets[0].uri).resize({ width: size.width }).renderAsync();
  const saved = await image.saveAsync({ format: SaveFormat.JPEG, compress: size.compress });
  const form = new FormData();
  // In a browser the photo is read into a file; on a phone, the upload reads it from its file address.
  if (Platform.OS === 'web') form.append('photo', await (await fetch(saved.uri)).blob(), 'photo.jpg');
  else form.append('photo', { uri: saved.uri, name: 'photo.jpg', type: 'image/jpeg' } as unknown as Blob);
  return form;
}

// A round profile picture, or the person's initials when they have none. photo is undefined while it's loading.
export function Avatar({ user, photo, size, label }: { user: ApiUser; photo: string | null | undefined; size: number; label?: string }) {
  const { t } = useTheme();
  const initials = `${user.firstName.charAt(0)}${user.lastName.charAt(0)}`.toUpperCase() || '?';
  return (
    <View
      style={{
        width: size,
        height: size,
        borderRadius: size / 2,
        overflow: 'hidden',
        backgroundColor: t.chip,
        alignItems: 'center',
        justifyContent: 'center',
      }}
    >
      {photo === undefined ? (
        <ActivityIndicator />
      ) : photo ? (
        <Image source={{ uri: mediaUrl(photo) }} style={{ width: size, height: size }} resizeMode="cover" accessibilityLabel={label ?? `${user.firstName}'s profile picture`} />
      ) : (
        <Text style={{ fontSize: size / 3, fontWeight: '700', color: t.mutedStrong }}>{initials}</Text>
      )}
    </View>
  );
}

// Whether youth accounts have profile pictures. Kept in step with YOUTH_PROFILE_PHOTOS in the backend's settings,
// which hides them on the server too.
export const YOUTH_PROFILE_PHOTOS = false;

// Whether to show someone's profile picture and let it be changed.
export const showsProfilePhoto = (user: ApiUser) => user.type !== 'youth' || YOUTH_PROFILE_PHOTOS;

// canChange is false when someone can see a youth's photo but not change it, like a coach once the youth has a
// parent or guardian.
export function ProfilePhoto({ user, managed = false, canChange = true }: { user: ApiUser; managed?: boolean; canChange?: boolean }) {
  const { t } = useTheme();
  const [photo, setPhoto] = useState<string | null | undefined>(undefined);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // A youth's own new picture waits for a parent to approve it.
  const [waiting, setWaiting] = useState(!managed && !!user.photoWaiting);
  // Someone else's photo is asked for by id; your own isn't.
  const userId = managed ? user.id : undefined;

  useEffect(() => {
    api.photo(userId).then((res) => setPhoto(res.photo), () => setPhoto(null));
  }, [userId]);

  const run = async (action: () => Promise<{ photo: string | null; waiting?: boolean } | null>) => {
    setError(null);
    setBusy(true);
    try {
      const res = await action();
      if (res) setPhoto(res.photo);
      if (res?.waiting) setWaiting(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Something went wrong.');
    } finally {
      setBusy(false);
    }
  };

  const change = (source: 'camera' | 'library') =>
    run(async () => {
      const picked = await pickPhoto(source);
      return picked ? api.setPhoto(picked, userId) : null;
    });

  const remove = async () => {
    const whose = !managed ? 'your' : user.firstName ? `${user.firstName}'s` : 'their';
    if (await confirm(`Remove ${whose} profile picture?`, 'Remove')) run(() => api.removePhoto(userId));
  };

  return (
    <View style={{ marginBottom: 12 }}>
      <Message text={error} />
      {waiting && <Message kind="info" text="Your new picture is waiting for a parent to approve it. They've been asked." />}
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 16 }}>
        <Avatar
          user={user}
          photo={busy ? undefined : photo}
          size={SIZE}
          label={managed ? `${user.firstName}'s profile picture` : 'Your profile picture'}
        />
        {canChange && (
          <View style={{ gap: 8 }}>
            {/* The camera only works in the app. */}
            {Platform.OS !== 'web' && <Button label="Take photo" kind="secondary" onPress={() => change('camera')} disabled={busy} />}
            <Button label={photo ? 'Choose a new photo' : 'Choose photo'} kind="secondary" onPress={() => change('library')} disabled={busy} />
            {photo && <Button label="Remove photo" kind="secondary" onPress={remove} disabled={busy} />}
          </View>
        )}
      </View>
    </View>
  );
}

// The photo at the top of a league's or team's page. Those who run it can choose, change, or remove it; everyone else
// just sees it, or nothing when there isn't one.
export function GroupPhoto({
  photo,
  name,
  canChange,
  upload,
  remove,
}: {
  photo: string | null;
  name: string;
  // How to change it, for those who can.
  canChange: boolean;
  upload?: (photo: FormData) => Promise<{ photo: string | null }>;
  remove?: () => Promise<{ photo: string | null }>;
}) {
  const { t } = useTheme();
  const [shown, setShown] = useState(photo);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => setShown(photo), [photo]);

  const run = async (action: () => Promise<{ photo: string | null } | null>) => {
    setError(null);
    setBusy(true);
    try {
      const res = await action();
      if (res) setShown(res.photo);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Something went wrong.');
    } finally {
      setBusy(false);
    }
  };

  const change = (source: 'camera' | 'library') =>
    run(async () => {
      const picked = await pickPhoto(source, GROUP);
      return picked && upload ? upload(picked) : null;
    });

  const removeIt = async () => {
    if (remove && (await confirm(`Remove ${name}'s photo?`, 'Remove'))) run(remove);
  };

  if (!shown && !canChange) return null;
  return (
    <View style={{ marginBottom: 12, gap: 8 }}>
      <Message text={error} />
      {busy ? (
        <View style={{ height: 120, borderRadius: radius.md, backgroundColor: t.chip, alignItems: 'center', justifyContent: 'center' }}>
          <ActivityIndicator />
        </View>
      ) : (
        shown && (
          <Image
            source={{ uri: mediaUrl(shown) }}
            resizeMode="contain"
            style={{ width: '100%', height: 260, borderRadius: radius.md, backgroundColor: t.chip }}
            accessibilityLabel={`Photo of ${name}`}
          />
        )
      )}
      {canChange && (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
          {/* The camera only works in the app. */}
          {Platform.OS !== 'web' && <Button label="Take photo" kind="secondary" onPress={() => change('camera')} disabled={busy} />}
          <Button label={shown ? 'Choose a new photo' : 'Add a photo'} kind="secondary" onPress={() => change('library')} disabled={busy} />
          {shown && <Button label="Remove photo" kind="secondary" onPress={removeIt} disabled={busy} />}
        </View>
      )}
    </View>
  );
}
