"""Friends, and the photos and videos people upload and tag each other in."""

import uuid

from django.conf import settings
from django.db import models

from accounts.models import public_json
from tracker.sports import BASKETBALL


class Friendship(models.Model):
    """One account asking another to be friends, and, if they accept, the friendship itself.
    A youth's parent answers for them: requests to a youth go to their parents, and a youth's own requests
    wait for a parent's OK (from_approved) before they're sent on."""

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        ACCEPTED = 'accepted', 'Accepted'
        DENIED = 'denied', 'Denied'
        # The asker took it back before it was answered.
        CANCELED = 'canceled', 'Canceled'
        # Either side unfriended after accepting.
        ENDED = 'ended', 'Ended'

    from_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    to_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    # False while a youth's request waits for their parent's OK.
    from_approved = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['from_user', 'to_user'], condition=models.Q(status__in=['pending', 'accepted']),
                name='unique_open_friendship',
            ),
        ]

    def __str__(self):
        return f'{self.from_user} → {self.to_user} ({self.status})'

    def to_json(self):
        return {
            'id': self.id,
            'status': self.status,
            'fromApproved': self.from_approved,
            'from': public_json(self.from_user),
            'to': public_json(self.to_user),
            'createdAt': round(self.created_at.timestamp() * 1000),
        }


def media_path(instance, filename):
    # A random name, so files can't be guessed. The original name isn't kept.
    ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
    return f'media/{uuid.uuid4().hex}{"." + ext if ext.isalnum() and len(ext) <= 5 else ""}'


class Media(models.Model):
    """A photo or video someone uploaded. Anyone can see it, unless it's deleted or hidden after a report.
    Deleting only marks it deleted: the file stays in storage."""

    class Kind(models.TextChoices):
        PHOTO = 'photo', 'Photo'
        VIDEO = 'video', 'Video'

    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='uploads')
    kind = models.CharField(max_length=5, choices=Kind.choices)
    file = models.FileField(upload_to=media_path, max_length=200)
    content_type = models.CharField(max_length=40)
    size = models.PositiveBigIntegerField()
    caption = models.CharField(max_length=500, blank=True)
    # What it's a photo or video of, from tracker/sports.py. Only people with that sport can be tagged in it.
    sport = models.CharField(max_length=20, default=BASKETBALL)
    created_at = models.DateTimeField(auto_now_add=True)
    deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)
    # Reported as abuse: hidden from everyone until an admin reviews it.
    hidden = models.BooleanField(default=False)

    class Meta:
        verbose_name_plural = 'media'
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f'{self.get_kind_display()} {self.id} by {self.uploaded_by}'

    @property
    def showing(self):
        return not self.deleted and not self.hidden

    def to_json(self, tags=None):
        data = {
            'id': self.id,
            'kind': self.kind,
            'caption': self.caption,
            'sport': self.sport,
            'uploadedBy': public_json(self.uploaded_by),
            'createdAt': round(self.created_at.timestamp() * 1000),
            'hidden': self.hidden,
            # Relative to the API's address. None while it's hidden.
            'fileUrl': f'/api/media/{self.id}/file/' if self.showing else None,
        }
        if tags is not None:
            data['tags'] = [t.to_json(media=False) for t in tags]
        return data


class MediaTag(models.Model):
    """Someone tagged in a photo or video. It shows once they accept, or their parent does for a youth."""

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        ACCEPTED = 'accepted', 'Accepted'
        DECLINED = 'declined', 'Declined'

    class Role(models.TextChoices):
        PLAYER = 'player', 'Player'
        COACH = 'coach', 'Coach'

    media = models.ForeignKey(Media, on_delete=models.CASCADE, related_name='tags')
    person = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='media_tags')
    tagged_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    # Which of their pages it shows on once accepted: /player/<username> or /coach/<username>. Only blank on tags of
    # parents from before only players and coaches could be tagged.
    role = models.CharField(max_length=10, choices=Role.choices, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    # The person, or for a youth, the parent who answered.
    answered_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['media', 'person'], name='unique_media_tag')]

    def __str__(self):
        return f'{self.person} in {self.media} ({self.status})'

    def to_json(self, media=True):
        data = {
            'id': self.id,
            'status': self.status,
            'role': self.role or None,
            'person': public_json(self.person),
            'taggedBy': public_json(self.tagged_by),
        }
        if media:
            data['media'] = self.media.to_json()
        return data


class AbuseReport(models.Model):
    """Someone reporting a photo or video as abuse. It's hidden right away; an admin reviews it in the Django
    admin and either keeps it hidden or shows it again."""

    media = models.ForeignKey(Media, on_delete=models.CASCADE, related_name='reports')
    reported_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed = models.BooleanField(default=False)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['reviewed', '-created_at']

    def __str__(self):
        return f'Report on {self.media} by {self.reported_by}'
