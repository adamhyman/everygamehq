from django.conf import settings
from django.db import models

from accounts.models import DEFAULT_TIMEZONE
from tracker.sports import BASKETBALL

# Schedule times are minutes after midnight, in the coach's own time zone: [[540, 720]] is 9 AM to noon.
# A range can name locations as a third item: [540, 720, [3, 5]] is 9 AM to noon at location 3 or 5.


def coaching_timezone(coach):
    """Where a coach coaches: their schedule's time zone, or before they've saved one, where they live. The default
    for their events and new teams."""
    saved = CoachSchedule.objects.filter(coach=coach).values_list('timezone', flat=True).first()
    return saved or coach.timezone or DEFAULT_TIMEZONE


class CoachSchedule(models.Model):
    """A coach's weekly hours, which repeat every week, and the holidays they take off."""

    coach = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='coach_schedule')
    timezone = models.CharField(max_length=64, default=DEFAULT_TIMEZONE)
    # {"0": [[540, 720]], ...}: Monday is "0" and Sunday is "6".
    weekly = models.JSONField(default=dict)
    # Keys from scheduling.holidays.HOLIDAYS.
    days_off = models.JSONField(default=list)
    # Minutes to get between two of their locations, either way: [[locationId, locationId, minutes], ...] with the
    # smaller id first. See scheduling/travel.py.
    travel = models.JSONField(default=list)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Schedule for {self.coach}'


class DateChange(models.Model):
    """A coach's hours on one date, in place of their weekly hours and any holiday. No ranges means unavailable."""

    coach = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    date = models.DateField()
    ranges = models.JSONField(default=list)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['coach', 'date'], name='unique_date_change')]

    def __str__(self):
        return f'{self.coach} on {self.date}'


# The colors locations are given, in this order. Greens come last, since "any location" is green.
LOCATION_COLORS = ['#2a78d6', '#eb6834', '#eda100', '#e87ba4', '#6250d6', '#e34948', '#1baf7a', '#008300']


class CoachLocation(models.Model):
    """A place a coach works. Removing one archives it, so events there keep their location."""

    coach = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='coaching_locations')
    name = models.CharField(max_length=100)
    address = models.CharField(max_length=200, blank=True)
    # The sport they coach there, from tracker/sports.py: one of the coach's sports.
    sport = models.CharField(max_length=20, default=BASKETBALL)
    # How its times show on the coach's hours, like #2a78d6. The coach can change it.
    color = models.CharField(max_length=7, blank=True)
    archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    def to_json(self):
        return {
            'id': self.id, 'name': self.name, 'address': self.address, 'sport': self.sport, 'color': self.color,
            'archived': self.archived,
        }

    @staticmethod
    def next_color(coach):
        """The first color none of the coach's locations use, or after all of them, the next in turn."""
        found = CoachLocation.objects.filter(coach=coach, archived=False)
        used = set(found.values_list('color', flat=True))
        unused = [c for c in LOCATION_COLORS if c not in used]
        return unused[0] if unused else LOCATION_COLORS[found.count() % len(LOCATION_COLORS)]


class CoachEvent(models.Model):
    """Something a coach runs at a set time and place, like a skills clinic. It takes that time out of
    the hours they're open. Once anyone has signed up, it's canceled rather than deleted, so everyone who was going
    can see it, and the coach keeps the list for refunds."""

    coach = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='coaching_events')
    title = models.CharField(max_length=120)
    # Optional, and unique across the site: the event's page is /event/<slug> instead of /events/<id>.
    # Always lowercase, see accounts.models.normalize_link_name. Coaches see it as the "Link name".
    slug = models.CharField(max_length=30, unique=True, null=True, blank=True)
    description = models.TextField(blank=True)
    date = models.DateField()
    # Minutes after midnight where it happens: in its own time zone, or the coach's.
    start = models.PositiveSmallIntegerField()
    end = models.PositiveSmallIntegerField()
    location = models.ForeignKey(CoachLocation, on_delete=models.PROTECT, related_name='events')
    # Only for an event somewhere else, like a camp in another state. Blank means the coach's own time zone.
    timezone = models.CharField(max_length=64, blank=True)
    # How many people can come. None means no limit.
    capacity = models.PositiveSmallIntegerField(null=True, blank=True)
    # Spots held for people who aren't on EveryGameHQ.
    reserved = models.PositiveSmallIntegerField(default=0)
    # Ages allowed, on the event's date. Either can be left off.
    min_age = models.PositiveSmallIntegerField(null=True, blank=True)
    max_age = models.PositiveSmallIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # When the coach canceled it. A canceled event stays on calendars, marked canceled, and takes none of their time.
    canceled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['date', 'start']

    def __str__(self):
        return f'{self.title} on {self.date}'

    def clean(self):
        from django.core.exceptions import ValidationError

        from accounts.models import link_name_taken, normalize_link_name

        try:
            self.slug = normalize_link_name(self.slug, 'Link names')
        except ValidationError as e:
            raise ValidationError({'slug': e.messages})
        if link_name_taken(self.slug, exclude=self):
            raise ValidationError({'slug': 'That link name is taken.'})

    def page_path(self):
        """The event's page on the website. /events/<id> keeps working after a link name is added."""
        return f'/event/{self.slug}' if self.slug else f'/events/{self.id}'

    def available(self, taken):
        """Spots left with this many signups, or None when there's no limit."""
        return None if self.capacity is None else max(0, self.capacity - self.reserved - taken)

    def zone(self):
        """The time zone its times are in."""
        return self.timezone or coaching_timezone(self.coach)

    @property
    def canceled(self):
        return self.canceled_at is not None

    def notice_json(self):
        """The event, as a notification about it shows it."""
        return {
            'id': self.id,
            'title': self.title,
            'date': self.date.isoformat(),
            'start': self.start,
            'timezone': self.zone(),
            'path': self.page_path(),
            'coachName': self.coach.full_name or 'Your coach',
        }

    def to_json(self, taken=None):
        if taken is None:
            taken = self.signups.count()
        available = self.available(taken)
        return {
            'id': self.id,
            'title': self.title,
            'slug': self.slug,
            'description': self.description,
            'date': self.date.isoformat(),
            'start': self.start,
            'end': self.end,
            'timezone': self.zone(),
            'locationId': self.location_id,
            'locationName': self.location.name,
            'locationAddress': self.location.address,
            'capacity': self.capacity,
            'reserved': self.reserved,
            'minAge': self.min_age,
            'maxAge': self.max_age,
            'taken': taken,
            'available': available,
            'status': 'canceled' if self.canceled else 'full' if available == 0 else 'open',
            'canceled': self.canceled,
            'canceledAt': round(self.canceled_at.timestamp() * 1000) if self.canceled else None,
            'signupUrl': f'{settings.WEB_APP_URL}{self.page_path()}' if settings.WEB_APP_URL else None,
        }


class EventSignup(models.Model):
    """Someone going to an event. A parent or coach can sign up a youth player they manage."""

    event = models.ForeignKey(CoachEvent, on_delete=models.CASCADE, related_name='signups')
    person = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='event_signups')
    signed_up_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']
        constraints = [models.UniqueConstraint(fields=['event', 'person'], name='unique_event_signup')]

    def __str__(self):
        return f'{self.person} at {self.event}'

    def to_json(self):
        return {
            'id': self.id,
            'personId': self.person_id,
            'name': self.person.full_name or 'No name',
            'signedUpBy': self.signed_up_by.full_name or 'No name',
        }


class CanceledSignup(models.Model):
    """A sign-up someone canceled, or the coach removed: who it was for, and when they signed up and canceled, so the
    coach can decide on refunds. The sign-up itself is deleted, freeing the spot."""

    event = models.ForeignKey(CoachEvent, on_delete=models.CASCADE, related_name='canceled_signups')
    person = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    signed_up_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    signed_up_at = models.DateTimeField()
    canceled_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    canceled_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-canceled_at', '-id']

    def __str__(self):
        return f'{self.person} canceled {self.event}'

    def to_json(self):
        return {
            'id': self.id,
            'personId': self.person_id,
            'name': self.person.full_name or 'No name',
            'signedUpBy': self.signed_up_by.full_name or 'No name',
            'signedUpAt': round(self.signed_up_at.timestamp() * 1000),
            'canceledBy': self.canceled_by.full_name or 'No name',
            # The coach took them off the list, rather than their family canceling.
            'byCoach': self.canceled_by_id == self.event.coach_id,
            'canceledAt': round(self.canceled_at.timestamp() * 1000),
        }


class CalendarFeed(models.Model):
    """A person's calendar feed: a secret link that calendar apps like Google and Apple Calendar subscribe to. It
    can't log in, so anyone with the link sees the schedule. Making a new one stops the old link working."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='calendar_feed')
    token = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # When a calendar app last fetched it, so people can tell it's working.
    last_fetched_at = models.DateTimeField(null=True, blank=True)
    # Whether each event's title starts with its sport's emoji, like 🏀 for basketball.
    sport_emoji = models.BooleanField(default=False)

    def __str__(self):
        return f'Calendar feed for {self.user}'

    @classmethod
    def reset(cls, user):
        """Stops the person's feed link from working. Asking for it again makes a new one."""
        cls.objects.filter(user=user).delete()
