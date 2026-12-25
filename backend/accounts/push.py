"""Notifications pushed to people's phones, through Expo's push service, which passes them on to Apple and Google.
Each phone with the app is a PushDevice. Phones that have removed the app, or turned notifications off for it, are
forgotten when Expo says so. In tests, pushes are kept in `outbox` instead of being sent."""

import json
import logging
import urllib.error
import urllib.request

from django.conf import settings

from .models import PushDevice

logger = logging.getLogger(__name__)

EXPO_PUSH_URL = 'https://exp.host/--/api/v2/push/send'

# What tests check instead of sending.
outbox = []


def valid_token(token):
    return isinstance(token, str) and token.startswith(('ExponentPushToken[', 'ExpoPushToken[')) and token.endswith(']') and len(token) <= 255


def send_push(user, body, path=None, quiet=False):
    """Pushes body to each of this person's phones. path: the page it opens when tapped, like /team/5. quiet: it
    arrives without a sound, as during their silent hours. Failures are logged."""
    tokens = list(PushDevice.objects.filter(user=user).values_list('token', flat=True))
    if not tokens:
        return
    messages = [
        {
            'to': token, 'body': body, 'data': {'path': path} if path else {}, 'sound': None if quiet else 'default',
            # Android phones' channels, which the app makes: "quiet" ones come without a sound.
            'channelId': 'quiet' if quiet else 'default',
        }
        for token in tokens
    ]
    if settings.TESTING:
        outbox.extend(messages)
        return
    try:
        tickets = post(messages)
    except OSError:
        logger.exception('Push to %s failed', user)
        return
    gone = [
        token for token, ticket in zip(tokens, tickets)
        if ticket.get('status') == 'error' and (ticket.get('details') or {}).get('error') == 'DeviceNotRegistered'
    ]
    if gone:
        PushDevice.objects.filter(token__in=gone).delete()


def post(messages):
    """Sends messages to Expo, and returns a ticket for each, in order. Raises OSError."""
    headers = {'Content-Type': 'application/json', 'Accept': 'application/json'}
    if settings.EXPO_ACCESS_TOKEN:
        headers['Authorization'] = f'Bearer {settings.EXPO_ACCESS_TOKEN}'
    request = urllib.request.Request(EXPO_PUSH_URL, data=json.dumps(messages).encode(), headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.load(response).get('data', [])
    except urllib.error.HTTPError as e:
        raise OSError(f'Expo refused the push: {e.read().decode(errors="replace")}') from e
