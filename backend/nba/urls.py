from django.urls import path

from . import views

urlpatterns = [
    path('nba/games/', views.games),
]
