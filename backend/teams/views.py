"""Teams: a league's admins make teams in a division, add their coaches, and place the division's sign-ups on them as
a draft only they see. Announcing the division makes the draft real: rosters appear, and families and coaches are
told. A coach's own team is run by its head coaches instead (see independent.py). Team pages are for the team's
coaches, players, and families, and the league's admins; a team can also have a public page, for anyone with the link,
with its coaches and, if chosen, its schedule, but never its players."""

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotAuthenticated
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from accounts.models import Link, Notification, ProfilePhoto, User, check_timezone, normalize_email, public_json
from accounts.photos import GROUP_PHOTO_SIDE, photo_url, read_photo, replace_photo
from accounts.profiles import parse_id
from leagues.models import Division, League, Registration
from leagues.views import family_of, registration_json, runs
from scheduling.models import coaching_timezone
from scheduling.views import text_field
from tracker.sports import BASKETBALL, SPORTS

from .models import PastStaff, Placement, Team, TeamMember, TeamPhoto, TeamStaff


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


def manages(user, team):
    """Who runs a team's roster and settings: its league's admins, or for a coach's own team, its head coaches, and
    if it plays for an organization, the organization's admins."""
    if team.league:
        return runs(user, team.league)
    if team.organization_id and team.organization.is_admin(user):
        return True
    return team.staff.filter(user=user, role=TeamStaff.Role.HEAD_COACH).exists()


def archived(team):
    """The answer to a change to an archived team, or None when it isn't archived (see Team.archived_at)."""
    if team.archived_at:
        return error(f"{team.name} is archived, so it can't be changed. A head coach can unarchive it in its Settings.")
    return None


def find_managed_team(request, team_id, settings=False):
    """(team, None) if the user manages it (see manages), or (None, an error response). With settings, a coach's own
    team's assistant coaches and team manager can too: they change its name and where it plays, but only its head
    coaches remove it or change who's on it."""
    found = Team.objects.select_related('league', 'division').filter(pk=team_id).first()
    if found is None or not can_see(request.user, found):
        return None, error('No such team.', status.HTTP_404_NOT_FOUND)
    staff = settings and not found.league and found.staff.filter(user=request.user).exists()
    if not (staff or manages(request.user, found)):
        who = "the league's admins" if found.league else 'its coaches and team manager' if settings else 'its head coaches'
        return None, error(f'Only {who} can change {found.name}.', status.HTTP_403_FORBIDDEN)
    return found, None


def changed_team(request, team, code=status.HTTP_200_OK):
    """What a change to a team answers with: a league's board for its division, or a coach's own team's page."""
    if team.league:
        return Response(board_json(team.division), status=code)
    return Response(team_json(request.user, team), status=code)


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
    # Where the league's other teams play, or for its first team, where the admin coaches or lives.
    zone = league.teams.values_list('timezone', flat=True).first() or coaching_timezone(request.user)
    Team.objects.create(name=name, sport=league.sport, timezone=zone, league=league, division=found, created_by=request.user)
    return Response(board_json(found), status=status.HTTP_201_CREATED)


@api_view(['GET', 'PUT', 'DELETE'])
@permission_classes([AllowAny])
def team(request, team_id):
    """GET: the team's page, for its coaches, players, and families (once announced, for a league's team), and
    always for its league's admins. Coaches and admins also see each player's family and how to reach them.
    PUT {name, timezone} renames it and, if timezone is sent, says where it plays (see events.team_timezone): for a
    league's team, its admins; for a coach's own team, its coaches and team manager. DELETE removes it: for a league's
    team, its admins, once nobody is placed on it; for a coach's own team, its head coaches, once it has no players
    and isn't in a league. Anyone else, logged in or not, gets its public page if it has one (see public_team_json)."""
    if request.method == 'GET':
        return team_page(request, team_id)
    if not request.user.is_authenticated:
        raise NotAuthenticated()
    found, refused = find_managed_team(request, team_id, settings=request.method == 'PUT')
    if refused:
        return refused
    if request.method == 'DELETE':
        if found.league and Placement.objects.filter(Q(draft_team=found) | Q(team=found)).exists():
            return error(f'Players are placed on {found.name}. Move them off it first.')
        if not found.league and found.members.filter(left_at__isnull=True).exists():
            return error(f'{found.name} has players. Take them off it first.')
        if found.applications.filter(status='approved').exists():
            return error(f'{found.name} plays in a league. Withdraw it from the league first.')
        if found.members.exists():
            return error(f'Players have been on {found.name}, so it stays as part of their history.'
                         + ('' if found.league else ' Archive it instead.'))
        found.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
    if refused := archived(found):
        return refused
    try:
        name = text_field(request.data, 'name', 60, required=True)
        zone = check_timezone(request.data['timezone']) if 'timezone' in request.data else found.timezone
    except ValueError as e:
        return error(str(e))
    if found.division and found.division.teams.filter(name__iexact=name).exclude(pk=found.pk).exists():
        return error(f'{found.division.name} already has a team named {name}.')
    found.name, found.timezone = name, zone
    found.save()
    return changed_team(request, found)


def find_person(identifier):
    """An account by email or username."""
    value = str(identifier or '').strip()
    if '@' in value:
        return User.objects.filter(email=normalize_email(value), is_active=True).first()
    return User.objects.filter(username=value.lower(), is_active=True).first() if value else None


@api_view(['POST'])
def team_staff(request, team_id):
    """POST {identifier, role}: someone who manages the team (see manages) adds someone to run it, by their email or
    username: a head coach, an assistant coach, or a team manager. Coaches must have coach accounts, and for any sport
    but basketball, the multi-sport beta. Once a league's team is announced, they're told right away; before that,
    when it's announced. A coach's own team tells them right away."""
    found, refused = find_managed_team(request, team_id)
    if refused or (refused := archived(found)):
        return refused
    role = request.data.get('role')
    if role not in TeamStaff.Role.values:
        return error('Choose head coach, assistant coach, or team manager.')
    person = find_person(request.data.get('identifier'))
    # Youth can't run teams, except Junior Coaches as assistant coaches.
    if person is None or (person.type == User.Type.YOUTH and not person.is_junior_coach):
        return error('Nobody on EveryGameHQ has that email or username.')
    name = person.first_name or 'They'
    if person.is_junior_coach and role != TeamStaff.Role.ASSISTANT:
        return error(f'{name} is a Junior Coach, so they can only be an assistant coach.')
    coaching = role != TeamStaff.Role.MANAGER
    if coaching and not person.is_coach:
        return error(f"{name} doesn't have a coach account, so they can only be the team manager.")
    beta = found.league.is_beta if found.league else found.sport != BASKETBALL
    if coaching and beta and not person.has_beta(User.BetaFeature.MULTISPORT):
        where = found.league.name if found.league else f'{SPORTS[found.sport]["name"].lower()} teams'
        return error(f'Only coaches in the multi-sport beta can coach in {where}.')
    if found.staff.filter(user=person).exists():
        return error(f'{name} already helps run {found.name}.')
    TeamStaff.objects.create(team=found, user=person, role=role, added_by=request.user)
    if found.announced_at or not found.league:
        notify([person], Notification.Kind.TEAM_COACHING, team=found)
    return changed_team(request, found, status.HTTP_201_CREATED)


@api_view(['DELETE'])
def team_staff_member(request, staff_id):
    """Someone who manages the team (see manages) takes someone off running it. A coach's own team keeps at least
    one head coach."""
    found = TeamStaff.objects.select_related('team__league', 'team__division').filter(pk=staff_id).first()
    if found is None or not manages(request.user, found.team):
        return error('No such coach.', status.HTTP_404_NOT_FOUND)
    team = found.team
    if refused := archived(team):
        return refused
    heads = team.staff.filter(role=TeamStaff.Role.HEAD_COACH)
    if not team.league and found.role == TeamStaff.Role.HEAD_COACH and heads.count() == 1:
        return error(f'{team.name} needs a head coach. Add another before taking {found.user.first_name or "them"} off.')
    # Kept for people's pages, once anyone besides the league's admins could see the team.
    if team.announced_at or not team.league:
        PastStaff.objects.create(team=team, user=found.user, role=found.role, started_at=found.created_at, ended_at=timezone.now())
    found.delete()
    return changed_team(request, team)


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
    links = Link.objects.filter(member__in=users, deleted=False).select_related('manager')
    found = {}
    for link in links:
        found.setdefault(link.member_id, []).append(link.manager)
    return found


def contact(user):
    return {'name': user.full_name or 'No name', 'email': user.email, 'phone': user.phone}


def family_and_self(user):
    """The user and the players they're family to."""
    children = Link.objects.filter(manager=user, deleted=False).values_list('member_id', flat=True)
    return [user.pk, *children]


def can_see(user, team):
    """The league's admins always; once announced, its coaches and manager, its players, and their families. A coach's
    own team is also seen by families it invited, by the admins of leagues it applied to, and by the admins of the
    organization it plays for."""
    if team.league and runs(user, team.league):
        return True
    if team.organization_id and team.organization.is_admin(user):
        return True
    if team.league and team.announced_at is None:
        return False
    if team.staff.filter(user=user).exists():
        return True
    mine = family_and_self(user)
    if team.members.filter(left_at__isnull=True, player__in=mine).exists():
        return True
    if team.league:
        return False
    return team.invites.filter(status='pending', player__in=mine).exists() or team.applications.filter(
        League.run_by(user, 'division__season__league__'), status__in=['pending', 'approved']
    ).exists()


def sees(user, team):
    """can_see, for anyone, logged in or not."""
    return user.is_authenticated and can_see(user, team)


def team_page(request, team_id):
    found = Team.objects.select_related('league', 'division__season').filter(pk=team_id).first()
    if found is not None and sees(request.user, found):
        return Response(team_json(request.user, found))
    if found is not None and found.is_public():
        return Response(public_team_json(found))
    return error('No such team.', status.HTTP_404_NOT_FOUND)


def where_it_plays(team):
    """What every team page says about it: its name, photo, sport, and where it plays."""
    division = team.division
    return {
        'id': team.id,
        'name': team.name,
        'photo': photo_url(TeamPhoto.objects.filter(team=team).first()),
        'sport': team.sport,
        'league': {'slug': team.league.slug, 'name': team.league.name} if team.league else None,
        'season': division.season.name if division else None,
        'division': division.name if division else None,
    }


def public_team_json(team):
    """The team's public page, for anyone with the link: where it plays, its coaches and manager (without how to
    reach them), and whether its schedule is shown. Never its players or their families."""
    staff = list(team.staff.filter(user__is_active=True).select_related('user'))
    photos = {p.user_id: p.url for p in ProfilePhoto.shown().filter(user__in=[s.user_id for s in staff])}
    plays_in = [] if team.league else team.applications.filter(status='approved').select_related('division__season__league')
    return where_it_plays(team) | {
        'publicView': True,
        'archived': team.archived_at is not None,
        # The leagues it plays in, without what it wrote when applying.
        'playsIn': [
            {'league': {'slug': a.division.season.league.slug, 'name': a.division.season.league.name},
             'season': a.division.season.name, 'division': a.division.name}
            for a in plays_in
        ],
        'staff': [staff_json(s) | {'photo': photos.get(s.user_id)} for s in staff],
        'publicSchedule': team.public_schedule,
    }


def chat_json(user, found):
    """Whether you're in the team's chat (messaging/members.py), and how many of its messages are waiting for you."""
    from messaging.members import in_team_chat
    from messaging.views import team_chat_unread

    in_chat = in_team_chat(user, found)
    return {'inChat': in_chat, 'chatUnread': team_chat_unread(user, found) if in_chat else 0}


def team_json(user, found):
    """The team's page as this user sees it."""
    from .independent import independent_json

    runs_it = found.staff.filter(user=user).exists() or (found.league and runs(user, found.league))
    # People who turned off their accounts aren't shown.
    members = list(found.members.filter(left_at__isnull=True, player__is_active=True).select_related('player'))
    staff = list(found.staff.filter(user__is_active=True).select_related('user'))
    families = families_of([m.player for m in members]) if runs_it else {}
    # Everyone who can see the team sees its players' and coaches' profile pictures.
    people = [m.player_id for m in members] + [s.user_id for s in staff]
    photos = {p.user_id: p.url for p in ProfilePhoto.shown().filter(user__in=people)}
    you_manage = manages(user, found)
    # Coaches of their own teams take players off, and families take their own player off.
    removable = set() if found.league or found.archived_at else {m.player_id for m in members} if you_manage else set(family_and_self(user))
    roster = []
    for m in members:
        entry = {'id': m.id, 'player': public_json(m.player), 'photo': photos.get(m.player_id)}
        if runs_it:
            # How to reach each player: a youth's family, or an adult player themselves.
            people = families.get(m.player_id, []) if m.player.type == User.Type.YOUTH else [m.player]
            entry['contacts'] = [contact(u) for u in people]
        entry['canRemove'] = m.player_id in removable
        roster.append(entry)
    return where_it_plays(found) | {
        'announced': found.announced_at is not None or found.league is None,
        # Families can reach the team's coaches.
        'staff': [staff_json(s, contact=True) | {'photo': photos.get(s.user_id)} for s in staff],
        'roster': roster,
        'youRunIt': bool(runs_it),
        # Whether you can change its name, coaches, and players.
        'youManage': you_manage,
        # Whether anyone with the link sees its public page, and how much of its schedule that shows.
        'publicPage': found.public_page,
        'publicSchedule': found.public_schedule,
    } | chat_json(user, found) | independent_json(user, found, members)


@api_view(['PUT', 'DELETE'])
def team_photo(request, team_id):
    """PUT multipart {photo} sets the photo at the top of the team's page from an uploaded photo; DELETE removes
    it. Both return {photo}. For its league's admins, and its coaches and manager once it's announced."""
    found = Team.objects.select_related('league').filter(pk=team_id).first()
    if found is None or not can_see(request.user, found):
        return error('No such team.', status.HTTP_404_NOT_FOUND)
    if not (found.staff.filter(user=request.user).exists() or (found.league and runs(request.user, found.league))):
        return error("Only the team's coaches and manager, and its league's admins, can change its photo.", status.HTTP_403_FORBIDDEN)
    if refused := archived(found):
        return refused
    if request.method == 'PUT':
        try:
            fields = read_photo(request.FILES.get('photo'), GROUP_PHOTO_SIDE)
        except ValueError as e:
            return error(str(e))
        replace_photo(TeamPhoto, **fields, team=found)
    else:
        TeamPhoto.objects.filter(team=found).delete()
    return Response({'photo': photo_url(TeamPhoto.objects.filter(team=found).first())})


@api_view(['PUT'])
def team_public(request, team_id):
    """PUT {publicPage, publicSchedule}: whether anyone with the link sees the team's public page (its name, photo,
    where it plays, and its coaches, never its players), and how much of its schedule that shows: hidden, times (days
    and times), or places (with where, too). For a coach's own team, its coaches and team manager; for a league's
    team, the league's admins, and it's only public once announced. Returns the team's page."""
    found, refused = find_managed_team(request, team_id, settings=True)
    if refused or (refused := archived(found)):
        return refused
    data = request.data
    if not isinstance(data.get('publicPage'), bool):
        return error('publicPage must be true or false.')
    if data.get('publicSchedule') not in Team.PublicSchedule.values:
        return error('Choose how much of the schedule the public page shows.')
    found.public_page, found.public_schedule = data['publicPage'], data['publicSchedule']
    found.save(update_fields=['public_page', 'public_schedule'])
    return Response(team_json(request.user, found))


@api_view(['GET', 'POST'])
def my_teams(request):
    """GET: teams you, or your children, play on, and teams you help run, once announced.
    POST {name, sport}: a coach makes their own team, in one of the sports they coach, as its head coach."""
    if request.method == 'POST':
        from .independent import create_team

        return create_team(request)
    me = request.user
    children = Link.objects.filter(manager=me, deleted=False).values_list('member_id', flat=True)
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
            'archived': t.archived_at is not None,
            'player': public_json(playing[t.id]) if t.id in playing else None,
        }
        for t in found
    ])
