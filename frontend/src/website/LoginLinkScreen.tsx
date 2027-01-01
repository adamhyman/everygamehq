import { useState } from 'react';
import { Text, View } from 'react-native';

import { font, useTheme } from '../theme';
import { api, ApiError, fullName, saveToken, type ApiUser } from './api';
import { Button, Card, Message } from './ui';

// A youth opens this from the one-time login link a parent made them: /login?token=... The link is only used up by
// choosing to log in, so a parent who opens it to check it doesn't switch to their child's account by accident.
export function LoginLinkScreen({
  token,
  user,
  onSignedIn,
  onDone,
}: {
  token: string;
  // Who's logged in here already, if anyone.
  user: ApiUser | null;
  onSignedIn: (user: ApiUser) => void;
  onDone: () => void;
}) {
  const { t } = useTheme();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const logIn = async () => {
    setError(null);
    setBusy(true);
    try {
      const session = await api.redeemLoginLink(token);
      await saveToken(session.token);
      onSignedIn(session.user);
      onDone();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Something went wrong.');
      setBusy(false);
    }
  };

  const body = { color: t.text, fontSize: font.md, lineHeight: 24, marginBottom: 16 };
  return (
    <View style={{ maxWidth: 480, width: '100%', alignSelf: 'center' }}>
      <Card title="Log in to EveryGameHQ">
        <Message text={error} />
        <Text style={body}>
          Your parent or guardian made this link for you. Use it on your own phone or computer to see your teams, calendar,
          stats, and practice.
        </Text>
        {user && (
          <Text style={body}>
            You're logged in as {fullName(user)}. Logging in with this link logs you out here. The link works once, so if
            it's for your child, have them open it on their own phone or computer.
          </Text>
        )}
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
          <Button label="Log in" onPress={logIn} busy={busy} />
          {user && <Button label={`Stay logged in as ${user.firstName || 'you are'}`} kind="secondary" onPress={onDone} />}
        </View>
      </Card>
    </View>
  );
}
