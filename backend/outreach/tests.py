import re
from datetime import timedelta

from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Link, Notification, PushDevice, User
from accounts.test_coaching import coach_team, went_to_event
from messaging.models import Block, Conversation, Member
from moderation.models import MessagingBan
from organizations.models import Organization, OrganizationStaff
from scheduling.models import CoachEvent, CoachLocation, EventSignup
from sync.models import next_version
from teams.models import Team, TeamMember, TeamStaff

from .models import BlockedSender, CoachMessage, MessageCopy


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def link(parent, child):
    Link.objects.create(manager=parent, member=child, updated_at=timezone.now(), version=next_version())


@override_settings(WEB_APP_URL='https://web.example.com')
class OutreachTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('pat@example.com', None, first_name='Pat', last_name='Lee', is_coach=True)
        self.mom = User.objects.create_user('sam@example.com', None, first_name='Sam', is_parent=True, email_verified=True)
        self.dad = User.objects.create_user('dan@example.com', None, first_name='Dan', is_parent=True)
        self.kim = User.objects.create_user(None, None, first_name='Kim', type=User.Type.YOUTH)
        self.lee = User.objects.create_user(None, None, first_name='Lee', type=User.Type.YOUTH)
        self.ash = User.objects.create_user('ash@example.com', None, first_name='Ash', is_player=True)
        for child in (self.kim, self.lee):
            link(self.mom, child)
        link(self.dad, self.kim)
        # Kim and Ash are on Pat's team; Lee went to Pat's clinic.
        coach_team(self.coach, self.kim, self.ash)
        went_to_event(self.coach, self.lee, days_ago=200)

    def audience(self, user=None, **params):
        return client_for(user or self.coach).post('/api/outreach/audience/', params, format='json')

    def send(self, user=None, expect=201, **data):
        with self.captureOnCommitCallbacks(execute=True):
            res = client_for(user or self.coach).post('/api/outreach/messages/', data, format='json')
        self.assertEqual(res.status_code, expect, res.data)
        return res.data

    def test_the_audience_is_families_of_players_coached_in_the_last_year_by_name(self):
        res = self.audience().data
        self.assertEqual(
            [(p['player']['firstName'], p['to']) for p in res['players']],
            [('Ash', ['Ash']), ('Kim', ['Dan', 'Sam']), ('Lee', ['Sam'])],
        )
        # Sam has two children in it, but is one person.
        self.assertEqual(res['recipients'], 3)
        # Only Sam has a verified email.
        self.assertEqual(res['notReached'], 2)
        self.mom.notification_settings = {'email': {'coach_messages': False}}
        self.mom.save()
        self.assertEqual(self.audience().data['notReached'], 3)

    def test_a_message_goes_once_to_each_parent_and_adult_player_never_to_youth(self):
        sent = self.send(subject='Summer camp', text='Sign-ups open Monday.')
        self.assertEqual((sent['sentTo'], sent['from']['name'], sent['from']['coach']['id']), (3, 'Pat Lee', self.coach.id))
        self.assertEqual(sorted(c.user.first_name for c in MessageCopy.objects.all()), ['Ash', 'Dan', 'Sam'])
        # It's an email, and nothing else: no notification.
        self.assertFalse(Notification.objects.exists())
        # Sam is emailed right away, with what Pat wrote and a link that stops Pat's messages.
        [email] = mail.outbox
        self.assertEqual((email.to, email.subject), (['sam@example.com'], 'Summer camp'))
        self.assertIn('Sign-ups open Monday.', email.body)
        self.assertIn('To stop messages from Pat Lee: https://web.example.com/stop-messages?token=', email.body)
        self.assertEqual(client_for(self.coach).get('/api/outreach/messages/').data['messages'][0]['sentTo'], 3)

    def test_messages_need_a_subject_and_text_and_someone_to_send_to(self):
        self.assertEqual(self.send(expect=400, subject='', text='Hi')['error'], 'Write a subject.')
        self.assertEqual(self.send(expect=400, subject='Hi', text=' ')['error'], 'Write a message.')
        self.assertIn('120 characters', self.send(expect=400, subject='x' * 121, text='Hi')['error'])
        other = User.objects.create_user('cy@example.com', None, is_coach=True)
        self.assertIn('Nobody to send it to', self.send(other, expect=400, subject='Hi', text='Hi')['error'])
        self.assertFalse(CoachMessage.objects.exists())

    def test_only_coaches_send_as_themselves(self):
        self.assertEqual(self.audience(self.mom).status_code, 403)
        self.send(self.mom, expect=403, subject='Hi', text='Hi')

    def test_organizations_send_to_their_own_players_from_their_admins(self):
        club = Organization.objects.create(name='Westside Hoops')
        OrganizationStaff.objects.create(organization=club, user=self.dad, role='admin')
        team = Team.objects.create(name='Westside 12U', organization=club)
        TeamMember.objects.create(team=team, player=self.lee)
        res = self.audience(self.dad, organizationId=club.id).data
        self.assertEqual([(p['player']['firstName'], p['to']) for p in res['players']], [('Lee', ['Sam'])])
        sent = self.send(self.dad, organizationId=club.id, subject='Tryouts', text='Saturday at 9.')
        self.assertEqual((sent['from']['name'], sent['from']['organization']['id']), ('Westside Hoops', club.id))
        self.assertIn('To stop messages from Westside Hoops', mail.outbox[0].body)
        # Not its coaches, or anyone else.
        OrganizationStaff.objects.create(organization=club, user=self.coach, role='coach')
        self.assertEqual(self.audience(organizationId=club.id).status_code, 403)

    def test_invites_link_to_the_events_sign_up_and_skip_who_is_going_or_invited(self):
        location = CoachLocation.objects.create(coach=self.coach, name='Gym')
        camp = CoachEvent.objects.create(
            coach=self.coach, location=location, title='Camp', date=timezone.localdate() + timedelta(days=10),
            start=600, end=720, timezone='UTC',
        )
        EventSignup.objects.create(event=camp, person=self.kim, signed_up_by=self.mom)
        res = self.audience(eventId=camp.id).data
        self.assertEqual([p['player']['firstName'] for p in res['players']], ['Ash', 'Lee'])
        sent = self.send(eventId=camp.id, text='Bring water.')
        self.assertEqual((sent['subject'], sent['event']['title'], sent['sentTo']), ('', 'Camp', 2))
        self.assertFalse(Notification.objects.exists())
        [email] = mail.outbox
        self.assertTrue(email.subject.startswith('Pat Lee invited you to Camp on '))
        self.assertIn(f'See it and sign up: https://web.example.com/events/{camp.id}', email.body)
        self.assertIn('Bring water.', email.body)
        # Nobody's invited twice.
        self.assertIn('Nobody to invite', self.send(expect=400, eventId=camp.id)['error'])

    def test_invites_sent_as_notifications_before_still_count(self):
        location = CoachLocation.objects.create(coach=self.coach, name='Gym')
        camp = CoachEvent.objects.create(
            coach=self.coach, location=location, title='Camp', date=timezone.localdate() + timedelta(days=10),
            start=600, end=720, timezone='UTC',
        )
        old = CoachMessage.objects.create(sender=self.coach, event=camp, sent_at=timezone.now())
        Notification.objects.create(user=self.mom, kind='event_invite', coach_message=old)
        self.assertEqual([p['to'] for p in self.audience(eventId=camp.id).data['players']], [['Ash'], ['Dan'], []])

    def test_invites_only_to_events_you_run_that_are_still_open(self):
        event = went_to_event(self.coach, self.lee, days_ago=1)
        self.assertIn('has started', self.send(expect=400, eventId=event.id)['error'])
        event.date = timezone.localdate() + timedelta(days=3)
        event.canceled_at = timezone.now()
        event.save()
        self.assertIn('canceled', self.send(expect=400, eventId=event.id)['error'])
        other = User.objects.create_user('cy@example.com', None, is_coach=True)
        self.send(other, expect=404, eventId=event.id)

    def test_the_stop_link_works_without_logging_in_once_confirmed(self):
        self.send(subject='Summer camp', text='Sign-ups open Monday.')
        token = re.search(r'token=(\S+)', mail.outbox[0].body).group(1)
        page = APIClient().get('/api/outreach/stop/', {'token': token}).data
        # Opening it doesn't stop them: email apps open links themselves. It says whose they are, partly hidden,
        # since whoever the email was forwarded to can open it too.
        self.assertEqual(page, {'name': 'Pat Lee', 'to': 's***@example.com', 'via': 'email', 'stopped': False})
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            res = APIClient().post('/api/outreach/stop/', {'token': token}, format='json')
        self.assertEqual(res.data['stopped'], True)
        self.assertEqual((BlockedSender.objects.get().user, BlockedSender.objects.get().how), (self.mom, 'link'))
        # Sam is told, in case it wasn't them.
        [told] = mail.outbox
        self.assertEqual((told.to, told.subject), (['sam@example.com'], 'You stopped messages from Pat Lee'))
        self.assertIn('someone you forwarded the email to', told.body)
        self.assertIn('https://web.example.com/account/contact-center', told.body)
        # Only once.
        with self.captureOnCommitCallbacks(execute=True):
            APIClient().post('/api/outreach/stop/', {'token': token}, format='json')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(APIClient().post('/api/outreach/stop/', {'token': token + 'x'}, format='json').status_code, 400)
        # Sam isn't sent the next one by email, but still gets them as messages.
        self.assertEqual([p['to'] for p in self.audience().data['players']], [['Ash'], ['Dan'], []])
        self.assertEqual(self.send(subject='Again', text='Hi')['sentTo'], 2)
        self.assertEqual(self.audience(via='message').data['recipients'], 3)
        self.assertEqual((BlockedSender.objects.get().messages, BlockedSender.objects.get().emails), (False, True))

    def test_people_stop_and_restart_coaches_and_organizations_themselves(self):
        club = Organization.objects.create(name='Westside Hoops')
        sam = client_for(self.mom)
        self.send(subject='Summer camp', text='Hi')
        stopped = lambda: any(b['coach'] for b in sam.get('/api/outreach/blocked/').data['blocked'])
        self.assertFalse(stopped())
        sam.post('/api/outreach/blocked/', {'coachId': self.coach.id}, format='json')
        self.assertTrue(stopped())
        res = sam.post('/api/outreach/blocked/', {'organizationId': club.id}, format='json')
        self.assertEqual([b['name'] for b in res.data['blocked']], ['Westside Hoops', 'Pat Lee'])
        # Stopping twice is the same as once.
        sam.post('/api/outreach/blocked/', {'coachId': self.coach.id}, format='json')
        self.assertEqual(BlockedSender.objects.count(), 2)
        coach_block = BlockedSender.objects.get(coach=self.coach)
        self.assertEqual(client_for(self.dad).delete(f'/api/outreach/blocked/{coach_block.id}/').data['blocked'], [])
        self.assertEqual(len(sam.delete(f'/api/outreach/blocked/{coach_block.id}/').data['blocked']), 1)
        self.assertFalse(stopped())
        self.assertEqual(sam.post('/api/outreach/blocked/', {'coachId': self.mom.id}, format='json').status_code, 404)
        # Stopping and starting again are kept, and stopping them again is a new row.
        coach_block.refresh_from_db()
        self.assertEqual(coach_block.how, 'settings')
        self.assertIsNotNone(coach_block.restarted_at)
        sam.post('/api/outreach/blocked/', {'coachId': self.coach.id}, format='json')
        self.assertTrue(stopped())
        self.assertEqual(BlockedSender.objects.filter(coach=self.coach).count(), 2)

    def test_stopping_emails_or_messages_alone(self):
        sam = client_for(self.mom)
        recipients = lambda via: self.audience(via=via).data['recipients']
        sam.post('/api/outreach/blocked/', {'coachId': self.coach.id, 'stopEmails': True}, format='json')
        self.assertEqual((recipients('email'), recipients('message')), (2, 3))
        # Stopping messages too keeps emails stopped.
        sam.post('/api/outreach/blocked/', {'coachId': self.coach.id, 'stopMessages': True}, format='json')
        self.assertEqual((recipients('email'), recipients('message')), (2, 2))
        res = sam.post('/api/outreach/blocked/', {'coachId': self.coach.id, 'stopEmails': False}, format='json')
        self.assertEqual([(b['messages'], b['emails']) for b in res.data['blocked']], [(True, False)])
        self.assertEqual((recipients('email'), recipients('message')), (3, 2))
        # Starting both again leaves nothing stopped, and each change is kept.
        res = sam.post('/api/outreach/blocked/', {'coachId': self.coach.id, 'stopMessages': False}, format='json')
        self.assertEqual(res.data['blocked'], [])
        self.assertEqual(BlockedSender.objects.filter(restarted_at__isnull=False).count(), 3)
        res = sam.post('/api/outreach/blocked/', {'coachId': self.coach.id, 'stopEmails': 'yes'}, format='json')
        self.assertEqual(res.status_code, 400)

    def test_its_own_notification_category(self):
        self.mom.notification_settings = {'email': {'coach_messages': False}}
        self.mom.save()
        self.send(subject='Summer camp', text='Hi')
        self.assertEqual(mail.outbox, [])
        categories = client_for(self.mom).get('/api/auth/notification-settings/').data['categories']
        self.assertIn(('coach_messages', False), [(c['key'], c['email']) for c in categories])
        client_for(self.mom).put('/api/auth/notification-settings/', {'notifications': {'email': {'coach_messages': True}}}, format='json')
        self.send(subject='Again', text='Hi')
        self.assertEqual([e.subject for e in mail.outbox], ['Again'])

    @override_settings(API_URL='https://api.example.com')
    def test_email_apps_unsubscribe_in_one_click(self):
        self.send(subject='Summer camp', text='Hi')
        headers = mail.outbox[0].extra_headers
        self.assertEqual(headers['List-Unsubscribe-Post'], 'List-Unsubscribe=One-Click')
        url = re.fullmatch(r'<(https://api\.example\.com(/api/outreach/stop/\S+/))>', headers['List-Unsubscribe'])
        path = url.group(2)
        # Gmail and Yahoo POST it, with no login and no page to confirm on. Opening it does nothing.
        self.assertEqual(self.client.get(path).status_code, 405)
        self.assertFalse(BlockedSender.objects.exists())
        res = self.client.post(path, 'List-Unsubscribe=One-Click', content_type='application/x-www-form-urlencoded')
        self.assertEqual(res.status_code, 200)
        self.assertEqual((BlockedSender.objects.get().coach, BlockedSender.objects.get().how), (self.coach, 'one_click'))
        self.assertEqual(self.client.post(path.replace('stop/', 'stop/x')).status_code, 400)

    @override_settings(API_URL='')
    def test_no_unsubscribe_header_without_the_apis_address(self):
        self.send(subject='Summer camp', text='Hi')
        self.assertNotIn('List-Unsubscribe', mail.outbox[0].extra_headers)



@override_settings(WEB_APP_URL='https://web.example.com')
class SentAsMessagesTests(TestCase):
    """Marketing messages sent into each person's conversation with the coach in Messages."""

    def setUp(self):
        self.coach = User.objects.create_user('pat@example.com', None, first_name='Pat', last_name='Lee', is_coach=True)
        self.mom = User.objects.create_user(
            'sam@example.com', None, first_name='Sam', is_parent=True, email_verified=True,
            notification_settings={'email': {'messages': True}},
        )
        self.dad = User.objects.create_user('dan@example.com', None, first_name='Dan', is_parent=True)
        self.kim = User.objects.create_user(None, None, first_name='Kim', type=User.Type.YOUTH)
        self.ash = User.objects.create_user('ash@example.com', None, first_name='Ash', is_player=True)
        link(self.mom, self.kim)
        link(self.dad, self.kim)
        coach_team(self.coach, self.kim, self.ash)

    def send(self, user=None, expect=201, **data):
        with self.captureOnCommitCallbacks(execute=True):
            res = client_for(user or self.coach).post('/api/outreach/messages/', {'via': 'message', **data}, format='json')
        self.assertEqual(res.status_code, expect, res.data)
        return res.data

    def conversation_with(self, person):
        return Conversation.objects.get(pair=Conversation.pair_of(self.coach, person))

    def test_each_person_gets_it_in_their_conversation_with_the_coach(self):
        # Pat and Sam already talk.
        with self.captureOnCommitCallbacks(execute=True):
            client_for(self.mom).post('/api/conversations/', {'userId': self.coach.id, 'text': 'Thanks for today'}, format='json')
        mail.outbox.clear()
        sent = self.send(text='Hi {first name}, camp sign-ups are open for {player}.')
        self.assertEqual((sent['via'], sent['subject'], sent['sentTo']), ('message', '', 3))
        self.assertEqual(Conversation.objects.filter(kind='direct').count(), 3)
        message = self.conversation_with(self.mom).messages.last()
        self.assertEqual((message.text, message.sender, message.coach_message_id), ('Hi Sam, camp sign-ups are open for Kim.', self.coach, sent['id']))
        self.assertEqual(self.conversation_with(self.ash).messages.get().text, 'Hi Ash, camp sign-ups are open for you.')
        self.assertFalse(Notification.objects.exists())
        # Sam's email only says it's waiting, and how to stop Pat's Marketing messages.
        [email] = mail.outbox
        conversation = self.conversation_with(self.mom)
        self.assertEqual((email.to, email.subject), (['sam@example.com'], 'Pat Lee sent you a message on EveryGameHQ'))
        self.assertIn(f'Read it and reply: https://web.example.com/messages/{conversation.id}', email.body)
        self.assertIn('To stop messages like this from Pat Lee: https://web.example.com/stop-messages?token=', email.body)
        self.assertNotIn('camp sign-ups', email.body)
        # In the conversation, it says it went to families, and whether Sam stopped them.
        shown = client_for(self.mom).get(f'/api/conversations/{conversation.id}/').data['messages'][-1]
        self.assertEqual(shown['marketing'], {'from': 'Pat Lee', 'organizationId': None, 'sentTo': 3, 'event': None, 'stopped': False})
        # Stopping Pat's emails doesn't stop these.
        client_for(self.mom).post('/api/outreach/blocked/', {'coachId': self.coach.id, 'stopEmails': True}, format='json')
        shown = client_for(self.mom).get(f'/api/conversations/{conversation.id}/').data['messages'][-1]
        self.assertFalse(shown['marketing']['stopped'])
        # The email's stop link stops the ones sent as messages.
        token = re.search(r'token=(\S+)', email.body).group(1)
        self.assertEqual(APIClient().get('/api/outreach/stop/', {'token': token}).data['via'], 'message')
        APIClient().post('/api/outreach/stop/', {'token': token}, format='json')
        shown = client_for(self.mom).get(f'/api/conversations/{conversation.id}/').data['messages'][-1]
        self.assertTrue(shown['marketing']['stopped'])
        self.assertEqual((BlockedSender.objects.stopped().get().messages, BlockedSender.objects.stopped().get().emails), (True, True))
        # Pat can still write to Sam.
        with self.captureOnCommitCallbacks(execute=True):
            res = client_for(self.coach).post(f'/api/conversations/{conversation.id}/messages/', {'text': 'See you Saturday'}, format='json')
        self.assertEqual(res.status_code, 201)

    def test_they_stay_below_conversations_with_answers_until_someone_answers(self):
        other = User.objects.create_user('jo@example.com', None, first_name='Jo', is_parent=True)
        with self.captureOnCommitCallbacks(execute=True):
            client_for(other).post('/api/conversations/', {'userId': self.coach.id, 'text': 'Hello'}, format='json')
        self.send(text='Camp is open.')
        titles = lambda: [
            c['title'] for c in client_for(self.coach).get('/api/conversations/').data['conversations'] if c['kind'] == 'direct'
        ]
        self.assertEqual(titles()[0], 'Jo')
        self.assertEqual(sorted(titles()[1:]), ['Ash', 'Dan', 'Sam'])
        with self.captureOnCommitCallbacks(execute=True):
            client_for(self.mom).post(f'/api/conversations/{self.conversation_with(self.mom).id}/messages/', {'text': 'Yes!'}, format='json')
        self.assertEqual(titles()[:2], ['Sam', 'Jo'])
        # Those who got it see it at the top, as anything new.
        self.assertEqual(client_for(self.dad).get('/api/conversations/').data['conversations'][0]['unread'], 1)

    def test_invites_show_their_event_and_need_no_note(self):
        location = CoachLocation.objects.create(coach=self.coach, name='Gym')
        camp = CoachEvent.objects.create(
            coach=self.coach, location=location, title='Camp', date=timezone.localdate() + timedelta(days=10),
            start=600, end=720, timezone='UTC',
        )
        self.send(eventId=camp.id)
        conversation = self.conversation_with(self.mom)
        shown = client_for(self.mom).get(f'/api/conversations/{conversation.id}/').data['messages'][-1]
        self.assertEqual((shown['text'], shown['marketing']['event']['path']), ('', f'/events/{camp.id}'))
        self.assertTrue(mail.outbox[0].subject.startswith('Pat Lee invited you to Camp'))
        # Nobody's invited twice, by message or email.
        self.assertIn('Nobody to invite', self.send(expect=400, eventId=camp.id, via='email')['error'])

    def test_who_blocked_the_coach_is_left_out_and_who_wont_be_told_is_counted(self):
        audience = lambda: client_for(self.coach).post('/api/outreach/audience/', {'via': 'message'}, format='json').data
        # Sam is emailed about messages; Dan and Ash have no verified email or phone.
        self.assertEqual((audience()['recipients'], audience()['notReached']), (3, 2))
        PushDevice.objects.create(user=self.dad, token='ExponentPushToken[dan]', platform='ios')
        self.assertEqual(audience()['notReached'], 1)
        Block.objects.create(user=self.ash, blocked=self.coach)
        self.assertEqual((audience()['recipients'], audience()['notReached']), (2, 0))
        # Sam muted Pat.
        self.send(text='Hi')
        Member.objects.filter(conversation=self.conversation_with(self.mom), user=self.mom).update(muted=True)
        self.assertEqual(audience()['notReached'], 1)

    def test_only_who_can_message_send_as_messages(self):
        self.assertTrue(client_for(self.coach).get('/api/outreach/builder/').data['canMessage'])
        MessagingBan.objects.create(user=self.coach)
        self.assertIn('stopped you from sending messages', self.send(expect=400, text='Hi')['error'])
        self.assertFalse(client_for(self.coach).get('/api/outreach/builder/').data['canMessage'])
        # Email still works.
        self.send(via='email', subject='Hi', text='Hi')

@override_settings(WEB_APP_URL='https://web.example.com')
class OrganizationConversationsTests(TestCase):
    """An organization's Marketing messages sent in Messages: one conversation per person, shared by its admins."""

    def setUp(self):
        self.club = Organization.objects.create(name='Westside Hoops')
        self.jo = User.objects.create_user('jo@example.com', None, first_name='Jo', last_name='Park')
        self.lou = User.objects.create_user(
            'lou@example.com', None, first_name='Lou', email_verified=True, notification_settings={'email': {'messages': True}},
        )
        for admin in (self.jo, self.lou):
            OrganizationStaff.objects.create(organization=self.club, user=admin, role='admin')
        self.mom = User.objects.create_user(
            'sam@example.com', None, first_name='Sam', is_parent=True, email_verified=True,
            notification_settings={'email': {'messages': True}},
        )
        self.dad = User.objects.create_user('dan@example.com', None, first_name='Dan', is_parent=True)
        self.kim = User.objects.create_user(None, None, first_name='Kim', type=User.Type.YOUTH)
        link(self.mom, self.kim)
        link(self.dad, self.kim)
        team = Team.objects.create(name='Westside 12U', organization=self.club)
        TeamMember.objects.create(team=team, player=self.kim)

    def send(self, user=None, expect=201, **data):
        with self.captureOnCommitCallbacks(execute=True):
            res = client_for(user or self.jo).post(
                '/api/outreach/messages/', {'via': 'message', 'organizationId': self.club.id, **data}, format='json',
            )
        self.assertEqual(res.status_code, expect, res.data)
        return res.data

    def conversation_with(self, person):
        return Conversation.objects.get(kind='organization', organization=self.club, person=person)

    def post(self, user, conversation, text):
        with self.captureOnCommitCallbacks(execute=True):
            return client_for(user).post(f'/api/conversations/{conversation.id}/messages/', {'text': text}, format='json')

    def listed(self, user):
        return [c for c in client_for(user).get('/api/conversations/').data['conversations'] if c['kind'] == 'organization']

    def test_its_admins_share_each_conversation_and_answer_as_the_organization(self):
        self.assertTrue(client_for(self.jo).get('/api/outreach/builder/', {'organizationId': self.club.id}).data['canMessage'])
        self.send(text='Hi {first name}, tryouts are Saturday.')
        conversation = self.conversation_with(self.mom)
        self.assertEqual(conversation.messages.get().sender, self.jo)
        # Sam sees it from the organization.
        [theirs] = self.listed(self.mom)
        self.assertEqual((theirs['title'], theirs['asOrganization'], theirs['unread']), ('Westside Hoops', False, 1))
        self.assertEqual(theirs['lastMessage']['organization']['name'], 'Westside Hoops')
        self.assertEqual(theirs['lastMessage']['marketing']['organizationId'], self.club.id)
        [email] = mail.outbox
        self.assertEqual((email.to, email.subject), (['sam@example.com'], 'Westside Hoops sent you a message on EveryGameHQ'))
        # Lou, the other admin, has both conversations, by who they're with, with nothing new: Jo sent them.
        self.assertEqual(sorted((c['title'], c['asOrganization'], c['unread']) for c in self.listed(self.lou)), [('Dan', True, 0), ('Sam', True, 0)])
        # Sam answers: both admins hear about it.
        mail.outbox.clear()
        self.post(self.mom, conversation, 'We will be there!')
        self.assertEqual([(e.to, e.subject) for e in mail.outbox], [(['lou@example.com'], 'Sam posted to Westside Hoops')])
        self.assertEqual([c['title'] for c in self.listed(self.lou)], ['Sam', 'Dan'])
        self.assertEqual(self.listed(self.lou)[0]['unread'], 1)
        # Lou answers for the organization. Jo isn't told, Sam is.
        mail.outbox.clear()
        self.assertEqual(self.post(self.lou, conversation, 'Great, see you.').status_code, 201)
        self.assertEqual([(e.to, e.subject) for e in mail.outbox], [(['sam@example.com'], 'Westside Hoops sent you a message')])
        shown = client_for(self.mom).get(f'/api/conversations/{conversation.id}/').data['messages']
        self.assertEqual([(m['sender']['firstName'], bool(m['organization'])) for m in shown], [('Jo', True), ('Sam', False), ('Lou', True)])
        # Someone who stops being an admin stops seeing them.
        OrganizationStaff.objects.filter(user=self.jo).delete()
        self.assertEqual(client_for(self.jo).get(f'/api/conversations/{conversation.id}/').status_code, 404)
        self.assertEqual(self.listed(self.jo), [])

    def test_people_block_an_organization(self):
        self.send(text='Tryouts are Saturday.')
        conversation = self.conversation_with(self.mom)
        sam = client_for(self.mom)
        res = sam.post('/api/message-blocks/', {'organizationId': self.club.id}, format='json')
        self.assertEqual(res.data['organizations'][0]['name'], 'Westside Hoops')
        self.assertTrue(sam.get(f'/api/conversations/{conversation.id}/').data['conversation']['blocked'])
        res = self.post(self.lou, conversation, 'Hello?')
        self.assertEqual((res.status_code, res.data['error']), (403, "Sam blocked Westside Hoops, so it can't message them."))
        audience = client_for(self.jo).post('/api/outreach/audience/', {'organizationId': self.club.id, 'via': 'message'}, format='json')
        self.assertEqual(audience.data['players'][0]['to'], ['Dan'])
        # Sam can still write to it, and unblock it.
        self.assertEqual(self.post(self.mom, conversation, 'Sorry, wrong button').status_code, 201)
        self.assertEqual(sam.delete(f'/api/message-blocks/organization/{self.club.id}/').data['organizations'], [])
        self.assertEqual(self.post(self.lou, conversation, 'No problem').status_code, 201)

    def test_staff_see_which_admin_wrote_for_the_organization(self):
        from moderation.views import conversation_json, message_json

        self.send(text='Tryouts are Saturday.')
        message = self.conversation_with(self.mom).messages.get()
        found = message_json(message)
        self.assertEqual((found['sender']['firstName'], found['organization']['name']), ('Jo', 'Westside Hoops'))
        self.assertEqual(conversation_json(message.conversation)['title'], 'Westside Hoops and Sam')

def years_ago(years):
    today = timezone.localdate()
    return today.replace(year=today.year - years) - timedelta(days=1)


@override_settings(WEB_APP_URL='https://web.example.com')
class MarketingTests(TestCase):
    """Choosing who a message is for, filling in their names, drafts, and the weekly limit."""

    def setUp(self):
        self.coach = User.objects.create_user('pat@example.com', None, first_name='Pat', last_name='Lee', is_coach=True)
        self.mom = User.objects.create_user('sam@example.com', None, first_name='Sam', is_parent=True, email_verified=True)
        self.dad = User.objects.create_user('dan@example.com', None, first_name='Dan', is_parent=True)
        self.kim = User.objects.create_user(None, None, first_name='Kim', type=User.Type.YOUTH, birth_date=years_ago(10))
        self.lee = User.objects.create_user(None, None, first_name='Lee', type=User.Type.YOUTH, birth_date=years_ago(14))
        self.max = User.objects.create_user(None, None, first_name='Max', type=User.Type.YOUTH)
        self.ash = User.objects.create_user('ash@example.com', None, first_name='Ash', is_player=True, email_verified=True)
        for child in (self.kim, self.lee, self.max):
            link(self.mom, child)
        link(self.dad, self.kim)
        coach_team(self.coach, self.kim, self.ash, self.max)
        self.clinic = went_to_event(self.coach, self.lee, days_ago=200)
        EventSignup.objects.create(event=self.clinic, person=self.kim, signed_up_by=self.mom)

    def audience(self, **data):
        res = client_for(self.coach).post('/api/outreach/audience/', data, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        return res.data

    def send(self, user=None, expect=201, **data):
        with self.captureOnCommitCallbacks(execute=True):
            res = client_for(user or self.coach).post('/api/outreach/messages/', data, format='json')
        self.assertEqual(res.status_code, expect, res.data)
        return res.data

    def players(self, **filters):
        return [p['player']['firstName'] for p in self.audience(filters=filters)['players']]

    def camp(self, **fields):
        location = CoachLocation.objects.create(coach=self.coach, name='Gym')
        return CoachEvent.objects.create(
            coach=self.coach, location=location, title='Clinic', date=timezone.localdate() + timedelta(days=5),
            start=480, end=600, timezone='UTC', **fields,
        )

    def test_choosing_players_by_age(self):
        self.assertEqual(self.players(), ['Ash', 'Kim', 'Lee', 'Max'])
        self.assertEqual(self.players(minAge=12), ['Lee'])
        self.assertEqual(self.players(maxAge=12), ['Kim'])
        self.assertEqual(self.players(minAge=9, maxAge=14), ['Kim', 'Lee'])
        # Ash and Max have no date of birth: the coach is told, and can include them.
        self.assertEqual(self.audience(filters={'minAge': 9})['noBirthDate'], 2)
        self.assertEqual(self.players(minAge=9, noAge=True), ['Ash', 'Kim', 'Lee', 'Max'])
        res = client_for(self.coach).post('/api/outreach/audience/', {'filters': {'minAge': 15, 'maxAge': 9}}, format='json')
        self.assertEqual(res.data['error'], "The youngest age can't be more than the oldest.")

    def test_choosing_players_who_came_to_an_event_or_youth_or_adults(self):
        self.assertEqual(self.players(eventIds=[self.clinic.id]), ['Kim', 'Lee'])
        self.assertEqual(self.players(players='adults'), ['Ash'])
        self.assertEqual(self.players(players='youth'), ['Kim', 'Lee', 'Max'])
        # Only their own events from the last year.
        other = User.objects.create_user('cy@example.com', None, is_coach=True)
        theirs = went_to_event(other, self.lee, days_ago=3)
        res = client_for(self.coach).post('/api/outreach/audience/', {'filters': {'eventIds': [theirs.id]}}, format='json')
        self.assertEqual(res.data['error'], 'Choose from your events in the last year.')
        builder = client_for(self.coach).get('/api/outreach/builder/').data
        self.assertEqual([e['id'] for e in builder['past']], [self.clinic.id])

    def test_each_person_gets_their_own_names_filled_in(self):
        camp = self.camp()
        text = "Hi {first name},\n\nIt would be great if {player} can come!\n\nHere's a link: {event link}\n\nThanks,\nCoach Pat"
        res = self.audience(eventId=camp.id)
        self.assertEqual(
            [(p['name'], p['fill']['player']) for p in res['people']],
            [('Ash', 'you'), ('Dan', 'Kim'), ('Sam', 'Kim, Lee, and Max')],
        )
        self.assertEqual(res['fill']['event time'], '8:00 AM to 10:00 AM')
        self.send(eventId=camp.id, text=text, adultText='Hi {first name}, hope you can make {event day}!')
        sam = MessageCopy.objects.get(user=self.mom).text
        self.assertEqual(
            sam, f"Hi Sam,\n\nIt would be great if Kim, Lee, and Max can come!\n\nHere's a link: https://web.example.com/events/{camp.id}\n\nThanks,\nCoach Pat",
        )
        ash = MessageCopy.objects.get(user=self.ash).text
        self.assertEqual(ash, f'Hi Ash, hope you can make {camp.date:%A, %B} {camp.date.day}!')
        # The coach sees what they wrote.
        sent = client_for(self.coach).get('/api/outreach/messages/').data['messages'][0]
        self.assertEqual((sent['text'], sent['adultText']), (text, 'Hi {first name}, hope you can make {event day}!'))

    def test_the_coachs_own_link_stays_in_what_they_wrote(self):
        camp = self.camp()
        self.send(eventId=camp.id, filters={'players': 'youth'}, text="Here's a link to the event: {event link}\n\nThanks,\nCoach Pat")
        [email] = mail.outbox
        html = email.alternatives[0][0]
        # What Pat wrote comes before the button, with Pat's link in it, not made into the button.
        written = html.split('See it and sign up', 1)[0]
        self.assertIn(f'a link to the event: <a href="https://web.example.com/events/{camp.id}"', written)
        self.assertIn('Thanks,<br>Coach Pat', written)
        # Sam can reply to Pat in Messages.
        self.assertIn(f'To reply to Pat Lee: https://web.example.com/messages/new?to={self.coach.id}', email.body)

    def test_a_message_replies_to_whoever_sent_it(self):
        self.send(filters={'players': 'adults'}, subject='Summer camp', text='Sign-ups open Monday.')
        [email] = mail.outbox
        self.assertIn(f'Reply to Pat Lee: https://web.example.com/messages/new?to={self.coach.id}', email.body)

    @override_settings(MAILING_ADDRESS='123 Main St, Springfield, IL 62701')
    def test_emails_have_the_mailing_address(self):
        self.send(subject='Summer camp', text='Hi')
        self.assertIn('EveryGameHQ, 123 Main St, Springfield, IL 62701', mail.outbox[0].body)

    def test_fill_ins_are_checked(self):
        self.assertEqual(
            self.send(expect=400, subject='Hi', text='Hi {name}')['error'],
            "There's no fill-in called {name}. Use {first name}, {player}, {event link}, {event day}, or {event time}.",
        )
        self.assertIn('needs an event', self.send(expect=400, subject='Hi', text='See {event link}')['error'])
        # Any case and spacing.
        self.send(subject='Hi', text='Hi {First  Name}')
        self.assertEqual(MessageCopy.objects.get(user=self.mom).text, 'Hi Sam')

    def test_drafts_are_kept_until_sent(self):
        draft = self.send(draft=True, subject='', text='Half written', filters={'minAge': 12})
        self.assertIsNone(draft['sentAt'])
        self.assertFalse(MessageCopy.objects.exists())
        listed = client_for(self.coach).get('/api/outreach/messages/').data
        self.assertEqual(([d['id'] for d in listed['drafts']], listed['messages']), ([draft['id']], []))
        coach = client_for(self.coach)
        res = coach.put(f"/api/outreach/messages/{draft['id']}/", {'draft': True, 'subject': 'Camp', 'text': 'Better', 'filters': {'minAge': 12}}, format='json')
        self.assertEqual(res.data['text'], 'Better')
        # Only its writer sees it.
        self.assertEqual(client_for(self.dad).put(f"/api/outreach/messages/{draft['id']}/", {}, format='json').status_code, 404)
        with self.captureOnCommitCallbacks(execute=True):
            res = coach.put(f"/api/outreach/messages/{draft['id']}/", {'subject': 'Camp', 'text': 'Better', 'filters': {'minAge': 12}}, format='json')
        self.assertEqual((res.status_code, res.data['sentTo']), (201, 1))
        self.assertEqual([c.user for c in MessageCopy.objects.all()], [self.mom])
        # Sent, it isn't a draft anymore.
        self.assertEqual(coach.delete(f"/api/outreach/messages/{draft['id']}/").status_code, 404)
        other = self.send(draft=True, subject='Later', text='')
        self.assertEqual(coach.delete(f"/api/outreach/messages/{other['id']}/").status_code, 204)

    def test_organization_drafts_are_shared_by_its_admins(self):
        club = Organization.objects.create(name='Westside Hoops')
        OrganizationStaff.objects.create(organization=club, user=self.dad, role='admin')
        OrganizationStaff.objects.create(organization=club, user=self.coach, role='admin')
        draft = self.send(organizationId=club.id, draft=True, subject='Tryouts', text='Saturday')
        res = client_for(self.dad).get('/api/outreach/messages/', {'organizationId': club.id}).data
        self.assertEqual([d['id'] for d in res['drafts']], [draft['id']])

    def test_a_week_has_a_limit(self):
        for i in range(5):
            self.send(subject=f'News {i}', text='Hi')
        self.assertEqual(client_for(self.coach).get('/api/outreach/builder/').data['sentThisWeek'], 5)
        self.assertIn('sent 5 messages and invites this week', self.send(expect=400, subject='More', text='Hi')['error'])
        # Drafts don't count, and a week later it's open again.
        self.send(draft=True, subject='More', text='Hi')
        CoachMessage.objects.filter(sent_at__isnull=False).update(sent_at=timezone.now() - timedelta(days=8))
        self.send(subject='More', text='Hi')


class ContactCenterTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('pat@example.com', None, first_name='Pat', last_name='Lee', is_coach=True)
        self.helper = User.objects.create_user('jo@example.com', None, first_name='Jo', is_coach=True)
        self.mom = User.objects.create_user('sam@example.com', None, first_name='Sam', is_parent=True)
        self.kim = User.objects.create_user(None, None, first_name='Kim', type=User.Type.YOUTH)
        link(self.mom, self.kim)

    def contacts(self, user=None):
        res = client_for(user or self.mom).get('/api/outreach/contacts/')
        self.assertEqual(res.status_code, 200)
        return res.data

    def test_coaches_who_coached_your_child_can_message_you_and_see_your_contact_details(self):
        team = coach_team(self.coach, self.kim)
        went_to_event(self.helper, self.kim, days_ago=200)
        res = self.contacts()
        self.assertEqual([p['firstName'] for p in res['players']], ['Kim', 'Sam'])
        pat, jo = [next(s for s in res['senders'] if s['name'] == name) for name in ('Pat Lee', 'Jo')]
        self.assertEqual(pat['players'], [self.kim.id])
        self.assertEqual(pat['teams'], [{'id': team.id, 'name': team.name}])
        # Jo's clinic was months ago: Jo can still send messages, but sees no roster.
        self.assertEqual((jo['players'], jo['teams']), ([self.kim.id], []))
        self.assertIsNone(pat['stopped'])

    def test_coaching_more_than_a_year_ago_doesnt_count(self):
        went_to_event(self.helper, self.kim, days_ago=400)
        self.assertEqual(self.contacts()['senders'], [])

    def test_organizations_that_coached_your_child(self):
        club = Organization.objects.create(name='Westside Hoops')
        location = CoachLocation.objects.create(coach=self.coach, name='Gym')
        event = CoachEvent.objects.create(
            coach=self.coach, organization=club, location=location, title='Camp',
            date=timezone.localdate() - timedelta(days=3), start=0, end=60, timezone='UTC',
        )
        EventSignup.objects.create(event=event, person=self.kim, signed_up_by=self.mom)
        names = {s['name']: s for s in self.contacts()['senders']}
        self.assertEqual(names['Westside Hoops']['organization']['id'], club.id)
        self.assertEqual(names['Westside Hoops']['players'], [self.kim.id])

    def test_stopped_senders_stay_listed_to_start_again(self):
        coach_team(self.coach, self.kim)
        client_for(self.mom).post('/api/outreach/blocked/', {'coachId': self.coach.id, 'stopEmails': True}, format='json')
        [pat] = self.contacts()['senders']
        self.assertEqual((pat['stopped']['messages'], pat['stopped']['emails']), (False, True))
        # After Kim leaves the team and a year goes by, Pat is still listed while stopped.
        TeamMember.objects.filter(player=self.kim).update(left_at=timezone.now() - timedelta(days=400))
        [pat] = self.contacts()['senders']
        self.assertEqual((pat['players'], pat['teams']), ([], []))
        client_for(self.mom).delete(f"/api/outreach/blocked/{pat['stopped']['id']}/")
        self.assertEqual(self.contacts()['senders'], [])

    def test_a_youths_messages_go_to_their_parents(self):
        coach_team(self.coach, self.kim)
        self.assertEqual(self.contacts(self.kim)['senders'], [])

    def test_an_adult_players_own_coaches(self):
        ash = User.objects.create_user('ash@example.com', None, first_name='Ash', is_player=True)
        coach_team(self.coach, ash)
        [pat] = self.contacts(ash)['senders']
        self.assertEqual(pat['players'], [ash.id])
        # Ash's parent doesn't get Ash's messages.
        link(self.mom, ash)
        self.assertEqual(self.contacts()['senders'], [])

    def test_league_admins_see_your_contact_details(self):
        from datetime import date

        from leagues.models import League

        club = Organization.objects.create(name='Westside Hoops')
        league = League.objects.create(organization=club, name='Westside Hoops League', slug='westside')
        season = league.seasons.create(name='Winter', start_date=date(2027, 1, 9), end_date=date(2027, 3, 20), age_cutoff=date(2026, 8, 31))
        team = Team.objects.create(name='Blue', league=league, division=season.divisions.create(name='U12'), announced_at=timezone.now())
        TeamStaff.objects.create(team=team, user=self.coach, role='head_coach')
        TeamMember.objects.create(team=team, player=self.kim)
        res = self.contacts()
        self.assertEqual(res['leagues'], [{'slug': 'westside', 'name': 'Westside Hoops League', 'players': [self.kim.id]}])
        names = {s['name']: s for s in res['senders']}
        self.assertEqual(names['Pat Lee']['teams'], [{'id': team.id, 'name': 'Blue'}])
        # The league's organization coached Kim too.
        self.assertEqual(names['Westside Hoops']['players'], [self.kim.id])
