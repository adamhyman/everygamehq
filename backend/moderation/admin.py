from django.contrib import admin

from .models import MessagingBan, StaffAction


@admin.register(StaffAction)
class StaffActionAdmin(admin.ModelAdmin):
    list_display = ['created_at', 'staff', 'action', 'media', 'message', 'person']
    list_filter = ['action']
    raw_id_fields = ['staff', 'media', 'message', 'person']

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(MessagingBan)
class MessagingBanAdmin(admin.ModelAdmin):
    list_display = ['user', 'staff', 'created_at', 'lifted_at']
    raw_id_fields = ['user', 'staff', 'lifted_by']
