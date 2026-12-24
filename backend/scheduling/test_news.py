from datetime import date, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Link, Notification, SentText, User
from sync.models import next_version
from teams.models import Team, TeamMember, TeamStaff

from .models import CoachEvent


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@override_settings(WEB_APP_URL='https://web.example.com', TWILIO_ACCOUNT_SID='AC1', TWILIO_FROM='+15550000000')
@patch('accounts.sms.send_through_twilio')
class EventNewsTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('pat@example.com', None, first_name='Pat', is_coach=True, email_verified=True)
        self.parent = User.objects.create_user(
            'sam@example.com', None, first_name='Sam', is_parent=True, email_verified=True,
            phone='+15551234567', phone_verified=True, timezone='America/Denver',
            # Texts aren't held for the night here; accounts/test_notify.py tests silent hours.
            silent_hours=None,
        )
        # Hasn't verified their email, so isn't sent anything there.
        self.unverified = User.objects.create_user('lee@example.com', None, first_name='Lee', is_player=True)
        self.kim = User.objects.create_user(None, None, first_name='Kim', type=User.Type.YOUTH, birth_date=date(2015, 5, 1))
        Link.objects.create(manager=self.parent, member=self.kim, role=Link.Role.PARENT, updated_at=timezone.now(), version=next_version())
        self.team = Team.objects.create(name='Westside', created_by=self.coach, timezone='America/Denver')
        TeamStaff.objects.create(team=self.team, user=self.coach, role='head_coach')
        for player in (self.kim, self.unverified):
            TeamMember.objects.create(team=self.team, player=player)

    def add(self, day, **fields):
        body = {'kind': 'practice', 'date': day.isoformat(), 'start': 17 * 60, 'end': 18 * 60 + 30, 'locationName': 'Lincoln Gym'} | fields
        with self.captureOnCommitCallbacks(execute=True):
            res = client_for(self.coach).post(f'/api/teams/{self.team.id}/events/', body, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        return body | {'id': res.data['events'][0]['id']}

    def change(self, event, **fields):
        with self.captureOnCommitCallbacks(execute=True):
            res = client_for(self.coach).put(f'/api/team-events/{event["id"]}/', event | fields, format='json')
        self.assertEqual(res.status_code, 200, res.data)

    def test_a_change_is_emailed_and_texted_only_when_soon(self, twilio):
        event = self.add(timezone.localdate() + timedelta(days=5))
        # Adding it is only on Notifications.
        self.assertEqual(len(mail.outbox), 0)
        self.change(event, start=16 * 60, locationName='Roxbury Park', address='471 S Roxbury Dr')
        [email] = mail.outbox
        self.assertEqual(email.to, ['sam@example.com'])
        self.assertTrue(email.subject.startswith('Changed: Westside Practice on '))
        self.assertIn("It's now", email.body)
        self.assertIn('4:00 PM to 6:30 PM at Roxbury Park (471 S Roxbury Dr)', email.body)
        self.assertIn('It was', email.body)
        self.assertIn('5:00 PM to 6:30 PM at Lincoln Gym', email.body)
        self.assertIn(f'https://web.example.com/team-event/{event["id"]}', email.body)
        self.assertIn('https://web.example.com/account/notifications', email.body)
        # Five days off isn't soon enough to text.
        twilio.assert_not_called()
        # Changing the opponent or notes isn't news by email, though changing what it's called is on Notifications.
        self.change(event, start=16 * 60, locationName='Roxbury Park', address='471 S Roxbury Dr', notes='Bring water', kind='other', title='Scrimmage')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(Notification.objects.filter(user=self.parent, kind='team_event_changed').count(), 2)

    def test_canceling_soon_is_texted_too(self, twilio):
        # An hour or two from now where the team plays, so it's within 24 hours whatever time the test runs.
        starts = (timezone.now().astimezone(ZoneInfo('America/Denver')) + timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)
        event = self.add(starts.date(), start=starts.hour * 60, end=starts.hour * 60 + 30)
        with self.captureOnCommitCallbacks(execute=True):
            client_for(self.coach).delete(f'/api/team-events/{event["id"]}/')
        [email] = mail.outbox
        self.assertTrue(email.subject.startswith('Canceled: Westside Practice on '))
        twilio.assert_called_once()
        to, body = twilio.call_args.args
        self.assertEqual(to, '+15551234567')
        self.assertIn('Westside canceled Practice', body)
        self.assertIn(starts.strftime('%-I:%M %p'), body)
        self.assertTrue(body.endswith('Reply STOP to opt out.'))
        self.assertEqual(SentText.objects.get().text_type, 'event_news')

    def test_turning_them_off(self, twilio):
        off = {'email': {'event_changes': 'off'}, 'text': {'event_changes': False}}
        res = client_for(self.parent).put('/api/auth/notification-settings/', {'notifications': off}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertIn(
            'Choose whether',
            client_for(self.parent).put('/api/auth/notification-settings/', {'notifications': {'text': {'event_changes': 'no'}}}, format='json').data['error'],
        )
        event = self.add(timezone.localdate() + timedelta(days=1))
        with self.captureOnCommitCallbacks(execute=True):
            client_for(self.coach).delete(f'/api/team-events/{event["id"]}/')
        self.assertEqual(len(mail.outbox), 0)
        twilio.assert_not_called()
        # They're still told on Notifications.
        self.assertEqual(Notification.objects.filter(user=self.parent, kind='team_event_canceled').count(), 1)

    def test_coach_events_tell_who_signed_up(self, twilio):
        location = client_for(self.coach).post('/api/locations/', {'name': 'Roxbury Park', 'address': '471 S Roxbury Dr'}, format='json').data['id']
        body = {'title': 'Skills Clinic', 'date': '2099-06-15', 'start': 840, 'end': 960, 'locationId': location}
        event = client_for(self.coach).post('/api/events/', body, format='json').data
        client_for(self.parent).post(f'/api/events/{event["id"]}/signups/', {'personId': self.kim.id}, format='json')

        def put(**fields):
            with self.captureOnCommitCallbacks(execute=True):
                res = client_for(self.coach).put(f'/api/events/{event["id"]}/', body | fields, format='json')
            self.assertEqual(res.status_code, 200, res.data)

        # A new description isn't news.
        put(description='Bring a ball')
        self.assertEqual(len(mail.outbox), 0)
        put(start=900, end=1020)
        [email] = mail.outbox
        self.assertEqual(email.subject, 'Changed: Pat Skills Clinic on Mon, Jun 15')
        self.assertIn('It was Mon, Jun 15, 2:00 PM to 4:00 PM', email.body)
        note = client_for(self.parent).get('/api/notifications/').data['notifications'][0]
        self.assertEqual((note['kind'], note['coachEvent']['end'], note['coachEvent']['locationName']), ('event_changed', 1020, 'Roxbury Park'))
        with self.captureOnCommitCallbacks(execute=True):
            client_for(self.coach).post(f'/api/events/{event["id"]}/cancel/')
        self.assertTrue(mail.outbox[1].subject.startswith('Canceled: Pat Skills Clinic'))
        with self.captureOnCommitCallbacks(execute=True):
            client_for(self.coach).post(f'/api/events/{event["id"]}/restore/')
        self.assertTrue(mail.outbox[2].subject.startswith('Back on: Pat Skills Clinic'))
        twilio.assert_not_called()
        self.assertEqual(CoachEvent.objects.get().canceled, False)
