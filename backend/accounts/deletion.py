"""Turning off and deleting accounts. A turned-off account can't log in, gets nothing, and nobody else sees it: not on
team rosters, as anyone's coach, or on public pages. Its owner turns it back on by logging in, or for a youth, a parent
or guardian does. An account turned off to be deleted is deleted for good GRACE_DAYS later (delete_due, which `manage.py
send_pending` runs), unless it's turned back on first.

Deleting keeps what's about other people, like the practice a coach recorded for a player. Everything else of theirs
goes with them: their stats and practice, photos and videos, notifications, sign-ups, and events that have ended."""

import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.authtoken.models import Token

from gallery.models import Media, MediaTag
from leagues.models import League, Registration
from organizations.models import OrganizationStaff
from scheduling.models import CanceledSignup, CoachEvent, EventSignup
from scheduling.news import day
from scheduling.times import past, upcoming
from sync.models import next_version
from teams.models import TeamStaff
from tracker.models import DrillSession, PracticeLocation, PracticeSession

from .mail import send
from .models import Link, PushDevice, SentEmail, SentText, User

logger = logging.getLogger(__name__)

# How long an account turned off to be deleted waits, so its owner can change their mind.
GRACE_DAYS = 90


def goes_with(user):
    """The youth players turned off and deleted along with this account: those only they are parent or guardian of,
    who don't run their own account. Youth who do keep theirs."""
    others = Link.objects.filter(deleted=False).exclude(manager=user).values('member')
    return list(
        User.objects.filter(type=User.Type.YOUTH, claimed=False, manager_links__manager=user, manager_links__deleted=False)
        .exclude(pk__in=others)
        .order_by('first_name', 'last_name')
    )


def problems(user):
    """Sentences saying what this person runs that needs someone else first, or none when the account can be
    deleted."""
    found = []
    for league in League.objects.filter(admins=user):
        if not league.runners().exclude(pk=user.pk).exists():
            found.append(f'The league {league.name} needs another admin. Add one on its manage page first.')
    for staff in OrganizationStaff.objects.filter(user=user, role=OrganizationStaff.Role.ADMIN).select_related('organization'):
        organization = staff.organization
        if not organization.staff.filter(role=OrganizationStaff.Role.ADMIN).exclude(user=user).exists():
            found.append(f'The organization {organization.name} needs another admin. Add one on its manage page first.')
    heads = TeamStaff.objects.filter(
        user=user, role=TeamStaff.Role.HEAD_COACH, team__league__isnull=True, team__archived_at__isnull=True,
    ).select_related('team')
    for staff in heads:
        if not staff.team.staff.filter(role=TeamStaff.Role.HEAD_COACH).exclude(user=user).exists():
            found.append(
                f'The team {staff.team.name} needs a head coach. Make someone else its head coach, or archive it in its '
                'Settings, first.'
            )
    led = CoachEvent.objects.filter(coach=user, organization__isnull=False, canceled_at__isnull=True).select_related('organization')
    for event in upcoming(led):
        found.append(
            f"You're the lead coach of {event.title} on {day(event.date)}. Ask {event.organization.name}'s admins to "
            'choose another lead coach first.'
        )
    own = CoachEvent.objects.filter(coach=user, organization__isnull=True, canceled_at__isnull=True, signups__isnull=False).distinct()
    for event in upcoming(own):
        found.append(f'People are signed up for {event.title} on {day(event.date)}. Cancel it first, so they\'re told.')
    return found


def deactivate(person, by, delete):
    """Turns off the account, and the youth who go with it (see goes_with), logging them out everywhere. by is who did
    it: the person, or a youth's parent or guardian. With delete, they're deleted for good in GRACE_DAYS. Check
    problems first. Returns everyone turned off."""
    now = timezone.now()
    people = [person, *goes_with(person)]
    with transaction.atomic():
        for u in people:
            u.is_active = False
            u.deactivated_at = now
            # The youth who go with someone are turned back on with them.
            u.deactivated_by = by if u == person else person
            u.delete_after = now + timedelta(days=GRACE_DAYS) if delete else None
            u.updated_at = now
            u.save()
        Token.objects.filter(user__in=people).delete()
        PushDevice.objects.filter(user__in=people).delete()
    return people


def can_log_back_in(user):
    """Whether logging in turns this account back on: they turned it off themselves, not a parent or the admins."""
    return not user.is_active and user.deactivated_at is not None and user.deactivated_by_id == user.pk


def reactivate(person):
    """Turns the account back on, and the youth turned off with it, so nothing is deleted."""
    with_them = User.objects.filter(deactivated_by=person, deactivated_at=person.deactivated_at).exclude(pk=person.pk)
    now = timezone.now()
    for u in [person, *with_them]:
        u.is_active = True
        u.deactivated_at = u.deactivated_by = u.delete_after = None
        u.updated_at = now
        u.save()


def delete_due():
    """Deletes the accounts whose time to change their minds has run out, and emails the people who ran them. Returns
    how many."""
    count = 0
    for pk in User.objects.filter(is_active=False, delete_after__lte=timezone.now()).values_list('pk', flat=True):
        user = User.objects.filter(pk=pk, is_active=False, delete_after__lte=timezone.now()).first()
        if user is None:  # deleted with their parent
            continue
        try:
            gone = delete_account(user)
        except Exception:
            logger.exception('Could not delete account %s', pk)
            continue
        count += len(gone)
        if user.type == User.Type.ADULT and user.email:
            send(
                'Your EveryGameHQ account was deleted',
                f'Your EveryGameHQ account was deleted, {GRACE_DAYS} days after you asked. Its stats, practice, photos, '
                'and videos are gone too. You can make a new account any time.',
                user.email,
                SentEmail.Type.OTHER,
            )
    return count


def delete_account(user):
    """Deletes the account, and the youth only they were parent or guardian of (see goes_with). What's about anyone else is given to them, so it stays: stats and practice recorded for a player become
    the player's own, and sign-ups and league registrations made for someone stay theirs."""
    gone = [user, *goes_with(user)]
    ids = [u.pk for u in gone]
    now = timezone.now()
    with transaction.atomic():
        for model in (PracticeLocation, PracticeSession, DrillSession):
            for record in model.objects.filter(owner__in=ids).exclude(player__in=ids):
                # A clientId is only unique among one person's records, so the player's own could clash with it.
                record.owner_id, record.client_id = record.player_id, None
                record.updated_at, record.version = now, next_version()
                record.save(update_fields=['owner', 'client_id', 'updated_at', 'version'])
        for model in (EventSignup, CanceledSignup):
            model.objects.filter(signed_up_by__in=ids).exclude(person__in=ids).update(signed_up_by=F('person'))
        CanceledSignup.objects.filter(canceled_by__in=ids).exclude(person__in=ids).update(canceled_by=F('person'))
        Registration.objects.filter(registered_by__in=ids).exclude(player__in=ids).update(registered_by=F('player'))
        MediaTag.objects.filter(tagged_by__in=ids).exclude(person__in=ids).update(tagged_by=F('person'))
        # An organization's event that has ended stays on its page and families' calendars, led by another coach who
        # worked it, if there was one.
        for event in past(CoachEvent.objects.filter(coach__in=ids, organization__isnull=False)):
            helper = event.other_coaches.exclude(pk__in=ids).order_by('pk').first()
            if helper:
                event.other_coaches.remove(helper)
                event.coach = helper
                event.save(update_fields=['coach'])
        # Uploads are only marked deleted when people delete them, so their files are removed here.
        for media in Media.objects.filter(uploaded_by__in=ids):
            storage, name = media.file.storage, media.file.name
            transaction.on_commit(lambda storage=storage, name=name: storage.delete(name))
        SentEmail.objects.filter(to__in=[u.email for u in gone if u.email]).delete()
        SentText.objects.filter(to__in=[u.phone for u in gone if u.phone]).delete()
        User.objects.filter(pk__in=ids).delete()
    return gone

