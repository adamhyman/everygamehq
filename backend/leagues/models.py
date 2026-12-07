"""Leagues, their seasons, and each season's divisions. EveryGameHQ staff make leagues in the Django admin and
choose their admins; a league's admins run everything else on the website."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from accounts.models import normalize_link_name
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

    class DivisionMethod(models.TextChoices):
        AGE = 'age', 'Age on a cutoff date'
        BIRTH_YEAR = 'birth_year', 'Birth year'
        GRADE = 'grade', 'School grade'

    class Gender(models.TextChoices):
        MALE = 'male', 'Boys or men only'
        FEMALE = 'female', 'Girls or women only'
        COED = 'coed', 'Coed'

    name = models.CharField(max_length=120)
    # Its page on the website is /league/<slug>. Same rules as usernames.
    slug = models.CharField(max_length=30, unique=True)
    description = models.TextField(blank=True)
    sport = models.CharField(max_length=20, choices=[(key, s['name']) for key, s in SPORTS.items()], default=BASKETBALL)
    team_mode = models.CharField(max_length=20, choices=TeamMode.choices, default=TeamMode.LEAGUE_TEAMS)
    division_method = models.CharField(max_length=20, choices=DivisionMethod.choices, default=DivisionMethod.AGE)
    gender = models.CharField(max_length=10, choices=Gender.choices, default=Gender.COED)
    # Whether games' scores and the standings are shown publicly. Each division can decide otherwise.
    show_scores = models.BooleanField(default=True)
    show_standings = models.BooleanField(default=True)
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

    @property
    def is_beta(self):
        return self.sport != BASKETBALL


class Season(models.Model):
    """One season of a league, like Winter 2027."""

    league = models.ForeignKey(League, on_delete=models.CASCADE, related_name='seasons')
    name = models.CharField(max_length=60)
    start_date = models.DateField()
    end_date = models.DateField()
    # When families can sign up. Either can be left open.
    registration_opens = models.DateField(null=True, blank=True)
    registration_closes = models.DateField(null=True, blank=True)
    # For leagues that divide players by age: the date their age is counted on.
    age_cutoff = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-start_date', '-id']

    def __str__(self):
        return f'{self.league} {self.name}'


class Division(models.Model):
    """A group of players within a season, like U12, by the league's division method: ages, birth years, or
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
    def spots_left(self):
        """How many more can join, or None with no limit."""
        return self.spots

    @property
    def scores_shown(self):
        return self.season.league.show_scores if self.show_scores is None else self.show_scores

    @property
    def standings_shown(self):
        return self.season.league.show_standings if self.show_standings is None else self.show_standings
