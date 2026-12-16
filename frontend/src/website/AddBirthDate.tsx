// Asks for a date of birth on an adult account made before everyone was asked for one. It's needed before
// anything else on the website or the app's Account tab, and can only be added once.
import { useState } from 'react';
import { Text } from 'react-native';

import { useTheme } from '../theme';
import { ageOn, api, ApiError, OWN_ACCOUNT_AGE, toIsoDate, typeDate, type ApiUser } from './api';
import { Button, Card, Field, Message } from './ui';

// Whether they still need to add theirs. A youth's is added by their parent or coach.
export const needsBirthDate = (user: ApiUser) => user.type === 'adult' && !user.birthDate;

export function AddBirthDate({ onSaved }: { onSaved: (user: ApiUser) => void }) {
  const { t } = useTheme();
  const [birthDate, setBirthDate] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const iso = toIsoDate(birthDate);

  const save = async () => {
    setError(null);
    if (!iso) return setError('Enter your date of birth as MM/DD/YYYY.');
    if (ageOn(iso) < OWN_ACCOUNT_AGE) return setError(`You need to be ${OWN_ACCOUNT_AGE} or older to have your own account.`);
    setBusy(true);
    try {
      onSaved(await api.setBirthDate(iso));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Something went wrong.');
      setBusy(false);
    }
  };

  return (
    <Card title="Add your date of birth">
      <Text style={{ color: t.text, lineHeight: 20, marginBottom: 8 }}>
        Everyone needs a date of birth on their account. It isn't shown to anyone, and it can't be changed once it's
        added, so check it before you save.
      </Text>
      <Field
        label="Date of birth"
        value={birthDate}
        onChangeText={(text) => setBirthDate(typeDate(text))}
        placeholder="MM/DD/YYYY"
        inputMode="numeric"
        autoComplete="birthdate-full"
        onSubmitEditing={save}
      />
      {error && <Message kind="error" text={error} />}
      <Button label="Save" onPress={save} busy={busy} />
    </Card>
  );
}
