from django.contrib import admin

from .models import StaffAction


@admin.register(StaffAction)
class StaffActionAdmin(admin.ModelAdmin):
    list_display = ['created_at', 'staff', 'action', 'media', 'person']
    list_filter = ['action']
    raw_id_fields = ['staff', 'media', 'person']

    def has_change_permission(self, request, obj=None):
        return False
