import shutil
from datetime import date, timedelta
from io import BytesIO

from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from accounts.models import Link, ProfilePhoto, User
from accounts.photos import add_photo
from accounts.tests import MEDIA_ROOT, photo_at, photo_file
from leagues.models import League, Registration
from organizations.models import Organization
from sync.models import next_version

from .models import Team, TeamEvent, TeamEventRsvp, TeamMember, TeamStaff


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def link(manager, member, role=Link.Role.PARENT):
    Link.objects.create(manager=manager, member=member, role=role, updated_at=timezone.now(), version=next_version())


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class TeamTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.admin = User.objects.create_user('admin@example.com', None, first_name='Ann', is_coach=True)
        self.coach = User.objects.create_user('pat@example.com', None, first_name='Pat', last_name='Lee', is_coach=True, username='coachpat')
        self.parent = User.objects.create_user('sam@example.com', None, first_name='Sam', is_parent=True, phone='+15551234567')
        self.other_parent = User.objects.create_user('jo@example.com', None, first_name='Jo', is_parent=True)
        self.kim = User.objects.create_user(None, None, first_name='Kim', last_name='Park', type=User.Type.YOUTH, birth_date=date(2015, 5, 1))
        self.lee = User.objects.create_user(None, None, first_name='Lee', type=User.Type.YOUTH, birth_date=date(2015, 1, 1))
        link(self.parent, self.kim)
        link(self.other_parent, self.lee)
        self.league = League.objects.create(organization=Organization.objects.create(name='Westside Hoops'), name='Westside Hoops', slug='westside')
        self.league.admins.add(self.admin)
        season = self.league.seasons.create(name='Winter 2027', start_date=date(2027, 1, 9), end_date=date(2027, 3, 20), age_cutoff=date(2026, 8, 31))
        self.u12 = season.divisions.create(name='U12', low=10, high=11)
        self.u14 = season.divisions.create(name='U14', low=12, high=13)
        self.kim_signup = Registration.objects.create(season=season, division=self.u12, player=self.kim, registered_by=self.parent, status='registered')
        self.lee_signup = Registration.objects.create(season=season, division=self.u12, player=self.lee, registered_by=self.other_parent, status='registered')
        self.admin_client = client_for(self.admin)

    def make_team(self, name, division=None):
        res = self.admin_client.post(f'/api/divisions/{(division or self.u12).id}/teams/', {'name': name}, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        return Team.objects.get(name=name)

    def place(self, registration, team):
        res = self.admin_client.put(f'/api/registrations/{registration.id}/placement/', {'teamId': team.id if team else None}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        return res.data

    def announce(self, division=None):
        res = self.admin_client.post(f'/api/divisions/{(division or self.u12).id}/announce/')
        self.assertEqual(res.status_code, 200, res.data)
        return res.data

    def kinds(self, user):
        return [n['kind'] for n in client_for(user).get('/api/notifications/').data['notifications']]

    def roster(self, team, user=None):
        res = client_for(user or self.admin).get(f'/api/teams/{team.id}/')
        return [m['player']['firstName'] for m in res.data['roster']] if res.status_code == 200 else res.status_code

    def test_a_leagues_team_is_public_only_if_its_admins_choose_once_announced(self):
        team = self.make_team('Hawks')
        TeamStaff.objects.create(team=team, user=self.coach, role='head_coach')
        anyone = APIClient()
        # Its coaches can't choose; the league's admins can, but it waits for the team to be announced.
        res = client_for(self.coach).put(f'/api/teams/{team.id}/public/', {'publicPage': True, 'publicSchedule': 'times'}, format='json')
        self.assertEqual(res.status_code, 404)
        res = self.admin_client.put(f'/api/teams/{team.id}/public/', {'publicPage': True, 'publicSchedule': 'times'}, format='json')
        self.assertEqual(res.data['publicPage'], True)
        self.assertEqual(anyone.get(f'/api/teams/{team.id}/').status_code, 404)
        self.announce()
        page = anyone.get(f'/api/teams/{team.id}/').data
        self.assertEqual((page['publicView'], page['league']['slug'], page['division']), (True, 'westside', 'U12'))
        res = client_for(self.coach).put(f'/api/teams/{team.id}/public/', {'publicPage': False, 'publicSchedule': 'times'}, format='json')
        self.assertEqual(res.status_code, 403)

    def test_drafts_are_only_seen_by_admins_until_announced(self):
        blue = self.make_team('Blue')
        self.admin_client.post(f'/api/teams/{blue.id}/staff/', {'identifier': 'pat@example.com', 'role': 'head_coach'}, format='json')
        board = self.place(self.kim_signup, blue)
        self.assertEqual([(p['player']['firstName'], p['draftTeamId'], p['teamId']) for p in board['players']], [('Kim', blue.id, None), ('Lee', None, None)])
        self.assertEqual(board['changes'], 2)
        # Nobody else sees it, or is told, yet.
        self.assertEqual((self.roster(blue, self.parent), self.roster(blue, self.coach)), (404, 404))
        self.assertEqual((self.kinds(self.parent), self.kinds(self.coach)), ([], []))
        self.assertEqual(client_for(self.parent).get(f'/api/divisions/{self.u12.id}/board/').status_code, 403)
        # Kim moves around freely before announcing.
        red = self.make_team('Red')
        self.place(self.kim_signup, red)
        self.place(self.kim_signup, blue)
        self.assertEqual(self.announce()['announced'], 1)
        self.assertEqual((self.roster(blue, self.parent), self.roster(blue, self.coach)), (['Kim'], ['Kim']))
        self.assertEqual(self.kinds(self.parent), ['team_placed'])
        self.assertEqual(self.kinds(self.coach), ['team_coaching'])
        note = client_for(self.parent).get('/api/notifications/').data['notifications'][0]
        self.assertEqual((note['team']['name'], [c['firstName'] for c in note['team']['coaches']]), ('Blue', ['Pat']))
        # Lee wasn't placed, so their family hears nothing.
        self.assertEqual(self.kinds(self.other_parent), [])

    def test_changes_after_announcing_wait_for_the_next_announcement(self):
        blue, red = self.make_team('Blue'), self.make_team('Red')
        self.admin_client.post(f'/api/teams/{blue.id}/staff/', {'identifier': 'coachpat', 'role': 'head_coach'}, format='json')
        self.place(self.kim_signup, blue)
        self.announce()
        self.place(self.kim_signup, red)
        self.assertEqual(self.roster(blue, self.parent), ['Kim'])
        self.assertEqual(self.kinds(self.parent), ['team_placed'])
        self.announce()
        self.assertEqual((self.roster(blue), self.roster(red, self.parent)), ([], ['Kim']))
        self.assertEqual(self.kinds(self.parent), ['team_moved', 'team_placed'])
        self.assertEqual(self.kinds(self.coach), ['team_player_left', 'team_coaching'])
        # Taking them off every team.
        self.place(self.kim_signup, None)
        self.announce()
        self.assertEqual(self.kinds(self.parent)[0], 'team_unplaced')
        self.assertEqual(TeamMember.objects.filter(player=self.kim, left_at__isnull=True).count(), 0)

    def test_who_can_run_a_team(self):
        blue = self.make_team('Blue')
        add = lambda identifier, role: self.admin_client.post(f'/api/teams/{blue.id}/staff/', {'identifier': identifier, 'role': role}, format='json')
        self.assertIn('only be the team manager', add('sam@example.com', 'head_coach').data['error'])
        self.assertEqual(add('sam@example.com', 'manager').status_code, 201)
        self.assertIn('Nobody on EveryGameHQ', add('nobody@example.com', 'head_coach').data['error'])
        self.assertEqual(client_for(self.coach).post(f'/api/teams/{blue.id}/staff/', {'identifier': 'coachpat', 'role': 'head_coach'}, format='json').status_code, 404)
        # Beta leagues need multi-sport coaches.
        League.objects.update(sport='soccer')
        self.assertIn('multi-sport beta', add('coachpat', 'assistant').data['error'])
        self.coach.beta_features = ['multisport']
        self.coach.save()
        self.assertEqual(add('coachpat', 'assistant').status_code, 201)
        # Added after the team is announced, they're told right away.
        self.announce()
        other = User.objects.create_user('kai@example.com', None, first_name='Kai', is_coach=True, beta_features=['multisport'])
        add('kai@example.com', 'assistant')
        self.assertEqual(self.kinds(other), ['team_coaching'])

    def test_placing_only_on_the_divisions_teams_and_not_from_the_waitlist(self):
        elsewhere = self.make_team('Gold', self.u14)
        res = self.admin_client.put(f'/api/registrations/{self.kim_signup.id}/placement/', {'teamId': elsewhere.id}, format='json')
        self.assertEqual(res.status_code, 400)
        Registration.objects.filter(pk=self.lee_signup.pk).update(status='waitlisted')
        blue = self.make_team('Blue')
        res = self.admin_client.put(f'/api/registrations/{self.lee_signup.id}/placement/', {'teamId': blue.id}, format='json')
        self.assertEqual(res.status_code, 404)

    def test_withdrawing_or_moving_divisions_takes_them_off_their_team(self):
        blue = self.make_team('Blue')
        self.admin_client.post(f'/api/teams/{blue.id}/staff/', {'identifier': 'coachpat', 'role': 'head_coach'}, format='json')
        self.place(self.kim_signup, blue)
        self.place(self.lee_signup, blue)
        self.announce()
        client_for(self.parent).delete(f'/api/registrations/{self.kim_signup.id}/')
        self.admin_client.put(f'/api/registrations/{self.lee_signup.id}/', {'divisionId': self.u14.id}, format='json')
        self.assertEqual(self.roster(blue), [])
        self.assertEqual(self.kinds(self.coach), ['team_player_left', 'team_player_left', 'team_coaching'])

    def test_its_coaches_and_league_admins_change_its_photo(self):
        blue = self.make_team('Blue')
        self.admin_client.post(f'/api/teams/{blue.id}/staff/', {'identifier': 'coachpat', 'role': 'head_coach'}, format='json')
        self.place(self.kim_signup, blue)
        url = f'/api/teams/{blue.id}/photo/'

        def put(client):
            return client.put(url, {'photo': photo_file()}, format='multipart')

        # Until it's announced, only the league's admins see the team.
        self.assertEqual(put(client_for(self.coach)).status_code, 404)
        self.assertEqual(Image.open(BytesIO(photo_at(put(self.admin_client).data['photo']))).size, (20, 20))
        self.announce()
        self.assertEqual(put(client_for(self.parent)).status_code, 403)
        self.assertIsNone(client_for(self.coach).delete(url).data['photo'])
        photo = put(client_for(self.coach)).data['photo']
        self.assertEqual(client_for(self.parent).get(f'/api/teams/{blue.id}/').data['photo'], photo)

    def test_a_team_with_players_cant_be_removed(self):
        blue = self.make_team('Blue')
        self.place(self.kim_signup, blue)
        self.assertIn('Move them off', self.admin_client.delete(f'/api/teams/{blue.id}/').data['error'])
        self.place(self.kim_signup, None)
        self.assertEqual(self.admin_client.delete(f'/api/teams/{blue.id}/').status_code, 204)
        # Names are unique in a division, whatever the case.
        self.make_team('Red')
        res = self.admin_client.post(f'/api/divisions/{self.u12.id}/teams/', {'name': 'red'}, format='json')
        self.assertIn('already has a team named', res.data['error'])

    def test_team_pages_and_my_teams(self):
        blue = self.make_team('Blue')
        self.admin_client.post(f'/api/teams/{blue.id}/staff/', {'identifier': 'coachpat', 'role': 'head_coach'}, format='json')
        self.place(self.kim_signup, blue)
        self.announce()
        family_view = client_for(self.parent).get(f'/api/teams/{blue.id}/').data
        # Families see the roster and how to reach the coaches, not other families' contacts.
        self.assertEqual((family_view['roster'][0]['player']['lastName'], family_view['staff'][0]['email']), ('P.', 'pat@example.com'))
        self.assertNotIn('contacts', family_view['roster'][0])
        self.assertIsNone(family_view['roster'][0]['photo'])
        add_photo(ProfilePhoto, b'\xff\xd8\xffphoto', 'image/jpeg', user=self.kim)
        self.assertEqual(client_for(self.other_parent).get(f'/api/teams/{blue.id}/').status_code, 404)
        add_photo(ProfilePhoto, b'\xff\xd8\xffphoto', 'image/jpeg', user=self.coach)
        family_view = client_for(self.parent).get(f'/api/teams/{blue.id}/').data
        # A youth's picture isn't shown while youth profile pictures are off; the coach's is.
        self.assertIsNone(family_view['roster'][0]['photo'])
        self.assertEqual(photo_at(family_view['staff'][0]['photo']), b'\xff\xd8\xffphoto')
        with self.settings(YOUTH_PROFILE_PHOTOS=True):
            family_view = client_for(self.parent).get(f'/api/teams/{blue.id}/').data
            self.assertEqual(photo_at(family_view['roster'][0]['photo']), b'\xff\xd8\xffphoto')
        coach_view = client_for(self.coach).get(f'/api/teams/{blue.id}/').data
        self.assertEqual(coach_view['roster'][0]['contacts'], [{'name': 'Sam', 'email': 'sam@example.com', 'phone': '+15551234567'}])
        self.assertEqual(self.roster(blue, self.other_parent), 404)
        mine = client_for(self.parent).get('/api/teams/').data
        self.assertEqual([(t['name'], t['player']['firstName'], t['yourRole']) for t in mine], [('Blue', 'Kim', None)])
        self.assertEqual([(t['name'], t['yourRole']) for t in client_for(self.coach).get('/api/teams/').data], [('Blue', 'head_coach')])
        # Teams not announced yet aren't listed.
        self.make_team('Red')
        self.assertEqual(len(client_for(self.coach).get('/api/teams/').data), 1)


class CoachingDayTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('pat@example.com', None, first_name='Pat', is_coach=True)
        self.kim = User.objects.create_user(None, None, first_name='Kim', type=User.Type.YOUTH)
        self.lee = User.objects.create_user(None, None, first_name='Lee', type=User.Type.YOUTH)
        self.team = Team.objects.create(name='Westside', created_by=self.coach)
        TeamStaff.objects.create(team=self.team, user=self.coach, role='head_coach')
        for player in (self.kim, self.lee):
            TeamMember.objects.create(team=self.team, player=player)
        self.today = timezone.localdate()

    def day(self):
        res = client_for(self.coach).get('/api/coaching-day/')
        self.assertEqual(res.status_code, 200, res.data)
        return res.data

    def test_the_next_day_with_something_and_who_hasnt_answered(self):
        self.assertEqual(self.day(), {'date': None, 'events': [], 'teamEvents': []})
        later = self.today + timedelta(days=3)
        TeamEvent.objects.create(team=self.team, kind='game', date=later + timedelta(days=1), start=600, end=720)
        TeamEvent.objects.create(team=self.team, kind='practice', date=later, start=600, end=720, canceled=True)
        practice = TeamEvent.objects.create(team=self.team, kind='practice', date=later, start=1020, end=1110)
        TeamEventRsvp.objects.create(event=practice, player=self.kim, answer='going')
        found = self.day()
        self.assertEqual(found['date'], later.isoformat())
        [event] = found['teamEvents']
        self.assertEqual((event['id'], event['team']['name']), (practice.id, 'Westside'))
        self.assertEqual([(a['player']['firstName'], a['answer']) for a in event['answers']], [('Kim', 'going'), ('Lee', None)])
        # Nothing for someone who doesn't run a team.
        self.assertIsNone(client_for(self.kim).get('/api/coaching-day/').data['date'])

    def test_an_event_has_its_own_page_for_whoever_sees_the_team(self):
        practice = TeamEvent.objects.create(team=self.team, kind='practice', date=self.today, start=1020, end=1110)
        TeamEventRsvp.objects.create(event=practice, player=self.kim, answer='maybe')
        res = client_for(self.coach).get(f'/api/team-events/{practice.id}/')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual((res.data['team']['name'], res.data['youSchedule']), ('Westside', True))
        [event] = res.data['events']
        self.assertEqual([a['answer'] for a in event['answers']], ['maybe', None])
        stranger = User.objects.create_user('x@example.com', None, first_name='X')
        self.assertEqual(client_for(stranger).get(f'/api/team-events/{practice.id}/').status_code, 404)
