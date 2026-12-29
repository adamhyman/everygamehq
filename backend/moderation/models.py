"""What EveryGameHQ staff do about reports, kept as a record of who did what and when."""

from django.conf import settings
from django.db import models


class StaffAction(models.Model):
    class Action(models.TextChoices):
        SHOW_MEDIA = 'show_media', 'Showed a photo or video again'
        KEEP_MEDIA = 'keep_media', 'Kept a photo or video removed'
        TURN_OFF = 'turn_off', 'Turned off an account'

    # Kept when the staff member's account is deleted, without them.
    staff = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    action = models.CharField(max_length=20, choices=Action.choices)
    media = models.ForeignKey('gallery.Media', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    # Whose account it was about, like whoever uploaded the photo.
    person = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f'{self.staff}: {self.get_action_display()}'
