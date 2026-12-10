"""Photos and videos on a team's page. Its players, their families, and its coaches add them; the team's coaches and
manager (and a league's admins, for its teams) approve the rest before the team sees them, and whoever added one is
told the answer."""

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, parser_classes
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.response import Response

from accounts.models import Notification, public_json
from gallery.models import Media
from gallery.views import read_upload

from .events import schedules
from .models import Team, TeamMedia
from .views import archived, can_see, error, family_and_self, notify

# How many are listed on a team's page, newest first.
MAX_LISTED = 200


def approves(user, team):
    """Who approves a team's photos: whoever keeps its schedule, its coaches and manager (and a league's admins)."""
    return schedules(user, team)


def can_add(user, team):
    """Its coaches and manager, and its players and their families."""
    if schedules(user, team):
        return True
    return team.members.filter(left_at__isnull=True, player__in=family_and_self(user)).exists()


def post_json(post, user):
    return {
        'id': post.id,
        'status': post.status,
        'media': post.media.to_json(),
        'postedBy': public_json(post.media.uploaded_by),
        # Whoever added it, and the team's coaches, can take it off.
        'canRemove': post.media.uploaded_by_id == user.id or approves(user, post.team),
    }


def media_page(team, user):
    """What the team's Photos section shows this user: the approved ones, and those waiting for approval that they
    can see (all of them for whoever approves, or their own)."""
    posts = team.media.filter(media__deleted=False, media__hidden=False).select_related('media__uploaded_by', 'team')
    keeper = approves(user, team)
    shown = [
        p for p in posts[:MAX_LISTED]
        if p.status == TeamMedia.Status.APPROVED or (p.status == TeamMedia.Status.PENDING and (keeper or p.media.uploaded_by_id == user.id))
    ]
    # Nothing is added to an archived team's photos or approved for them, but they can still be taken off.
    return {
        'youApprove': keeper and not team.archived_at,
        'youCanAdd': can_add(user, team) and not team.archived_at,
        'media': [post_json(p, user) for p in shown],
    }


@api_view(['GET', 'POST'])
@parser_classes([MultiPartParser, JSONParser])
def team_media(request, team_id):
    """GET: the team's photos and videos, for anyone who sees the team. POST multipart {file, caption}: its players,
    their families, and its coaches add one. Photos are turned upright, shrunk, and saved without where they were
    taken. Coaches' show right away; anyone else's wait for a coach or the manager to approve them, who are told."""
    team = Team.objects.select_related('league').filter(pk=team_id).first()
    if team is None or not can_see(request.user, team):
        return error('No such team.', status.HTTP_404_NOT_FOUND)
    if request.method == 'GET':
        return Response(media_page(team, request.user))
    if not can_add(request.user, team):
        return error("Only the team's players, their families, and its coaches can add photos.", status.HTTP_403_FORBIDDEN)
    if refused := archived(team):
        return refused
    try:
        kind, file, content_type, size = read_upload(request.FILES.get('file'))
    except ValueError as e:
        return error(str(e))
    keeper = approves(request.user, team)
    with transaction.atomic():
        media = Media.objects.create(
            uploaded_by=request.user, kind=kind, file=file, content_type=content_type, size=size, sport=team.sport,
            caption=str(request.data.get('caption') or '').strip()[:500],
        )
        post = TeamMedia.objects.create(
            team=team, media=media,
            status=TeamMedia.Status.APPROVED if keeper else TeamMedia.Status.PENDING,
            answered_by=request.user if keeper else None, answered_at=timezone.now() if keeper else None,
        )
        if not keeper:
            coaches = [s.user for s in team.staff.select_related('user')]
            if team.league:
                coaches += list(team.league.admins.all())
            notify(set(coaches), Notification.Kind.TEAM_MEDIA_SUBMITTED, team_media=post)
    return Response(media_page(team, request.user), status=status.HTTP_201_CREATED)


@api_view(['PUT', 'DELETE'])
def team_media_item(request, post_id):
    """PUT {answer: "approve" or "decline"}: the team's coaches or manager answer, and whoever added it is told.
    DELETE: whoever added it, or the team's coaches, take it off the team's page."""
    post = TeamMedia.objects.select_related('team__league', 'media').filter(pk=post_id, media__deleted=False).first()
    if post is None or not can_see(request.user, post.team):
        return error('No such photo.', status.HTTP_404_NOT_FOUND)
    team, keeper = post.team, approves(request.user, post.team)
    if request.method == 'DELETE':
        if not (keeper or post.media.uploaded_by_id == request.user.id):
            return error("Only whoever added it, or the team's coaches, can take it off.", status.HTTP_403_FORBIDDEN)
        post.media.deleted, post.media.deleted_at = True, timezone.now()
        post.media.save()
        post.delete()
        return Response(media_page(team, request.user))
    if not keeper:
        return error("Only the team's coaches and manager can approve photos.", status.HTTP_403_FORBIDDEN)
    if refused := archived(team):
        return refused
    answer = request.data.get('answer')
    if answer not in ('approve', 'decline') or post.status != TeamMedia.Status.PENDING:
        return error('answer must be approve or decline, for a photo waiting for approval.')
    post.status = TeamMedia.Status.APPROVED if answer == 'approve' else TeamMedia.Status.DECLINED
    post.answered_by, post.answered_at = request.user, timezone.now()
    post.save()
    Notification.objects.filter(team_media=post, read=False).update(read=True)
    if post.media.uploaded_by_id != request.user.id:
        notify([post.media.uploaded_by], Notification.Kind.TEAM_MEDIA_ANSWERED, team_media=post)
    return Response(media_page(team, request.user))
