from django.urls import path

from . import views

urlpatterns = [
    path('outreach/audience/', views.audience_view),
    path('outreach/messages/', views.messages),
    path('outreach/contacts/', views.contacts),
    path('outreach/blocked/', views.blocked),
    path('outreach/blocked/<int:block_id>/', views.blocked_one),
    path('outreach/stop/', views.stop),
    path('outreach/stop/<str:token>/', views.stop_one_click),
]
