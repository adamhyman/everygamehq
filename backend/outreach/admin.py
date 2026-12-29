from django.contrib import admin

from .models import BlockedSender, CoachMessage


@admin.register(CoachMessage)
class CoachMessageAdmin(admin.ModelAdmin):
    list_display = ['created_at', 'sender', 'organization', 'subject', 'event', 'sent_to']


@admin.register(BlockedSender)
class BlockedSenderAdmin(admin.ModelAdmin):
    list_display = ['user', 'coach', 'organization', 'created_at']
