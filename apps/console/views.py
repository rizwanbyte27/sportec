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
from django.http import QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.template.defaultfilters import pluralize
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.accounts.permissions import (
    is_college_admin,
    managed_events,
    require_admin,
    require_college_admin,
    require_event_permission,
)
from apps.meet import id_card, services
from apps.meet import player_import as sheet_import
from apps.meet.models import Department, EntryKind, Event, Player, RosterEntry, Team
from apps.meet.rules import event_is_completed

from .forms import (
    AddTeamForm,
    AddToRosterForm,
    DepartmentForm,
    EditRosterEntryForm,
    PlayerForm,
    PlayerImportForm,
    PlayerScanForm,
    PlayerSearchForm,
)

PLAYERS_PER_PAGE = 25  # API_SPEC §2


def _run(form, call):
    """Run a service; put a rule's ValidationError on the form. Returns the result or None."""
    try:
        return call()
    except ValidationError as exc:
        if not hasattr(exc, "error_dict"):
            form.add_error(None, exc)
        for field, errors in getattr(exc, "error_dict", {}).items():
            # A rule may name something that isn't a field here (e.g. "team"): show it form-wide.
            form.add_error(field if field in form.fields else None, errors)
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
def player_import(request):
    """FR-50 (P5-33): paste rows, check them, then add them all at once."""
    require_college_admin(request.user)
    form = PlayerImportForm(request.POST or None)
    sheet = None
    if request.method == "POST" and form.is_valid():
        text = form.cleaned_data["rows"]
        if request.POST.get("action") == "add":
            added = _run(form, lambda: services.import_players(actor=request.user, text=text))
            if added == 0:  # a second tap, or the same sheet again
                messages.info(request, "Nothing new to add: every player is already there.")
                return redirect("console:players")
            if added:
                messages.success(
                    request,
                    f"Added {added} player{pluralize(added)}. "
                    "Confirm each one's eligibility before they join a roster.",
                )
                return redirect("console:players")
        sheet = sheet_import.preview(text)
    return render(request, "console/player_import.html", {"form": form, "sheet": sheet})


@login_required
def player_scan(request):
    """FR-51 (P5-34): scan ID cards with the phone camera, then add them all (any admin)."""
    require_admin(request.user)
    form = PlayerScanForm(request.POST or None, initial={"cards": "[]"})
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        result = _run(
            form,
            lambda: services.add_scanned_players(
                actor=request.user, cards=data["cards"], gender=data["gender"]
            ),
        )
        if result is not None:
            messages.success(request, _scan_message(result))
            return redirect("console:players")
    context = {"form": form, "class_codes": _class_codes()}
    return render(request, "console/player_scan.html", context)


def _class_codes() -> str:
    """What a card's Class line can end in, so the phone knows when it read it whole."""
    codes = Department.objects.values_list("short_code", flat=True)
    return ",".join([*codes, *id_card.GENERAL])


@login_required
@require_POST
def player_scan_check(request):
    """The checked list for the cards scanned so far (HTMX/fetch fragment, saves nothing)."""
    require_admin(request.user)
    form = PlayerScanForm(request.POST)
    rows = (
        id_card.check_batch(form.cleaned_data["cards"], form.cleaned_data["gender"])
        if form.is_valid()
        else []
    )
    return render(request, "console/_scan_list.html", _scan_list_context(rows))


def _scan_list_context(rows: list) -> dict:
    counts = {"confirmed": 0, "waiting": 0, "confirm": 0, "already": 0, "ask": 0, "problem": 0}
    for row in rows:
        if row.status == id_card.NEW:
            counts["confirmed" if row.card.confirm else "waiting"] += 1
        else:
            counts[row.status] += 1
    to_save = counts["confirmed"] + counts["waiting"] + counts["confirm"]
    return {
        "rows": rows,
        "counts": counts,
        "can_add": bool(to_save) and not counts["problem"] and not counts["ask"],
        "departments": Department.objects.all() if rows else [],
        "to_save": to_save,
    }


def _scan_message(result: dict[str, int]) -> str:
    added, confirmed, waiting = result["added"], result["confirmed"], result["waiting"]
    if not added and not confirmed:
        return "Nothing new to add: every card was already there."
    parts = [f"Added {added} player{pluralize(added)}"] if added else []
    if confirmed:
        parts.append(f"{confirmed} confirmed by ID scan")
    message = ", ".join(parts) + "."
    if waiting:
        message += f" {waiting} need{pluralize(waiting, 's,')} a College Admin to check the card."
    return message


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
    return redirect(_back_to_player_list(request.POST.get("back", ""), player))


LIST_PARAMS = ("q", "department", "page")


def _back_to_player_list(back: str, player: Player) -> str:
    """
    The list the admin confirmed from (same search, department and page), scrolled
    to the player's row, so several players can be confirmed in a row. Only the
    list's own query parameters are kept, and the path is fixed: `back` can't send
    the admin anywhere else.
    """
    asked = QueryDict(back)
    kept = urlencode([(key, asked[key]) for key in LIST_PARAMS if asked.get(key)])
    return f"{reverse('console:players')}{'?' + kept if kept else ''}#player-{player.pk}"


# ── Event workspace and rosters (API_SPEC §5.4: College Admin or assigned Sport Admin) ──

ROSTER_RESULTS = 15


@login_required
def event_workspace(request, pk):
    event = get_object_or_404(Event.objects.select_related("sport"), pk=pk)
    require_event_permission(request.user, event)
    return _render_workspace(request, event, AddTeamForm())


def _render_workspace(request, event, form, status=200):
    teams = (
        event.teams.select_related("department")
        .annotate(players=Count("roster"))
        .order_by("department__short_code", "entry_number")
    )
    return render(
        request,
        "console/event_workspace.html",
        {"event": event, "teams": teams, "form": form},
        status=status,
    )


@login_required
@require_POST
def team_add(request, pk):
    event = get_object_or_404(Event.objects.select_related("sport"), pk=pk)
    require_event_permission(request.user, event)
    form = AddTeamForm(request.POST)
    if form.is_valid():
        department = form.cleaned_data["department"]
        team = _run(
            form,
            lambda: services.create_team(actor=request.user, event=event, department=department),
        )
        if team:
            messages.success(request, f"Entered {team.label} in {event}.")
            return redirect("console:event_workspace", pk=event.pk)
    return _render_workspace(request, event, form)


@login_required
@require_POST
def team_delete(request, pk):
    team = get_object_or_404(Team.objects.select_related("event__sport", "department"), pk=pk)
    event = team.event
    _run_or_message(
        request,
        lambda: services.delete_team(actor=request.user, team=team),
        f"Removed {team.label} from {event}.",
    )
    return redirect("console:event_workspace", pk=event.pk)


@login_required
def roster(request, pk):
    team = _team_or_404(pk)
    require_event_permission(request.user, team.event)
    return _render_roster(request, team)


@login_required
@require_POST
def roster_add(request, pk):
    team = _team_or_404(pk)
    require_event_permission(request.user, team.event)
    form = AddToRosterForm(request.POST)
    if form.is_valid():
        data = form.cleaned_data
        entry = _run(
            form,
            lambda: services.add_player(
                actor=request.user,
                team=team,
                player=data["player"],
                jersey_number=data["jersey_number"],
                is_captain=data["is_captain"],
                reason=data["reason"],
            ),
        )
        if entry:
            messages.success(request, f"Added {entry.player.full_name} to {team.label}.")
            return redirect("console:roster", pk=team.pk)
    return _render_roster(request, team, failed=form)


def _edit_form(entry: RosterEntry, data=None) -> EditRosterEntryForm:
    return EditRosterEntryForm(
        data,
        initial={"jersey_number": entry.jersey_number, "is_captain": entry.is_captain},
        auto_id=f"entry-{entry.pk}-%s",  # one form per row: every id has to differ
    )


@login_required
@require_POST
def roster_edit(request, pk):
    """P5-42: a refused number or captain shows the roster with that player's form open."""
    entry = get_object_or_404(RosterEntry.objects.select_related("player"), pk=pk)
    team = _team_or_404(entry.team_id)
    require_event_permission(request.user, team.event)
    form = _edit_form(entry, request.POST)
    if form.is_valid() and _run(
        form,
        lambda: services.edit_roster_entry(actor=request.user, entry=entry, **form.cleaned_data),
    ):
        messages.success(request, f"Saved {entry.player.full_name}'s jersey and captain.")
        return redirect("console:roster", pk=team.pk)
    if form.non_field_errors():  # locked, or just removed: that row's form isn't on the page
        messages.error(request, " ".join(form.non_field_errors()))
        return redirect("console:roster", pk=team.pk)
    return _render_roster(request, team, editing=(entry.pk, form))


@login_required
@require_POST
def roster_remove(request, pk):
    entry = get_object_or_404(
        RosterEntry.objects.select_related("team__event", "player", "event"), pk=pk
    )
    _run_or_message(  # a Sport Admin on a locked roster gets 403 (PermissionDenied)
        request,
        lambda: services.remove_player(
            actor=request.user, entry=entry, reason=request.POST.get("reason", "")
        ),
        f"Removed {entry.player.full_name} from {entry.team.label}.",
    )
    return redirect("console:roster", pk=entry.team_id)


def _team_or_404(pk) -> Team:
    return get_object_or_404(Team.objects.select_related("event__sport", "department"), pk=pk)


def _render_roster(request, team, failed=None, editing=None):
    """
    The roster plus a player search. `failed` is an AddToRosterForm whose errors to show,
    `editing` an (entry id, EditRosterEntryForm) refused in the same way.
    """
    event = team.event
    entries = list(
        team.roster.select_related("player").order_by("jersey_number", "player__full_name")
    )
    for entry in entries:
        entry.editing = editing is not None and editing[0] == entry.pk
        entry.edit_form = editing[1] if entry.editing else _edit_form(entry)
    in_event = dict(RosterEntry.objects.filter(event=event).values_list("player_id", "team_id"))

    q = request.GET.get("q", "").strip()
    if failed is not None and not q:
        q = request.POST.get("q", "").strip()
    q = q.replace("\x00", "")  # PostgreSQL refuses a NUL character (P7-03)
    found = Player.objects.select_related("department")
    if q:
        found = found.filter(Q(full_name__icontains=q) | Q(roll_number__istartswith=q))
    else:  # before a search: likely candidates for this entry
        found = found.filter(department=team.department, gender=event.gender).exclude(
            pk__in=in_event.keys()
        )

    results = []
    for player in found[:ROSTER_RESULTS]:
        failed_here = failed is not None and failed.data.get("player") == str(player.pk)
        form = failed if failed_here else AddToRosterForm(initial={"player": player})
        form.auto_id = f"id_{player.pk}_%s"  # one form per row: each label needs its own input
        results.append(
            {
                "player": player,
                "blocked": _why_not(team, event, player, in_event),
                "form": form,
            }
        )
    general_error = failed is not None and not any(
        failed.data.get("player") == str(r["player"].pk) for r in results
    )
    locked = event_is_completed(event)  # BR-16
    return render(
        request,
        "console/roster.html",
        {
            "locked": locked,
            "can_override": locked and is_college_admin(request.user),
            "team": team,
            "event": event,
            "entries": entries,
            "results": results,
            "q": q,
            "is_team_event": event.entry_kind == EntryKind.TEAM,
            "failed": failed if general_error else None,
        },
    )


def _why_not(team, event, player, in_event) -> str:
    """A hint shown before adding; services.add_player still enforces every rule."""
    if in_event.get(player.pk) == team.pk:
        return "On this roster"
    if player.pk in in_event:
        return "Already in this event"
    if player.department_id != team.department_id:
        return "Other department"
    if player.gender != event.gender:
        return f"{player.get_gender_display()}'s category"
    if not player.eligibility_confirmed:
        return "Eligibility not confirmed"
    return ""


class MonitoringTestError(RuntimeError):
    """Raised on purpose by test_error, so its Sentry issue is easy to recognise."""


@login_required
def test_error(request):
    """
    P9-02: a deliberate error, to check that errors reach Sentry (docs/runbooks/monitoring.md).
    College Admins only; it changes nothing and shows the normal error page.
    """
    require_college_admin(request.user)
    raise MonitoringTestError("Deliberate test error from /console/system/test-error/ (P9-02)")
