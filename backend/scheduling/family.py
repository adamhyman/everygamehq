"""A person's family on calendars: them and the players they're a parent or guardian of, the events they signed up
for, and their teams' practices, games, and other events."""

from accounts.models import Link, User
from teams.models import TeamEvent, TeamMember, TeamStaff

from .models import EventSignup


def family(user):
    """The user and the players they're a parent or guardian of: who they can sign up for events. A player's
    coaches can't sign them up; that's for their parents."""
    kids = User.objects.filter(
        manager_links__manager=user, manager_links__role=Link.Role.PARENT, manager_links__deleted=False,
    ).order_by('first_name', 'last_name')
    return [user, *kids]


def told_about(person):
    """Who hears about a person's sign-ups: a youth's parents, or an adult themselves."""
    if person.type != User.Type.YOUTH:
        return [person]
    return list(User.objects.filter(
        member_links__member=person, member_links__role=Link.Role.PARENT, member_links__deleted=False,
    ).distinct())


def sign_up_people(user):
    """Who the user can sign up for a coach's event: their children, and themselves if they're a player (an adult
    with the Player role, or a youth, who still needs their parents' OK). Parents and coaches who don't play can't
    sign themselves up."""
    me, *kids = family(user)
    return [me, *kids] if me.type == User.Type.YOUTH or me.is_player else kids


def family_signups(user, people, start, end):
    """The events these people signed up for from start to end, by date, as (event, their signups with the user's
    first)."""
    going = {}
    for signup in EventSignup.objects.filter(person__in=people, event__date__range=(start, end)).select_related(
        'person', 'event__location', 'event__coach'
    ):
        going.setdefault(signup.event, []).append(signup)
    return [
        (event, sorted(found, key=lambda s: s.person_id != user.id))
        for event, found in sorted(going.items(), key=lambda item: (item[0].date, item[0].start))
    ]


def signed_up_json(event, signups, user):
    """An event someone in the family signed up for, as a calendar shows it: people says who's going."""
    return event.to_json() | {
        'coachName': event.coach.full_name or 'Your coach',
        'people': [
            {
                'id': s.person_id, 'name': s.person.full_name or 'No name', 'isYou': s.person_id == user.id,
                'signupId': s.id, 'paid': s.paid_at is not None,
            }
            for s in signups
        ],
    }


def family_team_event_list(user, people, start, end):
    """The events of the teams these people play on, or the user runs, from start to end, as (event, these people on
    its team with the user first, whether the user runs the team)."""
    on_team = {}
    for member in TeamMember.objects.filter(player__in=people, left_at__isnull=True).select_related('player'):
        on_team.setdefault(member.team_id, []).append(member.player)
    run = set(TeamStaff.objects.filter(user=user).values_list('team_id', flat=True))
    # An archived team's events leave calendars.
    found = TeamEvent.objects.filter(
        team_id__in=set(on_team) | run, team__archived_at__isnull=True, date__range=(start, end)
    ).select_related('team')
    return [
        (event, sorted(on_team.get(event.team_id, []), key=lambda p: p.id != user.id), event.team_id in run)
        for event in found
    ]


def family_team_event_json(event, players, runs, user):
    """A team event as a calendar shows it: people says who on the team is yours, and youRun that you run it."""
    return event.calendar_json() | {
        'people': [{'id': p.id, 'name': p.full_name or 'No name', 'isYou': p.id == user.id} for p in players],
        'youRun': runs,
    }
