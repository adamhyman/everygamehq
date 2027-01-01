import { useEffect, useState } from 'react';
import { ActivityIndicator, Text, View } from 'react-native';

import { font, useTheme } from '../theme';
import { api, ApiError, fullName, type ApiUser, type InviteInfo } from './api';
import { AuthScreen } from './AuthScreen';
import { Button, Card, Message } from './ui';

// A parent opens this from an invite email or text: /invite?token=...
export function InviteScreen({
  token,
  user,
  onSignedIn,
  onDone,
}: {
  token: string;
  user: ApiUser | null;
  onSignedIn: (user: ApiUser) => void;
  onDone: () => void;
}) {
  const { t } = useTheme();
  const [info, setInfo] = useState<InviteInfo | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.inviteInfo(token).then(setInfo, (e) => setError(e instanceof ApiError ? e.message : 'Something went wrong.'));
  }, [token]);

  const accept = async () => {
    setError(null);
    setBusy(true);
    try {
      await api.acceptInvite(token);
      onDone();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Something went wrong.');
    } finally {
      setBusy(false);
    }
  };

  if (!info) {
    return (
      <View style={{ maxWidth: 480, width: '100%', alignSelf: 'center' }}>
        <Card title="Parent invite">
          {error ? (
            <>
              <Message text={error} />
              <Button label="Go to EveryGameHQ" kind="secondary" onPress={onDone} />
            </>
          ) : (
            <ActivityIndicator />
          )}
        </Card>
      </View>
    );
  }

  const kid = info.youth.firstName || 'your child';
  const invitedBy = fullName(info.invitedBy);

  if (!user) {
    return (
      <AuthScreen
        onSignedIn={onSignedIn}
        startWith={info.hasAccount ? 'login' : 'register'}
        email={info.email ?? ''}
        phone={info.phone ?? ''}
        role="parent"
        intro={`${invitedBy} invited you to follow ${kid} on EveryGameHQ. ${
          info.hasAccount ? 'Log in' : 'Create an account'
        } to accept.`}
      />
    );
  }

  return (
    <View style={{ maxWidth: 480, width: '100%', alignSelf: 'center' }}>
      <Card title={`Follow ${fullName(info.youth)}`}>
        <Message text={error} />
        <Text style={{ color: t.text, fontSize: font.md, lineHeight: 24, marginBottom: 16 }}>
          {invitedBy} listed you as {kid}'s parent. Accept to see {kid}'s stats and manage their account as{' '}
          {fullName(user)}.
        </Text>
        <View style={{ flexDirection: 'row', gap: 8 }}>
          <Button label="Accept" onPress={accept} busy={busy} />
          <Button label="Not now" kind="secondary" onPress={onDone} />
        </View>
      </Card>
    </View>
  );
}
