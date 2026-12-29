"""Polls in team chats. Whoever runs the team (its coaches and manager, and its admins) asks a question with a few
answers to choose one from, and maybe a time it closes. Each player on the team gets one answer: an adult player gives
their own, and any of a youth's parents and guardians gives theirs, so a parent with two children on the team answers
twice. Everyone in the chat sees who answered what, and who gave each answer, until and after it closes."""

from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from accounts.models import Link, User, public_json

from .members import BANNED, banned, is_member, runs_chat
from .models import Conversation, Poll, PollOption, PollVote

MAX_QUESTION = 200
MAX_OPTION = 100
MIN_OPTIONS, MAX_OPTIONS = 2, 10
# How far ahead a poll can close.
MAX_OPEN_DAYS = 365


def team_players(team):
    """The players on the team now, by name."""
    return User.objects.filter(
        team_memberships__team=team, team_memberships__left_at__isnull=True, is_active=True,
    ).order_by('first_name', 'last_name', 'pk')


def answers_for(user, team):
    """The players on the team this person answers for: themselves, if they play on it, and their children on it."""
    children = set(Link.objects.filter(manager=user, deleted=False, member__type=User.Type.YOUTH).values_list('member', flat=True))
    return [p for p in team_players(team) if p.pk == user.pk or (p.type == User.Type.YOUTH and p.pk in children)]


def poll_json(poll, viewer, now=None):
    """A poll as this person sees it: each answer with the players who chose it and who chose it for them, the players
    who haven't answered yet, and the ones this person answers for."""
    now = now or timezone.now()
    message = poll.message
    team = message.conversation.team
    players = list(team_players(team))
    votes = list(poll.votes.select_related('player', 'voted_by').order_by('player__first_name', 'player__last_name'))
    chosen = {v.player_id: v.option_id for v in votes}
    closed = poll.closed(now)

    def vote_json(vote):
        by = vote.voted_by
        return {
            'player': public_json(vote.player),
            # Who answered for them, when it wasn't them. Null once that account is gone.
            'votedBy': public_json(by) if by and by.is_active and by.pk != vote.player_id else None,
        }

    return {
        'id': poll.id,
        'options': [
            {'id': o.id, 'text': o.text, 'votes': [vote_json(v) for v in votes if v.option_id == o.id and v.player.is_active]}
            for o in poll.options.all()
        ],
        'notVoted': [public_json(p) for p in players if p.pk not in chosen],
        'yours': [{'player': public_json(p), 'optionId': chosen.get(p.pk)} for p in answers_for(viewer, team)] if not closed else [],
        'closesAt': round(poll.closes_at.timestamp() * 1000) if poll.closes_at else None,
        'closed': closed,
        'canClose': not closed and runs_chat(viewer, team),
    }


def parse_poll(data, now):
    """(question, options, closes_at) from {question, options, closesAt}. Raises ValueError."""
    question = data.get('question')
    if not isinstance(question, str) or not question.strip():
        raise ValueError('Write a question.')
    question = question.strip()
    if len(question) > MAX_QUESTION:
        raise ValueError(f'Keep the question to {MAX_QUESTION} characters.')
    options = data.get('options')
    if not isinstance(options, list) or not all(isinstance(o, str) for o in options):
        raise ValueError('Write the answers people choose from.')
    options = [o.strip() for o in options if o.strip()]
    if not MIN_OPTIONS <= len(options) <= MAX_OPTIONS:
        raise ValueError(f'Give {MIN_OPTIONS} to {MAX_OPTIONS} answers to choose from.')
    if any(len(o) > MAX_OPTION for o in options):
        raise ValueError(f'Keep each answer to {MAX_OPTION} characters.')
    if len({o.lower() for o in options}) < len(options):
        raise ValueError('Each answer has to be different.')
    closes_at = None
    if data.get('closesAt') is not None:
        ms = data['closesAt']
        if isinstance(ms, bool) or not isinstance(ms, (int, float)):
            raise ValueError('Choose when the poll closes.')
        closes_at = datetime.fromtimestamp(ms / 1000, tz=dt_timezone.utc)
        if closes_at <= now:
            raise ValueError('Choose a closing time that hasn\'t passed.')
        if closes_at > now + timedelta(days=MAX_OPEN_DAYS):
            raise ValueError('A poll can stay open for up to a year.')
    return question, options, closes_at


@api_view(['POST'])
def create(request, conversation_id):
    """POST {question, options, closesAt}: asks the team a question, in its chat. options are 2 to 10 answers;
    closesAt (milliseconds, optional) is when it stops taking answers. Returns the message, with its poll."""
    from .views import error, find, message_json, post_message

    found, refused = find(request, conversation_id)
    if refused:
        return refused
    if found.kind != Conversation.Kind.TEAM or not runs_chat(request.user, found.team):
        return error("Only a team's coaches and admins can ask its chat a question.", status.HTTP_403_FORBIDDEN)
    now = timezone.now()
    try:
        question, options, closes_at = parse_poll(request.data, now)
    except ValueError as e:
        return error(str(e))
    message = post_message(request.user, found, question, poll={'options': options, 'closes_at': closes_at})
    if isinstance(message, Response):
        return message
    return Response(message_json(message, request.user), status=status.HTTP_201_CREATED)


def add_poll(message, options, closes_at):
    poll = Poll.objects.create(message=message, closes_at=closes_at)
    PollOption.objects.bulk_create(PollOption(poll=poll, text=text, position=i) for i, text in enumerate(options))
    return poll


def find_poll(request, poll_id):
    """(poll, None) for a poll in a chat this person is in, or (None, an error response)."""
    from .views import error

    poll = Poll.objects.select_related('message__conversation__team__league').filter(pk=poll_id).first()
    if poll is None or poll.message.removed_at or not is_member(request.user, poll.message.conversation):
        return None, error('No such poll.', status.HTTP_404_NOT_FOUND)
    return poll, None


def changed(message, now):
    message.changed_at = now
    message.save(update_fields=['changed_at'])


@api_view(['POST'])
def vote(request, poll_id):
    """POST {playerId, optionId}: answers for a player on the team, yourself or your child, or changes their answer.
    optionId null takes it back. Returns the message, with its poll."""
    from .views import an_id, error, message_json

    poll, refused = find_poll(request, poll_id)
    if refused:
        return refused
    team = poll.message.conversation.team
    now = timezone.now()
    if team.archived_at:
        return error(f"{team.name} is archived, so its polls can't be answered.")
    if poll.closed(now):
        return error('This poll is closed.')
    if banned(request.user):
        return error(BANNED, status.HTTP_403_FORBIDDEN)
    player = next((p for p in answers_for(request.user, team) if p.pk == an_id(request.data.get('playerId'))), None)
    if player is None:
        return error(f'You can only answer for yourself and your children on {team.name}.', status.HTTP_403_FORBIDDEN)
    option_id = request.data.get('optionId')
    with transaction.atomic():
        if option_id is None:
            poll.votes.filter(player=player).delete()
        else:
            option = poll.options.filter(pk=an_id(option_id)).first()
            if option is None:
                return error('Choose one of the answers.')
            PollVote.objects.update_or_create(poll=poll, player=player, defaults={'option': option, 'voted_by': request.user})
        changed(poll.message, now)
    return Response(message_json(poll.message, request.user))


@api_view(['POST'])
def close(request, poll_id):
    """Closes a poll before its closing time, for whoever runs the team. Returns the message, with its poll."""
    from .views import error, message_json

    poll, refused = find_poll(request, poll_id)
    if refused:
        return refused
    if not runs_chat(request.user, poll.message.conversation.team):
        return error("Only a team's coaches and admins can close its polls.", status.HTTP_403_FORBIDDEN)
    now = timezone.now()
    if not poll.closed(now):
        poll.closed_at = now
        poll.save(update_fields=['closed_at'])
        changed(poll.message, now)
    return Response(message_json(poll.message, request.user))
