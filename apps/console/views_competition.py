"""
Console screens for groups and fixtures (API_SPEC §5.4, P5-07).

Same pattern as views.py: check the event permission so GET pages 403 too,
validate a form, call a competition service with actor=request.user, redirect.
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.permissions import require_event_permission
from apps.competition import services
from apps.competition.models import Group, Match
from apps.meet.models import Event

from .forms import GroupEntriesForm, GroupForm, MatchForm, RescheduleForm
from .views import _run, _run_or_message


def _event_or_404(request, pk) -> Event:
    event = get_object_or_404(Event.objects.select_related("sport"), pk=pk)
    require_event_permission(request.user, event)
    return event


# ── Groups ───────────────────────────────────────────────────────────────────


@login_required
def event_groups(request, pk):
    return _render_groups(request, _event_or_404(request, pk))


def _render_groups(request, event, add_form=None, failed_group=None, failed_form=None):
    cards = []
    for group in event.groups.prefetch_related("entries__team__department"):
        failed_here = failed_group is not None and failed_group.pk == group.pk
        cards.append(
            {
                "group": group,
                "form": failed_form if failed_here else GroupEntriesForm(group=group),
                "has_fixtures": group.matches.exists(),
            }
        )
    unplaced = event.teams.filter(group_entry__isnull=True).select_related("department")
    return render(
        request,
        "console/event_groups.html",
        {
            "event": event,
            "tab": "groups",
            "cards": cards,
            "unplaced": unplaced,
            "add_form": add_form or GroupForm(),
        },
    )


@login_required
@require_POST
def group_add(request, pk):
    event = _event_or_404(request, pk)
    form = GroupForm(request.POST)
    if form.is_valid():
        name = form.cleaned_data["name"]
        group = _run(
            form, lambda: services.create_group(actor=request.user, event=event, name=name)
        )
        if group:
            messages.success(request, f"Added Group {group.name}.")
            return redirect("console:event_groups", pk=event.pk)
    return _render_groups(request, event, add_form=form)


@login_required
@require_POST
def group_entries(request, pk):
    group = get_object_or_404(Group.objects.select_related("event__sport"), pk=pk)
    require_event_permission(request.user, group.event)
    form = GroupEntriesForm(request.POST, group=group)
    if form.is_valid():
        teams = list(form.cleaned_data["teams"])
        done = _run(
            form,
            lambda: (
                services.set_group_entries(actor=request.user, group=group, teams=teams) or True
            ),
        )
        if done:
            messages.success(request, f"Saved Group {group.name}: {len(teams)} entries.")
            return redirect("console:event_groups", pk=group.event_id)
    return _render_groups(request, group.event, failed_group=group, failed_form=form)


@login_required
@require_POST
def group_delete(request, pk):
    group = get_object_or_404(Group.objects.select_related("event"), pk=pk)
    _run_or_message(
        request,
        lambda: services.delete_group(actor=request.user, group=group),
        f"Deleted Group {group.name}.",
    )
    return redirect("console:event_groups", pk=group.event_id)


# ── Fixtures ─────────────────────────────────────────────────────────────────


@login_required
def event_fixtures(request, pk):
    event = _event_or_404(request, pk)
    return _render_fixtures(request, event, MatchForm(event=event))


def _render_fixtures(request, event, form):
    matches = event.matches.select_related(
        "group", "home_team__department", "away_team__department", "winner"
    )
    return render(
        request,
        "console/event_fixtures.html",
        {"event": event, "tab": "fixtures", "matches": matches, "form": form},
    )


@login_required
@require_POST
def match_add(request, pk):
    event = _event_or_404(request, pk)
    form = MatchForm(request.POST, event=event)
    if form.is_valid():
        data = form.cleaned_data
        match = _run(
            form,
            lambda: services.create_match(
                actor=request.user,
                event=event,
                stage=data["stage"],
                group=data.get("group"),
                home_team=data["home_team"],
                away_team=data["away_team"],
                scheduled_at=data["scheduled_at"],
                venue=data["venue"],
            ),
        )
        if match:
            messages.success(request, f"Added {match.home_team.label} v {match.away_team.label}.")
            return redirect("console:event_fixtures", pk=event.pk)
    return _render_fixtures(request, event, form)


@login_required
def match_edit(request, pk):
    match = get_object_or_404(_matches(), pk=pk)
    require_event_permission(request.user, match.event)
    form = RescheduleForm(
        request.POST or None,
        initial={"scheduled_at": match.scheduled_at, "venue": match.venue},
    )
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        saved = _run(
            form,
            lambda: services.reschedule_match(
                actor=request.user,
                match=match,
                scheduled_at=data["scheduled_at"],
                venue=data["venue"],
            ),
        )
        if saved:
            messages.success(request, f"Saved {saved.home_team.label} v {saved.away_team.label}.")
            return redirect("console:event_fixtures", pk=match.event_id)
    return render(
        request,
        "console/match_edit.html",
        {"match": match, "event": match.event, "form": form},
    )


@login_required
@require_POST
def match_delete(request, pk):
    match = get_object_or_404(_matches(), pk=pk)
    _run_or_message(
        request,
        lambda: services.delete_match(actor=request.user, match=match),
        f"Deleted {match.home_team.label} v {match.away_team.label}.",
    )
    return redirect("console:event_fixtures", pk=match.event_id)


def _matches():
    return Match.objects.select_related(
        "event__sport", "home_team__department", "away_team__department"
    )
