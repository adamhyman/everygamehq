from django.urls import path

from . import polls, views

urlpatterns = [
    path('conversations/', views.conversations),
    path('conversations/unread/', views.unread),
    path('conversations/people/', views.people),
    path('conversations/team/<int:team_id>/', views.team_chat),
    path('conversations/<int:conversation_id>/', views.conversation),
    path('conversations/<int:conversation_id>/messages/', views.send),
    path('conversations/<int:conversation_id>/read/', views.read),
    path('conversations/<int:conversation_id>/leave/', views.leave),
    path('conversations/<int:conversation_id>/members/', views.add_members),
    path('conversations/<int:conversation_id>/report/', views.report_person),
    path('conversations/<int:conversation_id>/polls/', polls.create),
    path('polls/<int:poll_id>/vote/', polls.vote),
    path('polls/<int:poll_id>/close/', polls.close),
    path('messages/<int:message_id>/', views.message),
    path('messages/<int:message_id>/report/', views.report),
    path('message-blocks/', views.blocked),
    path('message-blocks/<int:user_id>/', views.blocked_one),
    path('message-blocks/organization/<int:organization_id>/', views.blocked_organization),
]
