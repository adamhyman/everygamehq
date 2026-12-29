from django.urls import path

from . import views

urlpatterns = [
    path('staff/reports/', views.reports),
    path('staff/reports/waiting/', views.waiting),
    path('staff/media/<int:media_id>/', views.media_action),
]
