from django.conf import settings
from django.db import models

from accounts.models import DEFAULT_TIMEZONE
from tracker.sports import BASKETBALL

from .times import EventTimes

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


def default_sports():
    return [BASKETBALL]


# The colors locations are given, in this order. Greens come last, since "any location" is green.
LOCATION_COLORS = ['#2a78d6', '#eb6834', '#eda100', '#e87ba4', '#6250d6', '#e34948', '#1baf7a', '#008300']


class CoachLocation(models.Model):
    """A place a coach works, or one of an organization's, like its gym, for its events. Removing one archives it,
    so events there keep their location."""

    # Exactly one of these.
    coach = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name='coaching_locations',
    )
    organization = models.ForeignKey(
        'organizations.Organization', on_delete=models.CASCADE, null=True, blank=True, related_name='locations',
    )
    name = models.CharField(max_length=100)
    address = models.CharField(max_length=200, blank=True)
    # Where the address is on the map, when it was picked from Google Maps' suggestions. Address suggestions favor
    # places near someone's locations (see scheduling/places.py). Cleared when the address is typed in instead.
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    # The sports they coach there, from tracker/sports.py, like ["basketball", "soccer"]: at least one. Its hours are
    # for all of them. Each of its events is for one of them (CoachEvent.sport).
    sports = models.JSONField(default=default_sports)
    # How its times show on the coach's hours, like #2a78d6. The coach can change it.
    color = models.CharField(max_length=7, blank=True)
    archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(coach__isnull=False, organization__isnull=True)
                | models.Q(coach__isnull=True, organization__isnull=False),
                name='location_has_one_owner',
            ),
        ]

    def __str__(self):
        return self.name

    def to_json(self):
        return {
            'id': self.id, 'name': self.name, 'address': self.address, 'sports': self.sports, 'color': self.color,
            'archived': self.archived,
        }

    @staticmethod
    def next_color(coach=None, organization=None):
        """The first color none of the coach's (or organization's) locations use, or after all of them, the next in
        turn."""
        found = CoachLocation.objects.filter(archived=False, **({'organization': organization} if organization else {'coach': coach}))
        used = set(found.values_list('color', flat=True))
        unused = [c for c in LOCATION_COLORS if c not in used]
        return unused[0] if unused else LOCATION_COLORS[found.count() % len(LOCATION_COLORS)]


class CoachEvent(EventTimes, models.Model):
    """Something a coach runs at a set time and place, like a skills clinic. It takes that time out of
    the hours they're open. Once anyone has signed up, it's canceled rather than deleted, so everyone who was going
    can see it, and the coach keeps the list for refunds. An organization's event, like a club's summer camp, is
    run by its admins too, and takes the time of every coach working it."""

    # The coach running it. For an organization's event, the lead coach.
    coach = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='coaching_events')
    organization = models.ForeignKey(
        'organizations.Organization', on_delete=models.PROTECT, null=True, blank=True, related_name='events',
    )
    # The organization's other coaches working it.
    other_coaches = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name='coaching_events_helped')
    title = models.CharField(max_length=120)
    # Optional, and unique across the site: the event's page is /event/<slug> instead of /events/<id>.
    # Always lowercase, see accounts.models.normalize_link_name. Coaches see it as the "Link name".
    slug = models.CharField(max_length=30, unique=True, null=True, blank=True)
    description = models.TextField(blank=True)
    date = models.DateField()
    # Minutes after midnight on its date where it happens, in its time zone. The end can be on a later date: 1500 is
    # 1 AM the next day. See scheduling/times.py.
    start = models.PositiveSmallIntegerField()
    end = models.PositiveSmallIntegerField()
    location = models.ForeignKey(CoachLocation, on_delete=models.PROTECT, related_name='events')
    # What it's for: one of its location's sports when it was made or last changed. Taking that sport off the
    # location later doesn't change it.
    sport = models.CharField(max_length=20, default=BASKETBALL)
    # Where it happens, like America/Chicago. Set when it's made, from the organization's time zone, or for a coach's
    # own event, the coach's, unless it's somewhere else; changing theirs later doesn't move it.
    timezone = models.CharField(max_length=64, blank=True)
    # The series it was added in, to repeat.
    series = models.ForeignKey('EventSeries', on_delete=models.SET_NULL, null=True, blank=True, related_name='coach_events')
    # How many people can come. None means no limit.
    capacity = models.PositiveSmallIntegerField(null=True, blank=True)
    # Spots held for people who aren't on EveryGameHQ.
    reserved = models.PositiveSmallIntegerField(default=0)
    # Ages allowed, on the event's date. Either can be left off.
    min_age = models.PositiveSmallIntegerField(null=True, blank=True)
    max_age = models.PositiveSmallIntegerField(null=True, blank=True)
    # What it costs each person, in cents (US dollars), to show families; payment happens outside EveryGameHQ. For one
    # in a series, it's for each date. None shows no price.
    price = models.PositiveIntegerField(null=True, blank=True)
    # With a price of 0: whether its page says "Free", rather than nothing.
    show_free = models.BooleanField(default=False)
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

    def save(self, *args, **kwargs):
        if not self.timezone:
            self.timezone = self.zone()
        super().save(*args, **kwargs)

    def zone(self, coach_zone=None):
        """The time zone its times are in, or for one not saved yet, the one it will get. coach_zone is its coach's,
        when it's already known."""
        if self.timezone:
            return self.timezone
        if self.organization_id:
            return self.organization.timezone
        return coach_zone or coaching_timezone(self.coach)

    @staticmethod
    def worked_by(coach):
        """A filter for the events a coach works: their own, and their organizations' events they lead or help with."""
        helping = CoachEvent.other_coaches.through.objects.filter(user=coach).values('coachevent_id')
        return models.Q(coach=coach) | models.Q(pk__in=helping)

    def runs(self, user):
        """Whether user can change, cancel, and delete it, and manage who's signed up: its coach, or for an
        organization's event, the organization's admins."""
        if not user.is_authenticated:
            return False
        if self.organization_id:
            return self.organization.is_admin(user)
        return user.id == self.coach_id

    def works(self, user):
        """Whether user is one of the coaches working it."""
        return user.is_authenticated and (user.id == self.coach_id or self.other_coaches.filter(pk=user.pk).exists())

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
            'end': self.end,
            'timezone': self.zone(),
            'locationName': self.location.name,
            'path': self.page_path(),
            'coachName': self.coach.full_name or 'Your coach',
            'organizationName': self.organization.name if self.organization_id else None,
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
            'sport': self.sport,
            'capacity': self.capacity,
            'reserved': self.reserved,
            'minAge': self.min_age,
            'maxAge': self.max_age,
            # In cents, for each person (and each date of a series), or null for none shown.
            'price': self.price,
            'showFree': self.show_free,
            'taken': taken,
            'available': available,
            'status': 'canceled' if self.canceled else 'full' if available == 0 else 'open',
            'canceled': self.canceled,
            'canceledAt': round(self.canceled_at.timestamp() * 1000) if self.canceled else None,
            'signupUrl': f'{settings.WEB_APP_URL}{self.page_path()}' if settings.WEB_APP_URL else None,
            # The series it was added in, to repeat: {id, every, weekdays, until, signup}.
            'series': self.series.to_json() if self.series_id else None,
        } | self.organization_json()

    def organization_json(self):
        """For an organization's event: the organization, and the coaches working it."""
        if not self.organization_id:
            return {'organization': None}
        from accounts.models import public_json

        org = self.organization
        return {
            'organization': {'id': org.id, 'slug': org.slug, 'name': org.name},
            'coach': public_json(self.coach),
            'otherCoaches': [public_json(u) for u in self.other_coaches.all()],
        }


class EventSignup(models.Model):
    """Someone going to an event. A parent or guardian signs up a youth player."""

    event = models.ForeignKey(CoachEvent, on_delete=models.CASCADE, related_name='signups')
    person = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='event_signups')
    signed_up_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    # When whoever runs the event marked them paid. Payment happens outside EveryGameHQ.
    paid_at = models.DateTimeField(null=True, blank=True)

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
            'paid': self.paid_at is not None,
        }


class CanceledSignup(models.Model):
    """A sign-up someone canceled, or whoever runs the event removed: who it was for, and when they signed up and
    canceled, so the coach can decide on refunds. The sign-up itself is deleted, freeing the spot."""

    event = models.ForeignKey(CoachEvent, on_delete=models.CASCADE, related_name='canceled_signups')
    person = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    signed_up_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    signed_up_at = models.DateTimeField()
    canceled_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    canceled_at = models.DateTimeField(auto_now_add=True)
    # Whoever ran the event took them off the list, rather than their family canceling.
    removed = models.BooleanField(default=False)
    # When they'd been marked paid, if they had, for deciding on refunds.
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-canceled_at', '-id']

    def __str__(self):
        return f'{self.person} canceled {self.event}'

    def to_json(self, viewer=None):
        """byYou: viewer is who canceled it."""
        return {
            'id': self.id,
            'personId': self.person_id,
            'name': self.person.full_name or 'No name',
            'signedUpBy': self.signed_up_by.full_name or 'No name',
            'signedUpAt': round(self.signed_up_at.timestamp() * 1000),
            'canceledBy': self.canceled_by.full_name or 'No name',
            'removed': self.removed,
            'paid': self.paid_at is not None,
            'byYou': viewer is not None and self.canceled_by_id == viewer.id,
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


class CalendarFeedFetch(models.Model):
    """One time a calendar app (or anything else) asked for a calendar feed, including links that no longer work.
    Kept for 30 days (FETCHES_KEPT_DAYS), for checking feeds work and how often each app checks them."""

    FETCHES_KEPT_DAYS = 30

    class App(models.TextChoices):
        GOOGLE = 'google', 'Google Calendar'
        APPLE = 'apple', 'Apple Calendar'
        OUTLOOK = 'outlook', 'Outlook'
        OTHER = 'other', 'Other'

    fetched_at = models.DateTimeField(auto_now_add=True, db_index=True)
    # Whose feed it was. Blank when the link didn't work: replaced, turned off, or never real.
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    # The link it was for, while that link still works. Blank once it's replaced.
    feed = models.ForeignKey(CalendarFeed, on_delete=models.SET_NULL, null=True, blank=True, related_name='fetches')
    # The start of the link's secret, enough to match fetches of the same link without keeping the whole of it.
    token_start = models.CharField(max_length=8)
    found = models.BooleanField()
    app = models.CharField(max_length=10, choices=App.choices)
    user_agent = models.CharField(max_length=500, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    # How many events the feed had. Blank when the link didn't work.
    events = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        ordering = ['-fetched_at']
        indexes = [models.Index(fields=['feed', 'app', 'fetched_at'])]

    def __str__(self):
        return f'{self.get_app_display()} fetch at {self.fetched_at:%Y-%m-%d %H:%M}'

    @staticmethod
    def app_of(user_agent):
        """Which calendar app it was, from how it names itself."""
        agent = user_agent.lower()
        if 'google' in agent:
            return CalendarFeedFetch.App.GOOGLE
        # Apple's calendar fetchers name the system and themselves, like "iOS/18.1 (22B83) dataaccessd/1.0" or
        # "macOS/15.1 (24B83) CalendarAgent/1000".
        if any(name in agent for name in ('dataaccessd', 'calendaragent', 'ios/', 'macos/')):
            return CalendarFeedFetch.App.APPLE
        if any(name in agent for name in ('outlook', 'microsoft', 'exchange')):
            return CalendarFeedFetch.App.OUTLOOK
        return CalendarFeedFetch.App.OTHER


class TravelEstimate(models.Model):
    """Google Maps' driving time between two addresses, kept so each pair is only asked about once. The addresses are
    as scheduling.directions.address_key has them, the smaller first; it takes as long either way. seconds is Google's
    time, as it gave it (directions.rounded makes it a suggestion), or None when Google found no route."""

    origin = models.CharField(max_length=200)
    destination = models.CharField(max_length=200)
    seconds = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['origin', 'destination'], name='one_estimate_per_pair')]

    def __str__(self):
        return f'{self.origin} to {self.destination}: {self.seconds} seconds'


class EventSeries(models.Model):
    """Events added together to repeat: every day, or every week on some weekdays, through a date. Each date is an
    event of its own, which can be changed or canceled apart from the rest. See scheduling/series.py."""

    class Every(models.TextChoices):
        DAY = 'day', 'Every day'
        WEEK = 'week', 'Every week'

    class Signup(models.TextChoices):
        EACH = 'each', 'Each date on its own'
        ALL = 'all', 'The whole series at once'

    every = models.CharField(max_length=4, choices=Every.choices)
    # For every week: the weekdays it's on, 0 (Monday) to 6 (Sunday).
    weekdays = models.JSONField(default=list)
    until = models.DateField()
    # For coach events: whether people sign up for each date, like a weekly clinic, or for every date at once, like a
    # camp. See scheduling/views.py sign_up.
    signup = models.CharField(max_length=4, choices=Signup.choices, default=Signup.EACH)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.get_every_display()} {self.weekdays or ""} until {self.until}'

    def to_json(self):
        return {'id': self.id, 'every': self.every, 'weekdays': self.weekdays, 'until': self.until.isoformat(), 'signup': self.signup}

    def events(self):
        """Its events, soonest first: a team's, or a coach's."""
        found = self.coach_events.all()
        return (found if found.exists() else self.team_events.all()).order_by('date', 'start')
