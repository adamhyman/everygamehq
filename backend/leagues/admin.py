from django.contrib import admin

from .models import Division, League, Season


class SeasonInline(admin.TabularInline):
    model = Season
    extra = 0
    fields = ['name', 'start_date', 'end_date', 'registration_opens', 'registration_closes', 'age_cutoff']
    show_change_link = True


@admin.register(League)
class LeagueAdmin(admin.ModelAdmin):
    """Where leagues are made. Their admins set up seasons and divisions on the website."""

    list_display = ['name', 'slug', 'sport', 'team_mode', 'division_method', 'gender', 'created_at']
    list_filter = ['sport', 'team_mode']
    search_fields = ['name', 'slug']
    autocomplete_fields = ['admins']
    inlines = [SeasonInline]


class DivisionInline(admin.TabularInline):
    model = Division
    extra = 0
    fields = ['name', 'low', 'high', 'show_scores', 'show_standings']


@admin.register(Season)
class SeasonAdmin(admin.ModelAdmin):
    list_display = ['__str__', 'start_date', 'end_date', 'registration_opens', 'registration_closes']
    list_filter = ['league']
    inlines = [DivisionInline]
