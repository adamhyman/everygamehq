"""Works out when (and where) a coach is available on each date."""

from collections import defaultdict
from datetime import timedelta

from teams.models import TeamEvent

from .holidays import HOLIDAYS, PART_OF, days_off
from .models import CoachEvent, CoachSchedule, DateChange, coaching_timezone

DAY_MINUTES = 24 * 60
STEP = 15  # times are on quarter hours

BAD_RANGES = 'Times must be a list of [start, end] or [start, end, [locationId, ...]].'


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def check_times(start, end):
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


def calendar(coach, start, days):
    """[{date, ranges, holiday, changed, events, teamEvents}] for each date from start, for this many days. changed
    says the coach set this date's hours themselves; override is the same, for phone apps from before it was renamed.
    teamEvents are the practices, games, and other events of the teams they run. Ranges are what's left after
    events and team events; their times aren't available."""
    end = start + timedelta(days=days - 1)
    schedule = schedule_for(coach)
    holidays = days_off(schedule.days_off, start, end)
    changes = {c.date: c.ranges for c in DateChange.objects.filter(coach=coach, date__range=(start, end))}
    events = defaultdict(list)
    for event in CoachEvent.objects.filter(coach=coach, date__range=(start, end)).select_related('location'):
        events[event.date].append(event)
    team_events = defaultdict(list)
    for event in TeamEvent.objects.filter(
        team__staff__user=coach, date__range=(start, end), canceled=False,
    ).select_related('team').distinct():
        team_events[event.date].append(event)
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
        result.append({
            'date': day.isoformat(),
            # A team event takes the time from when players arrive.
            'ranges': subtract(ranges, [
                *[(e.start, e.end) for e in events[day]],
                *[(e.arrive if e.arrive is not None else e.start, e.end) for e in team_events[day]],
            ]),
            'holiday': holiday,
            'changed': day in changes,
            'override': day in changes,
            'events': [e.to_json() for e in events[day]],
            'teamEvents': [e.calendar_json() for e in team_events[day]],
        })
    return result
