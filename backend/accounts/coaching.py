"""Who coaches whom, worked out from teams and events rather than saved.

A coach is a player's active coach while they coach a team the player is on, and for six weeks after an event of
theirs the player went to. Active coaches see and record the player's stats and can tag them in photos.

A coach has coached a player if they coached them on a team, or the player went to one of their events, in the last
year. Coaches can invite players they've coached to their own teams, and send their families messages and event
invites (outreach). An organization has coached the players on its teams and its leagues' teams, and at its events, in
the last year."""

from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from scheduling.models import CoachEvent, EventSignup
from teams.history import COACHING, staff_stints
from teams.models import TeamMember, TeamStaff

from .models import User

# How long after an event its coaches stay its players' active coaches.
ACTIVE_DAYS = 42
# How far back coaching counts toward having coached someone.
COACHED_DAYS = 365

# A league's team only counts once it's announced, since until then its players haven't been told.
SEEN = Q(team__league__isnull=True) | Q(team__announced_at__isnull=False)


def turned_on(ids):
    """The ids of these people whose accounts are on: nobody coaches, or is coached by, someone who turned theirs off."""
    return set(User.objects.filter(pk__in=ids, is_active=True).values_list('pk', flat=True))


def started_within(events, days):
    """The events in a queryset that started in the last days days and weren't canceled."""
    now = timezone.now()
    since = now - timedelta(days=days)
    # A day wider on each side, for events anywhere in the world.
    events = events.filter(canceled_at__isnull=True, date__range=(since.date() - timedelta(days=1), now.date() + timedelta(days=1)))
    return [e for e in events if since <= e.starts_at() <= now]


def went_to(events):
    """Ids of who was signed up for these events."""
    return set(EventSignup.objects.filter(event__in=events).values_list('person_id', flat=True))


def active_players(coach):
    """Ids of the players this coach coaches now: on teams they coach, or at their events in the last six weeks."""
    if not coach.is_coach:
        return set()
    teams = TeamStaff.objects.filter(SEEN, user=coach, role__in=COACHING, team__archived_at__isnull=True).values('team')
    ids = set(TeamMember.objects.filter(team__in=teams, left_at__isnull=True).values_list('player_id', flat=True))
    ids |= went_to(started_within(CoachEvent.objects.filter(CoachEvent.worked_by(coach)), ACTIVE_DAYS))
    ids.discard(coach.pk)
    return turned_on(ids)


def active_coaches(player_ids):
    """Ids of the active coaches of any of these players."""
    teams = TeamMember.objects.filter(
        SEEN, player__in=player_ids, left_at__isnull=True, team__archived_at__isnull=True
    ).values('team')
    ids = set(TeamStaff.objects.filter(team__in=teams, role__in=COACHING).values_list('user_id', flat=True))
    events = CoachEvent.objects.filter(signups__person__in=player_ids).distinct().prefetch_related('other_coaches')
    for event in started_within(events, ACTIVE_DAYS):
        ids |= {event.coach_id, *(u.pk for u in event.other_coaches.all())}
    return set(User.objects.filter(pk__in=ids - set(player_ids), is_coach=True, is_active=True).values_list('pk', flat=True))


def is_active_coach(coach, player):
    return coach.is_authenticated and player.pk in active_players(coach)


def coached_players(coach):
    """Ids of the players this coach has coached in the last year, on a team or at one of their events."""
    if not coach.is_coach:
        return set()
    since = timezone.now() - timedelta(days=COACHED_DAYS)
    ids = set()
    for stint in staff_stints([coach]):
        # An archived team's season is over.
        end = min((t for t in (stint.end, stint.team.archived_at) if t), default=None)
        if stint.role not in COACHING or (end and end <= since):
            continue
        # On the team at the same time as the coach, sometime in the last year.
        members = TeamMember.objects.filter(team=stint.team).filter(
            Q(left_at__isnull=True) | Q(left_at__gt=max(stint.start, since))
        )
        if end:
            members = members.filter(joined_at__lt=end)
        ids |= set(members.values_list('player_id', flat=True))
    ids |= went_to(started_within(CoachEvent.objects.filter(CoachEvent.worked_by(coach)), COACHED_DAYS))
    ids.discard(coach.pk)
    return turned_on(ids)


def org_coached_players(organization):
    """Ids of the players an organization has coached in the last year: on its teams, its leagues' announced teams,
    or at its events."""
    since = timezone.now() - timedelta(days=COACHED_DAYS)
    teams = Q(team__organization=organization) | Q(team__league__organization=organization, team__announced_at__isnull=False)
    members = TeamMember.objects.filter(teams).filter(Q(left_at__isnull=True) | Q(left_at__gt=since)).exclude(
        team__archived_at__lte=since
    )
    ids = set(members.values_list('player_id', flat=True))
    ids |= went_to(started_within(CoachEvent.objects.filter(organization=organization), COACHED_DAYS))
    return turned_on(ids)
