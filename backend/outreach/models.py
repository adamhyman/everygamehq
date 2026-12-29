from django.conf import settings
from django.db import models


class CoachMessage(models.Model):
    """A message from a coach, or from an organization, to the families of the players they've coached in the last
    year (accounts/coaching.py): news, or an invite to one of their events. Each family gets it as a notification."""

    # Who wrote it.
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    # Sent as the organization, by one of its admins, to the organization's players.
    organization = models.ForeignKey('organizations.Organization', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    # An invite to this event, whose page has its sign-up.
    event = models.ForeignKey('scheduling.CoachEvent', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    # Empty for an event invite, which is about its event.
    subject = models.CharField(max_length=120, blank=True)
    # Optional for an event invite.
    text = models.TextField(blank=True)
    # How many people got it.
    sent_to = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f'{self.from_name()}: {self.subject or self.event}'

    def from_name(self):
        return self.organization.name if self.organization_id else self.sender.full_name or 'A coach'

    def from_json(self):
        """Who it's from: the organization, or the coach. Blocking takes either."""
        from accounts.models import public_json

        org = self.organization
        return {
            'name': self.from_name(),
            'coach': None if org else public_json(self.sender),
            'organization': {'id': org.id, 'slug': org.slug, 'name': org.name} if org else None,
        }

    def stopped_by(self, user):
        """Whether this person stopped messages from whoever sent it."""
        sender = {'organization': self.organization_id} if self.organization_id else {'coach': self.sender_id}
        return BlockedSender.objects.filter(user=user, **sender).exists()

    def to_json(self):
        return {
            'id': self.id,
            'subject': self.subject,
            'text': self.text,
            'from': self.from_json(),
            'event': self.event.notice_json() if self.event_id else None,
            'sentTo': self.sent_to,
            'createdAt': round(self.created_at.timestamp() * 1000),
        }


class BlockedSender(models.Model):
    """Someone who stopped getting messages and event invites from a coach or an organization."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='blocked_senders')
    coach = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    organization = models.ForeignKey('organizations.Organization', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(coach__isnull=True) ^ models.Q(organization__isnull=True), name='blocks_a_coach_or_an_organization'
            ),
            models.UniqueConstraint(fields=['user', 'coach'], name='block_a_coach_once'),
            models.UniqueConstraint(fields=['user', 'organization'], name='block_an_organization_once'),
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
        }
