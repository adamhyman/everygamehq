from django.urls import path

from . import approvals, views

urlpatterns = [
    path('register/', views.register),
    path('code/', views.login_code_start),
    path('code/verify/', views.login_code_verify),
    path('logout/', views.logout),
    path('push-devices/', views.push_device),
    path('me/', views.me),
    path('notification-settings/', views.notification_settings),
    path('photo/', views.photo),
    path('photo-requests/<int:request_id>/', approvals.photo_request),
    path('junior-coach/', approvals.junior_coach),
    path('junior-coach-requests/<int:request_id>/', approvals.junior_coach_request),
    path('event-asks/<int:ask_id>/', approvals.event_ask),
    path('account-type/', views.change_account_type),
    path('verify-email/start/', views.verify_email_start),
    path('verify-email/confirm/', views.verify_email_confirm),
    path('login-links/', views.login_link_create),
    path('login-links/use/', views.login_link_use),
    path('youth/', views.youth_create),
    path('youth/<int:youth_id>/people/', views.youth_people),
    path('youth/<int:youth_id>/notification-settings/', views.notification_settings),
    path('youth/<int:youth_id>/parent-invites/', views.youth_parent_invites),
    path('parent-invites/', views.parent_invite_create),
    path('parent-invites/info/', views.parent_invite_info),
    path('parent-invites/accept/', views.parent_invite_accept),
    path('parent-invites/<int:invite_id>/', views.parent_invite_answer),
    path('parent-invites/<int:invite_id>/cancel/', views.parent_invite_cancel),
]
