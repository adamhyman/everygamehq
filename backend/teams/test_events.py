from datetime import date, timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Link, User
from sync.models import next_version

from .models import Team, TeamEvent, TeamMember, TeamStaff


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def link(manager, member, role=Link.Role.PARENT):
    Link.objects.create(manager=manager, member=member, role=role, updated_at=timezone.now(), version=next_version())


class TeamEventTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('pat@example.com', None, first_name='Pat', is_coach=True)
        self.manager = User.objects.create_user('mo@example.com', None, first_name='Mo', is_parent=True)
        self.parent = User.objects.create_user('sam@example.com', None, first_name='Sam', is_parent=True)
        self.adult = User.objects.create_user('ash@example.com', None, first_name='Ash', is_player=True)
        self.stranger = User.objects.create_user('st@example.com', None, first_name='St', is_parent=True)
        self.kim = User.objects.create_user(None, None, first_name='Kim', type=User.Type.YOUTH, birth_date=date(2015, 5, 1))
        link(self.parent, self.kim)
        self.team = Team.objects.create(name='Westside Travel', created_by=self.coach)
        TeamStaff.objects.create(team=self.team, user=self.coach, role='head_coach')
        TeamStaff.objects.create(team=self.team, user=self.manager, role='manager')
        for player in (self.kim, self.adult):
            TeamMember.objects.create(team=self.team, player=player)
        self.day = timezone.localdate() + timedelta(days=3)

    def add(self, user=None, expect=201, **fields):
        body = {'kind': 'practice', 'date': self.day.isoformat(), 'start': 17 * 60, 'end': 18 * 60 + 30,
                'locationName': 'Lincoln Gym'} | fields
        res = client_for(user or self.coach).post(f'/api/teams/{self.team.id}/events/', body, format='json')
        self.assertEqual(res.status_code, expect, res.data)
        return res.data

    def kinds(self, user):
        return [n['kind'] for n in client_for(user).get('/api/notifications/').data['notifications']]

    def test_coaches_and_the_manager_keep_the_schedule(self):
        schedule = self.add()
        self.assertEqual([(e['kind'], e['locationName']) for e in schedule['events']], [('practice', 'Lincoln Gym')])
        self.add(self.manager, kind='game', opponent='Lincoln', homeAway='away', arrive=16 * 60 + 30)
        self.add(self.parent, expect=403)
        self.assertEqual(client_for(self.stranger).get(f'/api/teams/{self.team.id}/events/').status_code, 404)
        # Everyone on the team is told, except whoever added it.
        self.assertEqual(self.kinds(self.parent), ['team_event_added', 'team_event_added'])
        self.assertEqual(self.kinds(self.adult), ['team_event_added', 'team_event_added'])
        self.assertEqual(self.kinds(self.coach), ['team_event_added'])

    def test_the_rules(self):
        self.assertIn('end after it starts', self.add(expect=400, end=16 * 60)['error'])
        self.assertIn('at or before the start', self.add(expect=400, arrive=17 * 60 + 15)['error'])
        self.assertIn('Enter a title', self.add(expect=400, kind='other')['error'])
        # Opponents are only for games.
        self.assertEqual(self.add(opponent='Lincoln')['events'][0]['opponent'], '')

    def test_weekly_practices(self):
        schedule = self.add(repeatUntil=(self.day + timedelta(weeks=3)).isoformat())
        self.assertEqual(len(schedule['events']), 4)
        self.assertTrue(all(e['repeating'] for e in schedule['events']))
        # One notification for the whole series.
        note = client_for(self.parent).get('/api/notifications/').data['notifications'][0]
        self.assertEqual((note['kind'], note['teamEvent']['repeats']), ('team_event_added', 4))
        self.assertIn('a year at most', self.add(expect=400, repeatUntil=(self.day + timedelta(weeks=60)).isoformat())['error'])

    def test_changes_and_cancelling_tell_the_team(self):
        event = self.add()['events'][0]
        body = {'kind': 'practice', 'date': event['date'], 'start': event['start'], 'end': event['end'], 'locationName': 'Lincoln Gym', 'notes': 'Bring water'}
        # Just notes: nobody is told.
        client_for(self.coach).put(f'/api/team-events/{event["id"]}/', body, format='json')
        self.assertEqual(self.kinds(self.parent), ['team_event_added'])
        client_for(self.coach).put(f'/api/team-events/{event["id"]}/', body | {'start': 16 * 60}, format='json')
        self.assertEqual(self.kinds(self.parent)[0], 'team_event_changed')
        schedule = client_for(self.coach).delete(f'/api/team-events/{event["id"]}/').data
        self.assertTrue(schedule['events'][0]['canceled'])
        self.assertEqual(self.kinds(self.parent)[0], 'team_event_canceled')
        self.assertIn("can't be changed", client_for(self.coach).put(f'/api/team-events/{event["id"]}/', body, format='json').data['error'])

    def test_families_answer_and_coaches_see_every_answer(self):
        event = self.add()['events'][0]
        rsvp = lambda user, player, answer: client_for(user).put(f'/api/team-events/{event["id"]}/rsvp/', {'playerId': player.id, 'answer': answer}, format='json')
        self.assertEqual(rsvp(self.parent, self.kim, 'going').status_code, 200)
        self.assertEqual(rsvp(self.parent, self.adult, 'going').status_code, 403)
        self.assertEqual(rsvp(self.coach, self.kim, 'going').status_code, 403)
        family = rsvp(self.adult, self.adult, 'maybe').data['events'][0]
        self.assertEqual((family['counts'], [y['answer'] for y in family['yours']]), ({'going': 1, 'maybe': 1, 'not_going': 0, 'none': 0}, ['maybe']))
        self.assertNotIn('answers', family)
        answers = client_for(self.coach).get(f'/api/teams/{self.team.id}/events/').data['events'][0]['answers']
        self.assertEqual(sorted((a['player']['firstName'], a['answer']) for a in answers), [('Ash', 'maybe'), ('Kim', 'going')])

    def test_past_events_are_listed_apart(self):
        TeamEvent.objects.create(team=self.team, kind='game', date=timezone.localdate() - timedelta(days=2), start=600, end=660)
        self.add()
        upcoming = client_for(self.parent).get(f'/api/teams/{self.team.id}/events/').data['events']
        past = client_for(self.parent).get(f'/api/teams/{self.team.id}/events/?past=1').data['events']
        self.assertEqual((len(upcoming), len(past), past[0]['kind']), (1, 1, 'game'))
