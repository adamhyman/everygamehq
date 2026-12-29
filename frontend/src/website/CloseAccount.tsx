// Deactivating or deleting an account, your own or your child's. Deactivating hides it and logs it out until it's
// turned back on; deleting deactivates it now and deletes it for good after a wait, in case they change their minds.
// First comes anything that needs someone else to run it, then a last check that says which children go with it.
import { useState } from 'react';
import { Text, View } from 'react-native';

import { formatDate } from '../dates';
import { useTheme } from '../theme';
import { api, ApiError, fullName, type ApiUser } from './api';
import { Button, Card, confirm, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

// Matches the server: how long a deleted account waits before it's deleted for good.
const GRACE_DAYS = 90;

// Like "Kim", "Kim and Sam", or "Kim, Sam, and Lee".
const names = (people: ApiUser[]) => {
  const list = people.map((u) => u.firstName || fullName(u));
  return list.length < 3 ? list.join(' and ') : `${list.slice(0, -1).join(', ')}, and ${list[list.length - 1]}`;
};

// youth is one of your children; without it, it's your own account. onDone runs once it's changed.
export function CloseAccount({ youth, onDone }: { youth?: ApiUser; onDone: () => void }) {
  const { t } = useTheme();
  const [problems, setProblems] = useState<string[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<'off' | 'delete' | 'on' | null>(null);
  const kid = youth?.firstName || 'your child';

  const run = async (key: 'off' | 'delete' | 'on', action: () => Promise<void>) => {
    setBusy(key);
    setError(null);
    setProblems(null);
    try {
      await action();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  };

  const close = (deleteLater: boolean) =>
    run(deleteLater ? 'delete' : 'off', async () => {
      const found = await api.accountDeactivation(youth?.id);
      if (found.problems.length) {
        setProblems(found.problems);
        return;
      }
      const also = found.alsoTurnedOff;
      const whose = youth ? `${fullName(youth)}'s account` : 'your account';
      const alongWith = also.length ? `, along with ${names(also)}'s account${also.length > 1 ? 's' : ''}, since nobody else is their parent or guardian` : '';
      const message = deleteLater
        ? `Delete ${whose}${alongWith}? It's deactivated now, and deleted for good in ${found.graceDays} days with its stats, practice, photos, and videos. ` +
          (youth ? `Until then, you can make it active again here.` : 'To keep it, log in before then.')
        : `Deactivate ${whose}${alongWith}? ${youth ? `${kid} is` : "You'll be"} logged out everywhere, and nobody will see ${youth ? 'them' : 'you'} on EveryGameHQ. ` +
          `Nothing is deleted. ${youth ? 'You can make it active again here any time.' : 'Log in any time to make it active again.'}`;
      if (!(await confirm(message, deleteLater ? 'Delete' : 'Deactivate'))) return;
      await api.deactivateAccount(deleteLater, youth?.id);
      onDone();
    });

  const body = { color: t.mutedStrong, marginBottom: 12, lineHeight: 20 };

  // A child's account that's already deactivated: when it'll be deleted, and making it active again.
  if (youth?.deactivated) {
    return (
      <Card title={`${kid}'s account is deactivated`}>
        <Message text={error} />
        <Text style={body}>
          {kid} can't log in, and nobody else sees them on EveryGameHQ.{' '}
          {youth.deleteAfter
            ? `It will be deleted for good on ${formatDate(youth.deleteAfter)}, with its stats, practice, photos, and videos.`
            : 'Nothing has been deleted.'}
        </Text>
        <View style={{ flexDirection: 'row' }}>
          <Button
            label="Make it active again"
            onPress={() =>
              run('on', async () => {
                await api.reactivateYouth(youth.id);
                onDone();
              })
            }
            busy={busy === 'on'}
          />
        </View>
      </Card>
    );
  }

  return (
    <Card title={youth ? `Deactivate or delete ${kid}'s account` : 'Deactivate or delete your account'}>
      <Message text={error} />
      <Text style={body}>
        {youth
          ? `Deactivating logs ${kid} out and hides them from everyone else on EveryGameHQ until you make the account active again. Nothing is deleted.`
          : 'Deactivating logs you out everywhere and hides you from everyone else on EveryGameHQ until you log in again. Nothing is deleted.'}
      </Text>
      <Text style={body}>
        {youth
          ? `Deleting deactivates it now and deletes it for good ${GRACE_DAYS} days later, with its stats, practice, photos, and videos. ${kid}'s other parents and guardians are emailed.`
          : `Deleting deactivates it now and deletes it for good ${GRACE_DAYS} days later, with its stats, practice, photos, and videos, unless you log in before then. Children only you are parent or guardian of go with it. Stats and practice you recorded for other players stay on their accounts.`}
      </Text>
      {problems && (
        <View style={{ marginBottom: 12 }}>
          <Text style={{ color: t.text, fontWeight: '600', marginBottom: 4 }}>
            Before {youth ? `${kid}'s account` : 'your account'} can be deactivated or deleted:
          </Text>
          {problems.map((p) => (
            <Text key={p} style={{ color: t.text, lineHeight: 20, marginTop: 4 }}>
              • {p}
            </Text>
          ))}
        </View>
      )}
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        <Button label={youth ? `Deactivate ${kid}'s account` : 'Deactivate my account'} kind="secondary" onPress={() => close(false)} busy={busy === 'off'} />
        <Button label={youth ? `Delete ${kid}'s account` : 'Delete my account'} kind="danger" onPress={() => close(true)} busy={busy === 'delete'} />
      </View>
    </Card>
  );
}
