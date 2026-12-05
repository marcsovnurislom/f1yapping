from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import (
    Circuit,
    Driver,
    F15Settings,
    OfficialConstructorStanding,
    OfficialDriverStanding,
    PointsSystem,
    QualifyingResult,
    Race,
    Result,
    Season,
    Session,
    SyncLog,
    Team,
)

# Everything except team colours, points systems and F1.5 settings comes from Jolpica:
# the admin shows it read-only-ish (editable, but the next sync will write over it).


@admin.register(Team)
class TeamAdmin(admin.ModelAdmin):
    list_display = ["swatch", "name", "short_name", "color", "api_id", "nationality"]
    list_display_links = ["name"]
    list_editable = ["short_name", "color"]
    search_fields = ["name", "api_id"]
    readonly_fields = ["api_id"]

    @admin.display(description=_("цвет"))
    def swatch(self, obj):
        return format_html(
            '<span style="display:inline-block;width:2.2em;height:1.1em;'
            'background:{};border:1px solid #0003"></span>',
            obj.color,
        )


@admin.register(Driver)
class DriverAdmin(admin.ModelAdmin):
    list_display = ["family_name", "given_name", "code", "number", "nationality", "api_id"]
    search_fields = ["family_name", "given_name", "code", "api_id"]


@admin.register(Circuit)
class CircuitAdmin(admin.ModelAdmin):
    list_display = ["name", "locality", "country", "api_id"]
    search_fields = ["name", "locality", "country"]


class SessionInline(admin.TabularInline):
    model = Session
    extra = 0


@admin.register(Race)
class RaceAdmin(admin.ModelAdmin):
    list_display = ["season", "round", "name", "circuit", "race_start"]
    list_filter = ["season"]
    list_select_related = ["circuit"]
    search_fields = ["name"]
    inlines = [SessionInline]


@admin.register(Result)
class ResultAdmin(admin.ModelAdmin):
    list_display = ["race", "kind", "position_text", "driver", "team", "points", "status"]
    list_filter = ["race__season", "kind", "team"]
    list_select_related = ["race", "driver", "team"]
    search_fields = ["driver__family_name"]


@admin.register(QualifyingResult)
class QualifyingResultAdmin(admin.ModelAdmin):
    list_display = ["race", "position", "driver", "team", "q1", "q2", "q3"]
    list_filter = ["race__season"]
    list_select_related = ["race", "driver", "team"]


@admin.register(OfficialDriverStanding)
class OfficialDriverStandingAdmin(admin.ModelAdmin):
    list_display = ["race", "position_text", "driver", "team", "points", "wins"]
    list_filter = ["race__season"]
    list_select_related = ["race", "driver", "team"]


@admin.register(OfficialConstructorStanding)
class OfficialConstructorStandingAdmin(admin.ModelAdmin):
    list_display = ["race", "position_text", "team", "points", "wins"]
    list_filter = ["race__season"]
    list_select_related = ["race", "team"]


@admin.register(Season)
class SeasonAdmin(admin.ModelAdmin):
    list_display = ["year", "rounds", "points_system"]


@admin.register(PointsSystem)
class PointsSystemAdmin(admin.ModelAdmin):
    list_display = ["name", "valid_from", "race", "sprint"]


@admin.register(SyncLog)
class SyncLogAdmin(admin.ModelAdmin):
    list_display = ["started_at", "season", "source", "mode", "status", "requests", "rounds"]
    list_filter = ["status", "source", "season"]
    readonly_fields = [f.name for f in SyncLog._meta.fields]

    def has_add_permission(self, request):
        return False


@admin.register(F15Settings)
class F15SettingsAdmin(admin.ModelAdmin):
    filter_horizontal = ["excluded_teams"]

    def has_add_permission(self, request):
        return not F15Settings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
