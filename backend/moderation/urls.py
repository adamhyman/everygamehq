from django.urls import path

from . import accounts, views

urlpatterns = [
    path('staff/reports/', views.reports),
    path('staff/reports/waiting/', views.waiting),
    path('staff/media/<int:media_id>/', views.media_action),
    path('staff/messages/<int:message_id>/', views.message_action),
    path('staff/messages/<int:message_id>/context/', views.message_context),
    path('staff/bans/<int:ban_id>/', views.lift_ban),
    path('staff/person-reports/<int:report_id>/', views.person_action),
    path('staff/accounts/', accounts.search),
    path('staff/accounts/<int:user_id>/', accounts.account),
]
