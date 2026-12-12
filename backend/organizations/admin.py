from django.contrib import admin

from .models import OldOrganizationLink, Organization, OrganizationStaff


class OrganizationStaffInline(admin.TabularInline):
    model = OrganizationStaff
    fk_name = 'organization'
    extra = 0
    fields = ['user', 'role', 'created_at']
    readonly_fields = ['created_at']
    autocomplete_fields = ['user']


class OldOrganizationLinkInline(admin.TabularInline):
    """Link names the organization had before. They keep going to it; delete one to free the name for others."""

    model = OldOrganizationLink
    extra = 0
    fields = ['slug', 'created_at']
    readonly_fields = ['slug', 'created_at']
    verbose_name = 'old link name'


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    """Where organizations are made. Their admins run them on the website."""

    list_display = ['name', 'slug', 'timezone', 'created_at']
    search_fields = ['name', 'slug']
    inlines = [OrganizationStaffInline, OldOrganizationLinkInline]
