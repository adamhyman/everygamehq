from django.urls import path

from . import views

urlpatterns = [
    path('teams/', views.my_teams),
    path('teams/<int:team_id>/', views.team),
    path('teams/<int:team_id>/photo/', views.team_photo),
    path('teams/<int:team_id>/staff/', views.team_staff),
    path('team-staff/<int:staff_id>/', views.team_staff_member),
    path('divisions/<int:division_id>/board/', views.board),
    path('divisions/<int:division_id>/teams/', views.division_teams),
    path('divisions/<int:division_id>/announce/', views.announce),
    path('registrations/<int:registration_id>/placement/', views.placement),
]
