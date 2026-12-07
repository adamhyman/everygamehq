from django.urls import path

from . import views

urlpatterns = [
    path('leagues/<str:slug>/', views.league),
    path('leagues/<str:slug>/photo/', views.league_photo),
    path('leagues/<str:slug>/seasons/', views.seasons),
    path('seasons/<int:season_id>/', views.season),
    path('seasons/<int:season_id>/divisions/', views.divisions),
    path('divisions/<int:division_id>/', views.division),
    path('seasons/<int:season_id>/registrations/', views.registrations),
    path('registrations/<int:registration_id>/', views.registration),
]
