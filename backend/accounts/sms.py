"""Text messages, through Twilio when TWILIO_ACCOUNT_SID, TWILIO_FROM, and either TWILIO_AUTH_TOKEN or
TWILIO_API_KEY and TWILIO_API_SECRET are set.
While developing without them, texts are printed in the runserver terminal instead.
Each text is saved in the SentText table, like emails in SentEmail."""

import base64
import json
import sys
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings

from .mail import hide_secret


class Unavailable(Exception):
    """Texting isn't set up on this server."""


def available():
    return bool(settings.TWILIO_ACCOUNT_SID) or settings.DEBUG


def send_text(to, body, text_type='other', triggered_by=None, secret=None):
    """Sends a text to a phone number like +15551234567. Raises Unavailable, or OSError if Twilio fails.
    text_type is a SentText.Type and triggered_by the user whose action sent it, or None; both are saved with the
    text. secret is a part of the body, like a login code, that the saved copy hides outside of development."""
    if not settings.TWILIO_ACCOUNT_SID:
        if not settings.DEBUG:
            raise Unavailable
        sys.stdout.write(f'Text to {to}:\n{body}\n{"-" * 79}\n')
        record(to, body, text_type, triggered_by, secret, 'printed')
        return
    try:
        send_through_twilio(to, body)
    except OSError as e:
        record(to, body, text_type, triggered_by, secret, 'failed', str(e))
        raise
    record(to, body, text_type, triggered_by, secret, 'sent')


def record(to, body, text_type, triggered_by, secret, status, error=''):
    from .models import SentText

    SentText.objects.create(
        to=to, body=hide_secret(body, secret), text_type=text_type, triggered_by=triggered_by, status=status, error=error,
    )


def send_through_twilio(to, body):
    sid = settings.TWILIO_ACCOUNT_SID
    if settings.TWILIO_API_KEY:
        login = f'{settings.TWILIO_API_KEY}:{settings.TWILIO_API_SECRET}'
    else:
        login = f'{sid}:{settings.TWILIO_AUTH_TOKEN}'
    request = urllib.request.Request(
        f'https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json',
        data=urllib.parse.urlencode({'To': to, 'From': settings.TWILIO_FROM, 'Body': body}).encode(),
        headers={'Authorization': 'Basic ' + base64.b64encode(login.encode()).decode()},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            json.load(response)
    except urllib.error.HTTPError as e:
        raise OSError(f'Twilio refused the text: {e.read().decode(errors="replace")}') from e
