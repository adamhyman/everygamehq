"""Leagues, their seasons, and each season's divisions. EveryGameHQ staff make leagues in the Django admin, for an
organization, and choose their admins; a league's admins, and its organization's, run everything else on the
website."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import DEFAULT_TIMEZONE, link_name_taken, normalize_link_name, public_json
from accounts.photos import Photo
from tracker.sports import BASKETBALL, SPORTS

# What a division's range can be, for each way of dividing players. Grade 0 is kindergarten.
DIVISION_LIMITS = {'age': (1, 99), 'birth_year': (1900, 2100), 'grade': (0, 12)}


class League(models.Model):
    """A league in one sport. One in any sport but basketball is a beta league: only coaches with the multi-sport
    beta can coach in it, though any family can sign up."""

    class TeamMode(models.TextChoices):
        # Players sign up with the league, and its admins make the teams and place them.
        LEAGUE_TEAMS = 'league_teams', 'The league makes the teams'
        # Coaches' own teams ask to join, with their rosters, and the league's admins say yes or no.
        APPLICATIONS = 'applications', 'Teams apply to join'

    # How a season divides players into divisions. Each season picks its own (Season.division_method).
    class DivisionMethod(models.TextChoices):
        AGE = 'age', 'Age on a cutoff date'
        BIRTH_YEAR = 'birth_year', 'Birth year'
        GRADE = 'grade', 'School grade'

    class Gender(models.TextChoices):
        MALE = 'male', 'Boys or men only'
        FEMALE = 'female', 'Girls or women only'
        COED = 'coed', 'Coed'

    organization = models.ForeignKey('organizations.Organization', on_delete=models.PROTECT, related_name='leagues')
    name = models.CharField(max_length=120)
    # Its page on the website is /league/<slug>. Same rules as usernames.
    slug = models.CharField(max_length=30, unique=True)
    description = models.TextField(blank=True)
    sport = models.CharField(max_length=20, choices=[(key, s['name']) for key, s in SPORTS.items()], default=BASKETBALL)
    team_mode = models.CharField(max_length=20, choices=TeamMode.choices, default=TeamMode.LEAGUE_TEAMS)
    gender = models.CharField(max_length=10, choices=Gender.choices, default=Gender.COED)
    # Whether games' scores and the standings are shown publicly. Each division can decide otherwise.
    show_scores = models.BooleanField(default=True)
    show_standings = models.BooleanField(default=True)

    class MembersSee(models.TextChoices):
        DIVISIONS = 'divisions', 'Only the names of divisions'
        TEAMS = 'teams', 'Names of teams and coaches in all divisions'
        ROSTERS = 'rosters', 'Names of teams, coaches, and players in all divisions'

    # What people in the league (families signed up, and its teams' players, families, and coaches) see on its page.
    # Everyone else sees only its divisions, and its admins see everything.
    members_see = models.CharField(max_length=10, choices=MembersSee.choices, default=MembersSee.DIVISIONS)
    # People who run just this league. Its organization's admins run it too.
    admins = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name='leagues_run', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name

    def clean(self):
        try:
            self.slug = normalize_link_name(self.slug, 'Link names')
        except ValidationError as e:
            raise ValidationError({'slug': e.messages})
        if not self.slug:
            raise ValidationError({'slug': 'Give the league a link name for its page.'})
        if link_name_taken(self.slug, exclude=self):
            raise ValidationError({'slug': 'That link name is taken.'})

    def save(self, *args, **kwargs):
        # A renamed league keeps its old link name, so links already shared still find it.
        old = League.objects.filter(pk=self.pk).values_list('slug', flat=True).first() if self.pk else None
        with transaction.atomic():
            super().save(*args, **kwargs)
            if old and old != self.slug:
                OldLeagueLink.objects.get_or_create(slug=old, defaults={'league': self})
            OldLeagueLink.objects.filter(league=self, slug=self.slug).delete()

    @staticmethod
    def run_by(user, prefix=''):
        """A filter for the leagues someone runs: as one of a league's admins, or an admin of its organization.
        prefix reaches the league from another model, like 'division__season__league__'."""
        return Q(**{f'{prefix}admins': user}) | Q(
            **{f'{prefix}organization__staff__user': user, f'{prefix}organization__staff__role': 'admin'}
        )

    def runners(self):
        """Everyone who runs it: its own admins and its organization's."""
        from accounts.models import User

        return User.objects.filter(
            Q(leagues_run=self) | Q(organization_staff__organization=self.organization_id, organization_staff__role='admin')
        ).distinct()

    @property
    def is_beta(self):
        return self.sport != BASKETBALL


class LeaguePhoto(Photo):
    """The photo at the top of a league's page, chosen by its admins."""

    league = models.OneToOneField(League, on_delete=models.CASCADE, related_name='photo')

    def __str__(self):
        return f'Photo of {self.league}'


class OldLeagueLink(models.Model):
    """A link name a league used before it was renamed. /league/<old name> still goes to the league, and nobody
    else can take the name."""

    league = models.ForeignKey(League, on_delete=models.CASCADE, related_name='old_links')
    slug = models.CharField(max_length=30, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.slug


class Season(models.Model):
    """One season of a league, like Winter 2027."""

    league = models.ForeignKey(League, on_delete=models.CASCADE, related_name='seasons')
    name = models.CharField(max_length=60)
    start_date = models.DateField()
    end_date = models.DateField()
    # Where it plays, like America/Los_Angeles: the time zone its sign-up dates and time are in. Kept with the season,
    # so changing the organization's time zone later doesn't move them.
    timezone = models.CharField(max_length=64, default=DEFAULT_TIMEZONE)
    # When families can sign up: from the opening date, at its time if one is set, through the closing date. Either
    # date can be left open. The time is minutes after midnight in the season's time zone; blank is the start of the
    # day.
    registration_opens = models.DateField(null=True, blank=True)
    registration_opens_at = models.PositiveSmallIntegerField(null=True, blank=True)
    registration_closes = models.DateField(null=True, blank=True)
    # How players are put in its divisions: by age, birth year, or grade. Fixed once it has divisions, since their
    # ranges are in its terms.
    division_method = models.CharField(max_length=20, choices=League.DivisionMethod.choices, default=League.DivisionMethod.AGE)
    # For seasons that divide players by age: the date their age is counted on.
    age_cutoff = models.DateField(null=True, blank=True)
    # What signing up a player costs, in cents (US dollars), to show families; payment happens outside EveryGameHQ.
    # None shows no fee.
    registration_fee = models.PositiveIntegerField(null=True, blank=True)
    # With a fee of 0: whether it says "Free", rather than nothing.
    show_free = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-start_date', '-id']

    def __str__(self):
        return f'{self.league} {self.name}'

    def zone(self):
        """The time zone its sign-up times are in."""
        return self.timezone

    def opens_at(self):
        """When sign-ups open, as a moment, or None when they're open from the start."""
        if self.registration_opens is None:
            return None
        midnight = datetime.combine(self.registration_opens, datetime.min.time(), tzinfo=ZoneInfo(self.zone()))
        return midnight + timedelta(minutes=self.registration_opens_at or 0)

    @property
    def registration_open(self):
        """Whether families can sign up now."""
        now = timezone.now().astimezone(ZoneInfo(self.zone()))
        opens = self.opens_at()
        return (opens is None or opens <= now) and (self.registration_closes is None or now.date() <= self.registration_closes)


class Division(models.Model):
    """A group of players within a season, like U12, by the season's division method: ages, birth years, or
    grades from low to high. Either end can be left open."""

    season = models.ForeignKey(Season, on_delete=models.CASCADE, related_name='divisions')
    name = models.CharField(max_length=60)
    low = models.SmallIntegerField(null=True, blank=True)
    high = models.SmallIntegerField(null=True, blank=True)
    # How many can join: players when the league makes the teams, or teams when teams apply. Empty for no limit.
    spots = models.PositiveSmallIntegerField(null=True, blank=True)
    # Whether scores and standings are shown. Empty uses the league's setting.
    show_scores = models.BooleanField(null=True, blank=True)
    show_standings = models.BooleanField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['low', 'name']
        constraints = [models.UniqueConstraint(fields=['season', 'name'], name='unique_division_name')]

    def __str__(self):
        return f'{self.season} {self.name}'

    @property
    def teams_apply(self):
        return self.season.league.team_mode == League.TeamMode.APPLICATIONS

    @property
    def spots_left(self):
        """How many more can join, or None with no limit. Below zero if admins let in more than it has. Spots are
        taken by players signed up, or by approved teams when teams apply."""
        if self.spots is None:
            return None
        if self.teams_apply:
            return self.spots - self.applications.filter(status='approved').count()
        return self.spots - self.registrations.filter(status=Registration.Status.REGISTERED).count()

    @property
    def waitlisted(self):
        """How many are waiting: players on the waitlist, or teams whose applications aren't answered yet."""
        if self.teams_apply:
            return self.applications.filter(status='pending').count()
        return self.registrations.filter(status=Registration.Status.WAITLISTED).count()

    def playing_teams(self):
        """The teams playing in it: the league's announced teams, or the teams it approved."""
        from teams.models import Team

        if self.teams_apply:
            return Team.objects.filter(applications__division=self, applications__status='approved')
        return self.teams.filter(announced_at__isnull=False)

    def fits(self, value):
        """Whether a player's age, birth year, or grade (by the season's method) is in this division's range."""
        return (self.low is None or value >= self.low) and (self.high is None or value <= self.high)

    @property
    def scores_shown(self):
        return self.season.league.show_scores if self.show_scores is None else self.show_scores

    @property
    def standings_shown(self):
        return self.season.league.show_standings if self.show_standings is None else self.show_standings


class Registration(models.Model):
    """A player signed up for a season: a youth by their family, or an adult by themselves. When their division is
    full they go on its waitlist, in sign-up order, until an admin lets them in."""

    class Status(models.TextChoices):
        REGISTERED = 'registered', 'Registered'
        WAITLISTED = 'waitlisted', 'On the waitlist'
        WITHDRAWN = 'withdrawn', 'Withdrawn'

    class Gender(models.TextChoices):
        MALE = 'male', 'Boy or man'
        FEMALE = 'female', 'Girl or woman'

    season = models.ForeignKey(Season, on_delete=models.CASCADE, related_name='registrations')
    division = models.ForeignKey(Division, on_delete=models.CASCADE, related_name='registrations')
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='league_registrations')
    registered_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    # Only what the season's division method needs, as it was at sign-up: the date of birth (by age or birth year;
    # a youth's comes from their profile), or the school grade (0 for kindergarten).
    birth_date = models.DateField(null=True, blank=True)
    grade = models.SmallIntegerField(null=True, blank=True)
    # Only asked when the league isn't coed.
    gender = models.CharField(max_length=10, choices=Gender.choices, blank=True)
    # Requests from the family, like a coach they'd like. Only the league's admins see them.
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=Status.choices)
    created_at = models.DateTimeField(auto_now_add=True)
    # When the league's admins marked the registration fee paid. Payment happens outside EveryGameHQ.
    paid_at = models.DateTimeField(null=True, blank=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['created_at', 'id']
        constraints = [
            models.UniqueConstraint(
                fields=['season', 'player'], condition=~models.Q(status='withdrawn'), name='one_registration_per_season',
            ),
        ]

    def __str__(self):
        return f'{self.player} in {self.division} ({self.status})'

    def notice_json(self):
        """What a notification about it shows."""
        league = self.season.league
        return {
            'id': self.id,
            'status': self.status,
            'waitlistPosition': self.waitlist_position,
            'player': public_json(self.player),
            'league': {'slug': league.slug, 'name': league.name},
            'season': self.season.name,
            'division': self.division.name,
        }

    @property
    def waitlist_position(self):
        """1 for the first on the waitlist, or None when they aren't on it."""
        if self.status != self.Status.WAITLISTED:
            return None
        earlier = self.division.registrations.filter(status=self.Status.WAITLISTED).filter(
            models.Q(created_at__lt=self.created_at) | models.Q(created_at=self.created_at, id__lt=self.id)
        )
        return earlier.count() + 1
