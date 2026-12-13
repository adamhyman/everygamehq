from django.urls import path

from . import feeds, places, views

urlpatterns = [
    path('coach-schedule/', views.coach_schedule),
    path('coach-schedule/calendar/', views.coach_schedule_calendar),
    path('coach-schedule/dates/<str:day>/', views.coach_schedule_date),
    path('coach-schedule/holidays/', views.holidays),
    # The same, at their old addresses, for phone apps from before the rename.
    path('availability/', views.coach_schedule),
    path('availability/calendar/', views.coach_schedule_calendar),
    path('availability/dates/<str:day>/', views.coach_schedule_date),
    path('availability/holidays/', views.holidays),
    path('locations/', views.locations),
    path('locations/<int:location_id>/', views.location),
    path('locations/travel-suggestions/', views.travel_suggestions),
    path('places/autocomplete/', places.autocomplete),
    path('places/<str:place_id>/', places.place),
    path('events/', views.events),
    path('events/<int:event_id>/', views.event),
    path('events/<int:event_id>/cancel/', views.cancel_event),
    path('events/<int:event_id>/restore/', views.restore_event),
    path('events/<int:event_id>/page/', views.event_page),
    path('events/link/<str:slug>/', views.event_page_by_slug),
    path('events/<int:event_id>/signups/', views.event_signups),
    path('events/<int:event_id>/ask/', views.ask),
    path('events/<int:event_id>/signups/<int:signup_id>/', views.event_signup),
    path('schedule/', views.my_schedule),
    path('calendar-feed/', feeds.calendar_feed),
    path('calendar/<str:token>.ics', feeds.calendar_file),
]
