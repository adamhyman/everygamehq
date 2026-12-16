from django.contrib import admin

from .models import CalendarFeedFetch, CoachEvent, CoachLocation, CoachSchedule, DateChange, EventSignup, TravelEstimate


@admin.register(CoachSchedule)
class CoachScheduleAdmin(admin.ModelAdmin):
    list_display = ['coach', 'timezone', 'updated_at']


@admin.register(DateChange)
class DateChangeAdmin(admin.ModelAdmin):
    list_display = ['coach', 'date', 'ranges']
    list_filter = ['date']


@admin.register(CoachLocation)
class CoachLocationAdmin(admin.ModelAdmin):
    list_display = ['name', 'coach', 'organization', 'address', 'archived']
    list_filter = ['archived']


@admin.register(CoachEvent)
class CoachEventAdmin(admin.ModelAdmin):
    list_display = ['title', 'coach', 'organization', 'date', 'start', 'end', 'location', 'capacity', 'reserved']
    list_filter = ['date']


@admin.register(EventSignup)
class EventSignupAdmin(admin.ModelAdmin):
    list_display = ['person', 'event', 'signed_up_by', 'created_at']


@admin.register(CalendarFeedFetch)
class CalendarFeedFetchAdmin(admin.ModelAdmin):
    """Every time a calendar feed was asked for in the last 30 days, including links that no longer work."""

    list_display = ['fetched_at', 'user', 'app', 'found', 'events', 'ip', 'token_start', 'user_agent']
    list_filter = ['app', 'found']
    search_fields = ['user__email', 'user__first_name', 'user__last_name', 'user__username', 'ip', 'token_start', 'user_agent']
    list_select_related = ['user']
    raw_id_fields = ['user', 'feed']
    date_hierarchy = 'fetched_at'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(TravelEstimate)
class TravelEstimateAdmin(admin.ModelAdmin):
    """Google Maps' driving times between addresses, kept so each is asked about once. Delete one to ask again."""

    list_display = ['origin', 'destination', 'seconds', 'created_at']
    search_fields = ['origin', 'destination']
