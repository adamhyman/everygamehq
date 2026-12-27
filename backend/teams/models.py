"""Teams, their coaches, and their rosters. A league makes teams in its divisions and places its sign-ups on them,
as a draft only its admins see until they announce the division's teams."""

from django.conf import settings
from django.db import models

from accounts.models import DEFAULT_TIMEZONE, public_json
from accounts.photos import Photo
from scheduling.times import EventTimes

from tracker.sports import BASKETBALL


class Team(models.Model):
    """A team in one sport. A league's team plays in one of its divisions, and its coaches and families only see
    it once the league announces that division's teams. A coach's own team (no league) is run by its head coaches,
    who invite its players and can apply to play in leagues."""

    name = models.CharField(max_length=60)
    sport = models.CharField(max_length=20, default=BASKETBALL)
    # Where it plays, like America/Denver: the time zone of its events, unless one is somewhere else.
    timezone = models.CharField(max_length=64, default=DEFAULT_TIMEZONE)
    # For a team outside any league: the organization it plays for, like a club's travel team. Its admins run it
    # along with its head coaches.
    organization = models.ForeignKey(
        'organizations.Organization', on_delete=models.PROTECT, null=True, blank=True, related_name='teams',
    )
    # The league that made it, and the division it plays in.
    league = models.ForeignKey('leagues.League', on_delete=models.CASCADE, null=True, blank=True, related_name='teams')
    division = models.ForeignKey('leagues.Division', on_delete=models.CASCADE, null=True, blank=True, related_name='teams')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    # For a league's team: when its division's teams were first announced with it. Until then only admins see it.
    announced_at = models.DateTimeField(null=True, blank=True)
    # For a coach's own team: when its head coaches archived it, like after its last season. Everyone who could see
    # it still can, but nothing about it changes, and its events leave calendars, until they unarchive it.
    archived_at = models.DateTimeField(null=True, blank=True)
    # Whether anyone with the link sees a public page for it: its name, photo, where it plays, and its coaches, never
    # its players. A league's team's only once it's announced. Chosen by whoever changes its settings.
    public_page = models.BooleanField(default=False)

    class PublicSchedule(models.TextChoices):
        HIDDEN = 'hidden', 'Hidden'
        TIMES = 'times', 'Days and times'
        PLACES = 'places', 'Days, times, and places'

    # How much of its schedule its public page shows. Notes and who's coming are never shown.
    public_schedule = models.CharField(max_length=10, choices=PublicSchedule.choices, default=PublicSchedule.HIDDEN)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name', 'id']

    def is_public(self):
        """Whether anyone with the link sees its public page."""
        return self.public_page and (self.league_id is None or self.announced_at is not None)

    def __str__(self):
        return self.name

    def notice_json(self):
        """What a notification about it shows: its name, where it plays, and its coaches."""
        return {
            'id': self.id,
            'name': self.name,
            'league': {'slug': self.league.slug, 'name': self.league.name} if self.league else None,
            'division': self.division.name if self.division else None,
            'coaches': [public_json(s.user) for s in self.staff.all() if s.role != TeamStaff.Role.MANAGER],
        }


class TeamPhoto(Photo):
    """The photo at the top of a team's page, chosen by its league's admins or the team's coaches and manager."""

    team = models.OneToOneField(Team, on_delete=models.CASCADE, related_name='photo')

    def __str__(self):
        return f'Photo of {self.team}'


class TeamStaff(models.Model):
    """Someone who runs a team: a coach (head or assistant), or a team manager, often a parent."""

    class Role(models.TextChoices):
        HEAD_COACH = 'head_coach', 'Head coach'
        ASSISTANT = 'assistant', 'Assistant coach'
        MANAGER = 'manager', 'Team manager'

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name='staff')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='team_staff')
    role = models.CharField(max_length=12, choices=Role.choices)
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['role', 'created_at']
        constraints = [models.UniqueConstraint(fields=['team', 'user'], name='one_staff_role_per_team')]

    def __str__(self):
        return f'{self.user} ({self.get_role_display()}) of {self.team}'


class PastStaff(models.Model):
    """Someone who used to help run a team, kept so people's pages can show who they coached with and who coached
    their children. Saved when they're taken off it, unless it was a league's team nobody had seen yet."""

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name='past_staff')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='past_team_staff')
    role = models.CharField(max_length=12, choices=TeamStaff.Role.choices)
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField()

    class Meta:
        ordering = ['-ended_at', 'id']

    def __str__(self):
        return f'{self.user} ({self.get_role_display()}) of {self.team}, until {self.ended_at:%Y-%m-%d}'


class TeamMember(models.Model):
    """A player on a team's roster. Leaving keeps the row, with when they left."""

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name='members')
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='team_memberships')
    joined_at = models.DateTimeField(auto_now_add=True)
    left_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['joined_at', 'id']
        constraints = [
            models.UniqueConstraint(
                fields=['team', 'player'], condition=models.Q(left_at__isnull=True), name='one_active_membership',
            ),
        ]

    def __str__(self):
        return f'{self.player} on {self.team}'


class Placement(models.Model):
    """Where a league's admins put a sign-up: the team in their draft, which only admins see, and the team that was
    last announced, which everyone else sees. Announcing a division makes the two match."""

    registration = models.OneToOneField('leagues.Registration', on_delete=models.CASCADE, related_name='placement')
    draft_team = models.ForeignKey(Team, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    team = models.ForeignKey(Team, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    def __str__(self):
        return f'{self.registration.player}: {self.draft_team} (announced: {self.team})'

    @property
    def changed(self):
        return self.draft_team_id != self.team_id


class TeamInvite(models.Model):
    """A coach asking a player to join their own team. A youth's family answers for them, and an adult player for
    themselves."""

    class Status(models.TextChoices):
        PENDING = 'pending', 'Waiting for an answer'
        ACCEPTED = 'accepted', 'Accepted'
        DECLINED = 'declined', 'Declined'
        CANCELED = 'canceled', 'Canceled'

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name='invites')
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    answered_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['created_at', 'id']
        constraints = [
            models.UniqueConstraint(fields=['team', 'player'], condition=models.Q(status='pending'), name='one_pending_invite'),
        ]

    def __str__(self):
        return f'{self.player} to {self.team} ({self.status})'

    def to_json(self):
        return {
            'id': self.id,
            'status': self.status,
            'player': public_json(self.player),
            'team': self.team.notice_json(),
            'invitedBy': public_json(self.invited_by),
        }


class TeamApplication(models.Model):
    """A coach's own team asking to play in a league's division, with its roster. The league's admins approve or
    decline applications, in the order they came in; approving can go past the division's spots."""

    class Status(models.TextChoices):
        PENDING = 'pending', 'Waiting for an answer'
        APPROVED = 'approved', 'Approved'
        DECLINED = 'declined', 'Declined'
        # The team took it back, or the league took an approved team out.
        WITHDRAWN = 'withdrawn', 'Withdrawn'

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name='applications')
    division = models.ForeignKey('leagues.Division', on_delete=models.CASCADE, related_name='applications')
    applied_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    # Anything the coach wants the league's admins to know.
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    answered_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['created_at', 'id']

    def __str__(self):
        return f'{self.team} to {self.division} ({self.status})'

    def notice_json(self):
        """What a notification about it shows."""
        season = self.division.season
        return {
            'id': self.id,
            'status': self.status,
            'team': self.team.notice_json(),
            'league': {'slug': season.league.slug, 'name': season.league.name},
            'season': season.name,
            'division': self.division.name,
        }


class TeamEvent(EventTimes, models.Model):
    """A practice, game, or other event on a team's schedule. Times are minutes after midnight where it happens, like
    a printed schedule, in the event's time zone; the end can be on a later date (see scheduling/times.py). Ones added to repeat share a series.
    Cancelling keeps it, marked canceled."""

    class Kind(models.TextChoices):
        PRACTICE = 'practice', 'Practice'
        GAME = 'game', 'Game'
        OTHER = 'other', 'Event'

    class HomeAway(models.TextChoices):
        HOME = 'home', 'Home'
        AWAY = 'away', 'Away'

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name='events')
    kind = models.CharField(max_length=10, choices=Kind.choices)
    # Needed for other events; practices and games are named by their kind and opponent.
    title = models.CharField(max_length=120, blank=True)
    date = models.DateField()
    start = models.PositiveSmallIntegerField()
    end = models.PositiveSmallIntegerField()
    # Where it happens, like America/Chicago. Set when it's made, from the team's time zone unless it's somewhere
    # else, like an away tournament in another state; changing the team's later doesn't move it.
    timezone = models.CharField(max_length=64, blank=True)
    # When players should be there, if earlier than the start, like before a game.
    arrive = models.PositiveSmallIntegerField(null=True, blank=True)
    location_name = models.CharField(max_length=100, blank=True)
    address = models.CharField(max_length=200, blank=True)
    # For games.
    opponent = models.CharField(max_length=100, blank=True)
    home_away = models.CharField(max_length=4, choices=HomeAway.choices, blank=True)
    notes = models.TextField(blank=True)
    canceled = models.BooleanField(default=False)
    # The series it was added in, to repeat.
    series = models.ForeignKey('scheduling.EventSeries', on_delete=models.SET_NULL, null=True, blank=True, related_name='team_events')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['date', 'start', 'id']

    def __str__(self):
        return f'{self.team} {self.get_kind_display()} on {self.date}'

    def save(self, *args, **kwargs):
        if not self.timezone:
            self.timezone = self.team.timezone
        super().save(*args, **kwargs)

    def zone(self):
        """The time zone its times are in, or for one not saved yet, the one it will get."""
        return self.timezone or self.team.timezone

    def name(self):
        """Like "Practice", "Game vs. Lincoln (away)", or its title, as the website's teamEventName."""
        if self.kind == self.Kind.GAME:
            where = f' ({self.home_away})' if self.home_away else ''
            return f'Game vs. {self.opponent}{where}' if self.opponent else f'Game{where}'
        return self.title or ('Practice' if self.kind == self.Kind.PRACTICE else 'Event')

    def calendar_json(self):
        """What a calendar shows: a coach's, or a family's."""
        return {
            'id': self.id,
            'team': {'id': self.team_id, 'name': self.team.name},
            'kind': self.kind,
            'title': self.title,
            'date': self.date.isoformat(),
            'start': self.start,
            'end': self.end,
            'timezone': self.zone(),
            'arrive': self.arrive,
            'locationName': self.location_name,
            'address': self.address,
            'opponent': self.opponent,
            'homeAway': self.home_away or None,
            'canceled': self.canceled,
        }

    def notice_json(self):
        """What a notification about it shows."""
        return {
            'id': self.id,
            'team': self.team.notice_json(),
            'kind': self.kind,
            'title': self.title,
            'date': self.date.isoformat(),
            'start': self.start,
            'end': self.end,
            'timezone': self.zone(),
            'locationName': self.location_name,
            'opponent': self.opponent,
            'homeAway': self.home_away or None,
            'canceled': self.canceled,
            # For one added to repeat, its series: {id, every, weekdays, until}.
            'series': self.series.to_json() if self.series else None,
        }


class TeamEventRsvp(models.Model):
    """Whether a player is coming to a team event, answered by their family or, for an adult, themselves."""

    class Answer(models.TextChoices):
        GOING = 'going', 'Going'
        MAYBE = 'maybe', 'Maybe'
        NOT_GOING = 'not_going', "Can't go"

    event = models.ForeignKey(TeamEvent, on_delete=models.CASCADE, related_name='rsvps')
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    answer = models.CharField(max_length=10, choices=Answer.choices)
    answered_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['event', 'player'], name='one_rsvp_per_player')]


class TeamMedia(models.Model):
    """A photo or video someone on a team added to its page: a player, a player's family, or one of its coaches. The
    team's coaches and manager approve it before the rest of the team sees it; theirs show right away."""

    class Status(models.TextChoices):
        PENDING = 'pending', 'Waiting for approval'
        APPROVED = 'approved', 'Approved'
        DECLINED = 'declined', 'Declined'

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name='media')
    media = models.OneToOneField('gallery.Media', on_delete=models.CASCADE, related_name='team_post')
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    answered_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f'{self.media} on {self.team} ({self.status})'

    def to_json(self):
        return {
            'id': self.id,
            'status': self.status,
            'team': self.team.notice_json(),
            'media': self.media.to_json(),
        }
