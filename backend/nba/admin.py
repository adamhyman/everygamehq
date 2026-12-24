from django.contrib import admin

from .models import NbaDay, NbaFetch


@admin.register(NbaDay)
class NbaDayAdmin(admin.ModelAdmin):
    """The NBA days whose games are kept (the last week), and who had them fetched last."""

    list_display = ['day', 'fetched_at', 'fetched_by', 'checked_at']
    readonly_fields = ['day', 'fetched_at', 'fetched_by', 'checked_at']


@admin.register(NbaFetch)
class NbaFetchAdmin(admin.ModelAdmin):
    """Every time we asked Highlightly for games, who for, and how it went."""

    list_display = ['at', 'day', 'requested_by', 'succeeded', 'games', 'requests_left']
    list_filter = ['succeeded']
    search_fields = ['requested_by__email', 'requested_by__username']
    readonly_fields = ['day', 'at', 'requested_by', 'succeeded', 'games', 'requests_left', 'error']

    def has_add_permission(self, request):
        return False
