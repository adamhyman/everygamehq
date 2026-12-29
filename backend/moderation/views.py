"""The Reports page, for EveryGameHQ staff (User.is_moderator): reported photos and videos waiting for review, what to
do about each, and a record of what staff have done. Everyone else gets a 404, as if it weren't there."""

from django.core import signing
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view
from rest_framework.response import Response

from accounts.models import PushDevice, public_json
from gallery.models import AbuseReport, Media

from .models import StaffAction

# Links to hidden photos and videos for staff stop working after this long.
FILE_LINK_SECONDS = 60 * 60
FILE_SALT = 'staff-media'
# How much of the record the page shows.
DONE_SHOWN = 100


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


def report_json(report):
    return {
        'id': report.id,
        'reportedBy': person_json(report.reported_by),
        'reason': report.reason,
        'createdAt': round(report.created_at.timestamp() * 1000),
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


def action_json(action):
    return {
        'id': action.id,
        'action': action.action,
        'label': action.get_action_display(),
        'staff': public_json(action.staff) if action.staff else None,
        'person': person_json(action.person),
        'mediaId': action.media_id,
        'createdAt': round(action.created_at.timestamp() * 1000),
    }


def waiting_media():
    return Media.objects.filter(reports__reviewed=False).distinct()


def page():
    """{photos, done, waiting}: the photos and videos with reports nobody has reviewed, oldest report first, what staff
    have done lately, and how many are waiting."""
    photos = (
        waiting_media()
        .select_related('uploaded_by', 'team_post__team')
        .prefetch_related('reports__reported_by', 'tags__person')
    )
    photos = sorted((media_json(m) for m in photos), key=lambda m: m['reports'][0]['createdAt'] if m['reports'] else 0)
    done = StaffAction.objects.select_related('staff', 'person')[:DONE_SHOWN]
    return {'photos': photos, 'done': [action_json(a) for a in done], 'waiting': len(photos)}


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
    return Response({'waiting': waiting_media().count()})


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
        AbuseReport.objects.filter(media=media, reviewed=False).update(reviewed=True, reviewed_at=now)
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
