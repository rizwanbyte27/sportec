"""
Django admin (College Admin's backup tool) for meet setup data.

Not filtered per event: only College Admins can be staff (DB constraint on
User), so everyone who reaches these pages may edit every event.
"""

from django.contrib import admin

from . import services
from .models import (
    Department,
    Event,
    MeetInfo,
    Player,
    RosterEntry,
    RosterOverride,
    Sport,
    StatType,
    Team,
)
from .rules import event_is_completed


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
    # P5-19: the live scoring screens depend on how a sport is scored.
    readonly_fields = ("scoring", "clock")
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
        "best_of",
        "set_target",
        "overs_per_innings",
        "max_overs_per_bowler",
        "half_minutes",
        "is_active",
    )
    list_filter = ("gender", "entry_kind", "format", "is_active", "sport")
    list_editable = (
        "format",
        "squad_min",
        "squad_max",
        "max_entries_per_department",
        "qualifiers_per_group",
        "best_of",
        "set_target",
        "overs_per_innings",
        "max_overs_per_bowler",
        "half_minutes",
        "is_active",
    )
    # What an event *is*: changing these would make it a different event under the same
    # rosters and results, and a discipline that isn't a slug ("Mixed Doubles") would
    # break the public event URL on every page that links it (P5-13b review).
    readonly_fields = ("sport", "gender", "discipline", "entry_kind")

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


class RosterEntryInline(admin.TabularInline):
    """
    Inline forms call RosterEntry.clean(), so the admin enforces BR-02..05, BR-24, BR-25.

    BR-16: once the event is completed the inline is read-only. A late change
    goes through the console roster editor, which asks for a reason and
    records it (RosterOverride); saving rows here would skip that record.
    """

    model = RosterEntry
    extra = 0
    fields = ("player", "jersey_number", "is_captain", "added_by", "added_at")
    readonly_fields = ("added_by", "added_at")
    autocomplete_fields = ("player",)

    def _open(self, team) -> bool:
        return team is None or not event_is_completed(team.event)

    def has_add_permission(self, request, obj=None):
        return self._open(obj) and super().has_add_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return self._open(obj) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return self._open(obj) and super().has_delete_permission(request, obj)


@admin.register(Team)
class TeamAdmin(admin.ModelAdmin):
    list_display = ("label", "event", "department", "roster_size")
    list_filter = ("event__sport", "event__gender", "department")
    search_fields = ("department__short_code", "department__name")
    inlines = [RosterEntryInline]

    @admin.display(description="Players")
    def roster_size(self, obj):
        return f"{obj.roster.count()} / {obj.event.squad_max}"

    def save_formset(self, request, form, formset, change):
        for entry in formset.save(commit=False):
            if entry.added_by_id is None:
                entry.added_by = request.user
            entry.save()
        for entry in formset.deleted_objects:
            entry.delete()


@admin.register(Player)
class PlayerAdmin(admin.ModelAdmin):
    list_display = (
        "full_name",
        "roll_number",
        "department",
        "gender",
        "year",
        "eligibility_confirmed",
    )
    list_filter = ("department", "gender", "year", "eligibility_confirmed")
    search_fields = ("full_name", "roll_number")
    readonly_fields = (
        "eligibility_confirmed",
        "eligibility_confirmed_by",
        "eligibility_confirmed_at",
    )
    actions = ["confirm_eligibility"]

    @admin.action(description="Confirm eligibility (active ERP, not year-drop)")
    def confirm_eligibility(self, request, queryset):
        for player in queryset.filter(eligibility_confirmed=False):
            services.confirm_eligibility(actor=request.user, player=player)
        self.message_user(request, "Eligibility confirmed for the selected players.")


@admin.register(RosterOverride)
class RosterOverrideAdmin(admin.ModelAdmin):
    """BR-16: the record of late roster changes. Read-only: a record nobody can edit."""

    list_display = ("made_at", "action", "player", "team", "made_by", "reason")
    list_filter = ("action", "team__event")
    list_select_related = ("player", "team__event__sport", "team__department", "made_by")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
