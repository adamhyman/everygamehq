"""What a youth asks their parents to approve: a new profile picture they chose themselves, and becoming a Junior Coach
at 16. Any of their parents or guardians answers from their Notifications page, and the youth is told.

A Junior Coach coaches the players whose parents ask them to (they accept from their own Notifications, like any
coach), has a coach page and coaching schedule, and can be an assistant coach on teams. They can't add youth players,
be a team's head coach, or make their own teams. They, or a parent, can turn it off, which ends their coaching."""

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from sync.models import next_version

from .models import CoachRequest, JuniorCoachRequest, Link, Notification, PendingProfilePhoto, ProfilePhoto, User
from .profiles import parse_id

# A youth this old can ask to be a Junior Coach.
JUNIOR_COACH_AGE = 16


def error(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({'error': message}, status=code)


def parents_of(youth):
    return list(User.objects.filter(
        member_links__member=youth, member_links__role=Link.Role.PARENT, member_links__deleted=False, is_active=True,
    ).distinct())


def notify(users, kind, **about):
    Notification.objects.bulk_create([Notification(user=u, kind=kind, **about) for u in users])


def mark_answered(**about):
    Notification.objects.filter(read=False, **about).update(read=True)


# Profile pictures


def ask_for_photo(youth, fields):
    """A youth chose a new profile picture: it waits for a parent, replacing any picture already waiting, and their
    parents are asked. Raises ValueError when they have no parent to ask."""
    parents = parents_of(youth)
    if not parents:
        raise ValueError('Ask a parent to join EveryGameHQ first. They approve your new picture.')
    with transaction.atomic():
        for waiting in youth.pending_photos.filter(status=PendingProfilePhoto.Status.PENDING):
            waiting.status = PendingProfilePhoto.Status.REPLACED
            waiting.save()
            mark_answered(pending_photo=waiting)
        pending = PendingProfilePhoto.objects.create(user=youth, **fields)
        notify(parents, Notification.Kind.PROFILE_PHOTO_REQUEST, pending_photo=pending)


@api_view(['POST'])
def photo_request(request, request_id):
    """POST {answer: "approve" or "decline"}: one of the youth's parents answers a new profile picture they chose;
    approving makes it their picture. The youth is told."""
    found = PendingProfilePhoto.objects.select_related('user').filter(pk=request_id).first()
    if found is None or request.user not in parents_of(found.user):
        return error('No such picture.', status.HTTP_404_NOT_FOUND)
    if found.status != PendingProfilePhoto.Status.PENDING:
        return error('It was already answered, or replaced by a newer one.')
    answer = request.data.get('answer')
    if answer not in ('approve', 'decline'):
        return error('answer must be approve or decline.')
    with transaction.atomic():
        if answer == 'approve':
            ProfilePhoto.objects.update_or_create(user=found.user, defaults={'image': found.image, 'content_type': found.content_type})
        found.status = PendingProfilePhoto.Status.APPROVED if answer == 'approve' else PendingProfilePhoto.Status.DECLINED
        found.answered_by = request.user
        found.save()
        mark_answered(pending_photo=found)
        notify([found.user], Notification.Kind.PROFILE_PHOTO_ANSWERED, pending_photo=found)
    return Response(found.to_json())


# Junior Coaches


def find_junior(request):
    """(youth, None): the youth this is about, which is you, or with ?userId= a youth you're a parent of. Or (None,
    an error response)."""
    user_id = request.query_params.get('userId')
    if user_id is None:
        if request.user.type != User.Type.YOUTH:
            return None, error('Junior Coach is for youth players. Adults can make their account a coach account.')
        return request.user, None
    youth = User.objects.filter(pk=int(user_id) if user_id.isdigit() else 0, type=User.Type.YOUTH).first()
    if youth is None or request.user not in parents_of(youth):
        return None, error('No such player.', status.HTTP_404_NOT_FOUND)
    return youth, None


def stop_coaching(youth):
    """Turns Junior Coach off: they stop coaching the players they coached, leave their teams' staff, and coach
    requests to them are taken back."""
    from teams.models import TeamStaff

    now = timezone.now()
    for link in Link.objects.filter(manager=youth, role=Link.Role.COACH, deleted=False):
        link.deleted, link.updated_at, link.version = True, now, next_version()
        link.save()
    TeamStaff.objects.filter(user=youth).delete()
    CoachRequest.objects.filter(coach=youth, status=CoachRequest.Status.PENDING).update(status=CoachRequest.Status.CANCELED, answered_at=now)
    youth.is_coach = youth.is_junior_coach = False
    youth.updated_at = now
    youth.save()


@api_view(['POST', 'DELETE'])
def junior_coach(request):
    """POST: a youth of 16 or older asks to be a Junior Coach; their parents are asked. DELETE turns it off, or takes
    back a request still waiting: the youth themselves, or with ?userId= one of their parents."""
    youth, refused = find_junior(request)
    if refused:
        return refused
    waiting = youth.junior_coach_requests.filter(status=JuniorCoachRequest.Status.PENDING)
    if request.method == 'DELETE':
        with transaction.atomic():
            for found in waiting:
                found.status, found.answered_at = JuniorCoachRequest.Status.CANCELED, timezone.now()
                found.save()
                mark_answered(junior_coach_request=found)
            if youth.is_junior_coach:
                stop_coaching(youth)
        return Response(youth.own_json() if youth == request.user else youth.to_json())
    if request.query_params.get('userId') is not None:
        return error('Your child asks for this from their own account.')
    if youth.is_junior_coach:
        return error("You're already a Junior Coach.")
    if youth.age is None or youth.age < JUNIOR_COACH_AGE:
        return error(f'You can ask to be a Junior Coach once you are {JUNIOR_COACH_AGE}.', status.HTTP_403_FORBIDDEN)
    if waiting.exists():
        return error("You already asked. We're waiting for your parent.")
    parents = parents_of(youth)
    if not parents:
        return error('Ask a parent to join EveryGameHQ first. They approve this.')
    with transaction.atomic():
        found = JuniorCoachRequest.objects.create(youth=youth)
        notify(parents, Notification.Kind.JUNIOR_COACH_REQUEST, junior_coach_request=found)
    return Response(youth.own_json(), status=status.HTTP_201_CREATED)


@api_view(['POST'])
def junior_coach_request(request, request_id):
    """POST {answer: "approve" or "decline"}: one of the youth's parents answers; approving makes them a Junior Coach.
    The youth is told."""
    found = JuniorCoachRequest.objects.select_related('youth').filter(pk=parse_id(request_id)).first()
    if found is None or request.user not in parents_of(found.youth):
        return error('No such request.', status.HTTP_404_NOT_FOUND)
    if found.status != JuniorCoachRequest.Status.PENDING:
        return error('It was already answered, or taken back.')
    answer = request.data.get('answer')
    if answer not in ('approve', 'decline'):
        return error('answer must be approve or decline.')
    with transaction.atomic():
        if answer == 'approve':
            youth = found.youth
            youth.is_coach = youth.is_junior_coach = True
            youth.updated_at = timezone.now()
            youth.save()
        found.status = JuniorCoachRequest.Status.APPROVED if answer == 'approve' else JuniorCoachRequest.Status.DECLINED
        found.answered_by, found.answered_at = request.user, timezone.now()
        found.save()
        mark_answered(junior_coach_request=found)
        notify([found.youth], Notification.Kind.JUNIOR_COACH_ANSWERED, junior_coach_request=found)
    return Response(found.to_json())
