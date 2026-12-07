"""Teams, their coaches, and their rosters. A league makes teams in its divisions and places its sign-ups on them,
as a draft only its admins see until they announce the division's teams."""

from django.conf import settings
from django.db import models

from accounts.models import public_json
from accounts.photos import Photo

from tracker.sports import BASKETBALL


class Team(models.Model):
    """A team in one sport. A league's team plays in one of its divisions, and its coaches and families only see
    it once the league announces that division's teams."""

    name = models.CharField(max_length=60)
    sport = models.CharField(max_length=20, default=BASKETBALL)
    # The league that made it, and the division it plays in.
    league = models.ForeignKey('leagues.League', on_delete=models.CASCADE, null=True, blank=True, related_name='teams')
    division = models.ForeignKey('leagues.Division', on_delete=models.CASCADE, null=True, blank=True, related_name='teams')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    # For a league's team: when its division's teams were first announced with it. Until then only admins see it.
    announced_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name', 'id']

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
