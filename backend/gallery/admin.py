from django.contrib import admin, messages
from django.utils import timezone
from django.utils.html import format_html

from .models import AbuseReport, Friendship, Media, MediaTag


@admin.register(Friendship)
class FriendshipAdmin(admin.ModelAdmin):
    list_display = ['from_user', 'to_user', 'status', 'from_approved', 'created_at']
    list_filter = ['status']


class TagInline(admin.TabularInline):
    model = MediaTag
    fk_name = 'media'
    extra = 0
    readonly_fields = ['person', 'tagged_by', 'role', 'status', 'answered_by', 'created_at', 'answered_at']


@admin.register(Media)
class MediaAdmin(admin.ModelAdmin):
    list_display = ['__str__', 'kind', 'uploaded_by', 'created_at', 'deleted', 'hidden']
    list_filter = ['kind', 'deleted', 'hidden']
    readonly_fields = ['preview', 'uploaded_by', 'kind', 'file', 'content_type', 'size', 'created_at', 'deleted_at']
    inlines = [TagInline]

    # Admins see it even when it's deleted or hidden, to review reports.
    @admin.display(description='Preview')
    def preview(self, obj):
        url = obj.file.url
        if obj.kind == Media.Kind.VIDEO:
            return format_html('<video src="{}" controls style="max-width: 480px"></video>', url)
        return format_html('<img src="{}" style="max-width: 480px">', url)


@admin.register(AbuseReport)
class AbuseReportAdmin(admin.ModelAdmin):
    list_display = ['media', 'reported_by', 'created_at', 'reviewed']
    list_filter = ['reviewed']
    readonly_fields = ['media', 'reported_by', 'reason', 'created_at', 'reviewed_at']
    actions = ['show_again', 'keep_hidden']

    @admin.action(description='Show the photo or video again')
    def show_again(self, request, queryset):
        for report in queryset:
            # Other reports on it still waiting for review keep it hidden.
            report.reviewed, report.reviewed_at = True, timezone.now()
            report.save()
            if not report.media.reports.filter(reviewed=False).exists():
                report.media.hidden = False
                report.media.save()
        messages.success(request, 'Reviewed. Photos and videos with no other open reports are showing again.')

    @admin.action(description='Keep it hidden')
    def keep_hidden(self, request, queryset):
        queryset.update(reviewed=True, reviewed_at=timezone.now())
        messages.success(request, 'Reviewed. They stay hidden.')
