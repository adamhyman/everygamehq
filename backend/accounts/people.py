"""People's own pages (/player/<username> and /coach/<username> on the website), parents asking coaches to coach
their children, players under 19 asking someone to be their parent or guardian, and the notifications those
requests make."""

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from gallery.views import page_photos
from scheduling.models import CoachEvent
from scheduling.times import upcoming
from sync.models import next_version
from teams.history import coaching_history, shared_history

from .models import CoachRequest, GuardianRequest, Link, Notification, ProfilePhoto, User, public_json
from .photos import photo_url
from .profiles import parse_id

# How many upcoming events a coach's page lists.
COACH_PAGE_EVENTS = 20
# How many photos and videos a player or coach page shows.
PAGE_PHOTOS = 60
# Players younger than this can add a parent or guardian to their account.
GUARDIAN_REQUEST_AGE = 19


def error(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({'error': message}, status=code)


def parents_children(user):
    """The players this user is a parent or guardian of: youth they added or were invited to, and players who
    added them."""
    return User.objects.filter(
        manager_links__manager=user, manager_links__role=Link.Role.PARENT, manager_links__deleted=False,
    ).order_by('first_name', 'last_name')


def coaches(coach, youth):
    return Link.objects.filter(manager=coach, member=youth, deleted=False).exists()


@api_view(['GET'])
@permission_classes([AllowAny])
def profile_page(request, role, username):
    """GET /api/people/player/<username>/ or /api/people/coach/<username>/: what that page shows. Anyone can see
    it, but only adults of 18 or over have one (see User.has_public_page). Both show their profile picture, and photos and videos they're tagged in as that role. A coach's page lists their upcoming events
    and the public teams they've coached, and for a logged-in parent, their children and whether this coach coaches
    them or has been asked to. Logged-in visitors also see the teams they shared with them (see teams.history). Logged-in
    visitors also see a coach's email and phone number, if the coach chose to show them."""
    if role not in ('player', 'coach'):
        return error('No such page.', status.HTTP_404_NOT_FOUND)
    person = User.objects.filter(username=username.lower(), is_active=True).first()
    # Under 18 there's no page: answered just like a username nobody has, so it doesn't show the account exists.
    is_role = person is not None and person.has_public_page and (
        person.is_coach if role == 'coach' else person.is_player or person.type == User.Type.YOUTH
    )
    if not is_role:
        return error(f'No {role} has that username.', status.HTTP_404_NOT_FOUND)
    viewer = request.user
    data = {
        'user': public_json(person),
        'role': role,
        'photo': photo_url(ProfilePhoto.shown().filter(user=person).first()),
        'photos': page_photos(person, role, PAGE_PHOTOS),
    }
    if viewer.is_authenticated and viewer != person:
        data['sharedTeams'] = shared_history(person, role, viewer)
    if role == 'player':
        link = Link.objects.filter(manager=viewer, member=person, deleted=False).first() if viewer.is_authenticated else None
        # Their stats stay private: only they and their coaches and parents can open them.
        data['canSeeStats'] = viewer.is_authenticated and (viewer == person or link is not None)
        # How the viewer is linked to them, if they coach or are family to them.
        data['yourLink'] = (
            {'role': link.role, 'relationship': link.relationship or None, 'alsoCoach': link.also_coach} if link else None
        )
        return Response(data)

    # Canceled ones are only on the calendars of the people who signed up.
    # Their own, and organizations' events they work.
    events = CoachEvent.objects.filter(CoachEvent.worked_by(person), canceled_at__isnull=True).select_related('location', 'organization')
    data['events'] = [e.to_json() for e in upcoming(events, COACH_PAGE_EVENTS)]
    data['coachedTeams'] = coaching_history(person, viewer if viewer.is_authenticated else None)
    if viewer.is_authenticated:
        if person.coach_page_email and person.email:
            data['email'] = person.email
        if person.coach_page_phone and person.phone:
            data['phone'] = person.phone
    if viewer.is_authenticated and viewer.is_parent and viewer != person:
        pending = {
            r.youth_id: r.id
            for r in CoachRequest.objects.filter(coach=person, requested_by=viewer, status=CoachRequest.Status.PENDING)
        }
        coached = set(
            Link.objects.filter(manager=person, deleted=False, member__in=parents_children(viewer)).values_list(
                'member_id', flat=True
            )
        )
        data['children'] = [
            {
                'id': kid.id,
                'name': kid.full_name or 'No name',
                'coached': kid.id in coached,
                'requestId': pending.get(kid.id),
            }
            for kid in parents_children(viewer)
        ]
    return Response(data)


@api_view(['POST'])
def coach_request_create(request):
    """POST {coachId, youthId}: a parent asks a coach to coach their youth player. The coach gets a notification
    to accept or deny."""
    parent = request.user
    youth = parents_children(parent).filter(pk=parse_id(request.data.get('youthId'))).first()
    if youth is None:
        return error('You can only ask for a coach for your own children.', status.HTTP_403_FORBIDDEN)
    coach = User.objects.filter(pk=parse_id(request.data.get('coachId')), is_coach=True, is_active=True).first()
    if coach is None:
        return error('No such coach.', status.HTTP_404_NOT_FOUND)
    name = youth.first_name or 'Your child'
    if coach == parent:
        return error("You can't ask yourself.")
    if coaches(coach, youth):
        return error(f'{coach.full_name or "This coach"} already coaches {name}.')
    try:
        with transaction.atomic():
            found = CoachRequest.objects.create(coach=coach, youth=youth, requested_by=parent)
            Notification.objects.create(user=coach, kind=Notification.Kind.COACH_REQUEST, coach_request=found)
    except IntegrityError:
        return error(f'You already asked about {name}.', status.HTTP_409_CONFLICT)
    return Response(found.to_json(), status=status.HTTP_201_CREATED)


@api_view(['POST', 'DELETE'])
def coach_request(request, request_id):
    """POST {answer: "accept" or "deny"}: the coach answers a request. Accepting links them to the youth as their
    coach. The parent who asked gets a notification either way. DELETE: the parent who asked takes it back."""
    with transaction.atomic():
        found = CoachRequest.objects.select_for_update().filter(pk=request_id).first()
        if found is None or request.user.pk not in (found.coach_id, found.requested_by_id):
            return error('No such request.', status.HTTP_404_NOT_FOUND)
        if found.status != CoachRequest.Status.PENDING:
            return error(f'This request was already {found.status}.', status.HTTP_409_CONFLICT)

        if request.method == 'DELETE':
            if request.user.pk != found.requested_by_id:
                return error('Only the parent who asked can cancel it.', status.HTTP_403_FORBIDDEN)
            found.status = CoachRequest.Status.CANCELED
            found.answered_at = timezone.now()
            found.save()
            # The coach has nothing left to answer.
            Notification.objects.filter(coach_request=found, kind=Notification.Kind.COACH_REQUEST).delete()
            return Response(found.to_json())

        if request.user.pk != found.coach_id:
            return error('Only the coach can answer it.', status.HTTP_403_FORBIDDEN)
        answer = request.data.get('answer')
        if answer not in ('accept', 'deny'):
            return error('answer must be accept or deny.')
        if answer == 'accept':
            # They may have been linked some other way since, like adding the youth themselves.
            if not coaches(found.coach, found.youth):
                Link.objects.create(
                    manager=found.coach, member=found.youth, role=Link.Role.COACH, updated_at=timezone.now(),
                    version=next_version(),
                )
            found.status = CoachRequest.Status.ACCEPTED
        else:
            found.status = CoachRequest.Status.DENIED
        found.answered_at = timezone.now()
        found.save()
        Notification.objects.filter(coach_request=found, kind=Notification.Kind.COACH_REQUEST).update(read=True)
        Notification.objects.create(
            user=found.requested_by, kind=Notification.Kind.COACH_REQUEST_ANSWERED, coach_request=found
        )
    return Response(found.to_json())


@api_view(['GET', 'POST'])
def guardian_requests(request):
    """GET: the requests you sent that are still waiting. POST {username, relationship}: a player under 19 asks
    someone to be their parent or guardian (relationship says how, or left off). They get a notification to
    accept or deny."""
    player = request.user
    if request.method == 'GET':
        mine = GuardianRequest.objects.filter(player=player, status=GuardianRequest.Status.PENDING).select_related(
            'player', 'parent'
        )
        return Response({'requests': [r.to_json() for r in mine]})

    if player.type != User.Type.ADULT or not player.is_player:
        return error('Only players can add a parent or guardian.', status.HTTP_403_FORBIDDEN)
    if player.age is None or player.age >= GUARDIAN_REQUEST_AGE:
        return error(f'Players under {GUARDIAN_REQUEST_AGE} can add a parent or guardian.', status.HTTP_403_FORBIDDEN)
    relationship = request.data.get('relationship') or ''
    if relationship and relationship not in Link.Relationship.values:
        return error('Choose how they are related to you.')
    username = str(request.data.get('username') or '').strip().lower()
    parent = (
        User.objects.filter(username=username, is_active=True).exclude(type=User.Type.YOUTH).first()
        if username else None
    )
    if parent is None:
        return error('No one has that username.', status.HTTP_404_NOT_FOUND)
    name = parent.first_name or 'They'
    if parent == player:
        return error("You can't add yourself.")
    if Link.objects.filter(manager=parent, member=player, role=Link.Role.PARENT, deleted=False).exists():
        return error(f'{name} is already your parent or guardian here.')
    try:
        with transaction.atomic():
            found = GuardianRequest.objects.create(player=player, parent=parent, relationship=relationship)
            Notification.objects.create(user=parent, kind=Notification.Kind.GUARDIAN_REQUEST, guardian_request=found)
    except IntegrityError:
        return error(f'You already asked {name}.', status.HTTP_409_CONFLICT)
    return Response(found.to_json(), status=status.HTTP_201_CREATED)


@api_view(['POST', 'DELETE'])
def guardian_request(request, request_id):
    """POST {answer: "accept" or "deny"}: the person asked answers. Accepting links them to the player as a parent
    (adding Parent to their account), so they can sign the player up for coaching and events. The player gets a
    notification either way. DELETE: the player takes it back."""
    with transaction.atomic():
        found = GuardianRequest.objects.select_for_update().filter(pk=request_id).first()
        if found is None or request.user.pk not in (found.player_id, found.parent_id):
            return error('No such request.', status.HTTP_404_NOT_FOUND)
        if found.status != GuardianRequest.Status.PENDING:
            return error(f'This request was already {found.status}.', status.HTTP_409_CONFLICT)

        if request.method == 'DELETE':
            if request.user.pk != found.player_id:
                return error('Only the player who asked can cancel it.', status.HTTP_403_FORBIDDEN)
            found.status = GuardianRequest.Status.CANCELED
            found.answered_at = timezone.now()
            found.save()
            # The person asked has nothing left to answer.
            Notification.objects.filter(guardian_request=found, kind=Notification.Kind.GUARDIAN_REQUEST).delete()
            return Response(found.to_json())

        if request.user.pk != found.parent_id:
            return error('Only the person asked can answer it.', status.HTTP_403_FORBIDDEN)
        answer = request.data.get('answer')
        if answer not in ('accept', 'deny'):
            return error('answer must be accept or deny.')
        if answer == 'accept':
            parent = found.parent
            if not parent.is_parent:
                parent.is_parent = True
                parent.save(update_fields=['is_parent'])
            link = Link.objects.filter(manager=parent, member=found.player, deleted=False).first()
            if link is None:
                Link.objects.create(
                    manager=parent, member=found.player, role=Link.Role.PARENT, relationship=found.relationship,
                    updated_at=timezone.now(), version=next_version(),
                )
            elif link.role == Link.Role.COACH:
                # Their coach is family too, like an aunt who coaches their team.
                link.role, link.relationship, link.also_coach = Link.Role.PARENT, found.relationship, True
                link.updated_at, link.version = timezone.now(), next_version()
                link.save()
            found.status = GuardianRequest.Status.ACCEPTED
        else:
            found.status = GuardianRequest.Status.DENIED
        found.answered_at = timezone.now()
        found.save()
        Notification.objects.filter(guardian_request=found, kind=Notification.Kind.GUARDIAN_REQUEST).update(read=True)
        Notification.objects.create(
            user=found.player, kind=Notification.Kind.GUARDIAN_REQUEST_ANSWERED, guardian_request=found
        )
    return Response(found.to_json())


def waiting_for_answer():
    """Notifications someone still has to answer, which stay unread until they do."""
    kind = Notification.Kind
    today = timezone.localdate()
    return (
        Q(kind=kind.COACH_REQUEST, coach_request__status=CoachRequest.Status.PENDING)
        | Q(kind=kind.MEDIA_TAG, media_tag__status='pending')
        | Q(kind=kind.GUARDIAN_REQUEST, guardian_request__status=GuardianRequest.Status.PENDING)
        | Q(kind=kind.PARENT_INVITE, answer='', parent_invite__expires_at__gt=timezone.now())
        | Q(kind=kind.TEAM_INVITE, team_invite__status='pending')
        | Q(kind=kind.TEAM_APPLICATION, team_application__status='pending')
        | Q(kind=kind.TEAM_MEDIA_SUBMITTED, team_media__status='pending')
        | Q(kind=kind.PROFILE_PHOTO_REQUEST, pending_photo__status='pending')
        | Q(kind=kind.JUNIOR_COACH_REQUEST, junior_coach_request__status='pending')
        # Until its event is canceled or has happened.
        | Q(kind=kind.EVENT_ASK, event_ask__status='pending') & (
            Q(event_ask__team_event__canceled=False, event_ask__team_event__date__gte=today)
            | Q(event_ask__coach_event__canceled_at__isnull=True, event_ask__coach_event__date__gte=today)
        )
    )


@api_view(['GET'])
def notifications(request):
    """Your notifications, newest first, and how many you haven't read. With ?waiting=1, only the requests still
    waiting for your answer."""
    # A tag on a photo or video that's since been deleted has nothing left to show.
    mine = Notification.objects.filter(user=request.user).exclude(media_tag__media__deleted=True).select_related(
        'coach_request__coach', 'coach_request__youth', 'coach_request__requested_by',
        'media_tag__person', 'media_tag__tagged_by', 'media_tag__media__uploaded_by',
        'guardian_request__player', 'guardian_request__parent',
        'youth', 'invited_by', 'parent_invite__youth',
        'registration__season__league', 'registration__division', 'registration__player',
        'team__league', 'team__division', 'old_team__league', 'old_team__division', 'player',
        'team_invite__team', 'team_invite__player', 'team_invite__invited_by',
        'team_application__team', 'team_application__division__season__league',
        'team_event__team__league', 'team_event__team__division',
        'team_media__team__league', 'team_media__team__division', 'team_media__media__uploaded_by',
        'pending_photo__user', 'junior_coach_request__youth',
        'coach_event__coach', 'canceled_signup__person', 'canceled_signup__signed_up_by', 'canceled_signup__canceled_by',
        'canceled_signup__event', 'organization',
    )
    # Requests to approve a youth's profile picture, and the answers, only show while those pictures are on.
    if not settings.YOUTH_PROFILE_PHOTOS:
        kind = Notification.Kind
        mine = mine.exclude(kind__in=[kind.PROFILE_PHOTO_REQUEST, kind.PROFILE_PHOTO_ANSWERED])
    shown = mine
    if request.query_params.get('waiting'):
        # Apart, so its joins don't add to the ones above.
        shown = mine.filter(pk__in=Notification.objects.filter(waiting_for_answer(), user=request.user).values('pk'))
    return Response({
        'notifications': [n.to_json() for n in shown[:100]],
        'unread': mine.filter(read=False).count(),
    })


@api_view(['POST'])
def notifications_read(request):
    """Marks all your notifications read, except ones still waiting for your answer."""
    Notification.objects.filter(user=request.user, read=False).exclude(waiting_for_answer()).update(read=True)
    return Response(status=status.HTTP_204_NO_CONTENT)
