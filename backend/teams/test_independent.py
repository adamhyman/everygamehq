from datetime import date, timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.test_coaching import went_to_event
from accounts.models import Link, User
from leagues.models import League
from organizations.models import Organization
from sync.models import next_version

from .models import Team


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def link(manager, member):
    Link.objects.create(manager=manager, member=member, updated_at=timezone.now(), version=next_version())


class IndependentTeamTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('pat@example.com', None, first_name='Pat', is_coach=True, username='coachpat')
        self.parent = User.objects.create_user('sam@example.com', None, first_name='Sam', is_parent=True)
        self.kim = User.objects.create_user(None, None, first_name='Kim', type=User.Type.YOUTH, birth_date=date(2015, 5, 1), username='kim')
        self.lee = User.objects.create_user(None, None, first_name='Lee', type=User.Type.YOUTH, birth_date=date(2015, 1, 1))
        self.adult = User.objects.create_user('ash@example.com', None, first_name='Ash', is_player=True, username='ash')
        link(self.parent, self.kim)
        # Kim went to Pat's clinic, so Pat can invite Kim without typing a name.
        went_to_event(self.coach, self.kim, days_ago=10)
        self.coach_client = client_for(self.coach)
        res = self.coach_client.post('/api/teams/', {'name': 'Westside Travel'}, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.team = Team.objects.get(pk=res.data['id'])

    def kinds(self, user):
        return [n['kind'] for n in client_for(user).get('/api/notifications/').data['notifications']]

    def invite(self, expect=201, **fields):
        res = self.coach_client.post(f'/api/teams/{self.team.id}/invites/', fields, format='json')
        self.assertEqual(res.status_code, expect, res.data)
        return res.data

    def roster(self, user=None):
        return [m['player']['firstName'] for m in client_for(user or self.coach).get(f'/api/teams/{self.team.id}/').data['roster']]

    def test_coaches_make_their_own_teams(self):
        page = self.coach_client.get(f'/api/teams/{self.team.id}/').data
        self.assertEqual((page['sport'], page['independent'], page['youManage'], page['staff'][0]['role']), ('basketball', True, True, 'head_coach'))
        self.assertEqual(client_for(self.parent).post('/api/teams/', {'name': 'Mine'}, format='json').status_code, 403)
        # Only in sports they coach.
        self.assertIn('sports you coach', self.coach_client.post('/api/teams/', {'name': 'FC', 'sport': 'soccer'}, format='json').data['error'])
        self.coach.beta_features, self.coach.sports = ['multisport'], ['soccer']
        self.coach.save()
        self.assertEqual(self.coach_client.post('/api/teams/', {'name': 'FC', 'sport': 'soccer'}, format='json').data['sport'], 'soccer')

    def test_families_say_yes_before_a_youth_joins(self):
        self.assertEqual([p['name'] for p in self.coach_client.get(f'/api/teams/{self.team.id}/invitable/').data], ['Kim'])
        self.invite(playerId=self.kim.id)
        self.assertEqual(self.roster(), [])
        self.assertIn('already invited', self.invite(expect=400, identifier='kim')['error'])
        # The family can see the team before answering.
        invite = client_for(self.parent).get(f'/api/teams/{self.team.id}/').data['invites'][0]
        self.assertEqual(client_for(self.coach).post(f'/api/team-invites/{invite["id"]}/', {'answer': 'accept'}, format='json').status_code, 403)
        unread = client_for(self.parent).get('/api/notifications/').data['unread']
        client_for(self.parent).post('/api/notifications/read/')
        # Waiting for an answer, it stays unread.
        self.assertEqual(client_for(self.parent).get('/api/notifications/').data['unread'], unread)
        client_for(self.parent).post(f'/api/team-invites/{invite["id"]}/', {'answer': 'accept'}, format='json')
        self.assertEqual(self.roster(self.parent), ['Kim'])
        self.assertEqual(self.kinds(self.coach), ['team_invite_answered'])

    def test_adults_answer_for_themselves_and_youth_need_a_parent(self):
        self.invite(identifier='ash@example.com')
        self.assertEqual(self.kinds(self.adult), ['team_invite'])
        self.assertIn('needs a parent or guardian', self.invite(expect=400, playerId=self.lee.id)['error'])
        self.assertIn('No player', self.invite(expect=400, identifier='nobody')['error'])

    def test_a_parent_coaching_their_own_child_adds_them_right_away(self):
        self.parent.is_coach = True
        self.parent.save()
        res = client_for(self.parent).post('/api/teams/', {'name': 'Family Team'}, format='json')
        client_for(self.parent).post(f'/api/teams/{res.data["id"]}/invites/', {'playerId': self.kim.id}, format='json')
        self.assertEqual([m['player']['firstName'] for m in client_for(self.parent).get(f'/api/teams/{res.data["id"]}/').data['roster']], ['Kim'])

    def test_taking_players_off_and_leaving(self):
        invite = self.invite(playerId=self.kim.id)['invites'][0]
        client_for(self.parent).post(f'/api/team-invites/{invite["id"]}/', {'answer': 'accept'}, format='json')
        member = client_for(self.parent).get(f'/api/teams/{self.team.id}/').data['roster'][0]
        self.assertTrue(member['canRemove'])
        self.assertEqual(client_for(self.parent).delete(f'/api/team-members/{member["id"]}/').status_code, 204)
        self.assertIn('team_player_left', self.kinds(self.coach))
        invite = self.invite(playerId=self.kim.id)['invites'][0]
        client_for(self.parent).post(f'/api/team-invites/{invite["id"]}/', {'answer': 'accept'}, format='json')
        member = self.coach_client.get(f'/api/teams/{self.team.id}/').data['roster'][0]
        self.assertEqual(self.coach_client.delete(f'/api/team-members/{member["id"]}/').status_code, 204)
        self.assertIn('team_unplaced', self.kinds(self.parent))

    def test_head_coaches_run_it_and_one_always_stays(self):
        assistant = User.objects.create_user('kai@example.com', None, first_name='Kai', is_coach=True)
        page = self.coach_client.post(f'/api/teams/{self.team.id}/staff/', {'identifier': 'kai@example.com', 'role': 'assistant'}, format='json').data
        self.assertEqual(self.kinds(assistant), ['team_coaching'])
        # Assistants change its settings, but don't remove it or manage who's on it.
        self.assertEqual(client_for(assistant).put(f'/api/teams/{self.team.id}/', {'name': 'Mine'}, format='json').status_code, 200)
        self.assertEqual(client_for(assistant).delete(f'/api/teams/{self.team.id}/').status_code, 403)
        self.assertEqual(client_for(assistant).post(f'/api/teams/{self.team.id}/invites/', {'identifier': 'ash'}, format='json').status_code, 403)
        mine = next(s for s in page['staff'] if s['role'] == 'head_coach')
        self.assertIn('needs a head coach', self.coach_client.delete(f'/api/team-staff/{mine["id"]}/').data['error'])
        self.assertEqual(self.coach_client.put(f'/api/teams/{self.team.id}/', {'name': 'Westside Elite'}, format='json').data['name'], 'Westside Elite')


    def test_its_coaches_and_team_manager_change_its_settings(self):
        manager = User.objects.create_user('mo@example.com', None, first_name='Mo', is_parent=True)
        self.coach_client.post(f'/api/teams/{self.team.id}/staff/', {'identifier': 'mo@example.com', 'role': 'manager'}, format='json')
        # Its events stay where they are.
        event = self.team.events.create(kind='practice', date=date(2027, 1, 5), start=600, end=660, timezone='America/Chicago')
        url = f'/api/teams/{self.team.id}/'
        page = client_for(manager).put(url, {'name': 'Westside Elite', 'timezone': 'America/Chicago'}, format='json').data
        self.assertEqual((page['name'], page['timezone']), ('Westside Elite', 'America/Chicago'))
        event.refresh_from_db()
        self.assertEqual(event.timezone, 'America/Chicago')
        # Leaving the time zone out keeps it.
        self.assertEqual(client_for(manager).put(url, {'name': 'Westside'}, format='json').data['timezone'], 'America/Chicago')
        self.assertIn('time zone', client_for(manager).put(url, {'name': 'Westside', 'timezone': 'Mars/Base'}, format='json').data['error'])
        # Families see the team but don't change it, and only head coaches remove it.
        self.invite(identifier='ash@example.com')
        res = client_for(self.adult).put(url, {'name': 'Ours'}, format='json')
        self.assertEqual((res.status_code, res.data['error']), (403, 'Only its coaches and team manager can change Westside.'))
        self.assertEqual(client_for(manager).delete(url).status_code, 403)
        self.assertEqual(self.coach_client.delete(url).status_code, 204)


    def test_head_coaches_archive_it_and_nothing_changes_until_they_unarchive_it(self):
        team, archive = f'/api/teams/{self.team.id}/', f'/api/teams/{self.team.id}/archive/'
        invite = self.invite(playerId=self.kim.id)['invites'][0]
        client_for(self.parent).post(f'/api/team-invites/{invite["id"]}/', {'answer': 'accept'}, format='json')
        self.invite(identifier='ash@example.com')
        soon = timezone.localdate() + timedelta(days=3)
        event = self.team.events.create(kind='practice', date=soon, start=600, end=660)
        assistant = User.objects.create_user('kai@example.com', None, first_name='Kai', is_coach=True)
        self.coach_client.post(f'/api/teams/{self.team.id}/staff/', {'identifier': 'kai@example.com', 'role': 'assistant'}, format='json')
        calendar = f'/api/schedule/?start={soon}&end={soon}'
        self.assertEqual(len(client_for(self.parent).get(calendar).data['teamEvents']), 1)

        self.assertEqual(client_for(assistant).post(archive).status_code, 403)
        page = self.coach_client.post(archive).data
        # The invite still waiting is taken back.
        self.assertEqual((page['archived'], page['invites']), (True, []))
        self.assertEqual(client_for(self.adult).get(team).status_code, 404)
        # Families still see it as it was, and it's listed as archived.
        family_view = client_for(self.parent).get(team).data
        self.assertEqual(([m['player']['firstName'] for m in family_view['roster']], family_view['roster'][0]['canRemove']), (['Kim'], False))
        self.assertTrue(client_for(self.parent).get('/api/teams/').data[0]['archived'])
        schedule = self.coach_client.get(f'{team}events/').data
        self.assertEqual((schedule['archived'], schedule['youSchedule'], len(schedule['events'])), (True, False, 1))
        self.assertEqual(client_for(self.parent).get(f'{team}media/').data['youCanAdd'], False)
        # But its events leave calendars, and nothing about it changes.
        self.assertEqual(client_for(self.parent).get(calendar).data['teamEvents'], [])
        member = family_view['roster'][0]['id']
        for res in [
            client_for(assistant).put(team, {'name': 'Renamed'}, format='json'),
            self.coach_client.post(f'{team}invites/', {'identifier': 'ash'}, format='json'),
            self.coach_client.post(f'{team}staff/', {'identifier': 'sam@example.com', 'role': 'manager'}, format='json'),
            self.coach_client.post(f'{team}events/', {'kind': 'practice', 'date': soon.isoformat(), 'start': 600, 'end': 660}, format='json'),
            self.coach_client.delete(f'/api/team-events/{event.id}/'),
            client_for(self.parent).put(f'/api/team-events/{event.id}/rsvp/', {'playerId': self.kim.id, 'answer': 'going'}, format='json'),
            client_for(self.parent).post(f'{team}media/', {'file': SimpleUploadedFile('a.jpg', b'photo')}, format='multipart'),
            client_for(self.parent).delete(f'/api/team-members/{member}/'),
        ]:
            self.assertEqual(res.data['error'], "Westside Travel is archived, so it can't be changed. A head coach can unarchive it in its Settings.")
        self.assertIn('already archived', self.coach_client.post(archive).data['error'])

        self.assertFalse(self.coach_client.delete(archive).data['archived'])
        self.assertEqual(client_for(assistant).put(team, {'name': 'Westside Elite'}, format='json').status_code, 200)
        self.assertEqual(len(client_for(self.parent).get(calendar).data['teamEvents']), 1)

class ApplicationTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('admin@example.com', None, first_name='Ann', is_coach=True)
        self.coach = User.objects.create_user('pat@example.com', None, first_name='Pat', is_coach=True)
        self.league = League.objects.create(organization=Organization.objects.create(name='Valley League'), name='Valley League', slug='valley', team_mode='applications')
        self.league.admins.add(self.admin)
        season = self.league.seasons.create(name='Spring 2027', start_date=date(2027, 3, 1), end_date=date(2027, 5, 1), age_cutoff=date(2026, 8, 31))
        self.u12 = season.divisions.create(name='U12', low=10, high=11, spots=1)
        self.u14 = season.divisions.create(name='U14', low=12, high=13)
        self.teams = []
        for name in ['Blue', 'Red']:
            res = client_for(self.coach).post('/api/teams/', {'name': name}, format='json')
            self.teams.append(res.data['id'])

    def apply(self, team_id, division=None, expect=201, **fields):
        res = client_for(self.coach).post(f'/api/teams/{team_id}/applications/', {'divisionId': (division or self.u12).id} | fields, format='json')
        self.assertEqual(res.status_code, expect, res.data)
        return res.data

    def division(self, viewer=None):
        client = client_for(viewer or self.admin)
        return next(d for d in client.get('/api/leagues/valley/').data['seasons'][0]['divisions'] if d['name'] == 'U12')

    def test_teams_apply_and_admins_decide(self):
        blue = self.apply(self.teams[0], notes='We have 9 players')['applications'][0]
        self.apply(self.teams[1])
        self.assertEqual([n['kind'] for n in client_for(self.admin).get('/api/notifications/').data['notifications']], ['team_application', 'team_application'])
        listed = client_for(self.admin).get(f'/api/divisions/{self.u12.id}/applications/').data
        self.assertEqual([(a['team']['name'], a['notes']) for a in listed], [('Blue', 'We have 9 players'), ('Red', '')])
        self.assertEqual(client_for(self.coach).put(f'/api/team-applications/{blue["id"]}/', {'answer': 'approve'}, format='json').status_code, 403)
        client_for(self.admin).put(f'/api/team-applications/{blue["id"]}/', {'answer': 'approve'}, format='json')
        division = self.division()
        self.assertEqual((division['spotsLeft'], division['waitlisted'], [t['name'] for t in division['teams']]), (0, 1, ['Blue']))
        self.assertEqual([n['kind'] for n in client_for(self.coach).get('/api/notifications/').data['notifications']][0], 'team_application_answered')
        page = client_for(self.coach).get(f'/api/teams/{self.teams[0]}/').data
        self.assertEqual([p['league']['name'] for p in page['playsIn']], ['Valley League'])
        # The league's admins can see the teams that applied.
        self.assertEqual(client_for(self.admin).get(f'/api/teams/{self.teams[1]}/').status_code, 200)

    def test_one_application_a_season_and_the_rules(self):
        self.apply(self.teams[0])
        self.assertIn('already applied', self.apply(self.teams[0], self.u14, expect=400)['error'])
        League.objects.update(team_mode='league_teams')
        self.assertIn("can't apply", self.apply(self.teams[1], expect=400)['error'])
        League.objects.update(team_mode='applications', sport='soccer')
        self.assertIn('soccer league', self.apply(self.teams[1], expect=400)['error'])

    def test_withdrawing_and_taking_teams_out(self):
        blue = self.apply(self.teams[0])['applications'][0]
        self.assertEqual(client_for(self.coach).delete(f'/api/team-applications/{blue["id"]}/').status_code, 204)
        blue = self.apply(self.teams[0])['applications'][0]
        client_for(self.admin).put(f'/api/team-applications/{blue["id"]}/', {'answer': 'approve'}, format='json')
        self.assertIn('Answer or remove them', client_for(self.admin).delete(f'/api/divisions/{self.u12.id}/').data['error'])
        client_for(self.admin).delete(f'/api/team-applications/{blue["id"]}/')
        self.assertEqual(self.division()['teams'], [])
        self.assertEqual(client_for(self.admin).delete(f'/api/divisions/{self.u12.id}/').status_code, 204)

    def test_archiving_withdraws_applications_but_not_from_a_league_it_plays_in(self):
        blue, red = self.apply(self.teams[0])['applications'][0], self.apply(self.teams[1])['applications'][0]
        client_for(self.admin).put(f'/api/team-applications/{blue["id"]}/', {'answer': 'approve'}, format='json')
        res = client_for(self.coach).post(f'/api/teams/{self.teams[0]}/archive/')
        self.assertEqual(res.data['error'], 'Blue plays in a league. Withdraw it from the league first.')
        # One waiting for an answer is withdrawn, and the league's admins aren't asked anymore.
        self.assertEqual(client_for(self.coach).post(f'/api/teams/{self.teams[1]}/archive/').data['applications'], [])
        self.assertEqual([a['team']['name'] for a in client_for(self.admin).get(f'/api/divisions/{self.u12.id}/applications/').data], ['Blue'])
        self.assertEqual(self.apply(self.teams[1], expect=400)['error'], "Red is archived, so it can't be changed. A head coach can unarchive it in its Settings.")
