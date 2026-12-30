"""The Accounts page, for EveryGameHQ staff: finding any account, and everything about it on one page, like who they
are, their family, teams, events, photos, messages, reports, and what staff have done about them. Looking at an
account is kept with what staff do. Everyone else gets a 404, as if it weren't there."""

from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view
from rest_framework.response import Response

from accounts.models import GuardianRequest, Link, Notification, PushDevice, SentEmail, SentText, User, public_json
from gallery.models import AbuseReport, Media, MediaTag
from leagues.models import League, Registration
from messaging.models import Block, Member, Message, PersonReport, Report
from organizations.models import OrganizationStaff
from scheduling.models import CalendarFeed, CoachEvent, EventSignup
from teams.models import PastStaff, TeamMember, TeamStaff
from tracker.models import DrillSession, PracticeSession, Stat

from .models import MessagingBan, StaffAction
from .reasons import Reason
from .views import action_json, error, is_staff, millis, not_found, person_json

# How many accounts a search finds, and how many of each list an account's page shows.
FOUND = 25
SHOWN = 10


def found_json(user):
    """An account in search results: enough to tell people with the same name apart."""
    return person_json(user) | {'email': user.email, 'phone': user.phone, 'joinedAt': millis(user.date_joined)}


@api_view(['GET'])
def search(request):
    """GET ?q=: {accounts}, up to 25 accounts whose name, email, phone, username, or id match, newest first."""
    if not is_staff(request.user):
        return not_found()
    q = (request.query_params.get('q') or '').strip()
    if not q:
        return Response({'accounts': []})
    match = Q(email__icontains=q) | Q(phone__icontains=q) | Q(username__icontains=q)
    if q.isdigit():
        match |= Q(pk=int(q))
    words = q.split()
    if len(words) > 1:
        match |= Q(first_name__icontains=words[0], last_name__icontains=' '.join(words[1:]))
    else:
        match |= Q(first_name__icontains=q) | Q(last_name__icontains=q)
    found = User.objects.filter(match).order_by('-date_joined')[:FOUND]
    return Response({'accounts': [found_json(u) for u in found]})


def state(user):
    """Whether the account is on, and if not, who turned it off: they did, a parent did, or EveryGameHQ did."""
    if user.is_active:
        return {'on': True, 'by': None, 'at': None, 'deleteAfter': None}
    if user.deactivated_at is None:
        by = 'everygamehq'
    elif user.deactivated_by_id == user.id:
        by = 'self'
    else:
        by = 'parent'
    return {
        'on': False,
        'by': by,
        'byPerson': person_json(user.deactivated_by) if by == 'parent' else None,
        'at': millis(user.deactivated_at),
        'deleteAfter': millis(user.delete_after),
    }


def report_summary(report, about):
    return {
        'id': report.id,
        'about': about,
        'reason': report.category,
        'reasonLabel': Reason(report.category).label if report.category in Reason.values else None,
        'details': report.reason,
        'reportedBy': person_json(report.reported_by),
        'createdAt': millis(report.created_at),
        'open': not report.reviewed if isinstance(report, AbuseReport) else report.resolved_at is None,
    }


def account_page(user):
    """Everything about an account, as the Accounts page shows it."""
    now = timezone.now()
    ban = MessagingBan.objects.current().filter(user=user).select_related('staff').first()
    token = Token.objects.filter(user=user).first()

    parents = Link.objects.filter(member=user, deleted=False).select_related('manager')
    children = Link.objects.filter(manager=user, deleted=False).select_related('member')
    guardian_requests = GuardianRequest.objects.filter(Q(player=user) | Q(parent=user), status='pending').select_related('player', 'parent')

    memberships = TeamMember.objects.filter(player=user).select_related('team').order_by('-joined_at')
    staff_roles = TeamStaff.objects.filter(user=user).select_related('team')
    past_staff = PastStaff.objects.filter(user=user).select_related('team')
    organizations = OrganizationStaff.objects.filter(user=user).select_related('organization')
    leagues = League.objects.filter(admins=user)

    coaching = CoachEvent.objects.filter(Q(coach=user) | Q(other_coaches=user)).distinct()
    signups = EventSignup.objects.filter(person=user).select_related('event', 'signed_up_by').order_by('-event__date')
    registrations = Registration.objects.filter(player=user).select_related('season__league', 'division').order_by('-created_at')

    uploads = Media.objects.filter(uploaded_by=user)
    upload_reports = AbuseReport.objects.filter(media__uploaded_by=user).select_related('reported_by', 'media')
    message_reports = Report.objects.filter(message__sender=user).select_related('reported_by')
    person_reports = PersonReport.objects.filter(person=user).select_related('reported_by')
    reports_made = (
        AbuseReport.objects.filter(reported_by=user).count()
        + Report.objects.filter(reported_by=user).count()
        + PersonReport.objects.filter(reported_by=user).count()
    )
    reports = sorted(
        [
            *(report_summary(r, 'photo' if r.media.kind == 'photo' else 'video') for r in upload_reports),
            *(report_summary(r, 'message') for r in message_reports),
            *(report_summary(r, 'person') for r in person_reports),
        ],
        key=lambda r: -r['createdAt'],
    )

    emails = SentEmail.objects.filter(to__icontains=user.email)[:SHOWN] if user.email else []
    texts = SentText.objects.filter(to=user.phone)[:SHOWN] if user.phone else []

    return {
        'account': person_json(user) | {
            'email': user.email,
            'phone': user.phone,
            'emailVerified': user.email_verified,
            'phoneVerified': user.phone_verified,
            'birthDate': user.birth_date.isoformat() if user.birth_date else None,
            'age': user.age,
            'timezone': user.timezone or None,
            'claimed': user.claimed,
            'canRsvp': user.can_rsvp,
            'createdBy': person_json(user.created_by),
            'joinedAt': millis(user.date_joined),
            # Only kept since logging in started recording it.
            'lastLogin': millis(user.last_login),
            'loggedIn': token is not None,
            'betaFeatures': user.beta_features,
            'staff': user.is_moderator,
            'djangoAdmin': user.is_staff,
        },
        'state': state(user),
        'ban': {'staff': public_json(ban.staff) if ban.staff else None, 'createdAt': millis(ban.created_at)} if ban else None,
        'devices': [{'platform': d.platform, 'addedAt': millis(d.created_at), 'usedAt': millis(d.updated_at)} for d in PushDevice.objects.filter(user=user)],
        'calendarFeed': CalendarFeed.objects.filter(user=user).exists(),
        'family': {
            'parents': [{'person': person_json(l.manager), 'relationship': l.get_relationship_display() if l.relationship else None} for l in parents],
            'children': [{'person': person_json(l.member), 'relationship': l.get_relationship_display() if l.relationship else None} for l in children],
            'requests': [
                {'player': person_json(r.player), 'parent': person_json(r.parent), 'createdAt': millis(r.created_at)} for r in guardian_requests
            ],
        },
        'teams': {
            'playing': [
                {'id': m.team_id, 'name': m.team.name, 'joinedAt': millis(m.joined_at), 'leftAt': millis(m.left_at)} for m in memberships
            ],
            'running': [{'id': s.team_id, 'name': s.team.name, 'role': s.get_role_display()} for s in staff_roles],
            'past': [{'id': s.team_id, 'name': s.team.name, 'role': s.get_role_display()} for s in past_staff],
        },
        'organizations': [{'id': s.organization_id, 'name': s.organization.name, 'role': s.get_role_display()} for s in organizations],
        'leagues': [{'slug': l.slug, 'name': l.name} for l in leagues],
        'events': {
            'coaching': coaching.count(),
            'coachingUpcoming': coaching.filter(date__gte=now.date(), canceled_at__isnull=True).count(),
            'signups': signups.count(),
            'recentSignups': [
                {
                    'id': s.event_id,
                    'title': s.event.title,
                    'date': s.event.date.isoformat(),
                    'signedUpBy': person_json(s.signed_up_by),
                }
                for s in signups[:SHOWN]
            ],
            'registrations': [
                {
                    'league': r.season.league.name,
                    'season': r.season.name,
                    'division': r.division.name,
                    'status': r.get_status_display(),
                    'createdAt': millis(r.created_at),
                }
                for r in registrations[:SHOWN]
            ],
        },
        'photos': {
            'uploaded': uploads.filter(deleted=False).count(),
            'deleted': uploads.filter(deleted=True).count(),
            'hidden': uploads.filter(hidden=True).count(),
            'taggedIn': MediaTag.objects.filter(person=user).count(),
        },
        'messages': {
            'conversations': Member.objects.filter(user=user, left_at__isnull=True).count(),
            'sent': Message.objects.filter(sender=user).count(),
            'removed': Message.objects.filter(sender=user, removed_at__isnull=False).count(),
            'blocked': [person_json(b.blocked) for b in Block.objects.filter(user=user).select_related('blocked')],
            'blockedBy': [person_json(b.user) for b in Block.objects.filter(blocked=user).select_related('user')],
        },
        'practice': {
            'stats': Stat.objects.filter(player=user, deleted=False).count(),
            'practiceSessions': PracticeSession.objects.filter(player=user, deleted=False).count(),
            'drillSessions': DrillSession.objects.filter(player=user, deleted=False).count(),
        },
        'reports': reports,
        'reportsMade': reports_made,
        'notifications': {
            'total': Notification.objects.filter(user=user).count(),
            'unread': Notification.objects.filter(user=user, read=False).count(),
        },
        'emails': [
            {'subject': e.subject, 'type': e.get_email_type_display(), 'status': e.status, 'error': e.error, 'sentAt': millis(e.sent_at)}
            for e in emails
        ],
        'texts': [
            {'type': x.get_text_type_display(), 'status': x.status, 'error': x.error, 'sentAt': millis(x.sent_at)} for x in texts
        ],
        'staffActions': [action_json(a) for a in StaffAction.objects.filter(person=user).exclude(action=StaffAction.Action.VIEW_ACCOUNT).select_related('staff', 'person')[:SHOWN * 2]],
    }


@api_view(['GET'])
def account(request, user_id):
    """Everything about an account: see account_page. Looking is kept with what staff do."""
    if not is_staff(request.user):
        return not_found()
    user = User.objects.select_related('created_by', 'deactivated_by').filter(pk=user_id).first()
    if user is None:
        return error('No such account.', status.HTTP_404_NOT_FOUND)
    StaffAction.objects.create(staff=request.user, action=StaffAction.Action.VIEW_ACCOUNT, person=user)
    return Response(account_page(user))
