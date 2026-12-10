"""Travel time between a coach's locations, which they type in: their free hours leave room to get from one location
to the next, and the calendar shows the time it takes."""

from collections import namedtuple

DAY_MINUTES = 24 * 60
MAX_TRAVEL = 8 * 60

# Something that takes the coach's time on a date, and where: start and end are minutes after midnight in the coach's
# time zone, location the id of one of their locations (None when it isn't one), place its name, and key like
# "event-12" or "team-5".
Stop = namedtuple('Stop', 'start end location place title key')


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def normalize_travel(value, location_ids):
    """Travel times from a list of [locationId, locationId, minutes], as [smaller id, larger id, minutes] sorted.
    It takes as long either way. Zero minutes are left out. Raises ValueError with a message for people."""
    if not isinstance(value, list) or len(value) > 500:
        raise ValueError('Travel times must be a list of [locationId, locationId, minutes].')
    found = {}
    for item in value:
        if not isinstance(item, list) or len(item) != 3 or not all(is_int(n) for n in item):
            raise ValueError('Travel times must be a list of [locationId, locationId, minutes].')
        a, b, minutes = item
        if a == b or not {a, b} <= location_ids:
            raise ValueError('Travel times must be between two of your locations.')
        if not 0 <= minutes <= MAX_TRAVEL or minutes % 5:
            raise ValueError(f'Travel times must be in 5-minute steps, up to {MAX_TRAVEL // 60} hours.')
        found[(min(a, b), max(a, b))] = minutes
    return [[a, b, minutes] for (a, b), minutes in sorted(found.items()) if minutes]


def travel_times(saved, location_ids):
    """{(from, to): minutes} both ways, for the coach's locations that are still in use."""
    times = {}
    for a, b, minutes in saved:
        if a in location_ids and b in location_ids:
            times[(a, b)] = times[(b, a)] = minutes
    return times


def open_ranges(ranges, stops, travel):
    """The free ranges with time taken out at each location for getting there from the coach's events somewhere else,
    and from there to the next one. Ranges at any location stay as they are, since where they'd come from isn't
    known."""
    result = []
    for r in ranges:
        start, end = r[0], r[1]
        places = r[2] if len(r) > 2 else None
        if not places:
            result.append(list(r))
            continue
        # The times each place can't be used.
        blocked = {
            p: [(s.start - m, s.end + m) for s in stops if s.location not in (None, p) and (m := travel.get((p, s.location)))]
            for p in places
        }
        cuts = sorted({start, end, *(t for spans in blocked.values() for span in spans for t in span if start < t < end)})
        for a, b in zip(cuts, cuts[1:]):
            free = [p for p in places if not any(s < b and a < e for s, e in blocked[p])]
            if not free:
                continue
            if result and result[-1][1] == a and result[-1][2:] == [free]:
                result[-1][1] = b
            else:
                result.append([a, b, free])
    return result


def travel_between(stops, travel):
    """[{start, end, minutes, fromId, toId, tooClose}]: the time to get from each of the coach's events to the next one
    somewhere else, from when the first ends. tooClose says the next one starts before they'd get there."""
    ordered = sorted((s for s in stops if s.location is not None), key=lambda s: (s.start, s.end))
    blocks = []
    for first, second in zip(ordered, ordered[1:]):
        minutes = travel.get((first.location, second.location))
        if first.location != second.location and minutes:
            blocks.append({
                'start': first.end,
                'end': min(DAY_MINUTES, first.end + minutes),
                'minutes': minutes,
                'fromId': first.location,
                'toId': second.location,
                'tooClose': first.end + minutes > second.start,
            })
    return blocks


def clock(minutes):
    """Like 2:30 PM."""
    hour, minute = divmod(minutes % DAY_MINUTES, 60)
    return f'{hour % 12 or 12}:{minute:02d} {"AM" if hour < 12 else "PM"}'


def too_close(start, end, location, stops, travel):
    """Why something at location from start to end is too close to the coach's events somewhere else to get between
    them, or None."""
    for stop in sorted(stops, key=lambda s: s.start):
        minutes = travel.get((location, stop.location))
        if not minutes or stop.location in (None, location):
            continue
        if stop.end <= start < stop.end + minutes:
            return (f'{stop.title} at {stop.place} ends at {clock(stop.end)}, and getting from there takes {minutes} '
                    f'minutes.')
        if end <= stop.start < end + minutes:
            return (f'{stop.title} at {stop.place} starts at {clock(stop.start)}, and getting there takes {minutes} '
                    f'minutes.')
    return None
