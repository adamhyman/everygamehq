"""The Reports page, for EveryGameHQ staff (User.is_moderator): reported photos, videos, and messages waiting for
review, what to do about each, the people stopped from sending messages, and a record of what staff have done.
Everyone else gets a 404, as if it weren't there."""

from django.core import signing
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view
from rest_framework.response import Response

from accounts.models import PushDevice, public_json
from gallery.models import AbuseReport, Media
from messaging.models import Conversation, Message, PersonReport, Report
from messaging.views import sent_for

from .alerts import reviewed
from .models import MessagingBan, StaffAction
from .reasons import Reason

# Links to hidden photos and videos for staff stop working after this long.
FILE_LINK_SECONDS = 60 * 60
FILE_SALT = 'staff-media'
# How much of the record the page shows.
DONE_SHOWN = 100
# How many messages before and after a reported one staff see, when they ask to.
CONTEXT = 10


def error(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({'error': message}, status=code)


def is_staff(user):
    return user.is_authenticated and user.is_active and user.is_moderator


def not_found():
    return error('No such page.', status.HTTP_404_NOT_FOUND)


def file_link(media):
    """A link to a photo or video that works while it's hidden, for staff, until it expires."""
    return f'/api/media/{media.id}/file/?staff={signing.dumps(media.id, salt=FILE_SALT)}'


def staff_can_open(token, media_id):
    """Whether a staff file link is for this photo or video and hasn't expired."""
    try:
        return signing.loads(token, salt=FILE_SALT, max_age=FILE_LINK_SECONDS) == media_id
    except signing.BadSignature:
        return False


def person_json(user):
    """Who someone is, with their id, for staff: whether their account is still on, and their username."""
    return public_json(user) | {'active': user.is_active} if user else None


def millis(moment):
    return round(moment.timestamp() * 1000) if moment else None


def report_json(report):
    """A report: who made it, why (a moderation.reasons.Reason, or blank on older ones), and their own words."""
    return {
        'id': report.id,
        'reportedBy': person_json(report.reported_by),
        'reason': report.category,
        'reasonLabel': Reason(report.category).label if report.category in Reason.values else None,
        'details': report.reason,
        'createdAt': millis(report.created_at),
    }


def media_json(media):
    """A reported photo or video, as the Reports page shows it."""
    reports = [r for r in media.reports.all() if not r.reviewed]
    return {
        'id': media.id,
        'kind': media.kind,
        'caption': media.caption,
        'fileUrl': file_link(media),
        'uploadedBy': person_json(media.uploaded_by),
        'createdAt': round(media.created_at.timestamp() * 1000),
        'deleted': media.deleted,
        'tagged': [public_json(t.person) for t in media.tags.all()],
        # The team page it was added to, if it was.
        'team': {'id': post.team_id, 'name': post.team.name} if (post := getattr(media, 'team_post', None)) else None,
        'reports': [report_json(r) for r in sorted(reports, key=lambda r: r.created_at)],
    }


def conversation_json(conversation):
    """Which conversation a message is in, for staff: a team's chat, a group, two people, by who's in it, or an
    organization and someone."""
    from messaging.members import people_in

    if conversation.kind == Conversation.Kind.TEAM:
        title = f"{conversation.team.name}'s team chat"
    elif conversation.kind == Conversation.Kind.ORGANIZATION:
        person = conversation.person.full_name if conversation.person else 'someone no longer on EveryGameHQ'
        title = f'{conversation.organization.name} and {person or "Someone"}'
    else:
        names = sorted(u.full_name or 'Someone' for u in people_in(conversation))
        title = conversation.name or ', '.join(names) or 'Nobody left'
    team = conversation.team
    return {'id': conversation.id, 'kind': conversation.kind, 'title': title, 'team': {'id': team.id, 'name': team.name} if team else None}


def message_json(message, with_reports=True):
    """A message as staff see it: what it said even when it's removed or hidden, and its open reports."""
    data = {
        'id': message.id,
        'sender': person_json(message.sender),
        # Sent for an organization, by sender, one of its admins.
        'organization': sent_for(message),
        'text': message.text,
        'isPoll': hasattr(message, 'poll'),
        'removed': message.removed_at is not None,
        'hidden': message.hidden_at is not None,
        'createdAt': millis(message.created_at),
    }
    if with_reports:
        reports = sorted((r for r in message.reports.all() if r.resolved_at is None), key=lambda r: r.created_at)
        data['conversation'] = conversation_json(message.conversation)
        data['reports'] = [report_json(r) for r in reports]
    return data


def action_json(action):
    return {
        'id': action.id,
        'action': action.action,
        'label': action.get_action_display(),
        'staff': public_json(action.staff) if action.staff else None,
        'person': person_json(action.person),
        'mediaId': action.media_id,
        'messageId': action.message_id,
        'createdAt': millis(action.created_at),
    }


def person_report_json(report):
    """A reported person, with the messages they sent in the conversation, newest last, as staff see them."""
    sent = report.conversation.messages.filter(sender=report.person).select_related('sender', 'poll').order_by('-id')[:CONTEXT * 2]
    return {
        'id': report.id,
        'person': person_json(report.person),
        'conversationId': report.conversation_id,
        'report': report_json(report),
        'messages': [message_json(m, with_reports=False) for m in reversed(sent)],
    }


def ban_json(ban):
    return {'id': ban.id, 'person': person_json(ban.user), 'staff': public_json(ban.staff) if ban.staff else None, 'createdAt': millis(ban.created_at)}


def waiting_media():
    return Media.objects.filter(reports__reviewed=False).distinct()


def waiting_messages():
    return Message.objects.filter(pk__in=Report.objects.filter(resolved_at__isnull=True).values('message'))


def waiting_people():
    return PersonReport.objects.filter(resolved_at__isnull=True)


def page():
    """{photos, messages, people, bans, done, waiting}: the photos, videos, messages, and people with reports nobody has
    reviewed, oldest report first, the people stopped from sending messages, what staff have done lately, and how many
    reports are waiting."""
    photos = (
        waiting_media()
        .select_related('uploaded_by', 'team_post__team')
        .prefetch_related('reports__reported_by', 'tags__person')
    )
    photos = sorted((media_json(m) for m in photos), key=lambda m: m['reports'][0]['createdAt'] if m['reports'] else 0)
    messages = (
        waiting_messages()
        .select_related(
            'sender', 'poll', 'conversation__team__league', 'conversation__player', 'conversation__organization',
            'conversation__person',
        )
        .prefetch_related('reports__reported_by')
    )
    messages = sorted((message_json(m) for m in messages), key=lambda m: m['reports'][0]['createdAt'] if m['reports'] else 0)
    people = [person_report_json(r) for r in waiting_people().select_related('person', 'reported_by', 'conversation').order_by('created_at')]
    bans = MessagingBan.objects.current().select_related('user', 'staff')
    # Looking at accounts is kept, but would crowd out everything else here.
    done = StaffAction.objects.exclude(action=StaffAction.Action.VIEW_ACCOUNT).select_related('staff', 'person')[:DONE_SHOWN]
    return {
        'photos': photos,
        'messages': messages,
        'people': people,
        'bans': [ban_json(b) for b in bans],
        'done': [action_json(a) for a in done],
        'waiting': len(photos) + len(messages) + len(people),
    }


@api_view(['GET'])
def reports(request):
    """The Reports page: see page."""
    if not is_staff(request.user):
        return not_found()
    return Response(page())


@api_view(['GET'])
def waiting(request):
    """{waiting}: how many reports are waiting, for the count on the Reports link."""
    if not is_staff(request.user):
        return not_found()
    return Response({'waiting': waiting_media().count() + waiting_messages().count() + waiting_people().count()})


def turn_off(person):
    """Turns off an account as EveryGameHQ: it can't log in, gets nothing, and isn't shown to anyone, and only
    EveryGameHQ can turn it back on (see accounts/deletion.py)."""
    person.is_active = False
    person.deactivated_at = person.deactivated_by = person.delete_after = None
    person.updated_at = timezone.now()
    person.save()
    Token.objects.filter(user=person).delete()
    PushDevice.objects.filter(user=person).delete()


@api_view(['POST'])
def media_action(request, media_id):
    """POST {action}: what to do about a reported photo or video, which answers all its reports. show: it wasn't a
    problem, so it shows again. keep: it stays hidden. turnOff: it stays hidden, and whoever uploaded it has their
    account turned off. Returns the page, as GET /api/staff/reports/ does."""
    if not is_staff(request.user):
        return not_found()
    action = request.data.get('action')
    if action not in ('show', 'keep', 'turnOff'):
        return error('Choose show it again, keep it removed, or turn off their account.')
    media = Media.objects.select_related('uploaded_by').filter(pk=media_id).first()
    if media is None:
        return error('No such photo or video.', status.HTTP_404_NOT_FOUND)
    now = timezone.now()
    with transaction.atomic():
        open_reports = AbuseReport.objects.filter(media=media, reviewed=False)
        reporters = {r.reported_by for r in open_reports.select_related('reported_by')}
        open_reports.update(reviewed=True, reviewed_at=now)
        reviewed(reporters, removed_from=None if action == 'show' else media.uploaded_by, media=media)
        log = {'staff': request.user, 'media': media, 'person': media.uploaded_by}
        if action == 'show':
            media.hidden = False
            media.save(update_fields=['hidden'])
            StaffAction.objects.create(action=StaffAction.Action.SHOW_MEDIA, **log)
        else:
            media.hidden = True
            media.save(update_fields=['hidden'])
            StaffAction.objects.create(action=StaffAction.Action.KEEP_MEDIA, **log)
        if action == 'turnOff' and media.uploaded_by.is_active:
            turn_off(media.uploaded_by)
            StaffAction.objects.create(action=StaffAction.Action.TURN_OFF, **log)
    return Response(page())


def ban(person, staff):
    """Stops someone sending messages, unless they already are. Whether they weren't before."""
    if MessagingBan.objects.current().filter(user=person).exists():
        return False
    MessagingBan.objects.create(user=person, staff=staff)
    return True


@api_view(['GET'])
def message_context(request, message_id):
    """{messages}: the messages around a reported one, up to 10 on each side, as staff see them. Reading them is
    kept with what staff do."""
    if not is_staff(request.user):
        return not_found()
    found = Message.objects.select_related('sender').filter(pk=message_id).first()
    if found is None:
        return error('No such message.', status.HTTP_404_NOT_FOUND)
    around = Message.objects.filter(conversation=found.conversation_id).select_related(
        'sender', 'poll', 'conversation__organization',
    )
    before = list(around.filter(pk__lt=found.pk).order_by('-id')[:CONTEXT])[::-1]
    after = list(around.filter(pk__gt=found.pk).order_by('id')[:CONTEXT])
    StaffAction.objects.create(staff=request.user, action=StaffAction.Action.VIEW_CONVERSATION, message=found, person=found.sender)
    return Response({'messages': [message_json(m, with_reports=False) for m in [*before, found, *after]]})


@api_view(['POST'])
def message_action(request, message_id):
    """POST {action}: what to do about a reported message, which answers all its reports. keep: it wasn't a problem,
    so it shows again if it was hidden. remove: it shows as removed to everyone. ban: it's removed, and whoever sent it
    can't send messages until staff let them. turnOff: it's removed, and their account is turned off. Returns the
    page, as GET /api/staff/reports/ does."""
    if not is_staff(request.user):
        return not_found()
    action = request.data.get('action')
    if action not in ('keep', 'remove', 'ban', 'turnOff'):
        return error('Choose leave it up, remove it, stop them messaging, or turn off their account.')
    message = Message.objects.select_related('sender').filter(pk=message_id).first()
    if message is None:
        return error('No such message.', status.HTTP_404_NOT_FOUND)
    sender = message.sender
    if action in ('ban', 'turnOff') and sender is None:
        return error('Whoever sent it has deleted their account.')
    now = timezone.now()
    log = {'staff': request.user, 'message': message, 'person': sender}
    with transaction.atomic():
        open_reports = Report.objects.filter(message=message, resolved_at__isnull=True)
        reporters = {r.reported_by for r in open_reports.select_related('reported_by')}
        open_reports.update(resolved_at=now)
        removed = action != 'keep' and message.removed_at is None
        reviewed(reporters, removed_from=sender if removed else None, chat_message=message)
        if action == 'keep':
            message.hidden_at = None
            StaffAction.objects.create(action=StaffAction.Action.KEEP_MESSAGE, **log)
        elif message.removed_at is None:
            message.removed_at, message.removed_by = now, request.user
            StaffAction.objects.create(action=StaffAction.Action.REMOVE_MESSAGE, **log)
        message.changed_at = now
        message.save(update_fields=['hidden_at', 'removed_at', 'removed_by', 'changed_at'])
        if action == 'ban' and ban(sender, request.user):
            StaffAction.objects.create(action=StaffAction.Action.BAN, **log)
        if action == 'turnOff' and sender.is_active:
            turn_off(sender)
            StaffAction.objects.create(action=StaffAction.Action.TURN_OFF, **log)
    return Response(page())


@api_view(['DELETE'])
def lift_ban(request, ban_id):
    """Lets someone send messages again. Returns the page."""
    if not is_staff(request.user):
        return not_found()
    found = MessagingBan.objects.current().select_related('user').filter(pk=ban_id).first()
    if found is not None:
        found.lifted_at, found.lifted_by = timezone.now(), request.user
        found.save(update_fields=['lifted_at', 'lifted_by'])
        StaffAction.objects.create(staff=request.user, action=StaffAction.Action.LIFT_BAN, person=found.user)
    return Response(page())


@api_view(['POST'])
def person_action(request, report_id):
    """POST {action}: what to do about a reported person, which answers the report. keep: nothing. ban: they can't send
    messages until staff let them. turnOff: their account is turned off. Returns the page."""
    if not is_staff(request.user):
        return not_found()
    action = request.data.get('action')
    if action not in ('keep', 'ban', 'turnOff'):
        return error('Choose take no action, stop them messaging, or turn off their account.')
    report = PersonReport.objects.select_related('person', 'reported_by').filter(pk=report_id, resolved_at__isnull=True).first()
    if report is None:
        return error('No such report, or it was dealt with already.', status.HTTP_404_NOT_FOUND)
    person = report.person
    log = {'staff': request.user, 'person': person}
    with transaction.atomic():
        report.resolved_at = timezone.now()
        report.save(update_fields=['resolved_at'])
        reviewed({report.reported_by})
        if action == 'keep':
            StaffAction.objects.create(action=StaffAction.Action.KEEP_PERSON, **log)
        elif action == 'ban' and ban(person, request.user):
            StaffAction.objects.create(action=StaffAction.Action.BAN, **log)
        elif action == 'turnOff' and person.is_active:
            turn_off(person)
            StaffAction.objects.create(action=StaffAction.Action.TURN_OFF, **log)
    return Response(page())
