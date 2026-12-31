"""Messages and event invites from coaches and organizations to the families of the players they've coached in the
last year (accounts/coaching.py), and people stopping them.

A youth's parents and guardians get them, never the youth; an adult player gets their own. Each person gets one,
however many of their children it's for, by email, or as a message in their conversation with the coach in Messages
(send_as_messages), as the coach chooses; never as a notification. Nobody who stopped messages from the sender gets
them, and nobody gets a second invite to the same event. The emails carry a link that stops them without logging in
(stop)."""

import logging
from datetime import timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse, HttpResponseBadRequest
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from accounts.coaching import COACHED_DAYS, coached_players, org_coached_players, started_within
from accounts.mail import send
from accounts.models import Link, Notification, PushDevice, SentEmail, User, public_json
from accounts.notify import CATEGORY, emails_on, in_background, page, pushes_on, settings_note
from accounts.profiles import parse_id
from messaging import news
from messaging.members import BANNED, banned, state_of
from messaging.models import Block, Conversation, Member, Message
from messaging.views import direct, with_organization
from organizations.models import Organization
from scheduling.models import CoachEvent, EventSignup
from scheduling.times import clock

from .contacts import contact_center
from .fill import check, event_values, fill, person_values
from .models import BlockedSender, CoachMessage, MessageCopy

MAX_SUBJECT = 120
MAX_TEXT = 5000
# How many sent messages the list shows.
SENT_SHOWN = 50
# How many upcoming events a message can invite to are listed.
UPCOMING_SHOWN = 50
# How many messages and invites a coach, or an organization, can send in a week, so families aren't flooded.
WEEKLY_LIMIT = 5
LIMIT_PERIOD = timedelta(days=7)
# Who of the players coached a message can be for.
PLAYER_CHOICES = ('all', 'youth', 'adults')
STOP_SALT = 'outreach-stop'
MESSAGES = CATEGORY['messages']
VIA = CoachMessage.Via

logger = logging.getLogger(__name__)


def error(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({'error': message}, status=code)


def an_id(value):
    """An id sent as a number, or as digits in a query string."""
    return int(value) if isinstance(value, str) and value.isdigit() else parse_id(value)


def find_sender(request, organization_id):
    """(organization, None) for one of its admins sending as the organization, (None, None) for a coach sending as
    themselves, or (None, an error response)."""
    if organization_id is not None:
        org = Organization.objects.filter(pk=an_id(organization_id)).first()
        if org is None or not org.is_admin(request.user):
            return None, error("Only an organization's admins send its messages.", status.HTTP_403_FORBIDDEN)
        return org, None
    if not request.user.is_coach:
        return None, error("Only coaches send messages to the families of players they've coached.", status.HTTP_403_FORBIDDEN)
    return None, None


def find_event(request, event_id):
    """(event, None) for an event the user runs that people can still sign up for, or (None, an error response)."""
    event = CoachEvent.objects.select_related('organization', 'location', 'coach').filter(pk=an_id(event_id)).first()
    if event is None or not event.runs(request.user):
        return None, error('No such event.', status.HTTP_404_NOT_FOUND)
    if event.canceled:
        return None, error('This event is canceled, so nobody can be invited to it.')
    if event.started():
        return None, error('This event has started, so sign-ups are closed.')
    return event, None


def find_sender_or_event(request, data):
    """(organization, event, None) for what the request is from and about, or (None, None, an error response). An
    invite to an organization's event is from the organization."""
    if data.get('eventId') is not None:
        event, refused = find_event(request, data.get('eventId'))
        return (None, None, refused) if refused else (event.organization, event, None)
    organization, refused = find_sender(request, data.get('organizationId'))
    return organization, None, refused


def past_events(sender, organization):
    """The events that started in the last year whose players a message can be for: the organization's, or the ones
    the coach worked."""
    events = CoachEvent.objects.filter(organization=organization) if organization else CoachEvent.objects.filter(
        CoachEvent.worked_by(sender)
    )
    found = started_within(events.select_related('location', 'coach', 'organization'), COACHED_DAYS)
    return sorted(found, key=lambda e: e.starts_at(), reverse=True)


def upcoming_events(sender, organization):
    """The events they can invite people to: the organization's, or the coach's own, that haven't started."""
    events = CoachEvent.objects.filter(organization=organization) if organization else CoachEvent.objects.filter(
        coach=sender, organization__isnull=True
    )
    events = events.filter(canceled_at__isnull=True, date__gte=timezone.localdate() - timedelta(days=1))
    return [e for e in events.select_related('location', 'coach', 'organization')[:UPCOMING_SHOWN] if not e.started()]


def read_filters(data, sender, organization):
    """The filters sent with a message, checked: {minAge, maxAge, noAge, eventIds, players}. Raises ValueError."""
    found = data.get('filters') or {}
    if not isinstance(found, dict):
        raise ValueError('filters must be an object.')
    filters = {}
    for name in ('minAge', 'maxAge'):
        value = found.get(name)
        if value is None or value == '':
            continue
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 120:
            raise ValueError('Ages are whole numbers of years.')
        filters[name] = value
    if filters.get('minAge', 0) > filters.get('maxAge', 120):
        raise ValueError("The youngest age can't be more than the oldest.")
    if found.get('noAge'):
        filters['noAge'] = True
    ids = found.get('eventIds') or []
    if not isinstance(ids, list) or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
        raise ValueError('eventIds must be a list of ids.')
    if ids:
        known = {e.pk for e in past_events(sender, organization)}
        if not set(ids) <= known:
            raise ValueError('Choose from your events in the last year.')
        filters['eventIds'] = sorted(set(ids))
    players = found.get('players') or 'all'
    if players not in PLAYER_CHOICES:
        raise ValueError('players must be all, youth, or adults.')
    if players != 'all':
        filters['players'] = players
    return filters


def fits(player, filters):
    """Whether a player is one the filters are for."""
    kind = filters.get('players')
    if (kind == 'youth' and player.type != User.Type.YOUTH) or (kind == 'adults' and player.type == User.Type.YOUTH):
        return False
    if 'minAge' in filters or 'maxAge' in filters:
        age = player.age
        if age is None:
            return bool(filters.get('noAge'))
        return filters.get('minAge', 0) <= age <= filters.get('maxAge', 200)
    return True


def read_via(data, sender, organization):
    """How a message is sent: email, or message (in Messages), checked. Raises ValueError."""
    via = data.get('via') or VIA.EMAIL
    if via not in VIA.values:
        raise ValueError('Send it by email or as a message.')
    if via == VIA.MESSAGE and banned(sender):
        raise ValueError(BANNED)
    return via


def audience(sender, organization=None, event=None, filters=None, via=VIA.EMAIL):
    """Who it goes to: [(player, [the people who get it for them])], players by name, only the ones the filters are
    for. For an event, players already signed up are left out, and so is anyone already invited to it, and anyone who
    stopped the sender's ones sent this way. As a message, so is anyone who blocked the sender in Messages."""
    filters = filters or {}
    ids = org_coached_players(organization) if organization else coached_players(sender)
    if event:
        ids -= set(event.signups.values_list('person_id', flat=True))
    if filters.get('eventIds'):
        ids &= set(EventSignup.objects.filter(event__in=filters['eventIds']).values_list('person_id', flat=True))
    players = list(User.objects.filter(pk__in=ids, is_active=True).order_by('first_name', 'last_name'))
    players = [p for p in players if fits(p, filters)]
    families = {}
    youth = [p.pk for p in players if p.type == User.Type.YOUTH]
    for link in Link.objects.filter(member__in=youth, deleted=False, manager__is_active=True).select_related('manager'):
        families.setdefault(link.member_id, []).append(link.manager)
    left_out = {sender.pk} | set(
        BlockedSender.objects.stopped().filter(**({'organization': organization} if organization else {'coach': sender}))
        .filter(**{'messages' if via == VIA.MESSAGE else 'emails': True}).values_list('user_id', flat=True)
    )
    if via == VIA.MESSAGE:
        blocked = {'organization': organization} if organization else {'blocked': sender}
        left_out |= set(Block.objects.filter(**blocked).values_list('user_id', flat=True))
    if event:
        left_out |= set(
            MessageCopy.objects.filter(message__event=event, message__sent_at__isnull=False).values_list('user_id', flat=True)
        )
        # Invites sent before they went by email alone were notifications.
        left_out |= set(
            Notification.objects.filter(kind=Notification.Kind.EVENT_INVITE, coach_message__event=event)
            .values_list('user_id', flat=True)
        )
    found = []
    for player in players:
        people = families.get(player.pk, []) if player.type == User.Type.YOUTH else [player]
        found.append((player, sorted((u for u in people if u.pk not in left_out), key=lambda u: u.full_name)))
    return found


def no_birth_date(sender, organization, event, filters):
    """How many players an age filter leaves out because nobody added their date of birth, so the coach can choose to
    include them."""
    if filters.get('noAge') or not ({'minAge', 'maxAge'} & filters.keys()):
        return 0
    everyone = audience(sender, organization, event, {**filters, 'noAge': True})
    return sum(1 for player, _ in everyone if player.birth_date is None)


def recipients(found):
    """[(person, [their players it's for])], each person once. Someone who's a player and a parent in it gets it
    about their children."""
    people = {}
    for player, to in found:
        for person in to:
            people.setdefault(person.pk, (person, []))[1].append(player)
    for person, players in people.values():
        if len(players) > 1 and person in players:
            players.remove(person)
    return sorted(people.values(), key=lambda row: row[0].full_name)


def not_told(sender, organization, people):
    """How many of these people won't hear about a message from sender, or the organization, in Messages until they
    next open EveryGameHQ: nothing goes to their phones, they turned off emails about messages, or they muted their
    conversation with sender, or the organization."""
    ids = [p.pk for p in people]
    phones = set(PushDevice.objects.filter(user__in=ids).values_list('user_id', flat=True))
    if organization:
        theirs = Q(conversation__organization=organization, conversation__kind=Conversation.Kind.ORGANIZATION)
    else:
        theirs = Q(conversation__pair__in={Conversation.pair_of(sender, p) for p in people})
    muted = set(Member.objects.filter(theirs, user__in=ids, muted=True).values_list('user_id', flat=True))

    def told(person):
        if person.pk in muted:
            return False
        pushed = person.pk in phones and pushes_on(person, MESSAGES)
        return pushed or bool(person.email and person.email_verified and emails_on(person, MESSAGES))

    return sum(1 for p in people if not told(p))


def audience_json(sender, organization, event, filters, via):
    found = audience(sender, organization, event, filters, via)
    people = recipients(found)
    everyone = [person for person, _ in people]
    return {
        'players': [{'player': public_json(p), 'to': [u.full_name or 'No name' for u in to]} for p, to in found],
        # Each person once, however many of their children it's for.
        'recipients': len(people),
        # What each person's fill-ins will be, to preview the message as they'll get it.
        'people': [
            {'name': person.full_name or 'No name', 'adult': players == [person], 'fill': person_values(person, players)}
            for person, players in people
        ],
        'fill': event_values(event),
        'noBirthDate': no_birth_date(sender, organization, event, filters),
        # How many of them won't get it by email (no verified email, or they turned off emails from coaches), or as a
        # message, won't be told about it.
        'notReached': not_told(sender, organization, everyone) if via == VIA.MESSAGE else sum(1 for p in everyone if not emailable(p)),
    }


@api_view(['POST'])
def audience_view(request):
    """POST {organizationId} or {eventId}, with filters and via: who a message, or an invite to the event, would go to
    now, and their fill-ins."""
    organization, event, refused = find_sender_or_event(request, request.data)
    if refused:
        return refused
    try:
        filters = read_filters(request.data, request.user, organization)
        via = read_via(request.data, request.user, organization)
    except ValueError as e:
        return error(str(e))
    return Response(audience_json(request.user, organization, event, filters, via))


def event_json(event):
    return {**event.notice_json(), 'minAge': event.min_age, 'maxAge': event.max_age}


def sent_lately(sender, organization):
    """The messages sent in the last week, oldest first, that count toward the weekly limit."""
    found = CoachMessage.objects.filter(sent_at__gt=timezone.now() - LIMIT_PERIOD, organization=organization)
    if organization is None:
        found = found.filter(sender=sender)
    return list(found.order_by('sent_at'))


@api_view(['GET'])
def builder(request):
    """GET ?organizationId=: what writing a message needs: the events it can invite to, the past ones whose players it
    can be for, and how many more can be sent this week."""
    organization, refused = find_sender(request, request.query_params.get('organizationId'))
    if refused:
        return refused
    lately = sent_lately(request.user, organization)
    return Response({
        'upcoming': [event_json(e) for e in upcoming_events(request.user, organization)],
        'past': [event_json(e) for e in past_events(request.user, organization)],
        'weeklyLimit': WEEKLY_LIMIT,
        'sentThisWeek': len(lately),
        'nextAt': round((lately[0].sent_at + LIMIT_PERIOD).timestamp() * 1000) if len(lately) >= WEEKLY_LIMIT else None,
        # Whether it can be sent as a message in Messages, not only by email.
        'canMessage': not banned(request.user),
    })


def text_of(data, field, max_length, required):
    value = data.get(field) or ''
    if not isinstance(value, str):
        raise ValueError(f'{field} must be text.')
    value = value.strip()
    if required and not value:
        raise ValueError('Write a subject.' if field == 'subject' else 'Write a message.')
    if len(value) > max_length:
        raise ValueError(f'Keep the {field} to {max_length} characters.')
    return value


def mine(request, sent):
    """The messages whoever's asking sent, or that the organization sent."""
    found = CoachMessage.objects.filter(organization=sent['organization'])
    return found.filter(sender=request.user) if sent['organization'] is None else found


@api_view(['GET', 'POST'])
def messages(request):
    """GET ?organizationId=: the messages and invites you sent as a coach, or that the organization sent, newest
    first, and the drafts. POST {organizationId, via, subject, text, adultText, filters} sends a message; POST
    {eventId, via, text, adultText, filters} sends an invite to the event, with text optional. Either goes to the
    audience (see audience_view) by email, or with via: message, in Messages, each with their names filled in. With draft: true, it's saved, not sent.
    Returns the message, with sentTo."""
    if request.method == 'GET':
        organization, refused = find_sender(request, request.query_params.get('organizationId'))
        if refused:
            return refused
        found = mine(request, {'organization': organization}).select_related(
            'sender', 'organization', 'event__location', 'event__coach', 'event__organization'
        )
        return Response({
            'messages': [m.to_json() for m in found.filter(sent_at__isnull=False)[:SENT_SHOWN]],
            'drafts': [m.to_json() for m in found.filter(sent_at__isnull=True).order_by('-updated_at')],
        })
    return save(request, CoachMessage(sender=request.user))


@api_view(['PUT', 'DELETE'])
def message_one(request, message_id):
    """A draft: PUT changes it, as POST to messages takes, and sends it unless draft is true. DELETE deletes it."""
    message = CoachMessage.objects.filter(pk=message_id, sent_at__isnull=True).select_related('organization').first()
    if message is None or not (message.organization.is_admin(request.user) if message.organization_id else message.sender_id == request.user.pk):
        return error('No such draft.', status.HTTP_404_NOT_FOUND)
    if request.method == 'DELETE':
        message.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
    # Whoever sends it is who it's from.
    message.sender = request.user
    return save(request, message)


def save(request, message):
    """Saves a message from what was sent, as a draft, or sends it."""
    data = request.data
    draft = bool(data.get('draft'))
    organization, event, refused = find_sender_or_event(request, data)
    if refused:
        return refused
    try:
        via = read_via(data, request.user, organization)
        # Messages in Messages have no subject.
        subject = '' if event or via == VIA.MESSAGE else text_of(data, 'subject', MAX_SUBJECT, required=not draft)
        text = text_of(data, 'text', MAX_TEXT, required=event is None and not draft)
        adult_text = text_of(data, 'adultText', MAX_TEXT, required=False)
        filters = read_filters(data, request.user, organization)
        for written in (subject, text, adult_text):
            check(written, event)
    except ValueError as e:
        return error(str(e))
    message.organization, message.event, message.subject, message.text = organization, event, subject, text
    message.adult_text, message.filters, message.via = adult_text, filters, via
    if draft:
        created = message.pk is None
        message.save()
        return Response(message.to_json(), status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    people = recipients(audience(request.user, organization, event, filters, via))
    if not people:
        return error(
            'Nobody to invite: everyone you could invite is signed up, already invited, or has no one to send it to.'
            if event else
            "Nobody to send it to. It goes to the families of players you've coached in the last year, on a team or "
            'at one of your events, that fit who you chose.'
        )
    lately = sent_lately(request.user, organization)
    if len(lately) >= WEEKLY_LIMIT:
        again = timezone.localtime(lately[0].sent_at + LIMIT_PERIOD, zoneinfo(request.user))
        who = 'The organization has' if organization else "You've"
        return error(
            f'{who} sent {WEEKLY_LIMIT} messages and invites this week, the most there can be. You can send another '
            f'on {again:%A, %B} {again.day} at {clock_time(again)}.'
        )
    values = event_values(event)
    with transaction.atomic():
        message.sent_to, message.sent_at = len(people), timezone.now()
        message.save()
        copies = MessageCopy.objects.bulk_create(
            MessageCopy(
                message=message, user=person,
                text=fill(adult_text if adult_text and players == [person] else text, person_values(person, players) | values),
            )
            for person, players in people
        )
        if via == VIA.MESSAGE:
            send_as_messages(message, copies)
    if via == VIA.EMAIL:
        transaction.on_commit(lambda: in_background(lambda: email_copies(message.pk)))
    return Response(message.to_json(), status=status.HTTP_201_CREATED)


def send_as_messages(message, copies):
    """Posts each person's copy in their conversation with whoever sent it, or with the organization, starting one if
    they have none. It doesn't move those conversations up the sender's list until someone answers
    (messaging/views.py: listed)."""
    sender, org = message.sender, message.organization
    for copy in copies:
        conversation = with_organization(org, copy.user) if org else direct(sender, copy.user)
        posted = Message.objects.create(conversation=conversation, sender=sender, text=copy.text, coach_message=message)
        conversation.last_message_at = posted.created_at
        conversation.save(update_fields=['last_message_at'])
        state = state_of(sender, conversation)
        state.last_read = posted.pk
        state.save(update_fields=['last_read'])
        transaction.on_commit(lambda posted=posted: news.tell(posted))


def zoneinfo(user):
    try:
        return ZoneInfo(user.timezone or 'UTC')
    except (ValueError, ZoneInfoNotFoundError):
        return ZoneInfo('UTC')


def clock_time(moment):
    return clock(moment.hour * 60 + moment.minute)


def block_json(user):
    found = BlockedSender.objects.stopped().filter(user=user).select_related('coach', 'organization')
    return {'blocked': [b.to_json() for b in found]}


def block(user, how, coach=None, organization=None, messages=None, emails=None):
    """Stops, or starts again, the ones a coach or organization sends as messages and by email: True stops them, False
    starts them, and None leaves them as they are. With neither given, both are stopped. Returns whether that stopped
    any they were getting until now."""
    if messages is None and emails is None:
        messages = emails = True
    current = BlockedSender.objects.stopped().filter(user=user, coach=coach, organization=organization).first()
    was = (current.messages, current.emails) if current else (False, False)
    now = (was[0] if messages is None else messages, was[1] if emails is None else emails)
    if now == was:
        return False
    with transaction.atomic():
        if current:
            current.restarted_at = timezone.now()
            current.save(update_fields=['restarted_at'])
        if any(now):
            BlockedSender.objects.create(
                user=user, coach=coach, organization=organization, messages=now[0], emails=now[1], how=how,
            )
    return now[0] > was[0] or now[1] > was[1]


@api_view(['GET', 'POST'])
def blocked(request):
    """GET: the coaches and organizations you stopped messages from. POST {coachId} or {organizationId} stops them;
    with stopMessages or stopEmails (true or false), only the ones sent that way are stopped or started again."""
    if request.method == 'POST':
        data = request.data
        ways = {}
        for key, way in (('stopMessages', 'messages'), ('stopEmails', 'emails')):
            if key in data:
                if not isinstance(data[key], bool):
                    return error('Choose whether to get messages and emails from them.')
                ways[way] = data[key]
        if data.get('organizationId') is not None:
            org = Organization.objects.filter(pk=parse_id(data.get('organizationId'))).first()
            if org is None:
                return error('No such organization.', status.HTTP_404_NOT_FOUND)
            block(request.user, BlockedSender.How.SETTINGS, organization=org, **ways)
        else:
            coach = User.objects.filter(pk=parse_id(data.get('coachId')), is_coach=True).first()
            if coach is None:
                return error('No such coach.', status.HTTP_404_NOT_FOUND)
            block(request.user, BlockedSender.How.SETTINGS, coach=coach, **ways)
    return Response(block_json(request.user))


@api_view(['GET'])
def contacts(request):
    """The Contact Center: the coaches and organizations that can send you messages and event invites, for which of
    your players, who sees your email and phone number, and the ones you stopped (contacts.py)."""
    return Response(contact_center(request.user))


@api_view(['DELETE'])
def blocked_one(request, block_id):
    """Gets messages from that coach or organization again."""
    BlockedSender.objects.stopped().filter(pk=block_id, user=request.user).update(restarted_at=timezone.now())
    return Response(block_json(request.user))


def stopping(token):
    """(person, coach, organization, ways) a stop token is for: whose messages to stop, whose they are (one of coach
    and organization is None), and which: {'messages': True} or {'emails': True} for the way the message it came with
    was sent, or {} for both, from links made before they were stopped separately. Raises ValueError for a token
    that's wrong or no longer works."""
    try:
        found = signing.loads(token if isinstance(token, str) else '', salt=STOP_SALT)
        user = User.objects.get(pk=found['u'], is_active=True)
        org = Organization.objects.get(pk=found['o']) if 'o' in found else None
        coach = None if org else User.objects.get(pk=found['c'])
    except (signing.BadSignature, KeyError, TypeError, User.DoesNotExist, Organization.DoesNotExist) as e:
        raise ValueError from e
    ways = {'messages': True} if found.get('v') == VIA.MESSAGE else {'emails': True} if found.get('v') == VIA.EMAIL else {}
    return user, coach, org, ways


@csrf_exempt
@require_POST
def stop_one_click(request, token):
    """The List-Unsubscribe address of a message's email: Gmail, Yahoo, and other email apps POST here when someone
    chooses their own Unsubscribe button, with no login and no page to confirm on (RFC 8058)."""
    try:
        user, coach, org, ways = stopping(token)
    except ValueError:
        return HttpResponseBadRequest('This link is wrong or no longer works.')
    block(user, BlockedSender.How.ONE_CLICK, coach=coach, organization=org, **ways)
    return HttpResponse('You won\'t get these messages anymore.', content_type='text/plain')


def unsubscribe_headers(user, message):
    """The headers that let email apps show their own Unsubscribe button for a message's email, which stops its
    sender in one click. None without an API address to send them to."""
    if not settings.API_URL:
        return None
    token = stop_token(user, message)
    return {
        'List-Unsubscribe': f'<{settings.API_URL}/api/outreach/stop/{token}/>',
        'List-Unsubscribe-Post': 'List-Unsubscribe=One-Click',
    }


def stop_token(user, message):
    """For a link in an email that stops the ones sent the way this one was, as messages or by email, from whoever sent
    it, without logging in."""
    sender = {'o': message.organization_id} if message.organization_id else {'c': message.sender_id}
    return signing.dumps({'u': user.pk, **sender, 'v': message.via}, salt=STOP_SALT)


@api_view(['GET', 'POST'])
@permission_classes([AllowAny])
def stop(request):
    """No login: the page an email's stop link opens. GET ?token= says who the messages are from, which way they're
    sent (via: message, email, or null for both), and whether they're stopped; POST {token} stops them, and emails
    them that it happened. Opening the link doesn't stop them, since email
    apps open links themselves."""
    token = (request.data if request.method == 'POST' else request.query_params).get('token')
    try:
        user, coach, org, ways = stopping(token)
    except ValueError:
        return error('This link is wrong or no longer works. You can stop messages in the Contact Center on your Account page.')
    name = org.name if org else coach.full_name or 'This coach'
    via = VIA.MESSAGE if 'messages' in ways else VIA.EMAIL if 'emails' in ways else None
    if request.method == 'POST' and block(user, BlockedSender.How.LINK, coach=coach, organization=org, **ways):
        tell_stopped(user, name, via)
    stopped = BlockedSender.objects.stopped().filter(
        user=user, coach=coach, organization=org, **{way: True for way in ways or ('messages', 'emails')},
    ).exists()
    # Whose messages: whoever the email was forwarded to can open the link too.
    return Response({'name': name, 'to': hidden_address(user), 'via': via, 'stopped': stopped})


def hidden_address(user):
    """Enough of someone's email or phone for them to know it's theirs, and for anyone else to see it isn't."""
    if user.email:
        name, _, domain = user.email.partition('@')
        return f'{name[:1]}***@{domain}'
    if user.phone:
        return f'the phone number ending in {user.phone[-4:]}'
    return None


def tell_stopped(user, name, via=None):
    """Emails someone that their stop link was used, since whoever they forwarded the email to can use it too."""
    if not (user.email and user.email_verified):
        return
    link = page('/account/contact-center')
    what = {
        VIA.MESSAGE: 'messages in EveryGameHQ', VIA.EMAIL: 'emails',
    }.get(via, 'messages or event invites')
    body = '\n\n'.join([
        f"You won't get {what} from {name} anymore, because the link to stop them in one of "
        'their emails to you was used.',
        "If you didn't do this, someone you forwarded the email to may have. To get them again, choose Start again "
        f"next to {name} in your Contact Center" + (f': {link}' if link else ' on the Account page.'),
    ])
    transaction.on_commit(lambda: send(f'You stopped messages from {name}', body, user.email, SentEmail.Type.OTHER))


def emailable(user):
    """Whether someone can get messages from coaches by email: they have a verified email. Who stopped a coach's emails
    is left out before this (audience)."""
    return bool(user.is_active and user.email and user.email_verified)


def email_copies(message_id):
    """Emails each person their copy of a message that was just sent."""
    message = CoachMessage.objects.select_related('sender', 'organization', 'event__location').get(pk=message_id)
    for copy in message.copies.select_related('user'):
        user = copy.user
        if not emailable(user):
            continue
        try:
            subject, body, written = email_of(message, user, copy.text)
            send(subject, body, user.email, SentEmail.Type.COACH_MESSAGE, headers=unsubscribe_headers(user, message), written=written)
        except Exception:
            logger.exception('Emailing message %s to %s failed', message.pk, user.email)


def marketing_notice(message, user, link):
    """(subject, body, headers): the email telling someone a message from the Marketing page is waiting for them in
    Messages, at link. It doesn't say what it says, so it isn't a promotional email, but it says why they got it and
    how to stop them."""
    name = message.from_name()
    event = message.event
    if event:
        subject = f'{name} invited you to {event.title}'
        said = f'{name} invited you to {event.title} on {event.date:%a, %b} {event.date.day}, in a message on EveryGameHQ.'
    else:
        subject = f'{name} sent you a message on EveryGameHQ'
        said = f'{name} sent you a message on EveryGameHQ.'
    parts = [f'{said} Read it and reply: {link}' if link else said]
    parts.append(f'{name} sent this because you or your child were on their team or at their event in the last year.')
    if stop_link := page(f'/stop-messages?token={stop_token(user, message)}'):
        parts.append(f'To stop messages like this from {name}: {stop_link}')
    if settings.MAILING_ADDRESS:
        parts.append(f'EveryGameHQ, {settings.MAILING_ADDRESS}')
    parts.append(settings_note(CATEGORY['messages']))
    return subject, '\n\n'.join(parts), unsubscribe_headers(user, message)


def email_of(message, user, text):
    """(subject, body, written): someone's email of a message or invite: what they wrote, the event's link, how to
    reply, why they got it, and how to stop them. written is the paragraphs the sender wrote, which are shown as they
    are, never as the email's button."""
    name = message.from_name()
    event = message.event
    written = [p.strip('\n') for p in text.split('\n\n') if p.strip()]
    sender = message.sender if message.sender.is_active else None
    reply = sender and page(f'/messages/new?to={sender.pk}')
    if event:
        subject = f'{name} invited you to {event.title} on {event.date:%a, %b} {event.date.day}.'
        parts = [subject, *([text] if text else [])]
        if link := page(event.page_path()):
            parts.append(f'See it and sign up: {link}')
        if reply:
            parts.append(f'To reply to {sender.full_name or "them"}: {reply}')
    else:
        subject = message.subject
        parts = [text]
        if reply:
            parts.append(f'Reply to {sender.full_name or "them"}: {reply}')
    parts.append(f'{name} sent this because you or your child were on their team or at their event in the last year.')
    if stop_link := page(f'/stop-messages?token={stop_token(user, message)}'):
        parts.append(f'To stop emails from {name}: {stop_link}')
    if settings.MAILING_ADDRESS:
        parts.append(f'EveryGameHQ, {settings.MAILING_ADDRESS}')
    if contact_center := page('/account/contact-center'):
        parts.append(f'To choose how each coach and organization reaches you, go to your Contact Center: {contact_center}')
    return subject, '\n\n'.join(parts), written
