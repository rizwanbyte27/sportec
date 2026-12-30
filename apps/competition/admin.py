"""
Django admin (College Admin's backup tool). Day-to-day work happens in the console.

P7-02: results change only through the console, where the rules live (squads, clock,
set guards, Undo, who changed what). So matches and groups can be viewed here, and a
match deleted one at a time (to clear test data, say), but never added or edited,
never deleted while live, and never in bulk: on 2026-12-03 a bulk delete removed
live matches. Django's own history records every deletion with who made it.
"""

from django.contrib import admin, messages
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.html import format_html

from .models import Group, GroupEntry, Match


class ViewOnly:
    """Visible in the admin, changed only in the console."""

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class GroupEntryInline(ViewOnly, admin.TabularInline):
    model = GroupEntry
    extra = 0


@admin.register(Group)
class GroupAdmin(ViewOnly, admin.ModelAdmin):
    list_display = ("__str__", "event")
    list_filter = ("event__sport", "event__gender")
    inlines = [GroupEntryInline]


@admin.register(Match)
class MatchAdmin(admin.ModelAdmin):
    list_display = (
        "__str__",
        "status",
        "console_link",  # early, so it needs no sideways scrolling
        "score",
        "stage",
        "winner",
        "scheduled_at",
    )
    list_filter = ("status", "stage", "event__sport", "event__gender")
    readonly_fields = ("console_link", "updated_by", "updated_at", "created_at")
    actions = None  # no "Delete selected": one match at a time, from its own page

    class Media:
        css = {"all": ("css/admin-matches.css",)}  # keeps the match in view on a phone

    @admin.display(description="Score")
    def score(self, match):
        return f"{match.home_score}–{match.away_score}"

    @admin.display(description="Change it")
    def console_link(self, match):
        return format_html(
            '<a href="{}">Open in console</a>', reverse("console:match_score", args=[match.pk])
        )

    def has_add_permission(self, request):
        return False  # the console's fixture screen checks groups, stages and pairings

    def has_change_permission(self, request, obj=None):
        return False  # scores and status move only through the console's rules

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.status == Match.Status.LIVE:
            return False  # hides the Delete link on a live match's page
        return super().has_delete_permission(request, obj)

    def delete_view(self, request, object_id, extra_context=None):
        match = self.get_object(request, object_id)
        if match is not None and match.status == Match.Status.LIVE:
            self.message_user(
                request,
                f"{match} is live, so it can't be deleted. Finish it, or use Undo start "
                "in the console, first.",
                messages.ERROR,
            )
            return redirect(reverse("admin:competition_match_change", args=[match.pk]))
        return super().delete_view(request, object_id, extra_context)
