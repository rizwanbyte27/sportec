"""Django admin (College Admin's backup tool) for meet setup data."""

from django.contrib import admin

from .models import Department, Event, MeetInfo, Sport, StatType


class StatTypeInline(admin.TabularInline):
    model = StatType
    extra = 0
    fields = (
        "code",
        "label",
        "effect_field",
        "effect_amount",
        "effect_side",
        "player_rule",
        "value_min",
        "value_max",
        "display_order",
    )


@admin.register(Sport)
class SportAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "score_label",
        "allows_draw",
        "win_points",
        "draw_points",
        "loss_points",
    )
    ordering = ("display_order",)
    inlines = [StatTypeInline]
    # The sport list is fixed by the PRD and seeded; it is edited, never added or deleted here.

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = (
        "__str__",
        "entry_kind",
        "format",
        "squad_min",
        "squad_max",
        "max_entries_per_department",
        "qualifiers_per_group",
        "is_active",
    )
    list_filter = ("gender", "entry_kind", "format", "is_active", "sport")
    list_editable = (
        "format",
        "squad_min",
        "squad_max",
        "max_entries_per_department",
        "qualifiers_per_group",
        "is_active",
    )

    def has_add_permission(self, request):
        return False  # all 18 events are seeded; deactivate instead of adding/deleting

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("name", "short_code")
    search_fields = ("name", "short_code")


@admin.register(MeetInfo)
class MeetInfoAdmin(admin.ModelAdmin):
    fieldsets = (
        (None, {"fields": ("name", "start_date", "end_date", "venue")}),
        ("Public text", {"fields": ("rules", "prizes", "contacts")}),
        (
            "Championship points (BR-09): winner / runner-up",
            {
                "fields": (
                    ("outdoor_winner_points", "outdoor_runner_up_points"),
                    ("indoor_winner_points", "indoor_runner_up_points"),
                )
            },
        ),
    )

    def has_add_permission(self, request):
        return False  # exactly one row, created by the seed migration

    def has_delete_permission(self, request, obj=None):
        return False
