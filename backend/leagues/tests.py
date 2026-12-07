from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User

from .models import League


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


SEASON = {'name': 'Winter 2027', 'startDate': '2027-01-09', 'endDate': '2027-03-20', 'ageCutoff': '2026-08-31'}


class LeagueTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('admin@example.com', None, first_name='Ann', is_coach=True)
        self.other = User.objects.create_user('other@example.com', None, first_name='Oli', is_coach=True)
        self.league = League.objects.create(name='Westside Hoops', slug='westside')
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

    def test_the_division_method_is_fixed_once_there_are_divisions(self):
        self.assertEqual(self.client.put('/api/leagues/westside/', {'divisionMethod': 'grade'}, format='json').status_code, 200)
        self.client.put('/api/leagues/westside/', {'divisionMethod': 'age'}, format='json')
        self.add_division(self.add_season()['id'])
        res = self.client.put('/api/leagues/westside/', {'divisionMethod': 'grade'}, format='json')
        self.assertIn('Remove them first', res.data['error'])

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
        League.objects.update(division_method='grade')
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
