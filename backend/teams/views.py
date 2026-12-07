"""Teams: a league's admins make teams in a division, add their coaches, and place the division's sign-ups on them as
a draft only they see. Announcing the division makes the draft real: rosters appear, and families and coaches are
told. Team pages are for the team's coaches, players, and families, and the league's admins."""

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from accounts.models import Link, Notification, ProfilePhoto, User, normalize_email, public_json
from accounts.photos import MAX_GROUP_PHOTO_BYTES, read_photo
from accounts.profiles import parse_id
from leagues.models import Division, Registration
from leagues.views import family_of, photo_uri, registration_json, runs
from scheduling.views import text_field

from .models import Placement, Team, TeamMember, TeamPhoto, TeamStaff


def error(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({'error': message}, status=code)


def notify(users, kind, **about):
    Notification.objects.bulk_create([Notification(user=u, kind=kind, **about) for u in users])


def staff_users(team):
    return [s.user for s in team.staff.select_related('user')]


def staff_json(staff, contact=False):
    data = {'id': staff.id, 'user': public_json(staff.user), 'role': staff.role}
    if contact:
        data |= {'email': staff.user.email, 'phone': staff.user.phone}
    return data


def find_division(request, division_id):
    """(division, None) if the user runs its league, or (None, an error response)."""
    found = Division.objects.select_related('season__league').filter(pk=division_id).first()
    if found is None:
        return None, error('No such division.', status.HTTP_404_NOT_FOUND)
    if not runs(request.user, found.season.league):
        return None, error("Only the league's admins can set up its teams.", status.HTTP_403_FORBIDDEN)
    return found, None


def find_league_team(request, team_id):
    """(team, None) if it's a league's team and the user runs the league, or (None, an error response)."""
    found = Team.objects.select_related('league', 'division').filter(pk=team_id, league__isnull=False).first()
    if found is None or not runs(request.user, found.league):
        return None, error('No such team.', status.HTTP_404_NOT_FOUND)
    return found, None


def board_json(division):
    """The division's teams, and everyone signed up for it (not on the waitlist) with their draft and announced
    teams. changes counts the players whose draft team isn't announced yet."""
    teams = division.teams.prefetch_related('staff__user')
    signed_up = division.registrations.filter(status=Registration.Status.REGISTERED).select_related(
        'player', 'registered_by', 'placement'
    )
    players = []
    for r in signed_up:
        placement = getattr(r, 'placement', None)
        players.append(registration_json(r, for_admins=True) | {
            'draftTeamId': placement.draft_team_id if placement else None,
            'teamId': placement.team_id if placement else None,
        })
    return {
        'division': {'id': division.id, 'name': division.name},
        'teams': [
            {
                'id': t.id,
                'name': t.name,
                'announced': t.announced_at is not None,
                'staff': [staff_json(s) for s in t.staff.all()],
            }
            for t in teams
        ],
        'players': players,
        'changes': sum(1 for p in players if p['draftTeamId'] != p['teamId'])
        + sum(1 for t in teams if t.announced_at is None and t.staff.all()),
    }


@api_view(['GET'])
def board(request, division_id):
    """For the league's admins: the division's teams and its players, placed or not, as drafted."""
    found, refused = find_division(request, division_id)
    if refused:
        return refused
    return Response(board_json(found))


@api_view(['POST'])
def division_teams(request, division_id):
    """POST {name}: a league's admin makes a team in the division. Nobody else sees it until it's announced."""
    found, refused = find_division(request, division_id)
    if refused:
        return refused
    try:
        name = text_field(request.data, 'name', 60, required=True)
    except ValueError as e:
        return error(str(e))
    if found.teams.filter(name__iexact=name).exists():
        return error(f'{found.name} already has a team named {name}.')
    league = found.season.league
    Team.objects.create(name=name, sport=league.sport, league=league, division=found, created_by=request.user)
    return Response(board_json(found), status=status.HTTP_201_CREATED)


@api_view(['GET', 'PUT', 'DELETE'])
def team(request, team_id):
    """GET: the team's page, for its coaches, players, and families once it's announced, and always for its league's
    admins. Coaches and admins also see each player's family and how to reach them.
    PUT {name}, for the league's admins, renames it. DELETE removes it, once nobody is placed on it."""
    if request.method == 'GET':
        return team_page(request, team_id)
    found, refused = find_league_team(request, team_id)
    if refused:
        return refused
    if request.method == 'DELETE':
        if Placement.objects.filter(Q(draft_team=found) | Q(team=found)).exists():
            return error(f'Players are placed on {found.name}. Move them off it first.')
        found.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
    try:
        name = text_field(request.data, 'name', 60, required=True)
    except ValueError as e:
        return error(str(e))
    if found.division.teams.filter(name__iexact=name).exclude(pk=found.pk).exists():
        return error(f'{found.division.name} already has a team named {name}.')
    found.name = name
    found.save()
    return Response(board_json(found.division))


def find_person(identifier):
    """An account by email or username."""
    value = str(identifier or '').strip()
    if '@' in value:
        return User.objects.filter(email=normalize_email(value), is_active=True).first()
    return User.objects.filter(username=value.lower(), is_active=True).first() if value else None


@api_view(['POST'])
def team_staff(request, team_id):
    """POST {identifier, role}: a league's admin adds someone to run the team, by their email or username: a head
    coach, an assistant coach, or a team manager. Coaches must have coach accounts, and in a beta league (any sport
    but basketball), the multi-sport beta. Once the team is announced, they're told right away; before that, when
    it's announced."""
    found, refused = find_league_team(request, team_id)
    if refused:
        return refused
    role = request.data.get('role')
    if role not in TeamStaff.Role.values:
        return error('Choose head coach, assistant coach, or team manager.')
    person = find_person(request.data.get('identifier'))
    if person is None or person.type == User.Type.YOUTH:
        return error('Nobody on EveryGameHQ has that email or username.')
    name = person.first_name or 'They'
    coaching = role != TeamStaff.Role.MANAGER
    if coaching and not person.is_coach:
        return error(f"{name} doesn't have a coach account, so they can only be the team manager.")
    if coaching and found.league.is_beta and not person.has_beta(User.BetaFeature.MULTISPORT):
        return error(f"Only coaches in the multi-sport beta can coach in {found.league.name}.")
    if found.staff.filter(user=person).exists():
        return error(f'{name} already helps run {found.name}.')
    TeamStaff.objects.create(team=found, user=person, role=role, added_by=request.user)
    if found.announced_at:
        notify([person], Notification.Kind.TEAM_COACHING, team=found)
    return Response(board_json(found.division), status=status.HTTP_201_CREATED)


@api_view(['DELETE'])
def team_staff_member(request, staff_id):
    """A league's admin takes someone off running a team."""
    found = TeamStaff.objects.select_related('team__league', 'team__division').filter(pk=staff_id).first()
    if found is None or found.team.league is None or not runs(request.user, found.team.league):
        return error('No such coach.', status.HTTP_404_NOT_FOUND)
    division = found.team.division
    found.delete()
    return Response(board_json(division))


@api_view(['PUT'])
def placement(request, registration_id):
    """PUT {teamId}: a league's admin puts a sign-up on one of its division's teams in the draft, or null to take
    them off. Nobody is told until the division's teams are announced."""
    found = Registration.objects.select_related('season__league', 'division').filter(
        pk=registration_id, status=Registration.Status.REGISTERED
    ).first()
    if found is None or not runs(request.user, found.season.league):
        return error('No such sign-up.', status.HTTP_404_NOT_FOUND)
    team_id = request.data.get('teamId')
    draft_team = None
    if team_id is not None:
        draft_team = found.division.teams.filter(pk=parse_id(team_id)).first()
        if draft_team is None:
            return error(f"Choose one of {found.division.name}'s teams.")
    Placement.objects.update_or_create(registration=found, defaults={'draft_team': draft_team})
    return Response(board_json(found.division))


def move_player(player, old, new):
    """Takes the player off old's roster and puts them on new's, either of which can be None."""
    now = timezone.now()
    if old:
        TeamMember.objects.filter(team=old, player=player, left_at__isnull=True).update(left_at=now)
    if new:
        TeamMember.objects.get_or_create(team=new, player=player, left_at__isnull=True)


@api_view(['POST'])
def announce(request, division_id):
    """A league's admin announces the division's teams: the draft becomes the rosters. Families of players whose
    team changed are told their new team (or that they're off their old one), and coaches of newly announced teams
    that they're running them. Coaches of teams announced before hear who joined or left."""
    found, refused = find_division(request, division_id)
    if refused:
        return refused
    with transaction.atomic():
        now = timezone.now()
        teams = list(found.teams.select_for_update())
        new_teams = {t.id for t in teams if t.announced_at is None}
        found.teams.filter(pk__in=new_teams).update(announced_at=now)
        changed = [
            p for p in Placement.objects.select_related('registration__player', 'draft_team', 'team').filter(
                registration__division=found, registration__status=Registration.Status.REGISTERED
            ) if p.changed
        ]
        for p in changed:
            player, old, new = p.registration.player, p.team, p.draft_team
            move_player(player, old, new)
            p.team = new
            p.save()
            family = family_of(player)
            if old and new:
                notify(family, Notification.Kind.TEAM_MOVED, team=new, old_team=old, player=player)
            elif new:
                notify(family, Notification.Kind.TEAM_PLACED, team=new, player=player)
            else:
                notify(family, Notification.Kind.TEAM_UNPLACED, old_team=old, player=player)
            if old and old.id not in new_teams:
                notify(staff_users(old), Notification.Kind.TEAM_PLAYER_LEFT, team=old, player=player)
            if new and new.id not in new_teams:
                notify(staff_users(new), Notification.Kind.TEAM_PLAYER_JOINED, team=new, player=player)
        for t in teams:
            if t.id in new_teams:
                notify(staff_users(t), Notification.Kind.TEAM_COACHING, team=t)
    return Response(board_json(found) | {'announced': len(changed)})


def leave_team(registration):
    """When a sign-up is withdrawn or moved to another division: they come off their draft and announced teams, and
    an announced team's coaches are told."""
    placement = Placement.objects.filter(registration=registration).select_related('team').first()
    if placement is None:
        return
    if placement.team:
        move_player(registration.player, placement.team, None)
        notify(staff_users(placement.team), Notification.Kind.TEAM_PLAYER_LEFT, team=placement.team, player=registration.player)
    placement.delete()


# Team pages


def families_of(users):
    """Each youth's family members, by youth id."""
    links = Link.objects.filter(member__in=users, role=Link.Role.PARENT, deleted=False).select_related('manager')
    found = {}
    for link in links:
        found.setdefault(link.member_id, []).append(link.manager)
    return found


def contact(user):
    return {'name': user.full_name or 'No name', 'email': user.email, 'phone': user.phone}


def can_see(user, team):
    """The league's admins always; once announced, its coaches and manager, its players, and their families."""
    if team.league and runs(user, team.league):
        return True
    if team.league and team.announced_at is None:
        return False
    if team.staff.filter(user=user).exists():
        return True
    players = team.members.filter(left_at__isnull=True).values_list('player_id', flat=True)
    return user.pk in players or Link.objects.filter(
        manager=user, member__in=players, role=Link.Role.PARENT, deleted=False
    ).exists()


def team_page(request, team_id):
    found = Team.objects.select_related('league', 'division__season').filter(pk=team_id).first()
    if found is None or not can_see(request.user, found):
        return error('No such team.', status.HTTP_404_NOT_FOUND)
    runs_it = found.staff.filter(user=request.user).exists() or (found.league and runs(request.user, found.league))
    members = list(found.members.filter(left_at__isnull=True).select_related('player'))
    staff = list(found.staff.select_related('user'))
    families = families_of([m.player for m in members]) if runs_it else {}
    # Everyone who can see the team sees its players' and coaches' profile pictures.
    people = [m.player_id for m in members] + [s.user_id for s in staff]
    photos = {p.user_id: p.data_uri() for p in ProfilePhoto.objects.filter(user__in=people)}
    roster = []
    for m in members:
        entry = {'id': m.id, 'player': public_json(m.player), 'photo': photos.get(m.player_id)}
        if runs_it:
            # How to reach each player: a youth's family, or an adult player themselves.
            people = families.get(m.player_id, []) if m.player.type == User.Type.YOUTH else [m.player]
            entry['contacts'] = [contact(u) for u in people]
        roster.append(entry)
    division = found.division
    return Response({
        'id': found.id,
        'name': found.name,
        'photo': photo_uri(TeamPhoto.objects.filter(team=found).first()),
        'sport': found.sport,
        'league': {'slug': found.league.slug, 'name': found.league.name} if found.league else None,
        'season': division.season.name if division else None,
        'division': division.name if division else None,
        'announced': found.announced_at is not None or found.league is None,
        # Families can reach the team's coaches.
        'staff': [staff_json(s, contact=True) | {'photo': photos.get(s.user_id)} for s in staff],
        'roster': roster,
        'youRunIt': bool(runs_it),
    })


@api_view(['PUT', 'DELETE'])
def team_photo(request, team_id):
    """PUT {photo} sets the photo at the top of the team's page from a JPEG or PNG data URI or plain base64; DELETE
    removes it. Both return {photo}. For its league's admins, and its coaches and manager once it's announced."""
    found = Team.objects.select_related('league').filter(pk=team_id).first()
    if found is None or not can_see(request.user, found):
        return error('No such team.', status.HTTP_404_NOT_FOUND)
    if not (found.staff.filter(user=request.user).exists() or (found.league and runs(request.user, found.league))):
        return error("Only the team's coaches and manager, and its league's admins, can change its photo.", status.HTTP_403_FORBIDDEN)
    if request.method == 'PUT':
        try:
            fields = read_photo(request.data.get('photo'), MAX_GROUP_PHOTO_BYTES)
        except ValueError as e:
            return error(str(e))
        TeamPhoto.objects.update_or_create(team=found, defaults=fields)
    else:
        TeamPhoto.objects.filter(team=found).delete()
    return Response({'photo': photo_uri(TeamPhoto.objects.filter(team=found).first())})


@api_view(['GET'])
def my_teams(request):
    """Teams you, or your children, play on, and teams you help run, once announced."""
    me = request.user
    children = Link.objects.filter(manager=me, role=Link.Role.PARENT, deleted=False).values_list('member_id', flat=True)
    found = Team.objects.filter(
        Q(staff__user=me) | Q(members__player__in=[me.pk, *children], members__left_at__isnull=True),
        Q(league__isnull=True) | Q(announced_at__isnull=False),
    ).distinct().select_related('league', 'division__season')
    playing = {
        m.team_id: m.player for m in TeamMember.objects.filter(
            team__in=found, player__in=[me.pk, *children], left_at__isnull=True
        ).select_related('player')
    }
    staffed = dict(TeamStaff.objects.filter(team__in=found, user=me).values_list('team_id', 'role'))
    return Response([
        {
            'id': t.id,
            'name': t.name,
            'sport': t.sport,
            'league': {'slug': t.league.slug, 'name': t.league.name} if t.league else None,
            'season': t.division.season.name if t.division else None,
            'division': t.division.name if t.division else None,
            # Your role on it, if you help run it, and who plays on it from your family.
            'yourRole': staffed.get(t.id),
            'player': public_json(playing[t.id]) if t.id in playing else None,
        }
        for t in found
    ])
