"""
Admin console views (API_SPEC §5).

Views stay thin (ADR 0004): read the request, validate a form, call a service
with actor=request.user, redirect. The services check permissions, so a view
that forgot a check would still be refused; a PermissionDenied raised anywhere
becomes the 403 page.
"""

from collections import defaultdict
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.accounts.permissions import managed_events, require_college_admin
from apps.meet import services
from apps.meet.models import Department, Player, Team

from .forms import DepartmentForm, PlayerForm, PlayerSearchForm

PLAYERS_PER_PAGE = 25  # API_SPEC §2


def _run(form, call):
    """Run a service; put a rule's ValidationError on the form. Returns the result or None."""
    try:
        return call()
    except ValidationError as exc:
        form.add_error(None, exc)
        return None


def _player_search(player: Player) -> str:
    """The player list filtered to this player, so the admin sees the change they made."""
    return f"{reverse('console:players')}?{urlencode({'q': player.roll_number})}"


def _run_or_message(request, call, success: str) -> None:
    """For button-only POSTs (delete, confirm): show the result as a message."""
    try:
        call()
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, success)


@login_required
def dashboard(request):
    """College Admin: every active event. Sport Admin: only their events (API_SPEC §5.1)."""
    events = list(managed_events(request.user))
    teams = (
        Team.objects.filter(event__in=events)
        .select_related("event", "department")
        .annotate(players=Count("roster"))
    )

    teams_by_event = defaultdict(list)
    incomplete = []
    for team in teams:
        teams_by_event[team.event_id].append(team)
        if team.players < team.event.squad_min:
            incomplete.append(team)

    rows = [
        {
            "event": event,
            "teams": len(teams_by_event[event.pk]),
            "incomplete": sum(t.players < event.squad_min for t in teams_by_event[event.pk]),
        }
        for event in events
    ]
    return render(
        request,
        "console/dashboard.html",
        {
            "rows": rows,
            "team_count": len(teams),
            "incomplete": incomplete,
        },
    )


# ── Departments (FR-20, College Admin only) ──────────────────────────────────


@login_required
def departments(request):
    require_college_admin(request.user)
    form = DepartmentForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        department = _run(form, lambda: services.create_department(actor=request.user, **data))
        if department:
            messages.success(request, f"Added {department}.")
            return redirect("console:departments")
    rows = Department.objects.annotate(
        teams_count=Count("teams", distinct=True), players_count=Count("players", distinct=True)
    )
    return render(request, "console/departments.html", {"form": form, "departments": rows})


@login_required
def department_edit(request, pk):
    require_college_admin(request.user)
    department = get_object_or_404(Department, pk=pk)
    form = DepartmentForm(request.POST or None, instance=department)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        saved = _run(
            form,
            lambda: services.rename_department(actor=request.user, department=department, **data),
        )
        if saved:
            messages.success(request, f"Saved {saved}.")
            return redirect("console:departments")
    return render(request, "console/department_edit.html", {"form": form, "department": department})


@login_required
@require_POST
def department_delete(request, pk):
    department = get_object_or_404(Department, pk=pk)
    _run_or_message(
        request,
        lambda: services.delete_department(actor=request.user, department=department),
        f"Deleted {department}.",
    )
    return redirect("console:departments")


# ── Players (shared pool: any admin searches and creates; College edits) ────


@login_required
def players(request):
    search = PlayerSearchForm(request.GET or None)
    found = Player.objects.select_related("department")
    if search.is_valid():
        q = search.cleaned_data["q"].strip()
        if q:
            found = found.filter(Q(full_name__icontains=q) | Q(roll_number__istartswith=q))
        if search.cleaned_data["department"]:
            found = found.filter(department=search.cleaned_data["department"])
    page = Paginator(found, PLAYERS_PER_PAGE).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    return render(
        request,
        "console/players.html",
        {"search": search, "page": page, "query": query.urlencode()},
    )


@login_required
def player_new(request):
    form = PlayerForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        player = _run(form, lambda: services.create_player(actor=request.user, data=data))
        if player:
            note = (
                ""
                if request.user.is_college_admin
                else " A College Admin must confirm eligibility before they can join a roster."
            )
            messages.success(request, f"Added {player}.{note}")
            return redirect(_player_search(player))
    return render(request, "console/player_form.html", {"form": form, "player": None})


@login_required
def player_edit(request, pk):
    require_college_admin(request.user)  # FR-24
    player = get_object_or_404(Player, pk=pk)
    form = PlayerForm(request.POST or None, instance=player)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        saved = _run(
            form, lambda: services.update_player(actor=request.user, player=player, data=data)
        )
        if saved:
            messages.success(request, f"Saved {saved}.")
            return redirect(_player_search(saved))
    return render(request, "console/player_form.html", {"form": form, "player": player})


@login_required
@require_POST
def player_delete(request, pk):
    player = get_object_or_404(Player, pk=pk)
    _run_or_message(
        request,
        lambda: services.delete_player(actor=request.user, player=player),
        f"Deleted {player}.",
    )
    return redirect("console:players")


@login_required
@require_POST
def player_confirm(request, pk):
    """BR-25: College Admin confirms active ERP and not a year-drop."""
    player = get_object_or_404(Player, pk=pk)
    _run_or_message(
        request,
        lambda: services.confirm_eligibility(actor=request.user, player=player),
        f"Eligibility confirmed for {player.full_name}.",
    )
    return redirect(_player_search(player))
