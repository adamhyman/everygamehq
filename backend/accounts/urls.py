from django.urls import path

from . import views

urlpatterns = [
    path('register/', views.register),
    path('code/', views.login_code_start),
    path('code/verify/', views.login_code_verify),
    path('logout/', views.logout),
    path('me/', views.me),
    path('photo/', views.photo),
    path('account-type/', views.change_account_type),
    path('verify-email/start/', views.verify_email_start),
    path('verify-email/confirm/', views.verify_email_confirm),
    path('login-links/', views.login_link_create),
    path('login-links/use/', views.login_link_use),
    path('youth/', views.youth_create),
    path('youth/<int:youth_id>/people/', views.youth_people),
    path('youth/<int:youth_id>/parent-invites/', views.youth_parent_invites),
    path('parent-invites/', views.parent_invite_create),
    path('parent-invites/info/', views.parent_invite_info),
    path('parent-invites/accept/', views.parent_invite_accept),
    path('parent-invites/<int:invite_id>/', views.parent_invite_answer),
    path('parent-invites/<int:invite_id>/cancel/', views.parent_invite_cancel),
]
