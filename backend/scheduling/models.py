from django.conf import settings
from django.db import models

from tracker.sports import BASKETBALL

# Schedule times are minutes after midnight, in the coach's own time zone: [[540, 720]] is 9 AM to noon.
# A range can name locations as a third item: [540, 720, [3, 5]] is 9 AM to noon at location 3 or 5.


class CoachSchedule(models.Model):
    """A coach's weekly hours, which repeat every week, and the holidays they take off."""

    coach = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='coach_schedule')
    timezone = models.CharField(max_length=64, default='America/Los_Angeles')
    # {"0": [[540, 720]], ...}: Monday is "0" and Sunday is "6".
    weekly = models.JSONField(default=dict)
    # Keys from scheduling.holidays.HOLIDAYS.
    days_off = models.JSONField(default=list)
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


class CoachLocation(models.Model):
    """A place a coach works. Removing one archives it, so events there keep their location."""

    coach = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='coaching_locations')
    name = models.CharField(max_length=100)
    address = models.CharField(max_length=200, blank=True)
    # The sport they coach there, from tracker/sports.py: one of the coach's sports.
    sport = models.CharField(max_length=20, default=BASKETBALL)
    archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    def to_json(self):
        return {'id': self.id, 'name': self.name, 'address': self.address, 'sport': self.sport, 'archived': self.archived}


class CoachEvent(models.Model):
    """Something a coach runs at a set time and place, like a skills clinic. It takes that time out of
    the hours they're open."""

    coach = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='coaching_events')
    title = models.CharField(max_length=120)
    # Optional, and unique across the site: the event's page is /event/<slug> instead of /events/<id>.
    # Always lowercase, see accounts.models.normalize_link_name. Coaches see it as the "Link name".
    slug = models.CharField(max_length=30, unique=True, null=True, blank=True)
    description = models.TextField(blank=True)
    date = models.DateField()
    # Minutes after midnight in the coach's time zone.
    start = models.PositiveSmallIntegerField()
    end = models.PositiveSmallIntegerField()
    location = models.ForeignKey(CoachLocation, on_delete=models.PROTECT, related_name='events')
    # How many people can come. None means no limit.
    capacity = models.PositiveSmallIntegerField(null=True, blank=True)
    # Spots held for people who aren't on EveryGameHQ.
    reserved = models.PositiveSmallIntegerField(default=0)
    # Ages allowed, on the event's date. Either can be left off.
    min_age = models.PositiveSmallIntegerField(null=True, blank=True)
    max_age = models.PositiveSmallIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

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
            'locationId': self.location_id,
            'locationName': self.location.name,
            'locationAddress': self.location.address,
            'capacity': self.capacity,
            'reserved': self.reserved,
            'minAge': self.min_age,
            'maxAge': self.max_age,
            'taken': taken,
            'available': available,
            'status': 'full' if available == 0 else 'open',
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
