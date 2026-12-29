"""A coach's own team, like a travel team: made by a coach, who becomes its head coach. Its head coaches invite
players, and a youth's family (or an adult player) says yes before they join. It can apply to play in a league's
division, where teams apply; the league's admins approve or decline, in the order applications came in."""

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from accounts.coaching import coached_players
from accounts.models import Link, Notification, User, public_json
from accounts.profiles import parse_id
from leagues.models import Division, League
from leagues.views import family_of, runs
from scheduling.models import coaching_timezone
from scheduling.views import text_field
from tracker.sports import SPORTS

from .models import Team, TeamApplication, TeamInvite, TeamMember, TeamStaff
from .views import archived, can_see, changed_team, error, family_and_self, find_managed_team, find_person, manages, notify, team_json


def head_coaches(team):
    return [s.user for s in team.staff.filter(role=TeamStaff.Role.HEAD_COACH).select_related('user')]


def mark_answered(**about):
    Notification.objects.filter(read=False, **about).update(read=True)


def create_team(request):
    me = request.user
    if not me.is_coach:
        return error('Only coaches can make a team.', status.HTTP_403_FORBIDDEN)
    if me.is_junior_coach:
        return error("Junior Coaches can't make teams, but a team's coach can add you as an assistant coach.", status.HTTP_403_FORBIDDEN)
    try:
        name = text_field(request.data, 'name', 60, required=True)
    except ValueError as e:
        return error(str(e))
    sport = request.data.get('sport') or me.active_sports()[0]
    if sport not in me.active_sports():
        return error('Choose one of the sports you coach.')
    with transaction.atomic():
        team = Team.objects.create(name=name, sport=sport, timezone=coaching_timezone(me), created_by=me)
        TeamStaff.objects.create(team=team, user=me, role=TeamStaff.Role.HEAD_COACH, added_by=me)
    return Response(team_json(me, team), status=status.HTTP_201_CREATED)


def application_json(application, with_roster=False):
    season = application.division.season
    data = {
        'id': application.id,
        'status': application.status,
        'league': {'slug': season.league.slug, 'name': season.league.name},
        'season': season.name,
        'divisionId': application.division_id,
        'division': application.division.name,
        'notes': application.notes,
        'createdAt': round(application.created_at.timestamp() * 1000),
    }
    if with_roster:
        # What a league's admins need to decide: the team, its coaches and how to reach them, and its players.
        team = application.team
        players = [m.player for m in team.members.filter(left_at__isnull=True, player__is_active=True).select_related('player')]
        data['team'] = {
            'id': team.id,
            'name': team.name,
            'staff': [
                {'id': s.id, 'user': public_json(s.user), 'role': s.role, 'email': s.user.email, 'phone': s.user.phone}
                for s in team.staff.filter(user__is_active=True).select_related('user')
            ],
            'roster': [
                {'player': public_json(p), 'birthDate': p.birth_date.isoformat() if p.birth_date else None}
                for p in players
            ],
        }
    return data


def independent_json(user, team, members):
    """What a coach's own team's page adds: the leagues it plays in, and for its head coaches, its applications and
    invites waiting for an answer. Families see the invites to their own players, to answer them there."""
    if team.league:
        return {}
    applications = team.applications.exclude(status=TeamApplication.Status.WITHDRAWN).select_related('division__season__league')
    data = {
        'independent': True,
        'archived': team.archived_at is not None,
        # Where it plays, for its coaches and team manager to change in its settings.
        'timezone': team.timezone,
        'playsIn': [application_json(a) for a in applications if a.status == TeamApplication.Status.APPROVED],
    }
    invites = team.invites.filter(status=TeamInvite.Status.PENDING).select_related('player', 'invited_by')
    if manages(user, team):
        data['applications'] = [application_json(a) for a in applications]
        data['invites'] = [i.to_json() for i in invites]
    else:
        mine = family_and_self(user)
        data['invites'] = [i.to_json() for i in invites if i.player_id in mine]
    return data


def find_own_team(request, team_id):
    """(team, None) if it's a coach's own team and the user is a head coach of it, or (None, an error response)."""
    found, refused = find_managed_team(request, team_id)
    if refused:
        return None, refused
    if found.league:
        return None, error(f'{found.league.name} decides who plays on its teams.')
    return found, None


@api_view(['GET'])
def invitable(request, team_id):
    """For a head coach of their own team: the players they could invite without typing a name, the players they've
    coached in the last year (accounts/coaching.py) and their own children, who aren't on the team or invited
    already."""
    found, refused = find_own_team(request, team_id)
    if refused:
        return refused
    children = Link.objects.filter(manager=request.user, deleted=False).values_list('member_id', flat=True)
    taken = set(found.members.filter(left_at__isnull=True).values_list('player_id', flat=True)) | set(
        found.invites.filter(status=TeamInvite.Status.PENDING).values_list('player_id', flat=True)
    )
    people = User.objects.filter(
        Q(type=User.Type.YOUTH) | Q(is_player=True), pk__in=(set(children) | coached_players(request.user)) - taken,
        is_active=True,
    ).order_by('first_name', 'last_name')
    return Response([{'id': p.id, 'name': p.full_name or 'No name', 'player': public_json(p)} for p in people])


@api_view(['POST'])
def invites(request, team_id):
    """POST {playerId} or {identifier} (their email or username): a head coach asks a player to join their own team.
    A youth's family, or an adult player, is asked and answers; when the coach is the player or their family, the
    player joins right away."""
    found, refused = find_own_team(request, team_id)
    if refused or (refused := archived(found)):
        return refused
    data = request.data
    if data.get('playerId') is not None:
        player = User.objects.filter(pk=parse_id(data.get('playerId')), is_active=True).first()
    else:
        player = find_person(data.get('identifier'))
    if player is None or not (player.type == User.Type.YOUTH or player.is_player):
        return error('No player on EveryGameHQ has that email or username.')
    name = player.first_name or 'They'
    if found.members.filter(player=player, left_at__isnull=True).exists():
        return error(f'{name} is already on {found.name}.')
    if found.invites.filter(player=player, status=TeamInvite.Status.PENDING).exists():
        return error(f'{name} is already invited.')
    answerers = family_of(player)
    if not answerers:
        return error(f'{name} needs a parent or guardian on EveryGameHQ to say yes to joining a team.')
    with transaction.atomic():
        invite = TeamInvite.objects.create(team=found, player=player, invited_by=request.user)
        if request.user in answerers:
            accept(invite, request.user)
        else:
            notify(answerers, Notification.Kind.TEAM_INVITE, team_invite=invite)
    return changed_team(request, found, status.HTTP_201_CREATED)


def accept(invite, by):
    invite.status, invite.answered_by, invite.answered_at = TeamInvite.Status.ACCEPTED, by, timezone.now()
    invite.save()
    TeamMember.objects.get_or_create(team=invite.team, player=invite.player, left_at__isnull=True)


@api_view(['POST', 'DELETE'])
def invite(request, invite_id):
    """POST {answer: "accept" or "decline"}: the player's family, or an adult player, answers; the team's head coaches
    are told. DELETE: a head coach takes the invite back."""
    found = TeamInvite.objects.select_related('team', 'player').filter(pk=invite_id, status=TeamInvite.Status.PENDING).first()
    if found is None:
        return error('This invite was already answered or taken back.', status.HTTP_404_NOT_FOUND)
    if request.method == 'DELETE':
        if not manages(request.user, found.team):
            return error('No such invite.', status.HTTP_404_NOT_FOUND)
        found.status, found.answered_at = TeamInvite.Status.CANCELED, timezone.now()
        found.save()
        mark_answered(team_invite=found)
        return changed_team(request, found.team)
    if request.user not in family_of(found.player):
        return error("Only the player's family can answer this.", status.HTTP_403_FORBIDDEN)
    if refused := archived(found.team):
        return refused
    answer = request.data.get('answer')
    if answer not in ('accept', 'decline'):
        return error('answer must be accept or decline.')
    with transaction.atomic():
        if answer == 'accept':
            accept(found, request.user)
        else:
            found.status, found.answered_by, found.answered_at = TeamInvite.Status.DECLINED, request.user, timezone.now()
            found.save()
        mark_answered(team_invite=found)
        notify(head_coaches(found.team), Notification.Kind.TEAM_INVITE_ANSWERED, team_invite=found)
    return Response(found.to_json())


@api_view(['DELETE'])
def member(request, member_id):
    """Takes a player off a coach's own team: a head coach does (their family is told), or the player's family, or an
    adult player, leaves (the team's coaches are told). A league's teams are changed by the league."""
    found = TeamMember.objects.select_related('team__league', 'player').filter(pk=member_id, left_at__isnull=True).first()
    if found is None or not can_see(request.user, found.team):
        return error('No such player.', status.HTTP_404_NOT_FOUND)
    team, player = found.team, found.player
    if team.league:
        return error(f'{team.league.name} decides who plays on its teams.')
    if refused := archived(team):
        return refused
    by_coach = manages(request.user, team)
    if not by_coach and player.id not in family_and_self(request.user):
        return error("Only the team's head coaches or the player's family can take them off.", status.HTTP_403_FORBIDDEN)
    found.left_at = timezone.now()
    found.save()
    if by_coach:
        notify([u for u in family_of(player) if u != request.user], Notification.Kind.TEAM_UNPLACED, old_team=team, player=player)
    else:
        notify(head_coaches(team), Notification.Kind.TEAM_PLAYER_LEFT, team=team, player=player)
    return Response(status=status.HTTP_204_NO_CONTENT)



@api_view(['POST', 'DELETE'])
def archive(request, team_id):
    """POST: a head coach archives their own team, like after its last season. Its invites and applications waiting
    for an answer are taken back, and nothing about it changes until it's unarchived (DELETE). Not while it plays in
    a league."""
    found, refused = find_own_team(request, team_id)
    if refused:
        return refused
    if request.method == 'DELETE':
        found.archived_at = None
        found.save()
        return changed_team(request, found)
    if found.archived_at:
        return error(f'{found.name} is already archived.')
    if found.applications.filter(status=TeamApplication.Status.APPROVED).exists():
        return error(f'{found.name} plays in a league. Withdraw it from the league first.')
    now = timezone.now()
    with transaction.atomic():
        for waiting in found.invites.filter(status=TeamInvite.Status.PENDING):
            waiting.status, waiting.answered_at = TeamInvite.Status.CANCELED, now
            waiting.save()
            mark_answered(team_invite=waiting)
        for waiting in found.applications.filter(status=TeamApplication.Status.PENDING):
            waiting.status, waiting.answered_at = TeamApplication.Status.WITHDRAWN, now
            waiting.save()
            mark_answered(team_application=waiting)
        found.archived_at = now
        found.save()
    return changed_team(request, found)


# Applying to leagues


@api_view(['POST'])
def apply(request, team_id):
    """POST {divisionId, notes}: a head coach of their own team applies to play in a division of a league where teams
    apply, while the season's sign-ups are open. The team plays the league's sport, its coaches need the multi-sport
    beta in a beta league, and it applies once a season. The league's admins are asked."""
    found, refused = find_own_team(request, team_id)
    if refused or (refused := archived(found)):
        return refused
    division = Division.objects.select_related('season__league').filter(pk=parse_id(request.data.get('divisionId'))).first()
    if division is None:
        return error('Choose a division.')
    season, league = division.season, division.season.league
    if league.team_mode != League.TeamMode.APPLICATIONS:
        return error(f"{league.name} makes its own teams, so teams can't apply.")
    if found.sport != league.sport:
        return error(f'{league.name} is a {SPORTS[league.sport]["name"].lower()} league, and {found.name} plays {SPORTS[found.sport]["name"].lower()}.')
    if not season.registration_open:
        return error(f'Sign-ups for {season.name} are closed.')
    coaches = found.staff.exclude(role=TeamStaff.Role.MANAGER).select_related('user')
    if league.is_beta and any(not s.user.has_beta(User.BetaFeature.MULTISPORT) for s in coaches):
        return error(f"Every coach on {found.name} needs the multi-sport beta to play in {league.name}.")
    if found.applications.filter(division__season=season, status__in=['pending', 'approved']).exists():
        return error(f'{found.name} already applied to {season.name}.')
    try:
        notes = text_field(request.data, 'notes', 2000)
    except ValueError as e:
        return error(str(e))
    application = TeamApplication.objects.create(team=found, division=division, applied_by=request.user, notes=notes)
    notify(list(league.runners()), Notification.Kind.TEAM_APPLICATION, team_application=application)
    return changed_team(request, found, status.HTTP_201_CREATED)


@api_view(['PUT', 'DELETE'])
def application(request, application_id):
    """PUT {answer: "approve" or "decline"}: one of the league's admins answers an application, even past the
    division's spots; the team's coaches are told. DELETE: the team's head coach withdraws it, or the league's admins
    take an approved team out (its coaches are told)."""
    found = TeamApplication.objects.select_related('team', 'division__season__league').filter(
        pk=application_id, status__in=['pending', 'approved']
    ).first()
    is_admin = found is not None and runs(request.user, found.division.season.league)
    is_coach = found is not None and manages(request.user, found.team)
    if found is None or not (is_admin or is_coach):
        return error('No such application.', status.HTTP_404_NOT_FOUND)
    coaches = [s.user for s in found.team.staff.select_related('user')]
    if request.method == 'DELETE':
        found.status, found.answered_at = TeamApplication.Status.WITHDRAWN, timezone.now()
        if not is_coach:
            # The league took the team out, so its coaches are told.
            found.answered_by = request.user
        found.save()
        mark_answered(team_application=found)
        if not is_coach:
            notify(coaches, Notification.Kind.TEAM_APPLICATION_ANSWERED, team_application=found)
        return Response(status=status.HTTP_204_NO_CONTENT)
    if not is_admin:
        return error("Only the league's admins can answer it.", status.HTTP_403_FORBIDDEN)
    answer = request.data.get('answer')
    if answer not in ('approve', 'decline') or found.status != TeamApplication.Status.PENDING:
        return error('answer must be approve or decline, for an application waiting for an answer.')
    found.status = TeamApplication.Status.APPROVED if answer == 'approve' else TeamApplication.Status.DECLINED
    found.answered_by, found.answered_at = request.user, timezone.now()
    found.save()
    mark_answered(team_application=found)
    notify(coaches, Notification.Kind.TEAM_APPLICATION_ANSWERED, team_application=found)
    return Response(application_json(found, with_roster=True))


@api_view(['GET'])
def division_applications(request, division_id):
    """For the league's admins: the teams that applied to the division, approved and waiting, in the order they
    applied, with their coaches, how to reach them, and their rosters."""
    found = Division.objects.select_related('season__league').filter(pk=division_id).first()
    if found is None or not runs(request.user, found.season.league):
        return error('No such division.', status.HTTP_404_NOT_FOUND)
    applications = found.applications.filter(status__in=['pending', 'approved']).select_related('team', 'division__season__league')
    return Response([application_json(a, with_roster=True) for a in applications])
