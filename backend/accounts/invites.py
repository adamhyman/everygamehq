"""Invites for a youth's parent or guardian to link their own account to the youth.

A youth's coach or parent invites someone by email or phone. The server emails an email invite. For a phone,
the app gets an invite link and texts it from the coach's or parent's own phone. Either way, the parent opens
the link, signs up or logs in, and accepts, which links their account to the youth as a parent. If the parent
already has an account with that email or phone, they also get a notification and can accept from their
Notifications page. A youth can have invites out to several addresses at once.
"""

import secrets
from datetime import timedelta

from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from sync.models import next_version

from .login_links import hash_token
from .mail import send
from .models import Link, Notification, ParentInvite, SentEmail, User

LIFETIME = timedelta(days=30)
RESEND_WAIT = timedelta(seconds=60)
# Invites out for one youth at a time, so nobody can be sent dozens.
MOST_PER_YOUTH = 10


def create_invite(youth, invited_by, email=None, phone=None, relationship=''):
    """A new invite to this address, replacing earlier ones to it so only the latest works, and a notification
    for the parent if they already have an account. With no relationship, an earlier invite's is kept. Returns (token, expires_at, relationship), or None if an email invite went
    to this address less than a minute ago. Phone invites are texted from the inviter's own phone, so they can
    be made again right away."""
    now = timezone.now()
    earlier = ParentInvite.objects.filter(youth=youth, email=email, phone=phone)
    if email and earlier.filter(created_at__gt=now - RESEND_WAIT).exists():
        return None
    if not relationship:
        relationship = earlier.exclude(relationship='').values_list('relationship', flat=True).first() or ''
    earlier.delete()
    token = secrets.token_urlsafe(32)
    expires_at = now + LIFETIME
    invite = ParentInvite.objects.create(
        youth=youth, invited_by=invited_by, email=email, phone=phone, relationship=relationship,
        token_hash=hash_token(token), expires_at=expires_at,
    )
    notify(invite)
    return token, expires_at, relationship


def account_for(email=None, phone=None):
    """The adult account that has confirmed this email or phone, or None."""
    users = User.objects.filter(is_active=True).exclude(type=User.Type.YOUTH)
    if email:
        return users.filter(email=email, email_verified=True).first()
    return users.filter(phone=phone, phone_verified=True).first()


def notify(invite):
    """Tells the parent about the invite on their Notifications page, if the address is their account's and
    they aren't already the youth's parent. Replaces any earlier invite notification about this youth."""
    parent = account_for(email=invite.email, phone=invite.phone)
    if parent is None or parent.pk in (invite.youth_id, invite.invited_by_id):
        return
    if Link.objects.filter(manager=parent, member=invite.youth, role=Link.Role.PARENT, deleted=False).exists():
        return
    kind = Notification.Kind.PARENT_INVITE
    Notification.objects.filter(user=parent, kind=kind, youth=invite.youth, answer='').delete()
    Notification.objects.create(
        user=parent, kind=kind, parent_invite=invite, youth=invite.youth, invited_by=invite.invited_by
    )


def invite_url(request, token):
    return request.build_absolute_uri(reverse('parent-invite-page', args=[token]))


def name_of(user, fallback):
    return user.first_name or user.full_name or fallback


def invite_message(youth, invited_by, url, has_account, relationship=''):
    """(subject, body) for an invite. The body also works as a text message."""
    kid = name_of(youth, 'your child')
    as_who = Link.Relationship(relationship).label.lower() if relationship else 'parent or guardian'
    by = invited_by.full_name or 'Someone'
    if has_account:
        ask = f"Open this link to connect your EveryGameHQ account to {kid}'s and follow their practice:"
    else:
        ask = f"Sign up for EveryGameHQ to see and manage {kid}'s account. Open this link to get started:"
    body = f"{by} added {kid} to EveryGameHQ and listed you as {kid}'s {as_who}.\n\n{ask}\n{url}\n\nThe link expires in 30 days."
    return f'{by} added {kid} to EveryGameHQ', body


def has_account(email=None, phone=None):
    """Whether this email or phone belongs to an active adult account, confirmed or not."""
    users = User.objects.filter(is_active=True).exclude(type=User.Type.YOUTH)
    return users.filter(email=email).exists() if email else users.filter(phone=phone).exists()


def email_invite(request, youth, invited_by, email, relationship=''):
    """Emails an invite to this address, once the current transaction commits.
    Returns False without sending if one went to that address less than a minute ago."""
    created = create_invite(youth, invited_by, email=email, relationship=relationship)
    if created is None:
        return False
    token, _, relationship = created
    subject, body = invite_message(youth, invited_by, invite_url(request, token), has_account(email=email), relationship)
    # Sent after commit, so a request that fails doesn't leave an email out for an invite that doesn't exist.
    transaction.on_commit(lambda: send(subject, body, email, SentEmail.Type.PARENT_INVITE, invited_by))
    return True


def find_invite(token):
    """The invite this token belongs to, or None if it's wrong, expired, or was cancelled."""
    if not isinstance(token, str) or not 0 < len(token) <= 100:
        return None
    invite = ParentInvite.objects.select_related('youth', 'invited_by').filter(token_hash=hash_token(token.strip())).first()
    return invite if still_good(invite) else None


def still_good(invite):
    """Whether the invite can still be accepted: it hasn't expired, and its youth is still a youth."""
    if invite is None or invite.expires_at <= timezone.now():
        return False
    return invite.youth.type == User.Type.YOUTH and invite.youth.is_active


def accept(invite, user):
    """Links the user to the invite's youth as a parent, related as the invite says. The invite works once, and other invites for this youth
    to the user's own email or phone are done with too."""
    youth = invite.youth
    Notification.objects.filter(user=user, kind=Notification.Kind.PARENT_INVITE, youth=youth, answer='').update(
        answer=Notification.Answer.ACCEPTED, read=True
    )
    invite.delete()
    for field in ('email', 'phone'):
        if getattr(user, field):
            ParentInvite.objects.filter(youth=youth, **{field: getattr(user, field)}).delete()
    if not user.is_parent:
        user.is_parent = True
        user.save(update_fields=['is_parent'])
    if not Link.objects.filter(manager=user, member=youth, deleted=False).exists():
        Link.objects.create(
            manager=user, member=youth, role=Link.Role.PARENT, relationship=invite.relationship,
            updated_at=timezone.now(), version=next_version(),
        )


def cancel(invite):
    """Cancels an invite, taking back the notification it made if the parent hasn't answered it."""
    Notification.objects.filter(parent_invite=invite, answer='').delete()
    invite.delete()


def invite_json(invite):
    """An invite as the youth's coach or parent sees it: where it went, who sent it, and whether the address
    already belongs to someone's account."""
    return {
        'id': invite.id,
        'email': invite.email,
        'phone': invite.phone,
        'relationship': invite.relationship or None,
        'hasAccount': has_account(email=invite.email, phone=invite.phone),
        'invitedBy': invite.invited_by.to_json(full=False),
        'sentAt': round(invite.created_at.timestamp() * 1000),
        'expiresAt': round(invite.expires_at.timestamp() * 1000),
        'expired': invite.expires_at <= timezone.now(),
    }
