import re
from datetime import timedelta

from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Link, Notification, User
from accounts.test_coaching import coach_team, went_to_event
from organizations.models import Organization, OrganizationStaff
from scheduling.models import CoachEvent, CoachLocation, EventSignup
from sync.models import next_version
from teams.models import Team, TeamMember

from .models import BlockedSender, CoachMessage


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
        return client_for(user or self.coach).get('/api/outreach/audience/', params)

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

    def test_a_message_goes_once_to_each_parent_and_adult_player_never_to_youth(self):
        sent = self.send(subject='Summer camp', text='Sign-ups open Monday.')
        self.assertEqual((sent['sentTo'], sent['from']['name'], sent['from']['coach']['id']), (3, 'Pat Lee', self.coach.id))
        notes = Notification.objects.filter(kind='coach_message')
        self.assertEqual(sorted(n.user.first_name for n in notes), ['Ash', 'Dan', 'Sam'])
        note = client_for(self.mom).get('/api/notifications/').data['notifications'][0]
        self.assertEqual((note['kind'], note['coachMessage']['subject'], note['coachMessage']['text']), ('coach_message', 'Summer camp', 'Sign-ups open Monday.'))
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
        note = client_for(self.mom).get('/api/notifications/').data['notifications'][0]
        self.assertEqual((note['kind'], note['coachMessage']['event']['path']), ('event_invite', f'/events/{camp.id}'))
        [email] = mail.outbox
        self.assertTrue(email.subject.startswith('Pat Lee invited you to Camp on '))
        self.assertIn(f'See it and sign up: https://web.example.com/events/{camp.id}', email.body)
        self.assertIn('Bring water.', email.body)
        # Nobody's invited twice.
        self.assertIn('Nobody to invite', self.send(expect=400, eventId=camp.id)['error'])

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
        self.assertEqual(page, {'name': 'Pat Lee', 'to': 's***@example.com', 'stopped': False})
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            res = APIClient().post('/api/outreach/stop/', {'token': token}, format='json')
        self.assertEqual(res.data['stopped'], True)
        self.assertEqual((BlockedSender.objects.get().user, BlockedSender.objects.get().how), (self.mom, 'link'))
        # Sam is told, in case it wasn't them.
        [told] = mail.outbox
        self.assertEqual((told.to, told.subject), (['sam@example.com'], 'You stopped messages from Pat Lee'))
        self.assertIn('someone you forwarded the email to', told.body)
        self.assertIn('https://web.example.com/account/notifications', told.body)
        # Only once.
        with self.captureOnCommitCallbacks(execute=True):
            APIClient().post('/api/outreach/stop/', {'token': token}, format='json')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(APIClient().post('/api/outreach/stop/', {'token': token + 'x'}, format='json').status_code, 400)
        # Sam isn't sent the next one.
        self.assertEqual([p['to'] for p in self.audience().data['players']], [['Ash'], ['Dan'], []])
        self.assertEqual(self.send(subject='Again', text='Hi')['sentTo'], 2)

    def test_people_stop_and_restart_coaches_and_organizations_themselves(self):
        club = Organization.objects.create(name='Westside Hoops')
        sam = client_for(self.mom)
        self.send(subject='Summer camp', text='Hi')
        stopped = lambda: sam.get('/api/notifications/').data['notifications'][0]['coachMessage']['stopped']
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

    def test_its_own_notification_category(self):
        self.mom.notification_settings = {'email': {'coach_messages': 'off'}}
        self.mom.save()
        self.send(subject='Summer camp', text='Hi')
        self.assertEqual(mail.outbox, [])
        categories = client_for(self.mom).get('/api/auth/notification-settings/').data['categories']
        self.assertIn(('coach_messages', 'off'), [(c['key'], c['email']) for c in categories])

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
