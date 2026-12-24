"""An organization's public page: what it is, its leagues, its upcoming events, and its teams outside any league.
Its admins change its settings and photo, who works for it, its locations, events, and teams, on the website.
Organizations themselves are made in the Django admin."""

from django.core.exceptions import ValidationError

from django.db import transaction
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from accounts.models import Notification, User, check_timezone, public_json
from accounts.photos import GROUP_PHOTO_SIDE, photo_url, read_photo, replace_photo
from leagues.models import LeaguePhoto
from scheduling.models import CoachEvent, CoachLocation
from scheduling.times import past, upcoming
from scheduling.views import (
    coach_event_json,
    event_repeat,
    location_color,
    organization_event_fields,
    parse_date,
    save_organization_event,
    set_address,
    text_field,
)
from teams.models import Team, TeamStaff
from teams.views import can_see, find_person
from tracker.sports import BASKETBALL, SPORTS

from .models import Organization, OrganizationPhoto, OrganizationStaff

# The most upcoming events its page lists.
PAGE_EVENTS = 20


def error(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({'error': message}, status=code)


def organization_json(organization, viewer):
    # Canceled ones are only on the calendars of the people who signed up.
    events = upcoming(CoachEvent.objects.filter(organization=organization, canceled_at__isnull=True).select_related('location'))
    runs = viewer.is_authenticated and organization.is_admin(viewer)
    # Its admins also see archived teams.
    teams = organization.teams.all() if runs else organization.teams.filter(archived_at__isnull=True)
    # Its admins also see who works for it, and how to reach them. isCoach: they have a coach account, so they can
    # coach its events and teams.
    staff = {
        'staff': [
            {
                'id': s.id, 'user': public_json(s.user), 'role': s.role, 'email': s.user.email, 'phone': s.user.phone,
                'isCoach': s.user.is_coach,
            }
            for s in organization.staff.select_related('user')
        ]
    } if runs else {}
    return {
        'id': organization.id,
        'slug': organization.slug,
        'name': organization.name,
        'description': organization.description,
        'timezone': organization.timezone,
        'photo': photo_url(OrganizationPhoto.objects.filter(organization=organization).first()),
        'youRun': runs,
        'leagues': [
            {
                'slug': league.slug,
                'name': league.name,
                'sport': league.sport,
                'photo': photo_url(LeaguePhoto.objects.filter(league=league).first()),
            }
            for league in organization.leagues.all()
        ],
        'events': [e.to_json() for e in events[:PAGE_EVENTS]],
        # Anyone sees their names. Only the team's own people open their pages.
        'teams': [
            {
                'id': team.id,
                'name': team.name,
                'sport': team.sport,
                'youCanOpen': viewer.is_authenticated and can_see(viewer, team),
                'archived': team.archived_at is not None,
            }
            for team in teams
        ],
    } | staff


def page(request, found):
    if found is None:
        return error('No organization has that link.', status.HTTP_404_NOT_FOUND)
    return Response(organization_json(found, request.user))


def find_run(request, organization_id, what='change it'):
    """(organization, None) if the user is one of its admins, or (None, an error response)."""
    found = Organization.objects.filter(pk=organization_id).first()
    if found is None:
        return None, error('No organization has that link.', status.HTTP_404_NOT_FOUND)
    if not (request.user.is_authenticated and found.is_admin(request.user)):
        return None, error(f"Only the organization's admins can {what}.", status.HTTP_403_FORBIDDEN)
    return found, None


@api_view(['GET', 'PUT'])
@permission_classes([AllowAny])
def organization(request, organization_id):
    """GET: the organization's public page, by its id: /orgs/<id> on the website. Anyone can see it; its admins also
    see its staff. PUT, for its admins, any of {name, slug, description, timezone}. timezone, like America/Chicago, is
    where it is: its events' time zone, unless one is somewhere else, and its new teams'. slug is the link name in /org/<slug>, by the
    same rules as usernames and unique across them, event links, leagues, and other organizations; the old one keeps
    going to the organization."""
    if request.method == 'GET':
        return page(request, Organization.objects.filter(pk=organization_id).first())
    found, refused = find_run(request, organization_id)
    if refused:
        return refused
    data = request.data
    try:
        if 'name' in data:
            found.name = text_field(data, 'name', 120, required=True)
        if 'slug' in data:
            had_one = bool(found.slug)
            found.slug = data['slug'] if isinstance(data['slug'], str) else ''
            try:
                found.clean()
            except ValidationError as e:
                raise ValueError(e.messages[0])
            # Links already shared use it, so once it has one, it keeps one.
            if had_one and not found.slug:
                raise ValueError('Give the organization a link name for its page.')
        if 'description' in data:
            found.description = text_field(data, 'description', 5000)
        if 'timezone' in data:
            found.timezone = check_timezone(data['timezone'])
    except ValueError as e:
        return error(str(e))
    found.save()
    return Response(organization_json(found, request.user))


@api_view(['PUT', 'DELETE'])
def organization_photo(request, organization_id):
    """PUT multipart {photo}, for its admins, sets the photo at the top of its page from an uploaded photo. DELETE
    removes it. Both return {photo}."""
    found, refused = find_run(request, organization_id, 'change its photo')
    if refused:
        return refused
    if request.method == 'PUT':
        try:
            fields = read_photo(request.FILES.get('photo'), GROUP_PHOTO_SIDE)
        except ValueError as e:
            return error(str(e))
        replace_photo(OrganizationPhoto, **fields, organization=found)
    else:
        OrganizationPhoto.objects.filter(organization=found).delete()
    return Response({'photo': photo_url(OrganizationPhoto.objects.filter(organization=found).first())})


@api_view(['POST'])
def organization_staff(request, organization_id):
    """POST {identifier, role}: one of its admins adds someone who works for it, by their email or username: an admin,
    who runs all of it, or a coach. Coaches must have coach accounts. They're told on their Notifications page.
    Returns the organization's page."""
    found, refused = find_run(request, organization_id, 'change who works for it')
    if refused:
        return refused
    role = request.data.get('role')
    if role not in OrganizationStaff.Role.values:
        return error('Choose admin or coach.')
    person = find_person(request.data.get('identifier'))
    if person is None or person.type == User.Type.YOUTH:
        return error('Nobody on EveryGameHQ has that email or username.')
    name = person.first_name or 'They'
    if role == OrganizationStaff.Role.COACH and not person.is_coach:
        return error(f"{name} doesn't have a coach account, so they can only be an admin.")
    if found.staff.filter(user=person).exists():
        return error(f'{name} already works for {found.name}. Change their role instead.')
    OrganizationStaff.objects.create(organization=found, user=person, role=role, added_by=request.user)
    Notification.objects.create(
        user=person, kind=Notification.Kind.ORGANIZATION_STAFF, organization=found, invited_by=request.user,
    )
    return Response(organization_json(found, request.user), status=status.HTTP_201_CREATED)


@api_view(['PUT', 'DELETE'])
def organization_staff_member(request, staff_id):
    """PUT {role}: one of the organization's admins changes someone's role. DELETE: they take someone off its staff,
    or anyone leaves it themselves. It always keeps at least one admin. Both return the organization's page."""
    found = OrganizationStaff.objects.select_related('organization', 'user').filter(pk=staff_id).first()
    if found is None:
        return error('No such person on its staff.', status.HTTP_404_NOT_FOUND)
    organization = found.organization
    leaving = request.method == 'DELETE' and found.user_id == request.user.id
    if not (leaving or organization.is_admin(request.user)):
        return error("Only the organization's admins can change who works for it.", status.HTTP_403_FORBIDDEN)
    name = found.user.first_name or 'They'
    with transaction.atomic():
        admins = list(organization.staff.select_for_update().filter(role=OrganizationStaff.Role.ADMIN))
        last_admin = found.role == OrganizationStaff.Role.ADMIN and len(admins) == 1
        if request.method == 'DELETE':
            if last_admin:
                return error(f'{organization.name} needs an admin. Add another admin first.')
            found.delete()
        else:
            role = request.data.get('role')
            if role not in OrganizationStaff.Role.values:
                return error('Choose admin or coach.')
            if role == OrganizationStaff.Role.COACH and last_admin:
                return error(f'{organization.name} needs an admin. Add another admin first.')
            if role == OrganizationStaff.Role.COACH and not found.user.is_coach:
                return error(f"{name} doesn't have a coach account, so they can only be an admin.")
            found.role = role
            found.save(update_fields=['role'])
    return Response(organization_json(organization, request.user))


@api_view(['GET'])
@permission_classes([AllowAny])
def organization_by_slug(request, slug):
    """The same page by its link name, /org/<slug> on the website, or one it used before being renamed."""
    slug = slug.lower()
    found = Organization.objects.filter(slug=slug).first() or Organization.objects.filter(old_links__slug=slug).first()
    return page(request, found)


@api_view(['GET', 'POST'])
def organization_locations(request, organization_id):
    """GET, for its admins: its locations (?all=1 includes removed ones). POST {name, address, latitude, longitude,
    sport, color} adds one, where its events can be; latitude and longitude are only for an address picked from Google
    Maps' suggestions. color is like #2a78d6; without it, one its other locations aren't using is picked."""
    found, refused = find_run(request, organization_id, 'change its locations')
    if refused:
        return refused
    if request.method == 'POST':
        location = CoachLocation(organization=found)
        try:
            location.name = text_field(request.data, 'name', 100, required=True)
            set_address(location, request.data)
            location.sport = location_sport(request.data)
            location.color = location_color(request.data) or CoachLocation.next_color(organization=found)
        except ValueError as e:
            return error(str(e))
        location.save()
        return Response(location.to_json(), status=status.HTTP_201_CREATED)
    places = found.locations.order_by('name')
    if request.query_params.get('all') != '1':
        places = places.filter(archived=False)
    return Response([place.to_json() for place in places])


def location_sport(data, current=None):
    """A location's sport: any of the site's sports, kept when it isn't sent. Raises ValueError."""
    sport = data.get('sport') or current or BASKETBALL
    if sport not in SPORTS:
        raise ValueError('Choose a sport.')
    return sport


@api_view(['PUT', 'DELETE'])
def organization_location(request, location_id):
    """PUT {name, address, latitude, longitude, sport, color}, for the organization's admins, changes one of its locations; sport and color
    are kept when they aren't sent. DELETE removes it: events there keep it."""
    found = CoachLocation.objects.filter(pk=location_id, organization__isnull=False, archived=False).select_related('organization').first()
    if found is None or not found.organization.is_admin(request.user):
        return error('No such location.', status.HTTP_404_NOT_FOUND)
    if request.method == 'DELETE':
        found.archived = True
        found.save()
        return Response(status=status.HTTP_204_NO_CONTENT)
    try:
        found.name = text_field(request.data, 'name', 100, required=True)
        set_address(found, request.data)
        found.sport = location_sport(request.data, found.sport)
        found.color = location_color(request.data, found.color)
    except ValueError as e:
        return error(str(e))
    found.save()
    return Response(found.to_json())


@api_view(['GET', 'POST'])
def organization_events(request, organization_id):
    """For its admins. GET ?when=past (before today, newest first) or ?when=canceled (newest first); by default, every
    one from today on. Each has who's signed up, like a coach's own events. POST {title, slug, description, date,
    start, end, timezone, locationId, coachId, otherCoachIds, capacity, reserved, minAge, maxAge} adds one: like a
    coach's own event, at one of its locations (or newLocation, a new place for it, added to them unless save is
    false), in its time zone unless timezone says otherwise. coachId is the coach
    running it and otherCoachIds the others working it, from its staff with coach accounts. It takes each of their
    time and is on their calendars, and they're told. repeat adds a series, as for a coach's own events. Change,
    cancel, and delete it with /api/events/<id>/."""
    found, refused = find_run(request, organization_id, 'see and add its events')
    if refused:
        return refused
    if request.method == 'POST':
        try:
            fields, others = organization_event_fields(found, request.data)
            repeat = event_repeat(request.data, fields)
        except ValueError as e:
            return error(str(e))
        event, refused = save_organization_event(request, found, fields, others, repeat=repeat)
        return refused or Response(coach_event_json(event, request.user), status=status.HTTP_201_CREATED)
    events = found.events.select_related('location', 'organization', 'coach', 'series')
    when = request.query_params.get('when')
    if when == 'past':
        events = past(events.order_by('-date', '-start'))
    elif when == 'canceled':
        events = events.filter(canceled_at__isnull=False).order_by('-date', '-start')
    else:
        start = parse_date(request.query_params.get('start'))
        # Left off, the ones still going and to come.
        events = events.filter(date__gte=start) if start else upcoming(events)
    return Response([coach_event_json(event, request.user) for event in events])


@api_view(['POST'])
def organization_teams(request, organization_id):
    """POST {name, sport, headCoachId}, for its admins: makes a team that plays for it, outside any league, with one of
    its coaches as head coach. The head coach runs it like their own team (and is told), and its admins can too.
    Returns the organization's page."""
    found, refused = find_run(request, organization_id, 'make its teams')
    if refused:
        return refused
    try:
        name = text_field(request.data, 'name', 60, required=True)
    except ValueError as e:
        return error(str(e))
    sport = request.data.get('sport') or BASKETBALL
    if sport not in SPORTS:
        return error('Choose a sport.')
    head = User.objects.filter(
        pk=request.data.get('headCoachId') if isinstance(request.data.get('headCoachId'), int) else 0,
        organization_staff__organization=found, is_coach=True, is_active=True,
    ).first()
    if head is None:
        return error("Choose the head coach from the organization's coaches.")
    if sport != BASKETBALL and not head.has_beta(User.BetaFeature.MULTISPORT):
        return error(f'Only coaches in the multi-sport beta can coach {SPORTS[sport]["name"].lower()} teams.')
    with transaction.atomic():
        team = Team.objects.create(name=name, sport=sport, timezone=found.timezone, organization=found, created_by=request.user)
        TeamStaff.objects.create(team=team, user=head, role=TeamStaff.Role.HEAD_COACH, added_by=request.user)
    if head != request.user:
        Notification.objects.create(user=head, kind=Notification.Kind.TEAM_COACHING, team=team)
    return Response(organization_json(found, request.user), status=status.HTTP_201_CREATED)
