"""Six-digit codes, sent by email or text, for logging in or verifying an email address."""

import secrets
from datetime import timedelta

from django.contrib.auth.hashers import check_password, make_password
from django.utils import timezone

from . import sms
from .mail import send
from .models import SentEmail, SentText, VerificationCode

LIFETIME = timedelta(minutes=15)
RESEND_WAIT = timedelta(seconds=60)
MAX_ATTEMPTS = 5

EMAIL_TYPES = {
    VerificationCode.Purpose.VERIFY_EMAIL: SentEmail.Type.VERIFY_EMAIL,
    VerificationCode.Purpose.LOGIN: SentEmail.Type.LOGIN_CODE,
}

MESSAGES = {
    VerificationCode.Purpose.VERIFY_EMAIL: ('Verify your email', 'Your EveryGameHQ verification code is {code}.'),
    VerificationCode.Purpose.LOGIN: (
        'Your EveryGameHQ login code',
        'Your EveryGameHQ login code is {code}. It expires in 15 minutes.',
    ),
}


def send_code(user, purpose, via='email', triggered_by=None):
    """Send a new code to the user's email or phone (via), replacing any earlier one. triggered_by is who asked
    for it, or None when nobody's logged in. Returns False without sending if a code went out less than a
    minute ago. Raises sms.Unavailable for a text when texting isn't set up."""
    now = timezone.now()
    codes = VerificationCode.objects.filter(user=user, purpose=purpose)
    if codes.filter(created_at__gt=now - RESEND_WAIT).exists():
        return False
    codes.delete()
    code = f'{secrets.randbelow(10**6):06d}'
    subject, body = MESSAGES[purpose]
    if via == 'phone':
        sms.send_text(user.phone, body.format(code=code), SentText.Type.LOGIN_CODE, triggered_by, secret=code)
    VerificationCode.objects.create(
        user=user,
        purpose=purpose,
        email=user.email if via == 'email' else '',
        phone=user.phone if via == 'phone' else '',
        code_hash=make_password(code),
        expires_at=now + LIFETIME,
    )
    if via == 'email':
        send(subject, body.format(code=code), user.email, EMAIL_TYPES[purpose], triggered_by, secret=code)
    return True


def use_code(user, purpose, code):
    """'email' or 'phone', for where the right code went, or None if it's wrong. A right code works once; a code
    stops working after too many wrong tries, or if the user's email or phone has changed since it was sent."""
    entry = VerificationCode.objects.filter(user=user, purpose=purpose, expires_at__gt=timezone.now()).first()
    if entry is None or entry.attempts >= MAX_ATTEMPTS:
        return None
    via = 'email' if entry.email else 'phone'
    if (entry.email or entry.phone) != (user.email if via == 'email' else user.phone):
        return None
    if not check_password(str(code or '').strip(), entry.code_hash):
        entry.attempts += 1
        entry.save(update_fields=['attempts'])
        return None
    entry.delete()
    return via
