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

from .models import CoachEvent, CoachLocation, EventSeries, EventSignup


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
        Link.objects.create(manager=self.parent, member=self.kim, updated_at=timezone.now(), version=next_version())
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
        off = {'email': {'event_changes': False}, 'text': {'event_changes': False}}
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
        # Kim is told too: that Sam signed them up, and everything after.
        kinds = [n['kind'] for n in client_for(self.kim).get('/api/notifications/').data['notifications']]
        self.assertEqual(sorted(set(kinds)), ['event_canceled', 'event_changed', 'event_restored', 'event_signed_up'])

    def cancel_spot(self, event, by):
        signup = EventSignup.objects.get(event=event)
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            res = client_for(by).delete(f'/api/events/{event.id}/signups/{signup.id}/')
        self.assertEqual(res.status_code, 204)

    def told_spot(self):
        return {n.user for n in Notification.objects.filter(kind='event_spot_canceled')}

    def test_someone_is_told_when_their_spot_is_canceled_for_them(self, twilio):
        self.kim.email, self.kim.email_verified, self.kim.can_rsvp = 'kim@example.com', True, True
        self.kim.save()
        # Within 24 hours, so it's texted too.
        starts = (timezone.now().astimezone(ZoneInfo('America/Denver')) + timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)
        park = CoachLocation.objects.create(coach=self.coach, name='Roxbury Park')
        event = CoachEvent.objects.create(
            coach=self.coach, location=park, title='Skills Clinic', date=starts.date(), start=starts.hour * 60,
            end=starts.hour * 60 + 30, timezone='America/Denver',
        )
        sign_up = lambda by: EventSignup.objects.create(event=event, person=self.kim, signed_up_by=by)
        gran = User.objects.create_user('gran@example.com', None, first_name='Gran', is_parent=True, email_verified=True)
        Link.objects.create(manager=gran, member=self.kim, updated_at=timezone.now(), version=next_version())
        # A parent canceling it: Kim and the other parent are told.
        sign_up(self.parent)
        self.cancel_spot(event, self.parent)
        self.assertEqual(self.told_spot(), {self.kim, gran})
        [email] = [m for m in mail.outbox if 'your spot' in m.subject]
        self.assertEqual(email.to, ['kim@example.com'])
        self.assertIn('Sam canceled your spot in Skills Clinic', email.body)
        twilio.assert_not_called()
        note = client_for(self.kim).get('/api/notifications/').data['notifications'][0]
        self.assertEqual((note['kind'], note['canceledSignup']['canceledBy'], note['series']), ('event_spot_canceled', 'Sam', None))
        self.assertIn("Sam canceled Kim's spot in Skills Clinic", next(m.body for m in mail.outbox if m.to == ['gran@example.com']))
        # The coach: Kim and her parents are told, and it's texted to the parent, whose phone is verified.
        Notification.objects.all().delete()
        sign_up(self.parent)
        self.cancel_spot(event, self.coach)
        self.assertEqual(self.told_spot(), {self.kim, self.parent, gran})
        self.assertEqual({m.to[0]: m.subject.split(' on ')[0] for m in mail.outbox}, {
            'kim@example.com': 'Canceled: your spot in Skills Clinic', 'sam@example.com': "Canceled: Kim's spot in Skills Clinic",
            'gran@example.com': "Canceled: Kim's spot in Skills Clinic",
        })
        self.assertIn("Pat canceled Kim's spot in Skills Clinic", twilio.call_args.args[1])
        # Kim canceling it: her parents are told.
        Notification.objects.all().delete()
        sign_up(self.kim)
        self.cancel_spot(event, self.kim)
        self.assertEqual(self.told_spot(), {self.parent, gran})
        [email] = [m for m in mail.outbox if m.to == ['gran@example.com']]
        self.assertTrue(email.subject.startswith("Canceled: Kim's spot in Skills Clinic"))
        self.assertIn('Kim canceled their spot in Skills Clinic', email.body)
        # A parent who coaches the event is told as its coach, and not twice.
        Notification.objects.all().delete()
        Link.objects.create(manager=self.coach, member=self.kim, updated_at=timezone.now(), version=next_version())
        sign_up(self.kim)
        self.cancel_spot(event, self.kim)
        self.assertEqual([n.kind for n in Notification.objects.filter(user=self.coach)], ['event_signup_canceled'])
        Notification.objects.all().delete()
        # Nobody's told about a spot in an event that's canceled already.
        sign_up(self.parent)
        CoachEvent.objects.update(canceled_at=timezone.now())
        self.cancel_spot(event, self.parent)
        self.assertEqual(self.told_spot(), set())

    def test_a_spot_in_a_whole_series_is_told_once(self, twilio):
        today = timezone.localdate()
        series = EventSeries.objects.create(every='day', until=today + timedelta(days=4), signup='all')
        park = CoachLocation.objects.create(coach=self.coach, name='Roxbury Park')
        for days in (-3, 3, 4):
            made = CoachEvent.objects.create(
                coach=self.coach, location=park, title='Camp', date=today + timedelta(days=days), start=600, end=660,
                timezone='America/Denver', series=series,
            )
            EventSignup.objects.create(event=made, person=self.kim, signed_up_by=self.parent)
        last = EventSignup.objects.get(event=made)
        with self.captureOnCommitCallbacks(execute=True):
            client_for(self.coach).delete(f'/api/events/{made.id}/signups/{last.id}/')
        note = Notification.objects.get(user=self.kim, kind='event_spot_canceled')
        self.assertEqual((note.coach_event.date, note.event_series), (today + timedelta(days=3), series))
        [email] = mail.outbox
        self.assertIn('and every date after it.', email.body)

    def test_youth_are_told_about_changes_and_cancellations(self, twilio):
        self.kim.email, self.kim.email_verified = 'kim@example.com', True
        self.kim.save()
        event = self.add(timezone.localdate() + timedelta(days=5))
        # New team events are for their parents.
        self.assertFalse(Notification.objects.filter(user=self.kim).exists())
        self.change(event, start=16 * 60)
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ['kim@example.com', 'sam@example.com'])
        # Their parents choose whether they're emailed.
        off = {'notifications': {'email': {'event_changes': False}}}
        res = client_for(self.parent).put(f'/api/auth/youth/{self.kim.id}/notification-settings/', off, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            client_for(self.coach).delete(f'/api/team-events/{event["id"]}/')
        self.assertEqual([m.to[0] for m in mail.outbox], ['sam@example.com'])
        kinds = Notification.objects.filter(user=self.kim).values_list('kind', flat=True)
        self.assertEqual(list(kinds), ['team_event_canceled', 'team_event_changed'])
