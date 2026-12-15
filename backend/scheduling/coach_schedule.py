"""Works out when (and where) a coach is available on each date."""

from collections import defaultdict
from datetime import timedelta
from zoneinfo import ZoneInfo

from .family import family, family_signups, family_team_event_json, family_team_event_list, signed_up_json
from .holidays import HOLIDAYS, PART_OF, days_off
from .models import CoachEvent, CoachLocation, CoachSchedule, DateChange, coaching_timezone
from .times import DAY_MINUTES, MAX_EVENT_DAYS, moment
from .travel import Stop, open_ranges, too_close, travel_between, travel_times
STEP = 15  # times are on quarter hours

BAD_RANGES = 'Times must be a list of [start, end] or [start, end, [locationId, ...]].'


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def check_times(start, end):
    """For hours on a date: they start before they end, within the day."""
    if not 0 <= start < end <= DAY_MINUTES:
        raise ValueError('Each time must start before it ends, within the day.')
    if start % STEP or end % STEP:
        raise ValueError('Times must be on the quarter hour.')


def normalize_places(value, location_ids):
    """Sorted location ids from a list of them, or from one id as older clients send. None for any location."""
    if value is None or value == []:
        return None
    ids = [value] if is_int(value) else value
    if not isinstance(ids, list) or not all(is_int(i) for i in ids):
        raise ValueError(BAD_RANGES)
    if not set(ids) <= location_ids:
        raise ValueError('Unknown location.')
    return sorted(set(ids))


def normalize_ranges(value, location_ids=frozenset()):
    """Sorted, merged ranges in minutes, each [start, end] or [start, end, [locationId, ...]]: available at
    any of those locations. location_ids are the coach's locations. Raises ValueError with a message for people."""
    if not isinstance(value, list) or len(value) > 96:
        raise ValueError(BAD_RANGES)
    ranges = []
    for item in value:
        if not isinstance(item, list) or len(item) not in (2, 3) or not is_int(item[0]) or not is_int(item[1]):
            raise ValueError(BAD_RANGES)
        start, end = item[0], item[1]
        places = normalize_places(item[2] if len(item) == 3 else None, location_ids)
        check_times(start, end)
        ranges.append((start, end, places))
    merged = []
    for start, end, places in sorted(ranges, key=lambda r: (r[0], r[1])):
        last = merged[-1] if merged else None
        if last and start <= last[1] and places == last[2]:
            last[1] = max(last[1], end)
        elif last and start < last[1]:
            raise ValueError("Times at different locations can't overlap.")
        else:
            merged.append([start, end, places])
    return [r if r[2] is not None else r[:2] for r in merged]


def normalize_weekly(value, location_ids=frozenset()):
    if not isinstance(value, dict) or not set(value) <= {str(d) for d in range(7)}:
        raise ValueError('Weekly hours must be keyed by weekday, "0" (Monday) to "6" (Sunday).')
    return {day: ranges for day, raw in sorted(value.items()) if (ranges := normalize_ranges(raw, location_ids))}


def normalize_days_off(value):
    if not isinstance(value, list) or not all(key in HOLIDAYS for key in value):
        raise ValueError('Unknown holiday.')
    # Chol HaMoed only counts along with its festival.
    return [key for key in HOLIDAYS if key in value and (key not in PART_OF or PART_OF[key] in value)]


def without_location(ranges, location_id):
    """The ranges with this location taken off. Times that were only there are removed."""
    result = []
    for r in ranges:
        if len(r) < 3:
            result.append(r)
        elif rest := [p for p in r[2] if p != location_id]:
            result.append([r[0], r[1], rest])
    return result


def subtract(ranges, busy):
    """The ranges with the busy [start, end] times taken out, keeping each range's location."""
    result = []
    for r in ranges:
        pieces = [list(r)]
        for b_start, b_end in busy:
            next_pieces = []
            for p in pieces:
                if b_end <= p[0] or b_start >= p[1]:
                    next_pieces.append(p)
                    continue
                if p[0] < b_start:
                    next_pieces.append([p[0], b_start, *p[2:]])
                if b_end < p[1]:
                    next_pieces.append([b_end, p[1], *p[2:]])
            pieces = next_pieces
        result.extend(pieces)
    return result


def schedule_for(coach):
    """The coach's weekly hours and holidays off, or an unsaved empty schedule if they haven't set any, in the time
    zone where they live."""
    return CoachSchedule.objects.filter(coach=coach).first() or CoachSchedule(coach=coach, timezone=coaching_timezone(coach))


def in_zone(day, minutes, zone, to_zone):
    """The time minutes after midnight on day in zone, which can be on a later date, as (date, minutes after midnight)
    in to_zone."""
    if zone == to_zone:
        return day + timedelta(days=minutes // DAY_MINUTES), minutes % DAY_MINUTES
    found = moment(day, minutes, zone).astimezone(ZoneInfo(to_zone))
    return found.date(), found.hour * 60 + found.minute


def on_schedule(day, start, end, zone, coach_zone):
    """A time from start to end on day in zone, as [(date, start, end)] in the coach's time zone: a piece for each
    date it's on there."""
    first, start = in_zone(day, start, zone, coach_zone)
    last, end = in_zone(day, end, zone, coach_zone)
    pieces = []
    while first < last:
        pieces.append((first, start, DAY_MINUTES))
        first, start = first + timedelta(days=1), 0
    # Ending at midnight takes nothing from the next date.
    if end > start or not pieces:
        pieces.append((last, start, end))
    return pieces


def coach_travel(coach, schedule):
    """{(from, to): minutes} between the coach's locations in use."""
    in_use = CoachLocation.objects.filter(coach=coach, archived=False).values_list('id', flat=True)
    return travel_times(schedule.travel, frozenset(in_use))


def located_busy(coach, first, last, coach_zone, people=None):
    """{date: [Stop]} from first to last: the events they work and the team events they run that aren't canceled (from
    when players arrive), in the coach's time zone, with where each is. A team event is at the coach's location with
    its place's name, if there is one."""
    # From early enough for events that started before first.
    around = (first - timedelta(days=MAX_EVENT_DAYS + 1), last + timedelta(days=1))
    named = {l.name.strip().lower(): l for l in CoachLocation.objects.filter(coach=coach, archived=False)}
    stops = defaultdict(list)
    worked = CoachEvent.objects.filter(CoachEvent.worked_by(coach), date__range=around, canceled_at__isnull=True)
    for event in worked.select_related('location', 'organization'):
        for day, starts, ends in on_schedule(event.date, event.start, event.end, event.zone(coach_zone), coach_zone):
            stops[day].append(Stop(starts, ends, event.location_id, event.location.name, event.title, f'event-{event.id}'))
    for event, _, runs in family_team_event_list(coach, family(coach) if people is None else people, *around):
        if not runs or event.canceled:
            continue
        title = f"{event.team.name}'s {event.title or event.get_kind_display().lower()}"
        busy_from = event.arrive if event.arrive is not None else event.start
        for day, starts, ends in on_schedule(event.date, busy_from, event.end, event.zone(), coach_zone):
            place = named.get(event.location_name.strip().lower())
            stops[day].append(Stop(
                starts, ends, place and place.pk, place.name if place else event.location_name, title, f'team-{event.id}'
            ))
    return stops


def travel_warning(coach, day, start, end, zone, location, leaving_out=None):
    """Why the coach can't get between an event at location from start to end on day (in zone) and their other events
    somewhere else, or None. leaving_out is the key of the event being changed, like "event-12"."""
    if location.pk is None:
        return None
    schedule = schedule_for(coach)
    travel = coach_travel(coach, schedule)
    if not travel:
        return None
    pieces = on_schedule(day, start, end, zone, schedule.timezone)
    busy = located_busy(coach, pieces[0][0], pieces[-1][0], schedule.timezone)
    for day, start, end in pieces:
        stops = [s for s in busy[day] if s.key != leaving_out]
        if warning := too_close(start, end, location.pk, stops, travel):
            return warning
    return None


def listed(pieces):
    """(date, scheduleTimes) for each date an event is on, from its pieces (see on_schedule)."""
    return [(day, {'start': starts, 'end': ends, 'day': i + 1, 'days': len(pieces)}) for i, (day, starts, ends) in enumerate(pieces)]


def calendar(coach, start, days):
    """[{date, ranges, holiday, changed, events, teamEvents, signedUp}] for each date from start, for this many days.
    changed says the coach set this date's hours themselves; override is the same, for phone apps from before it was
    renamed. events are the ones they work, canceled ones included: their own, and organizations' events they lead or
    help with (those have an organization). teamEvents are the practices, games, and other events of the teams they
    run, and of the teams they and their children play on, canceled ones included; youRun says which they run.
    signedUp are the events they and their children signed up for. Ranges are what's left after their events and
    their teams' events that aren't canceled; those times aren't available. Their own and their children's teams and
    sign-ups are only there to see: the coach decides whether they're free then. openRanges are the ranges with time
    taken out at each location to get there from their events somewhere else, and back (see scheduling/travel.py):
    when they can really be booked. travel is the time to get from each event to the next one somewhere else.

    Everything is in the coach's schedule's time zone. An event keeps its own times, and its scheduleTimes {start,
    end, day, days} (and arrive, for a team event) are its times on the date it's listed, in the coach's time zone. An
    event is listed on every date it's on there: one from 11 PM to 1 AM is on the first date from 11 PM to 1440 (day
    1 of 2), and on the next from 0 to 1 AM (day 2 of 2)."""
    end = start + timedelta(days=days - 1)
    schedule = schedule_for(coach)
    coach_zone = schedule.timezone
    holidays = days_off(schedule.days_off, start, end)
    changes = {c.date: c.ranges for c in DateChange.objects.filter(coach=coach, date__range=(start, end))}
    # Early enough for events still going from before start, and a day after, for events that move to another date
    # in the coach's time zone.
    around = (start - timedelta(days=MAX_EVENT_DAYS + 1), end + timedelta(days=1))
    events = defaultdict(list)
    team_events = defaultdict(list)
    busy = defaultdict(list)
    worked = CoachEvent.objects.filter(CoachEvent.worked_by(coach), date__range=around)
    for event in worked.select_related('location', 'organization', 'coach'):
        pieces = on_schedule(event.date, event.start, event.end, event.zone(coach_zone), coach_zone)
        for day, times in listed(pieces):
            events[day].append(event.to_json() | {'scheduleTimes': times})
        if not event.canceled:
            for piece in pieces:
                busy[piece[0]].append(piece[1:])
    people = family(coach)
    for event, players, runs in family_team_event_list(coach, people, *around):
        zone = event.zone()
        found = family_team_event_json(event, players, runs, coach)
        for day, times in listed(on_schedule(event.date, event.start, event.end, zone, coach_zone)):
            times['arrive'] = None
            if event.arrive is not None and times['day'] == 1:
                arrive_day, arrives = in_zone(event.date, event.arrive, zone, coach_zone)
                times['arrive'] = arrives if arrive_day == day else 0
            team_events[day].append(found | {'scheduleTimes': times})
        if runs and not event.canceled:
            # A team event takes the time from when players arrive.
            busy_from = event.arrive if event.arrive is not None else event.start
            for piece in on_schedule(event.date, busy_from, event.end, zone, coach_zone):
                busy[piece[0]].append(piece[1:])
    stops = located_busy(coach, start, end, coach_zone, people)
    travel = coach_travel(coach, schedule)
    signed_up = defaultdict(list)
    worked_ids = set(worked.values_list('pk', flat=True))
    for event, signups in family_signups(coach, people, *around):
        if event.pk in worked_ids:
            continue  # already in events
        found = signed_up_json(event, signups, coach)
        for day, times in listed(on_schedule(event.date, event.start, event.end, event.zone(), coach_zone)):
            signed_up[day].append(found | {'scheduleTimes': times})
    result = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        holiday = holidays.get(day)
        if day in changes:
            ranges = changes[day]
        elif holiday:
            ranges = []
        else:
            ranges = schedule.weekly.get(str(day.weekday()), [])
        free = subtract(ranges, busy[day])
        result.append({
            'date': day.isoformat(),
            'ranges': free,
            'openRanges': open_ranges(free, stops[day], travel),
            'travel': travel_between(stops[day], travel),
            'holiday': holiday,
            'changed': day in changes,
            'override': day in changes,
            'events': sorted(events[day], key=lambda e: e['scheduleTimes']['start']),
            'teamEvents': sorted(team_events[day], key=lambda e: e['scheduleTimes']['start']),
            'signedUp': sorted(signed_up[day], key=lambda e: e['scheduleTimes']['start']),
        })
    return result
