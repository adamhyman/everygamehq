from django.contrib import admin
from django.urls import include, path

from accounts import people, photos
from gallery import views as gallery
from accounts.views import login_link_page, parent_invite_page

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/auth/', include('accounts.urls')),
    path('api/sync/', include('sync.urls')),
    path('api/people/<str:role>/<str:username>/', people.profile_page),
    path('api/coach-requests/', people.coach_request_create),
    path('api/coach-requests/<int:request_id>/', people.coach_request),
    path('api/guardian-requests/', people.guardian_requests),
    path('api/guardian-requests/<int:request_id>/', people.guardian_request),
    path('api/notifications/', people.notifications),
    path('api/notifications/read/', people.notifications_read),
    path('api/photos/<str:key>/', photos.photo_file),
    path('api/friends/', gallery.friends),
    path('api/friends/<int:friendship_id>/', gallery.friendship),
    path('api/media/', gallery.media_list),
    path('api/media/taggable/', gallery.media_taggable),
    path('api/media/<int:media_id>/', gallery.media_item),
    path('api/media/<int:media_id>/file/', gallery.media_file),
    path('api/media/<int:media_id>/tags/', gallery.media_tags),
    path('api/media/<int:media_id>/report/', gallery.media_report),
    path('api/media-tags/<int:tag_id>/', gallery.media_tag),
    path('api/', include('scheduling.urls')),
    path('api/', include('leagues.urls')),
    path('api/', include('teams.urls')),
    path('api/', include('organizations.urls')),
    path('login/<str:token>/', login_link_page, name='login-link-page'),
    path('invite/<str:token>/', parent_invite_page, name='parent-invite-page'),
]
