"""Why someone reports a photo, a video, a message, or a person: one of these, and maybe more in their own words."""

from django.db import models

MAX_DETAILS = 2000


class Reason(models.TextChoices):
    BULLYING = 'bullying', 'Bullying or harassment'
    NOT_FOR_KIDS = 'not_for_kids', 'Not appropriate for kids'
    SPAM = 'spam', 'Spam or a scam'
    SAFETY = 'safety', "Threatens someone's safety"
    OTHER = 'other', 'Something else'


def parse_reason(data):
    """(reason, details) from {reason, details}. Raises ValueError."""
    reason = data.get('reason')
    if reason not in Reason.values:
        raise ValueError("Choose why you're reporting it.")
    details = data.get('details') or ''
    if not isinstance(details, str):
        raise ValueError('Write the details as text.')
    return reason, details.strip()[:MAX_DETAILS]
