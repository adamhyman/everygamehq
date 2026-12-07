"""Profile fields that people set on themselves, or on the youth they manage."""

from datetime import date

from django.core.exceptions import ValidationError
from django.utils import timezone

from tracker.sports import SPORTS

from .models import User, normalize_email, normalize_phone, normalize_username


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


# A youth this old may switch to a Player, Coach, or Parent account.
ADULT_ACCOUNT_AGE = 14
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


def apply_profile(user, data, editor):
    """Sets the user's name, email and phone from data in the API's field names. Doesn't save. Raises ValidationError.
    People can change their own phone number but not remove it.
    A youth's date of birth is also set this way (birthDate) by their coach or parent, and is required for a new youth.
    The username and sports are only changed when they're sent, since only some screens show them."""
    if 'sports' in data:
        user.sports = parse_sports(data['sports'])
    if 'username' in data:
        username = normalize_username(_text(data, 'username', 100))
        if username and User.objects.filter(username=username).exclude(pk=user.pk).exists():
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
    if user.pk is not None and editor.pk == user.pk:
        # Only the youth's coach or parent sets this; a youth's own edits leave it alone.
        return
    if user.pk is None or 'birthDate' in data:
        user.birth_date = parse_birth_date(data.get('birthDate'))
