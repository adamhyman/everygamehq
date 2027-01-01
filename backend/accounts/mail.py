"""Sending email, and email backends that also save each email in the SentEmail table. settings.MAILERS uses
the backends."""

import json
import logging
import urllib.error
import urllib.request

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.core.mail.backends.base import BaseEmailBackend
from django.core.mail.backends.console import EmailBackend as BaseConsoleBackend

from .email_layout import email_html

logger = logging.getLogger(__name__)


def send(subject, body, to, email_type, triggered_by=None, secret=None, headers=None, written=None):
    """Sends an email to one address. email_type is a SentEmail.Type; triggered_by is the user whose
    action sent it, or None for the system. Both are saved with the email, not sent with it. secret is a part of
    the body, like a login code, that the saved copy hides outside of development. headers are extra email headers,
    like List-Unsubscribe. written: paragraphs of the body someone wrote, like a coach's message, shown as they are.
    An HTML version, with the logo, goes with the text (email_layout.py). Who it's from depends on email_type
    (from_email)."""
    message = EmailMultiAlternatives(subject, body, from_email(email_type), [to], headers=headers)
    message.attach_alternative(email_html(subject, body, secret, written), 'text/html')
    message.email_type = email_type
    message.triggered_by = triggered_by
    message.secret = secret
    message.send()
    if settings.EMAIL_COPY_TO:
        send_copy(subject, body, to, email_type, triggered_by, secret, written)


def send_copy(subject, body, to, email_type, triggered_by, secret, written):
    """Sends EveryGameHQ its own copy of an email, saying who it went to. Login codes are hidden in it, so nobody
    who reads the copies can log in as someone, and it has no unsubscribe headers, so Gmail's Unsubscribe button on
    the copy can't stop a sender for the person it was for. A copy that fails doesn't stop the email itself."""
    hidden = secret and body.replace(secret, '******')
    copy = EmailMultiAlternatives(f'[Copy to {to}] {subject}', hidden or body, from_email(email_type),
                                  [settings.EMAIL_COPY_TO])
    copy.attach_alternative(email_html(subject, hidden or body, None, written), 'text/html')
    copy.email_type = email_type
    copy.triggered_by = triggered_by
    try:
        copy.send()
    except Exception:
        logger.exception('Could not send the copy of an email to %s', settings.EMAIL_COPY_TO)


def from_email(email_type):
    """The sender for this kind of email. Each kind has its own subdomain, so spam reports about one don't hurt
    the others: above all, so login codes keep arriving."""
    from .models import SentEmail

    if email_type == SentEmail.Type.COACH_MESSAGE:
        return settings.OUTREACH_FROM_EMAIL
    if email_type in (SentEmail.Type.NOTIFICATION, SentEmail.Type.EVENT_NEWS):
        return settings.NOTIFICATIONS_FROM_EMAIL
    return settings.DEFAULT_FROM_EMAIL


def hide_secret(text, secret):
    """The text as it's saved: with the secret, like a login code, replaced by ****** unless we're developing,
    so nobody who can read the saved emails and texts can log in as someone."""
    if not secret or settings.DEBUG:
        return text
    return text.replace(secret, '******')


class RecordingMixin:
    # What a message that went out without an error counts as.
    delivered_status = 'sent'

    def send_messages(self, email_messages):
        try:
            count = super().send_messages(email_messages)
        except Exception as e:
            self.record(email_messages, 'failed', repr(e))
            raise
        # With fail_silently, SMTP reports failures only by sending fewer than it was given.
        sent = len(email_messages or []) if count is None else count
        self.record(email_messages, self.delivered_status if sent else 'failed', '' if sent else 'Not sent.')
        return count

    def record(self, email_messages, status, error):
        from .models import SentEmail

        SentEmail.objects.bulk_create([
            SentEmail(
                to=', '.join([*m.to, *m.cc, *m.bcc]),
                from_email=m.from_email or '',
                subject=m.subject,
                body=hide_secret(m.body, getattr(m, 'secret', None)),
                html=hide_secret(
                    next((content for content, mimetype in getattr(m, 'alternatives', []) if mimetype == 'text/html'), ''),
                    getattr(m, 'secret', None),
                ),
                status=status,
                error=error,
                email_type=getattr(m, 'email_type', SentEmail.Type.OTHER),
                triggered_by=getattr(m, 'triggered_by', None),
            )
            for m in email_messages or []
        ])


class BaseResendBackend(BaseEmailBackend):
    """Sends through Resend's HTTPS API (https://resend.com/docs/api-reference/emails/send-email). Render's free
    plan blocks outgoing SMTP ports, so SMTP to Resend times out there."""

    def __init__(self, api_key=None, timeout=10, fail_silently=False, **kwargs):
        super().__init__(**kwargs)
        self.fail_silently = fail_silently
        self.api_key = api_key
        self.timeout = timeout

    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages or []:
            try:
                self.send_one(message)
            except OSError:
                if not self.fail_silently:
                    raise
            else:
                sent += 1
        return sent

    def send_one(self, message):
        payload = {
            'from': message.from_email or settings.DEFAULT_FROM_EMAIL,
            'to': message.to,
            'subject': message.subject,
            'html' if message.content_subtype == 'html' else 'text': message.body,
        }
        for content, mimetype in getattr(message, 'alternatives', []):
            if mimetype == 'text/html':
                payload['html'] = content
        for key, value in [('cc', message.cc), ('bcc', message.bcc), ('reply_to', message.reply_to),
                           ('headers', message.extra_headers)]:
            if value:
                payload[key] = value
        request = urllib.request.Request(
            'https://api.resend.com/emails',
            data=json.dumps(payload).encode(),
            headers={
                'Authorization': f'Bearer {self.api_key}',
                'Content-Type': 'application/json',
                # Resend's firewall refuses Python's default User-Agent.
                'User-Agent': 'everygamehq',
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                json.load(response)
        except urllib.error.HTTPError as e:
            raise OSError(f'Resend refused the email: {e.read().decode(errors="replace")}') from e


class ResendBackend(RecordingMixin, BaseResendBackend):
    pass


class ConsoleBackend(RecordingMixin, BaseConsoleBackend):
    delivered_status = 'printed'
