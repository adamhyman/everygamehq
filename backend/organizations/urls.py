from django.urls import path

from . import views

urlpatterns = [
    path('organizations/<int:organization_id>/', views.organization),
    path('organizations/link/<str:slug>/', views.organization_by_slug),
    path('organizations/<int:organization_id>/photo/', views.organization_photo),
    path('organizations/<int:organization_id>/staff/', views.organization_staff),
    path('organization-staff/<int:staff_id>/', views.organization_staff_member),
    path('organizations/<int:organization_id>/locations/', views.organization_locations),
    path('organization-locations/<int:location_id>/', views.organization_location),
    path('organizations/<int:organization_id>/events/', views.organization_events),
    path('organizations/<int:organization_id>/teams/', views.organization_teams),
]
