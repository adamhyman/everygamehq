"""Calendar feeds: a secret link for each person that calendar apps (Google, Apple, and Outlook Calendar) subscribe to.
It has the practices and games of their teams and their children's, the events they and their children signed up for,
and for a coach, the teams and events they run. Apps only check it every few hours (Google up to a day), so it's no
substitute for notifications about last-minute changes."""

import ipaddress
import secrets
from datetime import datetime, time, timedelta
from datetime import timezone as dt_timezone
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db.models import Count, Max
from django.http import HttpResponse
from django.utils import timezone
from django.views.decorators.http import require_safe
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from accounts.models import DEFAULT_TIMEZONE, Link, User
from accounts.profiles import parse_id
from teams.models import TeamEventRsvp
from tracker.sports import SPORTS

from .models import CalendarFeed, CalendarFeedFetch, CoachEvent, EventSignup
from .family import family, family_team_event_list
from .views import error

# What a feed covers: the last month, and the year ahead.
PAST_DAYS = 30
FUTURE_DAYS = 366
# Keeps each event's id unique among every calendar app's events.
UID_DOMAIN = 'everygamehq.com'
RSVP_LABELS = {'going': 'Going', 'maybe': 'Maybe', 'not_going': "Can't go"}


def feed_person(user, value):
    """Whose feed: the user's own (value left off), or a youth player they're a parent or guardian of. Coaches
    can't see a player's feed, since it says where a child will be. None for anyone else."""
    if value is None or value == '':
        return user
    # From the query string it's text.
    person_id = parse_id(int(value) if isinstance(value, str) and value.isdigit() else value)
    if person_id is None:
        return None
    if person_id == user.id:
        return user
    return User.objects.filter(
        pk=person_id, type=User.Type.YOUTH,
        manager_links__manager=user, manager_links__role=Link.Role.PARENT, manager_links__deleted=False,
    ).first()


def ms(moment):
    return round(moment.timestamp() * 1000) if moment else None


def feed_json(request, feed):
    # The last time each app checked this link, most recent first, from the fetches still kept.
    apps = (
        feed.fetches.filter(found=True).values('app').annotate(last=Max('fetched_at')).order_by('-last')
    )
    return {
        'url': request.build_absolute_uri(f'/api/calendar/{feed.token}.ics'),
        'lastFetched': ms(feed.last_fetched_at),
        'apps': [{'app': a['app'], 'lastFetched': ms(a['last'])} for a in apps],
        'sportEmoji': feed.sport_emoji,
    }


@api_view(['GET', 'POST', 'PATCH'])
def calendar_feed(request):
    """GET ?person=<id>: the person's calendar feed link, made the first time it's asked for, when a calendar app
    last checked it (lastFetched), and whether titles start with the sport's emoji (sportEmoji). POST {person} makes a
    new link, and the old one stops working. PATCH {person, sportEmoji} turns the emoji on or off. person is left off
    for your own, or is a youth player you're a parent or guardian of."""
    asked = request.query_params.get('person') if request.method == 'GET' else request.data.get('person')
    person = feed_person(request.user, asked)
    if person is None:
        return error('You can only get calendar links for yourself and your children.', status.HTTP_403_FORBIDDEN)
    # A new link keeps the old one's choices.
    old = CalendarFeed.objects.filter(user=person).first()
    sport_emoji = old.sport_emoji if old else False
    if request.method == 'PATCH':
        if not isinstance(request.data.get('sportEmoji'), bool):
            return error('Choose yes or no.')
        sport_emoji = request.data['sportEmoji']
    if request.method == 'POST':
        CalendarFeed.reset(person)
    feed, _ = CalendarFeed.objects.get_or_create(
        user=person, defaults={'token': secrets.token_urlsafe(32), 'sport_emoji': sport_emoji}
    )
    if feed.sport_emoji != sport_emoji:
        feed.sport_emoji = sport_emoji
        feed.save(update_fields=['sport_emoji'])
    return Response(feed_json(request, feed))


@require_safe
def calendar_file(request, token):
    """The feed itself, for calendar apps. No login: the link is the secret."""
    feed = CalendarFeed.objects.filter(token=token, user__is_active=True).select_related('user').first()
    if feed is None:
        record_fetch(request, token, None)
        return HttpResponse(
            'This calendar link was replaced or turned off. Get the new one on the Calendar page of EveryGameHQ.',
            status=404, content_type='text/plain; charset=utf-8',
        )
    CalendarFeed.objects.filter(pk=feed.pk).update(last_fetched_at=timezone.now())
    text = calendar_text(feed.user, feed.sport_emoji)
    record_fetch(request, token, feed, text.count('BEGIN:VEVENT'))
    response = HttpResponse(text, content_type='text/calendar; charset=utf-8')
    response['Content-Disposition'] = 'inline; filename="everygamehq.ics"'
    return response


def client_ip(request):
    """The address the request came from. Behind Render's proxy that's the first one in X-Forwarded-For, as the
    proxies passed it on; anything that isn't an address is left out."""
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    value = forwarded.split(',')[0].strip() if forwarded else request.META.get('REMOTE_ADDR', '')
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


def record_fetch(request, token, feed, events=None):
    """Saves one fetch of a feed (feed is None when the link didn't work), and lets go of ones past
    CalendarFeedFetch.FETCHES_KEPT_DAYS."""
    agent = request.META.get('HTTP_USER_AGENT', '')[:500]
    CalendarFeedFetch.objects.create(
        user=feed.user if feed else None, feed=feed, token_start=token[:8], found=feed is not None,
        app=CalendarFeedFetch.app_of(agent), user_agent=agent, ip=client_ip(request), events=events,
    )
    cutoff = timezone.now() - timedelta(days=CalendarFeedFetch.FETCHES_KEPT_DAYS)
    CalendarFeedFetch.objects.filter(fetched_at__lt=cutoff).delete()


def clock(minutes):
    """Like 5:30 PM."""
    hour, minute = divmod(minutes % (24 * 60), 60)
    return f'{hour % 12 or 12}:{minute:02} {"AM" if hour < 12 else "PM"}'


def moment(day, minutes, zone):
    """The time, minutes after midnight on that day in that time zone, in UTC as calendar apps read it."""
    local = datetime.combine(day, time(), tzinfo=ZoneInfo(zone)) + timedelta(minutes=minutes)
    return local.astimezone(dt_timezone.utc)


def page(path):
    return f'{settings.WEB_APP_URL}{path}' if settings.WEB_APP_URL else None


def first_names(people, user):
    """The first names of these people other than the user, like "Maya, Sam"."""
    return ', '.join(p.first_name or 'No name' for p in people if p.id != user.id)


def calendar_text(user, sport_emoji=False):
    """The person's calendar, as an iCalendar file. sport_emoji starts each event's title with its sport's emoji."""
    today = timezone.localdate()
    start, end = today - timedelta(days=PAST_DAYS), today + timedelta(days=FUTURE_DAYS)
    people = family(user)
    entries = []

    # Events the coach works, with how many signed up: their own, and organizations' they lead or help with.
    worked = CoachEvent.objects.filter(CoachEvent.worked_by(user), date__range=(start, end))
    for event in worked.select_related('location', 'organization').annotate(signed_up=Count('signups')):
        spots = event.available(event.signed_up)
        entries.append({
            'uid': f'event-{event.id}',
            'event': event,
            'summary': f'Canceled: {event.title}' if event.canceled else event.title,
            'canceled': event.canceled,
            'sport': event.location.sport,
            'location': [event.location.name, event.location.address],
            'description': [
                f'{event.signed_up} signed up' + ('' if spots is None else f', {spots} spots left'),
                event.description,
            ],
            'url': page(event.page_path()),
        })

    # Events they and their children signed up for. Ones the coach works are above.
    going = {}
    for signup in EventSignup.objects.filter(person__in=people, event__date__range=(start, end)).exclude(
        event__in=worked
    ).select_related('person', 'event__location', 'event__coach'):
        going.setdefault(signup.event, []).append(signup.person)
    for event, who in going.items():
        names = first_names(who, user)
        summary = f'{names}: {event.title}' if names else event.title
        entries.append({
            'uid': f'event-{event.id}',
            'event': event,
            'summary': f'Canceled: {summary}' if event.canceled else summary,
            'canceled': event.canceled,
            'sport': event.location.sport,
            'location': [event.location.name, event.location.address],
            'description': [
                f'Coach {event.coach.full_name}' if event.coach.full_name else '',
                f'Going: {", ".join("You" if p.id == user.id else p.first_name for p in who)}',
                event.description,
            ],
            'url': page(event.page_path()),
        })

    # Their teams' and their children's teams' practices, games, and other events, and those of the teams they run.
    team_events = family_team_event_list(user, people, start, end)
    answers = {}
    for rsvp in TeamEventRsvp.objects.filter(event__in=[e for e, _, _ in team_events], player__in=people):
        answers[(rsvp.event_id, rsvp.player_id)] = rsvp.answer
    counts = {}
    run_events = [e for e, _, runs in team_events if runs]
    for row in TeamEventRsvp.objects.filter(event__in=run_events).values('event_id', 'answer').annotate(n=Count('id')):
        counts.setdefault(row['event_id'], {})[row['answer']] = row['n']
    for event, players, runs in team_events:
        names = first_names(players, user)
        summary = f'{event.name()} ({event.team.name})'
        summary = f'{names}: {summary}' if names else summary
        description = []
        if event.arrive is not None and event.arrive < event.start:
            description.append(f'Arrive by {clock(event.arrive)}')
        if not event.canceled:
            for player in players:
                who = 'You' if player.id == user.id else player.first_name
                answer = answers.get((event.id, player.id))
                description.append(f'{who}: {RSVP_LABELS[answer] if answer else "No answer yet"}')
            if runs:
                found = counts.get(event.id, {})
                description.append(' · '.join(f'{found.get(key, 0)} {label.lower()}' for key, label in RSVP_LABELS.items()))
        description.append(event.notes)
        entries.append({
            'uid': f'team-event-{event.id}',
            'event': event,
            'summary': f'Canceled: {summary}' if event.canceled else summary,
            'sport': event.team.sport,
            'location': [event.location_name, event.address],
            'description': description,
            'url': page(f'/team-event/{event.id}'),
            'canceled': event.canceled,
            'modified': event.updated_at,
        })

    name = f'EveryGameHQ: {user.first_name}' if user.type == User.Type.YOUTH and user.first_name else 'EveryGameHQ'
    lines = [
        'BEGIN:VCALENDAR',
        'VERSION:2.0',
        'PRODID:-//EveryGameHQ//Calendar//EN',
        'CALSCALE:GREGORIAN',
        'METHOD:PUBLISH',
        f'X-WR-CALNAME:{escape(name)}',
        f'X-WR-TIMEZONE:{user.timezone or DEFAULT_TIMEZONE}',
        # Asks apps that listen to check hourly. Google sets its own pace.
        'REFRESH-INTERVAL;VALUE=DURATION:PT1H',
        'X-PUBLISHED-TTL:PT1H',
    ]
    stamp = stamp_of(timezone.now())
    for entry in sorted(entries, key=lambda e: (e['event'].date, e['event'].start, e['uid'])):
        event = entry['event']
        zone = event.zone()
        summary = entry['summary']
        if sport_emoji and entry['sport'] in SPORTS:
            summary = f'{SPORTS[entry["sport"]]["emoji"]} {summary}'
        lines += [
            'BEGIN:VEVENT',
            f'UID:{entry["uid"]}@{UID_DOMAIN}',
            f'DTSTAMP:{stamp}',
            f'DTSTART:{stamp_of(moment(event.date, event.start, zone))}',
            f'DTEND:{stamp_of(moment(event.date, event.end, zone))}',
            f'SUMMARY:{escape(summary)}',
            f'STATUS:{"CANCELLED" if entry.get("canceled") else "CONFIRMED"}',
        ]
        if location := ', '.join(p for p in entry['location'] if p):
            lines.append(f'LOCATION:{escape(location)}')
        description = [d for d in entry['description'] if d]
        if entry['url']:
            description.append(entry['url'])
            lines.append(f'URL:{entry["url"]}')
        if description:
            lines.append(f'DESCRIPTION:{escape(chr(10).join(description))}')
        if entry.get('modified'):
            lines.append(f'LAST-MODIFIED:{stamp_of(entry["modified"])}')
        lines.append('END:VEVENT')
    lines.append('END:VCALENDAR')
    return ''.join(f'{fold(line)}\r\n' for line in lines)


def stamp_of(moment):
    return moment.astimezone(dt_timezone.utc).strftime('%Y%m%dT%H%M%SZ')


def escape(text):
    """Text as iCalendar needs it, with its special characters escaped."""
    return (
        text.replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\r\n', '\n').replace('\n', '\\n')
    )


def fold(line):
    """Splits a line longer than iCalendar's 75 bytes onto lines that start with a space, without splitting a
    character."""
    parts = []
    current, size, limit = '', 0, 75
    for char in line:
        length = len(char.encode('utf-8'))
        if size + length > limit:
            parts.append(current)
            current, size, limit = '', 0, 74
        current += char
        size += length
    parts.append(current)
    return '\r\n '.join(parts)
