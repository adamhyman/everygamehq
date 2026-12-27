from datetime import date

from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import Link, User

from .models import PastStaff, Team
from .test_independent import client_for, link


class TeamHistoryTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('pat@example.com', None, first_name='Pat', is_coach=True, username='coachpat', birth_date=date(1985, 1, 1))
        self.kai = User.objects.create_user('kai@example.com', None, first_name='Kai', is_coach=True, username='coachkai', birth_date=date(1990, 1, 1))
        self.parent = User.objects.create_user('sam@example.com', None, first_name='Sam', is_parent=True)
        self.kim = User.objects.create_user(None, None, first_name='Kim', type=User.Type.YOUTH, birth_date=date(2015, 5, 1))
        self.ash = User.objects.create_user('ash@example.com', None, first_name='Ash', is_player=True, username='ash', birth_date=date(2000, 1, 1))
        link(self.parent, self.kim)
        self.coach_client = client_for(self.coach)
        res = self.coach_client.post('/api/teams/', {'name': 'Westside Travel'}, format='json')
        self.team = Team.objects.get(pk=res.data['id'])

    def add_staff(self, identifier, role='assistant'):
        res = self.coach_client.post(f'/api/teams/{self.team.id}/staff/', {'identifier': identifier, 'role': role}, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        return next(s for s in res.data['staff'] if s['role'] == role and s['user']['firstName'] == 'Kai')

    def join(self, player, answerer):
        fields = {'playerId': player.id} if player.type == User.Type.YOUTH else {'identifier': player.email}
        invite = self.coach_client.post(f'/api/teams/{self.team.id}/invites/', fields, format='json').data['invites'][-1]
        client_for(answerer).post(f'/api/team-invites/{invite["id"]}/', {'answer': 'accept'}, format='json')
        return next(m for m in self.coach_client.get(f'/api/teams/{self.team.id}/').data['roster'] if m['player']['id'] == player.id)

    def shared(self, viewer, path):
        return [(t['name'], t['roles'], t['you']) for t in client_for(viewer).get(f'/api/people/{path}/').data['sharedTeams']]

    def test_parents_see_the_teams_a_coach_coached_their_child_on(self):
        staff = self.add_staff('kai@example.com')
        self.join(self.kim, self.parent)
        expected = [('Westside Travel', ['assistant'], [{'name': 'Kim', 'role': 'player'}])]
        self.assertEqual(self.shared(self.parent, 'coach/coachkai'), expected)
        # Still there once the coach is taken off it.
        self.assertEqual(self.coach_client.delete(f'/api/team-staff/{staff["id"]}/').status_code, 200)
        self.assertEqual(PastStaff.objects.get().role, 'assistant')
        self.assertEqual(self.shared(self.parent, 'coach/coachkai'), expected)
        # Nobody else sees it.
        self.assertNotIn('sharedTeams', APIClient().get('/api/people/coach/coachkai/').data)
        self.assertEqual(self.shared(self.ash, 'coach/coachkai'), [])

    def test_coaches_see_who_they_coached_with_and_whom_they_coached(self):
        self.add_staff('kai@example.com')
        self.assertEqual(self.shared(self.coach, 'coach/coachkai'), [('Westside Travel', ['assistant'], [{'name': None, 'role': 'head_coach'}])])
        self.assertEqual(self.shared(self.kai, 'coach/coachpat'), [('Westside Travel', ['head_coach'], [{'name': None, 'role': 'assistant'}])])
        self.join(self.ash, self.ash)
        self.assertEqual(self.shared(self.coach, 'player/ash'), [('Westside Travel', ['player'], [{'name': None, 'role': 'head_coach'}])])
        self.assertEqual(self.shared(self.ash, 'coach/coachpat'), [('Westside Travel', ['head_coach'], [{'name': None, 'role': 'player'}])])

    def test_only_while_both_were_on_it(self):
        member = self.join(self.kim, self.parent)
        self.coach_client.delete(f'/api/team-members/{member["id"]}/')
        self.add_staff('kai@example.com')
        self.assertEqual(self.shared(self.parent, 'coach/coachkai'), [])
        # The head coach was there the whole time; Kim's dates end when she left.
        [team] = client_for(self.parent).get('/api/people/coach/coachpat/').data['sharedTeams']
        self.assertIsNotNone(team['to'])
        # She can't open it anymore, since it isn't public.
        self.assertFalse(team['canOpen'])

    def test_a_coachs_page_lists_their_public_teams(self):
        self.add_staff('kai@example.com')
        page = lambda: APIClient().get('/api/people/coach/coachkai/').data['coachedTeams']
        self.assertEqual(page(), [])
        self.team.public_page = True
        self.team.save()
        [team] = page()
        self.assertEqual((team['name'], team['roles'], team['to'], team['canOpen']), ('Westside Travel', ['assistant'], None, True))

    def test_teams_players_have_been_on_stay(self):
        member = self.join(self.kim, self.parent)
        self.coach_client.delete(f'/api/team-members/{member["id"]}/')
        self.assertIn('Archive it instead', self.coach_client.delete(f'/api/teams/{self.team.id}/').data['error'])
        self.assertTrue(Team.objects.filter(pk=self.team.id).exists())
