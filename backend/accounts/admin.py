from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.forms import UserChangeForm, UserCreationForm

from .models import CoachRequest, Link, Notification, ParentInvite, PendingDelivery, PushDevice, SentEmail, SentText, User


class UserAddForm(UserCreationForm):
    class Meta:
        model = User
        fields = ['email', 'first_name', 'last_name', 'type', 'is_player', 'is_coach', 'is_parent']


class UserEditForm(UserChangeForm):
    beta_features = forms.MultipleChoiceField(
        choices=User.BetaFeature.choices, widget=forms.CheckboxSelectMultiple, required=False,
        help_text='Features this person sees while they are being tried out. Everyone else sees the app without them.',
    )

    class Meta:
        model = User
        fields = '__all__'


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    form = UserEditForm
    add_form = UserAddForm
    ordering = ['last_name', 'first_name']
    list_display = ['__str__', 'type', 'roles', 'email', 'phone', 'claimed', 'created_by']
    list_filter = ['type', 'is_player', 'is_coach', 'is_parent', 'email_verified', 'phone_verified', 'is_staff']
    search_fields = ['first_name', 'last_name', 'username', 'email', 'phone']
    readonly_fields = ['id', 'created_by', 'date_joined', 'last_login', 'updated_at', 'version']
    fieldsets = [
        (None, {'fields': ['id', 'first_name', 'last_name', 'username', 'type', 'password']}),
        ('Roles (adults only)', {'fields': ['is_player', 'is_coach', 'is_parent']}),
        ('Contact', {'fields': ['email', 'email_verified', 'phone', 'phone_verified']}),
        ('Beta', {'fields': ['beta_features']}),
        ('Permissions', {'fields': ['is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions']}),
        ('History', {'fields': ['created_by', 'date_joined', 'last_login', 'updated_at', 'version']}),
    ]
    add_fieldsets = [
        (None, {'fields': ['email', 'first_name', 'last_name', 'type', 'is_player', 'is_coach', 'is_parent', 'password1', 'password2']}),
    ]

    @admin.display(boolean=True)
    def claimed(self, obj):
        return obj.claimed

    @admin.display(description='Roles')
    def roles(self, obj):
        return ', '.join(role.title() for role in obj.roles)


@admin.register(Link)
class LinkAdmin(admin.ModelAdmin):
    list_display = ['manager', 'member', 'role', 'deleted']
    list_filter = ['role', 'deleted']


@admin.register(CoachRequest)
class CoachRequestAdmin(admin.ModelAdmin):
    list_display = ['coach', 'youth', 'requested_by', 'status', 'created_at', 'answered_at']
    list_filter = ['status']


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ['user', 'kind', 'read', 'created_at']
    list_filter = ['kind', 'read']


@admin.register(PendingDelivery)
class PendingDeliveryAdmin(admin.ModelAdmin):
    list_display = ['send_at', 'kind', 'category', 'user', 'body']
    list_filter = ['kind', 'category']


@admin.register(PushDevice)
class PushDeviceAdmin(admin.ModelAdmin):
    list_display = ['user', 'platform', 'created_at', 'updated_at']
    list_filter = ['platform']
    search_fields = ['user__first_name', 'user__last_name', 'user__email']
    raw_id_fields = ['user']


@admin.register(ParentInvite)
class ParentInviteAdmin(admin.ModelAdmin):
    list_display = ['youth', 'email', 'phone', 'invited_by', 'created_at', 'expires_at']
    readonly_fields = ['token_hash']


@admin.register(SentEmail)
class SentEmailAdmin(admin.ModelAdmin):
    list_display = ['sent_at', 'email_type', 'to', 'subject', 'triggered_by', 'status']
    list_filter = ['email_type', 'status', 'sent_at']
    search_fields = ['to', 'subject', 'body', 'triggered_by__email']
    readonly_fields = ['sent_at', 'email_type', 'triggered_by', 'to', 'from_email', 'subject', 'body', 'html', 'status', 'error']

    # A record of what went out, so it can't be added to or changed by hand.
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(SentText)
class SentTextAdmin(admin.ModelAdmin):
    list_display = ['sent_at', 'text_type', 'to', 'triggered_by', 'status']
    list_filter = ['text_type', 'status', 'sent_at']
    search_fields = ['to', 'body', 'triggered_by__email']
    readonly_fields = ['sent_at', 'text_type', 'triggered_by', 'to', 'body', 'status', 'error']

    # A record of what went out, so it can't be added to or changed by hand.
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
