// While developing: a yellow bar for logging in as any of the test accounts, which use a fixed code.
import { useState } from 'react';
import { Pressable, Text, View } from 'react-native';

import { api, saveToken, TEST_ACCOUNTS, TEST_LOGIN, type ApiUser } from './api';
import { font, radius } from '../theme';

export function TestAccountBar({ user, onSignedIn }: { user: ApiUser | null; onSignedIn: (user: ApiUser) => void }) {
  const [error, setError] = useState<string | null>(null);
  if (!TEST_ACCOUNTS.length) return null;

  const logInAs = async (identifier: string) => {
    setError(null);
    try {
      const session = await api.verifyCode(identifier, TEST_LOGIN!.code);
      await saveToken(session.token);
      onSignedIn(session.user);
    } catch {
      setError('Not found. Run: uv run manage.py seed_test_users');
    }
  };

  return (
    <View
      style={{
        flexDirection: 'row',
        flexWrap: 'wrap',
        alignItems: 'center',
        gap: 6,
        paddingHorizontal: 16,
        paddingVertical: 6,
        backgroundColor: '#fff3bf',
      }}
    >
      <Text style={{ color: '#8a5a00', fontWeight: '700', fontSize: font.sm }}>Development · Log in as:</Text>
      {TEST_ACCOUNTS.map((a) => {
        const on = user?.email === a.identifier;
        return (
          <Pressable
            key={a.identifier}
            onPress={() => logInAs(a.identifier)}
            accessibilityRole="button"
            accessibilityState={{ selected: on }}
            style={{ paddingHorizontal: 8, paddingVertical: 3, borderRadius: radius.md, backgroundColor: on ? '#8a5a00' : '#ffe8a1' }}
          >
            <Text style={{ color: on ? '#fff' : '#8a5a00', fontSize: font.sm, fontWeight: '600' }}>{a.label}</Text>
          </Pressable>
        );
      })}
      {error && <Text style={{ color: '#c92a2a', fontSize: font.sm }}>{error}</Text>}
    </View>
  );
}
