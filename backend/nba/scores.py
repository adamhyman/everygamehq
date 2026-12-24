"""Today's NBA games for NBA Live, from Highlightly, when HIGHLIGHTLY_API_KEY is set. Everyone shares the copy kept in
the database, which is fetched again at most every 3 minutes, so how many people are looking doesn't change how many
requests we make (the free plan allows about 100 a day)."""

import json
import logging
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import NbaDay, NbaFetch, NbaGame

logger = logging.getLogger(__name__)

URL = 'https://basketball.highlightly.net/matches'
NBA_TIME = ZoneInfo('America/New_York')
# Everyone sees the same day of games, the NBA's, which starts at 6 AM Eastern so late West Coast games still show
# after midnight.
DAY_STARTS = timedelta(hours=6)
# How old the games can get while one is being played, or is due to start.
FRESH_WHILE_PLAYING = timedelta(minutes=3)
# Otherwise only postponements and the like change anything.
FRESH_OTHERWISE = timedelta(hours=1)
KEEP_DAYS = 7

STATUS_ORDER = ['live', 'upcoming', 'other', 'final']


def nba_day(now):
    return (now.astimezone(NBA_TIME) - DAY_STARTS).date()


def status_of(description):
    """'live', 'upcoming', 'final', or 'other' (like postponed), from Highlightly's description."""
    if description == 'Not started':
        return 'upcoming'
    if description.startswith('Finished'):
        return 'final'
    if any(word in description.lower() for word in ('quarter', 'half', 'overtime', 'break')):
        return 'live'
    return 'other'


def scores(current):
    """(home, away) from Highlightly's score, like "110 - 98" with the home team's first; None for no score."""
    parts = (current or '').split(' - ')
    if len(parts) != 2 or not all(p.strip().isdigit() for p in parts):
        return None, None
    return int(parts[0]), int(parts[1])


def stale(day, now):
    if day.checked_at is None:
        return True
    age = now - day.checked_at
    if age >= FRESH_OTHERWISE:
        return True
    if age < FRESH_WHILE_PLAYING:
        return False
    return any(
        status_of(g.description) == 'live' or (status_of(g.description) == 'upcoming' and g.start <= now)
        for g in day.games.all()
    )


def requests_left(headers):
    left = headers.get('x-ratelimit-requests-remaining') if headers else None
    return int(left) if left and left.isdigit() else None


def fetch(day):
    """(Highlightly's games for an NBA day, how many requests it says are left for the day). Raises OSError when the
    request fails (or we're out of requests for the day), and ValueError or KeyError when the answer isn't what we
    expect."""
    query = urllib.parse.urlencode({'leagueName': 'NBA', 'date': day.isoformat(), 'timezone': 'America/New_York'})
    request = urllib.request.Request(f'{URL}?{query}', headers={'x-rapidapi-key': settings.HIGHLIGHTLY_API_KEY})
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response)['data'], requests_left(response.headers)


def save(day, matches, now, user):
    """Saves an NBA day's games, and returns how many there are."""
    games = []
    for m in matches:
        start = datetime.fromisoformat(m['date'])
        description = m['state']['description']
        # Highlightly sometimes includes games from other days.
        if status_of(description) != 'live' and start.astimezone(NBA_TIME).date() != day.day:
            continue
        home, away = scores(m['state']['score']['current'])
        games.append(NbaGame(
            day=day, match_id=m['id'], start=start, description=description,
            home_team_id=m['homeTeam'].get('id'), home_name=m['homeTeam']['name'],
            home_logo=m['homeTeam'].get('logo') or '', home_score=home,
            away_team_id=m['awayTeam'].get('id'), away_name=m['awayTeam']['name'],
            away_logo=m['awayTeam'].get('logo') or '', away_score=away,
        ))
    day.games.all().delete()
    NbaGame.objects.bulk_create(games)
    day.fetched_at = now
    day.fetched_by = user
    day.save()
    NbaDay.objects.filter(day__lt=day.day - timedelta(days=KEEP_DAYS)).delete()
    return len(games)


def todays_games(user):
    """(today's games, live first, then upcoming, then finished; when they were fetched), fetching them again first
    if they're stale, as asked for by user. When Highlightly can't be reached, the ones fetched last; None for when if there are none."""
    now = timezone.now()
    today = nba_day(now)
    with transaction.atomic():
        NbaDay.objects.get_or_create(day=today)
        # One request at a time fetches; any others wait for it and use what it fetched.
        day = NbaDay.objects.select_for_update().get(day=today)
        if settings.HIGHLIGHTLY_API_KEY and stale(day, now):
            day.checked_at = now
            day.save()
            log = NbaFetch(day=today, at=now, requested_by=user, succeeded=False)
            try:
                matches, log.requests_left = fetch(today)
                with transaction.atomic():
                    log.games = save(day, matches, now, user)
                log.succeeded = True
            except (OSError, ValueError, KeyError, TypeError) as e:
                logger.exception("Couldn't fetch NBA games")
                log.error = repr(e)
                # Highlightly says how many requests are left even when it refuses one.
                log.requests_left = requests_left(getattr(e, 'headers', None))
            log.save()
    games = sorted(day.games.all(), key=lambda g: (STATUS_ORDER.index(status_of(g.description)), g.start))
    return games, day.fetched_at
