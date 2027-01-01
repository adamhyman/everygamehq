import io
import json
import re
import shutil
import tempfile
import time
import urllib.error
from datetime import date, timedelta
from io import BytesIO

from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.mail import send_mail
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from sync.models import next_version

from .models import (
    Link,
    LoginLink,
    Notification,
    ParentInvite,
    ProfilePhoto,
    SentEmail,
    SentText,
    User,
    VerificationCode,
    public_json,
)
from .mail import send
from .photos import add_photo

PASSWORD = 'free-throw-line-15'
MEDIA_ROOT = tempfile.mkdtemp()


def photo_file(fmt='PNG', size=(20, 20), **save):
    """An uploaded picture: a real image file in that format (Pillow's name for it, like 'JPEG')."""
    out = BytesIO()
    Image.new('RGB', size, 'red').save(out, fmt, **save)
    return SimpleUploadedFile(f'photo.{fmt.lower()}', out.getvalue())


def photo_at(url):
    """The picture a /api/photos/ address shows, fetched without logging in."""
    return b''.join(APIClient().get(url).streaming_content)


def emailed_code():
    return re.search(r'\b(\d{6})\b', mail.outbox[-1].body).group(1)


def texted_code(send_text):
    """The code in the last text sent through send_text, a patched accounts.sms.send_text."""
    return re.search(r'\b(\d{6})\b', send_text.call_args.args[1]).group(1)


# Texting is set up, but no texts really go out.
@override_settings(TWILIO_ACCOUNT_SID='AC-test')
class RegisterAndLoginTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        texting = patch('accounts.sms.send_text')
        self.send_text = texting.start()
        self.addCleanup(texting.stop)

    def register(self, **data):
        body = {'firstName': 'Sam', 'lastName': 'Lee', 'roles': ['player'], 'phone': '555-123-4567',
                'birthDate': '1990-05-01'} | data
        return self.client.post('/api/auth/register/', body, format='json')

    def log_in(self, identifier, code=None):
        """Asks for a code for identifier and logs in with it (or with code, if given)."""
        # Without the sign-up code, which would hold up a new one for a minute.
        VerificationCode.objects.all().delete()
        self.client.post('/api/auth/code/', {'identifier': identifier}, format='json')
        code = code or (emailed_code() if '@' in identifier else texted_code(self.send_text))
        return self.client.post('/api/auth/code/verify/', {'identifier': identifier, 'code': code}, format='json')

    def test_register_texts_a_login_code_and_the_code_logs_in(self):
        res = self.register(phone='(555) 123-4567')
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data['identifier'], '+15551234567')
        self.assertNotIn('token', res.data)
        self.assertEqual(self.send_text.call_args.args[0], '+15551234567')
        self.assertEqual(len(mail.outbox), 0)
        res = self.client.post('/api/auth/code/verify/', {'identifier': '+15551234567', 'code': texted_code(self.send_text)}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data['token'])
        # The code arrived, so the phone is verified.
        self.assertTrue(res.data['user']['phoneVerified'])
        self.assertTrue(res.data['user']['claimed'])

    def test_register_needs_a_phone_and_a_known_role(self):
        self.assertEqual(self.register(phone='').status_code, 400)
        self.assertEqual(self.register(phone='', email='a@example.com').status_code, 400)
        self.assertEqual(self.register(roles=['referee']).status_code, 400)
        self.assertEqual(self.register(roles=[]).status_code, 400)

    def test_everyone_needs_a_date_of_birth(self):
        for roles in (['player'], ['coach'], ['parent'], ['coach', 'parent']):
            res = self.register(roles=roles, birthDate=None)
            self.assertEqual((res.status_code, res.data['error']), (400, 'Enter a date of birth.'))
        self.assertEqual(self.register(birthDate='2099-01-01').status_code, 400)
        self.assertEqual(self.register(birthDate='2001-02-03').status_code, 201)
        self.assertEqual(str(User.objects.get(phone='+15551234567').birth_date), '2001-02-03')

    def test_anyone_under_18_signs_up_through_a_parent(self):
        today = timezone.localdate()
        seventeen = today.replace(year=today.year - 18) + timedelta(days=1)  # turns 18 tomorrow
        for roles in (['player'], ['parent'], ['coach']):
            res = self.register(roles=roles, birthDate=seventeen.isoformat())
            self.assertEqual(res.status_code, 400)
            self.assertEqual(
                res.data['error'],
                'You need to be 18 or older to make your own account. A parent or guardian must create an account '
                'first, and then add you as their player.',
            )
        self.assertFalse(User.objects.exists())
        eighteen = today.replace(year=today.year - 18)
        self.assertEqual(self.register(birthDate=eighteen.isoformat()).status_code, 201)

    def test_register_with_several_roles(self):
        self.register(roles=['coach', 'parent'])
        user = User.objects.get(phone='+15551234567')
        self.assertEqual((user.type, user.roles), ('adult', ['coach', 'parent']))

    def test_register_with_one_type_from_older_apps(self):
        self.register(roles=None, type='coach')
        self.assertEqual(User.objects.get(phone='+15551234567').roles, ['coach'])

    def test_log_in_with_a_code(self):
        self.register(email='sam@example.com', phone='(555) 123-4567')
        res = self.log_in('SAM@example.com')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['user']['phone'], '+15551234567')

    def test_an_unverified_email_doesnt_log_in_once_the_phone_is_verified(self):
        self.register(email='typo@example.com')
        user = User.objects.get(phone='+15551234567')
        # A code sent before the phone was verified stops working too.
        VerificationCode.objects.all().delete()
        self.client.post('/api/auth/code/', {'identifier': 'typo@example.com'}, format='json')
        code = emailed_code()
        User.objects.filter(pk=user.pk).update(phone_verified=True)
        login = {'identifier': 'typo@example.com', 'code': code}
        self.assertEqual(self.client.post('/api/auth/code/verify/', login, format='json').status_code, 401)
        mail.outbox.clear()
        VerificationCode.objects.all().delete()
        res = self.client.post('/api/auth/code/', {'identifier': 'typo@example.com'}, format='json')
        self.assertEqual((res.status_code, len(mail.outbox)), (200, 0))
        self.assertEqual(self.log_in('555-123-4567').status_code, 200)
        # Once it's verified, it works.
        User.objects.filter(pk=user.pk).update(email_verified=True)
        self.assertEqual(self.log_in('typo@example.com').status_code, 200)

    def test_logging_in_says_where_they_live_the_first_time(self):
        self.register()
        login = lambda zone: self.client.post(
            '/api/auth/code/verify/', {'identifier': '555-123-4567', 'code': texted_code(self.send_text), 'timezone': zone},
            format='json',
        )
        self.assertEqual(login('America/Denver').data['user']['timezone'], 'America/Denver')
        # After that it only changes when they change it.
        VerificationCode.objects.all().delete()
        self.client.post('/api/auth/code/', {'identifier': '555-123-4567'}, format='json')
        self.assertEqual(login('America/New_York').data['user']['timezone'], 'America/Denver')

    def test_wrong_code(self):
        self.register()
        code = texted_code(self.send_text)
        res = self.client.post('/api/auth/code/verify/', {'identifier': '555-123-4567', 'code': 'nope'}, format='json')
        self.assertEqual(res.status_code, 401)
        # A code only works for its own account.
        self.register(phone='555-000-1111')
        res = self.client.post('/api/auth/code/verify/', {'identifier': '555-000-1111', 'code': code}, format='json')
        self.assertEqual(res.status_code, 401)

    def test_a_code_works_once_and_not_after_five_wrong_tries(self):
        self.register()
        code = texted_code(self.send_text)
        wrong = '111111' if code != '111111' else '222222'
        for _ in range(5):
            self.client.post('/api/auth/code/verify/', {'identifier': '555-123-4567', 'code': wrong}, format='json')
        res = self.client.post('/api/auth/code/verify/', {'identifier': '555-123-4567', 'code': code}, format='json')
        self.assertEqual(res.status_code, 401)

    def test_asking_for_a_code_says_the_same_for_unknown_accounts(self):
        self.register(email='sam@example.com')
        mail.outbox.clear()
        VerificationCode.objects.all().delete()
        known = self.client.post('/api/auth/code/', {'identifier': 'sam@example.com'}, format='json')
        unknown = self.client.post('/api/auth/code/', {'identifier': 'nobody@example.com'}, format='json')
        self.assertEqual((known.status_code, unknown.status_code), (200, 200))
        self.assertEqual(known.data['detail'].replace('sam', 'X'), unknown.data['detail'].replace('nobody', 'X'))
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(LOGIN_CODE_RATE='2/hour')
    def test_one_address_cant_ask_for_too_many_codes(self):
        cache.clear()
        statuses = [self.client.post('/api/auth/code/', {'identifier': f'{i}@example.com'}, format='json').status_code for i in range(3)]
        self.assertEqual(statuses, [200, 200, 429])
        cache.clear()

    def test_duplicate_email_or_phone_is_refused(self):
        self.register(email='sam@example.com')
        self.assertEqual(self.register(email='sam@example.com', phone='555-000-1111').status_code, 409)
        self.assertEqual(self.register().status_code, 409)

    def test_edit_own_profile_by_syncing(self):
        self.register(email='sam@example.com')
        res = self.log_in('sam@example.com')
        me = res.data['user']
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {res.data["token"]}')
        record = {'id': me['id'], 'type': 'adult', 'firstName': 'Samuel', 'lastName': 'Lee',
                  'email': 'new@example.com', 'phone': '555-765-4321', 'updatedAt': T}
        res = self.client.post('/api/sync/', {'cursor': 0, 'changes': {'users': [record]}}, format='json')
        self.assertEqual(res.data['rejected'], [])
        me = self.client.get('/api/auth/me/').data
        self.assertEqual((me['firstName'], me['email'], me['phone']), ('Samuel', 'new@example.com', '+15557654321'))
        self.assertFalse(me['emailVerified'])

    def test_your_phone_can_be_changed_but_not_removed(self):
        self.register()
        res = self.log_in('555-123-4567')
        me = res.data['user']
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {res.data["token"]}')
        record = {'id': me['id'], 'type': 'adult', 'firstName': 'Sam', 'lastName': 'Lee', 'phone': '', 'updatedAt': T}
        res = self.client.post('/api/sync/', {'cursor': 0, 'changes': {'users': [record]}}, format='json')
        self.assertIn('not remove it', res.data['rejected'][0]['reason'])
        record |= {'phone': '555-000-1111', 'updatedAt': T + 1}
        res = self.client.post('/api/sync/', {'cursor': 0, 'changes': {'users': [record]}}, format='json')
        self.assertEqual(res.data['rejected'], [])
        self.assertEqual(self.client.get('/api/auth/me/').data['phone'], '+15550001111')

    def test_me_and_logout(self):
        self.register(email='sam@example.com')
        token = self.log_in('sam@example.com').data['token']
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token}')
        self.assertEqual(self.client.get('/api/auth/me/').data['firstName'], 'Sam')
        self.assertEqual(self.client.post('/api/auth/logout/').status_code, 204)
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 401)

    @override_settings(DEBUG=True)
    def test_test_account_logs_in_with_a_fixed_code_while_developing(self):
        User.objects.create(email='coach@everygamehq.test', is_coach=True)
        res = self.client.post('/api/auth/code/verify/', {'identifier': 'coach@everygamehq.test', 'code': '000000'}, format='json')
        self.assertEqual(res.status_code, 200)
        with override_settings(DEBUG=False):
            res = self.client.post('/api/auth/code/verify/', {'identifier': 'coach@everygamehq.test', 'code': '000000'}, format='json')
            self.assertEqual(res.status_code, 401)


class TextingSetupTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def register(self, **data):
        body = {'firstName': 'Sam', 'lastName': 'Lee', 'roles': ['parent'], 'birthDate': '1990-05-01'} | data
        return self.client.post('/api/auth/register/', body, format='json')

    @override_settings(DEBUG=True, TWILIO_ACCOUNT_SID='')
    def test_phone_codes_are_texted(self):
        texts = io.StringIO()
        # While developing, texts are printed.
        with patch('sys.stdout', texts):
            self.register(phone='(555) 123-4567')
        code = re.search(r'\b(\d{6})\b', texts.getvalue()).group(1)
        res = self.client.post('/api/auth/code/verify/', {'identifier': '555-123-4567', 'code': code}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data['user']['phoneVerified'])

    @override_settings(DEBUG=False, TWILIO_ACCOUNT_SID='')
    def test_no_phone_codes_without_texting(self):
        self.assertEqual(self.register(phone='555-123-4567').status_code, 400)
        res = self.client.post('/api/auth/code/', {'identifier': '555-123-4567'}, format='json')
        self.assertEqual(res.status_code, 400)
        self.assertIn('email', res.data['error'])


@override_settings(DEBUG=True)
class SeedTestUsersTests(TestCase):
    def test_seeded_accounts_are_linked_and_log_in_with_the_fixed_code(self):
        from django.core.management import call_command
        call_command('seed_test_users', stdout=io.StringIO())
        call_command('seed_test_users', stdout=io.StringIO())  # running again adds nothing
        self.assertEqual(User.objects.filter(email__endswith='@everygamehq.test').count(), 15)
        # The multi-sport coach runs the soccer league.
        from leagues.models import League
        self.assertEqual(list(League.objects.get(slug='test-soccer').admins.values_list('first_name', flat=True)), ['CoachMS'])
        youth2 = Link.objects.get(manager__email='parent2@everygamehq.test')
        self.assertEqual((youth2.member.first_name, youth2.relationship), ('Youth2', 'father'))
        kid = User.objects.get(email='kid@everygamehq.test')
        # Their parent, and their grandparent, who manages them like a parent.
        self.assertEqual(sorted(Link.objects.filter(member=kid).values_list('relationship', flat=True)), ['grandmother', 'mother'])
        # The coach coaches them on the coach's team.
        from .coaching import active_coaches
        self.assertEqual(active_coaches([kid.pk]), {User.objects.get(email='coach@everygamehq.test').pk})
        client = APIClient()
        res = client.post('/api/auth/code/verify/', {'identifier': 'parent@everygamehq.test', 'code': '000000'}, format='json')
        self.assertEqual((res.status_code, res.data['user']['firstName'], res.data['user']['lastName']), (200, 'Parent', 'Test'))
        # The multi-sport coach logs in with the email in lowercase, and has the beta.
        res = client.post('/api/auth/code/verify/', {'identifier': 'CoachMS@everygamehq.test', 'code': '000000'}, format='json')
        self.assertEqual((res.status_code, res.data['user']['betaFeatures']), (200, ['multisport']))
        # The youth logs in too, and stays managed by their parent.
        res = client.post('/api/auth/code/verify/', {'identifier': 'kid@everygamehq.test', 'code': '000000'}, format='json')
        self.assertEqual(res.status_code, 200)
        kid.refresh_from_db()
        self.assertFalse(kid.claimed)
        # No code is sent to them.
        client.post('/api/auth/code/', {'identifier': 'coach@everygamehq.test'}, format='json')
        self.assertEqual(len(mail.outbox), 0)
        with override_settings(DEBUG=False):
            res = client.post('/api/auth/code/verify/', {'identifier': 'coach@everygamehq.test', 'code': '000000'}, format='json')
            self.assertEqual(res.status_code, 401)


class VerifyEmailTests(TestCase):
    """For a changed email: logging in with a code verifies the address the code went to."""

    def setUp(self):
        self.user = User.objects.create_user('sam@example.com', is_coach=True, claimed=True)
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.client.post('/api/auth/verify-email/start/')

    def test_right_code_verifies_once(self):
        code = emailed_code()
        res = self.client.post('/api/auth/verify-email/confirm/', {'code': code}, format='json')
        self.assertTrue(res.data['emailVerified'])
        self.assertEqual(self.client.post('/api/auth/verify-email/confirm/', {'code': code}).status_code, 400)

    def test_code_stops_working_after_five_wrong_tries(self):
        code = emailed_code()
        wrong = '000000' if code != '000000' else '111111'
        for _ in range(5):
            self.client.post('/api/auth/verify-email/confirm/', {'code': wrong}, format='json')
        res = self.client.post('/api/auth/verify-email/confirm/', {'code': code}, format='json')
        self.assertEqual(res.status_code, 400)

    def test_resend_waits_a_minute(self):
        self.assertEqual(self.client.post('/api/auth/verify-email/start/').status_code, 429)


class AddedPlayerTests(TestCase):
    """Someone a coach or parent added logs in with a code to their own email, and runs the account from then on."""

    def setUp(self):
        self.client = APIClient()
        coach = User.objects.create_user('coach@example.com', PASSWORD, is_coach=True)
        self.player = User.objects.create_user('kid@example.com', None, first_name='Kid', created_by=coach)

    def test_added_player_cant_register_but_logs_in_with_a_code(self):
        body = {'roles': ['player'], 'email': 'kid@example.com', 'phone': '555-123-4567', 'birthDate': '2008-01-01'}
        with override_settings(TWILIO_ACCOUNT_SID='AC-test'):
            res = self.client.post('/api/auth/register/', body, format='json')
        self.assertEqual(res.status_code, 409)
        self.assertIn('Log in with a code', res.data['error'])
        self.assertFalse(self.player.claimed)
        self.client.post('/api/auth/code/', {'identifier': 'kid@example.com'}, format='json')
        res = self.client.post('/api/auth/code/verify/', {'identifier': 'kid@example.com', 'code': emailed_code()}, format='json')
        self.assertEqual(res.data['user']['id'], self.player.id)
        self.assertTrue(res.data['user']['claimed'])
        self.assertTrue(res.data['user']['emailVerified'])


class AdminTests(TestCase):
    def test_admin_user_pages_load(self):
        admin = User.objects.create_superuser('admin@example.com', PASSWORD)
        self.client.force_login(admin)
        self.assertEqual(self.client.get('/admin/accounts/user/').status_code, 200)
        self.assertEqual(self.client.get('/admin/accounts/user/add/').status_code, 200)
        self.assertEqual(self.client.get(f'/admin/accounts/user/{admin.pk}/change/').status_code, 200)


class BetaFeatureTests(TestCase):
    def test_only_the_account_owner_sees_their_beta_features(self):
        coach = User.objects.create_user('coach@example.com', PASSWORD, is_coach=True, beta_features=['multisport'])
        self.assertTrue(coach.has_beta('multisport'))
        self.assertEqual(client_for(coach).get('/api/auth/me/').data['betaFeatures'], ['multisport'])
        self.assertNotIn('betaFeatures', coach.to_json())

        player = User.objects.create_user('player@example.com', PASSWORD, is_player=True)
        self.assertFalse(player.has_beta('multisport'))
        self.assertEqual(client_for(player).get('/api/auth/me/').data['betaFeatures'], [])


class BirthDateTests(TestCase):
    def put(self, user, data):
        return client_for(user).put('/api/auth/me/', data, format='json')

    def test_an_adult_without_one_adds_it_once(self):
        adult = User.objects.create_user('a@example.com', None, is_coach=True)
        self.assertIsNone(client_for(adult).get('/api/auth/me/').data['birthDate'])
        self.assertEqual(self.put(adult, {'birthDate': ''}).data['error'], 'Enter a date of birth.')
        self.assertEqual(self.put(adult, {'birthDate': years_ago(10)}).status_code, 400)
        res = self.put(adult, {'birthDate': '1980-02-03'})
        self.assertEqual(res.data['birthDate'], '1980-02-03')
        # Sending the same one again is fine, but it can't be changed.
        self.assertEqual(self.put(adult, {'birthDate': '1980-02-03'}).status_code, 200)
        self.assertEqual(self.put(adult, {'birthDate': '1990-02-03'}).status_code, 403)
        adult.refresh_from_db()
        self.assertEqual(adult.birth_date, date(1980, 2, 3))

    def test_a_youth_asks_a_parent(self):
        youth = User.objects.create_user(None, None, type=User.Type.YOUTH)
        self.assertEqual(self.put(youth, {'birthDate': '2012-02-03'}).status_code, 403)


class CalendarColorTests(TestCase):
    def put(self, user, data):
        return client_for(user).put('/api/auth/me/', data, format='json')

    def test_people_pick_their_calendar_colors(self):
        coach = User.objects.create_user('coach@example.com', PASSWORD, is_coach=True, timezone='America/Denver')
        self.assertEqual(client_for(coach).get('/api/auth/me/').data['calendarColors'], {})
        colors = {'light': {'available': '#B2F2BB', 'event': '#1971c2'}, 'dark': {'notAvailable': '#000000'}}
        res = self.put(coach, {'calendarColors': colors})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['calendarColors'], {'light': {'available': '#b2f2bb', 'event': '#1971c2'}, 'dark': {'notAvailable': '#000000'}})
        # Where they live doesn't change when it isn't sent.
        self.assertEqual(res.data['timezone'], 'America/Denver')
        # Only the account's owner sees them.
        self.assertNotIn('calendarColors', coach.to_json())

    def test_only_coaches_have_available_and_signed_up_colors(self):
        parent = User.objects.create_user('parent@example.com', PASSWORD, is_parent=True)
        res = self.put(parent, {'calendarColors': {'light': {'available': '#b2f2bb', 'signedUp': '#0c8599', 'teamEvent': '#7048e8'}}})
        self.assertEqual(res.data['calendarColors'], {'light': {'teamEvent': '#7048e8'}})

    def test_colors_must_be_real(self):
        coach = User.objects.create_user('coach@example.com', PASSWORD, is_coach=True)
        for colors in ({'light': {'event': 'blue'}}, {'sepia': {}}, {'light': {'background': '#ffffff'}}, ['#ffffff']):
            res = self.put(coach, {'calendarColors': colors})
            self.assertEqual(res.status_code, 400, colors)
            self.assertIn('error', res.data)


# A time in milliseconds, as the app sends them: a day from now, so edits are newer than what the server made.
T = round(time.time() * 1000) + 86_400_000


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@override_settings(APP_LOGIN_URL='everygamehq://login')
class LoginLinkTests(TestCase):
    def setUp(self):
        self.parent = User.objects.create_user('parent@example.com', PASSWORD, is_parent=True)
        self.parent_client = client_for(self.parent)
        res = self.parent_client.post('/api/auth/youth/', {
            'firstName': 'Kid', 'lastName': 'Lee', 'birthDate': '2015-04-01', 'email': 'kid@example.com',
            'phone': '555-123-4567',
        }, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.kid = User.objects.get(pk=res.data['user']['id'])

    def make_link(self, client=None, user_id=None):
        return (client or self.parent_client).post(
            '/api/auth/login-links/', {'userId': user_id or self.kid.pk}, format='json'
        )

    def token_from(self, res):
        return re.search(r'/login/([^/]+)/$', res.data['url']).group(1)

    def use(self, token):
        return APIClient().post('/api/auth/login-links/use/', {'token': token}, format='json')

    def test_parent_adds_youth_with_name_email_and_phone(self):
        self.assertEqual((self.kid.first_name, self.kid.last_name), ('Kid', 'Lee'))
        self.assertEqual((self.kid.email, self.kid.phone), ('kid@example.com', '+15551234567'))
        self.assertFalse(self.kid.claimed)

    def test_link_logs_the_child_in_once(self):
        res = self.make_link()
        self.assertEqual(res.status_code, 201)
        token = self.token_from(res)
        self.assertGreaterEqual(len(token), 40)

        res = self.use(token)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['user']['id'], self.kid.pk)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f'Token {res.data["token"]}')
        self.assertEqual(client.get('/api/auth/me/').data['id'], self.kid.pk)

        self.assertEqual(self.use(token).status_code, 400)

    @override_settings(WEB_APP_URL='https://web.example.com')
    def test_the_page_opens_the_website_or_the_app(self):
        page = self.client.get('/login/abc/')
        self.assertContains(page, 'href="https://web.example.com/login?token=abc"')
        self.assertContains(page, 'href="everygamehq://login?token=abc"')
        self.assertContains(page, 'https://web.example.com/email/logo.png')

    def test_opening_the_page_doesnt_use_the_link(self):
        token = self.token_from(self.make_link())
        page = self.client.get(f'/login/{token}/')
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, f'everygamehq://login?token={token}')
        self.assertEqual(self.use(token).status_code, 200)

    def test_new_link_replaces_the_old_one(self):
        old = self.token_from(self.make_link())
        new = self.token_from(self.make_link())
        self.assertEqual(self.use(old).status_code, 400)
        self.assertEqual(self.use(new).status_code, 200)

    def test_expired_link_fails(self):
        token = self.token_from(self.make_link())
        LoginLink.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.use(token).status_code, 400)

    def test_wrong_token_fails(self):
        self.make_link()
        for token in ['nope', '', None, 'x' * 500]:
            self.assertEqual(self.use(token).status_code, 400, token)

    def test_only_the_childs_parent_can_make_a_link(self):
        stranger = User.objects.create_user('stranger@example.com', PASSWORD, is_parent=True)
        self.assertEqual(self.make_link(client_for(stranger)).status_code, 403)
        self.assertEqual(APIClient().post('/api/auth/login-links/', {'userId': self.kid.pk}).status_code, 401)
        self.assertEqual(self.make_link(user_id='kid').status_code, 403)

    def test_no_link_after_the_parent_link_is_removed(self):
        Link.objects.filter(member=self.kid).update(deleted=True)
        self.assertEqual(self.make_link().status_code, 403)

    def test_coaches_and_non_youth_cant_get_links(self):
        from .test_coaching import coach_team

        coach = User.objects.create_user('coach@example.com', PASSWORD, is_coach=True)
        coach_team(coach, self.kid)
        self.assertEqual(self.make_link(client_for(coach)).status_code, 403)
        User.objects.filter(pk=self.kid.pk).update(type='adult')
        self.assertEqual(self.make_link().status_code, 403)


@override_settings(APP_INVITE_URL='everygamehq://invite', WEB_APP_URL='https://web.example.com')
@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class YouthAndParentInviteTests(TestCase):
    def setUp(self):
        self.parent = User.objects.create_user('patparent@example.com', PASSWORD, is_parent=True, first_name='Pat', last_name='Coach')

    def add_youth(self, user=None, expect=201, **fields):
        """Adds a youth as the app does. Returns the youth's id, or the response if it isn't a 201."""
        with self.captureOnCommitCallbacks(execute=True):
            res = client_for(user or self.parent).post(
                '/api/auth/youth/', {'firstName': 'Kid', 'lastName': 'Lee', 'birthDate': '2015-04-01'} | fields, format='json'
            )
        self.assertEqual(res.status_code, expect, res.data)
        return res.data['user']['id'] if expect == 201 else res

    def edit(self, user, youth_id, updated_at=T, **fields):
        """Edits a youth by syncing, as the app does offline. Returns the sync's answer."""
        record = {'id': youth_id, 'firstName': 'Kid', 'lastName': 'Lee', 'type': 'youth', 'updatedAt': updated_at} | fields
        with self.captureOnCommitCallbacks(execute=True):
            res = client_for(user).post('/api/sync/', {'cursor': 0, 'changes': {'users': [record]}}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        return res.data

    def invite(self, user, youth_id, expect=201, **address):
        """Invites a youth's parent at email= or phone=, as the app does. Returns the response."""
        with self.captureOnCommitCallbacks(execute=True):
            res = client_for(user).post('/api/auth/parent-invites/', {'youthId': youth_id} | address, format='json')
        self.assertEqual(res.status_code, expect, res.data)
        return res

    def invites(self, user, youth_id):
        return client_for(user).get(f'/api/auth/youth/{youth_id}/parent-invites/')

    def invite_token(self):
        return re.search(r'/invite/([^/\s]+)/', mail.outbox[-1].body).group(1)

    def accept(self, user, token):
        return client_for(user).post('/api/auth/parent-invites/accept/', {'token': token}, format='json')

    def test_youth_live_where_whoever_added_them_does(self):
        self.parent.timezone = 'America/Denver'
        self.parent.save()
        self.assertEqual(User.objects.get(pk=self.add_youth()).timezone, 'America/Denver')

    def test_parent_or_guardian_says_how_they_are_related(self):
        grandma = User.objects.create_user('gran@example.com', None, is_parent=True)
        youth_id = self.add_youth(grandma, relationship='grandmother')
        link = Link.objects.get(member_id=youth_id)
        self.assertEqual(link.relationship, 'grandmother')
        self.assertEqual(self.add_youth(grandma, expect=400, relationship='neighbor').data['error'], 'Choose how you are related to them.')
        # Family who don't say are left blank, shown as parent or guardian.
        self.assertEqual(Link.objects.get(member_id=self.add_youth(grandma, firstName='Two')).relationship, '')
        self.assertEqual(Link.objects.get(member_id=self.add_youth(firstName='Three')).relationship, '')

    def test_parent_gives_a_youth_a_username(self):
        youth_id = self.add_youth(username='Kid_Lee')
        self.assertEqual(User.objects.get(pk=youth_id).username, 'kid_lee')
        # It's not a public page: youth don't have one.
        self.assertEqual(client_for(self.parent).get('/api/people/player/kid_lee/').status_code, 404)
        self.assertEqual(self.edit(self.parent, youth_id, username='kid-lee-2')['rejected'], [])
        self.assertEqual(User.objects.get(pk=youth_id).username, 'kid-lee-2')
        res = self.add_youth(expect=400, firstName='Other', username='kid-lee-2')
        self.assertEqual(res.data['error'], 'That username is taken.')

    def test_parent_picks_a_youths_sports(self):
        youth_id = self.add_youth(username='kid_lee', sports=['soccer', 'basketball'])
        # Kept in the order sports are listed.
        self.assertEqual(User.objects.get(pk=youth_id).sports, ['basketball', 'soccer'])
        # Shown to others only once their account has the multi-sport beta.
        page = lambda: public_json(User.objects.get(pk=youth_id))['sports']
        self.assertEqual(page(), [])
        User.objects.filter(pk=youth_id).update(beta_features=['multisport'])
        self.assertEqual(page(), ['basketball', 'soccer'])
        self.assertEqual(self.edit(self.parent, youth_id, sports=['soccer'])['rejected'], [])
        self.assertEqual(User.objects.get(pk=youth_id).sports, ['soccer'])
        self.assertEqual(self.edit(self.parent, youth_id, T + 1, sports=['curling'])['rejected'][0]['reason'], 'Choose sports from the list.')
        # Edits that don't send them leave them alone.
        self.edit(self.parent, youth_id, T + 2, firstName='Kid')
        self.assertEqual(User.objects.get(pk=youth_id).sports, ['soccer'])

    def test_youth_cant_register_themselves(self):
        res = APIClient().post('/api/auth/register/', {
            'firstName': 'Kid', 'type': 'youth', 'email': 'kid@example.com', 'password': PASSWORD,
        }, format='json')
        self.assertEqual(res.status_code, 400)

    def test_only_parents_can_add_youth(self):
        player = User.objects.create_user('player@example.com', PASSWORD, is_player=True)
        coach = User.objects.create_user('coach@example.com', PASSWORD, is_coach=True)
        for user in [player, coach]:
            res = self.add_youth(user, expect=403)
            self.assertEqual(
                res.data['error'],
                'Only parents and guardians can add youth players. To add your child, add Parent to your account.',
            )
        self.assertEqual(User.objects.filter(type='youth').count(), 0)
        # A coach who is also a parent adds their own child.
        both = User.objects.create_user('both@example.com', PASSWORD, is_coach=True, is_parent=True)
        self.assertTrue(Link.objects.filter(manager=both, member_id=self.add_youth(both)).exists())

    def test_new_youth_is_linked_to_whoever_added_them(self):
        kid = self.add_youth()
        link = Link.objects.get(member_id=kid)
        self.assertEqual((link.manager, link.deleted), (self.parent, False))
        self.assertEqual(User.objects.get(pk=kid).created_by, self.parent)

    def test_adding_a_youth_returns_them_and_their_link(self):
        with self.captureOnCommitCallbacks(execute=True):
            res = client_for(self.parent).post('/api/auth/youth/', {'firstName': 'Kid', 'birthDate': '2015-04-01'}, format='json')
        self.assertIsInstance(res.data['user']['id'], int)
        self.assertEqual(res.data['link']['memberId'], res.data['user']['id'])
        self.assertEqual(res.data['link']['managerId'], self.parent.pk)
        self.assertEqual(res.data['user']['birthDate'], '2015-04-01')

    def test_youth_needs_a_name_and_valid_contacts(self):
        self.add_youth(firstName='', expect=400)
        self.add_youth(phone='12', expect=400)
        User.objects.create_user('taken@example.com', PASSWORD)
        self.add_youth(email='taken@example.com', expect=409)
        self.assertEqual(User.objects.filter(type='youth').count(), 0)
        self.assertEqual(Link.objects.count(), 0)

    def test_parent_email_invites_a_new_parent_to_sign_up_and_link(self):
        kid_id = self.add_youth()
        kid = User.objects.get(pk=kid_id)
        self.assertEqual(self.invite(self.parent, kid_id, email='Mom@Example.com').data['detail'], 'Invite sent to mom@example.com.')
        self.assertEqual(mail.outbox[-1].to, ['mom@example.com'])
        self.assertIn('Sign up', mail.outbox[-1].body)
        self.assertIn('Pat Coach added Kid', mail.outbox[-1].subject)
        token = self.invite_token()

        info = APIClient().post('/api/auth/parent-invites/info/', {'token': token}, format='json')
        self.assertEqual(info.status_code, 200)
        self.assertEqual(info.data['youth']['firstName'], 'Kid')
        self.assertEqual(info.data['invitedBy']['lastName'], 'Coach')
        self.assertFalse(info.data['hasAccount'])
        self.assertNotIn('email', info.data['youth'])

        # The parent signs up, then accepts.
        body = {'firstName': 'Mom', 'roles': ['parent'], 'email': 'mom@example.com', 'phone': '555-123-4567',
                'birthDate': '1985-03-02'}
        with override_settings(TWILIO_ACCOUNT_SID='AC-test'), patch('accounts.sms.send_text'):
            res = APIClient().post('/api/auth/register/', body, format='json')
        self.assertEqual(res.status_code, 201)
        mom = User.objects.get(email='mom@example.com')
        res = self.accept(mom, token)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['youth']['id'], kid_id)
        self.assertTrue(Link.objects.filter(manager=mom, member=kid, deleted=False).exists())

        # Now the parent sees the youth, and can send them a login link.
        users = client_for(mom).post('/api/sync/', {'cursor': 0}, format='json').data['changes']['users']
        self.assertIn(kid_id, {u['id'] for u in users})
        res = client_for(mom).post('/api/auth/login-links/', {'userId': kid_id}, format='json')
        self.assertEqual(res.status_code, 201)

        # The invite works once.
        self.assertEqual(self.accept(mom, token).status_code, 400)

    def test_accepting_an_invite_makes_you_a_parent(self):
        player = User.objects.create_user('pat@example.com', PASSWORD, is_player=True)
        kid = self.add_youth()
        self.invite(self.parent, kid, email='pat@example.com')
        self.assertEqual(self.accept(player, self.invite_token()).status_code, 200)
        player.refresh_from_db()
        self.assertEqual(player.roles, ['player', 'parent'])

    def test_existing_parent_account_is_asked_to_connect(self):
        dad = User.objects.create_user('dad@example.com', PASSWORD, is_parent=True)
        kid = self.add_youth()
        self.invite(self.parent, kid, email='dad@example.com')
        self.assertIn('connect your EveryGameHQ account', mail.outbox[-1].body)
        token = self.invite_token()
        info = APIClient().post('/api/auth/parent-invites/info/', {'token': token}, format='json')
        self.assertTrue(info.data['hasAccount'])
        self.assertEqual(self.accept(dad, token).status_code, 200)
        self.assertTrue(Link.objects.filter(manager=dad, member_id=kid, deleted=False).exists())

    def test_inviter_and_youth_cant_accept(self):
        kid = self.add_youth()
        self.invite(self.parent, kid, email='mom@example.com')
        token = self.invite_token()
        self.assertEqual(self.accept(self.parent, token).status_code, 403)
        self.assertEqual(self.accept(User.objects.get(pk=kid), token).status_code, 403)
        self.assertEqual(APIClient().post('/api/auth/parent-invites/accept/', {'token': token}).status_code, 401)

    def test_a_youth_can_have_several_invites_out(self):
        User.objects.create_user('dad@example.com', PASSWORD, is_parent=True)
        kid = self.add_youth()
        self.invite(self.parent, kid, email='mom@example.com')
        self.invite(self.parent, kid, email='dad@example.com')
        self.invite(self.parent, kid, phone='555-222-3333')
        res = self.invites(self.parent, kid)
        self.assertEqual(res.status_code, 200)
        listed = [(i['email'] or i['phone'], i['hasAccount'], i['expired']) for i in res.data['invites']]
        self.assertEqual(sorted(listed), [
            ('+15552223333', False, False), ('dad@example.com', True, False), ('mom@example.com', False, False),
        ])
        self.assertEqual(res.data['invites'][0]['invitedBy']['id'], self.parent.id)

    def test_a_deactivated_account_isnt_counted(self):
        User.objects.create_user('dad@example.com', PASSWORD, is_parent=True, is_active=False)
        kid = self.add_youth()
        self.invite(self.parent, kid, email='dad@example.com')
        self.assertFalse(self.invites(self.parent, kid).data['invites'][0]['hasAccount'])

    def test_cancelling_an_invite_stops_its_link_and_notification(self):
        mom = User.objects.create_user('mom@example.com', PASSWORD, email_verified=True)
        kid = self.add_youth()
        self.invite(self.parent, kid, email='mom@example.com')
        token = self.invite_token()
        invite_id = self.invites(self.parent, kid).data['invites'][0]['id']
        stranger = User.objects.create_user('s@example.com', PASSWORD, is_coach=True)
        self.assertEqual(client_for(stranger).post(f'/api/auth/parent-invites/{invite_id}/cancel/').status_code, 403)
        self.assertEqual(client_for(self.parent).post(f'/api/auth/parent-invites/{invite_id}/cancel/').status_code, 204)
        self.assertEqual(client_for(self.parent).post(f'/api/auth/parent-invites/{invite_id}/cancel/').status_code, 404)
        self.assertEqual(self.invites(self.parent, kid).data['invites'], [])
        self.assertEqual(self.accept(mom, token).status_code, 400)
        self.assertEqual(self.notes(mom)['notifications'], [])

    def test_accepting_clears_your_other_invites_for_that_youth(self):
        kid = self.add_youth()
        self.invite(self.parent, kid, phone='555-222-3333')
        self.invite(self.parent, kid, email='dad@example.com')
        self.invite(self.parent, kid, email='mom@example.com')
        mom = User.objects.create_user('mom@example.com', PASSWORD, phone='+15552223333')
        self.assertEqual(self.accept(mom, self.invite_token()).status_code, 200)
        self.assertEqual(list(ParentInvite.objects.values_list('email', flat=True)), ['dad@example.com'])

    def test_bad_or_missing_addresses_are_rejected(self):
        kid = self.add_youth(email='kid@example.com')
        self.assertEqual(self.invite(self.parent, kid, expect=400, phone='12').data['error'], 'Enter a phone number with its area code.')
        self.invite(self.parent, kid, expect=400, email='not an email')
        self.invite(self.parent, kid, expect=400)
        self.assertIn('your own', self.invite(self.parent, kid, expect=400, email=self.parent.email).data['error'])
        self.assertIn("Kid's own", self.invite(self.parent, kid, expect=400, email='kid@example.com').data['error'])
        self.assertEqual(ParentInvite.objects.count(), 0)

    def test_someone_already_following_as_family_isnt_invited(self):
        kid = self.add_youth()
        for email, name in [('dad@example.com', 'Dad'), ('mom@example.com', 'Mo')]:
            parent = User.objects.create_user(email, PASSWORD, email_verified=True, first_name=name)
            Link.objects.create(manager=parent, member_id=kid, updated_at=timezone.now(), version=next_version())
        dad = User.objects.get(email='dad@example.com')
        self.assertEqual(self.invite(dad, kid, expect=400, email='mom@example.com').data['error'], 'Mo already follows Kid as family.')

    def test_invites_out_are_limited(self):
        kid = self.add_youth()
        for n in range(10):
            self.invite(self.parent, kid, phone=f'555-222-33{n:02}')
        self.assertIn('Cancel one', self.invite(self.parent, kid, expect=400, phone='555-222-3399').data['error'])
        # Sending one again is still fine.
        self.invite(self.parent, kid, phone='555-222-3300')

    def test_youth_running_their_own_account_gets_no_new_invites(self):
        kid = self.add_youth()
        self.invite(self.parent, kid, email='mom@example.com')
        User.objects.filter(pk=kid).update(claimed=True)
        self.assertIn('runs their own account', self.invite(self.parent, kid, expect=403, email='dad@example.com').data['error'])
        ParentInvite.objects.update(created_at=timezone.now() - timedelta(minutes=2))
        self.invite(self.parent, kid, email='mom@example.com')

    def test_date_of_birth_is_required_and_checked(self):
        for bad in [None, '', 'yesterday', '04/01/2015', '2999-01-01', '1800-01-01', 20150401]:
            self.add_youth(birthDate=bad, expect=400)
        self.assertEqual(User.objects.filter(type='youth').count(), 0)

    def test_parent_changes_date_of_birth_but_youth_cant(self):
        kid = self.add_youth()
        self.assertEqual(self.edit(self.parent, kid, birthDate='2014-02-03')['rejected'], [])
        self.assertEqual(str(User.objects.get(pk=kid).birth_date), '2014-02-03')
        res = self.edit(self.parent, kid, birthDate='', updated_at=T + 1)
        self.assertEqual(res['rejected'][0]['reason'], 'Enter a date of birth.')
        youth = User.objects.get(pk=kid)
        self.edit(youth, kid, birthDate='2000-01-01', updated_at=T + 2)
        self.assertEqual(str(User.objects.get(pk=kid).birth_date), '2014-02-03')

    @override_settings(YOUTH_PROFILE_PHOTOS=True)
    def test_coaches_cant_change_a_youths_profile(self):
        from .test_coaching import coach_team

        kid = self.add_youth()
        coach = User.objects.create_user('coach@example.com', PASSWORD, is_coach=True)
        coach_team(coach, User.objects.get(pk=kid))
        self.assertEqual(self.edit(coach, kid, lastName='Lu')['rejected'][0]['reason'], 'Not allowed.')
        self.assertEqual(User.objects.get(pk=kid).last_name, 'Lee')
        res = client_for(coach).put(f'/api/auth/photo/?userId={kid}', {'photo': photo_file()}, format='multipart')
        self.assertEqual(res.status_code, 404)
        self.invite(coach, kid, expect=403, email='mom@example.com')

    def test_account_type_cant_change_by_syncing(self):
        kid = self.add_youth()
        res = self.edit(self.parent, kid, type='player')
        self.assertIn('account-type', res['rejected'][0]['reason'])
        self.assertEqual(User.objects.get(pk=kid).type, 'youth')

    def test_youth_cant_invite_or_see_their_own_invites(self):
        kid_id = self.add_youth()
        self.invite(self.parent, kid_id, email='mom@example.com')
        kid = User.objects.get(pk=kid_id)
        self.invite(kid, kid_id, expect=403, email='someone@example.com')
        self.assertEqual(self.invites(kid, kid_id).status_code, 403)
        self.assertEqual(len(mail.outbox), 1)

    def test_phone_invite_comes_back_as_a_text_to_send(self):
        kid = self.add_youth()
        res = self.invite(self.parent, kid, phone='555-222-3333')
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(res.data['phone'], '+15552223333')
        self.assertIn(res.data['url'], res.data['message'])
        token = re.search(r'/invite/([^/]+)/$', res.data['url']).group(1)

        page = self.client.get(f'/invite/{token}/')
        self.assertContains(page, f'everygamehq://invite?token={token}')
        self.assertContains(page, f'https://web.example.com/invite?token={token}')

        parent = User.objects.create_user('p@example.com', PASSWORD, is_parent=True, phone='+15552223333')
        self.assertEqual(self.accept(parent, token).status_code, 200)

    def test_invite_says_how_theyre_related(self):
        kid_id = self.add_youth()
        res = self.invite(self.parent, kid_id, expect=400, email='gran@example.com', relationship='cousin')
        self.assertEqual(res.data['error'], "Choose how they're related to the player.")
        self.invite(self.parent, kid_id, email='gran@example.com', relationship='grandmother')
        self.assertIn("listed you as Kid's grandmother", mail.outbox[-1].body)
        res = client_for(self.parent).get(f'/api/auth/youth/{kid_id}/parent-invites/')
        self.assertEqual(res.data['invites'][0]['relationship'], 'grandmother')
        # Sending it again keeps how they're related.
        ParentInvite.objects.update(created_at=timezone.now() - timedelta(minutes=2))
        self.invite(self.parent, kid_id, email='gran@example.com')
        gran = User.objects.create_user('gran@example.com', PASSWORD, is_parent=True)
        self.assertEqual(self.accept(gran, self.invite_token()).status_code, 200)
        self.assertEqual(Link.objects.get(manager=gran, member_id=kid_id).relationship, 'grandmother')


    def test_resending_an_email_invite(self):
        kid = self.add_youth()
        self.invite(self.parent, kid, email='mom@example.com')
        self.invite(self.parent, kid, expect=429, email='mom@example.com')
        ParentInvite.objects.update(created_at=timezone.now() - timedelta(minutes=2))
        self.invite(self.parent, kid, email='mom@example.com')
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(ParentInvite.objects.count(), 1)

    def test_only_the_youths_managers_can_send_invites(self):
        kid = self.add_youth()
        self.invite(self.parent, kid, email='mom@example.com')
        stranger = User.objects.create_user('s@example.com', PASSWORD, is_coach=True)
        for youth_id in [kid, str(kid), 'kid']:
            self.invite(stranger, youth_id, expect=403, email='mom@example.com')
        self.assertEqual(self.invites(stranger, kid).status_code, 403)

    def notes(self, user):
        return client_for(user).get('/api/notifications/').data

    def answer(self, user, invite_id, answer):
        return client_for(user).post(f'/api/auth/parent-invites/{invite_id}/', {'answer': answer}, format='json')

    def test_parent_with_an_account_is_notified_by_email(self):
        mom = User.objects.create_user('mom@example.com', PASSWORD, email_verified=True)
        kid = self.add_youth()
        self.invite(self.parent, kid, email='mom@example.com')
        self.assertEqual(len(mail.outbox), 1)
        res = self.notes(mom)
        self.assertEqual(res['unread'], 1)
        note = res['notifications'][0]
        self.assertEqual((note['kind'], note['parentInvite']['status']), ('parent_invite', 'pending'))
        self.assertEqual(note['parentInvite']['invitedBy']['id'], self.parent.id)

        # Still unread after the page is seen, until it's answered.
        client_for(mom).post('/api/notifications/read/')
        self.assertEqual(self.notes(mom)['unread'], 1)
        self.assertEqual(self.answer(mom, note['parentInvite']['id'], 'accept').status_code, 200)
        self.assertTrue(Link.objects.filter(manager=mom, member_id=kid).exists())
        mom.refresh_from_db()
        self.assertTrue(mom.is_parent)
        res = self.notes(mom)
        self.assertEqual((res['unread'], res['notifications'][0]['parentInvite']['status']), (0, 'accepted'))
        self.assertEqual(self.answer(mom, note['parentInvite']['id'], 'accept').status_code, 404)

    def test_parent_with_an_account_is_notified_by_phone(self):
        dad = User.objects.create_user('dad@example.com', PASSWORD, phone='+15552223333', phone_verified=True)
        kid = self.add_youth()
        self.invite(self.parent, kid, phone='555-222-3333')
        self.assertEqual(len(mail.outbox), 0)
        note = self.notes(dad)['notifications'][0]
        # The coach can text an invite again right away; it replaces the one in the notification.
        self.invite(self.parent, kid, phone='555-222-3333')
        self.assertEqual(self.answer(dad, note['parentInvite']['id'], 'accept').status_code, 404)
        notes = self.notes(dad)['notifications']
        self.assertEqual(len(notes), 1)
        self.assertEqual(self.answer(dad, notes[0]['parentInvite']['id'], 'decline').status_code, 200)
        self.assertFalse(Link.objects.filter(manager=dad).exists())
        self.assertEqual(self.notes(dad)['notifications'][0]['parentInvite']['status'], 'declined')
        self.assertEqual(ParentInvite.objects.count(), 0)

    def test_only_confirmed_addresses_of_other_people_are_notified(self):
        User.objects.create_user('mom@example.com', PASSWORD)
        kid = self.add_youth()
        self.invite(self.parent, kid, email='mom@example.com')
        self.parent.email_verified = True
        self.parent.save()
        self.invite(self.parent, self.add_youth(firstName='Two'), expect=400, email=self.parent.email)
        self.assertEqual(Notification.objects.filter(kind='parent_invite').count(), 0)

    def test_accepting_the_link_answers_the_notification(self):
        mom = User.objects.create_user('mom@example.com', PASSWORD, email_verified=True)
        kid = self.add_youth()
        self.invite(self.parent, kid, email='mom@example.com')
        self.assertEqual(self.accept(mom, self.invite_token()).status_code, 200)
        res = self.notes(mom)
        self.assertEqual((res['unread'], res['notifications'][0]['parentInvite']['status']), (0, 'accepted'))

    def test_someone_else_cant_answer_the_invite(self):
        User.objects.create_user('mom@example.com', PASSWORD, email_verified=True)
        kid = self.add_youth()
        self.invite(self.parent, kid, email='mom@example.com')
        invite = ParentInvite.objects.get()
        stranger = User.objects.create_user('s@example.com', PASSWORD)
        self.assertEqual(self.answer(stranger, invite.id, 'accept').status_code, 404)
        self.assertFalse(Link.objects.filter(manager=stranger).exists())

    def test_expired_or_wrong_invite_fails(self):
        kid = self.add_youth()
        self.invite(self.parent, kid, email='mom@example.com')
        token = self.invite_token()
        parent = User.objects.create_user('p@example.com', PASSWORD, is_parent=True)
        for bad in ['nope', '', None, 'x' * 500]:
            self.assertEqual(self.accept(parent, bad).status_code, 400, bad)
        ParentInvite.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.accept(parent, token).status_code, 400)


def years_ago(years, days=0):
    today = timezone.localdate()
    return (today.replace(year=today.year - years) - timedelta(days=days)).isoformat()


class TimezoneTests(TestCase):
    def test_people_say_where_they_live(self):
        user = User.objects.create_user('pat@example.com', None, is_parent=True)
        client = client_for(user)
        self.assertIsNone(client.get('/api/auth/me/').data['timezone'])
        self.assertEqual(client.put('/api/auth/me/', {'timezone': 'Mars/Olympus'}, format='json').status_code, 400)
        self.assertEqual(client.put('/api/auth/me/', {'timezone': 'America/Denver'}, format='json').data['timezone'], 'America/Denver')
        self.assertEqual(client.get('/api/auth/me/').data['timezone'], 'America/Denver')


class AccountTypeTests(TestCase):
    def setUp(self):
        self.parent = User.objects.create_user('parent@example.com', PASSWORD, is_parent=True)
        res = client_for(self.parent).post('/api/auth/youth/', {
            'firstName': 'Kid', 'birthDate': years_ago(18), 'email': 'kid@example.com',
        }, format='json')
        self.kid = User.objects.get(pk=res.data['user']['id'])
        client_for(self.parent).post('/api/auth/parent-invites/', {'youthId': self.kid.pk, 'email': 'p@example.com'}, format='json')

    def switch(self, user, **body):
        return client_for(user).post('/api/auth/account-type/', body, format='json')

    def test_adults_choose_any_of_player_coach_and_parent(self):
        for roles in [['coach'], ['player', 'parent'], ['player', 'coach', 'parent']]:
            res = self.switch(self.parent, roles=roles)
            self.assertEqual(res.status_code, 200)
            self.assertEqual((res.data['type'], res.data['roles']), ('adult', roles))
        self.assertEqual(self.switch(self.parent, roles=[]).status_code, 400)
        self.assertEqual(self.switch(self.parent, roles=['youth']).status_code, 400)
        self.assertEqual(self.switch(self.parent, roles=['referee']).status_code, 400)

    def test_youth_switches_at_18_with_a_verified_email(self):
        User.objects.filter(pk=self.kid.pk).update(email_verified=True)
        self.kid.refresh_from_db()
        res = self.switch(self.kid, roles=['player'])
        self.assertEqual(res.status_code, 200)
        self.kid.refresh_from_db()
        self.assertEqual((self.kid.type, self.kid.roles), ('adult', ['player']))
        # They run the account now, and log in with codes to their email.
        self.assertTrue(self.kid.claimed)
        self.assertFalse(ParentInvite.objects.filter(youth=self.kid).exists())
        # Their parent is still linked.
        self.assertTrue(Link.objects.filter(manager=self.parent, member=self.kid, deleted=False).exists())

    def test_youth_needs_a_verified_email_or_phone(self):
        res = self.switch(self.kid, roles=['player'])
        self.assertEqual(res.status_code, 403)
        self.assertIn('Verify', res.data['error'])
        User.objects.filter(pk=self.kid.pk).update(phone='+15551234567', phone_verified=True)
        self.kid.refresh_from_db()
        self.assertEqual(self.switch(self.kid, roles=['coach']).status_code, 200)

    def test_youth_under_18_cant_switch(self):
        User.objects.filter(pk=self.kid.pk).update(email_verified=True, birth_date=years_ago(18, days=-1))
        self.kid.refresh_from_db()
        self.assertEqual(self.kid.age, 17)
        res = self.switch(self.kid, roles=['player'])
        self.assertEqual(res.status_code, 403)
        self.assertIn('18', res.data['error'])
        self.assertEqual(User.objects.get(pk=self.kid.pk).type, 'youth')


class CorsTests(TestCase):
    @override_settings(CORS_ALLOW_ALL_ORIGINS=False, CORS_ALLOWED_ORIGINS=['https://web.example.com'])
    def test_website_can_call_the_api(self):
        res = self.client.options(
            '/api/auth/code/', HTTP_ORIGIN='https://web.example.com', HTTP_ACCESS_CONTROL_REQUEST_METHOD='POST'
        )
        self.assertEqual(res['Access-Control-Allow-Origin'], 'https://web.example.com')
        res = self.client.options(
            '/api/auth/code/', HTTP_ORIGIN='https://evil.example.com', HTTP_ACCESS_CONTROL_REQUEST_METHOD='POST'
        )
        self.assertNotIn('Access-Control-Allow-Origin', res)


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class ProfilePhotoTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.user = User.objects.create_user('pat@example.com', 'pw-12345678', is_parent=True)
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def put(self, url='/api/auth/photo/', photo=None):
        return self.client.put(url, {'photo': photo or photo_file()}, format='multipart')

    def test_set_get_and_remove(self):
        self.assertEqual(self.client.get('/api/auth/photo/').data, {'photo': None})
        res = self.put()
        self.assertEqual(self.client.get('/api/auth/photo/').data['photo'], res.data['photo'])
        # Anyone with its address sees it, without logging in.
        self.assertEqual(Image.open(BytesIO(photo_at(res.data['photo']))).size, (20, 20))
        self.assertEqual(self.client.delete('/api/auth/photo/').data, {'photo': None})
        self.assertEqual(APIClient().get(res.data['photo']).status_code, 404)

    def test_photos_are_turned_upright_shrunk_and_cleaned_like_any_upload(self):
        exif = Image.Exif()
        exif[0x0112] = 6  # taken with the phone turned sideways
        exif[0x010E] = 'At home'  # a description, standing in for a location
        url = self.put(photo=photo_file('JPEG', (2000, 1000), exif=exif.tobytes())).data['photo']
        saved = Image.open(BytesIO(photo_at(url)))
        self.assertEqual((saved.format, saved.size, dict(saved.getexif())), ('JPEG', (400, 800), {}))
        # Any kind of photo the gallery takes, saved as a JPEG (or PNG when it has see-through parts).
        self.assertEqual(Image.open(BytesIO(photo_at(self.put(photo=photo_file('WEBP')).data['photo']))).format, 'JPEG')

    def test_a_new_photo_has_a_new_address_and_the_old_file_goes(self):
        first = self.put().data['photo']
        name = ProfilePhoto.objects.get().file.name
        with self.captureOnCommitCallbacks(execute=True):
            second = self.put().data['photo']
        self.assertNotEqual(first, second)
        photo = ProfilePhoto.objects.get()
        self.assertFalse(photo.file.storage.exists(name))
        # And when the person is deleted.
        with self.captureOnCommitCallbacks(execute=True):
            self.user.delete()
        self.assertFalse(photo.file.storage.exists(photo.file.name))

    def test_photos_are_sent_by_address(self):
        add_photo(ProfilePhoto, b'\xff\xd8\xffphoto', 'image/jpeg', user=self.user)
        url = self.client.get('/api/auth/photo/').data['photo']
        self.assertRegex(url, r'^/api/photos/[0-9a-f]{32}/$')
        res = APIClient().get(url)
        self.assertEqual((res['Content-Type'], photo_at(url)), ('image/jpeg', b'\xff\xd8\xffphoto'))
        self.assertEqual(APIClient().get('/api/photos/nope/').status_code, 404)

    def test_only_your_own(self):
        self.put()
        other = APIClient()
        other.force_authenticate(User.objects.create_user('x@example.com', 'pw-12345678'))
        self.assertEqual(other.get('/api/auth/photo/').data, {'photo': None})
        self.assertEqual(APIClient().get('/api/auth/photo/').status_code, 401)

    def test_bad_photos_are_refused(self):
        self.assertEqual(self.client.put('/api/auth/photo/', {}, format='multipart').data['error'], 'Choose a photo.')
        video = SimpleUploadedFile('clip.mp4', b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 100)
        for upload in [SimpleUploadedFile('a.txt', b'hello'), video]:
            self.assertEqual(self.put(photo=upload).data['error'], 'Upload a JPEG, PNG, GIF, WebP, AVIF, or HEIC photo.')
        broken = SimpleUploadedFile('photo.jpg', b'\xff\xd8\xff' + b'\0' * 100)
        self.assertIn("couldn't be read", self.put(photo=broken).data['error'])
        with patch('gallery.views.MAX_PHOTO_BYTES', 10):
            self.assertIn('too big', self.put().data['error'])
        self.assertFalse(ProfilePhoto.objects.exists())

    @override_settings(YOUTH_PROFILE_PHOTOS=True)
    def test_parents_and_coaches_set_their_youth_players_photo(self):
        kid = User.objects.create_user(type='youth', first_name='Kim')
        Link.objects.create(manager=self.user, member=kid, updated_at=timezone.now(), version=0)
        url = f'/api/auth/photo/?userId={kid.id}'
        self.assertEqual(self.put(url).status_code, 200)
        photo = self.client.get(url).data['photo']
        self.assertIsNotNone(photo)
        # The kid sees it on their own account; the parent's own photo is separate.
        kid_client = APIClient()
        kid_client.force_authenticate(kid)
        self.assertEqual(kid_client.get('/api/auth/photo/').data['photo'], photo)
        self.assertEqual(self.client.get('/api/auth/photo/').data['photo'], None)
        self.assertEqual(self.client.delete(url).data, {'photo': None})

    def test_youth_have_no_pictures_while_they_are_off(self):
        kid = User.objects.create_user(type='youth', first_name='Kim')
        Link.objects.create(manager=self.user, member=kid, updated_at=timezone.now(), version=0)
        url = f'/api/auth/photo/?userId={kid.id}'
        with self.settings(YOUTH_PROFILE_PHOTOS=True):
            saved = self.put(url).data['photo']
        # It's kept, but not shown or served, and nobody can change it, the youth included.
        self.assertEqual(self.client.get(url).data, {'photo': None})
        self.assertEqual(self.client.get(saved).status_code, 404)
        self.assertEqual(self.put(url).status_code, 403)
        self.assertEqual(self.client.delete(url).status_code, 403)
        kid_client = APIClient()
        kid_client.force_authenticate(kid)
        self.assertEqual(kid_client.get('/api/auth/photo/').data, {'photo': None})
        self.assertEqual(kid_client.put('/api/auth/photo/', {'photo': photo_file()}, format='multipart').status_code, 403)
        self.assertFalse(kid_client.get('/api/auth/me/').data['photoWaiting'])
        # Turned back on, it's there again.
        with self.settings(YOUTH_PROFILE_PHOTOS=True):
            self.assertEqual(self.client.get(url).data['photo'], saved)
            self.assertEqual(self.client.get(saved).status_code, 200)

    def test_not_other_peoples_players(self):
        kid = User.objects.create_user(type='youth', first_name='Kim')
        adult = User.objects.create_user('a@example.com', 'pw-12345678')
        for target in (kid, adult):
            self.assertEqual(self.put(f'/api/auth/photo/?userId={target.id}').status_code, 404)
        self.assertEqual(self.client.get('/api/auth/photo/?userId=abc').status_code, 404)


class SentEmailTests(TestCase):
    def test_emails_are_saved(self):
        stream = io.StringIO()
        with override_settings(MAILERS={'default': {'BACKEND': 'accounts.mail.ConsoleBackend', 'OPTIONS': {'stream': stream}}}):
            send_mail('Verify your email', 'Your code is 123456.', 'from@example.com', ['pat@example.com'])
        email = SentEmail.objects.get()
        self.assertEqual((email.to, email.subject, email.body, email.status), ('pat@example.com', 'Verify your email', 'Your code is 123456.', 'printed'))
        self.assertIn('Verify your email', stream.getvalue())

    @override_settings(EMAIL_COPY_TO='copies@example.com')
    def test_everygamehq_gets_a_copy_without_the_code_or_unsubscribe_headers(self):
        send('Your login code', 'Your code is 123456.', 'pat@example.com', SentEmail.Type.LOGIN_CODE, secret='123456',
             headers={'List-Unsubscribe': '<https://example.com/stop>'})
        email, copy = mail.outbox
        self.assertEqual((email.to, email.subject), (['pat@example.com'], 'Your login code'))
        self.assertIn('123456', email.body)
        self.assertEqual(copy.to, ['copies@example.com'])
        self.assertEqual(copy.subject, '[Copy to pat@example.com] Your login code')
        self.assertEqual(copy.body, 'Your code is ******.')
        self.assertNotIn('123456', copy.alternatives[0][0])
        self.assertNotIn('List-Unsubscribe', copy.extra_headers)

    def test_no_copy_without_an_address(self):
        send('Hi', 'Body', 'pat@example.com', SentEmail.Type.OTHER)
        self.assertEqual(len(mail.outbox), 1)

    RESEND = {'default': {'BACKEND': 'accounts.mail.ResendBackend', 'OPTIONS': {'api_key': 're_test'}}}

    def test_resend_gets_the_email_over_https(self):
        response = io.BytesIO(b'{"id": "49a3999c"}')
        with override_settings(MAILERS=self.RESEND), patch('urllib.request.urlopen', return_value=response) as urlopen:
            send_mail('Hi', 'Body', 'from@example.com', ['pat@example.com'], html_message='<p>Body</p>')
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, 'https://api.resend.com/emails')
        self.assertEqual(request.get_header('Authorization'), 'Bearer re_test')
        payload = json.loads(request.data)
        self.assertEqual(payload, {'from': 'from@example.com', 'to': ['pat@example.com'], 'subject': 'Hi', 'text': 'Body', 'html': '<p>Body</p>'})
        self.assertEqual(SentEmail.objects.get().status, 'sent')

    def test_failures_are_saved_too(self):
        refused = urllib.error.HTTPError('https://api.resend.com/emails', 403, 'Forbidden', {}, io.BytesIO(b'{"message": "Domain not verified"}'))
        with override_settings(MAILERS=self.RESEND), patch('urllib.request.urlopen', side_effect=refused), self.assertRaises(OSError):
            send_mail('Hi', 'Body', 'from@example.com', ['pat@example.com'])
        email = SentEmail.objects.get()
        self.assertEqual(email.status, 'failed')
        self.assertIn('Domain not verified', email.error)

    def test_each_email_says_what_it_is_and_who_caused_it(self):
        recording = {'default': {'BACKEND': 'accounts.mail.ConsoleBackend', 'OPTIONS': {'stream': io.StringIO()}}}
        client = APIClient()
        with override_settings(MAILERS=recording), self.captureOnCommitCallbacks(execute=True):
            body = {'firstName': 'Pat', 'lastName': 'Lee', 'roles': ['parent'], 'email': 'pat@example.com',
                    'phone': '555-123-4567', 'birthDate': '1985-03-02'}
            with override_settings(TWILIO_ACCOUNT_SID='AC-test'), patch('accounts.sms.send_text'):
                client.post('/api/auth/register/', body, format='json')
            parent = User.objects.get(email='pat@example.com')
            client.force_authenticate(parent)
            kid = {'firstName': 'Kim', 'lastName': 'Lee', 'birthDate': '2015-04-01', 'email': 'kim@example.com'}
            res = client.post('/api/auth/youth/', kid, format='json')
            invite = {'youthId': res.data['user']['id'], 'email': 'other-parent@example.com'}
            self.assertEqual(client.post('/api/auth/parent-invites/', invite, format='json').status_code, 201)
            APIClient().post('/api/auth/code/', {'identifier': 'kim@example.com'}, format='json')
        # The invite goes out once its transaction commits, so order by type rather than time.
        sent = sorted((e.email_type, e.to, e.triggered_by or 0) for e in SentEmail.objects.all())
        self.assertEqual(sent, [
            # Asked for by someone not logged in.
            ('login_code', 'kim@example.com', 0),
            ('parent_invite', 'other-parent@example.com', parent),
        ])

    def test_each_kind_comes_from_its_own_subdomain(self):
        for email_type in ['login_code', 'notification', 'event_news', 'coach_message', 'other']:
            send('Hi', 'Body', 'pat@example.com', email_type)
        sent = {m.email_type: m.from_email for m in mail.outbox}
        self.assertEqual(sent, {
            'login_code': 'EveryGameHQ <no-reply@mail.everygamehq.com>',
            'other': 'EveryGameHQ <no-reply@mail.everygamehq.com>',
            'notification': 'EveryGameHQ <no-reply@notify.everygamehq.com>',
            'event_news': 'EveryGameHQ <no-reply@notify.everygamehq.com>',
            'coach_message': 'EveryGameHQ <no-reply@outreach.everygamehq.com>',
        })


@override_settings(WEB_APP_URL='https://web.example.com')
class EmailLayoutTests(TestCase):
    def send(self, body, secret=None):
        mail.outbox.clear()
        send('Hi', body, 'pat@example.com', SentEmail.Type.OTHER, secret=secret)
        [email] = mail.outbox
        return email.body, email.alternatives[0][0]

    def test_every_email_has_an_html_version_with_the_logo(self):
        text, html = self.send('Pat changed Practice.')
        self.assertEqual(text, 'Pat changed Practice.')
        # The one that shows up on light and dark backgrounds, since Gmail can't switch between them.
        self.assertIn('src="https://web.example.com/email/logo-dark.png"', html)
        self.assertIn('Pat changed Practice.', html)

    def test_the_first_link_is_a_button_and_what_follows_is_small_print(self):
        _, html = self.send(
            'Pat invited you to Camp.\n\nSee it and sign up: https://web.example.com/events/4\n\n'
            'You get these emails about messages from coaches. To change what you get, go to your notification '
            'settings: https://web.example.com/account/notifications'
        )
        self.assertRegex(html, r'<a href="https://web.example.com/events/4" style="[^"]*background:#d9480f[^"]*">See it and sign up</a>')
        small = html[html.index('class="small"'):]
        self.assertIn('You get these emails about messages from coaches. <a href="https://web.example.com/account/notifications" '
                      'style="color:inherit">To change what you get, go to your notification settings</a>.', small)

    def test_a_long_reason_for_a_link_stays_as_text_above_the_button(self):
        _, html = self.send("Open this link to connect your account to Ezra's and follow their practice:\nhttps://x.example.com/i/1/")
        self.assertIn("Open this link to connect your account to Ezra&#x27;s and follow their practice.</p>", html)
        self.assertIn('>Open EveryGameHQ</a>', html)

    def test_lists_link_each_item(self):
        _, html = self.send('Photos and videos\n- Sam tagged Kim in a photo.\n  https://web.example.com/photos/7\n- Lee left.')
        self.assertIn('font-weight:700">Photos and videos</p>', html)
        self.assertIn('<li style="margin:0 0 6px"><a href="https://web.example.com/photos/7" style="color:#1971c2">Sam tagged Kim in a photo.</a></li>', html)
        self.assertIn('<li style="margin:0 0 6px">Lee left.</li>', html)

    def test_codes_are_large_and_hidden_in_the_saved_copy(self):
        recording = {'default': {'BACKEND': 'accounts.mail.ConsoleBackend', 'OPTIONS': {'stream': io.StringIO()}}}
        with override_settings(MAILERS=recording, DEBUG=False):
            send('Your code', 'Your login code is 482913.', 'pat@example.com', SentEmail.Type.LOGIN_CODE, secret='482913')
        saved = SentEmail.objects.get()
        self.assertIn('letter-spacing:6px', saved.html)
        self.assertNotIn('482913', saved.html + saved.body)

    def test_what_people_write_is_escaped(self):
        _, html = self.send('<b>Hi</b> & welcome')
        self.assertIn('&lt;b&gt;Hi&lt;/b&gt; &amp; welcome', html)

    @override_settings(WEB_APP_URL='')
    def test_no_logo_without_a_website(self):
        self.assertNotIn('<img', self.send('Hi')[1])


class UsernameTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('sam@example.com', None, first_name='Sam', is_player=True)

    def set_username(self, username, user=None, updated_at=T):
        user = user or self.user
        record = {'id': user.pk, 'firstName': user.first_name, 'lastName': '', 'email': user.email,
                  'username': username, 'updatedAt': updated_at}
        return client_for(user).post('/api/sync/', {'cursor': 0, 'changes': {'users': [record]}}, format='json').data

    def test_set_by_editing_your_profile_and_kept_lowercase(self):
        self.assertEqual(self.set_username(' Sam_Lee-3 ')['rejected'], [])
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, 'sam_lee-3')
        self.assertEqual(client_for(self.user).get('/api/auth/me/').data['username'], 'sam_lee-3')

    def test_no_spaces_or_odd_characters_and_three_to_thirty_long(self):
        for bad in ['sam lee', 'sam.lee', 'sam!', 'sa', 'x' * 31, 'säm']:
            rejected = self.set_username(bad)['rejected']
            self.assertEqual(len(rejected), 1, bad)
            self.assertIn('no spaces', rejected[0]['reason'])

    def test_taken_whatever_the_case(self):
        other = User.objects.create_user('pat@example.com', None, first_name='Pat')
        self.set_username('hooper', other)
        self.assertEqual(self.set_username('HOOPER')['rejected'][0]['reason'], 'That username is taken.')

    def test_left_alone_by_edits_without_it_and_cleared_when_blank(self):
        self.set_username('hooper')
        record = {'id': self.user.pk, 'firstName': 'Samuel', 'lastName': '', 'email': self.user.email, 'updatedAt': T + 1}
        client_for(self.user).post('/api/sync/', {'cursor': 0, 'changes': {'users': [record]}}, format='json')
        self.user.refresh_from_db()
        self.assertEqual((self.user.first_name, self.user.username), ('Samuel', 'hooper'))
        self.set_username('', updated_at=T + 2)
        self.user.refresh_from_db()
        self.assertIsNone(self.user.username)


class ProfilePageTests(TestCase):
    def setUp(self):
        from .test_coaching import coach_team

        self.coach = User.objects.create_user(
            'coach@example.com', None, first_name='Pat', last_name='Coach', is_coach=True, username='coachpat',
            birth_date=date(1985, 1, 1),
        )
        self.player = User.objects.create_user(
            'sam@example.com', None, first_name='Sam', last_name='Reed', is_player=True, username='samreed',
            birth_date=date(2000, 1, 1),
        )
        self.team = coach_team(self.coach, self.player)
        self.parent = User.objects.create_user('parent@example.com', None, first_name='Alex', is_parent=True)
        self.kid = User.objects.create_user(
            'kid@example.com', None, first_name='Kid', last_name='Lee', type=User.Type.YOUTH, username='kidlee'
        )
        Link.objects.create(manager=self.parent, member=self.kid, updated_at=timezone.now(), version=next_version())

    def page(self, role, username, user=None):
        return (client_for(user) if user else APIClient()).get(f'/api/people/{role}/{username}/')

    def test_pages_by_username_and_role(self):
        res = self.page('coach', 'CoachPat')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['user']['firstName'], 'Pat')
        self.assertEqual(res.data['events'], [])
        self.assertNotIn('email', res.data['user'])
        res = self.page('player', 'samreed')
        self.assertEqual(res.data['user']['lastName'], 'Reed')
        self.assertEqual((res.data['canSeeStats'], res.data['yourLink'], res.data['youCoach']), (False, None, False))
        # Their coach sees their stats while they coach them.
        res = self.page('player', 'samreed', self.coach)
        self.assertEqual((res.data['canSeeStats'], res.data['yourLink'], res.data['youCoach']), (True, None, True))
        self.team.members.update(left_at=timezone.now())
        self.assertFalse(self.page('player', 'samreed', self.coach).data['canSeeStats'])
        self.assertIsNone(self.page('player', 'samreed', self.parent).data['yourLink'])
        self.assertEqual(self.page('player', 'coachpat').status_code, 404)
        self.assertEqual(self.page('coach', 'samreed').status_code, 404)
        self.assertEqual(self.page('coach', 'nobody').status_code, 404)
        self.assertEqual(self.page('referee', 'coachpat').status_code, 404)

    def test_coaches_choose_to_show_their_email_and_phone_to_people_logged_in(self):
        self.coach.phone = '+15551234567'
        self.coach.save()
        page = self.page('coach', 'coachpat', self.parent).data
        self.assertNotIn('email', page)
        self.assertNotIn('phone', page)
        res = client_for(self.coach).put('/api/auth/me/', {'coachPageEmail': True}, format='json')
        self.assertEqual((res.data['coachPageEmail'], res.data['coachPagePhone']), (True, False))
        page = self.page('coach', 'coachpat', self.parent).data
        self.assertEqual(page['email'], 'coach@example.com')
        self.assertNotIn('phone', page)
        client_for(self.coach).put('/api/auth/me/', {'coachPagePhone': True}, format='json')
        self.assertEqual(self.page('coach', 'coachpat', self.parent).data['phone'], '+15551234567')
        # Nobody who isn't logged in sees them.
        page = self.page('coach', 'coachpat').data
        self.assertNotIn('email', page)
        self.assertNotIn('phone', page)
        # Only coaches have a coach page to show them on.
        self.assertEqual(client_for(self.parent).put('/api/auth/me/', {'coachPageEmail': True}, format='json').status_code, 403)
        self.assertEqual(client_for(self.coach).put('/api/auth/me/', {'coachPageEmail': 'yes'}, format='json').status_code, 400)

    def test_only_adults_of_18_or_over_have_pages(self):
        # A youth has none, and it looks just like a username nobody has.
        self.assertEqual(self.page('player', 'kidlee').data, self.page('player', 'nobody-here').data)
        self.assertEqual(self.page('player', 'kidlee').status_code, 404)
        self.assertFalse(public_json(self.kid)['hasPage'])
        # Nor does an adult account without a date of birth, or one under 18, player or coach.
        User.objects.filter(pk=self.player.pk).update(birth_date=None)
        self.assertEqual(self.page('player', 'samreed').status_code, 404)
        User.objects.filter(pk=self.player.pk).update(birth_date=years_ago(18, days=-1), is_coach=True)
        self.assertEqual(self.page('player', 'samreed').status_code, 404)
        self.assertEqual(self.page('coach', 'samreed').status_code, 404)
        self.player.refresh_from_db()
        self.assertFalse(public_json(self.player)['hasPage'])
        # From their 18th birthday, both pages show.
        User.objects.filter(pk=self.player.pk).update(birth_date=years_ago(18))
        self.assertEqual(self.page('player', 'samreed').status_code, 200)
        self.assertEqual(self.page('coach', 'samreed').status_code, 200)
        self.player.refresh_from_db()
        self.assertTrue(public_json(self.player)['hasPage'])

    @override_settings(PUBLIC_PAGE_MIN_AGE=None)
    def test_pages_for_everyone_can_be_turned_back_on(self):
        res = self.page('player', 'kidlee')
        self.assertEqual(res.status_code, 200)
        # A youth shows only their last initial.
        self.assertEqual(res.data['user']['lastName'], 'L.')

    def test_parent_sees_their_children_on_a_coach_page(self):
        from teams.models import TeamMember

        children = self.page('coach', 'coachpat', self.parent).data['children']
        self.assertEqual(children, [{'id': self.kid.pk, 'name': 'Kid Lee', 'coached': False}])
        TeamMember.objects.create(team=self.team, player=self.kid)
        self.assertTrue(self.page('coach', 'coachpat', self.parent).data['children'][0]['coached'])
        self.assertNotIn('children', self.page('coach', 'coachpat').data)

    def test_not_a_coach(self):
        self.coach.is_coach = False
        self.coach.save()
        self.assertEqual(self.page('coach', 'coachpat').status_code, 404)


class GuardianRequestTests(TestCase):
    def setUp(self):
        today = timezone.localdate()
        self.player = User.objects.create_user(
            'player@example.com', None, first_name='Sam', is_player=True, birth_date=today.replace(year=today.year - 16),
        )
        self.mom = User.objects.create_user('mom@example.com', None, first_name='Pat', username='pat_lee', is_player=True)

    def ask(self, username='pat_lee', player=None, **data):
        return client_for(player or self.player).post('/api/guardian-requests/', {'username': username} | data, format='json')

    def answer(self, request_id, answer, user=None):
        return client_for(user or self.mom).post(f'/api/guardian-requests/{request_id}/', {'answer': answer}, format='json')

    def test_accepting_makes_them_the_players_parent(self):
        res = self.ask(relationship='guardian')
        self.assertEqual(res.status_code, 201)
        note = Notification.objects.get(user=self.mom)
        self.assertEqual(note.kind, 'guardian_request')
        # Waiting for an answer, so it stays unread.
        client_for(self.mom).post('/api/notifications/read/')
        self.assertEqual(client_for(self.mom).get('/api/notifications/').data['unread'], 1)
        self.assertEqual(client_for(self.player).get('/api/guardian-requests/').data['requests'][0]['id'], res.data['id'])

        self.assertEqual(self.answer(res.data['id'], 'accept', user=self.player).status_code, 403)
        self.assertEqual(self.answer(res.data['id'], 'accept').status_code, 200)
        self.assertEqual(Link.objects.get(manager=self.mom, member=self.player).relationship, 'guardian')
        self.mom.refresh_from_db()
        self.assertTrue(self.mom.is_parent)
        self.assertEqual(Notification.objects.get(user=self.player).kind, 'guardian_request_answered')
        self.assertEqual(client_for(self.player).get('/api/guardian-requests/').data['requests'], [])

        # Now they can sign the player up for events.
        from scheduling.family import family
        self.assertIn(self.player, family(self.mom))
        self.assertEqual(self.ask().status_code, 400)  # already their parent

    def test_deny_and_take_back(self):
        first = self.ask().data['id']
        self.assertEqual(self.ask().status_code, 409)
        self.assertEqual(self.answer(first, 'deny').status_code, 200)
        self.assertFalse(Link.objects.exists())
        second = self.ask().data['id']
        self.assertEqual(client_for(self.player).delete(f'/api/guardian-requests/{second}/').status_code, 200)
        self.assertEqual(self.answer(second, 'accept').status_code, 409)
        self.assertFalse(Notification.objects.filter(guardian_request_id=second).exists())

    def test_only_players_under_19_can_ask(self):
        today = timezone.localdate()
        self.player.birth_date = today.replace(year=today.year - 19)
        self.player.save()
        self.assertEqual(self.ask().status_code, 403)
        self.player.birth_date = None
        self.player.save()
        self.assertEqual(self.ask().status_code, 403)
        self.assertEqual(self.ask(player=self.mom, username='nobody').status_code, 403)

    def test_who_can_be_asked(self):
        self.assertEqual(self.ask('nobody').status_code, 404)
        self.player.username = 'sam'
        self.player.save()
        self.assertEqual(self.ask('sam').status_code, 400)
        User.objects.create(email='kid@example.com', username='kid', type='youth')
        self.assertEqual(self.ask('kid').status_code, 404)
        self.assertEqual(self.ask(relationship='boss').status_code, 400)


class YouthPeopleTests(TestCase):
    def setUp(self):
        self.parent = User.objects.create_user('parent@example.com', PASSWORD, is_parent=True, first_name='Pat')
        self.dad = User.objects.create_user('dad@example.com', PASSWORD, is_parent=True, first_name='Dan', phone='+15551234567')
        self.coach = User.objects.create_user('coach@example.com', PASSWORD, is_coach=True, first_name='Cole')
        res = client_for(self.parent).post('/api/auth/youth/', {
            'firstName': 'Kid', 'lastName': 'Lee', 'birthDate': '2015-04-01', 'relationship': 'grandmother',
        }, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.kid = User.objects.get(pk=res.data['user']['id'])
        Link.objects.create(manager=self.dad, member=self.kid, updated_at=timezone.now(), version=next_version())

    def people(self, user):
        return client_for(user).get(f'/api/auth/youth/{self.kid.pk}/people/')

    def test_family_see_each_other(self):
        res = self.people(self.dad)
        self.assertEqual(
            [(p['user']['firstName'], p['relationship'], p['email'], p['phone'], p['you']) for p in res.data['people']],
            [('Dan', None, 'dad@example.com', '+15551234567', True), ('Pat', 'grandmother', 'parent@example.com', None, False)],
        )

    def test_removed_links_are_left_out(self):
        Link.objects.filter(manager=self.dad).update(deleted=True)
        self.assertEqual([p['user']['firstName'] for p in self.people(self.parent).data['people']], ['Pat'])
        self.assertEqual(self.people(self.dad).status_code, 404)

    def test_coaches_and_others_cant_see_them(self):
        from .test_coaching import coach_team

        coach_team(self.coach, self.kid)
        self.assertEqual(self.people(self.coach).status_code, 404)


class SentTextTests(TestCase):
    """Texts are saved like emails, and outside of development the saved copies hide login codes."""

    def setUp(self):
        self.user = User.objects.create_user(
            'pat@example.com', PASSWORD, email_verified=True, phone='+15551234567', phone_verified=True,
        )
        cache.clear()

    def ask_for_code(self, identifier):
        recording = {'default': {'BACKEND': 'accounts.mail.ConsoleBackend', 'OPTIONS': {'stream': io.StringIO()}}}
        with override_settings(MAILERS=recording), self.captureOnCommitCallbacks(execute=True):
            res = APIClient().post('/api/auth/code/', {'identifier': identifier}, format='json')
        self.assertEqual(res.status_code, 200, res.data)

    def test_a_sent_text_is_saved_without_its_code(self):
        with override_settings(TWILIO_ACCOUNT_SID='AC-test'), patch('accounts.sms.send_through_twilio') as twilio:
            self.ask_for_code('+15551234567')
        code = re.search(r'\b(\d{6})\b', twilio.call_args.args[1]).group(1)
        text = SentText.objects.get()
        self.assertEqual((text.to, text.text_type, text.status), ('+15551234567', 'login_code', 'sent'))
        self.assertIn('******', text.body)
        self.assertNotIn(code, text.body)

    def test_a_failed_text_is_saved_with_the_error(self):
        failing = patch('accounts.sms.send_through_twilio', side_effect=OSError('Twilio refused the text: no'))
        with override_settings(TWILIO_ACCOUNT_SID='AC-test'), failing:
            APIClient().post('/api/auth/code/', {'identifier': '+15551234567'}, format='json')
        text = SentText.objects.get()
        self.assertEqual((text.status, text.error), ('failed', 'Twilio refused the text: no'))

    def test_while_developing_texts_are_printed_and_saved_with_their_code(self):
        with override_settings(DEBUG=True, TWILIO_ACCOUNT_SID=''), patch('sys.stdout', io.StringIO()) as printed:
            self.ask_for_code('+15551234567')
        code = re.search(r'\b(\d{6})\b', printed.getvalue()).group(1)
        text = SentText.objects.get()
        self.assertEqual(text.status, 'printed')
        self.assertIn(code, text.body)

    def test_a_saved_email_hides_its_code_except_while_developing(self):
        self.ask_for_code('pat@example.com')
        self.assertIn('******', SentEmail.objects.get().body)
        SentEmail.objects.all().delete()
        VerificationCode.objects.all().delete()
        with override_settings(DEBUG=True):
            self.ask_for_code('pat@example.com')
        self.assertRegex(SentEmail.objects.get().body, r'\b\d{6}\b')
