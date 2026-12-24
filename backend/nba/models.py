from django.conf import settings
from django.db import models


class NbaDay(models.Model):
    """A day of NBA games (the NBA's day: see nba/scores.py), as last fetched from Highlightly."""

    day = models.DateField(primary_key=True)
    # The last time we asked Highlightly, and the last time it answered. They differ when it couldn't be reached.
    checked_at = models.DateTimeField(null=True, blank=True)
    fetched_at = models.DateTimeField(null=True, blank=True)
    # Whose look at NBA Live had them fetched last.
    fetched_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')


class NbaGame(models.Model):
    """One game on an NBA day, as Highlightly last described it."""

    day = models.ForeignKey(NbaDay, on_delete=models.CASCADE, related_name='games')
    # Highlightly's id. A game still being played after the day ends can be on two days.
    match_id = models.BigIntegerField()
    start = models.DateTimeField()
    # Highlightly's words for how far along it is, like "Not started", "Second quarter", or "Finished".
    description = models.CharField(max_length=100)
    # Highlightly's team ids, which the app's own copies of the NBA teams' logos go by.
    home_team_id = models.BigIntegerField(null=True, blank=True)
    home_name = models.CharField(max_length=100)
    home_logo = models.URLField(max_length=500, blank=True)
    home_score = models.IntegerField(null=True, blank=True)
    away_team_id = models.BigIntegerField(null=True, blank=True)
    away_name = models.CharField(max_length=100)
    away_logo = models.URLField(max_length=500, blank=True)
    away_score = models.IntegerField(null=True, blank=True)


class NbaFetch(models.Model):
    """Each time we asked Highlightly for a day's games, and how it went. Kept after the day's games are deleted."""

    day = models.DateField()
    at = models.DateTimeField()
    # Whose look at NBA Live asked for them.
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    succeeded = models.BooleanField()
    # How many games were saved, when it succeeded.
    games = models.IntegerField(null=True, blank=True)
    # How many requests Highlightly said were left for the day, when it said.
    requests_left = models.IntegerField(null=True, blank=True)
    # What went wrong, when it failed.
    error = models.TextField(blank=True)

    class Meta:
        ordering = ['-at']
