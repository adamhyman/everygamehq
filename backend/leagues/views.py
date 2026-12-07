"""A league's public page, and what its admins change on the website: the league's settings, its seasons, and each
season's divisions. Leagues themselves are made in the Django admin."""

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from scheduling.views import parse_date, text_field

from .models import DIVISION_LIMITS, Division, League, Season


# The most players or teams a division can have.
MAX_SPOTS = 2000


def error(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({'error': message}, status=code)


def runs(user, league):
    return user.is_authenticated and league.admins.filter(pk=user.pk).exists()


def division_json(division):
    return {
        'id': division.id,
        'name': division.name,
        'low': division.low,
        'high': division.high,
        # Players when the league makes the teams, or teams when teams apply. Null for no limit.
        'spots': division.spots,
        'spotsLeft': division.spots_left,
        # What admins chose: true or false, or null to use the league's setting.
        'scoresSetting': division.show_scores,
        'standingsSetting': division.show_standings,
        # What's actually shown.
        'showScores': division.scores_shown,
        'showStandings': division.standings_shown,
    }


def season_json(season):
    today = timezone.localdate()
    opens, closes = season.registration_opens, season.registration_closes
    return {
        'id': season.id,
        'name': season.name,
        'startDate': season.start_date.isoformat(),
        'endDate': season.end_date.isoformat(),
        'registrationOpens': opens.isoformat() if opens else None,
        'registrationCloses': closes.isoformat() if closes else None,
        'ageCutoff': season.age_cutoff.isoformat() if season.age_cutoff else None,
        # Whether families can sign up today.
        'registrationOpen': (opens is None or opens <= today) and (closes is None or today <= closes),
        'divisions': [division_json(d) for d in season.divisions.all()],
    }


def league_json(league, viewer):
    seasons = league.seasons.prefetch_related('divisions__season__league')
    return {
        'slug': league.slug,
        'name': league.name,
        'description': league.description,
        'sport': league.sport,
        'teamMode': league.team_mode,
        'divisionMethod': league.division_method,
        'gender': league.gender,
        'showScores': league.show_scores,
        'showStandings': league.show_standings,
        'youRun': runs(viewer, league),
        'seasons': [season_json(s) for s in seasons],
    }


def find_league(slug):
    return League.objects.filter(slug=str(slug).lower()).first()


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
    PUT, for its admins, any of {name, description, teamMode, divisionMethod, gender, showScores, showStandings}.
    The division method can't change once there are divisions, since their ranges are in its terms. The sport is
    only changed in the Django admin."""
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
        if 'description' in data:
            found.description = text_field(data, 'description', 5000)
        if 'teamMode' in data:
            found.team_mode = choice(data, 'teamMode', League.TeamMode)
        if 'divisionMethod' in data:
            method = choice(data, 'divisionMethod', League.DivisionMethod)
            if method != found.division_method and Division.objects.filter(season__league=found).exists():
                raise ValueError(
                    f'Divisions are already set up by {found.get_division_method_display().lower()}. '
                    'Remove them first to divide players another way.'
                )
            found.division_method = method
        if 'gender' in data:
            found.gender = choice(data, 'gender', League.Gender)
        if 'showScores' in data:
            found.show_scores = true_or_false(data, 'showScores')
        if 'showStandings' in data:
            found.show_standings = true_or_false(data, 'showStandings')
    except ValueError as e:
        return error(str(e))
    found.save()
    return Response(league_json(found, request.user))


def apply_season(season, data):
    """Sets a season's fields from {name, startDate, endDate, registrationOpens, registrationCloses, ageCutoff}.
    Raises ValueError."""
    season.name = text_field(data, 'name', 60, required=True)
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
    season.age_cutoff = dates['ageCutoff']
    if season.league.division_method == League.DivisionMethod.AGE and season.age_cutoff is None:
        raise ValueError("Enter the date players' ages are counted on, since divisions go by age.")


@api_view(['POST'])
def seasons(request, slug):
    """POST {name, startDate, endDate, registrationOpens, registrationCloses, ageCutoff}: a league's admin adds a
    season. ageCutoff is needed when divisions go by age."""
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
    birth years, or grades (0 for kindergarten), by the league's division method; null leaves that end open. spots
    is how many players (or teams, when teams apply) can join, or null for no limit. showScores and showStandings
    are true or false, or null to use the league's setting. Raises ValueError."""
    league = division.season.league
    division.name = text_field(data, 'name', 60, required=True)
    least, most = DIVISION_LIMITS[league.division_method]
    what = {'age': 'Ages', 'birth_year': 'Birth years', 'grade': 'Grades'}[league.division_method]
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
    if league.division_method == League.DivisionMethod.AGE and division.season.age_cutoff is None:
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
        found.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
    try:
        apply_division(found, request.data)
        save_division(found)
    except ValueError as e:
        return error(str(e))
    return Response(division_json(found))
