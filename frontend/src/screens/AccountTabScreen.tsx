// The website, in the app: Account and Calendar. It uses the same account as the website.
import { useEffect, useState } from 'react';
import { ActivityIndicator, ScrollView, View } from 'react-native';

import { api, ApiError, fullName, restoreSession, saveToken, whenSignedOut, type ApiUser } from '../website/api';
import { AccountScreen } from '../website/AccountScreen';
import { AddBirthDate, needsBirthDate } from '../website/AddBirthDate';
import { AuthScreen } from '../website/AuthScreen';
import { LegalScreen, type LegalPage } from '../website/LegalScreen';
import { hasSchedule, ScheduleScreen } from '../website/ScheduleScreen';
import { Button, Choice, Message } from '../website/ui';

type Section = 'account' | 'schedule';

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
      ) : user && needsBirthDate(user) ? (
        <>
          <AddBirthDate onSaved={setUser} />
          <View style={{ alignSelf: 'center' }}>
            <Button label="Log out" kind="secondary" onPress={logOut} />
          </View>
        </>
      ) : user ? (
        <>
          <Choice options={sections} value={shown} onChange={setSection} />
          {shown === 'account' && (
            <>
              <AccountScreen key={user.id} user={user} onUserChanged={setUser} />
              <View style={{ alignSelf: 'center' }}>
                <Button label="Log out" kind="secondary" onPress={logOut} />
              </View>
            </>
          )}
          {shown === 'schedule' && <ScheduleScreen user={user} onUserChanged={setUser} />}
        </>
      ) : (
        <AuthScreen onSignedIn={setUser} openLegal={setLegalPage} />
      )}
    </ScrollView>
  );
}
