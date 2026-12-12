from django.contrib import admin

from .models import CoachEvent, CoachLocation, CoachSchedule, DateChange, EventSignup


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
