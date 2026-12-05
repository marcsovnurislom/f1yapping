from django.contrib import admin

from .models import Prediction


@admin.register(Prediction)
class PredictionAdmin(admin.ModelAdmin):
    list_display = ("user", "race", "p1", "p2", "p3", "f15", "points", "updated_at")
    list_filter = ("race__season", "race")
    search_fields = ("user__username",)
    list_select_related = ("user", "race", "p1", "p2", "p3", "f15")
    readonly_fields = ("points", "exact", "f15_hit", "breakdown", "scored_at", "created_at", "updated_at")
    raw_id_fields = ("user",)
