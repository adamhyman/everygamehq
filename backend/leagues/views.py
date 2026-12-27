"""A league's public page, and what its admins change on the website: the league's settings, its seasons, and each
season's divisions. Leagues themselves are made in the Django admin."""

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from accounts.models import Link, Notification, User, check_timezone, public_json
from accounts.photos import GROUP_PHOTO_SIDE, photo_url, read_photo, replace_photo
from accounts.profiles import parse_id
from scheduling.views import age_on, parse_date, parse_price, text_field

from .models import DIVISION_LIMITS, Division, League, LeaguePhoto, Registration, Season


# The most players or teams a division can have.
MAX_SPOTS = 2000


def error(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({'error': message}, status=code)


def runs(user, league):
    return user.is_authenticated and league.runners().filter(pk=user.pk).exists()


def team_summary(team, players):
    """A team as a league's page lists it: its name and coaches, and with players, its roster."""
    staff = team.staff.exclude(role='manager').select_related('user')
    data = {'id': team.id, 'name': team.name, 'coaches': [public_json(s.user) for s in staff]}
    if players:
        data['players'] = [public_json(m.player) for m in team.members.filter(left_at__isnull=True).select_related('player')]
    return data


def division_json(division, see=League.MembersSee.DIVISIONS):
    """see is how much of its teams the viewer sees (see League.members_see)."""
    teams = [] if see == League.MembersSee.DIVISIONS else [
        team_summary(t, see == League.MembersSee.ROSTERS) for t in division.playing_teams()
    ]
    return {
        'id': division.id,
        'name': division.name,
        'low': division.low,
        'high': division.high,
        # Players when the league makes the teams, or teams when teams apply. Null for no limit.
        'spots': division.spots,
        'spotsLeft': division.spots_left,
        # How many are waiting for a spot. Only the count is public.
        'waitlisted': division.waitlisted,
        # The teams playing in it, once announced or approved, if the viewer sees them.
        'teams': teams,
        # What admins chose: true or false, or null to use the league's setting.
        'scoresSetting': division.show_scores,
        'standingsSetting': division.show_standings,
        # What's actually shown.
        'showScores': division.scores_shown,
        'showStandings': division.standings_shown,
    }


def season_json(season, see=League.MembersSee.DIVISIONS):
    opens, closes = season.registration_opens, season.registration_closes
    return {
        'id': season.id,
        'name': season.name,
        'startDate': season.start_date.isoformat(),
        'endDate': season.end_date.isoformat(),
        'registrationOpens': opens.isoformat() if opens else None,
        # Minutes after midnight on that date, in timezone (the season's own), or null for the start of it.
        'registrationOpensAt': season.registration_opens_at,
        'timezone': season.zone(),
        'registrationCloses': closes.isoformat() if closes else None,
        'divisionMethod': season.division_method,
        'ageCutoff': season.age_cutoff.isoformat() if season.age_cutoff else None,
        # In cents, for each player, or null for none shown.
        'registrationFee': season.registration_fee,
        'showFree': season.show_free,
        # Whether families can sign up today.
        'registrationOpen': season.registration_open,
        'divisions': [division_json(d, see) for d in season.divisions.all()],
    }


def in_league(user, league):
    """Whether someone is in the league: they or their child signed up for it, or they play on, coach, or are family
    to a player on one of its teams."""
    from teams.models import Team
    from teams.views import family_and_self

    if not user.is_authenticated:
        return False
    mine = family_and_self(user)
    if Registration.objects.filter(season__league=league, player__in=mine).exclude(status=Registration.Status.WITHDRAWN).exists():
        return True
    teams = Team.objects.filter(
        Q(league=league, announced_at__isnull=False)
        | Q(applications__division__season__league=league, applications__status='approved')
    )
    return teams.filter(Q(staff__user=user) | Q(members__player__in=mine, members__left_at__isnull=True)).exists()


def what_they_see(user, league):
    """How much of the league's teams someone sees: everything for its admins, its setting for people in it, and only
    its divisions for everyone else."""
    if runs(user, league):
        return League.MembersSee.ROSTERS
    return league.members_see if in_league(user, league) else League.MembersSee.DIVISIONS


def league_json(league, viewer):
    seasons = league.seasons.prefetch_related('divisions__season__league')
    see = what_they_see(viewer, league)
    mine = {}
    if viewer.is_authenticated:
        people = registerable(viewer)
        mine = {
            'youCanRegister': [
                {
                    'id': p.id,
                    'name': p.full_name or 'No name',
                    'type': p.type,
                    'birthDate': p.birth_date.isoformat() if p.birth_date else None,
                    'isYou': p == viewer,
                }
                for p in people
            ],
            'yourRegistrations': [
                registration_json(r)
                for r in Registration.objects.filter(season__league=league, player__in=people)
                .exclude(status=Registration.Status.WITHDRAWN)
                .select_related('player', 'division', 'season')
            ],
        }
    return {
        'slug': league.slug,
        'name': league.name,
        'description': league.description,
        'photo': photo_url(LeaguePhoto.objects.filter(league=league).first()),
        'sport': league.sport,
        'teamMode': league.team_mode,
        'gender': league.gender,
        'showScores': league.show_scores,
        'showStandings': league.show_standings,
        'membersSee': league.members_see,
        # How much of its teams you see: divisions, teams (and coaches), or rosters.
        'youSee': see,
        'youRun': runs(viewer, league),
        'organization': {'id': league.organization_id, 'slug': league.organization.slug, 'name': league.organization.name},
        # Its organization's: where a league's first season starts out.
        'timezone': league.organization.timezone,
        'seasons': [season_json(s, see) for s in seasons],
    } | mine


def find_league(slug):
    """The league with this link name, or the one that used it before being renamed."""
    slug = str(slug).lower()
    return League.objects.filter(slug=slug).first() or League.objects.filter(old_links__slug=slug).first()


def choice(data, field, choices):
    value = data.get(field)
    if value not in choices.values:
        raise ValueError(f'Choose a {field} from the list.')
    return value


def true_or_false(data, field):
    value = data.get(field)
    if not isinstance(value, bool):
        raise ValueError(f'{field} must be true or false.')
    return value


@api_view(['GET', 'PUT'])
@permission_classes([AllowAny])
def league(request, slug):
    """GET: the league's public page, with its seasons and their divisions. Anyone can see it.
    PUT, for its admins, any of {name, slug, description, teamMode, gender, showScores, showStandings,
    membersSee}. membersSee is what people in the league see of its teams: divisions (none),
    teams (their names and coaches), or rosters (and their players). slug is the link name in /league/<slug>, by the same rules as usernames and unique across them,
    event links, and other leagues; the old one keeps going to the league. The division method can't change once
    there are divisions, since their ranges are in its terms. The sport is only changed in the Django admin."""
    found = find_league(slug)
    if found is None:
        return error('No league has that link.', status.HTTP_404_NOT_FOUND)
    if request.method == 'GET':
        return Response(league_json(found, request.user))
    if not runs(request.user, found):
        return error("Only the league's admins can change it.", status.HTTP_403_FORBIDDEN)
    data = request.data
    try:
        if 'name' in data:
            found.name = text_field(data, 'name', 120, required=True)
        if 'slug' in data:
            found.slug = data['slug'] if isinstance(data['slug'], str) else ''
            try:
                found.clean()
            except ValidationError as e:
                raise ValueError(e.messages[0])
        if 'description' in data:
            found.description = text_field(data, 'description', 5000)
        if 'teamMode' in data:
            found.team_mode = choice(data, 'teamMode', League.TeamMode)
        if 'gender' in data:
            found.gender = choice(data, 'gender', League.Gender)
        if 'showScores' in data:
            found.show_scores = true_or_false(data, 'showScores')
        if 'showStandings' in data:
            found.show_standings = true_or_false(data, 'showStandings')
        if 'membersSee' in data:
            found.members_see = choice(data, 'membersSee', League.MembersSee)
    except ValueError as e:
        return error(str(e))
    found.save()
    return Response(league_json(found, request.user))


@api_view(['PUT', 'DELETE'])
def league_photo(request, slug):
    """PUT multipart {photo}, for the league's admins, sets the photo at the top of its page from an uploaded photo.
    DELETE removes it. Both return {photo}."""
    found = find_league(slug)
    if found is None:
        return error('No league has that link.', status.HTTP_404_NOT_FOUND)
    if not runs(request.user, found):
        return error("Only the league's admins can change its photo.", status.HTTP_403_FORBIDDEN)
    if request.method == 'PUT':
        try:
            fields = read_photo(request.FILES.get('photo'), GROUP_PHOTO_SIDE)
        except ValueError as e:
            return error(str(e))
        replace_photo(LeaguePhoto, **fields, league=found)
    else:
        LeaguePhoto.objects.filter(league=found).delete()
    return Response({'photo': photo_url(LeaguePhoto.objects.filter(league=found).first())})


def apply_season(season, data):
    """Sets a season's fields from {name, startDate, endDate, timezone, registrationOpens, registrationOpensAt,
    registrationCloses, divisionMethod, ageCutoff, registrationFee, showFree}. timezone, like America/Los_Angeles, is
    what its sign-up dates and time are in; left off, a new season takes the league's latest season's, or for its first, the organization's.
    registrationOpensAt is the time sign-ups open on registrationOpens, in minutes after midnight, or null for the start
    of the day. registrationFee is in cents, or null for none shown; with 0, showFree says "Free" rather than
    nothing. divisionMethod is age, birth_year, or grade: how players are put in its divisions. It's fixed once the
    season has divisions, since their ranges are in its terms. Left off, a new season divides players like the
    league's latest one. Raises ValueError."""
    season.name = text_field(data, 'name', 60, required=True)
    if data.get('timezone'):
        season.timezone = check_timezone(data['timezone'])
    elif season.pk is None:
        latest = season.league.seasons.order_by('-start_date', '-id').first()
        season.timezone = latest.timezone if latest else season.league.organization.timezone
    season.start_date, season.end_date = parse_date(data.get('startDate')), parse_date(data.get('endDate'))
    if season.start_date is None or season.end_date is None:
        raise ValueError('Enter the dates the season starts and ends.')
    if season.end_date < season.start_date:
        raise ValueError("The season can't end before it starts.")
    dates = {}
    for field in ('registrationOpens', 'registrationCloses', 'ageCutoff'):
        value = data.get(field)
        dates[field] = parse_date(value) if value else None
        if value and dates[field] is None:
            raise ValueError('Enter dates like 2027-01-15.')
    season.registration_opens, season.registration_closes = dates['registrationOpens'], dates['registrationCloses']
    if season.registration_opens and season.registration_closes and season.registration_closes < season.registration_opens:
        raise ValueError("Sign-ups can't close before they open.")
    opens_at = data.get('registrationOpensAt')
    if opens_at is not None:
        if isinstance(opens_at, bool) or not isinstance(opens_at, int) or not 0 <= opens_at < 24 * 60:
            raise ValueError('Enter the time sign-ups open, like 9:00 AM.')
        if season.registration_opens is None:
            raise ValueError('Enter the date sign-ups open, to open them at a time.')
    season.registration_opens_at = opens_at
    season.age_cutoff = dates['ageCutoff']
    season.registration_fee, season.show_free = parse_price(data, 'registrationFee', 'The registration fee')
    if 'divisionMethod' in data:
        method = choice(data, 'divisionMethod', League.DivisionMethod)
        if season.pk and method != season.division_method and season.divisions.exists():
            raise ValueError(
                f'Divisions are already set up by {season.get_division_method_display().lower()}. '
                'Remove them first to divide players another way.'
            )
        season.division_method = method
    elif season.pk is None:
        latest = season.league.seasons.order_by('-start_date', '-id').first()
        season.division_method = latest.division_method if latest else League.DivisionMethod.AGE
    if season.division_method == League.DivisionMethod.AGE and season.age_cutoff is None:
        raise ValueError("Enter the date players' ages are counted on, since divisions go by age.")


@api_view(['POST'])
def seasons(request, slug):
    """POST {name, startDate, endDate, timezone, registrationOpens, registrationOpensAt, registrationCloses,
    divisionMethod, ageCutoff}: a league's admin adds a season (see apply_season). ageCutoff is needed when divisions go by age."""
    found = find_league(slug)
    if found is None:
        return error('No league has that link.', status.HTTP_404_NOT_FOUND)
    if not runs(request.user, found):
        return error("Only the league's admins can change it.", status.HTTP_403_FORBIDDEN)
    season = Season(league=found)
    try:
        apply_season(season, request.data)
    except ValueError as e:
        return error(str(e))
    season.save()
    return Response(season_json(season), status=status.HTTP_201_CREATED)


def find_season(request, season_id):
    """(season, None) if the user runs its league, or (None, an error response)."""
    found = Season.objects.select_related('league').filter(pk=season_id).first()
    if found is None:
        return None, error('No such season.', status.HTTP_404_NOT_FOUND)
    if not runs(request.user, found.league):
        return None, error("Only the league's admins can change it.", status.HTTP_403_FORBIDDEN)
    return found, None


@api_view(['PUT', 'DELETE'])
def season(request, season_id):
    """PUT the same fields as adding one. DELETE removes the season and its divisions."""
    found, refused = find_season(request, season_id)
    if refused:
        return refused
    if request.method == 'DELETE':
        if found.registrations.exclude(status=Registration.Status.WITHDRAWN).exists():
            return error('Players are signed up for this season, so it can\'t be removed.')
        if Division.objects.filter(season=found, applications__status__in=['pending', 'approved']).exists():
            return error('Teams have applied to this season, so it can\'t be removed.')
        if found.divisions.filter(teams__members__isnull=False).exists():
            return error('Players have been on teams in this season, so it stays as part of their history.')
        found.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
    try:
        apply_season(found, request.data)
    except ValueError as e:
        return error(str(e))
    found.save()
    return Response(season_json(found))


def apply_division(division, data):
    """Sets a division's fields from {name, low, high, spots, showScores, showStandings}. low and high are ages,
    birth years, or grades (0 for kindergarten), by the season's division method; null leaves that end open. spots
    is how many players (or teams, when teams apply) can join, or null for no limit. showScores and showStandings
    are true or false, or null to use the league's setting. Raises ValueError."""
    method = division.season.division_method
    division.name = text_field(data, 'name', 60, required=True)
    least, most = DIVISION_LIMITS[method]
    what = {'age': 'Ages', 'birth_year': 'Birth years', 'grade': 'Grades'}[method]
    for field in ('low', 'high'):
        value = data.get(field)
        if value is not None and (isinstance(value, bool) or not isinstance(value, int) or not least <= value <= most):
            raise ValueError(f'{what} go from {least} to {most}.')
        setattr(division, field, value)
    if division.low is not None and division.high is not None and division.high < division.low:
        raise ValueError('The first of the range has to be the lower one.')
    spots = data.get('spots')
    if spots is not None and (isinstance(spots, bool) or not isinstance(spots, int) or not 1 <= spots <= MAX_SPOTS):
        raise ValueError(f'Spots go from 1 to {MAX_SPOTS}, or leave it blank for no limit.')
    division.spots = spots
    for field, key in (('show_scores', 'showScores'), ('show_standings', 'showStandings')):
        value = data.get(key)
        if value is not None and not isinstance(value, bool):
            raise ValueError(f'{key} must be true, false, or null.')
        setattr(division, field, value)
    if method == League.DivisionMethod.AGE and division.season.age_cutoff is None:
        raise ValueError("Set the season's age cutoff date first, since divisions go by age.")


def save_division(division):
    """Saves it, or raises ValueError if the season already has a division by that name."""
    try:
        with transaction.atomic():
            division.save()
    except IntegrityError:
        raise ValueError(f'This season already has a division named {division.name}.')


@api_view(['POST'])
def divisions(request, season_id):
    """POST {name, low, high, spots, showScores, showStandings}: a league's admin adds a division to a season."""
    found, refused = find_season(request, season_id)
    if refused:
        return refused
    division = Division(season=found)
    try:
        apply_division(division, request.data)
        save_division(division)
    except ValueError as e:
        return error(str(e))
    return Response(division_json(division), status=status.HTTP_201_CREATED)


@api_view(['PUT', 'DELETE'])
def division(request, division_id):
    """PUT the same fields as adding one. DELETE removes it."""
    found = Division.objects.select_related('season__league').filter(pk=division_id).first()
    if found is None:
        return error('No such division.', status.HTTP_404_NOT_FOUND)
    if not runs(request.user, found.season.league):
        return error("Only the league's admins can change it.", status.HTTP_403_FORBIDDEN)
    if request.method == 'DELETE':
        if found.registrations.exclude(status=Registration.Status.WITHDRAWN).exists():
            return error('Players are signed up for this division. Move them to another one before removing it.')
        if found.applications.filter(status__in=['pending', 'approved']).exists():
            return error('Teams have applied to this division. Answer or remove them before removing it.')
        if found.teams.filter(members__isnull=False).exists():
            return error('Players have been on teams in this division, so it stays as part of their history.')
        found.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
    try:
        apply_division(found, request.data)
        save_division(found)
    except ValueError as e:
        return error(str(e))
    return Response(division_json(found))


# Registrations


def registerable(user):
    """Who this user can sign up: themselves, if they're an adult player, and the players they're family to. Coaches
    can't sign up the players they coach; that's for their families."""
    children = User.objects.filter(
        manager_links__manager=user, manager_links__role=Link.Role.PARENT, manager_links__deleted=False, is_active=True,
    ).order_by('first_name', 'last_name')
    me = [user] if user.type == User.Type.ADULT and user.is_player else []
    return [*me, *children]


def family_of(player):
    """Who hears about a player's registration: a youth's family, or an adult player themselves."""
    if player.type != User.Type.YOUTH:
        return [player]
    return list(User.objects.filter(
        member_links__member=player, member_links__role=Link.Role.PARENT, member_links__deleted=False,
    ).distinct())


def notify_family(registration, kind):
    Notification.objects.bulk_create([
        Notification(user=u, kind=kind, registration=registration) for u in family_of(registration.player)
    ])


def registration_json(registration, for_admins=False):
    """A registration as the family sees it, or with what only admins see: the details the player was placed by,
    the notes, and who signed them up and how to reach them."""
    data = {
        'id': registration.id,
        'seasonId': registration.season_id,
        'divisionId': registration.division_id,
        'player': public_json(registration.player),
        'status': registration.status,
        'waitlistPosition': registration.waitlist_position,
        'createdAt': round(registration.created_at.timestamp() * 1000),
        # The league's admins marked the registration fee paid.
        'paid': registration.paid_at is not None,
    }
    if for_admins:
        by = registration.registered_by
        data |= {
            'birthDate': registration.birth_date.isoformat() if registration.birth_date else None,
            'grade': registration.grade,
            'gender': registration.gender or None,
            'notes': registration.notes,
            'registeredBy': {'name': by.full_name or 'No name', 'email': by.email, 'phone': by.phone},
        }
    return data


def placement_value(season, birth_date, grade):
    """The player's age on the cutoff date, birth year, or grade: what the season's divisions are set by."""
    if season.division_method == League.DivisionMethod.AGE:
        return age_on(birth_date, season.age_cutoff)
    if season.division_method == League.DivisionMethod.BIRTH_YEAR:
        return birth_date.year
    return grade


@api_view(['GET', 'POST'])
def registrations(request, season_id):
    """GET, for the league's admins: everyone signed up for the season and on its waitlists, with notes and who
    signed them up. POST {playerId, divisionId, birthDate, grade, gender, notes}: sign up yourself (an adult player)
    or a player you're family to. birthDate is for an adult without one on their account when divisions go by age or
    birth year; grade (0 for kindergarten) when they go by grade; gender (male or female) when the league isn't
    coed. A full division puts them on its waitlist."""
    found = Season.objects.select_related('league').filter(pk=season_id).first()
    if found is None:
        return error('No such season.', status.HTTP_404_NOT_FOUND)
    league = found.league
    if request.method == 'GET':
        if not runs(request.user, league):
            return error("Only the league's admins can see who signed up.", status.HTTP_403_FORBIDDEN)
        signed_up = found.registrations.exclude(status=Registration.Status.WITHDRAWN).select_related(
            'player', 'registered_by', 'division'
        )
        return Response([registration_json(r, for_admins=True) for r in signed_up])

    data = request.data
    player = next((p for p in registerable(request.user) if p.id == data.get('playerId')), None)
    if player is None:
        return error('You can sign up yourself, if you play, or your children.', status.HTTP_403_FORBIDDEN)
    name = player.first_name or 'They'
    today = timezone.localdate()
    if not found.registration_open:
        return error(f'Sign-ups for {found.name} are closed.')

    registration = Registration(season=found, player=player, registered_by=request.user)
    if league.gender != League.Gender.COED:
        registration.gender = data.get('gender')
        if registration.gender not in Registration.Gender.values:
            return error(f'Say whether {name} is a boy or a girl.')
        if registration.gender != league.gender:
            return error(f'{league.name} is for {league.get_gender_display().lower()}.')
    method = found.division_method
    if method in (League.DivisionMethod.AGE, League.DivisionMethod.BIRTH_YEAR):
        registration.birth_date = player.birth_date
        if registration.birth_date is None and player.type == User.Type.YOUTH:
            return error(f"Add {name}'s date of birth on your Account page first.")
        if registration.birth_date is None:
            registration.birth_date = parse_date(data.get('birthDate'))
            if registration.birth_date is None or registration.birth_date > today:
                return error('Enter your date of birth.')
    else:
        grade = data.get('grade')
        if isinstance(grade, bool) or not isinstance(grade, int) or not 0 <= grade <= 12:
            return error(f'Enter the grade {name} is in.')
        registration.grade = grade
    try:
        registration.notes = text_field(data, 'notes', 2000)
    except ValueError as e:
        return error(str(e))

    with transaction.atomic():
        # Locked, so two families can't both take the last spot.
        division = Division.objects.select_for_update().filter(pk=parse_id(data.get('divisionId')), season=found).first()
        if division is None:
            return error('Choose a division.')
        value = placement_value(found, registration.birth_date, registration.grade)
        if not division.fits(value):
            reason = {
                'age': f'{name} will be {value} on the cutoff date',
                'birth_year': f'{name} was born in {value}',
                'grade': f'{name} is in grade {"K" if value == 0 else value}',
            }[method]
            return error(f"{reason}, which doesn't fit {division.name}.")
        if Registration.objects.filter(season=found, player=player).exclude(status=Registration.Status.WITHDRAWN).exists():
            return error(f'{name} is already signed up for {found.name}.')
        registration.division = division
        full = division.spots_left is not None and division.spots_left <= 0
        registration.status = Registration.Status.WAITLISTED if full else Registration.Status.REGISTERED
        registration.save()
    kind = Notification.Kind.LEAGUE_WAITLISTED if full else Notification.Kind.LEAGUE_REGISTERED
    notify_family(registration, kind)
    return Response(registration_json(registration), status=status.HTTP_201_CREATED)


@api_view(['PUT', 'DELETE'])
def registration(request, registration_id):
    """PUT, for the league's admins: {divisionId} moves the player to another division of the season,
    {status: "registered"} lets them in from the waitlist, and {paid} marks the registration fee paid or not. Admins
    decide, even past a division's spots. The family is told when they're moved or let in. DELETE withdraws it: the family can, and so can the league's admins, who tell the family."""
    found = Registration.objects.select_related('season__league', 'division', 'player').filter(
        pk=registration_id
    ).exclude(status=Registration.Status.WITHDRAWN).first()
    is_admin = found is not None and runs(request.user, found.season.league)
    is_family = found is not None and found.player in registerable(request.user)
    if found is None or not (is_admin or is_family):
        return error('No such registration.', status.HTTP_404_NOT_FOUND)

    from teams.views import leave_team

    if request.method == 'DELETE':
        found.status = Registration.Status.WITHDRAWN
        found.withdrawn_at = timezone.now()
        found.save()
        leave_team(found)
        if not is_family:
            notify_family(found, Notification.Kind.LEAGUE_WITHDRAWN)
        return Response(status=status.HTTP_204_NO_CONTENT)

    if not is_admin:
        return error("Only the league's admins can change a registration.", status.HTTP_403_FORBIDDEN)
    data = request.data
    moved = let_in = False
    if 'divisionId' in data:
        division = Division.objects.filter(pk=parse_id(data['divisionId']), season=found.season).first()
        if division is None:
            return error('Choose a division in this season.')
        moved = division != found.division
        found.division = division
        if moved:
            # Their teams were in the old division.
            leave_team(found)
    if 'status' in data:
        if data['status'] != Registration.Status.REGISTERED:
            return error('A registration can only be let in from the waitlist.')
        let_in = found.status == Registration.Status.WAITLISTED
        found.status = Registration.Status.REGISTERED
    if 'paid' in data:
        if not isinstance(data['paid'], bool):
            return error('Say whether they have paid.')
        if data['paid'] != (found.paid_at is not None):
            found.paid_at = timezone.now() if data['paid'] else None
    found.save()
    if let_in:
        notify_family(found, Notification.Kind.LEAGUE_LET_IN)
    elif moved:
        notify_family(found, Notification.Kind.LEAGUE_MOVED)
    return Response(registration_json(found, for_admins=True))
