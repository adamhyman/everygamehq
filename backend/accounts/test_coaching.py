from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from scheduling.models import CoachEvent, CoachLocation, EventSignup
from teams.models import PastStaff, Team, TeamMember, TeamStaff

from .coaching import active_coaches, active_players, coached_players, is_active_coach
from .models import User


def coach_team(coach, *players, role=TeamStaff.Role.HEAD_COACH, days_ago=0):
    """A coach's own team with these players on it, which makes the coach their active coach. They all joined it
    days_ago days ago."""
    team = Team.objects.create(name=f"{coach.first_name}'s team", created_by=coach)
    TeamStaff.objects.create(team=team, user=coach, role=role)
    for player in players:
        TeamMember.objects.create(team=team, player=player)
    if days_ago:
        joined = timezone.now() - timedelta(days=days_ago)
        team.staff.update(created_at=joined)
        team.members.update(joined_at=joined)
    return team


def went_to_event(coach, player, days_ago, **fields):
    """An event of the coach's that started days_ago days ago, with the player signed up."""
    location = CoachLocation.objects.create(coach=coach, name='Gym')
    event = CoachEvent.objects.create(
        coach=coach, location=location, title='Clinic', date=timezone.localdate() - timedelta(days=days_ago),
        start=0, end=60, timezone='UTC', **fields,
    )
    EventSignup.objects.create(event=event, person=player, signed_up_by=player)
    return event


class CoachingTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create(email='coach@example.com', first_name='Coach', is_coach=True)
        self.kid = User.objects.create(email='kid@example.com', first_name='Kid', type=User.Type.YOUTH)

    def test_a_team_they_coach_now(self):
        coach_team(self.coach, self.kid, role=TeamStaff.Role.ASSISTANT)
        self.assertEqual(active_players(self.coach), {self.kid.id})
        self.assertEqual(active_coaches([self.kid.id]), {self.coach.id})
        self.assertEqual(coached_players(self.coach), {self.kid.id})

    def test_team_managers_dont_coach(self):
        coach_team(self.coach, self.kid, role=TeamStaff.Role.MANAGER)
        self.assertEqual((active_players(self.coach), coached_players(self.coach)), (set(), set()))

    def test_leaving_the_team_ends_active_coaching_but_still_counts_for_a_year(self):
        team = coach_team(self.coach, self.kid, days_ago=500)
        TeamMember.objects.filter(team=team).update(left_at=timezone.now() - timedelta(days=30))
        self.assertFalse(is_active_coach(self.coach, self.kid))
        self.assertEqual(coached_players(self.coach), {self.kid.id})
        TeamMember.objects.filter(team=team).update(left_at=timezone.now() - timedelta(days=400))
        self.assertEqual(coached_players(self.coach), set())

    def test_archived_teams_are_over(self):
        team = coach_team(self.coach, self.kid, days_ago=100)
        team.archived_at = timezone.now() - timedelta(days=10)
        team.save()
        self.assertEqual((active_players(self.coach), coached_players(self.coach)), (set(), {self.kid.id}))

    def test_past_coaches_only_coached_players_on_the_team_with_them(self):
        team = Team.objects.create(name='Hawks')
        now = timezone.now()
        PastStaff.objects.create(
            team=team, user=self.coach, role=TeamStaff.Role.HEAD_COACH, started_at=now - timedelta(days=200),
            ended_at=now - timedelta(days=100),
        )
        TeamMember.objects.filter(pk=TeamMember.objects.create(team=team, player=self.kid).pk).update(
            joined_at=now - timedelta(days=300)
        )
        later = User.objects.create(email='later@example.com', is_player=True)
        member = TeamMember.objects.create(team=team, player=later)
        TeamMember.objects.filter(pk=member.pk).update(joined_at=now - timedelta(days=50))
        self.assertEqual(coached_players(self.coach), {self.kid.id})
        self.assertEqual(active_players(self.coach), set())

    def test_league_teams_count_once_announced(self):
        from leagues.models import League
        from organizations.models import Organization

        league = League.objects.create(organization=Organization.objects.create(name='Rec'), slug='rec', name='Rec')
        team = coach_team(self.coach, self.kid)
        team.league = league
        team.save()
        self.assertEqual(active_players(self.coach), set())
        team.announced_at = timezone.now()
        team.save()
        self.assertEqual(active_players(self.coach), {self.kid.id})

    def test_events_make_them_active_for_six_weeks_and_count_for_a_year(self):
        went_to_event(self.coach, self.kid, days_ago=41)
        self.assertEqual(active_players(self.coach), {self.kid.id})
        self.assertEqual(active_coaches([self.kid.id]), {self.coach.id})
        CoachEvent.objects.update(date=timezone.localdate() - timedelta(days=43))
        self.assertEqual((active_players(self.coach), coached_players(self.coach)), (set(), {self.kid.id}))
        CoachEvent.objects.update(date=timezone.localdate() - timedelta(days=366))
        self.assertEqual(coached_players(self.coach), set())

    def test_events_count_once_they_start(self):
        event = went_to_event(self.coach, self.kid, days_ago=-1)
        self.assertEqual((active_players(self.coach), coached_players(self.coach)), (set(), set()))
        event.canceled_at = timezone.now()
        event.date = timezone.localdate() - timedelta(days=1)
        event.save()
        self.assertEqual((active_players(self.coach), coached_players(self.coach)), (set(), set()))

    def test_other_coaches_at_an_event_coach_too(self):
        helper = User.objects.create(email='helper@example.com', is_coach=True)
        went_to_event(self.coach, self.kid, days_ago=2).other_coaches.add(helper)
        self.assertEqual(active_players(helper), {self.kid.id})
        self.assertEqual(active_coaches([self.kid.id]), {self.coach.id, helper.id})

    def test_only_coaches_coach(self):
        coach_team(self.coach, self.kid)
        self.coach.is_coach = False
        self.coach.save()
        self.assertEqual((active_players(self.coach), coached_players(self.coach)), (set(), set()))
        self.assertEqual(active_coaches([self.kid.id]), set())

    def test_organizations_coached_players_on_their_teams_leagues_and_events(self):
        from leagues.models import League
        from organizations.models import Organization

        from .coaching import org_coached_players

        club = Organization.objects.create(name='Westside Hoops')
        travel = coach_team(self.coach, self.kid)
        travel.organization = club
        travel.save()
        rec = User.objects.create(email='rec@example.com', type=User.Type.YOUTH)
        league_team = Team.objects.create(name='Rec 10U', league=League.objects.create(organization=club, slug='rec', name='Rec'))
        TeamMember.objects.create(team=league_team, player=rec)
        camper = User.objects.create(email='camper@example.com', type=User.Type.YOUTH)
        went_to_event(self.coach, camper, days_ago=100, organization=club)
        # The league's team counts once it's announced.
        self.assertEqual(org_coached_players(club), {self.kid.id, camper.id})
        league_team.announced_at = timezone.now()
        league_team.save()
        self.assertEqual(org_coached_players(club), {self.kid.id, camper.id, rec.id})
        self.assertEqual(org_coached_players(Organization.objects.create(name='Other')), set())
