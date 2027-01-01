// The Privacy Policy and Terms of Service, at /privacy and /terms. Anyone can read them without logging in.
import { type ReactNode } from 'react';
import { Text, View } from 'react-native';

import { font, useTheme } from '../theme';

// The registered SMS brand. Carriers check that it matches the brand registration.
export const APP_NAME = 'EveryGameHQ';

export const BRAND_NAME = APP_NAME;

// Where people send privacy questions, help requests, and deletion requests.
export const CONTACT_EMAIL = 'CONTACT EMAIL NOT SET';

const EFFECTIVE_DATE = 'December 29, 2026';

export type LegalPage = 'privacy' | 'terms';

export const LEGAL_PATHS: Record<LegalPage, string> = { privacy: '/privacy', terms: '/terms' };

function H2({ children }: { children: ReactNode }) {
  const { t } = useTheme();
  return (
    <Text accessibilityRole="header" style={{ fontSize: font.xl, fontWeight: '700', color: t.heading, marginTop: 24, marginBottom: 8 }}>
      {children}
    </Text>
  );
}

function P({ children }: { children: ReactNode }) {
  const { t } = useTheme();
  return <Text style={{ fontSize: font.md, lineHeight: 25, color: t.text, marginBottom: 12 }}>{children}</Text>;
}

function Li({ children }: { children: ReactNode }) {
  const { t } = useTheme();
  return (
    <View style={{ flexDirection: 'row', marginBottom: 8, paddingLeft: 4 }}>
      <Text style={{ fontSize: font.md, lineHeight: 25, color: t.text, width: 20 }}>•</Text>
      <Text style={{ fontSize: font.md, lineHeight: 25, color: t.text, flex: 1 }}>{children}</Text>
    </View>
  );
}

function B({ children }: { children: ReactNode }) {
  return <Text style={{ fontWeight: '700' }}>{children}</Text>;
}

function Page({ title, children }: { title: string; children: ReactNode }) {
  const { t } = useTheme();
  return (
    <View style={{ maxWidth: 760, width: '100%', alignSelf: 'center' }}>
      <Text accessibilityRole="header" style={{ fontSize: font.display, fontWeight: '800', color: t.heading }}>
        {title}
      </Text>
      <Text style={{ color: t.muted, marginTop: 6, marginBottom: 8 }}>Effective {EFFECTIVE_DATE}</Text>
      {children}
    </View>
  );
}

function PrivacyPolicy() {
  return (
    <Page title="Privacy Policy">
      <P>
        {APP_NAME} ("we", "us") is a basketball shot tracking app and website. This policy explains what information we
        collect, how we use it, and the choices you have.
      </P>

      <H2>Information we collect</H2>
      <Li>
        <B>Account information:</B> your first and last name, email address, phone number, account type (Player, Coach,
        Parent / Guardian, or Youth). There are no passwords: you log in with a one-time code we send to your email or phone, and we
        store only secure one-way hashes of those codes.
      </Li>
      <Li>
        <B>Youth account information:</B> when a parent or guardian adds a youth player, they enter the youth's name, date
        of birth, and optionally the youth's email and phone number and another parent's email and phone number.
      </Li>
      <Li>
        <B>Basketball activity:</B> shots (where on the court, made or missed, fouls), free throws, rebounds, practice
        locations, and practice sessions, with the dates they were recorded and who recorded them.
      </Li>
      <Li>
        <B>Connections:</B> which parents and guardians are linked to which players, and the teams and events players are
        on or signed up for, which is how we know who coaches them.
      </Li>
      <Li>
        <B>Messages:</B> the messages and polls you send in conversations, groups, and team chats, your answers to polls
        (and who gave each answer, when a parent answers for a child), which messages you've seen, and the conversations
        you've muted, the people you've blocked, and the messages you've reported.
      </Li>
      <Li>
        <B>Reports:</B> when you report a photo, video, message, or person, why you reported it, anything you add in your
        own words, and when. We also keep a record of what EveryGameHQ staff do about reports.
      </Li>
      <Li>
        <B>Verification and SMS records:</B> whether your email or phone number is verified, and if you agree to receive
        text messages, your phone number and a record of that consent.
      </Li>
      <Li>
        <B>Phone app:</B> if you let the app send you notifications, a token from Apple or Google that lets us send them to
        your phone.
      </Li>
      <Li>
        <B>Technical information:</B> our servers keep basic logs, such as IP addresses and the time of requests, to keep
        the service running and secure.
      </Li>

      <H2>How we use your information</H2>
      <Li>To create and run your account and log you in.</Li>
      <Li>To save your basketball activity and sync it across your devices.</Li>
      <Li>To show stats, charts, and heat maps to you, your parents and guardians, and the coaches who coach you now.</Li>
      <Li>
        To send messages you need to use the service by email or text message, such as verification codes, invitations
        for a parent to follow a youth player, one-time login links, and account notices.
      </Li>
      <Li>
        To deliver messages between adults (coaches, parents and guardians, and adult players), in conversations, groups,
        and team chats, and to tell you about new ones on your phone and by email, as you choose in your notification
        settings.
      </Li>
      <Li>To keep the service secure, prevent abuse, look into messages and photos people report, and fix problems.</Li>
      <Li>To answer your questions and requests.</Li>
      <Li>
        To let coaches and organizations send messages and invites to their events to the families of players they
        coached in the last year, on a team or at an event. They see the names of the players and family members who
        get them, never their email addresses or phone numbers. Anyone can stop messages from a coach or organization at
        any time.
      </Li>
      <P>We don't use your information for advertising, and we don't send marketing text messages.</P>

      <H2>Text messages (SMS)</H2>
      <P>
        If you give us your phone number and agree to receive text messages, we use it only to send the messages described
        above. Message frequency varies with how you use {APP_NAME}. Message and data rates may apply. Reply STOP to stop
        receiving texts, or HELP for help. See the SMS Terms in our Terms of Service.
      </P>
      <P>
        <B>We do not sell or share your SMS opt-in data or personal information with third parties for marketing purposes.</B>
      </P>

      <H2>How we share information</H2>
      <P>We don't sell your personal information. We share it only:</P>
      <Li>
        <B>With people you're connected to:</B> a player's parents and guardians can see their profile and activity. A
        coach can see a player's activity while they coach them: while the player is on a team they coach, and for six
        weeks after an event of theirs the player went to. Players can see the names of their parents, guardians, and
        the coaches who coach them now.
      </Li>
      <Li>
        <B>With the people in your conversations:</B> everyone in a conversation sees the messages and polls in it, who
        sent them, who answered each poll and for which player, and who has seen each message. A team's chat is for its
        coaches and team manager, its adult players, the parents and guardians of its players, and the admins of the
        organization or league it plays in; people join and leave it as they join and leave the team, and see its
        earlier messages. People added to a group see its earlier messages too. Any adult can find another adult by
        name or username to message them, and sees their name, never their email address or phone number. Someone you
        block isn't told.
      </Li>
      <Li>
        <B>With EveryGameHQ staff, when something is reported:</B> our staff see what was reported, who reported it and
        why, and who posted it. For a reported message they can also read the messages around it in that conversation,
        and for a reported person, the messages that person sent in the conversation they were reported from. We keep a
        record each time staff read a conversation this way. Whoever is reported isn't told who reported them. The
        coaches, team manager, and admins of a team are told when a message in its chat or a photo on its page is
        reported, but not who reported it.
      </Li>
      <Li>
        <B>With service providers that run the service for us:</B> hosting and database providers, an email delivery
        provider, a text message delivery provider, and Expo, which passes notifications to Apple and Google to send to
        your phone. They may use the information only to provide their services to us.
      </Li>
      <Li>
        <B>When required by law,</B> or to protect the safety, rights, or property of our users, the public, or us.
      </Li>

      <H2>Children</H2>
      <P>
        Youth accounts are created and managed by a parent or guardian, who provides the youth's information. We collect
        only what's needed to track the youth's basketball activity and let their parents and the coaches who coach them
        see it. Coaches can't create youth accounts or change a youth's profile. Youth players aren't in messages: nobody
        can message them, and their parents and guardians get messages and answer polls for them. A parent can deactivate or delete their child's account
        on the Account page, or ask us to review or delete their child's information, at any time.
      </P>

      <H2>Keeping and deleting information</H2>
      <P>
        We keep your information while your account is active. On the Account page, under Login, you can deactivate your
        account, which hides it from everyone and keeps your information until you log in again, or delete it. A deleted
        account is deactivated right away and, 90 days later, deleted for good with its profile, stats, practice, photos,
        videos, and notifications, along with any children only you are parent or guardian of; logging in before then
        keeps it. Stats and practice you recorded for other players stay on their accounts. Messages and polls you sent,
        and your answers to polls, stay in their conversations without your name, since they're part of other people's
        conversations. A parent or guardian can
        deactivate or delete their child's account the same way, or remove a player from their list. You can also ask us
        to delete your information by contacting us.
      </P>

      <P>
        When you remove a message, it shows as removed to everyone, but we keep what it said, so we can look into it if
        someone reports it. Leaving a group stops you seeing it, but your messages stay in it. Photos, videos, and
        messages EveryGameHQ removes after a report are kept, hidden from everyone, along with the reports about them
        and what staff did.
      </P>

      <H2>Security</H2>
      <P>
        We use encrypted connections (HTTPS), store login codes only as hashes, and limit who can see each player's information.
        No system is perfectly secure, but we work to protect your information.
      </P>

      <H2>Changes to this policy</H2>
      <P>If we change this policy, we'll update it here and change the effective date above.</P>

      <H2>Contact us</H2>
      <P>
        Questions or requests about your privacy: {BRAND_NAME}, {CONTACT_EMAIL}.
      </P>
    </Page>
  );
}

function TermsOfService() {
  return (
    <Page title="Terms of Service">
      <P>
        These terms are an agreement between you and {BRAND_NAME} ("we", "us"). By creating an account or using{' '}
        {APP_NAME}, you agree to these terms and to our Privacy Policy.
      </P>

      <H2>Accounts</H2>
      <Li>Keep your email and phone secure, and don't share login codes or links. You're responsible for what happens under your account.</Li>
      <Li>Give accurate information, and keep your email and phone number up to date.</Li>
      <Li>
        Youth accounts are created by a parent or guardian, who is responsible for the youth's use of {APP_NAME}. At 18, a
        youth can switch to their own account.
      </Li>
      <Li>
        Only add a youth player you're the parent or guardian of. Coaches may only record for the players they actually
        coach.
      </Li>

      <H2>Using {APP_NAME}</H2>
      <P>Don't misuse the service. For example, don't:</P>
      <Li>use it to harass anyone, or add or invite people without permission;</Li>
      <Li>post messages, photos, or videos that are abusive, threatening, or not appropriate for kids;</Li>
      <Li>report things or people you know aren't a problem;</Li>
      <Li>try to get into accounts or data that aren't yours;</Li>
      <Li>interfere with the service or use it to send spam.</Li>

      <H2>Reports</H2>
      <P>
        Anyone can report a photo, video, message, or person to us. EveryGameHQ staff look at every report. A reported
        photo or video is hidden from everyone while we look into it, and a reported message is hidden from whoever
        reported it, and from everyone once two people have reported it. We may remove what was reported, stop someone
        from sending messages, or turn off their account. If we remove something you posted, we'll tell you.
      </P>

      <H2>Your data</H2>
      <P>
        The information and activity you add stays yours. You let us store and display it as needed to run {APP_NAME},
        including showing it to a player's parents and guardians and the coaches who coach them, as described in our
        Privacy Policy.
      </P>

      <H2>SMS Terms</H2>
      <Li>
        <B>Program:</B> {APP_NAME} account messages, sent by {BRAND_NAME}.
      </Li>
      <Li>
        <B>What we send:</B> verification codes, invitations for a parent to follow a youth player, one-time login links,
        and account notices. We don't send marketing messages.
      </Li>
      <Li>
        <B>Consent:</B> you agree to receive texts when you give us your phone number for these purposes and choose to
        receive them. Agreeing isn't required to use {APP_NAME} or to buy anything.
      </Li>
      <Li>
        <B>Message frequency</B> varies with how you use {APP_NAME}.
      </Li>
      <Li>
        <B>Message and data rates may apply.</B>
      </Li>
      <Li>
        <B>To stop:</B> reply STOP to any message. We'll confirm, and you won't get more texts unless you opt in again.
      </Li>
      <Li>
        <B>For help:</B> reply HELP, or contact us at {CONTACT_EMAIL}.
      </Li>
      <Li>Carriers are not responsible for delayed or undelivered messages.</Li>
      <Li>
        We do not sell or share your SMS opt-in data or personal information with third parties for marketing purposes.
        See our Privacy Policy.
      </Li>

      <H2>The service</H2>
      <P>
        {APP_NAME} is provided "as is" and "as available". We work to keep it running and your data safe, but we don't
        promise it will always be available or error-free. Stats and charts are for information only.
      </P>

      <H2>Limitation of liability</H2>
      <P>
        To the fullest extent the law allows, {BRAND_NAME} isn't liable for indirect, incidental, or consequential damages, or
        for lost data, arising from your use of {APP_NAME}.
      </P>

      <H2>Ending your use</H2>
      <P>
        You can stop using {APP_NAME} at any time and delete your account on the Account page. We may suspend or close accounts that
        break these terms.
      </P>

      <H2>Changes to these terms</H2>
      <P>
        If we change these terms, we'll update them here and change the effective date above. Using {APP_NAME} after a
        change means you accept the new terms.
      </P>

      <H2>Contact</H2>
      <P>
        {BRAND_NAME}, {CONTACT_EMAIL}.
      </P>
    </Page>
  );
}

export function LegalScreen({ page }: { page: LegalPage }) {
  return page === 'privacy' ? <PrivacyPolicy /> : <TermsOfService />;
}
