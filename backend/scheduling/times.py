"""When events happen. An event's times are minutes after midnight on its date, where it happens: 11 PM to 1 AM is
1380 to 1500, and one that runs for days ends later still, up to MAX_EVENT_DAYS after its date."""

from datetime import datetime, time, timedelta
from itertools import islice
from zoneinfo import ZoneInfo

from django.utils import timezone

DAY_MINUTES = 24 * 60
# The longest an event can be. An event that started up to this long ago may still be going.
MAX_EVENT_DAYS = 14


def moment(day, minutes, zone):
    """The moment minutes after midnight on day, in zone."""
    return datetime.combine(day, time(), tzinfo=ZoneInfo(zone)) + timedelta(minutes=minutes)


def clock(minutes):
    """Like 5:30 PM."""
    hour, minute = divmod(minutes % DAY_MINUTES, 60)
    return f'{hour % 12 or 12}:{minute:02} {"AM" if hour < 12 else "PM"}'


def check_event_times(start, end):
    """Raises ValueError unless an event's start is on its date and its end is after it, within MAX_EVENT_DAYS."""
    if not 0 <= start < DAY_MINUTES or end <= start:
        raise ValueError('It has to end after it starts.')
    if end - start > MAX_EVENT_DAYS * DAY_MINUTES:
        raise ValueError(f'An event can be at most {MAX_EVENT_DAYS} days long. For longer, add it more than once.')


class EventTimes:
    """For events with date, start, end, and zone(): when they start and end."""

    def starts_at(self):
        return moment(self.date, self.start, self.zone())

    def ends_at(self):
        return moment(self.date, self.end, self.zone())

    def last_date(self):
        """The last date it's on, where it happens. Ending at midnight doesn't count as being on the next."""
        return self.date + timedelta(days=(self.end - 1) // DAY_MINUTES)

    def started(self):
        return self.starts_at() <= timezone.now()

    def over(self):
        return self.ends_at() <= timezone.now()


def upcoming(events, limit=None):
    """The events in a queryset that haven't ended yet, in its order: ones still going and ones to come."""
    # Wide enough for an event that started MAX_EVENT_DAYS ago anywhere in the world.
    since = timezone.now().date() - timedelta(days=MAX_EVENT_DAYS + 1)
    return list(islice((e for e in events.filter(date__gte=since) if not e.over()), limit))


def past(events, limit=None):
    """The events in a queryset that have ended, in its order."""
    # Wide enough for an event that ended today anywhere in the world.
    until = timezone.now().date() + timedelta(days=1)
    return list(islice((e for e in events.filter(date__lte=until) if e.over()), limit))
