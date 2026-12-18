import shutil
from datetime import date, timedelta
from zoneinfo import ZoneInfo
from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from accounts.models import User
from accounts.tests import MEDIA_ROOT, photo_at, photo_file
from organizations.models import Organization

from .models import League, Season


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


SEASON = {'name': 'Winter 2027', 'startDate': '2027-01-09', 'endDate': '2027-03-20', 'ageCutoff': '2026-08-31'}


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class LeagueTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.admin = User.objects.create_user('admin@example.com', None, first_name='Ann', is_coach=True)
        self.other = User.objects.create_user('other@example.com', None, first_name='Oli', is_coach=True)
        self.league = League.objects.create(organization=Organization.objects.create(name='Westside Hoops'), name='Westside Hoops', slug='westside')
        self.league.admins.add(self.admin)
        self.client = client_for(self.admin)

    def add_season(self, expect=201, **fields):
        res = self.client.post('/api/leagues/westside/seasons/', SEASON | fields, format='json')
        self.assertEqual(res.status_code, expect, res.data)
        return res.data

    def add_division(self, season_id, expect=201, **fields):
        res = self.client.post(f'/api/seasons/{season_id}/divisions/', {'name': 'U12', 'low': 10, 'high': 11} | fields, format='json')
        self.assertEqual(res.status_code, expect, res.data)
        return res.data

    def test_anyone_sees_the_league_page(self):
        season = self.add_season()
        self.add_division(season['id'])
        page = APIClient().get('/api/leagues/WestSide/').data
        self.assertEqual((page['name'], page['sport'], page['youRun']), ('Westside Hoops', 'basketball', False))
        self.assertEqual([d['name'] for d in page['seasons'][0]['divisions']], ['U12'])
        self.assertTrue(self.client.get('/api/leagues/westside/').data['youRun'])
        self.assertEqual(APIClient().get('/api/leagues/nope/').status_code, 404)

    def test_only_its_admins_change_it(self):
        res = self.client.put('/api/leagues/westside/', {'name': 'Westside Youth', 'gender': 'female', 'teamMode': 'applications'}, format='json')
        self.assertEqual((res.data['name'], res.data['gender'], res.data['teamMode']), ('Westside Youth', 'female', 'applications'))
        self.assertEqual(client_for(self.other).put('/api/leagues/westside/', {'name': 'Mine'}, format='json').status_code, 403)
        self.assertEqual(APIClient().put('/api/leagues/westside/', {'name': 'Mine'}, format='json').status_code, 403)
        self.assertEqual(client_for(self.other).post('/api/leagues/westside/seasons/', SEASON, format='json').status_code, 403)
        self.assertEqual(self.client.put('/api/leagues/westside/', {'gender': 'mixed'}, format='json').status_code, 400)
        # The sport is only changed in the Django admin.
        self.client.put('/api/leagues/westside/', {'sport': 'soccer'}, format='json')
        self.assertEqual(League.objects.get().sport, 'basketball')

    def test_only_its_admins_change_its_photo(self):
        self.assertIsNone(APIClient().get('/api/leagues/westside/').data['photo'])
        url = '/api/leagues/westside/photo/'
        self.assertEqual(client_for(self.other).put(url, {'photo': photo_file()}, format='multipart').status_code, 403)
        not_a_photo = SimpleUploadedFile('a.txt', b'hello')
        self.assertEqual(self.client.put(url, {'photo': not_a_photo}, format='multipart').data['error'], 'Upload a JPEG, PNG, GIF, WebP, AVIF, or HEIC photo.')
        photo = self.client.put(url, {'photo': photo_file('JPEG', (3000, 1000))}, format='multipart').data['photo']
        # Anyone sees it on the league's page. It's shown wide, so it's kept bigger than a profile picture.
        self.assertEqual(APIClient().get('/api/leagues/westside/').data['photo'], photo)
        self.assertEqual(Image.open(BytesIO(photo_at(photo))).size, (2048, 683))
        self.assertIsNone(self.client.delete(url).data['photo'])

    def test_each_season_divides_players_its_own_way(self):
        winter = self.add_season()
        self.assertEqual(winter['divisionMethod'], 'age')
        url = f'/api/seasons/{winter["id"]}/'
        self.assertEqual(self.client.put(url, SEASON | {'divisionMethod': 'grade'}, format='json').data['divisionMethod'], 'grade')
        self.client.put(url, SEASON | {'divisionMethod': 'age'}, format='json')
        self.add_division(winter['id'])
        # Fixed once the season has divisions.
        res = self.client.put(url, SEASON | {'divisionMethod': 'grade'}, format='json')
        self.assertIn('Remove them first', res.data['error'])
        self.assertEqual(self.client.put(url, SEASON | {'name': 'Winter 27'}, format='json').status_code, 200)
        # A new season can go by grade, and the one after follows it unless it says otherwise.
        spring = self.add_season(name='Spring 2027', startDate='2027-04-01', endDate='2027-06-01', divisionMethod='grade', ageCutoff=None)
        self.assertEqual(spring['divisionMethod'], 'grade')
        self.assertEqual(self.add_division(spring['id'], name='Grades 3-5', low=3, high=5)['high'], 5)
        summer = self.add_season(name='Summer 2027', startDate='2027-07-01', endDate='2027-08-01', ageCutoff=None)
        self.assertEqual(summer['divisionMethod'], 'grade')
        self.assertEqual(Season.objects.get(pk=winter['id']).division_method, 'age')

    def test_season_dates(self):
        # By age, the cutoff date is needed.
        self.assertIn('ages are counted on', self.add_season(expect=400, ageCutoff=None)['error'])
        self.assertIn("can't end before", self.add_season(expect=400, endDate='2026-12-01')['error'])
        res = self.add_season(expect=400, registrationOpens='2026-12-01', registrationCloses='2026-11-01')
        self.assertIn("can't close before", res['error'])
        season = self.add_season(name='Spring 2027')
        res = self.client.put(f'/api/seasons/{season["id"]}/', SEASON | {'name': 'Spring'}, format='json')
        self.assertEqual(res.data['name'], 'Spring')
        self.assertEqual(self.client.delete(f'/api/seasons/{season["id"]}/').status_code, 204)

    def test_registration_fee(self):
        season = self.add_season(registrationFee=12000)
        self.assertEqual((season['registrationFee'], season['showFree']), (12000, False))
        self.assertEqual(self.client.get('/api/leagues/westside/').data['seasons'][0]['registrationFee'], 12000)
        self.assertIn('registration fee must be', self.add_season(expect=400, registrationFee=-5)['error'])
        res = self.client.put(f'/api/seasons/{season["id"]}/', SEASON | {'registrationFee': 0, 'showFree': True}, format='json')
        self.assertEqual((res.data['registrationFee'], res.data['showFree']), (0, True))
        # Left off, no fee is shown.
        res = self.client.put(f'/api/seasons/{season["id"]}/', SEASON, format='json')
        self.assertEqual((res.data['registrationFee'], res.data['showFree']), (None, False))

    def test_registration_is_open_between_its_dates(self):
        today = timezone.localdate()
        open_now = self.add_season(registrationOpens=str(today - timedelta(days=1)), registrationCloses=str(today))
        later = self.add_season(registrationOpens=str(today + timedelta(days=1)))
        self.assertEqual((open_now['registrationOpen'], later['registrationOpen']), (True, False))

    def test_division_ranges_follow_the_league(self):
        season = self.add_season()
        self.assertIn('Ages go from 1 to 99', self.add_division(season['id'], expect=400, high=120)['error'])
        self.assertIn('lower one', self.add_division(season['id'], expect=400, low=12, high=10)['error'])
        # Either end can be open.
        self.assertEqual(self.add_division(season['id'], name='Adults', low=18, high=None)['high'], None)
        self.add_division(season['id'])
        self.assertIn('already has a division named U12', self.add_division(season['id'], expect=400)['error'])
        # By grade, kindergarten is 0.
        Season.objects.update(division_method='grade')
        division = self.add_division(season['id'], name='K-2', low=0, high=2)
        self.assertEqual(self.client.put(f'/api/divisions/{division["id"]}/', {'name': 'K-2', 'low': 0, 'high': 13}, format='json').status_code, 400)
        self.assertEqual(client_for(self.other).delete(f'/api/divisions/{division["id"]}/').status_code, 403)
        self.assertEqual(self.client.delete(f'/api/divisions/{division["id"]}/').status_code, 204)

    def test_divisions_have_spots(self):
        season = self.add_season()
        division = self.add_division(season['id'], spots=48)
        self.assertEqual((division['spots'], division['spotsLeft']), (48, 48))
        # No limit when left blank.
        self.assertEqual(self.add_division(season['id'], name='U14', low=12, high=13)['spotsLeft'], None)
        self.assertIn('Spots go from 1', self.add_division(season['id'], expect=400, name='U16', spots=0)['error'])

    def test_divisions_can_override_showing_scores_and_standings(self):
        self.client.put('/api/leagues/westside/', {'showScores': True, 'showStandings': True}, format='json')
        season = self.add_season()
        young = self.add_division(season['id'], name='U8', low=6, high=7, showScores=False, showStandings=False)
        older = self.add_division(season['id'])
        self.assertEqual((young['showScores'], young['showStandings'], young['scoresSetting']), (False, False, False))
        self.assertEqual((older['showScores'], older['scoresSetting']), (True, None))
        # Divisions without their own setting follow the league's.
        self.client.put('/api/leagues/westside/', {'showScores': False}, format='json')
        shown = {d['name']: d['showScores'] for d in APIClient().get('/api/leagues/westside/').data['seasons'][0]['divisions']}
        self.assertEqual(shown, {'U8': False, 'U12': False})

    def test_admins_see_the_leagues_they_run(self):
        self.assertEqual(self.client.get('/api/auth/me/').data['leaguesRun'], [{'slug': 'westside', 'name': 'Westside Hoops'}])
        self.assertEqual(client_for(self.other).get('/api/auth/me/').data['leaguesRun'], [])

    def test_link_names_follow_the_username_rules(self):
        league = League(name='Bad', slug='Has Spaces')
        with self.assertRaises(ValidationError):
            league.clean()
        league.slug = ' EastSide '
        league.clean()
        self.assertEqual(league.slug, 'eastside')

    def test_link_names_are_unique_across_users_events_and_leagues(self):
        from scheduling.models import CoachEvent, CoachLocation

        self.other.username = 'oli'
        self.other.save()
        location = CoachLocation.objects.create(coach=self.other, name='Gym')
        CoachEvent.objects.create(coach=self.other, title='Clinic', slug='clinic', date=date(2027, 1, 9), start=600, end=660, location=location)
        for taken in ('oli', 'clinic', 'westside'):
            with self.assertRaises(ValidationError):
                League(name='New', slug=taken).clean()
        # Nor can a username or an event take a league's name.
        self.other.username = 'westside'
        with self.assertRaises(ValidationError):
            self.other.clean()
        event = CoachEvent(coach=self.other, title='Camp', slug='westside', date=date(2027, 1, 9), start=600, end=660, location=location)
        with self.assertRaises(ValidationError):
            event.clean()
        # A league keeps its own name when nothing else changes.
        self.league.clean()

    def test_admins_change_the_link_name(self):
        res = self.client.put('/api/leagues/westside/', {'slug': ' WestSide-Hoops '}, format='json')
        self.assertEqual(res.data['slug'], 'westside-hoops')
        # The old address still opens it.
        self.assertEqual(APIClient().get('/api/leagues/westside/').data['slug'], 'westside-hoops')
        User.objects.filter(pk=self.other.pk).update(username='oli')
        self.assertEqual(self.client.put('/api/leagues/westside-hoops/', {'slug': 'oli'}, format='json').data['error'], 'That link name is taken.')
        self.assertIn('3 to 30', self.client.put('/api/leagues/westside-hoops/', {'slug': 'has spaces'}, format='json').data['error'])
        self.assertIn('Give the league a link name', self.client.put('/api/leagues/westside-hoops/', {'slug': ''}, format='json').data['error'])
        self.assertEqual(client_for(self.other).put('/api/leagues/westside-hoops/', {'slug': 'mine'}, format='json').status_code, 403)

    def test_old_link_names_go_to_the_renamed_league(self):
        self.league.slug = 'westside-hoops'
        self.league.save()
        page = APIClient().get('/api/leagues/westside/')
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.data['slug'], 'westside-hoops')
        self.assertEqual(self.client.post('/api/leagues/westside/seasons/', SEASON, format='json').status_code, 201)
        # Nobody else can take the old name, but the league can go back to it.
        with self.assertRaises(ValidationError):
            League(name='New', slug='westside').clean()
        self.other.username = 'westside'
        with self.assertRaises(ValidationError):
            self.other.clean()
        self.league.slug = 'westside'
        self.league.clean()
        self.league.save()
        self.assertEqual(list(self.league.old_links.values_list('slug', flat=True)), ['westside-hoops'])


class RegistrationTests(TestCase):
    def setUp(self):
        from accounts.models import Link
        from sync.models import next_version

        self.admin = User.objects.create_user('admin@example.com', None, first_name='Ann', is_coach=True)
        self.parent = User.objects.create_user('sam@example.com', None, first_name='Sam', is_parent=True)
        self.grandma = User.objects.create_user('gran@example.com', None, first_name='Gran', is_parent=True)
        self.coach = User.objects.create_user('cam@example.com', None, first_name='Cam', is_coach=True)
        self.kid = User.objects.create_user(None, None, first_name='Kim', type=User.Type.YOUTH, birth_date=date(2015, 5, 1))
        self.kid2 = User.objects.create_user(None, None, first_name='Lee', type=User.Type.YOUTH, birth_date=date(2015, 1, 1))
        for manager, member, role in [
            (self.parent, self.kid, Link.Role.PARENT), (self.grandma, self.kid, Link.Role.PARENT),
            (self.parent, self.kid2, Link.Role.PARENT), (self.coach, self.kid, Link.Role.COACH),
        ]:
            Link.objects.create(manager=manager, member=member, role=role, updated_at=timezone.now(), version=next_version())
        self.league = League.objects.create(organization=Organization.objects.create(name='Westside Hoops'), name='Westside Hoops', slug='westside')
        self.league.admins.add(self.admin)
        self.season = self.league.seasons.create(
            name='Winter 2027', start_date=date(2027, 1, 9), end_date=date(2027, 3, 20), age_cutoff=date(2026, 8, 31)
        )
        # Kim and Lee are both 11 on the cutoff date.
        self.u12 = self.season.divisions.create(name='U12', low=10, high=11, spots=1)
        self.u14 = self.season.divisions.create(name='U14', low=12, high=13)

    def register(self, user, player, division=None, expect=201, **fields):
        body = {'playerId': player.id, 'divisionId': (division or self.u12).id} | fields
        res = client_for(user).post(f'/api/seasons/{self.season.id}/registrations/', body, format='json')
        self.assertEqual(res.status_code, expect, res.data)
        return res.data

    def kinds(self, user):
        return [n['kind'] for n in client_for(user).get('/api/notifications/').data['notifications']]

    def test_family_signs_up_and_a_full_division_has_a_waitlist(self):
        first = self.register(self.parent, self.kid, notes='Please put Kim with Coach Lee')
        self.assertEqual((first['status'], first['waitlistPosition']), ('registered', None))
        # Every family member hears about it.
        self.assertEqual((self.kinds(self.parent), self.kinds(self.grandma)), (['league_registered'], ['league_registered']))
        second = self.register(self.parent, self.kid2)
        self.assertEqual((second['status'], second['waitlistPosition']), ('waitlisted', 1))
        division = APIClient().get('/api/leagues/westside/').data['seasons'][0]['divisions'][0]
        self.assertEqual((division['spotsLeft'], division['waitlisted']), (0, 1))
        # Not twice in a season.
        self.assertIn('already signed up', self.register(self.grandma, self.kid, self.u12, expect=400)['error'])

    def test_who_can_sign_up_whom(self):
        # Coaches can't sign up the players they coach, and parents who don't play can't sign up themselves.
        self.register(self.coach, self.kid, expect=403)
        self.register(self.parent, self.parent, expect=403)
        player = User.objects.create_user('pat@example.com', None, first_name='Pat', is_player=True)
        Season.objects.update(division_method='birth_year')
        self.u14.low, self.u14.high = 1990, 2000
        self.u14.save()
        self.assertEqual(self.register(player, player, self.u14, expect=400)['error'], 'Enter your date of birth.')
        self.assertEqual(self.register(player, player, self.u14, birthDate='1995-06-01')['status'], 'registered')
        page = client_for(self.parent).get('/api/leagues/westside/').data
        self.assertEqual([p['name'] for p in page['youCanRegister']], ['Kim', 'Lee'])

    def test_only_divisions_the_player_fits(self):
        self.assertIn("will be 11 on the cutoff date, which doesn't fit U14", self.register(self.parent, self.kid, self.u14, expect=400)['error'])
        Season.objects.update(division_method='grade')
        self.assertIn('Enter the grade', self.register(self.parent, self.kid, expect=400)['error'])
        self.u12.low, self.u12.high = 5, 6
        self.u12.save()
        self.assertIn("grade 4, which doesn't fit", self.register(self.parent, self.kid, grade=4, expect=400)['error'])
        self.assertEqual(self.register(self.parent, self.kid, grade=5)['status'], 'registered')

    def test_boys_or_girls_only_leagues(self):
        League.objects.update(gender='female')
        self.assertIn('boy or a girl', self.register(self.parent, self.kid, expect=400)['error'])
        self.assertIn('is for girls or women only', self.register(self.parent, self.kid, gender='male', expect=400)['error'])
        self.register(self.parent, self.kid, gender='female')

    def test_closed_sign_ups(self):
        # Dates are in the organization's time zone.
        today = timezone.now().astimezone(ZoneInfo(self.season.zone())).date()
        self.season.registration_closes = today - timedelta(days=1)
        self.season.save()
        self.assertIn('closed', self.register(self.parent, self.kid, expect=400)['error'])

    def test_sign_ups_open_at_a_time(self):
        now = timezone.now().astimezone(ZoneInfo(self.season.zone()))
        minutes = now.hour * 60 + now.minute
        self.season.registration_opens = now.date()
        # Later today: not open yet, and the page says when.
        if minutes < 23 * 60:
            self.season.registration_opens_at = minutes + 30
            self.season.save()
            self.assertIn('closed', self.register(self.parent, self.kid, expect=400)['error'])
            shown = APIClient().get('/api/leagues/westside/').data['seasons'][0]
            self.assertEqual((shown['registrationOpen'], shown['registrationOpensAt'], shown['timezone']), (False, minutes + 30, self.season.zone()))
        # Earlier today: open.
        self.season.registration_opens_at = max(0, minutes - 30)
        self.season.save()
        self.assertEqual(self.register(self.parent, self.kid)['status'], 'registered')

    def test_a_season_keeps_its_time_zone(self):
        self.assertEqual(self.season.timezone, self.league.organization.timezone)
        url = f'/api/seasons/{self.season.id}/'
        fields = {'name': 'Winter 2027', 'startDate': '2027-01-09', 'endDate': '2027-03-20', 'ageCutoff': '2026-08-31'}
        res = client_for(self.admin).put(url, fields | {'timezone': 'America/Chicago'}, format='json')
        self.assertEqual(res.data['timezone'], 'America/Chicago')
        self.assertEqual(client_for(self.admin).put(url, fields | {'timezone': 'Mars/Base'}, format='json').data['error'], 'Choose a time zone from the list.')
        # Changing the organization's doesn't move it.
        self.league.organization.timezone = 'America/New_York'
        self.league.organization.save()
        self.assertEqual(APIClient().get('/api/leagues/westside/').data['seasons'][0]['timezone'], 'America/Chicago')
        # A new season starts with the latest one's.
        spring = {'name': 'Spring 2027', 'startDate': '2027-04-01', 'endDate': '2027-06-01', 'ageCutoff': '2027-03-01'}
        res = client_for(self.admin).post('/api/leagues/westside/seasons/', spring, format='json')
        self.assertEqual(res.data['timezone'], 'America/Chicago')

    def test_opening_time_needs_a_date(self):
        url = f'/api/seasons/{self.season.id}/'
        fields = {'name': 'Winter 2027', 'startDate': '2027-01-09', 'endDate': '2027-03-20', 'ageCutoff': '2026-08-31'}
        res = client_for(self.admin).put(url, fields | {'registrationOpensAt': 540}, format='json')
        self.assertEqual(res.data['error'], 'Enter the date sign-ups open, to open them at a time.')
        res = client_for(self.admin).put(url, fields | {'registrationOpens': '2027-01-02', 'registrationOpensAt': 1440}, format='json')
        self.assertEqual(res.data['error'], 'Enter the time sign-ups open, like 9:00 AM.')
        res = client_for(self.admin).put(url, fields | {'registrationOpens': '2027-01-02', 'registrationOpensAt': 540}, format='json')
        self.assertEqual(res.data['registrationOpensAt'], 540)

    def test_admins_see_notes_and_decide_who_comes_off_the_waitlist(self):
        self.register(self.parent, self.kid, notes='With Coach Lee')
        waiting = self.register(self.parent, self.kid2)
        self.assertEqual(client_for(self.parent).get(f'/api/seasons/{self.season.id}/registrations/').status_code, 403)
        signed_up = client_for(self.admin).get(f'/api/seasons/{self.season.id}/registrations/').data
        self.assertEqual([(r['player']['firstName'], r['notes'], r['registeredBy']['email']) for r in signed_up][0], ('Kim', 'With Coach Lee', 'sam@example.com'))
        # The family can't let themselves in.
        self.assertEqual(client_for(self.parent).put(f'/api/registrations/{waiting["id"]}/', {'status': 'registered'}, format='json').status_code, 403)
        res = client_for(self.admin).put(f'/api/registrations/{waiting["id"]}/', {'status': 'registered'}, format='json')
        self.assertEqual((res.data['status'], res.data['waitlistPosition']), ('registered', None))
        self.assertIn('league_let_in', self.kinds(self.parent))
        # Admins can go past a division's spots.
        self.assertEqual(APIClient().get('/api/leagues/westside/').data['seasons'][0]['divisions'][0]['spotsLeft'], -1)

    def test_admins_move_players_between_divisions(self):
        reg = self.register(self.parent, self.kid)
        res = client_for(self.admin).put(f'/api/registrations/{reg["id"]}/', {'divisionId': self.u14.id}, format='json')
        self.assertEqual(res.data['divisionId'], self.u14.id)
        self.assertIn('league_moved', self.kinds(self.parent))
        # Not to another season's division.
        other = self.league.seasons.create(name='Spring', start_date=date(2027, 4, 1), end_date=date(2027, 6, 1))
        elsewhere = other.divisions.create(name='U12')
        self.assertEqual(client_for(self.admin).put(f'/api/registrations/{reg["id"]}/', {'divisionId': elsewhere.id}, format='json').status_code, 400)

    def test_admins_mark_the_fee_paid(self):
        reg = self.register(self.parent, self.kid)
        self.assertFalse(reg['paid'])
        url = f'/api/registrations/{reg["id"]}/'
        self.assertEqual(client_for(self.parent).put(url, {'paid': True}, format='json').status_code, 403)
        self.assertEqual(client_for(self.admin).put(url, {'paid': 1}, format='json').status_code, 400)
        self.assertTrue(client_for(self.admin).put(url, {'paid': True}, format='json').data['paid'])
        # The family sees it, and isn't sent a notification about it.
        self.assertTrue(client_for(self.grandma).get('/api/leagues/westside/').data['yourRegistrations'][0]['paid'])
        self.assertEqual(self.kinds(self.parent), ['league_registered'])
        self.assertFalse(client_for(self.admin).put(url, {'paid': False}, format='json').data['paid'])

    def test_withdrawing(self):
        reg = self.register(self.parent, self.kid)
        # The family withdraws without being told about it; they can sign up again.
        self.assertEqual(client_for(self.grandma).delete(f'/api/registrations/{reg["id"]}/').status_code, 204)
        reg = self.register(self.parent, self.kid)
        self.assertEqual(client_for(self.coach).delete(f'/api/registrations/{reg["id"]}/').status_code, 404)
        # The league withdrawing them tells the family.
        self.assertEqual(client_for(self.admin).delete(f'/api/registrations/{reg["id"]}/').status_code, 204)
        self.assertIn('league_withdrawn', self.kinds(self.parent))

    def test_seasons_and_divisions_with_players_stay(self):
        self.register(self.parent, self.kid)
        self.assertIn('Move them to another', client_for(self.admin).delete(f'/api/divisions/{self.u12.id}/').data['error'])
        self.assertIn("can't be removed", client_for(self.admin).delete(f'/api/seasons/{self.season.id}/').data['error'])

    def test_families_see_their_registrations_on_the_league_page(self):
        self.register(self.parent, self.kid)
        self.register(self.parent, self.kid2)
        mine = client_for(self.grandma).get('/api/leagues/westside/').data['yourRegistrations']
        self.assertEqual([(r['player']['firstName'], r['status']) for r in mine], [('Kim', 'registered')])
        self.assertNotIn('notes', mine[0])
        self.assertNotIn('yourRegistrations', APIClient().get('/api/leagues/westside/').data)


class MembersSeeTests(TestCase):
    """What a league's page shows of its teams: its admins see everything, people in the league what the league
    chose, and everyone else only its divisions."""

    def setUp(self):
        from accounts.models import Link
        from sync.models import next_version
        from teams.models import Team, TeamMember, TeamStaff

        self.admin = User.objects.create_user('admin@example.com', None, first_name='Ann', is_coach=True)
        self.coach = User.objects.create_user('pat@example.com', None, first_name='Pat', last_name='Lee', is_coach=True)
        self.parent = User.objects.create_user('sam@example.com', None, first_name='Sam', is_parent=True)
        self.outsider = User.objects.create_user('out@example.com', None, first_name='Oz', is_parent=True)
        kid = User.objects.create_user(None, None, first_name='Kim', last_name='Park', type=User.Type.YOUTH, birth_date=date(2015, 5, 1))
        Link.objects.create(manager=self.parent, member=kid, role='parent', updated_at=timezone.now(), version=next_version())
        self.league = League.objects.create(organization=Organization.objects.create(name='Westside Hoops'), name='Westside Hoops', slug='westside')
        self.league.admins.add(self.admin)
        season = self.league.seasons.create(name='Winter', start_date=date(2027, 1, 9), end_date=date(2027, 3, 20), age_cutoff=date(2026, 8, 31))
        division = season.divisions.create(name='U12')
        team = Team.objects.create(name='Blue', league=self.league, division=division, announced_at=timezone.now())
        TeamStaff.objects.create(team=team, user=self.coach, role='head_coach')
        TeamMember.objects.create(team=team, player=kid)

    def teams(self, user=None):
        client = client_for(user) if user else APIClient()
        return client.get('/api/leagues/westside/').data['seasons'][0]['divisions'][0]['teams']

    def test_each_setting(self):
        # By default, only division names.
        self.assertEqual(self.teams(self.parent), [])
        client_for(self.admin).put('/api/leagues/westside/', {'membersSee': 'teams'}, format='json')
        blue = self.teams(self.parent)[0]
        self.assertEqual((blue['name'], [c['lastName'] for c in blue['coaches']]), ('Blue', ['Lee']))
        self.assertNotIn('players', blue)
        client_for(self.admin).put('/api/leagues/westside/', {'membersSee': 'rosters'}, format='json')
        # A youth's last name is only an initial.
        self.assertEqual([(p['firstName'], p['lastName']) for p in self.teams(self.coach)[0]['players']], [('Kim', 'P.')])
        res = client_for(self.admin).put('/api/leagues/westside/', {'membersSee': 'everything'}, format='json')
        self.assertEqual(res.status_code, 400)

    def test_people_outside_the_league_only_see_divisions(self):
        League.objects.update(members_see='rosters')
        self.assertEqual((self.teams(), self.teams(self.outsider)), ([], []))
        # Its admins see everything, whatever the setting.
        League.objects.update(members_see='divisions')
        self.assertEqual([t['name'] for t in self.teams(self.admin)], ['Blue'])
        self.assertIn('players', self.teams(self.admin)[0])
