// Messages and event invites from coaches and organizations to the families of players they coached in the last
// year (backend/outreach): the way into writing one on the Marketing page (MarketingScreen.tsx), and the page an
// email's stop link opens. People see and stop who can message them in the Contact Center (ContactCenter.tsx).
import { useEffect, useState } from 'react';
import { ActivityIndicator, Text, View } from 'react-native';

import { useTheme } from '../theme';
import { api, ApiError, type OrganizationRef, type StopInfo } from './api';
import { useGoTo } from './routes';
import { Button, Card, Message } from './ui';

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong.');

// A card for messaging the families of players coached in the last year, a coach's own or an organization's, which
// opens the Marketing page (MarketingScreen.tsx).
export function MessageFamilies({ organization }: { organization?: OrganizationRef }) {
  const { t } = useTheme();
  const goTo = useGoTo();
  return (
    <Card title="Message families">
      <Text style={{ color: t.mutedStrong, lineHeight: 20, marginBottom: 12 }}>
        Send news and event invites to the families of players {organization ? `${organization.name} has` : "you've"} coached in the
        last year, on a team or at an event, chosen by age and by the events they came to. They can stop your messages at any time.
      </Text>
      <View style={{ flexDirection: 'row' }}>
        <Button label="Open Marketing" onPress={() => goTo(organization ? `/marketing?org=${organization.id}` : '/marketing')} />
      </View>
    </Card>
  );
}

// /stop-messages?token=, from the link in a message's email. Works without logging in.
export function StopMessagesScreen({ token }: { token: string }) {
  const { t } = useTheme();
  const [info, setInfo] = useState<StopInfo | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.stopInfo(token).then(setInfo, (e) => setError(errorText(e)));
  }, [token]);

  const stop = async () => {
    setBusy(true);
    try {
      setInfo(await api.stopMessages(token));
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  // Which of theirs the link stops: the ones sent the way the message it came with was.
  const what = info?.via === 'message' ? 'messages in EveryGameHQ' : info?.via === 'email' ? 'emails' : 'messages and event invites';

  return (
    <View style={{ maxWidth: 560, width: '100%', alignSelf: 'center' }}>
      <Card title="Stop messages">
        {error ? (
          <Message text={error} />
        ) : !info ? (
          <ActivityIndicator />
        ) : info.stopped ? (
          <Message
            kind="success"
            text={`${info.to ? `${info.to} won't` : "You won't"} get ${what} from ${info.name} anymore.`}
          />
        ) : (
          <>
            <Text style={{ color: t.mutedStrong, lineHeight: 20, marginBottom: 12 }}>
              Stop {what} from {info.name}
              {info.to ? <Text style={{ fontWeight: '700', color: t.text }}> to {info.to}</Text> : null}?
              {info.to ? ` If that isn't you, someone forwarded you their email, and this stops their messages, not yours.` : ''}{' '}
              They can be started again from the Contact Center on the Account page.
            </Text>
            <View style={{ flexDirection: 'row' }}>
              <Button label={`Stop ${info.via === 'email' ? 'emails' : 'messages'} from ${info.name}`} onPress={stop} busy={busy} />
            </View>
          </>
        )}
      </Card>
    </View>
  );
}
