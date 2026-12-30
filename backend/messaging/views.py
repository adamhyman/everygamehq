"""Messages between adults: two people, groups, team chats, and organizations and someone (models.py, members.py).
Anyone can start a conversation with any adult, unless that person blocked them; an organization only starts one by
sending someone a message from the Marketing page (outreach), and its admins answer there as the organization. Clients ask for new messages every few seconds while a conversation is
open (?after=), and for their conversations and unread count less often."""

from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from accounts.models import User, public_json
from accounts.profiles import parse_id
from organizations.models import Organization
from moderation.alerts import message_reported, person_reported
from moderation.models import MessagingBan
from moderation.reasons import parse_reason
from teams.models import Team

from . import news
from .members import (
    admin_team_chats, BANNED, banned, blocks, blocks_organization, can_message, can_post, chat_open, families_of,
    for_organization, guardians_of, in_team_chat, is_member, my_team_chats, organization_conversation_ids, people_in,
    ROLE_ORDER, runs_chat, state_of, team_labels, team_people,
)
from .models import Block, Conversation, Member, Message, PersonReport, Report
from .polls import add_poll, poll_json

MAX_TEXT = 5000
MAX_NAME = 60
# How many people a group can have, besides whoever started it.
MAX_GROUP = 50
# How many messages come at once.
PAGE = 50
# A team chat someone has never opened shows this much as unread.
UNREAD_DAYS = 7
# How many people a search finds.
MAX_FOUND = 20
# How many people reporting a message hides it from everyone while staff review it.
HIDE_AFTER_REPORTS = 2

# What a message needs looked up with it to show it.
MESSAGE_RELATED = (
    'sender', 'poll', 'coach_message__sender', 'coach_message__organization', 'coach_message__event__location',
    'coach_message__event__coach', 'coach_message__event__organization',
)

ROLE_LABELS = {
    'coach': 'Coach', 'manager': 'Team manager', 'admin': 'Admin', 'player': 'Player',
    'family': 'Parent or guardian',
}


def an_id(value):
    """An id sent as a number, or as digits in a query string."""
    return int(value) if isinstance(value, str) and value.isdigit() else parse_id(value)


def error(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({'error': message}, status=code)


def not_for_youth():
    return error(
        "Messages are for adults. Your parent or guardian gets messages for you.", status.HTTP_403_FORBIDDEN,
    )


def millis(moment):
    return round(moment.timestamp() * 1000) if moment else None


def person_json(user):
    """Who someone is, or None once their account is turned off or deleted."""
    return public_json(user) if user and user.is_active else None


def message_json(message, viewer=None, reported=None):
    """A message. With viewer, a poll's answers as that person sees them, and whether they reported it (reported: the
    ids of the messages they reported, if already looked up); without, only whether it's a poll, as the list of
    conversations shows the newest message. Removed messages, and ones hidden while staff review them, say nothing."""
    removed = message.removed_at is not None
    hidden = not removed and message.hidden_at is not None
    poll = getattr(message, 'poll', None) if not (removed or hidden) else None
    data = {
        'id': message.id,
        'conversationId': message.conversation_id,
        'sender': person_json(message.sender),
        'text': '' if removed or hidden else message.text,
        'removed': removed,
        'hidden': hidden,
        'createdAt': millis(message.created_at),
        'hasPoll': poll is not None,
        'marketing': marketing_json(message, viewer),
        'organization': sent_for(message),
    }
    if viewer is not None:
        data['poll'] = poll_json(poll, viewer) if poll else None
        if reported is None:
            reported = set(message.reports.filter(reported_by=viewer).values_list('message_id', flat=True))
        # They see it only if they choose to.
        data['youReported'] = message.id in reported
    return data


def organization_ref(organization):
    return {'id': organization.id, 'slug': organization.slug, 'name': organization.name}


def sent_for(message):
    """The organization a message was sent for, by one of its admins, in a conversation between it and someone; else
    None."""
    conversation = message.conversation
    if conversation.kind != Conversation.Kind.ORGANIZATION or message.sender_id == conversation.person_id:
        return None
    return organization_ref(conversation.organization)


def marketing_json(message, viewer):
    """For a message sent from the Marketing page: how many people it went to, the event it invites to, and for whoever
    got it, whether they've stopped its sender's Marketing messages since. None for any other message."""
    sent = message.coach_message
    if sent is None:
        return None
    data = {
        'from': sent.from_name(), 'organizationId': sent.organization_id, 'sentTo': sent.sent_to,
        'event': sent.event.notice_json() if sent.event_id else None,
    }
    if viewer is not None and viewer.pk != message.sender_id:
        data['stopped'] = sent.stopped_by(viewer)
    return data


def unread_count(user, conversation, state):
    found = conversation.messages.exclude(sender=user).filter(removed_at__isnull=True)
    if for_organization(user, conversation):
        # What the organization's other admins sent isn't news to its admins.
        found = found.filter(sender=conversation.person_id)
    if state:
        found = found.filter(pk__gt=state.last_read)
        if conversation.kind == Conversation.Kind.GROUP:
            found = found.filter(created_at__gte=state.joined_at)
    else:
        found = found.filter(created_at__gte=timezone.now() - timedelta(days=UNREAD_DAYS))
    return found.count()


def conversation_json(user, conversation, full=False):
    """A conversation as this person sees it. full adds who's in it, how far each has read, and what they can do."""
    state = conversation.members.filter(user=user).first()
    team = conversation.team
    # A team's chat in the list needs nothing from its roster, which takes the longest to work out.
    people = people_in(conversation) if full or not team else None
    last = conversation.messages.select_related(*MESSAGE_RELATED).last()
    cant_post = can_post(user, conversation)
    data = {
        'id': conversation.id,
        'kind': conversation.kind,
        'title': news.title_for(conversation, user, people),
        'name': conversation.name,
        'team': {'id': team.id, 'name': team.name} if team else None,
        'player': public_json(conversation.player) if conversation.player_id and conversation.player else None,
        'organization': organization_ref(conversation.organization) if conversation.organization_id else None,
        # Whether they answer here as the organization, as one of its admins.
        'asOrganization': for_organization(user, conversation),
        'coachesOnly': conversation.coaches_only,
        'muted': bool(state and state.muted),
        'unread': unread_count(user, conversation, state),
        'lastMessage': message_json(last) if last else None,
        'lastMessageAt': millis(conversation.last_message_at),
        'canPost': cant_post is None,
        'cantPost': cant_post,
    }
    if full:
        read = dict(conversation.members.values_list('user_id', 'last_read'))
        labels = team_labels(team) if team else {}

        def order(person):
            user_, role = person
            return (ROLE_ORDER.index(role) if role in ROLE_ORDER else 0, user_.full_name.lower(), user_.pk)

        data['members'] = [
            {
                'user': public_json(u), 'role': role, 'roleLabel': labels.get(u.pk) or ROLE_LABELS.get(role),
                'lastRead': read.get(u.pk, 0),
            }
            for u, role in sorted(people.items(), key=order)
        ]
        data['runsChat'] = bool(team) and runs_chat(user, team)
        # Whoever is in a conversation with only one other person can block them.
        if conversation.kind == Conversation.Kind.DIRECT:
            other = next((u for u in people if u != user), None)
            data['blocked'] = bool(other) and blocks(user, other)
        # And whoever an organization messages can block it.
        if conversation.kind == Conversation.Kind.ORGANIZATION and not data['asOrganization']:
            data['blocked'] = blocks_organization(user, conversation.organization)
    return data


def team_chat_unread(user, team):
    """How many messages are waiting for this person in a team's chat, for its page."""
    conversation = Conversation.objects.filter(team=team).first()
    if conversation is None:
        return 0
    return unread_count(user, conversation, conversation.members.filter(user=user).first())


def find(request, conversation_id):
    """(conversation, None) for one the user is in, or (None, an error response)."""
    found = Conversation.objects.select_related('team__league', 'player', 'organization', 'person').filter(pk=conversation_id).first()
    if found is None or not is_member(request.user, found):
        return None, error('No such conversation.', status.HTTP_404_NOT_FOUND)
    return found, None


def text_of(data, field='text', max_length=MAX_TEXT, required=True):
    value = data.get(field) or ''
    if not isinstance(value, str):
        raise ValueError(f'{field} must be text.')
    value = value.strip()
    if required and not value:
        raise ValueError('Write a message.')
    if len(value) > max_length:
        raise ValueError(f'Keep it to {max_length} characters.')
    return value


def adult(user_id, me):
    """The active adult with this id, other than me. Raises ValueError."""
    found = User.objects.filter(pk=parse_id(user_id), is_active=True).first()
    if found is None or found == me:
        raise ValueError('No such person.')
    if found.type != User.Type.ADULT:
        raise ValueError("Messages are only between adults. Message the player's parents or guardians instead.")
    return found


def check_not_blocked(people, me):
    for person in people:
        if blocks(person, me):
            raise ValueError(f"You can't message {person.full_name or 'this person'}.")


@api_view(['GET'])
def unread(request):
    """{unread}: how many messages are waiting, across all your conversations, for the badge."""
    if not can_message(request.user):
        return Response({'unread': 0})
    return Response({'unread': sum(c['unread'] for c in listed(request.user))})


def listed(user):
    """Every conversation this person is in, as JSON, newest message first. A team's chat is made the first time."""
    teams = list({*my_team_chats(user), *admin_team_chats(user)})
    have = set(Conversation.objects.filter(team__in=teams).values_list('team_id', flat=True))
    for team in teams:
        if team.pk not in have:
            Conversation.objects.get_or_create(kind=Conversation.Kind.TEAM, team=team)
    found = Conversation.objects.filter(
        Q(members__user=user, members__left_at__isnull=True, kind__in=[Conversation.Kind.DIRECT, Conversation.Kind.GROUP])
        | Q(team__in=teams)
        | Q(pk__in=organization_conversation_ids(user)),
    ).distinct().select_related('team__league', 'player', 'organization', 'person')
    found = [conversation_json(user, c) for c in found]

    def unanswered(c):
        # Their own Marketing message, or their organization's, with nothing since: it doesn't move the conversation
        # up their list.
        last = c['lastMessage']
        if not (last and last['marketing']):
            return False
        return c['asOrganization'] or bool(last['sender'] and last['sender']['id'] == user.pk)

    # Ones with no messages yet after the rest: a team's chat nobody has posted in. Last of all, the ones waiting for
    # an answer to their Marketing message, newest first.
    return sorted(found, key=lambda c: (not unanswered(c), c['lastMessageAt'] or 0, c['id']), reverse=True)


@api_view(['GET', 'POST'])
def conversations(request):
    """GET: your conversations. POST {userId} starts one with someone (or opens the one you have); POST {userIds, name}
    starts a group; POST {playerId, name} starts a group with all of a youth's parents and guardians. Any of them with
    text sends it as the first message. Returns the conversation, full."""
    me = request.user
    if not can_message(me):
        return not_for_youth()
    if request.method == 'GET':
        return Response({'conversations': listed(me)})
    if banned(me):
        return error(BANNED, status.HTTP_403_FORBIDDEN)
    data = request.data
    try:
        first = text_of(data, required=False)
        name = text_of(data, 'name', MAX_NAME, required=False)
        if data.get('userId') is not None:
            other = adult(data.get('userId'), me)
            check_not_blocked([other], me)
            conversation = direct(me, other)
        elif data.get('playerId') is not None:
            conversation = family_group(me, data.get('playerId'), name)
        else:
            ids = data.get('userIds')
            if not isinstance(ids, list) or not ids:
                raise ValueError('Choose who to message.')
            people = {adult(i, me) for i in ids}
            if len(people) > MAX_GROUP:
                raise ValueError(f'A group can have up to {MAX_GROUP} people besides you.')
            check_not_blocked(people, me)
            conversation = direct(me, people.pop()) if len(people) == 1 else group(me, people, name)
    except ValueError as e:
        return error(str(e))
    if first:
        sent = post_message(me, conversation, first)
        if isinstance(sent, Response):
            return sent
    return Response(conversation_json(me, conversation, full=True), status=status.HTTP_201_CREATED)


def direct(me, other):
    pair = Conversation.pair_of(me, other)
    with transaction.atomic():
        conversation, made = Conversation.objects.get_or_create(
            pair=pair, defaults={'kind': Conversation.Kind.DIRECT, 'started_by': me},
        )
        if made:
            Member.objects.bulk_create([Member(conversation=conversation, user=u) for u in (me, other)])
    return conversation


def with_organization(organization, person):
    """The conversation between an organization and someone, started the first time it messages them."""
    return Conversation.objects.get_or_create(kind=Conversation.Kind.ORGANIZATION, organization=organization, person=person)[0]


def group(me, people, name, player=None):
    with transaction.atomic():
        conversation = Conversation.objects.create(kind=Conversation.Kind.GROUP, name=name, player=player, started_by=me)
        Member.objects.bulk_create([Member(conversation=conversation, user=u) for u in {me, *people}])
    return conversation


def family_group(me, player_id, name):
    """A group with all of a youth's parents and guardians, or the one this person already started with just them.
    Raises ValueError."""
    youth = families_of(me).filter(pk=parse_id(player_id)).first()
    if youth is None:
        raise ValueError('No such player.')
    people = set(guardians_of(youth)) - {me}
    if not people:
        raise ValueError(f'{youth.first_name} has no other parents or guardians on EveryGameHQ to message.')
    check_not_blocked(people, me)
    wanted = {me.pk, *(u.pk for u in people)}
    for found in Conversation.objects.filter(kind=Conversation.Kind.GROUP, player=youth, started_by=me, name=name):
        if set(found.members.filter(left_at__isnull=True).values_list('user_id', flat=True)) == wanted:
            return found
    return group(me, people, name, player=youth)


@api_view(['GET'])
def team_chat(request, team_id):
    """A team's chat, as GET /api/conversations/<id>/ returns it, made the first time it's opened."""
    if not can_message(request.user):
        return not_for_youth()
    team = Team.objects.select_related('league').filter(pk=team_id).first()
    if team is None or not chat_open(team) or not in_team_chat(request.user, team):
        return error('No such team chat.', status.HTTP_404_NOT_FOUND)
    conversation = Conversation.objects.get_or_create(kind=Conversation.Kind.TEAM, team=team)[0]
    return messages_page(request, conversation)


def messages_page(request, conversation):
    """The conversation, full, with its newest messages, oldest first. ?before=<message id> gets the ones before
    that instead, and ?after=<message id> the ones since. more: whether there are older ones than these.
    ?since=<checkedAt from before> adds changed: older messages removed, or whose polls were answered or closed, since
    then. checkedAt is when this was looked up, for the next ?since."""
    state_of(request.user, conversation)
    now = timezone.now()
    query = request.query_params
    found = conversation.messages.select_related(*MESSAGE_RELATED)
    changed = []
    if query.get('after'):
        after = an_id(query['after']) or 0
        if since := an_id(query.get('since')):
            moment = datetime.fromtimestamp(since / 1000, tz=dt_timezone.utc)
            changed = list(found.filter(pk__lte=after, changed_at__gt=moment))
        found = found.filter(pk__gt=after)
        listed_, more = list(found[:PAGE * 4]), None
    else:
        if query.get('before'):
            found = found.filter(pk__lt=an_id(query['before']) or 0)
        newest = list(found.order_by('-id')[:PAGE + 1])
        more = len(newest) > PAGE
        listed_ = newest[:PAGE][::-1]
    reported = set(Report.objects.filter(reported_by=request.user, message__conversation=conversation).values_list('message_id', flat=True))
    return Response({
        'conversation': conversation_json(request.user, conversation, full=True),
        'messages': [message_json(m, request.user, reported) for m in listed_],
        'more': more,
        'changed': [message_json(m, request.user, reported) for m in changed],
        'checkedAt': millis(now),
    })


@api_view(['GET', 'PATCH'])
def conversation(request, conversation_id):
    """GET: see messages_page. PATCH {muted} stops (or starts) pushes and emails about it, for you; {coachesOnly}, for
    whoever runs a team, lets only them post in its chat; {name} renames a group, for anyone in it."""
    found, refused = find(request, conversation_id)
    if refused:
        return refused
    if request.method == 'GET':
        return messages_page(request, found)
    data = request.data
    if 'muted' in data:
        if not isinstance(data['muted'], bool):
            return error('Choose whether to mute it.')
        state = state_of(request.user, found)
        state.muted = data['muted']
        state.save(update_fields=['muted'])
    if 'coachesOnly' in data:
        if found.kind != Conversation.Kind.TEAM or not runs_chat(request.user, found.team):
            return error("Only a team's coaches choose who posts in its chat.", status.HTTP_403_FORBIDDEN)
        if not isinstance(data['coachesOnly'], bool):
            return error('Choose whether only coaches post.')
        found.coaches_only = data['coachesOnly']
        found.save(update_fields=['coaches_only'])
    if 'name' in data:
        if found.kind != Conversation.Kind.GROUP:
            return error('Only groups have names.')
        try:
            found.name = text_of(data, 'name', MAX_NAME, required=False)
        except ValueError as e:
            return error(str(e))
        found.save(update_fields=['name'])
    return Response(conversation_json(request.user, found, full=True))


def post_message(user, conversation, text, poll=None):
    """Sends it, or returns an error response. poll: {options, closes_at} makes it a poll, with text its question."""
    cant = can_post(user, conversation)
    if cant:
        return error(cant, status.HTTP_403_FORBIDDEN)
    with transaction.atomic():
        message = Message.objects.create(conversation=conversation, sender=user, text=text)
        if poll:
            add_poll(message, poll['options'], poll['closes_at'])
        conversation.last_message_at = message.created_at
        conversation.save(update_fields=['last_message_at'])
        state = state_of(user, conversation)
        state.last_read = message.pk
        state.save(update_fields=['last_read'])
        transaction.on_commit(lambda: news.tell(message))
    return message


@api_view(['POST'])
def send(request, conversation_id):
    """POST {text}: sends a message. Returns it."""
    found, refused = find(request, conversation_id)
    if refused:
        return refused
    try:
        text = text_of(request.data)
    except ValueError as e:
        return error(str(e))
    sent = post_message(request.user, found, text)
    if isinstance(sent, Response):
        return sent
    return Response(message_json(sent, request.user), status=status.HTTP_201_CREATED)


@api_view(['POST'])
def read(request, conversation_id):
    """POST {messageId}: you've seen up to this message."""
    found, refused = find(request, conversation_id)
    if refused:
        return refused
    upto = found.messages.filter(pk__lte=parse_id(request.data.get('messageId')) or 0).order_by('-id').first()
    state = state_of(request.user, found)
    if upto and upto.pk > state.last_read:
        state.last_read = upto.pk
        state.save(update_fields=['last_read'])
    return Response({'lastRead': state.last_read})


@api_view(['POST'])
def leave(request, conversation_id):
    """Leaves a group. You stop seeing it until someone in it adds you again."""
    found, refused = find(request, conversation_id)
    if refused:
        return refused
    if found.kind != Conversation.Kind.GROUP:
        return error('You can only leave groups. You can mute this conversation instead.')
    found.members.filter(user=request.user).update(left_at=timezone.now())
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(['POST'])
def add_members(request, conversation_id):
    """POST {userIds}: anyone in a group adds people to it. They see its messages from before too."""
    found, refused = find(request, conversation_id)
    if refused:
        return refused
    if found.kind != Conversation.Kind.GROUP:
        return error('You can only add people to groups.')
    ids = request.data.get('userIds')
    try:
        if not isinstance(ids, list) or not ids:
            raise ValueError('Choose who to add.')
        people = {adult(i, request.user) for i in ids}
        check_not_blocked(people, request.user)
        if len(people_in(found)) + len(people) > MAX_GROUP + 1:
            raise ValueError(f'A group can have up to {MAX_GROUP + 1} people.')
    except ValueError as e:
        return error(str(e))
    now = timezone.now()
    for person in people:
        member, made = Member.objects.get_or_create(conversation=found, user=person)
        if not made and member.left_at:
            member.left_at, member.joined_at = None, now
            member.save(update_fields=['left_at', 'joined_at'])
    return Response(conversation_json(request.user, found, full=True))


def find_message(request, message_id):
    found = Message.objects.select_related('conversation__team__league', 'sender').filter(pk=message_id).first()
    if found is None or not is_member(request.user, found.conversation):
        return None, error('No such message.', status.HTTP_404_NOT_FOUND)
    return found, None


@api_view(['DELETE'])
def message(request, message_id):
    """Removes a message: your own, or in a team's chat, anyone's for whoever runs the team. It shows as removed, but
    EveryGameHQ keeps what it said. Returns it."""
    found, refused = find_message(request, message_id)
    if refused:
        return refused
    conversation = found.conversation
    team_runner = conversation.kind == Conversation.Kind.TEAM and runs_chat(request.user, conversation.team)
    if found.sender != request.user and not team_runner:
        return error('You can only remove your own messages.', status.HTTP_403_FORBIDDEN)
    if found.removed_at is None:
        found.removed_at, found.removed_by = timezone.now(), request.user
        found.changed_at = found.removed_at
        found.save(update_fields=['removed_at', 'removed_by', 'changed_at'])
    return Response(message_json(found, request.user))


@api_view(['POST'])
def report(request, message_id):
    """POST {reason, details}: reports someone else's message to EveryGameHQ, with why (moderation/reasons.py) and maybe
    more in their own words. They stop seeing it, and once a second person reports it, so does everyone, until staff
    review it. Returns the message."""
    found, refused = find_message(request, message_id)
    if refused:
        return refused
    if found.sender == request.user:
        return error("You can't report your own message. You can remove it instead.")
    try:
        category, details = parse_reason(request.data)
    except ValueError as e:
        return error(str(e))
    with transaction.atomic():
        _, made = Report.objects.get_or_create(
            message=found, reported_by=request.user, resolved_at=None, defaults={'category': category, 'reason': details},
        )
        if made:
            message_reported(found, request.user, category)
        open_reports = found.reports.filter(resolved_at__isnull=True).values('reported_by').distinct().count()
        if open_reports >= HIDE_AFTER_REPORTS and found.hidden_at is None and found.removed_at is None:
            found.hidden_at = found.changed_at = timezone.now()
            found.save(update_fields=['hidden_at', 'changed_at'])
    return Response(message_json(found, request.user), status=status.HTTP_201_CREATED)


@api_view(['POST'])
def report_person(request, conversation_id):
    """POST {reason, details}: in a conversation between two people, reports the other one to EveryGameHQ, whose
    staff see their messages there with it. They aren't told who reported them."""
    found, refused = find(request, conversation_id)
    if refused:
        return refused
    if found.kind != Conversation.Kind.DIRECT:
        return error('You can report someone from a conversation between the two of you, or report a message here.')
    other = found.members.exclude(user=request.user).select_related('user').first()
    if other is None:
        return error('This person is no longer on EveryGameHQ.')
    try:
        category, details = parse_reason(request.data)
    except ValueError as e:
        return error(str(e))
    _, made = PersonReport.objects.get_or_create(
        conversation=found, reported_by=request.user, resolved_at=None,
        defaults={'person': other.user, 'category': category, 'reason': details},
    )
    if made:
        person_reported(other.user, category)
    return Response({'detail': "Thanks for telling us. We'll look into it. You can also block them."}, status=status.HTTP_201_CREATED)


def blocks_json(user):
    found = Block.objects.filter(user=user).select_related('blocked', 'organization')
    return {
        'blocked': [public_json(b.blocked) for b in found if b.blocked and b.blocked.is_active],
        'organizations': [organization_ref(b.organization) for b in found if b.organization_id],
    }


@api_view(['GET', 'POST'])
def blocked(request):
    """GET: the people and organizations you blocked. POST {userId} blocks someone: they can't start conversations
    with you, add you to groups, or message you one to one. You're both still in groups and team chats you share. POST
    {organizationId} blocks an organization: it can't message you anymore."""
    if request.method == 'POST':
        if request.data.get('organizationId') is not None:
            org = Organization.objects.filter(pk=parse_id(request.data.get('organizationId'))).first()
            if org is None:
                return error('No such organization.', status.HTTP_404_NOT_FOUND)
            Block.objects.get_or_create(user=request.user, organization=org)
            return Response(blocks_json(request.user))
        try:
            other = adult(request.data.get('userId'), request.user)
        except ValueError as e:
            return error(str(e))
        Block.objects.get_or_create(user=request.user, blocked=other)
    return Response(blocks_json(request.user))


@api_view(['DELETE'])
def blocked_one(request, user_id):
    """Unblocks someone."""
    Block.objects.filter(user=request.user, blocked=user_id).delete()
    return Response(blocks_json(request.user))


@api_view(['DELETE'])
def blocked_organization(request, organization_id):
    """Lets an organization message you again."""
    Block.objects.filter(user=request.user, organization=organization_id).delete()
    return Response(blocks_json(request.user))


@api_view(['GET'])
def people(request):
    """Who to message. ?q= finds adults by name or username (at least 2 letters). Without it: the people in your team
    chats, with who they are on which team, and the youth whose parents and guardians you can message as a group."""
    me = request.user
    if not can_message(me):
        return not_for_youth()
    q = (request.query_params.get('q') or '').strip()
    if q:
        if len(q) < 2:
            return Response({'people': []})
        words = q.split()
        found = User.objects.filter(is_active=True, type=User.Type.ADULT).exclude(pk=me.pk)
        # Nobody finds people EveryGameHQ stopped from messaging.
        found = found.exclude(pk__in=MessagingBan.objects.current().values('user'))
        for word in words:
            found = found.filter(
                Q(first_name__istartswith=word) | Q(last_name__istartswith=word) | Q(username__istartswith=word.lower())
            )
        found = found.order_by('first_name', 'last_name')[:MAX_FOUND]
        return Response({'people': [{'user': public_json(u), 'about': []} for u in found]})
    known = {}
    for team in my_team_chats(me).select_related('league'):
        for user, role in team_people(team).items():
            if user != me:
                known.setdefault(user, []).append(f'{ROLE_LABELS[role]}, {team.name}')
    families = []
    for youth in families_of(me).order_by('first_name', 'last_name'):
        guardians = [u for u in guardians_of(youth).order_by('first_name', 'last_name') if u != me]
        if guardians:
            families.append({'player': public_json(youth), 'guardians': [public_json(u) for u in guardians]})
    return Response({
        'people': [
            {'user': public_json(u), 'about': about}
            for u, about in sorted(known.items(), key=lambda p: (p[0].full_name.lower(), p[0].pk))
        ],
        'families': families,
    })
