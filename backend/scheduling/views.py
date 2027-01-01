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
from tracker.sports import SPORTS

from . import directions, news
from .coach_schedule import (
    STEP,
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
from .models import CanceledSignup, CoachEvent, CoachLocation, DateChange, EventSeries, EventSignup, coaching_timezone
from .series import APPLY, MAX_REPEAT_DAYS, change_series, parse_repeat, runs_into_each_other, series_dates, series_targets
from .times import MAX_EVENT_DAYS, check_event_times, past, upcoming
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


def location_sports(data, allowed, current=None):
    """The sports a location is for, from sports: one or more of allowed, the sports its coach coaches (see
    User.active_sports; without the multi-sport beta that's only basketball), or for an organization's, any of the
    site's. Kept when it isn't sent, and otherwise the first of allowed. Sports it already has stay, even ones its coach
    no longer coaches. Raises ValueError."""
    if 'sports' not in data:
        return current or [allowed[0]]
    sports = data['sports']
    if not isinstance(sports, list) or not all(isinstance(s, str) for s in sports):
        raise ValueError('Choose the sports for this location.')
    sports = list(dict.fromkeys(sports))
    if not sports:
        raise ValueError('Choose at least one sport.')
    if any(s not in allowed and s not in (current or []) for s in sports):
        raise ValueError('Choose sports you coach.' if len(allowed) < len(SPORTS) else 'Choose a sport.')
    return sports


def coach_location_sports(data, coach, current=None):
    return location_sports(data, coach.active_sports(), current)


def event_sport(data, location, event=None):
    """An event's sport, from sport: one of its location's sports. Left off, a new event's is its location's first,
    and a changed one's stays, unless it moves to a location without it. An event can keep a sport since taken off
    its location. Raises ValueError."""
    same_place = event is not None and event.location_id == location.pk
    sport = data.get('sport')
    if sport is None:
        if event is not None and (same_place or event.sport in location.sports):
            return event.sport
        return location.sports[0]
    if sport not in location.sports and not (same_place and sport == event.sport):
        raise ValueError(f'Choose one of the sports at {location.name}.')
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
    """GET the coach's locations (?all=1 includes removed ones). POST {name, address, latitude, longitude, sports, color}
    adds one; latitude and longitude are only for an address picked from Google Maps' suggestions. sports are the ones
    they coach there, from their sports, and default to their first. color is like #2a78d6; without it, one they aren't using is picked."""
    if request.method == 'POST':
        location = CoachLocation(coach=request.user)
        try:
            location.name = text_field(request.data, 'name', 100, required=True)
            set_address(location, request.data)
            location.sports = coach_location_sports(request.data, request.user)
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
    """PUT {name, address, latitude, longitude, sports, color} changes a location; sports and color are kept when they
    aren't sent. DELETE removes it: events there keep it, but hours there are taken off the coach's schedule."""
    found = CoachLocation.objects.filter(coach=request.user, pk=location_id, archived=False).first()
    if found is None:
        return error('No such location.', status.HTTP_404_NOT_FOUND)
    if request.method == 'PUT':
        try:
            found.name = text_field(request.data, 'name', 100, required=True)
            set_address(found, request.data)
            found.sports = coach_location_sports(request.data, request.user, found.sports)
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
    check_event_times(start, end)
    if start % STEP or end % STEP:
        raise ValueError('Times must be on the quarter hour.')
    capacity = optional_count(data, 'capacity', 'The number of people')
    reserved = optional_count(data, 'reserved', 'Reserved spots') or 0
    if capacity is not None and reserved > capacity:
        raise ValueError("Reserved spots can't be more than the number of people.")
    min_age = optional_count(data, 'minAge', 'The youngest age')
    max_age = optional_count(data, 'maxAge', 'The oldest age')
    if min_age is not None and max_age is not None and min_age > max_age:
        raise ValueError('The youngest age has to be at or below the oldest age.')
    price, show_free = parse_price(data, 'price', 'The price')
    return fields | {'title': title, 'description': description, 'date': day, 'start': start, 'end': end,
                     'capacity': capacity, 'reserved': reserved, 'min_age': min_age, 'max_age': max_age,
                     'price': price, 'show_free': show_free}


def event_place(data, event=None, coach=None, organization=None):
    """Where an event is, from locationId (one of the coach's or organization's locations) or newLocation {name,
    address, latitude, longitude, sports, save}: a place that isn't one of them yet, saved with the event. It's added to
    their locations unless save is false; then it's only this event's, kept off their list like a removed location.
    event is the one being changed, if any: it keeps its place, even one that isn't on their list. None when no
    location is chosen. Raises ValueError."""
    new_place = data.get('newLocation')
    if new_place is not None:
        if not isinstance(new_place, dict):
            raise ValueError("Enter the place's name and address.")
        found = CoachLocation(coach=coach, organization=organization, name=text_field(new_place, 'name', 100))
        set_address(found, new_place)
        if not found.name or not found.address:
            raise ValueError("Enter the place's name and address.")
        # An organization's can be for any of the site's sports, as for its other locations.
        found.sports = location_sports(new_place, list(SPORTS) if organization else coach.active_sports())
        found.color = CoachLocation.next_color(coach, organization)
        found.archived = new_place.get('save') is False
        return found
    location_id = data.get('locationId')
    owner = {'organization': organization} if organization else {'coach': coach}
    found = CoachLocation.objects.filter(pk=location_id if is_int(location_id) else 0, archived=False, **owner).first()
    if found is None and event is not None and location_id == event.location_id:
        found = event.location
    return found


def event_fields(request, data, event=None):
    """Model fields for a coach's own event from the API's names. event is the one being changed, if any. Raises
    ValueError."""
    fields = event_basics(data, event)
    found = event_place(data, event, coach=request.user)
    if found is None:
        raise ValueError('Choose one of your locations, or add a place.')
        if found is None:
            raise ValueError('Choose one of your locations, or add a place.')
    # Left off, it's where the coach coaches.
    zone = check_timezone(data['timezone']) if data.get('timezone') else coaching_timezone(request.user)
    return fields | {'timezone': zone, 'location': found, 'sport': event_sport(data, found, event)}


def organization_event_fields(organization, data, event=None):
    """Model fields for an organization's event, and the other coaches working it, from the API's names: the event's
    own, plus locationId (one of the organization's locations) or newLocation (a new place, added to them unless save is
    false; see event_place), coachId (the coach running it), and otherCoachIds. Coaches are from its staff, with coach
    accounts. Raises ValueError."""
    fields = event_basics(data, event)
    found = event_place(data, event, organization=organization)
    if found is None:
        raise ValueError("Choose one of the organization's locations, or add a place.")
    # Left off, it's where the organization is.
    zone = check_timezone(data['timezone']) if data.get('timezone') else organization.timezone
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
    return fields | {'timezone': zone, 'location': found, 'sport': event_sport(data, found, event), 'coach': lead}, others


def save_organization_event(request, organization, fields, others, event=None, repeat=None):
    """Adds or changes an organization's event (with repeat, a series of them; see add_series), and tells coaches
    newly put on it, once. The event, or an error response when its link name was taken a moment ago."""
    before = set() if event is None else {event.coach_id, *event.other_coaches.values_list('pk', flat=True)}
    try:
        with transaction.atomic():
            if fields['location'].pk is None:
                fields['location'].save()
            if event is None:
                event = CoachEvent.objects.create(organization=organization, **fields)
                for copy in add_series(event, repeat):
                    copy.other_coaches.set(others)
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


# The most a price or fee can be, in cents: $100,000.
MAX_PRICE = 10_000_000


def parse_price(data, field, label):
    """(cents, show_free) from a price in cents and showFree. A price left off is None, showing none; showFree only
    counts with a price of 0, to say "Free". Raises ValueError."""
    value = data.get(field)
    if value is None:
        return None, False
    if not is_int(value) or not 0 <= value <= MAX_PRICE:
        raise ValueError(f'{label} must be an amount from $0 to $100,000, like 25 or 25.50.')
    return value, value == 0 and data.get('showFree') is True


def age_on(birth_date, day):
    return day.year - birth_date.year - ((day.month, day.day) < (birth_date.month, birth_date.day))


def ages_label(event):
    if event.min_age is not None and event.max_age is not None:
        return f'ages {event.min_age} to {event.max_age}'
    return f'ages {event.min_age} and up' if event.min_age is not None else f'ages {event.max_age} and under'


def fits_ages(event, age):
    return (event.min_age is None or age >= event.min_age) and (event.max_age is None or age <= event.max_age)


def event_repeat(data, fields):
    """(every, weekdays, until, signup) from the repeat a new event was sent with, or None. Raises ValueError."""
    repeat = parse_repeat(data.get('repeat'), fields['date'], fields['start'], fields['end'])
    if repeat is None:
        return None
    signup = data['repeat'].get('signup') or EventSeries.Signup.EACH
    if signup not in EventSeries.Signup.values:
        raise ValueError('Choose whether people sign up for each date on its own, or the whole series at once.')
    return (*repeat, signup)


def repeat_dates(fields, repeat):
    return series_dates(fields['date'], *repeat[:3]) if repeat else [fields['date']]


def add_series(event, repeat):
    """With repeat, makes event, just added, the first of a series, and adds the rest like it. Its link name stays
    with it, the first. The events added after it."""
    if not repeat:
        return []
    every, weekdays, until, signup = repeat
    event.series = EventSeries.objects.create(every=every, weekdays=weekdays, until=until, signup=signup)
    event.save()
    fields = {f.attname: getattr(event, f.attname) for f in CoachEvent._meta.concrete_fields if f.name not in ('id', 'created_at')}
    return [
        CoachEvent.objects.create(**fields | {'date': day, 'slug': None})
        for day in series_dates(event.date, every, weekdays, until)[1:]
    ]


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
    locationId, newLocation {name, address, sports, save} adds a place to the coach's locations for it; sports are from
    theirs, defaulting to their first. sport is the event's, one of its location's, defaulting to the first, and with save false the place is only for this event, not added to their list. GET also lists the organizations' events they lead or help with: those have an
    organization, and only its admins change them."""
    if request.method == 'POST':
        try:
            fields = event_fields(request, request.data)
            repeat = event_repeat(request.data, fields)
        except ValueError as e:
            return error(str(e))
        if warning := too_far(request, fields, dates=repeat_dates(fields, repeat)):
            return warning
        try:
            with transaction.atomic():
                if fields['location'].pk is None:
                    fields['location'].save()
                event = CoachEvent.objects.create(coach=request.user, **fields)
                add_series(event, repeat)
        except IntegrityError:  # someone took the link name a moment ago
            return error('That link name is taken. Try adding the year or your name.')
        return Response(coach_event_json(event, request.user), status=status.HTTP_201_CREATED)
    # Also the organizations' events they work.
    found = CoachEvent.objects.filter(CoachEvent.worked_by(request.user)).select_related('location', 'organization', 'series')
    if request.query_params.get('when') == 'past':
        found = past(found.order_by('-date', '-start'))
    elif request.query_params.get('when') == 'canceled':
        found = found.filter(canceled_at__isnull=False).order_by('-date', '-start')
    else:
        end = parse_date(request.query_params.get('end'))
        if end:
            found = found.filter(date__lte=end)
        start = parse_date(request.query_params.get('start'))
        # Left off, the ones still going and to come.
        found = found.filter(date__gte=start) if start else upcoming(found)
    return Response([coach_event_json(event, request.user) for event in found])


def too_far(request, fields, leaving_out=None, dates=None):
    """A 409 response saying the coach can't get between this event and another of theirs somewhere else in time,
    unless they sent travelOk to save it anyway. None if it's fine. dates: it's on each of these, as a series."""
    if request.data.get('travelOk') is True:
        return None
    for day in dates or [fields['date']]:
        warning = travel_warning(request.user, day, fields['start'], fields['end'], fields['timezone'], fields['location'], leaving_out)
        if warning:
            return error(f'On {day:%b} {day.day}: {warning}' if dates and len(dates) > 1 else warning, status.HTTP_409_CONFLICT)
    return None


def find_run_event(request, event_id):
    """The event, if the user runs it (see CoachEvent.runs), or None."""
    found = CoachEvent.objects.filter(pk=event_id).select_related('location', 'organization').first()
    return found if found is not None and found.runs(request.user) else None


def which(request):
    """Which events in a series a change or cancellation is for (see series.APPLY), from PUT's body or ?apply=.
    Raises ValueError."""
    apply = (request.data if request.method == 'PUT' else request.query_params).get('apply') or 'one'
    if apply not in APPLY:
        raise ValueError('Choose to change just this one, the ones after it too, or all of them.')
    return apply


@api_view(['PUT', 'DELETE'])
def event(request, event_id):
    """PUT changes an event, with the same fields it was added with: a coach's own (see events), or an organization's
    (see /api/organizations/<id>/events/), for its admins. DELETE removes one nobody ever signed up for. For one in a
    series, apply (PUT's body, or DELETE's ?apply=) is "one" (the default), "following" (it and the ones after), or
    "all": those that haven't started or been canceled get the same change, their dates moving by as much as its; and
    deleting several removes the ones nobody signed up for, and cancels the rest, telling who was going. Who's going
    to the ones still to come is told when the change is to when or where it is."""
    found = find_run_event(request, event_id)
    if found is None:
        return error('No such event.', status.HTTP_404_NOT_FOUND)
    try:
        targets = series_targets(found, which(request))
    except ValueError as e:
        return error(str(e))
    if request.method == 'DELETE':
        if len(targets) > 1:
            kept = [e for e in targets if e.signups.exists() or e.canceled_signups.exists()]
            with transaction.atomic():
                CoachEvent.objects.filter(pk__in=[e.pk for e in targets if e not in kept]).delete()
                cancel(kept, request.user, found.series)
            return Response(status=status.HTTP_204_NO_CONTENT)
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
    before = found.date
    was = news.when_where(found)
    try:
        if found.organization_id:
            fields, others = organization_event_fields(found.organization, request.data, found)
        else:
            fields, others = event_fields(request, request.data, found), None
    except ValueError as e:
        return error(str(e))
    if not found.organization_id and (warning := too_far(request, fields, f'event-{found.pk}')):
        return warning
    # The others in the series get the same change, keeping their own dates (moved by as much) and link names.
    moved = fields['date'] - before
    rest = {name: value for name, value in fields.items() if name not in ('date', 'slug')}
    others_changed = [e for e in targets if e.pk != found.pk]
    for e in others_changed:
        for name, value in rest.items():
            setattr(e, name, value)
        e.date += moved
    found.date = fields['date']
    changed = sorted([found, *others_changed], key=lambda e: (e.date, e.start))
    if runs_into_each_other(changed):
        found.date = before
        return error('It would run into the next time it repeats. Make it shorter, or change just this one.')
    try:
        with transaction.atomic():
            if found.organization_id:
                found, refused = save_organization_event(request, found.organization, fields, others, found)
                if refused:
                    return refused
            else:
                if found.location.pk is None:
                    found.location.save()
                for name, value in fields.items():
                    setattr(found, name, value)
                found.save()
            for e in others_changed:
                e.location = found.location
                e.save()
                if others is not None:
                    e.other_coaches.set(others)
            change_series(found, changed, request.data.get('apply') or 'one', moved)
    except IntegrityError:
        return error('That link name is taken. Try adding the year or your name.')
    if news.when_where(found) != was:
        to_come = [e for e in changed if not e.over()]
        tell_signed_up(to_come, Notification.Kind.EVENT_CHANGED, request.user, found.series, None if others_changed else was)
    return Response(coach_event_json(found, request.user))


def change_series_end(request, series):
    """PUT {until} for a series of coach events, by whoever runs them: a later date adds the dates up to it, like
    its last, with everyone signed up for a series signed up for at once; an earlier one removes the dates after it
    nobody signed up for, and cancels the rest, telling who was going."""
    events = list(series.events().select_related('location', 'organization'))
    first, last = events[0], events[-1]
    if not first.runs(request.user):
        return error('No such series.', status.HTTP_404_NOT_FOUND)
    until = parse_date(request.data.get('until'))
    if until is None or until <= first.date:
        return error('Repeat it until a date after the first one.')
    if until > first.date + timedelta(days=MAX_REPEAT_DAYS):
        return error('Repeat it for a year at most.')
    with transaction.atomic():
        if until > series.until:
            fields = {f.attname: getattr(last, f.attname) for f in CoachEvent._meta.concrete_fields if f.name not in ('id', 'created_at')}
            going = list(last.signups.all()) if signs_up_for_all(last) else []
            others = list(last.other_coaches.all())
            for day in series_dates(series.until + timedelta(days=1), series.every, series.weekdays, until):
                made = CoachEvent.objects.create(**fields | {'date': day, 'slug': None, 'canceled_at': None})
                made.other_coaches.set(others)
                for s in going:
                    EventSignup.objects.create(event=made, person_id=s.person_id, signed_up_by_id=s.signed_up_by_id)
        elif until < series.until:
            ending = [e for e in events if e.date > until and not (e.canceled or e.started())]
            kept = [e for e in ending if e.signups.exists() or e.canceled_signups.exists()]
            CoachEvent.objects.filter(pk__in=[e.pk for e in ending if e not in kept]).delete()
            cancel(kept, request.user, series)
        series.until = until
        series.save()
    return Response(status=status.HTTP_204_NO_CONTENT)


def tell_signed_up(events, kind, actor, series=None, before=None):
    """Tells everyone going to these events, a youth's parents, and whoever signed them up, except actor, once
    each: about the first of them they're going to, on Notifications and by email and text (news.py). series: it's
    about more than one event in it, from that one on. before: for a change to one event, news.when_where(event) from
    before it."""
    events = sorted(events, key=lambda e: (e.date, e.start))
    series = series if len(events) > 1 else None
    told = {}
    for event in events:
        for signup in event.signups.select_related('person', 'signed_up_by'):
            for user in {*told_about(signup.person), signup.signed_up_by} - {actor}:
                told.setdefault(user, event)
    Notification.objects.bulk_create([
        Notification(user=u, kind=kind, coach_event=e, event_series=series) for u, e in told.items()
    ])
    for event in events:
        news.tell([u for u, e in told.items() if e == event], kind, event, series, before)


def cancel(events, actor, series=None):
    """Cancels events, telling who was going to the ones still to come."""
    for event in events:
        event.canceled_at = timezone.now()
        event.save()
    tell_signed_up([e for e in events if not e.over()], Notification.Kind.EVENT_CANCELED, actor, series)


@api_view(['POST'])
def cancel_event(request, event_id):
    """Cancels an event: it stays on everyone's calendars, marked canceled, and its time is free again. Everyone signed
    up keeps their spot on the list, so the coach knows who to refund, and is told if it hasn't happened yet. For one
    in a series, ?apply= is "one" (the default), "following", or "all", as for changing it."""
    found = find_run_event(request, event_id)
    if found is None:
        return error('No such event.', status.HTTP_404_NOT_FOUND)
    if found.canceled:
        return error('It was already canceled.')
    try:
        targets = series_targets(found, which(request))
    except ValueError as e:
        return error(str(e))
    cancel(targets, request.user, found.series)
    found.refresh_from_db()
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
    if not found.over():
        tell_signed_up([found], Notification.Kind.EVENT_RESTORED, request.user)
    return Response(coach_event_json(found, request.user))


def event_page_json(event, user):
    """What the event's sign-up page shows. With a user, also who they can sign up and whether they are, and for
    whoever runs it (see CoachEvent.runs) and the coaches working it, everyone who's signed up."""
    all_signups = list(event.signups.select_related('person', 'signed_up_by'))
    signups = {s.person_id: s for s in all_signups}
    data = event.to_json(taken=len(signups)) | {
        'coachName': event.coach.full_name or 'Your coach',
        'past': event.over(),
        # Sign-ups close when it starts, or for a series signed up for at once, when its first date does.
        'started': signup_dates(event)[0].started(),
        # For one in a series, every date of it, to pick another or see what signing up is for.
        'seriesDates': [
            {'id': e.id, 'date': e.date.isoformat(), 'start': e.start, 'end': e.end, 'canceled': e.canceled, 'path': e.page_path()}
            for e in event.series.events()
        ] if event.series_id else [],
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
                'signupId': signups[person.id].id if person.id in signups else None,
                # Whether whoever runs it marked them paid, once they're signed up.
                'paid': signups[person.id].paid_at is not None if person.id in signups else None,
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


def signs_up_for_all(event):
    """Whether signing up for the event signs up for its whole series at once, like a camp."""
    return event.series_id is not None and event.series.signup == EventSeries.Signup.ALL


def signup_dates(event):
    """The events signing up for event is for, soonest first: it, or for a series signed up for at once, every date
    of it that isn't canceled."""
    if signs_up_for_all(event):
        return [e for e in event.series.events() if not e.canceled] or [event]
    return [event]


def check_sign_up(event, person, confirm_age):
    """Raises ValueError if the person can't go to the event: it's canceled, has started, or is full, they're already
    signed up, or they're outside its ages. confirm_age says they'll fit its ages, when we don't know their date of
    birth. For a series signed up for at once, it's the series: it closes when its first date starts, and a full date
    fills it."""
    name = person.first_name or 'They'
    dates = signup_dates(event)
    what = 'series' if signs_up_for_all(event) else 'event'
    first = dates[0]
    if event.canceled:
        raise ValueError('This event was canceled.')
    if first.started():
        raise ValueError(f'Sign-ups closed when this {what} started.')
    if EventSignup.objects.filter(event__in=dates, person=person).exists():
        raise ValueError(f'{name} is already signed up.')
    if event.min_age is not None or event.max_age is not None:
        if person.birth_date:
            age = age_on(person.birth_date, first.date)
            if not fits_ages(event, age):
                raise ValueError(f"{name} will be {age}, and this {what} is for {ages_label(event)}.")
        elif not confirm_age:
            raise ValueError(f'Confirm that {name} will be {ages_label(event)} on the day.')
    if any(e.available(e.signups.count()) == 0 for e in dates):
        raise ValueError(f'This {what} is full.')


def sign_up(event, person, by, confirm_age):
    """Signs the person up for the event, or for a series signed up for at once, every date of it, which the caller
    has locked. Raises ValueError if they can't go."""
    check_sign_up(event, person, confirm_age)
    for e in signup_dates(event):
        EventSignup.objects.create(event=e, person=person, signed_up_by=by)


def tell_family_signed_up(event, person, by, tell_youth=True):
    """Tells a youth and their parents, except by, who did it, that the youth is signed up, once for a series signed up for at once.
    tell_youth: False when the parent approved what the youth asked, since the answer tells them."""
    if person.type != User.Type.YOUTH:
        return
    people = set(told_about(person)) - {by} - (set() if tell_youth else {person})
    Notification.objects.bulk_create([
        Notification(
            user=u, kind=Notification.Kind.EVENT_SIGNED_UP, coach_event=signup_dates(event)[0], player=person, invited_by=by,
            event_series=event.series if signs_up_for_all(event) else None,
        )
        for u in people
    ])


@api_view(['POST'])
def event_signups(request, event_id):
    """POST {personId, confirmAge} signs up you (if you're a player) or a youth player you're a parent of. A youth signs up themselves
    only if their parents let them (canRsvp). confirmAge is needed for an event with ages when the person has no date
    of birth. Settles the person asking their parents to sign them up, and tells a youth and their parents,
    except whoever did it."""
    with transaction.atomic():
        # Locked, so two people can't both take the last spot.
        found = CoachEvent.objects.select_for_update().filter(pk=event_id).first()
        if found is None:
            return error('No such event.', status.HTTP_404_NOT_FOUND)
        if signs_up_for_all(found):
            list(CoachEvent.objects.select_for_update().filter(series_id=found.series_id))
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
        tell_family_signed_up(found, person, request.user)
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
    include canceled ones, and ones that started before start and are still on then. With ?canceled=1, only the
    canceled ones, from a year ago to a year from now."""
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
    since = start - timedelta(days=MAX_EVENT_DAYS)
    signed_up = [found for found in family_signups(user, people, since, end) if found[0].last_date() >= start]
    team_events = [found for found in family_team_event_list(user, people, since, end) if found[0].last_date() >= start]
    if canceled_only:
        signed_up = [found for found in signed_up if found[0].canceled]
        team_events = [found for found in team_events if found[0].canceled]
    return Response({
        'events': [signed_up_json(event, signups, user) for event, signups in signed_up],
        'teamEvents': [family_team_event_json(*found, user) for found in team_events],
    })


@api_view(['PUT', 'DELETE'])
def event_signup(request, event_id, signup_id):
    """PUT {paid}, for whoever runs the event (see CoachEvent.runs): marks the sign-up paid or not. For a series
    signed up for at once, each date is marked on its own.
    DELETE cancels a signup. Whoever runs the event, whoever signed them up, the person, or their
    parents can, but a youth only if their parents let them sign up themselves. It's kept as a CanceledSignup for the
    event's coach, who's told unless they removed them, and for an organization's event, its admins too. The person and, for a
    youth, their parents are told too, except whoever canceled it."""
    found = EventSignup.objects.filter(pk=signup_id, event_id=event_id).select_related('event__organization', 'person').first()
    runs = found is not None and found.event.runs(request.user)
    theirs = found is not None and (
        request.user.id in (found.signed_up_by_id, found.person_id) or found.person in family(request.user)
    )
    if not (runs or theirs):
        return error('No such signup.', status.HTTP_404_NOT_FOUND)
    if request.method == 'PUT':
        if not runs:
            return error('Only whoever runs the event can mark who has paid.', status.HTTP_403_FORBIDDEN)
        paid = request.data.get('paid')
        if not isinstance(paid, bool):
            return error('Say whether they have paid.')
        if paid != (found.paid_at is not None):
            found.paid_at = timezone.now() if paid else None
            found.save(update_fields=['paid_at'])
        return Response(found.to_json())
    if not runs and request.user.id != found.signed_up_by_id and not request.user.answers_for_self:
        return error('Ask a parent to cancel your spot.', status.HTTP_403_FORBIDDEN)
    # For a series signed up for at once, their spot on every date of it still to come.
    canceling = [found]
    if signs_up_for_all(found.event):
        rest = EventSignup.objects.filter(event__series_id=found.event.series_id, person=found.person).exclude(pk=found.pk)
        canceling += sorted((s for s in rest.select_related('event') if not s.event.over()), key=lambda s: s.event.date)
    with transaction.atomic():
        records = [
            CanceledSignup.objects.create(
                event=s.event, person=s.person, signed_up_by_id=s.signed_up_by_id,
                signed_up_at=s.created_at, canceled_by=request.user, removed=not theirs, paid_at=s.paid_at,
            )
            for s in canceling
        ]
        for s in canceling:
            s.delete()
        event, record = found.event, records[0]
        told = {event.coach_id}
        if event.organization_id:
            told |= set(event.organization.staff.filter(role='admin').values_list('user_id', flat=True))
        Notification.objects.bulk_create([
            Notification(user_id=pk, kind=Notification.Kind.EVENT_SIGNUP_CANCELED, coach_event=event, canceled_signup=record)
            for pk in told - {request.user.id}
        ])
        tell_spot_canceled(records, request.user, told)
    return Response(status=status.HTTP_204_NO_CONTENT)


def tell_spot_canceled(records, actor, told):
    """Tells a youth and their parents, or an adult, that their spot was canceled, from its CanceledSignups, except
    actor, who canceled it, and told, the ids of who's told as the event's coach or admins. Told once, about the first
    date still to come; nothing about events that are over or canceled, which nobody would turn up for."""
    records = sorted((r for r in records if not (r.event.over() or r.event.canceled)), key=lambda r: r.event.date)
    if not records:
        return
    first = records[0]
    people = {u for u in told_about(first.person) if u != actor and u.id not in told}
    series = first.event.series if len(records) > 1 else None
    kind = Notification.Kind.EVENT_SPOT_CANCELED
    Notification.objects.bulk_create([
        Notification(user=u, kind=kind, coach_event=first.event, canceled_signup=first, event_series=series) for u in people
    ])
    news.tell(people, kind, first.event, series, spot=first)
