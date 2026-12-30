"""What EveryGameHQ staff do about reports, kept as a record of who did what and when."""

from django.conf import settings
from django.db import models


class StaffAction(models.Model):
    class Action(models.TextChoices):
        SHOW_MEDIA = 'show_media', 'Showed a photo or video again'
        KEEP_MEDIA = 'keep_media', 'Kept a photo or video removed'
        REMOVE_MESSAGE = 'remove_message', 'Removed a message'
        KEEP_MESSAGE = 'keep_message', 'Left a message up'
        VIEW_CONVERSATION = 'view_conversation', 'Read the conversation around a message'
        BAN = 'ban', 'Stopped someone sending messages'
        LIFT_BAN = 'lift_ban', 'Let someone send messages again'
        KEEP_PERSON = 'keep_person', 'Took no action on a reported person'
        TURN_OFF = 'turn_off', 'Turned off an account'
        VIEW_ACCOUNT = 'view_account', 'Looked at an account'

    # Kept when the staff member's account is deleted, without them.
    staff = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    action = models.CharField(max_length=20, choices=Action.choices)
    media = models.ForeignKey('gallery.Media', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    message = models.ForeignKey('messaging.Message', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    # Whose account it was about, like whoever uploaded the photo.
    person = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f'{self.staff}: {self.get_action_display()}'


class MessagingBanQuerySet(models.QuerySet):
    def current(self):
        return self.filter(lifted_at__isnull=True)


class MessagingBan(models.Model):
    """Someone EveryGameHQ staff stopped from sending messages: they can still read their conversations and use
    everything else, but can't post, start conversations, or answer polls, and nobody finds them to message. It lasts
    until staff lift it, and lifting keeps the row."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='messaging_bans')
    staff = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    lifted_at = models.DateTimeField(null=True, blank=True)
    lifted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    objects = MessagingBanQuerySet.as_manager()

    class Meta:
        ordering = ['-created_at', '-id']
        constraints = [
            models.UniqueConstraint(fields=['user'], condition=models.Q(lifted_at__isnull=True), name='one_current_ban'),
        ]

    def __str__(self):
        return f'{self.user} stopped from messaging'
