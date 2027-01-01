// Logging in and signing up, without passwords: enter your email or phone, then the 6-digit code sent to it.
// Signing up is by phone only: first pick Player, Parent / Guardian, or Coach, then fill in your details. Anyone 14 or under
// is asked to have a parent or guardian sign up first and add them.
import { useState } from 'react';
import { Linking, Pressable, Text, View } from 'react-native';

import { font, radius, useTheme } from '../theme';
import {
  ageOn,
  api,
  ApiError,
  OWN_ACCOUNT_AGE,
  ROLE_DESCRIPTIONS,
  saveToken,
  TEST_LOGIN,
  toIsoDate,
  typeDate,
  WEB_URL,
  type ApiUser,
  type Role,
} from './api';
import { APP_NAME, BRAND_NAME, LEGAL_PATHS, type LegalPage } from './LegalScreen';
import { useGoTo } from './routes';
import { Button, Card, Field, Message, notice } from './ui';

const SIGN_UP_ROLES: { key: Role; label: string }[] = [
  { key: 'player', label: 'Player' },
  { key: 'parent', label: 'Parent / Guardian' },
  { key: 'coach', label: 'Coach' },
];

// The link a young player texts to a parent or guardian, which opens sign-up with Parent picked.
const PARENT_SIGN_UP_URL = `${WEB_URL}/signup?as=parent`;
const PARENT_TEXT = `Can you sign up for ${APP_NAME} as my parent or guardian, and then add me as your player? ${PARENT_SIGN_UP_URL}`;

export function AuthScreen({
  onSignedIn,
  startWith = 'login',
  email: initialEmail = '',
  phone: initialPhone = '',
  role: initialRole = null,
  intro,
}: {
  onSignedIn: (user: ApiUser) => void;
  startWith?: 'login' | 'register';
  email?: string;
  phone?: string;
  role?: Role | null;
  intro?: string;
}) {
  const { t } = useTheme();
  const goTo = useGoTo();
  const openLegal = (page: LegalPage) => goTo(LEGAL_PATHS[page]);
  const [mode, setMode] = useState(startWith);
  // While developing, filled in with the test account, for logging back in after logging out.
  const testLogin = !initialEmail && !initialPhone ? TEST_LOGIN : null;
  const [identifier, setIdentifier] = useState(initialEmail || initialPhone || testLogin?.identifier || '');
  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');
  const [role, setRole] = useState<Role | null>(initialRole);
  const [phone, setPhone] = useState(initialPhone);
  const [birthDate, setBirthDate] = useState('');
  // The phone number is asked for once a whole date of birth has been typed, and only from someone old enough
  // to have their own account.
  const isoBirthDate = toIsoDate(birthDate);
  const tooYoung = isoBirthDate !== null && ageOn(isoBirthDate) < OWN_ACCOUNT_AGE;
  // Where the code went, once one has been sent.
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [code, setCode] = useState('');
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const run = async (action: () => Promise<void>) => {
    setError(null);
    setBusy(true);
    try {
      await action();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Something went wrong.');
    } finally {
      setBusy(false);
    }
  };

  const sendCode = () =>
    run(async () => {
      if (mode === 'register') {
        if (!role) throw new ApiError('Choose Player, Parent / Guardian, or Coach.', 400);
        if (!isoBirthDate) throw new ApiError('Enter your date of birth as MM/DD/YYYY.', 400);
        if (!phone.trim()) throw new ApiError('Enter your phone number.', 400);
        const res = await api.register({
          firstName,
          lastName,
          roles: [role],
          phone,
          email: initialEmail || undefined,
          birthDate: isoBirthDate,
        });
        setSentTo(res.identifier);
        setNote(res.detail);
      } else {
        setNote((await api.requestCode(identifier)).detail);
        setSentTo(identifier.trim());
      }
      setCode(testLogin && identifier.trim() === testLogin.identifier ? testLogin.code : '');
    });

  const verify = () =>
    run(async () => {
      const session = await api.verifyCode(sentTo!, code);
      await saveToken(session.token);
      if (session.welcomeBack)
        await notice(
          'Welcome back',
          session.welcomeBack.wasDeleting
            ? "Your account is active again, and it won't be deleted."
            : 'Your account is active again.',
        );
      onSignedIn(session.user);
    });

  const resend = () =>
    run(async () => {
      setNote((await api.requestCode(sentTo!)).detail);
    });

  const startOver = (next: 'login' | 'register' = mode) => {
    setMode(next);
    setSentTo(null);
    setCode('');
    setNote(null);
    setError(null);
  };

  if (sentTo) {
    return (
      <View style={{ maxWidth: 480, width: '100%', alignSelf: 'center' }}>
        <Card title="Enter your code">
          {note && <Message kind="info" text={note} />}
          <Message text={error} />
          <Field
            label="6-digit code"
            value={code}
            onChangeText={(text) => setCode(text.replace(/\D/g, '').slice(0, 6))}
            inputMode="numeric"
            autoComplete="one-time-code"
            textContentType="oneTimeCode"
            autoFocus
            onSubmitEditing={verify}
            hint={
              sentTo.includes('@')
                ? "It can take a minute to arrive. Check your spam folder if you don't see it."
                : 'It can take a minute to arrive.'
            }
          />
          <Button label={mode === 'login' ? 'Log in' : 'Finish signing up'} onPress={verify} busy={busy} disabled={code.length !== 6} />
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 16, marginTop: 16 }}>
            <Pressable onPress={resend} disabled={busy}>
              <Text style={{ color: t.accent }}>Send a new code</Text>
            </Pressable>
            <Pressable onPress={() => startOver()}>
              <Text style={{ color: t.accent }}>Use a different {mode === 'login' ? 'email or phone' : 'number'}</Text>
            </Pressable>
          </View>
        </Card>
      </View>
    );
  }

  return (
    <View style={{ maxWidth: 480, width: '100%', alignSelf: 'center' }}>
      <Card title={mode === 'login' ? 'Log in' : 'Create an account'}>
        {intro && <Message kind="info" text={intro} />}
        <Message text={error} />
        {mode === 'login' ? (
          <Field
            label="Email or phone"
            value={identifier}
            onChangeText={setIdentifier}
            autoCapitalize="none"
            autoComplete="username"
            inputMode="email"
            onSubmitEditing={sendCode}
            hint="We'll send you a code to log in. No password needed."
          />
        ) : !role ? (
          <>
            <Text style={{ color: t.mutedStrong, fontWeight: '600', marginBottom: 8 }}>I'm best described as a</Text>
            <View style={{ gap: 8, marginBottom: 8 }}>
              {SIGN_UP_ROLES.map((r) => (
                <Pressable
                  key={r.key}
                  accessibilityRole="button"
                  onPress={() => setRole(r.key)}
                  style={({ hovered }: { pressed: boolean; hovered?: boolean }) => ({
                    borderWidth: 1,
                    borderColor: hovered ? t.accent : t.border,
                    borderRadius: radius.md,
                    paddingVertical: 10,
                    paddingHorizontal: 12,
                  })}
                >
                  <Text style={{ color: t.text, fontSize: font.md, fontWeight: '700', marginBottom: 2 }}>{r.label}</Text>
                  <Text style={{ color: t.muted, fontSize: font.sm, lineHeight: 19 }}>{ROLE_DESCRIPTIONS[r.key]}</Text>
                </Pressable>
              ))}
            </View>
            <Text style={{ color: t.muted, fontSize: font.sm, lineHeight: 19, marginBottom: 12 }}>
              Pick the one that fits best. You can add the others later on Account, under Profile. Players under{' '}
              {OWN_ACCOUNT_AGE} are added by a parent or guardian.
            </Text>
          </>
        ) : (
          <>
            <Text style={{ color: t.mutedStrong, marginBottom: 12 }}>
              Signing up as a {SIGN_UP_ROLES.find((r) => r.key === role)!.label}.{' '}
              <Text style={{ color: t.accent }} onPress={() => setRole(null)}>
                Change
              </Text>
            </Text>
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 12 }}>
              <Field label="First name" value={firstName} onChangeText={setFirstName} autoComplete="given-name" />
              <Field label="Last name" value={lastName} onChangeText={setLastName} autoComplete="family-name" />
            </View>
            <Field
              label="Date of birth"
              value={birthDate}
              onChangeText={(text) => setBirthDate(typeDate(text))}
              placeholder="MM/DD/YYYY"
              inputMode="numeric"
              autoComplete="birthdate-full"
            />
            {tooYoung && (
              <>
                <Message
                  kind="info"
                  text={`You need to be ${OWN_ACCOUNT_AGE} or older to make your own account. A parent or guardian must create an account first, and then add you as their player.`}
                />
                <Text style={{ color: t.accent, fontWeight: '600', marginBottom: 6 }} onPress={() => Linking.openURL(`sms:?&body=${encodeURIComponent(PARENT_TEXT)}`)}>
                  Text my parent or guardian
                </Text>
                <Text style={{ color: t.muted, fontSize: font.sm, lineHeight: 19, marginBottom: 12 }}>
                  Or send them this link: {PARENT_SIGN_UP_URL}
                </Text>
              </>
            )}
            {isoBirthDate && !tooYoung && (
              <Field
                label="Phone"
                value={phone}
                onChangeText={setPhone}
                autoComplete="tel"
                inputMode="tel"
                hint={`We'll text a code here to finish signing up, and each time you log in. By adding a phone number, you agree to receive account texts (codes and notices) from ${BRAND_NAME}. Message frequency varies. Message and data rates may apply. Reply STOP to opt out, HELP for help.`}
              />
            )}
            {!tooYoung && (
              <Text style={{ color: t.muted, fontSize: font.sm, lineHeight: 19, marginBottom: 12 }}>
                By creating an account, you agree to the{' '}
                <Text style={{ color: t.accent }} onPress={() => openLegal('terms')}>
                  Terms of Service
                </Text>{' '}
                and{' '}
                <Text style={{ color: t.accent }} onPress={() => openLegal('privacy')}>
                  Privacy Policy
                </Text>
                .
              </Text>
            )}
          </>
        )}
        {(mode === 'login' || (role && !tooYoung)) && <Button label="Send me a code" onPress={sendCode} busy={busy} />}
        <Pressable onPress={() => startOver(mode === 'login' ? 'register' : 'login')} style={{ marginTop: 16 }}>
          <Text style={{ color: t.accent }}>
            {mode === 'login' ? "Don't have an account? Create one" : 'Already have an account? Log in'}
          </Text>
        </Pressable>
      </Card>
    </View>
  );
}
