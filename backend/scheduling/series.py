"""Repeating events: the dates a series is on, from what a form sends. Each date becomes an event of its own."""

from datetime import date, timedelta

from .models import EventSeries
from .times import DAY_MINUTES

# A series ends at most this long after its first date.
MAX_REPEAT_DAYS = 366


def parse_repeat(data, first, start, end):
    """(every, weekdays, until) from {every: 'day' or 'week', weekdays: [0-6], until: YYYY-MM-DD}, for an event on
    first from start to end, or None when data is empty. Raises ValueError."""
    if not data:
        return None
    if not isinstance(data, dict) or data.get('every') not in EventSeries.Every.values:
        raise ValueError('Choose to repeat it every day or every week.')
    every = data['every']
    weekdays = []
    if every == EventSeries.Every.WEEK:
        raw = data.get('weekdays') or []
        if not isinstance(raw, list) or not all(isinstance(d, int) and not isinstance(d, bool) and 0 <= d <= 6 for d in raw):
            raise ValueError('Choose the days of the week it repeats on.')
        # Always on its first date's weekday.
        weekdays = sorted(set(raw) | {first.weekday()})
    try:
        until = date.fromisoformat(data.get('until'))
    except (TypeError, ValueError):
        until = None
    if until is None or until <= first:
        raise ValueError('Repeat it until a date after the first one.')
    if until > first + timedelta(days=MAX_REPEAT_DAYS):
        raise ValueError('Repeat it for a year at most.')
    dates = series_dates(first, every, weekdays, until)
    gaps = [b - a for a, b in zip(dates, dates[1:])]
    if gaps and min(gaps).days * DAY_MINUTES < end - start:
        raise ValueError('It would run into the next time it repeats. Make it shorter, or repeat it less often.')
    return every, weekdays, until


def series_dates(first, every, weekdays, until):
    """The dates from first through until that a series is on."""
    dates = []
    day = first
    while day <= until:
        if every == EventSeries.Every.DAY or day.weekday() in weekdays:
            dates.append(day)
        day += timedelta(days=1)
    return dates


# Which events in a series a change or cancellation is for: just the one, it and the ones after, or all of them.
APPLY = ('one', 'following', 'all')


def series_targets(event, apply):
    """The events a change to event is for, soonest first: just it, or for apply "following" or "all", the ones in its
    series from its date on, or all of them, that haven't started or been canceled."""
    if apply == 'one' or event.series_id is None:
        return [event]
    found = event.series.events()
    if apply == 'following':
        found = found.filter(date__gte=event.date)
    targets = [e for e in found if e.pk == event.pk or not (e.canceled or e.started())]
    return targets or [event]


def runs_into_each_other(events):
    """Whether any of these events, soonest first, runs into the next."""
    return any((b.date - a.date).days * DAY_MINUTES < a.end - a.start for a, b in zip(events, events[1:]))


def shifted(weekdays, days):
    return sorted((d + days) % 7 for d in weekdays)


def change_series(event, changed, apply, moved):
    """After a change to changed (soonest first), event and others in its series: moves the series' weekdays and end
    by moved days. Changing the ones from a later event on splits them into a series of their own, which changed
    then has."""
    series = event.series
    if series is None or len(changed) < 2:
        return
    found = series.events()
    first_date = found.values_list('date', flat=True).first()
    old_date = changed[0].date - moved
    if apply == 'following' and old_date > first_date:
        new = EventSeries.objects.create(
            every=series.every, weekdays=shifted(series.weekdays, moved.days), until=series.until + moved, signup=series.signup
        )
        ids = [e.pk for e in changed]
        found.filter(date__gte=old_date).exclude(pk__in=ids).update(series=new)
        found.filter(pk__in=ids).update(series=new)
        series.until = series.events().order_by('-date').values_list('date', flat=True).first() or series.until
        series.save()
        for e in changed:
            e.series = new
    elif moved:
        series.weekdays = shifted(series.weekdays, moved.days)
        series.until += moved
        series.save()
