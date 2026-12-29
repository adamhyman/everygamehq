"""Messages and event invites from coaches and organizations to the families of the players they've coached in the
last year (accounts/coaching.py), and people stopping them.

A youth's parents and guardians get them, never the youth; an adult player gets their own. Each person gets one,
however many of their children it's for. Nobody who stopped messages from the sender gets them, and nobody gets a
second invite to the same event. Emails about them carry a link that stops them without logging in (stop)."""

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.http import HttpResponse, HttpResponseBadRequest
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from accounts.coaching import coached_players, org_coached_players
from accounts.mail import send
from accounts.models import Link, Notification, SentEmail, User, public_json
from accounts.notify import page
from accounts.profiles import parse_id
from organizations.models import Organization
from scheduling.models import CoachEvent

from .contacts import contact_center
from .models import BlockedSender, CoachMessage

MAX_SUBJECT = 120
MAX_TEXT = 5000
# How many sent messages the list shows.
SENT_SHOWN = 50
STOP_SALT = 'outreach-stop'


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


def audience(sender, organization=None, event=None):
    """Who it goes to: [(player, [the people who get it for them])], players by name. For an event, players already
    signed up are left out, and so is anyone already invited to it."""
    ids = org_coached_players(organization) if organization else coached_players(sender)
    if event:
        ids -= set(event.signups.values_list('person_id', flat=True))
    players = list(User.objects.filter(pk__in=ids, is_active=True).order_by('first_name', 'last_name'))
    families = {}
    youth = [p.pk for p in players if p.type == User.Type.YOUTH]
    for link in Link.objects.filter(member__in=youth, deleted=False, manager__is_active=True).select_related('manager'):
        families.setdefault(link.member_id, []).append(link.manager)
    left_out = {sender.pk} | set(
        BlockedSender.objects.stopped().filter(**({'organization': organization} if organization else {'coach': sender}))
        .values_list('user_id', flat=True)
    )
    if event:
        left_out |= set(
            Notification.objects.filter(kind=Notification.Kind.EVENT_INVITE, coach_message__event=event)
            .values_list('user_id', flat=True)
        )
    found = []
    for player in players:
        people = families.get(player.pk, []) if player.type == User.Type.YOUTH else [player]
        found.append((player, sorted((u for u in people if u.pk not in left_out), key=lambda u: u.full_name)))
    return found


def audience_json(found):
    return {
        'players': [{'player': public_json(p), 'to': [u.full_name or 'No name' for u in people]} for p, people in found],
        # Each person once, however many of their children it's for.
        'recipients': len({u.pk for _, people in found for u in people}),
    }


@api_view(['GET'])
def audience_view(request):
    """GET ?organizationId= or ?eventId=: who a message, or an invite to the event, would go to now."""
    data = request.query_params
    event = None
    if data.get('eventId') is not None:
        event, refused = find_event(request, data.get('eventId'))
        if refused:
            return refused
        organization = event.organization
    else:
        organization, refused = find_sender(request, data.get('organizationId'))
        if refused:
            return refused
    return Response(audience_json(audience(request.user, organization, event)))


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


@api_view(['GET', 'POST'])
def messages(request):
    """GET ?organizationId=: the messages and invites you sent as a coach, or that the organization sent, newest first.
    POST {organizationId, subject, text} sends a message; POST {eventId, text} sends an invite to the event, with text
    optional. Either goes to the audience (see audience_view) as a notification. Returns the message, with sentTo."""
    data = request.data if request.method == 'POST' else request.query_params
    event = None
    if request.method == 'POST' and data.get('eventId') is not None:
        event, refused = find_event(request, data.get('eventId'))
        if refused:
            return refused
        organization = event.organization
    else:
        organization, refused = find_sender(request, data.get('organizationId'))
        if refused:
            return refused
    if request.method == 'GET':
        sent = CoachMessage.objects.filter(organization=organization)
        if organization is None:
            sent = sent.filter(sender=request.user)
        sent = sent.select_related('sender', 'organization', 'event__location', 'event__coach', 'event__organization')
        return Response({'messages': [m.to_json() for m in sent[:SENT_SHOWN]]})

    try:
        subject = '' if event else text_of(data, 'subject', MAX_SUBJECT, required=True)
        text = text_of(data, 'text', MAX_TEXT, required=event is None)
    except ValueError as e:
        return error(str(e))
    people = {u.pk: u for _, found in audience(request.user, organization, event) for u in found}
    if not people:
        return error(
            'Nobody to invite: everyone you could invite is signed up, already invited, or has no one to send it to.'
            if event else
            "Nobody to send it to yet. It goes to the families of players you've coached in the last year, on a team "
            'or at one of your events.'
        )
    kind = Notification.Kind.EVENT_INVITE if event else Notification.Kind.COACH_MESSAGE
    with transaction.atomic():
        message = CoachMessage.objects.create(
            sender=request.user, organization=organization, event=event, subject=subject, text=text, sent_to=len(people),
        )
        Notification.objects.bulk_create(Notification(user=u, kind=kind, coach_message=message) for u in people.values())
    return Response(message.to_json(), status=status.HTTP_201_CREATED)


def block_json(user):
    found = BlockedSender.objects.stopped().filter(user=user).select_related('coach', 'organization')
    return {'blocked': [b.to_json() for b in found]}


def block(user, how, coach=None, organization=None):
    """Whether they were getting them until now."""
    found = BlockedSender.objects.stopped().get_or_create(
        user=user, coach=coach, organization=organization, defaults={'how': how}
    )
    return found[1]


@api_view(['GET', 'POST'])
def blocked(request):
    """GET: the coaches and organizations you stopped messages from. POST {coachId} or {organizationId} stops them."""
    if request.method == 'POST':
        data = request.data
        if data.get('organizationId') is not None:
            org = Organization.objects.filter(pk=parse_id(data.get('organizationId'))).first()
            if org is None:
                return error('No such organization.', status.HTTP_404_NOT_FOUND)
            block(request.user, BlockedSender.How.SETTINGS, organization=org)
        else:
            coach = User.objects.filter(pk=parse_id(data.get('coachId')), is_coach=True).first()
            if coach is None:
                return error('No such coach.', status.HTTP_404_NOT_FOUND)
            block(request.user, BlockedSender.How.SETTINGS, coach=coach)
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
    """(person, coach, organization) a stop token is for: whose messages to stop, and whose they are (one of coach
    and organization is None). Raises ValueError for a token that's wrong or no longer works."""
    try:
        found = signing.loads(token if isinstance(token, str) else '', salt=STOP_SALT)
        user = User.objects.get(pk=found['u'], is_active=True)
        org = Organization.objects.get(pk=found['o']) if 'o' in found else None
        coach = None if org else User.objects.get(pk=found['c'])
    except (signing.BadSignature, KeyError, TypeError, User.DoesNotExist, Organization.DoesNotExist) as e:
        raise ValueError from e
    return user, coach, org


@csrf_exempt
@require_POST
def stop_one_click(request, token):
    """The List-Unsubscribe address of a message's email: Gmail, Yahoo, and other email apps POST here when someone
    chooses their own Unsubscribe button, with no login and no page to confirm on (RFC 8058)."""
    try:
        user, coach, org = stopping(token)
    except ValueError:
        return HttpResponseBadRequest('This link is wrong or no longer works.')
    block(user, BlockedSender.How.ONE_CLICK, coach=coach, organization=org)
    return HttpResponse('You won\'t get these messages anymore.', content_type='text/plain')


def unsubscribe_headers(notification):
    """The headers that let email apps show their own Unsubscribe button for a message's email, which stops its
    sender in one click. None without an API address to send them to."""
    if not settings.API_URL:
        return None
    token = stop_token(notification.user, notification.coach_message)
    return {
        'List-Unsubscribe': f'<{settings.API_URL}/api/outreach/stop/{token}/>',
        'List-Unsubscribe-Post': 'List-Unsubscribe=One-Click',
    }


def stop_token(user, message):
    """For a link in an email that stops messages from whoever sent this one, without logging in."""
    sender = {'o': message.organization_id} if message.organization_id else {'c': message.sender_id}
    return signing.dumps({'u': user.pk, **sender}, salt=STOP_SALT)


@api_view(['GET', 'POST'])
@permission_classes([AllowAny])
def stop(request):
    """No login: the page an email's stop link opens. GET ?token= says who the messages are from and whether they're
    stopped; POST {token} stops them, and emails them that it happened. Opening the link doesn't stop them, since email
    apps open links themselves."""
    token = (request.data if request.method == 'POST' else request.query_params).get('token')
    try:
        user, coach, org = stopping(token)
    except ValueError:
        return error('This link is wrong or no longer works. You can stop messages in the Contact Center on your Account page.')
    name = org.name if org else coach.full_name or 'This coach'
    if request.method == 'POST' and block(user, BlockedSender.How.LINK, coach=coach, organization=org):
        tell_stopped(user, name)
    stopped = BlockedSender.objects.stopped().filter(user=user, coach=coach, organization=org).exists()
    # Whose messages: whoever the email was forwarded to can open the link too.
    return Response({'name': name, 'to': hidden_address(user), 'stopped': stopped})


def hidden_address(user):
    """Enough of someone's email or phone for them to know it's theirs, and for anyone else to see it isn't."""
    if user.email:
        name, _, domain = user.email.partition('@')
        return f'{name[:1]}***@{domain}'
    if user.phone:
        return f'the phone number ending in {user.phone[-4:]}'
    return None


def tell_stopped(user, name):
    """Emails someone that their stop link was used, since whoever they forwarded the email to can use it too."""
    if not (user.email and user.email_verified):
        return
    link = page('/account/contact-center')
    body = '\n\n'.join([
        f"You won't get messages or event invites from {name} anymore, because the link to stop them in one of "
        'their emails to you was used.',
        "If you didn't do this, someone you forwarded the email to may have. To get them again, choose Start again "
        f"next to {name} in your Contact Center" + (f': {link}' if link else ' on the Account page.'),
    ])
    transaction.on_commit(lambda: send(f'You stopped messages from {name}', body, user.email, SentEmail.Type.OTHER))


def email_parts(notification, line, link):
    """The paragraphs of an email about a message or invite: what they wrote, the event's link, why they got it, and
    how to stop them."""
    message, user = notification.coach_message, notification.user
    name = message.from_name()
    parts = [message.text] if not message.event_id else [line, *([message.text] if message.text else [])]
    if link:
        parts.append(f'See it and sign up: {link}' if message.event_id else f'See it on EveryGameHQ: {link}')
    parts.append(f'{name} sent this because you or your child were on their team or at their event in the last year.')
    if stop_link := page(f'/stop-messages?token={stop_token(user, message)}'):
        parts.append(f'To stop messages from {name}: {stop_link}')
    return parts
