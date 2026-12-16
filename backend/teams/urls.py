from django.urls import path

from . import events, independent, media, views

urlpatterns = [
    path('teams/', views.my_teams),
    path('teams/<int:team_id>/', views.team),
    path('teams/<int:team_id>/photo/', views.team_photo),
    path('teams/<int:team_id>/public/', views.team_public),
    path('teams/<int:team_id>/staff/', views.team_staff),
    path('team-staff/<int:staff_id>/', views.team_staff_member),
    path('divisions/<int:division_id>/board/', views.board),
    path('divisions/<int:division_id>/teams/', views.division_teams),
    path('divisions/<int:division_id>/announce/', views.announce),
    path('registrations/<int:registration_id>/placement/', views.placement),
    path('teams/<int:team_id>/archive/', independent.archive),
    path('teams/<int:team_id>/invitable/', independent.invitable),
    path('teams/<int:team_id>/invites/', independent.invites),
    path('team-invites/<int:invite_id>/', independent.invite),
    path('team-members/<int:member_id>/', independent.member),
    path('teams/<int:team_id>/applications/', independent.apply),
    path('team-applications/<int:application_id>/', independent.application),
    path('divisions/<int:division_id>/applications/', independent.division_applications),
    path('teams/<int:team_id>/events/', events.team_events),
    path('teams/<int:team_id>/timezone/', events.team_timezone),
    path('team-events/<int:event_id>/', events.team_event),
    path('event-series/<int:series_id>/', events.event_series),
    path('team-events/<int:event_id>/rsvp/', events.rsvp),
    path('team-events/<int:event_id>/ask/', events.ask),
    path('coaching-day/', events.coaching_day),
    path('teams/<int:team_id>/media/', media.team_media),
    path('team-media/<int:post_id>/', media.team_media_item),
]
