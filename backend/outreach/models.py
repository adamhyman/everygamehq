from django.conf import settings
from django.db import models


class CoachMessage(models.Model):
    """A message from a coach, or from an organization, to the families of the players they've coached in the last
    year (accounts/coaching.py): news, or an invite to one of their events. Each family gets it with their names filled
    in (fill.py), saved as a MessageCopy: by email, or as a message in their conversation with the coach in Messages.
    Until it's sent, it's a draft."""

    class Via(models.TextChoices):
        EMAIL = 'email', 'Email'
        MESSAGE = 'message', 'Message in EveryGameHQ'

    # Who wrote it.
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    # Sent as the organization, by one of its admins, to the organization's players.
    organization = models.ForeignKey('organizations.Organization', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    # An invite to this event, whose page has its sign-up.
    event = models.ForeignKey('scheduling.CoachEvent', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    # How it's sent: by email, or into each person's conversation with the coach in Messages.
    via = models.CharField(max_length=10, choices=Via.choices, default=Via.EMAIL)
    # Empty for an event invite, which is about its event, and for a message in Messages, which has none.
    subject = models.CharField(max_length=120, blank=True)
    # Optional for an event invite. It can have fill-ins, like {first name} (fill.py).
    text = models.TextField(blank=True)
    # What adult players get instead, since there's no parent to write to. Empty sends them text.
    adult_text = models.TextField(blank=True)
    # Which of the players they've coached it's for (audience.py): {minAge, maxAge, noAge, eventIds, players}.
    filters = models.JSONField(default=dict, blank=True)
    # How many people got it.
    sent_to = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    # None for a draft.
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-sent_at', '-created_at', '-id']

    def __str__(self):
        return f'{self.from_name()}: {self.subject or self.event}'

    def from_name(self):
        return self.organization.name if self.organization_id else self.sender.full_name or 'A coach'

    def from_json(self):
        """Who it's from: the organization, or the coach. Blocking takes either. replyTo is who wrote it, to answer
        in Messages."""
        from accounts.models import public_json

        org = self.organization
        return {
            'name': self.from_name(),
            'coach': None if org else public_json(self.sender),
            'organization': {'id': org.id, 'slug': org.slug, 'name': org.name} if org else None,
            'replyTo': public_json(self.sender) if self.sender.is_active else None,
        }

    def stopped_by(self, user):
        """Whether this person stopped ones sent this way, as a message or by email, from whoever sent it."""
        sender = {'organization': self.organization_id} if self.organization_id else {'coach': self.sender_id}
        way = 'messages' if self.via == self.Via.MESSAGE else 'emails'
        return BlockedSender.objects.stopped().filter(user=user, **sender, **{way: True}).exists()

    def text_for(self, user):
        """What this person got: their copy, with their names filled in."""
        copy = self.copies.filter(user=user).first()
        return copy.text if copy else self.text

    def to_json(self, user=None):
        """As user got it, or without user, as its sender wrote it, with what only they see."""
        found = {
            'id': self.id,
            'via': self.via,
            'subject': self.subject,
            'text': self.text_for(user) if user else self.text,
            'from': self.from_json(),
            'event': self.event.notice_json() if self.event_id else None,
            'sentTo': self.sent_to,
            'createdAt': round(self.created_at.timestamp() * 1000),
            'sentAt': round(self.sent_at.timestamp() * 1000) if self.sent_at else None,
        }
        if user is None:
            found |= {'adultText': self.adult_text, 'filters': self.filters, 'eventId': self.event_id}
        return found


class MessageCopy(models.Model):
    """What one person got of a message: its text with their name and their children's filled in."""

    message = models.ForeignKey(CoachMessage, on_delete=models.CASCADE, related_name='copies')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    text = models.TextField(blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['message', 'user'], name='one_copy_each')]

    def __str__(self):
        return f'{self.message} to {self.user}'


class BlockedSenderQuerySet(models.QuerySet):
    def stopped(self):
        """The ones still stopped, not started again."""
        return self.filter(restarted_at__isnull=True)


class BlockedSender(models.Model):
    """Someone who stopped getting messages and event invites from a coach or an organization, sent as messages in
    EveryGameHQ, by email, or both. Starting them again, or changing which are stopped, keeps the row, so there's a
    record of when they were stopped and started, and how; stopping them again adds one."""

    class How(models.TextChoices):
        LINK = 'link', 'The stop link in an email'
        ONE_CLICK = 'one_click', "Their email app's Unsubscribe button"
        SETTINGS = 'settings', 'Notifications or notification settings'

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='blocked_senders')
    coach = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    organization = models.ForeignKey('organizations.Organization', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    # Which are stopped: the ones sent as messages in EveryGameHQ, by email, or both.
    messages = models.BooleanField(default=True)
    emails = models.BooleanField(default=True)
    # How they stopped them. Blank for ones stopped before this was kept.
    how = models.CharField(max_length=20, choices=How.choices, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # When they started getting them again, or changed which are stopped, from their notification settings.
    restarted_at = models.DateTimeField(null=True, blank=True)

    objects = BlockedSenderQuerySet.as_manager()

    class Meta:
        ordering = ['-created_at', '-id']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(coach__isnull=True) ^ models.Q(organization__isnull=True), name='blocks_a_coach_or_an_organization'
            ),
            models.UniqueConstraint(
                fields=['user', 'coach'], condition=models.Q(restarted_at__isnull=True), name='block_a_coach_once'
            ),
            models.UniqueConstraint(
                fields=['user', 'organization'], condition=models.Q(restarted_at__isnull=True),
                name='block_an_organization_once',
            ),
        ]

    def __str__(self):
        return f'{self.user} blocks {self.coach or self.organization}'

    def to_json(self):
        from accounts.models import public_json

        org = self.organization
        return {
            'id': self.id,
            'name': org.name if org else self.coach.full_name or 'A coach',
            'coach': public_json(self.coach) if self.coach_id else None,
            'organization': {'id': org.id, 'slug': org.slug, 'name': org.name} if org else None,
            'messages': self.messages,
            'emails': self.emails,
        }
