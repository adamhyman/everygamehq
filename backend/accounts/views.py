import logging
from urllib.parse import urlencode

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.timezone import now
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.throttling import AnonRateThrottle
from rest_framework.response import Response

from . import notify, push, sms
from .backends import TEST_LOGIN_CODE, is_test_account
from . import deletion, email_layout, invites
from .approvals import ask_for_photo
from .mail import send
from .codes import send_code, use_code
from scheduling.models import CalendarFeed
from sync.models import next_version

from .login_links import create_link, use_link
from .photos import PROFILE_PHOTO_SIDE, photo_url, read_photo, replace_photo
from .models import (
    Link,
    Notification,
    ParentInvite,
    ProfilePhoto,
    PushDevice,
    SentEmail,
    User,
    VerificationCode,
    check_timezone,
    normalize_email,
    normalize_phone,
    public_json,
)
from .profiles import ADULT_ACCOUNT_AGE, OWN_ACCOUNT_AGE, apply_profile, parse_birth_date, parse_calendar_colors, parse_id


logger = logging.getLogger(__name__)


def error(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({'error': message}, status=code)


def can_log_in():
    """Who can log in: everyone whose account is on, and those who turned theirs off, which logging in turns back on
    (see accounts/deletion.py)."""
    return Q(is_active=True) | Q(deactivated_at__isnull=False, deactivated_by=F('pk'))


def who_logs_in(via, contact):
    """The user who logs in with this email or phone, or None. An email they haven't verified doesn't work once their
    phone is verified: it could be mistyped, and whoever has that address could get into their account."""
    user = User.objects.filter(can_log_in(), **{via: contact}).first()
    if user is not None and via == 'email' and not user.email_verified and user.phone and user.phone_verified:
        return None
    return user


def logged_in(user, code=status.HTTP_200_OK, timezone=None):
    """The login: its token and the account. timezone is the device's, which becomes where they live if that isn't
    known yet. An account its owner turned off is turned back on, and welcomeBack says so: {wasDeleting}, whether it
    was going to be deleted."""
    welcome = None
    if deletion.can_log_back_in(user):
        welcome = {'wasDeleting': user.delete_after is not None}
        deletion.reactivate(user)
    if timezone and not user.timezone:
        try:
            user.timezone = check_timezone(timezone)
            user.save(update_fields=['timezone'])
        except ValueError:
            pass
    # Kept for EveryGameHQ staff's Accounts page. update() so it isn't a change other devices sync.
    User.objects.filter(pk=user.pk).update(last_login=now())
    token, _ = Token.objects.get_or_create(user=user)
    return Response({'token': token.key, 'user': user.own_json(), 'welcomeBack': welcome}, status=code)


class LoginCodeThrottle(AnonRateThrottle):
    """Limits how many codes one IP address can have sent, so nobody can use us to flood inboxes and phones."""

    scope = 'login_code'

    def get_rate(self):
        return settings.LOGIN_CODE_RATE


def contact_from(identifier):
    """('email', address) or ('phone', number) from what someone typed. Raises ValidationError."""
    identifier = str(identifier or '').strip()
    if '@' in identifier:
        return 'email', normalize_email(identifier)
    phone = normalize_phone(identifier)
    if not phone:
        raise ValidationError('Enter your email or phone number.')
    return 'phone', phone


@api_view(['POST'])
@permission_classes([AllowAny])
@throttle_classes([LoginCodeThrottle])
def register(request):
    """Makes an account from firstName, lastName, roles, birthDate, phone, and an optional email, and texts a
    login code to the phone. Logging in with it finishes signing up."""
    data = request.data
    try:
        email = normalize_email(data.get('email'))
        phone = normalize_phone(data.get('phone'))
    except ValidationError as e:
        return error(e.messages[0])
    if not phone:
        return error('Enter your phone number.')
    if data.get('type') == User.Type.YOUTH:
        return error('Youth accounts are added by a coach or parent.')
    roles = roles_from(data)
    if not roles:
        return error('Choose Player, Coach, Parent / Guardian, or more than one.')
    try:
        birth_date = parse_birth_date(data.get('birthDate'))
    except ValidationError as e:
        return error(e.messages[0])
    if User(birth_date=birth_date).age < OWN_ACCOUNT_AGE:
        return error(
            f'You need to be {OWN_ACCOUNT_AGE} or older to make your own account. A parent or guardian must create '
            'an account first, and then add you as their player.'
        )
    if not sms.available():
        return error("We can't text codes right now, so new accounts can't be made. Try again later.")
    existing = (email and User.objects.filter(email=email).first()) or (
        phone and User.objects.filter(phone=phone).first()
    )
    if existing:
        if not existing.claimed:
            return error('You were already added by a coach or parent. Log in with a code instead.', 409)
        return error('An account with this email or phone number already exists. Log in instead.', 409)

    user = User(
        first_name=str(data.get('firstName') or '').strip()[:150],
        last_name=str(data.get('lastName') or '').strip()[:150],
        email=email,
        phone=phone,
        birth_date=birth_date,
        claimed=True,
    )
    user.set_roles(roles)
    user.set_unusable_password()
    try:
        user.save()
    except IntegrityError:  # someone else registered the same email or phone a moment ago
        return error('An account with this email or phone number already exists. Log in instead.', 409)
    try:
        send_code(user, VerificationCode.Purpose.LOGIN, 'phone', triggered_by=user)
    except OSError:
        logger.exception('Could not send a sign-up code')
        return error("Your account is made, but we couldn't text a code to that number. Try logging in again in a few minutes.", 502)
    return Response({'detail': f'We texted a code to {phone}.', 'identifier': phone}, status=status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([AllowAny])
@throttle_classes([LoginCodeThrottle])
def login_code_start(request):
    """Sends a login code to {identifier}, an email or phone number. Answers the same whether or not there's an
    account, or its email still has to be verified, so it can't be used to find out who's signed up."""
    try:
        via, contact = contact_from(request.data.get('identifier'))
    except ValidationError as e:
        return error(e.messages[0])
    if via == 'phone' and not sms.available():
        return error("We can't text codes yet. Use your email instead.")
    user = who_logs_in(via, contact)
    # Test accounts use the fixed code, so there's nothing to send.
    if user is not None and not is_test_account(user):
        try:
            send_code(user, VerificationCode.Purpose.LOGIN, via)
        except sms.Unavailable:
            return error("We can't text codes yet. Use your email instead.")
        except OSError:
            logger.exception('Could not send a login code')
            return error(f"We couldn't send a code to {contact} just now. Try again in a few minutes, or use your email.", 502)
    detail = f"If there's an account for {contact}, we sent it a code. It expires in 15 minutes."
    if via == 'email':
        detail += " If you haven't verified this email yet, log in with your phone number instead."
    return Response({'detail': detail})


@api_view(['POST'])
@permission_classes([AllowAny])
def login_code_verify(request):
    """Logs in with {identifier, code, timezone}. The code arrived, so that email or phone is verified, and the person
    runs the account from now on. timezone is the device's (see logged_in)."""
    wrong = error('That code is wrong or has expired.', status.HTTP_401_UNAUTHORIZED)
    try:
        via, contact = contact_from(request.data.get('identifier'))
    except ValidationError:
        return wrong
    user = who_logs_in(via, contact)
    if user is None:
        return wrong
    code = str(request.data.get('code') or '').strip()
    # While developing, test accounts log in with a fixed code. A test youth stays managed by their parent and
    # coach, so the parent can still edit them.
    if is_test_account(user) and code == TEST_LOGIN_CODE:
        if user.type == User.Type.YOUTH:
            return logged_in(user, timezone=request.data.get('timezone'))
        used = 'email'
    else:
        with transaction.atomic():
            used = use_code(user, VerificationCode.Purpose.LOGIN, code)
        if used is None:
            return wrong
    if used == 'email':
        user.email_verified = True
    else:
        user.phone_verified = True
    user.claimed = True
    user.save()
    return logged_in(user, timezone=request.data.get('timezone'))


@api_view(['POST'])
def logout(request):
    # The token is shared by all of the user's devices, so this logs them all out, and none get pushes anymore.
    Token.objects.filter(user=request.user).delete()
    PushDevice.objects.filter(user=request.user).delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(['POST'])
def push_device(request):
    """POST {token, platform} from the app once you've let it send notifications: Expo's push token for this phone,
    and "ios" or "android". Your notifications are pushed to it until you log out, or someone else logs in on it."""
    token = request.data.get('token')
    if not push.valid_token(token):
        return error("This phone couldn't be set up for notifications.")
    platform = request.data.get('platform')
    PushDevice.objects.update_or_create(
        token=token, defaults={'user': request.user, 'platform': platform if platform in ('ios', 'android') else ''},
    )
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(['GET', 'PUT'])
def me(request):
    """GET your account. PUT {timezone} says where you live, like America/Denver. The website and app send it from
    the device when it isn't set yet. PUT {calendarColors} sets the colors you picked for your calendar. PUT
    {birthDate} adds your date of birth, once, to an adult account made before everyone was asked for one. PUT
    {coachPageEmail, coachPagePhone}, for coaches, says whether your coach page shows your email and phone number to
    people who are logged in. Only what's sent changes. How you're told about notifications is set with
    /api/auth/notification-settings/."""
    if request.method == 'PUT':
        fields = []
        if 'birthDate' in request.data:
            try:
                birth_date = parse_birth_date(request.data.get('birthDate'))
            except ValidationError as e:
                return error(e.messages[0])
            if request.user.type == User.Type.YOUTH:
                return error('Ask a parent to add your date of birth.', status.HTTP_403_FORBIDDEN)
            if request.user.birth_date is not None and request.user.birth_date != birth_date:
                return error("Your date of birth can't be changed once it's added.", status.HTTP_403_FORBIDDEN)
            if User(birth_date=birth_date).age < OWN_ACCOUNT_AGE:
                return error(
                    f'You need to be {OWN_ACCOUNT_AGE} or older to have your own account. Ask a parent or guardian to '
                    'make an account and add you as their player.'
                )
            request.user.birth_date = birth_date
            fields.append('birth_date')
        if 'timezone' in request.data:
            try:
                request.user.timezone = check_timezone(request.data.get('timezone'))
            except ValueError as e:
                return error(str(e))
            fields.append('timezone')
        if 'calendarColors' in request.data:
            try:
                request.user.calendar_colors = parse_calendar_colors(request.data['calendarColors'], request.user)
            except ValidationError as e:
                return error(e.messages[0])
            fields.append('calendar_colors')
        for key, field in (('coachPageEmail', 'coach_page_email'), ('coachPagePhone', 'coach_page_phone')):
            if key in request.data:
                if not isinstance(request.data[key], bool):
                    return error(f'{key} must be true or false.')
                if not request.user.is_coach:
                    return error('Only coaches have a coach page.', status.HTTP_403_FORBIDDEN)
                setattr(request.user, field, request.data[key])
                fields.append(field)
        if fields:
            request.user.save(update_fields=fields)
    return Response(request.user.own_json())


@api_view(['GET', 'PUT'])
def notification_settings(request, youth_id=None):
    """GET how you're told about notifications outside EveryGameHQ, or with a youth's id, how your child is: each
    category with whether it's emailed, pushed to their phones, and, for those that can be, texted; and the silent hours
    when texts wait. PUT {notifications: {email: {category: true or false}, text: {category: true or false}, push:
    {category: true or false}}, silentHours: {start, end, weekend, urgent} or null} changes them; only what's sent
    changes. A youth sees theirs, but only their parents and guardians change them."""
    person = request.user
    if youth_id is not None:
        person = User.objects.filter(pk=youth_id, type=User.Type.YOUTH).first()
        parent = person and Link.objects.filter(manager=request.user, member=person, deleted=False).exists()
        if not parent:
            return error('Only their parents and guardians can see how they get notifications.', status.HTTP_404_NOT_FOUND)
    can_change = person.type != User.Type.YOUTH or person.pk != request.user.pk
    if request.method == 'PUT':
        if not can_change:
            return error('Ask a parent to change how you get notifications.', status.HTTP_403_FORBIDDEN)
        fields = []
        try:
            if 'notifications' in request.data:
                person.notification_settings = notify.parse_settings(request.data['notifications'], person.notification_settings)
                fields.append('notification_settings')
            if 'silentHours' in request.data:
                person.silent_hours = notify.parse_silent_hours(request.data['silentHours'])
                fields.append('silent_hours')
        except ValidationError as e:
            return error(e.messages[0])
        if fields:
            person.save(update_fields=fields)
    return Response(notify.settings_json(person, can_change))


def roles_from(data):
    """The roles in {roles: [...]}, or in {type} from app versions that had one type per account. None if
    there are none, or one isn't Player, Coach, or Parent."""
    roles = data.get('roles')
    if roles is None and data.get('type') in User.ROLES:
        roles = [data['type']]
    if not isinstance(roles, list) or not roles or any(role not in User.ROLES for role in roles):
        return None
    return roles


@api_view(['POST'])
def change_account_type(request):
    """Sets {roles}: any of Player, Coach, and Parent. A youth may switch to an adult account at 18, once
    their email or phone is verified, and from then on logs in with codes to it."""
    user = request.user
    roles = roles_from(request.data)
    if not roles:
        return error('Choose Player, Coach, Parent / Guardian, or more than one.')
    if user.type == User.Type.YOUTH:
        if user.age is None:
            return error('Ask your parent or coach to add your date of birth first.', status.HTTP_403_FORBIDDEN)
        if user.age < ADULT_ACCOUNT_AGE:
            return error(f'You can switch accounts once you are {ADULT_ACCOUNT_AGE}.', status.HTTP_403_FORBIDDEN)
        if not ((user.email and user.email_verified) or (user.phone and user.phone_verified)):
            return error('Verify your email or phone number first.', status.HTTP_403_FORBIDDEN)
        user.claimed = True
        # Their coaches and parents stay linked, but can't invite more parents now that they run their own account.
        ParentInvite.objects.filter(youth=user).delete()
        # As an adult, they're a coach only if they choose Coach.
        user.is_junior_coach = False
        # Their parents may have their calendar link, so it's replaced; they get the new one themselves.
        CalendarFeed.reset(user)
    user.type = User.Type.ADULT
    user.set_roles(roles)
    user.updated_at = timezone.now()
    user.save()
    return Response(user.own_json())


@api_view(['POST'])
def verify_email_start(request):
    user = request.user
    if not user.email:
        return error('Add an email address first.')
    if user.email_verified:
        return error('Your email is already verified.')
    if not send_code(user, VerificationCode.Purpose.VERIFY_EMAIL, triggered_by=user):
        return error('We sent a code less than a minute ago. Wait a minute, then ask for a new one.', status.HTTP_429_TOO_MANY_REQUESTS)
    return Response({'detail': f'Code sent to {user.email}.'})


@api_view(['POST'])
def verify_email_confirm(request):
    user = request.user
    if not use_code(user, VerificationCode.Purpose.VERIFY_EMAIL, request.data.get('code')):
        return error('That code is wrong or has expired.')
    user.email_verified = True
    user.save(update_fields=['email_verified'])
    return Response(user.own_json())


@api_view(['POST'])
def login_link_create(request):
    """A parent makes a one-time link that logs their youth in on another device.
    Making a new link stops the earlier one from working."""
    youth = User.objects.filter(
        pk=parse_id(request.data.get('userId')),
        type=User.Type.YOUTH,
        manager_links__manager=request.user,
        manager_links__deleted=False,
    ).first()
    if youth is None:
        return error('You can only make login links for your own youth players.', status.HTTP_403_FORBIDDEN)
    token, expires_at = create_link(youth, request.user)
    url = request.build_absolute_uri(reverse('login-link-page', args=[token]))
    return Response(
        {'url': url, 'expiresAt': round(expires_at.timestamp() * 1000)},
        status=status.HTTP_201_CREATED,
    )


def login_link_page(request, token):
    """The page the child opens from email or iMessage. It only hands the token to the website or the app:
    opening it doesn't use up the link, since message apps open links themselves to show previews."""
    query = urlencode({'token': token})
    web_url = f'{settings.WEB_APP_URL}/login?{query}' if settings.WEB_APP_URL else None
    return render(
        request,
        'accounts/login_link.html',
        {'app_url': f'{settings.APP_LOGIN_URL}?{query}', 'web_url': web_url, 'logo': email_layout.logo_url()},
    )


@api_view(['POST'])
@permission_classes([AllowAny])
def login_link_use(request):
    with transaction.atomic():
        user = use_link(request.data.get('token'))
    if user is None:
        return error('This login link is wrong, already used, or expired. Ask your parent for a new one.')
    return logged_in(user, timezone=request.data.get('timezone'))


def managed_youth(user, youth_id):
    """The youth with this id if the user is their parent or guardian, else None."""
    return User.objects.filter(
        pk=parse_id(youth_id), type=User.Type.YOUTH, manager_links__manager=user, manager_links__deleted=False
    ).first()


@api_view(['POST'])
def youth_create(request):
    """A parent or guardian adds a youth player, who is linked to them as family. Takes firstName, lastName,
    birthDate (YYYY-MM-DD), email and phone, and how they're related (relationship, from Link.Relationship, or left
    off). Their other parents are invited afterwards, with parent-invites/. Coaches can't add players: who they coach
    comes from their teams and events."""
    user = request.user
    if user.type == User.Type.YOUTH or not user.is_parent:
        return error(
            'Only parents and guardians can add youth players. To add your child, add Parent to your account.',
            status.HTTP_403_FORBIDDEN,
        )
    relationship = request.data.get('relationship') or ''
    if relationship and relationship not in Link.Relationship.values:
        return error('Choose how you are related to them.')
    # They most likely live where the adult adding them does.
    youth = User(type=User.Type.YOUTH, created_by=user, timezone=user.timezone)
    # They log in with a login link from a parent, or with a code to their own email or phone.
    youth.set_unusable_password()
    try:
        apply_profile(youth, request.data, user)
    except ValidationError as e:
        return error(e.messages[0])
    if not youth.first_name:
        return error('Enter a first name.')
    with transaction.atomic():
        try:
            youth.save()
        except IntegrityError:
            return error('That email or phone number belongs to another account.', status.HTTP_409_CONFLICT)
        link = Link.objects.create(
            manager=user, member=youth, relationship=relationship, updated_at=timezone.now(), version=next_version(),
        )
    return Response({'user': youth.to_json(), 'link': link.to_json()}, status=status.HTTP_201_CREATED)



@api_view(['GET', 'POST'])
def account_deactivation(request, youth_id=None):
    """Turning off your account, or with a youth's id your child's (see accounts/deletion.py). GET returns {problems,
    alsoTurnedOff, graceDays}: problems are sentences saying what needs someone else first; alsoTurnedOff are the youth
    who go with it, because nobody else is their parent or guardian and they don't run their own account. POST {delete}
    turns it off once there are no problems, and with delete true, deletes it for good graceDays later. You turn yours
    back on by logging in; a youth's parents and guardians turn theirs back on (youth/<id>/reactivation/). A youth's
    parents and guardians turn theirs off."""
    user = request.user
    if youth_id is not None:
        person = managed_youth(user, youth_id)
        if person is None:
            return error('Only their parents and guardians can deactivate their account.', status.HTTP_404_NOT_FOUND)
        if not person.is_active:
            return error(f"{person.first_name or 'This'}'s account is already deactivated.")
    else:
        person = user
        if user.type == User.Type.YOUTH and Link.objects.filter(member=user, deleted=False).exists():
            return error('Ask a parent or guardian to deactivate or delete your account.', status.HTTP_403_FORBIDDEN)
    also = deletion.goes_with(person)
    problems = [p for u in (person, *also) for p in deletion.problems(u)]
    if request.method == 'GET':
        return Response({
            'problems': problems, 'alsoTurnedOff': [u.to_json(full=False) for u in also], 'graceDays': deletion.GRACE_DAYS,
        })
    if problems:
        return error(problems[0], status.HTTP_409_CONFLICT)
    delete = request.data.get('delete')
    if not isinstance(delete, bool):
        return error('delete must be true or false.')
    # Told before anything changes, while their parents are still linked.
    others = list(
        User.objects.filter(member_links__member=person, member_links__deleted=False, is_active=True)
        .exclude(pk=user.pk).distinct()
    ) if person != user else []
    deletion.deactivate(person, user, delete)
    tell_deactivated(person, also, user, others)
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(['POST'])
def youth_reactivation(request, youth_id):
    """One of a youth's parents or guardians turns their account back on, so it isn't deleted. Returns the youth."""
    person = managed_youth(request.user, youth_id)
    if person is None:
        return error('Only their parents and guardians can make their account active again.', status.HTTP_404_NOT_FOUND)
    if person.is_active:
        return error(f"{person.first_name or 'This'}'s account is already active.")
    if person.deactivated_at is None:
        return error('EveryGameHQ deactivated this account. Contact us about it.', status.HTTP_403_FORBIDDEN)
    deletion.reactivate(person)
    return Response(person.to_json())


def long_date(moment):
    """Like "March 29, 2027"."""
    d = timezone.localdate(moment)
    return f'{d:%B} {d.day}, {d.year}'


def tell_deactivated(person, also, user, others):
    """Emails that an account was turned off: its owner, when it was their own, so they know if someone else did it
    with their phone, or a youth's other parents and guardians."""
    name = person.first_name or 'Your child'
    when = long_date(person.delete_after) if person.delete_after else None
    if person == user:
        children = ''.join(f" and {u.first_name or 'your child'}'s" for u in also)
        link = notify.page('/')
        keep = f'log in before {when}' if when else 'log in any time'
        parts = [
            (f'You asked to delete your EveryGameHQ account{children}. ' if when else f'You deactivated your EveryGameHQ account{children}. ')
            + "It's deactivated now: you're logged out everywhere, nobody sees you on EveryGameHQ, and you won't get "
            "emails or texts from us.",
            f'On {when} it will be deleted for good, with its stats, practice, photos, and videos. Stats and practice '
            'you recorded for other players stay on their accounts.' if when else 'Nothing has been deleted.',
            f'To make it active again, {keep}' + (f': {link}' if link else '.'),
            "If you didn't do this, someone used your phone or computer while you were logged in.",
        ]
        subject = f'Your EveryGameHQ account will be deleted on {when}' if when else 'Your EveryGameHQ account is deactivated'
        mails = [(user, parts)]
    else:
        link = notify.page('/account')
        by = user.first_name or 'One of their parents'
        parts = [
            f"{by} deactivated {name}'s EveryGameHQ account"
            + (f'. It will be deleted for good on {when}, with its stats, practice, photos, and videos.' if when else '.'),
            f"To make it active again, pick {name} on your Account page and open Login" + (f': {link}' if link else '.'),
        ]
        subject = f"{name}'s EveryGameHQ account will be deleted on {when}" if when else f"{name}'s EveryGameHQ account is deactivated"
        mails = [(other, parts) for other in others]
    for to, body in mails:
        if to.email:
            address, text = to.email, '\n\n'.join(body)
            transaction.on_commit(lambda address=address, text=text: send(subject, text, address, SentEmail.Type.OTHER))


@api_view(['GET'])
def youth_people(request, youth_id):
    """GET: a youth player's parents and guardians, with their email and phone so they can reach each other, for
    any of them."""
    youth = managed_youth(request.user, youth_id)
    if youth is None:
        return error('You can only see the family of your own players.', status.HTTP_404_NOT_FOUND)
    links = Link.objects.filter(member=youth, deleted=False, manager__is_active=True).select_related('manager')
    people = [
        {
            'user': public_json(link.manager),
            'email': link.manager.email or None,
            'phone': link.manager.phone or None,
            'relationship': link.relationship or None,
            'you': link.manager_id == request.user.pk,
        }
        for link in links
    ]
    people.sort(key=lambda p: (p['user']['firstName'].lower(), p['user']['lastName'].lower()))
    return Response({'people': people})


def invitable_youth(request, youth_id):
    """(youth, None) if this person may invite the youth's parents and see their invites, else (None, error)."""
    youth = managed_youth(request.user, youth_id)
    if youth is None:
        return None, error('You can only invite parents of your own youth players.', status.HTTP_403_FORBIDDEN)
    return youth, None


@api_view(['GET'])
def youth_parent_invites(request, youth_id):
    """GET: the invites out to a youth's parents or guardians that haven't been accepted yet, newest first, for
    whoever may invite them."""
    youth, problem = invitable_youth(request, youth_id)
    if problem:
        return problem
    pending = ParentInvite.objects.filter(youth=youth).select_related('invited_by').order_by('-created_at')
    return Response({'invites': [invites.invite_json(invite) for invite in pending]})


@api_view(['POST'])
def parent_invite_create(request):
    """Invites a youth's parent or guardian at {email} or {phone}, or sends an invite to that address again.
    Once the youth has a parent or guardian, only their family can.
    Email invites are sent by the server. Phone invites come back as a message for the app to text."""
    youth, problem = invitable_youth(request, request.data.get('youthId'))
    if problem:
        return problem
    email, phone = (value if isinstance(value := request.data.get(field), str) else None for field in ('email', 'phone'))
    try:
        email = normalize_email(email)
        phone = None if email else normalize_phone(phone)
    except ValidationError as e:
        return error(e.messages[0])
    if not email and not phone:
        return error("Enter the parent's email or phone number.")
    relationship = request.data.get('relationship') or ''
    if relationship not in ('', *Link.Relationship.values):
        return error("Choose how they're related to the player.")
    kid = youth.first_name or 'this player'
    address = {'email': email} if email else {'phone': phone}
    already_invited = ParentInvite.objects.filter(youth=youth, **address).exists()
    if not already_invited:
        if youth.claimed:
            return error(f'{kid} runs their own account, so they can ask a parent or guardian to link from it.',
                         status.HTTP_403_FORBIDDEN)
        if address in ({'email': request.user.email}, {'phone': request.user.phone}):
            return error('That is your own email or phone number.')
        if address in ({'email': youth.email}, {'phone': youth.phone}):
            return error(f"That is {kid}'s own email or phone number.")
        parent = invites.account_for(**address)
        if parent and Link.objects.filter(manager=parent, member=youth, deleted=False).exists():
            return error(f"{parent.full_name or 'They'} already follows {kid} as family.")
        if ParentInvite.objects.filter(youth=youth).count() >= invites.MOST_PER_YOUTH:
            return error(f'{kid} has {invites.MOST_PER_YOUTH} invites out. Cancel one before inviting someone else.')
    if email:
        if not invites.email_invite(request, youth, request.user, email, relationship):
            return error('An invite was sent less than a minute ago.', status.HTTP_429_TOO_MANY_REQUESTS)
        return Response({'detail': f'Invite sent to {email}.'}, status=status.HTTP_201_CREATED)
    token, expires_at, relationship = invites.create_invite(youth, request.user, phone=phone, relationship=relationship)
    url = invites.invite_url(request, token)
    _, message = invites.invite_message(youth, request.user, url, invites.has_account(phone=phone), relationship)
    return Response(
        {'phone': phone, 'message': message, 'url': url, 'expiresAt': round(expires_at.timestamp() * 1000)},
        status=status.HTTP_201_CREATED,
    )


@api_view(['POST'])
def parent_invite_cancel(request, invite_id):
    """Cancels an invite to a youth's parent or guardian, so its link stops working."""
    invite = ParentInvite.objects.filter(pk=invite_id).first()
    if invite is None:
        return error('That invite was already accepted or cancelled.', status.HTTP_404_NOT_FOUND)
    _, problem = invitable_youth(request, invite.youth_id)
    if problem:
        return problem
    invites.cancel(invite)
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(['POST'])
@permission_classes([AllowAny])
def parent_invite_info(request):
    """What the app shows before the parent accepts, and whether to offer sign up or log in."""
    invite = invites.find_invite(request.data.get('token'))
    if invite is None:
        return error('This invite is wrong, expired, or no longer valid. Ask for a new one.')
    return Response({
        'youth': invite.youth.to_json(full=False),
        'invitedBy': invite.invited_by.to_json(full=False),
        'email': invite.email,
        'phone': invite.phone,
        'hasAccount': invites.has_account(email=invite.email, phone=invite.phone),
    })


@api_view(['POST'])
def parent_invite_accept(request):
    """Links the logged-in user to the invite's youth as a parent."""
    user = request.user
    with transaction.atomic():
        invite = invites.find_invite(request.data.get('token'))
        if invite is None:
            return error('This invite is wrong, expired, or no longer valid. Ask for a new one.')
        if user.type == User.Type.YOUTH or user.pk in (invite.youth_id, invite.invited_by_id):
            return error("This invite is for the youth's parent.", status.HTTP_403_FORBIDDEN)
        invites.accept(invite, user)
    return Response({'youth': invite.youth.to_json(full=False)})


@api_view(['POST'])
def parent_invite_answer(request, invite_id):
    """POST {answer: "accept" or "decline"}: a parent answers an invite from their Notifications page. Accepting
    links them to the youth as a parent, like opening the invite link."""
    answer = request.data.get('answer')
    if answer not in ('accept', 'decline'):
        return error('answer must be accept or decline.')
    with transaction.atomic():
        note = (
            Notification.objects.select_for_update(of=('self',))
            .filter(user=request.user, kind=Notification.Kind.PARENT_INVITE, parent_invite_id=invite_id)
            .select_related('parent_invite__youth', 'parent_invite__invited_by')
            .first()
        )
        if note is None or note.answer or not invites.still_good(note.parent_invite):
            return error('This invite is expired or no longer valid. Ask for a new one.', status.HTTP_404_NOT_FOUND)
        invite = note.parent_invite
        if answer == 'accept':
            invites.accept(invite, request.user)
        else:
            Notification.objects.filter(pk=note.pk).update(answer=Notification.Answer.DECLINED, read=True)
            invite.delete()
    return Response({'youth': invite.youth.to_json(full=False)})


def parent_invite_page(request, token):
    """The page the parent opens from the email or text. Like login links, it only hands the token to
    the app, since message apps open links themselves to show previews."""
    query = urlencode({'token': token})
    web_url = f'{settings.WEB_APP_URL}/invite?{query}' if settings.WEB_APP_URL else None
    return render(
        request,
        'accounts/parent_invite.html',
        {'app_url': f'{settings.APP_INVITE_URL}?{query}', 'web_url': web_url, 'logo': email_layout.logo_url()},
    )


@api_view(['GET', 'PUT', 'DELETE'])
def photo(request):
    """GET {photo}: your profile picture's address (see photos.py), or null. PUT multipart {photo} sets it from an
    uploaded photo; a youth's own new picture waits for a parent to approve it instead, and the answer has
    {waiting: true}. DELETE removes it. ?userId= does the same for a youth player you're a parent or guardian of. While youth profile pictures are off (YOUTH_PROFILE_PHOTOS), a
    youth's is always null and can't be changed."""
    user = request.user
    user_id = request.query_params.get('userId')
    if user_id is not None:
        user = User.objects.filter(
            pk=int(user_id) if user_id.isdigit() else 0,
            type=User.Type.YOUTH,
            manager_links__manager=request.user,
            manager_links__deleted=False,
        ).first()
        if user is None:
            return error('No such player.', status.HTTP_404_NOT_FOUND)
    if not user.can_have_profile_photo:
        if request.method != 'GET':
            return error("Youth players don't have profile pictures.", status.HTTP_403_FORBIDDEN)
        return Response({'photo': None})
    if request.method == 'PUT':
        try:
            fields = read_photo(request.FILES.get('photo'), PROFILE_PHOTO_SIDE)
            if user == request.user and user.type == User.Type.YOUTH:
                ask_for_photo(user, fields)
                return Response({'photo': photo_url(ProfilePhoto.objects.filter(user=user).first()), 'waiting': True})
        except ValueError as e:
            return error(str(e))
        replace_photo(ProfilePhoto, **fields, user=user)
    elif request.method == 'DELETE':
        ProfilePhoto.objects.filter(user=user).delete()
    return Response({'photo': photo_url(ProfilePhoto.objects.filter(user=user).first())})
