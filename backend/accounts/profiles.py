"""Profile fields that people set on themselves, or on the youth they manage."""

import re
from datetime import date

from django.core.exceptions import ValidationError
from django.utils import timezone

from tracker.sports import SPORTS

from .models import Link, User, link_name_taken, normalize_email, normalize_phone, normalize_username


def parse_id(value):
    """The id as a number, or None if it isn't one. Ids are whole numbers the server assigns."""
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    return value


def _text(data, field, max_length=150):
    value = data.get(field)
    if value is None:
        return ''
    if not isinstance(value, str):
        raise ValidationError(f'{field} must be text.')
    return value.strip()[:max_length]


# A youth this old may switch to a Player, Coach, or Parent account, and a player this old may remove their parents
# and guardians.
ADULT_ACCOUNT_AGE = 18
# Anyone younger can't sign up themselves: a parent or guardian signs up first and adds them.
OWN_ACCOUNT_AGE = 15


def parse_birth_date(value):
    """A date of birth from 'YYYY-MM-DD'. Raises ValidationError."""
    if not value:
        raise ValidationError('Enter a date of birth.')
    try:
        born = date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        born = None
    if born is None:
        raise ValidationError('Enter the date of birth as YYYY-MM-DD.')
    today = timezone.localdate()
    if born > today or born.year < today.year - 100:
        raise ValidationError('Enter a real date of birth.')
    return born


def parse_sports(value):
    """Sport keys from a list, in the order tracker/sports.py lists them. Raises ValidationError."""
    if not isinstance(value, list) or any(sport not in SPORTS for sport in value):
        raise ValidationError('Choose sports from the list.')
    return [sport for sport in SPORTS if sport in value]


# What a calendar's colors are for: days someone isn't available, days a coach is, events people sign up for, team
# events, and on a coach's calendar, events they or their children signed up for. Only coaches have the second and last.
CALENDAR_COLORS = ('notAvailable', 'available', 'event', 'teamEvent', 'signedUp')
COACH_CALENDAR_COLORS = ('available', 'signedUp')
HEX_COLOR = re.compile(r'#[0-9a-f]{6}')


def parse_calendar_colors(value, user):
    """Calendar colors for light and dark mode, like {"light": {"event": "#1971c2"}}, kept lowercase. Colors only a
    coach's calendar has are left out for everyone else. Raises ValidationError."""
    if not isinstance(value, dict) or set(value) - {'light', 'dark'}:
        raise ValidationError('Choose colors for light and dark mode.')
    colors = {}
    for mode, picked in value.items():
        if not isinstance(picked, dict) or set(picked) - set(CALENDAR_COLORS):
            raise ValidationError('Choose colors for things on the calendar.')
        kept = {}
        for key, color in picked.items():
            if not isinstance(color, str) or not HEX_COLOR.fullmatch(color.lower()):
                raise ValidationError('Choose a color like #1971c2.')
            if user.is_coach or key not in COACH_CALENDAR_COLORS:
                kept[key] = color.lower()
        if kept:
            colors[mode] = kept
    return colors


def apply_profile(user, data, editor):
    """Sets the user's name, email and phone from data in the API's field names. Doesn't save. Raises ValidationError.
    People can change their own phone number but not remove it.
    A youth's date of birth is also set this way (birthDate) by their coach or parent, and is required for a new youth.
    A youth can't change their own name, username, email, phone, sports, or date of birth.
    Whether a youth signs up for events and RSVPs themselves (canRsvp) is changed only by their parents.
    The username and sports are only changed when they're sent, since only some screens show them."""
    # A youth's profile is set by their parent or coach, so a youth's own edits can't change it.
    own_youth = user.type == User.Type.YOUTH and user.pk is not None and editor.pk == user.pk
    if own_youth:
        if (_text(data, 'firstName'), _text(data, 'lastName')) != (user.first_name, user.last_name):
            raise ValidationError('Ask a parent to change your name.')
        if 'username' in data and normalize_username(_text(data, 'username', 100)) != user.username:
            raise ValidationError('Ask a parent to change your username.')
        if 'email' in data and normalize_email(_text(data, 'email', 254)) != user.email:
            raise ValidationError('Ask a parent to change your email.')
        if 'phone' in data and normalize_phone(_text(data, 'phone', 30)) != user.phone:
            raise ValidationError('Ask a parent to change your phone number.')
        if 'sports' in data and parse_sports(data['sports']) != user.sports:
            raise ValidationError('Ask a parent to change your sports.')
        if 'canRsvp' in data and data['canRsvp'] != user.can_rsvp:
            raise ValidationError('Ask a parent to let you sign up and RSVP yourself.')
        return
    if 'sports' in data:
        user.sports = parse_sports(data['sports'])
    if 'username' in data:
        username = normalize_username(_text(data, 'username', 100))
        if link_name_taken(username, exclude=user):
            raise ValidationError('That username is taken.')
        user.username = username
    user.first_name = _text(data, 'firstName')
    user.last_name = _text(data, 'lastName')
    email = normalize_email(_text(data, 'email', 254))
    phone = normalize_phone(_text(data, 'phone', 30))
    if email != user.email:
        user.email, user.email_verified = email, False
    if user.phone and not phone and editor.pk == user.pk:
        raise ValidationError("Keep a phone number on your account. You can change it, but not remove it.")
    if phone != user.phone:
        user.phone, user.phone_verified = phone, False

    if user.type != User.Type.YOUTH:
        return
    if user.pk is None or 'birthDate' in data:
        user.birth_date = parse_birth_date(data.get('birthDate'))
    # A new youth's parents aren't linked yet, so it's set once they are.
    if user.pk is not None and 'canRsvp' in data and data['canRsvp'] != user.can_rsvp:
        if not isinstance(data['canRsvp'], bool):
            raise ValidationError('Choose whether they can sign up and RSVP themselves.')
        if not Link.objects.filter(manager=editor, member=user, role=Link.Role.PARENT, deleted=False).exists():
            raise ValidationError('Only their parents and guardians can change whether they sign up and RSVP themselves.')
        user.can_rsvp = data['canRsvp']
