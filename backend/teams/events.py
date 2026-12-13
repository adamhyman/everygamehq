"""A team's schedule: practices, games, and other events. Whoever runs the team (its coaches and manager, and a
league's admins for its teams) adds, changes, and cancels them; families answer whether their player is coming.
The team's families, adult players, and coaches are told about new events, changes to when or where, and
cancellations."""

import uuid
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from accounts.approvals import ask_about_event, end_event_asks
from accounts.models import EventAsk, Notification, check_timezone, public_json
from accounts.profiles import parse_id
from leagues.views import family_of
from scheduling.models import CoachEvent, CoachLocation
from scheduling.views import coach_event_json, parse_date, text_field

from .models import Team, TeamEvent, TeamEventRsvp
from .views import archived, can_see, error, family_and_self, manages

# A repeating event is added at most this many weeks ahead.
MAX_REPEATS = 52
# What's sent with a team's schedule: its upcoming events, or its most recent past ones.
MAX_LISTED = 100
# Saved places offered when adding an event.
MAX_PLACES = 50
# How far ahead a coach's day looks for one with something on it.
COACHING_DAY_AHEAD = 7
# Changing these is news for the team; changing notes isn't.
NEWS_FIELDS = ['kind', 'title', 'date', 'start', 'end', 'timezone', 'arrive', 'location_name', 'address', 'opponent', 'home_away']


def schedules(user, team):
    """Who keeps a team's schedule: its coaches and manager, and whoever manages it (a league's admins)."""
    return team.staff.filter(user=user).exists() or manages(user, team)


def players_on(team):
    return [m.player for m in team.members.filter(left_at__isnull=True).select_related('player')]


def tell_team(team, kind, event, actor):
    """Tells the team's families (or adult players) and coaches, except whoever made the change."""
    people = {s.user for s in team.staff.select_related('user')}
    for player in players_on(team):
        people.update(family_of(player))
    people.discard(actor)
    Notification.objects.bulk_create([Notification(user=u, kind=kind, team_event=event) for u in people])


def minutes(data, field, required=True):
    value = data.get(field)
    if value is None and not required:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 24 * 60:
        raise ValueError('Enter the times, like 2:00 PM.')
    return value


def apply_event(event, data):
    """Sets an event's fields from {kind, title, date, start, end, timezone, arrive, locationName, address, opponent,
    homeAway, notes}. Raises ValueError. timezone is only for an event somewhere else; left off, or the team's own,
    it follows the team's."""
    if data.get('kind') not in TeamEvent.Kind.values:
        raise ValueError('Choose practice, game, or another event.')
    event.kind = data['kind']
    event.title = text_field(data, 'title', 120, required=event.kind == TeamEvent.Kind.OTHER)
    event.date = parse_date(data.get('date'))
    if event.date is None:
        raise ValueError('Enter the date.')
    event.start, event.end = minutes(data, 'start'), minutes(data, 'end')
    if event.end <= event.start:
        raise ValueError('It has to end after it starts.')
    zone = check_timezone(data['timezone']) if data.get('timezone') else ''
    event.timezone = '' if zone == event.team.timezone else zone
    event.arrive = minutes(data, 'arrive', required=False)
    if event.arrive is not None and event.arrive > event.start:
        raise ValueError('The arrival time has to be at or before the start.')
    event.location_name = text_field(data, 'locationName', 100)
    event.address = text_field(data, 'address', 200)
    is_game = event.kind == TeamEvent.Kind.GAME
    event.opponent = text_field(data, 'opponent', 100) if is_game else ''
    home_away = data.get('homeAway') or ''
    if home_away not in ['', *TeamEvent.HomeAway.values]:
        raise ValueError('Choose home or away.')
    event.home_away = home_away if is_game else ''
    event.notes = text_field(data, 'notes', 2000)


def event_json(event, user, players, answers, keeper, asked=None):
    """An event as this user sees it. players are the team's players; answers are the event's RSVPs by player id.
    Everyone sees how many are coming; you answer for your own family's players, and whoever keeps the schedule
    sees every player's answer. A youth whose parents answer for them sees their own answer, and asked, what they
    asked their parents to answer, if they're still waiting."""
    counts = {a: 0 for a in TeamEventRsvp.Answer.values}
    for rsvp in answers.values():
        counts[rsvp.answer] += 1
    mine = set(family_and_self(user))
    data = {
        'id': event.id,
        'kind': event.kind,
        'title': event.title,
        'date': event.date.isoformat(),
        'start': event.start,
        'end': event.end,
        'timezone': event.zone(),
        'arrive': event.arrive,
        'locationName': event.location_name,
        'address': event.address,
        'opponent': event.opponent,
        'homeAway': event.home_away or None,
        'notes': event.notes,
        'canceled': event.canceled,
        'repeating': event.series is not None,
        'counts': counts | {'none': len(players) - sum(counts.values())},
        # Your players on the team, and their answers, to change them.
        'yours': [
            {
                'player': public_json(p),
                'answer': answers[p.id].answer if p.id in answers else None,
                'askParent': p == user and not user.answers_for_self,
                'asked': (asked or {}).get(event.id) if p == user else None,
            }
            for p in players if p.id in mine
        ],
    }
    if keeper:
        data['answers'] = [
            {'player': public_json(p), 'answer': answers[p.id].answer if p.id in answers else None} for p in players
        ]
    return data


def schedule_json(team, user, past=False, only=None):
    """The team's upcoming events, or its most recent past ones, as this user sees them. With only, just that event,
    for its own page, along with the team's id and name."""
    today = timezone.localdate()
    if only is not None:
        events = [only]
    else:
        events = team.events.filter(date__lt=today).order_by('-date', '-start') if past else team.events.filter(date__gte=today)
        events = list(events[:MAX_LISTED])
    players = players_on(team)
    rsvps = {}
    for rsvp in TeamEventRsvp.objects.filter(event__in=events, player__in=players):
        rsvps.setdefault(rsvp.event_id, {})[rsvp.player_id] = rsvp
    keeper = schedules(user, team)
    asked = {}
    if not user.answers_for_self:
        asked = dict(
            EventAsk.objects.filter(youth=user, status=EventAsk.Status.PENDING, team_event__in=events)
            .values_list('team_event_id', 'answer')
        )
    data = {
        # Nobody changes an archived team's schedule or answers for its events.
        'youSchedule': keeper and not team.archived_at,
        'archived': team.archived_at is not None,
        # Where the team plays: its events' time zone, unless one says otherwise.
        'timezone': team.timezone,
        'events': [event_json(e, user, players, rsvps.get(e.id, {}), keeper, asked) for e in events],
    }
    if data['youSchedule']:
        data['places'] = saved_places(team, user)
    if only is not None:
        data['team'] = {'id': team.id, 'name': team.name}
    return data


def saved_places(team, user):
    """Places to choose from when adding an event: the user's own coaching locations for the team's sport, and places
    already on the team's schedule."""
    found = {}
    for name, address in [
        *CoachLocation.objects.filter(coach=user, sport=team.sport, archived=False).values_list('name', 'address'),
        *team.events.exclude(location_name='').values_list('location_name', 'address').distinct(),
    ]:
        found.setdefault((name.lower(), address.lower()), {'name': name, 'address': address})
    return sorted(found.values(), key=lambda p: p['name'].lower())[:MAX_PLACES]


def find_team(request, team_id):
    found = Team.objects.select_related('league', 'division').filter(pk=team_id).first()
    if found is None or not can_see(request.user, found):
        return None, error('No such team.', status.HTTP_404_NOT_FOUND)
    return found, None


@api_view(['GET', 'POST'])
def team_events(request, team_id):
    """GET: the team's upcoming events, soonest first (?past=1: its past ones, latest first), for anyone who sees the
    team. POST, for whoever keeps its schedule, adds one: {kind (practice, game, or other), title (needed for other),
    date, start, end (minutes after midnight), arrive, locationName, address, opponent and homeAway (games), notes,
    repeatUntil}. repeatUntil adds it every week through that date. The team is told."""
    found, refused = find_team(request, team_id)
    if refused:
        return refused
    if request.method == 'GET':
        return Response(schedule_json(found, request.user, past=request.query_params.get('past') == '1'))
    if not schedules(request.user, found):
        return error("Only the team's coaches and manager can change its schedule.", status.HTTP_403_FORBIDDEN)
    if refused := archived(found):
        return refused
    event = TeamEvent(team=found, created_by=request.user)
    try:
        apply_event(event, request.data)
        repeat_until = request.data.get('repeatUntil')
        dates = [event.date]
        if repeat_until:
            last = parse_date(repeat_until)
            if last is None or last < event.date:
                raise ValueError('Repeat until a date after the first one.')
            if last > event.date + timedelta(weeks=MAX_REPEATS):
                raise ValueError('Repeat it for a year at most.')
            while dates[-1] + timedelta(weeks=1) <= last:
                dates.append(dates[-1] + timedelta(weeks=1))
    except ValueError as e:
        return error(str(e))
    with transaction.atomic():
        series = uuid.uuid4() if len(dates) > 1 else None
        made = []
        for day in dates:
            copy = TeamEvent(**{f.attname: getattr(event, f.attname) for f in TeamEvent._meta.concrete_fields if f.name != 'id'})
            copy.date, copy.series = day, series
            copy.save()
            made.append(copy)
    if made[-1].date >= timezone.localdate():
        tell_team(found, Notification.Kind.TEAM_EVENT_ADDED, made[0], request.user)
    return Response(schedule_json(found, request.user), status=status.HTTP_201_CREATED)


def find_event(request, event_id):
    found = TeamEvent.objects.select_related('team__league').filter(pk=event_id).first()
    if found is None or not can_see(request.user, found.team):
        return None, error('No such event.', status.HTTP_404_NOT_FOUND)
    return found, None


@api_view(['GET', 'PUT', 'DELETE'])
def team_event(request, event_id):
    """GET: the event on its own page, as the team's schedule shows it (for anyone who can see the team), with team
    {id, name}. PUT the same fields as adding one (not repeatUntil) changes this event; the team is told when its time or place
    changes, if it's still to come. DELETE cancels it: it stays on the schedule, marked canceled, and the team is
    told. Both for whoever keeps the team's schedule."""
    found, refused = find_event(request, event_id)
    if refused:
        return refused
    team = found.team
    if request.method == 'GET':
        return Response(schedule_json(team, request.user, only=found))
    if not schedules(request.user, team):
        return error("Only the team's coaches and manager can change its schedule.", status.HTTP_403_FORBIDDEN)
    if refused := archived(team):
        return refused
    upcoming = found.date >= timezone.localdate()
    if request.method == 'DELETE':
        if found.canceled:
            return error('It was already canceled.')
        found.canceled = True
        found.save()
        if upcoming:
            tell_team(team, Notification.Kind.TEAM_EVENT_CANCELED, found, request.user)
        return Response(schedule_json(team, request.user))
    if found.canceled:
        return error('It was canceled, so it can\'t be changed. Add a new one instead.')
    before = {f: getattr(found, f) for f in NEWS_FIELDS}
    try:
        apply_event(found, request.data)
    except ValueError as e:
        return error(str(e))
    found.save()
    if (upcoming or found.date >= timezone.localdate()) and any(getattr(found, f) != v for f, v in before.items()):
        tell_team(team, Notification.Kind.TEAM_EVENT_CHANGED, found, request.user)
    return Response(schedule_json(team, request.user))


@api_view(['PUT'])
def team_timezone(request, team_id):
    """PUT {timezone}: whoever keeps the team's schedule says where it plays. Its events follow, except ones given a
    time zone of their own."""
    found, refused = find_team(request, team_id)
    if refused:
        return refused
    if not schedules(request.user, found):
        return error("Only the team's coaches and manager can change its schedule.", status.HTTP_403_FORBIDDEN)
    if refused := archived(found):
        return refused
    try:
        found.timezone = check_timezone(request.data.get('timezone'))
    except ValueError as e:
        return error(str(e))
    found.save()
    # Events that had been given this time zone of their own now just follow the team's.
    found.events.filter(timezone=found.timezone).update(timezone='')
    return Response(schedule_json(found, request.user))


def rsvp_for(event, player, answer, by):
    """Records whether a player is coming, answered by by. Raises ValueError when it can't be answered."""
    if event.team.archived_at:
        raise ValueError(f"{event.team.name} is archived, so it can't be changed.")
    if answer not in TeamEventRsvp.Answer.values:
        raise ValueError('Answer going, maybe, or not going.')
    if event.canceled or event.date < timezone.localdate():
        raise ValueError("It's canceled or already happened.")
    TeamEventRsvp.objects.update_or_create(event=event, player=player, defaults={'answer': answer, 'answered_by': by})


@api_view(['PUT'])
def rsvp(request, event_id):
    """PUT {playerId, answer (going, maybe, or not_going)}: a player's family, an adult player, or a youth player
    their parents let RSVP (canRsvp) says whether they're coming. Not for canceled or past events. Settles what the
    player asked their parents to answer for it."""
    found, refused = find_event(request, event_id)
    if refused:
        return refused
    player = next((p for p in players_on(found.team) if p.id == parse_id(request.data.get('playerId'))), None)
    if player == request.user and not player.answers_for_self:
        return error('Ask a parent to answer for you.', status.HTTP_403_FORBIDDEN)
    if player is None or (player != request.user and request.user not in family_of(player)):
        return error('You can answer for yourself, or your children on the team.', status.HTTP_403_FORBIDDEN)
    if refused := archived(found.team):
        return refused
    try:
        with transaction.atomic():
            rsvp_for(found, player, request.data.get('answer'), request.user)
            end_event_asks(EventAsk.Status.ANSWERED, request.user, player, team_event=found)
    except ValueError as e:
        return error(str(e))
    return Response(schedule_json(found.team, request.user))


@api_view(['PUT', 'DELETE'])
def ask(request, event_id):
    """For a youth player whose parents answer for them: PUT {answer (going, maybe, or not_going)} asks their parents
    to RSVP that for them, changing what they asked before. DELETE takes it back. Their parents approve or decline it
    from their notifications."""
    found, refused = find_event(request, event_id)
    if refused:
        return refused
    youth = request.user
    if youth not in players_on(found.team):
        return error("You're not on this team.", status.HTTP_403_FORBIDDEN)
    if youth.answers_for_self:
        return error('You can answer for yourself.')
    if request.method == 'DELETE':
        end_event_asks(EventAsk.Status.CANCELED, youth, youth, team_event=found)
        return Response(schedule_json(found.team, youth))
    if refused := archived(found.team):
        return refused
    answer = request.data.get('answer')
    if answer not in TeamEventRsvp.Answer.values:
        return error('Answer going, maybe, or not going.')
    if found.canceled or found.date < timezone.localdate():
        return error("It's canceled or already happened.")
    try:
        ask_about_event(youth, answer, team_event=found)
    except ValueError as e:
        return error(str(e))
    return Response(schedule_json(found.team, youth))


@api_view(['GET'])
def coaching_day(request):
    """A coach's day, for Home: the first day from today, within a week, with something they run on it. {date,
    events, teamEvents}, or a null date with nothing coming up. events are their own events, with who's signed up.
    teamEvents are the events of the teams they coach or manage, with team {id, name} and every player's answer.
    Canceled ones are left out."""
    today = timezone.localdate()
    days = (today, today + timedelta(days=COACHING_DAY_AHEAD - 1))
    own = list(
        CoachEvent.objects.filter(CoachEvent.worked_by(request.user), canceled_at__isnull=True, date__range=days)
        .select_related('location', 'organization')
    )
    team_events = list(
        TeamEvent.objects.filter(
            team__staff__user=request.user, team__archived_at__isnull=True, canceled=False, date__range=days
        ).select_related('team').distinct().order_by('date', 'start')
    )
    dates = {e.date for e in own} | {e.date for e in team_events}
    if not dates:
        return Response({'date': None, 'events': [], 'teamEvents': []})
    day = min(dates)
    on_day = [e for e in team_events if e.date == day]
    answers = {}
    for rsvp in TeamEventRsvp.objects.filter(event__in=on_day):
        answers.setdefault(rsvp.event_id, {})[rsvp.player_id] = rsvp
    rosters = {}
    team_json = []
    for event in on_day:
        if event.team_id not in rosters:
            rosters[event.team_id] = players_on(event.team)
        team_json.append(
            event_json(event, request.user, rosters[event.team_id], answers.get(event.id, {}), keeper=True)
            | {'team': {'id': event.team_id, 'name': event.team.name}}
        )
    return Response({
        'date': day.isoformat(),
        'events': [coach_event_json(e, request.user) for e in own if e.date == day],
        'teamEvents': team_json,
    })
