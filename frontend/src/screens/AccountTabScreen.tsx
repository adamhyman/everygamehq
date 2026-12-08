// The website, in the app: My account, Players, and Schedule. It uses the same account as the website.
import { useEffect, useState } from 'react';
import { ActivityIndicator, ScrollView, View } from 'react-native';

import { api, ApiError, fullName, restoreSession, saveToken, whenSignedOut, type ApiUser } from '../website/api';
import { AccountScreen } from '../website/AccountScreen';
import { AuthScreen } from '../website/AuthScreen';
import { PlayersScreen } from '../website/PlayersScreen';
import { LegalScreen, type LegalPage } from '../website/LegalScreen';
import { hasSchedule, ScheduleScreen } from '../website/ScheduleScreen';
import { Button, Choice, Message } from '../website/ui';

type Section = 'account' | 'players' | 'schedule';

export function AccountTabScreen({
  loginToken = null,
  onLoginTokenUsed = () => {},
}: {
  // From a login link a parent sent: logs in as their youth player.
  loginToken?: string | null;
  onLoginTokenUsed?: () => void;
}) {
  const [user, setUser] = useState<ApiUser | null>(null);
  const [ready, setReady] = useState(false);
  const [legalPage, setLegalPage] = useState<LegalPage | null>(null);
  const [section, setSection] = useState<Section>('account');
  const [linkNote, setLinkNote] = useState<{ text: string; kind: 'success' | 'error' } | null>(null);

  useEffect(() => {
    whenSignedOut(() => setUser(null));
    (async () => {
      if (loginToken) {
        try {
          const session = await api.redeemLoginLink(loginToken);
          await saveToken(session.token);
          setUser(session.user);
          setLinkNote({ text: `You're logged in as ${fullName(session.user)}.`, kind: 'success' });
        } catch (e) {
          setLinkNote({ text: e instanceof ApiError ? e.message : 'Something went wrong.', kind: 'error' });
          setUser(await restoreSession());
        }
        // Used once, so coming back to this tab doesn't try it again.
        onLoginTokenUsed();
      } else {
        setUser(await restoreSession());
      }
      setReady(true);
    })();
  }, []);

  const logOut = async () => {
    await api.logout().catch(() => {});
    await saveToken(null);
    setUser(null);
    setSection('account');
  };

  if (!ready) return <ActivityIndicator size="large" style={{ marginTop: 48 }} />;

  const sections: { key: Section; label: string }[] = [
    { key: 'account', label: 'Account' },
    { key: 'players', label: 'Players' },
    // As on the website: coaches' hours and events, and players' and parents' own calendars.
    ...(user && hasSchedule(user) ? [{ key: 'schedule' as const, label: 'Calendar' }] : []),
  ];
  const shown = sections.some((s) => s.key === section) ? section : 'account';

  return (
    <ScrollView contentContainerStyle={{ padding: 16, gap: 16 }} keyboardShouldPersistTaps="handled" automaticallyAdjustKeyboardInsets>
      {linkNote && <Message text={linkNote.text} kind={linkNote.kind} />}
      {legalPage ? (
        <>
          <Button label="Back" kind="secondary" onPress={() => setLegalPage(null)} />
          <LegalScreen page={legalPage} />
        </>
      ) : user ? (
        <>
          <Choice options={sections} value={shown} onChange={setSection} />
          {shown === 'account' && (
            <>
              <AccountScreen user={user} onUserChanged={setUser} heading={false} />
              <View style={{ alignSelf: 'center' }}>
                <Button label="Log out" kind="secondary" onPress={logOut} />
              </View>
            </>
          )}
          {shown === 'players' && <PlayersScreen key={user.id} user={user} />}
          {shown === 'schedule' && <ScheduleScreen user={user} />}
        </>
      ) : (
        <AuthScreen onSignedIn={setUser} openLegal={setLegalPage} />
      )}
    </ScrollView>
  );
}
