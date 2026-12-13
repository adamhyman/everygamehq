"""Coaches' schedules: locations, weekly hours, holidays off, changes for single dates, and events, both coaches' own
and organizations'."""

import re
from datetime import date, timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from accounts.approvals import ask_about_event, end_event_asks
from accounts.models import EventAsk, Notification, User, check_timezone, link_name_taken, normalize_link_name
from accounts.profiles import parse_id

from . import directions
from .coach_schedule import (
    check_times,
    calendar,
    is_int,
    normalize_days_off,
    normalize_ranges,
    normalize_weekly,
    schedule_for,
    travel_warning,
    without_location,
)
from .family import (
    family,
    family_signups,
    family_team_event_json,
    family_team_event_list,
    sign_up_people,
    signed_up_json,
    told_about,
)
from .holidays import HOLIDAYS, PART_OF, holiday_dates
from .models import CanceledSignup, CoachEvent, CoachLocation, DateChange, EventSignup, coaching_timezone
from .travel import normalize_travel

MAX_CALENDAR_DAYS = 93
MAX_SCHEDULE_DAYS = 400


def error(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({'error': message}, status=code)


def coaches_only(view):
    def wrapped(request, *args, **kwargs):
        if not request.user.is_coach:
            return error('Only coaches have a coaching schedule.', status.HTTP_403_FORBIDDEN)
        return view(request, *args, **kwargs)

    return wrapped


def parse_date(value):
    try:
        return date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def location_ids(coach):
    """The coach's locations that their hours and events can use."""
    return frozenset(CoachLocation.objects.filter(coach=coach, archived=False).values_list('id', flat=True))


def schedule_json(schedule):
    return {'timezone': schedule.timezone, 'weekly': schedule.weekly, 'daysOff': schedule.days_off, 'travel': schedule.travel}


@api_view(['GET', 'PUT'])
@coaches_only
def coach_schedule(request):
    """GET the coach's weekly hours, holidays off, time zone, and travel times. PUT any of weekly, daysOff, timezone,
    travel."""
    schedule = schedule_for(request.user)
    if request.method == 'PUT':
        data = request.data
        try:
            if 'weekly' in data:
                schedule.weekly = normalize_weekly(data['weekly'], location_ids(request.user))
            if 'daysOff' in data:
                schedule.days_off = normalize_days_off(data['daysOff'])
            if 'timezone' in data:
                schedule.timezone = check_timezone(data['timezone'])
            if 'travel' in data:
                schedule.travel = normalize_travel(data['travel'], location_ids(request.user))
        except ValueError as e:
            return error(str(e))
        schedule.save()
    return Response(schedule_json(schedule))


@api_view(['GET'])
@coaches_only
def coach_schedule_calendar(request):
    """?start=YYYY-MM-DD&days=N: when the coach is available on each date."""
    start = parse_date(request.query_params.get('start'))
    try:
        days = int(request.query_params.get('days', 42))
    except ValueError:
        days = 0
    if start is None or not 1 <= days <= MAX_CALENDAR_DAYS:
        return error(f'Send start=YYYY-MM-DD and days from 1 to {MAX_CALENDAR_DAYS}.')
    return Response({'timezone': schedule_for(request.user).timezone, 'days': calendar(request.user, start, days)})


@api_view(['PUT', 'DELETE'])
@coaches_only
def coach_schedule_date(request, day):
    """PUT {ranges} sets the coach's hours on this date ([] for unavailable). DELETE goes back to the usual hours."""
    day = parse_date(day)
    if day is None:
        return error('Use a date like 2026-12-24.')
    if request.method == 'DELETE':
        DateChange.objects.filter(coach=request.user, date=day).delete()
    else:
        try:
            ranges = normalize_ranges(request.data.get('ranges'), location_ids(request.user))
        except ValueError as e:
            return error(str(e))
        DateChange.objects.update_or_create(coach=request.user, date=day, defaults={'ranges': ranges})
    return Response(calendar(request.user, day, 1)[0])


@api_view(['GET'])
def holidays(request):
    """?year=YYYY: the holidays a coach can take off, with their dates that year. partOf names the festival
    an option goes with, like Chol HaMoed with Passover."""
    try:
        year = int(request.query_params.get('year', date.today().year))
    except ValueError:
        year = 0
    if not 1900 <= year <= 2200:
        return error('Send a year from 1900 to 2200.')
    return Response([
        {
            'key': key,
            'name': name,
            'group': group,
            'dates': [d.isoformat() for d in holiday_dates(key, year)],
            'partOf': PART_OF.get(key),
        }
        for key, (name, group, _) in HOLIDAYS.items()
    ])


def text_field(data, field, max_length, required=False):
    value = data.get(field)
    if value is None:
        value = ''
    if not isinstance(value, str):
        raise ValueError(f'{field} must be text.')
    value = value.strip()
    if required and not value:
        raise ValueError(f'Enter a {field}.')
    if len(value) > max_length:
        raise ValueError(f'Keep the {field} under {max_length} characters.')
    return value


def set_address(location, data):
    """Sets a location's address from the API's address, with where it is on the map when latitude and longitude are
    sent (an address picked from Google Maps' suggestions). A different address without them clears the map point, so
    it never belongs to another address. Raises ValueError."""
    address = text_field(data, 'address', 200)
    latitude, longitude = data.get('latitude'), data.get('longitude')
    if latitude is not None or longitude is not None:
        numbers = all(isinstance(n, (int, float)) and not isinstance(n, bool) for n in (latitude, longitude))
        if not numbers or not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise ValueError('latitude and longitude must be numbers on the map.')
        location.latitude, location.longitude = float(latitude), float(longitude)
    elif address != location.address:
        location.latitude = location.longitude = None
    location.address = address


def location_sport(data, coach, current=None):
    """The sport a location is for: one of the coach's sports (see User.active_sports). Without the multi-sport beta
    that's always basketball. Unchanged when it isn't sent. Raises ValueError."""
    sport = data.get('sport') or current or coach.active_sports()[0]
    if sport != current and sport not in coach.active_sports():
        raise ValueError('Choose one of the sports you coach.')
    return sport


def location_color(data, current=None):
    """A location's color, like #2a78d6. Unchanged (or None, to be picked) when it isn't sent. Raises ValueError."""
    color = data.get('color')
    if not color:
        return current
    if not isinstance(color, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', color):
        raise ValueError('Choose a color.')
    return color.lower()


@api_view(['GET', 'POST'])
@coaches_only
def locations(request):
    """GET the coach's locations (?all=1 includes removed ones). POST {name, address, latitude, longitude, sport, color}
    adds one; latitude and longitude are only for an address picked from Google Maps' suggestions. sport is one of the
    coach's sports, and defaults to their first. color is like #2a78d6; without it, one they aren't using is picked."""
    if request.method == 'POST':
        location = CoachLocation(coach=request.user)
        try:
            location.name = text_field(request.data, 'name', 100, required=True)
            set_address(location, request.data)
            location.sport = location_sport(request.data, request.user)
            location.color = location_color(request.data) or CoachLocation.next_color(request.user)
        except ValueError as e:
            return error(str(e))
        location.save()
        return Response(location.to_json(), status=status.HTTP_201_CREATED)
    found = CoachLocation.objects.filter(coach=request.user).order_by('name')
    if request.query_params.get('all') != '1':
        found = found.filter(archived=False)
    return Response([location.to_json() for location in found])


@api_view(['GET'])
@coaches_only
def travel_suggestions(request):
    """{available, suggestions}: Google Maps' driving time between each pair of the coach's locations with addresses,
    as [[locationId, locationId, minutes]] like saved travel times, rounded up to 5 minutes. available is false when
    the server has no Google Maps key, and then there are none."""
    places = CoachLocation.objects.filter(coach=request.user, archived=False)
    return Response({'available': directions.available(), 'suggestions': directions.suggestions(places)})


@api_view(['PUT', 'DELETE'])
@coaches_only
def location(request, location_id):
    """PUT {name, address, latitude, longitude, sport, color} changes a location; sport and color are kept when they
    aren't sent. DELETE removes it: events there keep it, but hours there are taken off the coach's schedule."""
    found = CoachLocation.objects.filter(coach=request.user, pk=location_id, archived=False).first()
    if found is None:
        return error('No such location.', status.HTTP_404_NOT_FOUND)
    if request.method == 'PUT':
        try:
            found.name = text_field(request.data, 'name', 100, required=True)
            set_address(found, request.data)
            found.sport = location_sport(request.data, request.user, found.sport)
            found.color = location_color(request.data, found.color)
        except ValueError as e:
            return error(str(e))
        found.save()
        return Response(found.to_json())
    with transaction.atomic():
        found.archived = True
        found.save()
        schedule = schedule_for(request.user)
        if schedule.pk:
            weekly = {day: without_location(ranges, found.pk) for day, ranges in schedule.weekly.items()}
            schedule.weekly = {day: ranges for day, ranges in weekly.items() if ranges}
            schedule.travel = [t for t in schedule.travel if found.pk not in t[:2]]
            schedule.save()
        for change in DateChange.objects.filter(coach=request.user, date__gte=date.today()):
            change.ranges = without_location(change.ranges, found.pk)
            change.save()
    return Response(status=status.HTTP_204_NO_CONTENT)


def event_basics(data, event=None):
    """Model fields every event has, from the API's names: all but where it is and its time zone. event is the one
    being changed, if any. Raises ValueError. The link name (slug) is only changed when it's sent."""
    fields = {}
    if 'slug' in data:
        try:
            slug = normalize_link_name(data['slug'] if isinstance(data['slug'], str) else None, 'Link names')
        except ValidationError as e:
            raise ValueError(e.messages[0])
        if link_name_taken(slug, exclude=event):
            raise ValueError('That link name is taken. Try adding the year or your name.')
        fields['slug'] = slug
    title = text_field(data, 'title', 120, required=True)
    description = text_field(data, 'description', 2000)
    day = parse_date(data.get('date'))
    if day is None:
        raise ValueError('Enter a date like 2026-12-24.')
    start, end = data.get('start'), data.get('end')
    if not is_int(start) or not is_int(end):
        raise ValueError('Enter a start and end time.')
    check_times(start, end)
    capacity = optional_count(data, 'capacity', 'The number of people')
    reserved = optional_count(data, 'reserved', 'Reserved spots') or 0
    if capacity is not None and reserved > capacity:
        raise ValueError("Reserved spots can't be more than the number of people.")
    min_age = optional_count(data, 'minAge', 'The youngest age')
    max_age = optional_count(data, 'maxAge', 'The oldest age')
    if min_age is not None and max_age is not None and min_age > max_age:
        raise ValueError('The youngest age has to be at or below the oldest age.')
    return fields | {'title': title, 'description': description, 'date': day, 'start': start, 'end': end,
                     'capacity': capacity, 'reserved': reserved, 'min_age': min_age, 'max_age': max_age}


def event_fields(request, data, event=None):
    """Model fields for a coach's own event from the API's names. event is the one being changed, if any. Raises
    ValueError."""
    fields = event_basics(data, event)
    new_place = data.get('newLocation')
    if new_place is not None:
        # A place that isn't one of their locations yet. It's added to them when the event is saved.
        if not isinstance(new_place, dict):
            raise ValueError("Enter the place's name and address.")
        found = CoachLocation(coach=request.user, name=text_field(new_place, 'name', 100))
        set_address(found, new_place)
        if not found.name or not found.address:
            raise ValueError("Enter the place's name and address.")
        found.sport = location_sport(new_place, request.user)
        found.color = CoachLocation.next_color(request.user)
    else:
        location_id = data.get('locationId')
        found = CoachLocation.objects.filter(coach=request.user, pk=location_id if is_int(location_id) else 0, archived=False).first()
        if found is None:
            raise ValueError('Choose one of your locations, or add a place.')
    # Blank, or the coach's own time zone, means the event follows the coach's.
    zone = check_timezone(data['timezone']) if data.get('timezone') else ''
    if zone == coaching_timezone(request.user):
        zone = ''
    return fields | {'timezone': zone, 'location': found}


def organization_event_fields(organization, data, event=None):
    """Model fields for an organization's event, and the other coaches working it, from the API's names: the event's
    own, plus locationId (one of the organization's locations), coachId (the coach running it), and otherCoachIds.
    Coaches are from its staff, with coach accounts. Raises ValueError."""
    fields = event_basics(data, event)
    location_id = data.get('locationId')
    found = CoachLocation.objects.filter(
        organization=organization, pk=location_id if is_int(location_id) else 0, archived=False
    ).first()
    if found is None:
        raise ValueError("Choose one of the organization's locations.")
    # Blank, or the organization's own time zone, means the event follows the organization's.
    zone = check_timezone(data['timezone']) if data.get('timezone') else ''
    if zone == organization.timezone:
        zone = ''
    coaches = User.objects.filter(organization_staff__organization=organization, is_coach=True, is_active=True)
    lead = coaches.filter(pk=parse_id(data.get('coachId'))).first()
    if lead is None:
        raise ValueError("Choose the coach running it from the organization's coaches.")
    ids = data.get('otherCoachIds') or []
    if not isinstance(ids, list) or not all(is_int(i) for i in ids):
        raise ValueError('otherCoachIds must be a list of ids.')
    wanted = set(ids) - {lead.pk}
    others = list(coaches.filter(pk__in=wanted))
    if len(others) != len(wanted):
        raise ValueError("Choose the other coaches from the organization's coaches.")
    return fields | {'timezone': zone, 'location': found, 'coach': lead}, others


def save_organization_event(request, organization, fields, others, event=None):
    """Adds or changes an organization's event, and tells coaches newly put on it. The event, or an error response
    when its link name was taken a moment ago."""
    before = set() if event is None else {event.coach_id, *event.other_coaches.values_list('pk', flat=True)}
    try:
        with transaction.atomic():
            if event is None:
                event = CoachEvent.objects.create(organization=organization, **fields)
            else:
                for name, value in fields.items():
                    setattr(event, name, value)
                event.save()
            event.other_coaches.set(others)
    except IntegrityError:
        return None, error('That link name is taken. Try adding the year or the organization\'s name.')
    added = ({fields['coach'].pk} | {u.pk for u in others}) - before - {request.user.pk}
    Notification.objects.bulk_create([
        Notification(user_id=pk, kind=Notification.Kind.ORGANIZATION_EVENT_COACHING, coach_event=event) for pk in added
    ])
    return event, None


def optional_count(data, field, label):
    """A whole number from 0 to 999, or None when it's left off."""
    value = data.get(field)
    if value is None:
        return None
    if not is_int(value) or not 0 <= value <= 999:
        raise ValueError(f'{label} must be a whole number from 0 to 999.')
    return value


def age_on(birth_date, day):
    return day.year - birth_date.year - ((day.month, day.day) < (birth_date.month, birth_date.day))


def ages_label(event):
    if event.min_age is not None and event.max_age is not None:
        return f'ages {event.min_age} to {event.max_age}'
    return f'ages {event.min_age} and up' if event.min_age is not None else f'ages {event.max_age} and under'


def fits_ages(event, age):
    return (event.min_age is None or age >= event.min_age) and (event.max_age is None or age <= event.max_age)


def coach_event_json(event, viewer):
    """The event as whoever runs it (and the coaches working it) see it: who's signed up, who canceled, and whether it
    can still be deleted. viewer is who's looking."""
    signups = list(event.signups.select_related('person', 'signed_up_by'))
    return event.to_json(taken=len(signups)) | {'signups': [s.to_json() for s in signups]} | coach_extras(event, signups, viewer)


def coach_extras(event, signups, viewer):
    canceled = list(event.canceled_signups.select_related('person', 'signed_up_by', 'canceled_by', 'event'))
    return {
        'cancellations': [c.to_json(viewer) for c in canceled],
        # Once anyone has signed up, it can only be canceled, so there's a record of it.
        'canDelete': not signups and not canceled,
    }


@api_view(['GET', 'POST'])
@coaches_only
def events(request):
    """GET ?start=YYYY-MM-DD&end=YYYY-MM-DD (default: every event from today on), ?when=past for the ones before
    today, newest first, or ?when=canceled for every canceled one, newest first. Canceled events are in the others too,
    marked canceled. POST {title, description, date, start, end, timezone, locationId} adds an event; start and
    end are minutes after midnight, in timezone if it's somewhere else (left off: the coach's own). Instead of
    locationId, newLocation {name, address, sport} adds a place to the coach's locations for it; sport is one of
    theirs, defaulting to their first. GET also lists the organizations' events they lead or help with: those have an
    organization, and only its admins change them."""
    if request.method == 'POST':
        try:
            fields = event_fields(request, request.data)
        except ValueError as e:
            return error(str(e))
        if warning := too_far(request, fields):
            return warning
        try:
            with transaction.atomic():
                if fields['location'].pk is None:
                    fields['location'].save()
                event = CoachEvent.objects.create(coach=request.user, **fields)
        except IntegrityError:  # someone took the link name a moment ago
            return error('That link name is taken. Try adding the year or your name.')
        return Response(coach_event_json(event, request.user), status=status.HTTP_201_CREATED)
    # Also the organizations' events they work.
    found = CoachEvent.objects.filter(CoachEvent.worked_by(request.user)).select_related('location', 'organization')
    if request.query_params.get('when') == 'past':
        found = found.filter(date__lt=date.today()).order_by('-date', '-start')
    elif request.query_params.get('when') == 'canceled':
        found = found.filter(canceled_at__isnull=False).order_by('-date', '-start')
    else:
        found = found.filter(date__gte=parse_date(request.query_params.get('start')) or date.today())
        end = parse_date(request.query_params.get('end'))
        if end:
            found = found.filter(date__lte=end)
    return Response([coach_event_json(event, request.user) for event in found])


def too_far(request, fields, leaving_out=None):
    """A 409 response saying the coach can't get between this event and another of theirs somewhere else in time,
    unless they sent travelOk to save it anyway. None if it's fine."""
    if request.data.get('travelOk') is True:
        return None
    zone = fields['timezone'] or schedule_for(request.user).timezone
    warning = travel_warning(
        request.user, fields['date'], fields['start'], fields['end'], zone, fields['location'], leaving_out
    )
    return error(warning, status.HTTP_409_CONFLICT) if warning else None


def find_run_event(request, event_id):
    """The event, if the user runs it (see CoachEvent.runs), or None."""
    found = CoachEvent.objects.filter(pk=event_id).select_related('location', 'organization').first()
    return found if found is not None and found.runs(request.user) else None


@api_view(['PUT', 'DELETE'])
def event(request, event_id):
    """PUT changes an event, with the same fields it was added with: a coach's own (see events), or an organization's
    (see /api/organizations/<id>/events/), for its admins. DELETE removes one nobody ever signed up for."""
    found = find_run_event(request, event_id)
    if found is None:
        return error('No such event.', status.HTTP_404_NOT_FOUND)
    if request.method == 'DELETE':
        if found.signups.exists() or found.canceled_signups.exists():
            return error(
                'People have signed up for this event, so cancel it instead. It stays on their calendars, marked '
                'canceled, and you keep the list of who was going.',
                status.HTTP_409_CONFLICT,
            )
        found.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
    if found.canceled:
        return error('This event is canceled. Put it back on to change it.')
    if found.organization_id:
        try:
            fields, others = organization_event_fields(found.organization, request.data, found)
        except ValueError as e:
            return error(str(e))
        found, refused = save_organization_event(request, found.organization, fields, others, found)
        return refused or Response(coach_event_json(found, request.user))
    try:
        fields = event_fields(request, request.data, found)
    except ValueError as e:
        return error(str(e))
    if warning := too_far(request, fields, f'event-{found.pk}'):
        return warning
    for name, value in fields.items():
        setattr(found, name, value)
    try:
        with transaction.atomic():
            if found.location.pk is None:
                found.location.save()
            found.save()
    except IntegrityError:
        return error('That link name is taken. Try adding the year or your name.')
    return Response(coach_event_json(found, request.user))


def tell_signed_up(event, kind, actor):
    """Tells everyone going to the event (or a youth's parents) and whoever signed them up, except actor."""
    people = set()
    for signup in event.signups.select_related('person', 'signed_up_by'):
        people.update(told_about(signup.person))
        people.add(signup.signed_up_by)
    people.discard(actor)
    Notification.objects.bulk_create([Notification(user=u, kind=kind, coach_event=event) for u in people])


@api_view(['POST'])
def cancel_event(request, event_id):
    """Cancels an event: it stays on everyone's calendars, marked canceled, and its time is free again. Everyone signed
    up keeps their spot on the list, so the coach knows who to refund, and is told if it hasn't happened yet."""
    found = find_run_event(request, event_id)
    if found is None:
        return error('No such event.', status.HTTP_404_NOT_FOUND)
    if found.canceled:
        return error('It was already canceled.')
    found.canceled_at = timezone.now()
    found.save()
    if found.date >= date.today():
        tell_signed_up(found, Notification.Kind.EVENT_CANCELED, request.user)
    return Response(coach_event_json(found, request.user))


@api_view(['POST'])
def restore_event(request, event_id):
    """Puts a canceled event back on, with the same people signed up, and tells them if it hasn't happened yet."""
    found = find_run_event(request, event_id)
    if found is None:
        return error('No such event.', status.HTTP_404_NOT_FOUND)
    if not found.canceled:
        return error("It isn't canceled.")
    found.canceled_at = None
    found.save()
    if found.date >= date.today():
        tell_signed_up(found, Notification.Kind.EVENT_RESTORED, request.user)
    return Response(coach_event_json(found, request.user))


def event_page_json(event, user):
    """What the event's sign-up page shows. With a user, also who they can sign up and whether they are, and for
    whoever runs it (see CoachEvent.runs) and the coaches working it, everyone who's signed up."""
    all_signups = list(event.signups.select_related('person', 'signed_up_by'))
    signups = {s.person_id: s.id for s in all_signups}
    data = event.to_json(taken=len(signups)) | {
        'coachName': event.coach.full_name or 'Your coach',
        'past': event.date < date.today(),
        # Whoever runs it can edit it from the page.
        'youRun': event.runs(user),
    }
    if data['youRun'] or event.works(user):
        data['signups'] = [s.to_json() for s in all_signups]
        data |= coach_extras(event, all_signups, user)
    if user.is_authenticated:
        asked = not user.answers_for_self and event.asks.filter(youth=user, status=EventAsk.Status.PENDING).exists()
        data['people'] = [
            {
                'id': person.id,
                'name': person.full_name or 'No name',
                'isYou': person == user,
                'age': age_on(person.birth_date, event.date) if person.birth_date else None,
                'signupId': signups.get(person.id),
                # A youth whose parents haven't let them sign up themselves.
                'askParent': person == user and not user.answers_for_self,
                # They asked, and are waiting for a parent.
                'asked': person == user and asked,
            }
            for person in sign_up_people(user)
        ]
    return data


@api_view(['GET'])
@permission_classes([AllowAny])
def event_page(request, event_id):
    """The event as its sign-up link shows it. Anyone can see it; logging in adds who you can sign up."""
    found = CoachEvent.objects.filter(pk=event_id).select_related('location', 'coach').first()
    if found is None:
        return error('No such event.', status.HTTP_404_NOT_FOUND)
    return Response(event_page_json(found, request.user))


@api_view(['GET'])
@permission_classes([AllowAny])
def event_page_by_slug(request, slug):
    """The same as event_page, for /event/<slug> on the website."""
    found = CoachEvent.objects.filter(slug=slug.lower()).select_related('location', 'coach').first()
    if found is None:
        return error('No event has that link.', status.HTTP_404_NOT_FOUND)
    return Response(event_page_json(found, request.user))


def check_sign_up(event, person, confirm_age):
    """Raises ValueError if the person can't go to the event: it's canceled, over, or full, they're already signed up,
    or they're outside its ages. confirm_age says they'll fit its ages, when we don't know their date of birth."""
    name = person.first_name or 'They'
    if event.canceled:
        raise ValueError('This event was canceled.')
    if event.date < date.today():
        raise ValueError('This event has already happened.')
    if event.signups.filter(person=person).exists():
        raise ValueError(f'{name} is already signed up.')
    if event.min_age is not None or event.max_age is not None:
        if person.birth_date:
            age = age_on(person.birth_date, event.date)
            if not fits_ages(event, age):
                raise ValueError(f"{name} will be {age}, and this event is for {ages_label(event)}.")
        elif not confirm_age:
            raise ValueError(f'Confirm that {name} will be {ages_label(event)} on the day.')
    if event.available(event.signups.count()) == 0:
        raise ValueError('This event is full.')


def sign_up(event, person, by, confirm_age):
    """Signs the person up for the event, which the caller has locked. Raises ValueError if they can't go."""
    check_sign_up(event, person, confirm_age)
    EventSignup.objects.create(event=event, person=person, signed_up_by=by)


@api_view(['POST'])
def event_signups(request, event_id):
    """POST {personId, confirmAge} signs up you (if you're a player) or a youth player you're a parent of. A youth signs up themselves
    only if their parents let them (canRsvp). confirmAge is needed for an event with ages when the person has no date
    of birth. Settles the person asking their parents to sign them up."""
    with transaction.atomic():
        # Locked, so two people can't both take the last spot.
        found = CoachEvent.objects.select_for_update().filter(pk=event_id).first()
        if found is None:
            return error('No such event.', status.HTTP_404_NOT_FOUND)
        person = next((p for p in sign_up_people(request.user) if p.id == request.data.get('personId')), None)
        if person is None and request.data.get('personId') == request.user.id:
            return error('Only players can sign up for events. Add Player to your account to sign yourself up.', status.HTTP_403_FORBIDDEN)
        if person is None:
            return error('You can only sign up yourself or your children.', status.HTTP_403_FORBIDDEN)
        if person == request.user and not person.answers_for_self:
            return error('Ask a parent to sign you up.', status.HTTP_403_FORBIDDEN)
        try:
            sign_up(found, person, request.user, request.data.get('confirmAge') is True)
        except ValueError as e:
            return error(str(e))
        end_event_asks(EventAsk.Status.ANSWERED, request.user, person, coach_event=found)
    return Response(event_page_json(found, request.user), status=status.HTTP_201_CREATED)


@api_view(['PUT', 'DELETE'])
def ask(request, event_id):
    """For a youth whose parents sign them up: PUT asks their parents to sign them up for the event. DELETE takes it
    back. Their parents approve or decline it from their notifications."""
    found = CoachEvent.objects.filter(pk=event_id).select_related('location', 'coach').first()
    if found is None:
        return error('No such event.', status.HTTP_404_NOT_FOUND)
    youth = request.user
    if youth.answers_for_self:
        return error('You can sign yourself up.')
    if request.method == 'DELETE':
        end_event_asks(EventAsk.Status.CANCELED, youth, youth, coach_event=found)
        return Response(event_page_json(found, youth))
    try:
        # Their parent confirms their age fits when approving, if we don't know their date of birth.
        check_sign_up(found, youth, confirm_age=True)
        ask_about_event(youth, coach_event=found)
    except ValueError as e:
        return error(str(e))
    return Response(event_page_json(found, youth))


@api_view(['GET'])
def my_schedule(request):
    """GET ?start=YYYY-MM-DD&end=YYYY-MM-DD (default: the next year): {events, teamEvents}. events are the ones you,
    and the youth players you're a parent of, are signed up for; people says who's going. teamEvents are the
    practices, games, and other events of the teams you're all on or run; people says who on the team is yours. Both
    include canceled ones. With ?canceled=1, only the canceled ones, from a year ago to a year from now."""
    canceled_only = bool(request.query_params.get('canceled'))
    if canceled_only:
        start, end = date.today() - timedelta(days=366), date.today() + timedelta(days=366)
    else:
        start = parse_date(request.query_params.get('start')) or date.today()
        end = parse_date(request.query_params.get('end')) or start + timedelta(days=366)
        if not start <= end <= start + timedelta(days=MAX_SCHEDULE_DAYS):
            return error(f'Send a start and end at most {MAX_SCHEDULE_DAYS} days apart.')
    people = family(request.user)
    user = request.user
    signed_up = family_signups(user, people, start, end)
    team_events = family_team_event_list(user, people, start, end)
    if canceled_only:
        signed_up = [found for found in signed_up if found[0].canceled]
        team_events = [found for found in team_events if found[0].canceled]
    return Response({
        'events': [signed_up_json(event, signups, user) for event, signups in signed_up],
        'teamEvents': [family_team_event_json(*found, user) for found in team_events],
    })


@api_view(['DELETE'])
def event_signup(request, event_id, signup_id):
    """Cancels a signup. Whoever runs the event (see CoachEvent.runs), whoever signed them up, the person, or their
    parents can, but a youth only if their parents let them sign up themselves. It's kept as a CanceledSignup for the
    event's coach, who's told unless they removed them, and for an organization's event, its admins too."""
    found = EventSignup.objects.filter(pk=signup_id, event_id=event_id).select_related('event__organization', 'person').first()
    runs = found is not None and found.event.runs(request.user)
    theirs = found is not None and (
        request.user.id in (found.signed_up_by_id, found.person_id) or found.person in family(request.user)
    )
    if not (runs or theirs):
        return error('No such signup.', status.HTTP_404_NOT_FOUND)
    if not runs and request.user.id != found.signed_up_by_id and not request.user.answers_for_self:
        return error('Ask a parent to cancel your spot.', status.HTTP_403_FORBIDDEN)
    with transaction.atomic():
        record = CanceledSignup.objects.create(
            event=found.event, person=found.person, signed_up_by_id=found.signed_up_by_id,
            signed_up_at=found.created_at, canceled_by=request.user, removed=not theirs,
        )
        found.delete()
        event = found.event
        told = {event.coach_id}
        if event.organization_id:
            told |= set(event.organization.staff.filter(role='admin').values_list('user_id', flat=True))
        Notification.objects.bulk_create([
            Notification(user_id=pk, kind=Notification.Kind.EVENT_SIGNUP_CANCELED, coach_event=event, canceled_signup=record)
            for pk in told - {request.user.id}
        ])
    return Response(status=status.HTTP_204_NO_CONTENT)
