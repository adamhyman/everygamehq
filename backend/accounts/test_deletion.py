import re
from datetime import timedelta
from unittest import mock

from django.core import mail
from django.test import TestCase
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from organizations.models import Organization, OrganizationStaff
from scheduling.models import CoachEvent, CoachLocation, EventSignup
from sync.models import next_version
from teams.models import Team, TeamMember, TeamStaff
from tracker.models import DrillSession

from .coaching import active_players
from .deletion import GRACE_DAYS, delete_account, delete_due
from .models import Link, User


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def link(parent, youth):
    return Link.objects.create(manager=parent, member=youth, updated_at=timezone.now(), version=next_version())


class TurnOffAccountTests(TestCase):
    def setUp(self):
        self.parent = User.objects.create_user('parent@example.com', None, first_name='Pat', is_parent=True, is_coach=True)
        self.other_parent = User.objects.create_user('other@example.com', None, first_name='Oli', is_parent=True)
        # Only Pat's.
        self.kid = User.objects.create_user(None, None, first_name='Kim', type=User.Type.YOUTH)
        link(self.parent, self.kid)
        # Pat's and Oli's.
        self.shared = User.objects.create_user(None, None, first_name='Sam', type=User.Type.YOUTH)
        link(self.parent, self.shared)
        link(self.other_parent, self.shared)
        self.client = client_for(self.parent)

    def turn_off(self, delete=True, client=None, youth=None):
        path = f'/api/auth/youth/{youth.id}/deactivation/' if youth else '/api/auth/deactivation/'
        with self.captureOnCommitCallbacks(execute=True):
            return (client or self.client).post(path, {'delete': delete}, format='json')

    def run_deletions(self, days=GRACE_DAYS + 1):
        with mock.patch('django.utils.timezone.now', return_value=timezone.now() + timedelta(days=days)):
            return delete_due()

    def test_deleting_turns_off_now_and_deletes_after_the_grace_period(self):
        res = self.client.get('/api/auth/deactivation/')
        self.assertEqual(res.data['problems'], [])
        self.assertEqual([u['firstName'] for u in res.data['alsoTurnedOff']], ['Kim'])
        Token.objects.create(user=self.parent)
        self.assertEqual(self.turn_off().status_code, 204)
        self.parent.refresh_from_db()
        self.kid.refresh_from_db()
        self.assertFalse(self.parent.is_active or self.kid.is_active)
        self.assertFalse(Token.objects.filter(user=self.parent).exists())
        self.assertTrue(User.objects.get(pk=self.shared.pk).is_active)
        self.assertEqual(mail.outbox[-1].to, ['parent@example.com'])
        self.assertIn('will be deleted on', mail.outbox[-1].subject)
        self.assertIn("and Kim's", mail.outbox[-1].body)
        self.assertEqual(self.run_deletions(days=GRACE_DAYS - 1), 0)
        self.assertEqual(self.run_deletions(), 2)
        self.assertFalse(User.objects.filter(pk__in=[self.parent.pk, self.kid.pk]).exists())
        self.assertEqual(Link.objects.filter(member=self.shared).count(), 1)
        self.assertEqual(mail.outbox[-1].subject, 'Your EveryGameHQ account was deleted')

    def test_logging_in_turns_it_back_on_so_nothing_is_deleted(self):
        self.turn_off()
        self.client.post('/api/auth/code/', {'identifier': 'parent@example.com'})
        code = re.search(r'\b(\d{6})\b', mail.outbox[-1].body).group(1)
        res = APIClient().post('/api/auth/code/verify/', {'identifier': 'parent@example.com', 'code': code})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['welcomeBack'], {'wasDeleting': True})
        self.parent.refresh_from_db()
        self.kid.refresh_from_db()
        self.assertTrue(self.parent.is_active and self.kid.is_active)
        self.assertIsNone(self.parent.delete_after)
        self.assertEqual(self.run_deletions(), 0)

    def test_turning_off_without_deleting_keeps_everything(self):
        self.turn_off(delete=False)
        self.parent.refresh_from_db()
        self.assertFalse(self.parent.is_active)
        self.assertIsNone(self.parent.delete_after)
        self.assertEqual(mail.outbox[-1].subject, 'Your EveryGameHQ account is deactivated')
        self.assertEqual(self.run_deletions(days=1000), 0)
        self.assertTrue(User.objects.filter(pk=self.parent.pk).exists())

    def test_a_youth_who_runs_their_own_account_keeps_it(self):
        self.kid.claimed = True
        self.kid.save()
        self.assertEqual(self.client.get('/api/auth/deactivation/').data['alsoTurnedOff'], [])
        self.turn_off()
        self.run_deletions()
        self.assertTrue(User.objects.get(pk=self.kid.pk).is_active)

    def test_what_they_recorded_for_other_players_stays(self):
        mine = DrillSession.objects.create(
            owner=self.parent, player=self.shared, drill='dribble', sets=3, date=timezone.now(), client_id='a',
            updated_at=timezone.now(), version=next_version(),
        )
        DrillSession.objects.create(
            owner=self.parent, player=self.kid, drill='dribble', sets=3, date=timezone.now(),
            updated_at=timezone.now(), version=next_version(),
        )
        location = CoachLocation.objects.create(coach=self.other_parent, name='Gym')
        event = CoachEvent.objects.create(
            coach=self.other_parent, location=location, title='Clinic', date=timezone.localdate() - timedelta(days=3),
            start=0, end=60, timezone='UTC',
        )
        signup = EventSignup.objects.create(event=event, person=self.shared, signed_up_by=self.parent)
        delete_account(self.parent)
        mine.refresh_from_db()
        self.assertEqual((mine.owner, mine.client_id), (self.shared, None))
        self.assertEqual(DrillSession.objects.count(), 1)
        signup.refresh_from_db()
        self.assertEqual(signup.signed_up_by, self.shared)

    def test_what_they_run_is_handed_off_first(self):
        club = Organization.objects.create(name='Westside Hoops', timezone='America/Chicago')
        OrganizationStaff.objects.create(organization=club, user=self.parent, role='admin')
        team = Team.objects.create(name='Blue', created_by=self.parent)
        TeamStaff.objects.create(team=team, user=self.parent, role=TeamStaff.Role.HEAD_COACH)
        location = CoachLocation.objects.create(coach=self.parent, name='Gym')
        event = CoachEvent.objects.create(
            coach=self.parent, location=location, title='Clinic', date=timezone.localdate() + timedelta(days=3),
            start=600, end=660, timezone='UTC',
        )
        EventSignup.objects.create(event=event, person=self.shared, signed_up_by=self.other_parent)
        problems = self.client.get('/api/auth/deactivation/').data['problems']
        self.assertEqual(len(problems), 3)
        self.assertIn('The organization Westside Hoops needs another admin', problems[0])
        self.assertIn('The team Blue needs a head coach', problems[1])
        self.assertIn('Cancel it first', problems[2])
        res = self.turn_off(delete=False)
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.data['error'], problems[0])
        self.assertTrue(User.objects.get(pk=self.parent.pk).is_active)

    def test_turned_off_people_are_hidden_from_their_teams(self):
        coach = User.objects.create_user('coach@example.com', None, first_name='Cam', is_coach=True)
        team = Team.objects.create(name='Blue', created_by=coach)
        TeamStaff.objects.create(team=team, user=coach, role=TeamStaff.Role.HEAD_COACH)
        TeamMember.objects.create(team=team, player=self.kid)
        self.assertIn(self.kid.pk, active_players(coach))
        self.turn_off(delete=False)
        self.assertNotIn(self.kid.pk, active_players(coach))
        roster = client_for(coach).get(f'/api/teams/{team.id}/').data['roster']
        self.assertEqual(roster, [])

    def test_parents_turn_a_youths_account_off_and_on_and_the_others_are_told(self):
        self.assertEqual(client_for(self.shared).post('/api/auth/deactivation/', {'delete': True}, format='json').status_code, 403)
        self.assertEqual(client_for(self.other_parent).get(f'/api/auth/youth/{self.kid.id}/deactivation/').status_code, 404)
        self.assertEqual(self.turn_off(youth=self.shared).status_code, 204)
        self.assertEqual(mail.outbox[-1].to, ['other@example.com'])
        self.assertIn("Sam's EveryGameHQ account will be deleted on", mail.outbox[-1].subject)
        self.assertTrue(User.objects.get(pk=self.parent.pk).is_active)
        res = client_for(self.other_parent).post(f'/api/auth/youth/{self.shared.id}/reactivation/')
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.data['deactivated'])
        self.assertEqual(self.run_deletions(), 0)
        self.assertTrue(User.objects.filter(pk=self.shared.pk).exists())
