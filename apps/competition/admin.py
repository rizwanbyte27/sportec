"""Django admin (College Admin's backup tool). Day-to-day work happens in the console."""

from django.contrib import admin

from .models import Group, GroupEntry, Match


class GroupEntryInline(admin.TabularInline):
    model = GroupEntry
    extra = 0


@admin.register(Group)
class GroupAdmin(admin.ModelAdmin):
    list_display = ("__str__", "event")
    list_filter = ("event__sport", "event__gender")
    inlines = [GroupEntryInline]


@admin.register(Match)
class MatchAdmin(admin.ModelAdmin):
    list_display = (
        "__str__",
        "stage",
        "status",
        "home_score",
        "away_score",
        "winner",
        "scheduled_at",
    )
    list_filter = ("status", "stage", "event__sport", "event__gender")
    readonly_fields = ("updated_by", "updated_at", "created_at")
