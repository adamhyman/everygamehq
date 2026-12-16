from django.contrib import admin

from .models import Division, League, OldLeagueLink, Season


class OldLeagueLinkInline(admin.TabularInline):
    """Link names the league had before. They keep going to it; delete one to free the name for others."""

    model = OldLeagueLink
    extra = 0
    fields = ['slug', 'created_at']
    readonly_fields = ['slug', 'created_at']
    verbose_name = 'old link name'


class SeasonInline(admin.TabularInline):
    model = Season
    extra = 0
    fields = ['name', 'start_date', 'end_date', 'timezone', 'registration_opens', 'registration_opens_at', 'registration_closes', 'division_method', 'age_cutoff', 'registration_fee', 'show_free']
    show_change_link = True


@admin.register(League)
class LeagueAdmin(admin.ModelAdmin):
    """Where leagues are made. Their admins set up seasons and divisions on the website."""

    list_display = ['name', 'organization', 'slug', 'sport', 'team_mode', 'gender', 'created_at']
    list_filter = ['sport', 'team_mode']
    search_fields = ['name', 'slug']
    autocomplete_fields = ['organization', 'admins']
    inlines = [SeasonInline, OldLeagueLinkInline]


class DivisionInline(admin.TabularInline):
    model = Division
    extra = 0
    fields = ['name', 'low', 'high', 'show_scores', 'show_standings']


@admin.register(Season)
class SeasonAdmin(admin.ModelAdmin):
    list_display = ['__str__', 'start_date', 'end_date', 'registration_opens', 'registration_closes']
    list_filter = ['league']
    inlines = [DivisionInline]
