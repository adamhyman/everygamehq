from datetime import date, datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from sync.models import next_version
from teams.models import Team, TeamMember, TeamStaff

from . import notify, push
from .models import CoachRequest, Link, Notification, PendingDelivery, PushDevice, User, default_silent_hours

DENVER = ZoneInfo('America/Denver')


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def at(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=DENVER)


class CategoryTests(TestCase):
    def test_every_kind_of_notification_is_in_one_category(self):
        kinds = [kind for c in notify.CATEGORIES for kind in c.kinds]
        self.assertEqual(len(kinds), len(set(kinds)))
        self.assertEqual(set(kinds), set(Notification.Kind))


class SilentHoursTests(TestCase):
    def setUp(self):
        # 9 PM to 7 AM, and 11 PM to 9 AM on Friday and Saturday nights. Dec 25, 2026 is a Friday.
        self.user = User(timezone='America/Denver', silent_hours={
            'start': 21 * 60, 'end': 7 * 60, 'weekend': {'start': 23 * 60, 'end': 9 * 60}, 'urgent': True,
        })

    def test_overnight(self):
        self.assertEqual(notify.silent_until(self.user, at(23, 22)), at(24, 7))
        self.assertEqual(notify.silent_until(self.user, at(24, 6, 59)), at(24, 7))
        self.assertIsNone(notify.silent_until(self.user, at(24, 7)))
        self.assertIsNone(notify.silent_until(self.user, at(24, 20, 59)))

    def test_friday_and_saturday_nights_use_the_weekend_times(self):
        self.assertIsNone(notify.silent_until(self.user, at(25, 22)))
        self.assertEqual(notify.silent_until(self.user, at(25, 23, 30)), at(26, 9))
        self.assertEqual(notify.silent_until(self.user, at(26, 8)), at(26, 9))
        # Sunday night is a school night again.
        self.assertEqual(notify.silent_until(self.user, at(27, 21, 30)), at(28, 7))

    def test_hours_within_one_day_and_none(self):
        self.user.silent_hours = {'start': 13 * 60, 'end': 15 * 60, 'weekend': None, 'urgent': True}
        self.assertEqual(notify.silent_until(self.user, at(23, 14)), at(23, 15))
        self.assertIsNone(notify.silent_until(self.user, at(23, 16)))
        self.user.silent_hours = None
        self.assertIsNone(notify.silent_until(self.user, at(23, 3)))

    def test_the_daily_summary_goes_out_at_six_where_they_live(self):
        self.assertEqual(notify.next_digest(self.user, at(23, 9)), at(23, 18))
        self.assertEqual(notify.next_digest(self.user, at(23, 18)), at(24, 18))

    def test_parsing(self):
        self.assertIsNone(notify.parse_silent_hours(None))
        self.assertEqual(
            notify.parse_silent_hours({'start': 1260, 'end': 420}),
            {'start': 1260, 'end': 420, 'weekend': None, 'urgent': True},
        )
        for bad in ({'start': 1260, 'end': 1260}, {'start': 1440, 'end': 420}, {'start': '9', 'end': 420}, {'start': 1, 'end': 2, 'urgent': 'yes'}, []):
            with self.assertRaises(Exception):
                notify.parse_silent_hours(bad)


class SettingsTests(TestCase):
    def setUp(self):
        self.parent = User.objects.create_user('sam@example.com', None, first_name='Sam', is_parent=True, email_verified=True)
        self.coach = User.objects.create_user('pat@example.com', None, first_name='Pat', is_coach=True)
        self.kim = User.objects.create_user(None, None, first_name='Kim', type=User.Type.YOUTH, birth_date=date(2012, 5, 1))
        for manager, role in ((self.parent, Link.Role.PARENT), (self.coach, Link.Role.COACH)):
            Link.objects.create(manager=manager, member=self.kim, role=role, updated_at=timezone.now(), version=next_version())

    def test_defaults_and_changing_them(self):
        res = client_for(self.parent).get('/api/auth/notification-settings/')
        chosen = {c['key']: (c['email'], c['text']) for c in res.data['categories']}
        self.assertEqual(chosen['event_changes'], ('now', True))
        self.assertEqual(chosen['answers'], ('now', None))
        self.assertEqual(chosen['coaching'], ('off', None))
        self.assertEqual(res.data['silentHours'], {'start': 1260, 'end': 420, 'weekend': None, 'urgent': True})
        self.assertTrue(res.data['canChange'])

        res = client_for(self.parent).put('/api/auth/notification-settings/', {
            'notifications': {'email': {'answers': 'digest'}}, 'silentHours': None,
        }, format='json')
        chosen = {c['key']: c['email'] for c in res.data['categories']}
        self.assertEqual((chosen['answers'], chosen['event_changes']), ('digest', 'now'))
        self.assertIsNone(res.data['silentHours'])
        # Changing one keeps the rest.
        client_for(self.parent).put('/api/auth/notification-settings/', {'notifications': {'email': {'photos': 'now'}}}, format='json')
        self.parent.refresh_from_db()
        self.assertEqual(self.parent.notification_settings['email'], {'answers': 'digest', 'photos': 'now'})

        for bad in ({'email': {'answers': 'sometimes'}}, {'email': {'nope': 'now'}}, {'text': {'answers': True}}):
            res = client_for(self.parent).put('/api/auth/notification-settings/', {'notifications': bad}, format='json')
            self.assertEqual(res.status_code, 400)

    def test_parents_choose_for_their_children(self):
        path = f'/api/auth/youth/{self.kim.id}/notification-settings/'
        res = client_for(self.parent).put(path, {'silentHours': {'start': 20 * 60, 'end': 7 * 60}}, format='json')
        self.assertEqual((res.status_code, res.data['silentHours']['start']), (200, 1200))
        # Their child sees them but can't change them.
        self.kim.refresh_from_db()
        res = client_for(self.kim).get('/api/auth/notification-settings/')
        self.assertEqual((res.data['silentHours']['start'], res.data['canChange']), (1200, False))
        res = client_for(self.kim).put('/api/auth/notification-settings/', {'silentHours': None}, format='json')
        self.assertEqual(res.status_code, 403)
        # Their coach can't see them.
        self.assertEqual(client_for(self.coach).get(path).status_code, 404)


@override_settings(WEB_APP_URL='https://web.example.com')
class EmailTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user(
            'pat@example.com', None, first_name='Pat', last_name='Lee', is_coach=True, email_verified=True,
            timezone='America/Denver',
        )
        self.parent = User.objects.create_user('sam@example.com', None, first_name='Sam', last_name='Cho', is_parent=True, email_verified=True)
        self.kim = User.objects.create_user(None, None, first_name='Kim', last_name='Cho', type=User.Type.YOUTH, birth_date=date(2015, 5, 1))

    def ask(self):
        """Sam asks Pat to coach Kim, which Pat answers on Notifications."""
        request = CoachRequest.objects.create(coach=self.coach, youth=self.kim, requested_by=self.parent)
        with self.captureOnCommitCallbacks(execute=True):
            Notification.objects.create(user=self.coach, kind=Notification.Kind.COACH_REQUEST, coach_request=request)
        return request

    def test_requests_are_emailed_right_away(self):
        self.ask()
        [email] = mail.outbox
        self.assertEqual(email.to, ['pat@example.com'])
        self.assertEqual(email.subject, 'Sam Cho asked you to coach their child Kim Cho.')
        self.assertIn('https://web.example.com/notifications', email.body)
        self.assertIn('needs your answer', email.body)
        self.assertIn('https://web.example.com/account/notifications', email.body)

    def test_categories_that_are_off_and_unverified_emails_get_nothing(self):
        request = self.ask()
        mail.outbox.clear()
        request.status = 'accepted'
        request.save()
        # Answers to what you asked aren't emailed unless you choose to be.
        with self.captureOnCommitCallbacks(execute=True):
            Notification.objects.create(user=self.parent, kind=Notification.Kind.COACH_REQUEST_ANSWERED, coach_request=request)
        self.assertEqual(len(mail.outbox), 0)
        self.parent.notification_settings = {'email': {'family': 'now'}}
        self.parent.email_verified = False
        self.parent.save()
        with self.captureOnCommitCallbacks(execute=True):
            Notification.objects.create(user=self.parent, kind=Notification.Kind.COACH_REQUEST_ANSWERED, coach_request=request)
        self.assertEqual(len(mail.outbox), 0)

    def test_the_daily_summary(self):
        self.coach.notification_settings = {'email': {'answers': 'digest'}}
        self.coach.save()
        request = self.ask()
        self.assertEqual(len(mail.outbox), 0)
        waiting = PendingDelivery.objects.filter(user=self.coach)
        self.assertEqual(waiting.count(), 1)
        due = waiting.first().send_at
        self.assertEqual((due.astimezone(DENVER).hour, due.astimezone(DENVER).minute), (18, 0))

        # Nothing goes out before six.
        self.assertEqual(notify.send_due(due - timedelta(minutes=1)), (0, 0))
        self.assertEqual(notify.send_due(due), (0, 1))
        [email] = mail.outbox
        self.assertEqual(email.to, ['pat@example.com'])
        self.assertTrue(email.subject.startswith('Your EveryGameHQ summary for '))
        self.assertIn('Needs your answer\n- Sam Cho asked you to coach their child Kim Cho.\n  https://web.example.com/notifications', email.body)
        self.assertFalse(PendingDelivery.objects.exists())

        # A request answered before the summary goes out is left out of it, and a summary with nothing left isn't sent.
        request.status = 'accepted'
        request.save()
        another = User.objects.create_user(None, None, first_name='Ana', type=User.Type.YOUTH, birth_date=date(2015, 5, 1))
        later = CoachRequest.objects.create(coach=self.coach, youth=another, requested_by=self.parent)
        with self.captureOnCommitCallbacks(execute=True):
            Notification.objects.create(user=self.coach, kind=Notification.Kind.COACH_REQUEST, coach_request=later)
        later.status = 'denied'
        later.save()
        self.assertEqual(notify.send_due(PendingDelivery.objects.get().send_at), (0, 0))
        self.assertEqual(len(mail.outbox), 1)


    def test_new_team_events_in_the_summary(self):
        Link.objects.create(manager=self.parent, member=self.kim, role=Link.Role.PARENT, updated_at=timezone.now(), version=next_version())
        self.parent.notification_settings = {'email': {'new_events': 'digest'}}
        self.parent.save()
        team = Team.objects.create(name='Westside', created_by=self.coach, timezone='America/Denver')
        TeamStaff.objects.create(team=team, user=self.coach, role='head_coach')
        TeamMember.objects.create(team=team, player=self.kim)
        with self.captureOnCommitCallbacks(execute=True):
            res = client_for(self.coach).post(f'/api/teams/{team.id}/events/', {
                'kind': 'practice', 'date': '2099-06-15', 'start': 17 * 60, 'end': 18 * 60, 'locationName': 'Lincoln Gym',
            }, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(len(mail.outbox), 0)
        notify.send_due(PendingDelivery.objects.get().send_at)
        [email] = mail.outbox
        self.assertEqual(email.to, ['sam@example.com'])
        self.assertIn('New events\n- Westside added Practice: Mon, Jun 15 at 5:00 PM.', email.body)
        self.assertIn(f'https://web.example.com/team-event/{res.data["events"][0]["id"]}', email.body)


@override_settings(WEB_APP_URL='https://web.example.com', TWILIO_ACCOUNT_SID='AC1', TWILIO_FROM='+15550000000')
@patch('accounts.sms.send_through_twilio')
class HeldTextTests(TestCase):
    def setUp(self):
        self.parent = User.objects.create_user(
            'sam@example.com', None, first_name='Sam', is_parent=True, phone='+15551234567', phone_verified=True,
            timezone='America/Denver',
        )
        self.now = timezone.now()
        self.until = self.now + timedelta(hours=8)

    def tell(self, starts_in):
        with patch('accounts.notify.silent_until', return_value=self.until):
            notify.deliver(
                self.parent, notify.EVENT_CHANGES, subject='Canceled', body='Canceled.', line='Canceled',
                text='EveryGameHQ: Westside canceled Practice.', starts_at=self.now + starts_in,
            )

    def test_texts_wait_until_silent_hours_end(self, twilio):
        self.tell(timedelta(hours=20))
        twilio.assert_not_called()
        held = PendingDelivery.objects.get()
        self.assertEqual((held.kind, held.send_at), ('text', self.until))
        self.assertEqual(notify.send_due(self.until), (1, 0))
        self.assertEqual(twilio.call_args.args, ('+15551234567', 'EveryGameHQ: Westside canceled Practice.'))

    def test_news_about_an_event_before_morning_is_sent_now_unless_they_say_it_can_wait(self, twilio):
        # Starts an hour after silent hours end.
        self.tell(timedelta(hours=9))
        twilio.assert_called_once()
        self.parent.silent_hours = default_silent_hours() | {'urgent': False}
        self.parent.save()
        self.tell(timedelta(hours=9))
        twilio.assert_called_once()
        self.assertEqual(PendingDelivery.objects.count(), 1)

    def test_a_held_text_about_an_event_that_has_started_is_dropped(self, twilio):
        self.parent.silent_hours = default_silent_hours() | {'urgent': False}
        self.parent.save()
        self.tell(timedelta(hours=7))
        self.assertEqual(notify.send_due(self.until), (0, 0))
        twilio.assert_not_called()
        self.assertFalse(PendingDelivery.objects.exists())

    def test_turning_texts_off_after_one_is_held(self, twilio):
        self.tell(timedelta(hours=20))
        self.parent.notification_settings = {'text': {'event_changes': False}}
        self.parent.save()
        self.assertEqual(notify.send_due(self.until), (0, 0))
        twilio.assert_not_called()


TOKEN = 'ExponentPushToken[abc123]'


@override_settings(WEB_APP_URL='https://web.example.com')
class PushTests(TestCase):
    def setUp(self):
        push.outbox.clear()
        self.coach = User.objects.create_user('pat@example.com', None, first_name='Pat', last_name='Lee', is_coach=True)
        self.parent = User.objects.create_user('sam@example.com', None, first_name='Sam', last_name='Cho', is_parent=True)
        self.kim = User.objects.create_user(None, None, first_name='Kim', last_name='Cho', type=User.Type.YOUTH, birth_date=date(2015, 5, 1))
        self.assertEqual(client_for(self.coach).post('/api/auth/push-devices/', {'token': TOKEN, 'platform': 'ios'}).status_code, 204)

    def ask(self):
        request = CoachRequest.objects.create(coach=self.coach, youth=self.kim, requested_by=self.parent)
        with self.captureOnCommitCallbacks(execute=True):
            Notification.objects.create(user=self.coach, kind=Notification.Kind.COACH_REQUEST, coach_request=request)

    def test_notifications_are_pushed_even_without_a_verified_email(self):
        self.coach.silent_hours = None
        self.coach.save()
        self.ask()
        self.assertEqual(len(mail.outbox), 0)
        [sent] = push.outbox
        self.assertEqual(sent['to'], TOKEN)
        self.assertEqual(sent['body'], 'Sam Cho asked you to coach their child Kim Cho.')
        self.assertEqual(sent['data'], {'path': '/notifications'})
        self.assertEqual(sent['sound'], 'default')

    def test_turning_a_category_off(self):
        res = client_for(self.coach).put(
            '/api/auth/notification-settings/', {'notifications': {'push': {'answers': False}}}, format='json',
        )
        answers = next(c for c in res.data['categories'] if c['key'] == 'answers')
        self.assertFalse(answers['push'])
        self.assertEqual(res.data['pushDevices'], 1)
        self.ask()
        self.assertEqual(push.outbox, [])

    def test_quiet_during_silent_hours_unless_urgent(self):
        now = timezone.now()
        with patch('accounts.notify.silent_until', return_value=now + timedelta(hours=8)):
            for starts_in in (timedelta(hours=20), timedelta(hours=9)):
                notify.deliver(
                    self.coach, notify.EVENT_CHANGES, subject='Canceled', body='Canceled.', line='Canceled',
                    alert='Westside canceled Practice.', path='/team-event/1', starts_at=now + starts_in,
                )
        self.assertEqual([(p['body'], p['sound']) for p in push.outbox], [
            ('Westside canceled Practice.', None), ('Westside canceled Practice.', 'default'),
        ])

    def test_a_phone_belongs_to_whoever_logged_in_last_and_logging_out_stops_pushes(self):
        client_for(self.parent).post('/api/auth/push-devices/', {'token': TOKEN, 'platform': 'android'})
        self.assertEqual(PushDevice.objects.get().user, self.parent)
        self.ask()
        self.assertEqual(push.outbox, [])
        client_for(self.parent).post('/api/auth/logout/')
        self.assertFalse(PushDevice.objects.exists())

    def test_tokens_that_are_not_expo_push_tokens_are_refused(self):
        res = client_for(self.coach).post('/api/auth/push-devices/', {'token': 'nope'})
        self.assertEqual(res.status_code, 400)

    def test_phones_without_the_app_anymore_are_forgotten(self):
        tickets = [{'status': 'error', 'details': {'error': 'DeviceNotRegistered'}}]
        with override_settings(TESTING=False), patch('accounts.push.post', return_value=tickets):
            push.send_push(self.coach, 'Hello')
        self.assertFalse(PushDevice.objects.exists())
