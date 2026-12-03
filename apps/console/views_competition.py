"""
Console screens for groups, tables and fixtures (API_SPEC §5.4, P5-07, P5-09).

Same pattern as views.py: check the event permission so GET pages 403 too,
validate a form, call a competition service with actor=request.user, redirect.
"""

import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from apps.accounts.permissions import require_event_permission
from apps.competition import events, results, services, standings
from apps.competition.models import Group, Match, PlayerEvent
from apps.meet.models import Event, Format, Player, StatType, Team

from .forms import (
    DeciderForm,
    GroupEntriesForm,
    GroupForm,
    MatchForm,
    RescheduleForm,
    ResultForm,
)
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
        has_fixtures = group.matches.exists()
        cards.append(
            {
                "group": group,
                "form": failed_form if failed_here else GroupEntriesForm(group=group),
                "has_fixtures": has_fixtures,
                "standings": _standings(standings.group_table(group), (event.qualifiers_per_group,))
                if has_fixtures
                else None,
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


# ── Tables and deciders (P5-09) ──────────────────────────────────────────────


def _standings(table: standings.Table, lines: tuple[int, ...]) -> dict:
    """What a table card shows: rows, who is through, and a decider form when level."""
    places = max(lines)
    settled = table.finished and not any(table.needs_decider(line) for line in lines)
    level = services.level_on_a_line(table, lines) if table.finished else []
    return {
        "table": table,
        "places": places,
        "through": {row.team.pk for row in table.rows[:places]} if settled else set(),
        "settled": settled,
        "needs_decider": table.finished and not settled,
        "decider_form": DeciderForm(rows=level) if level else None,
    }


@login_required
@require_POST
def table_decider(request, pk):
    """BR-28: record the decider between entries level on a qualifying line."""
    event = _event_or_404(request, pk)
    if event.format == Format.LEAGUE:
        table, lines = standings.league_table(event), standings.LEAGUE_LINES
        back = redirect("console:event_fixtures", pk=event.pk)
    else:
        group_id = request.POST.get("group", "")
        group = get_object_or_404(event.groups, pk=group_id if group_id.isdigit() else 0)
        table, lines = standings.group_table(group), (event.qualifiers_per_group,)
        back = redirect("console:event_groups", pk=event.pk)

    level = services.level_on_a_line(table, lines)
    form = DeciderForm(request.POST, rows=level)
    if not level:
        messages.error(request, "No entries are level on a qualifying line any more.")
    elif not form.is_valid():
        messages.error(request, " ".join(form.non_field_errors()) or "Pick a place for each entry.")
    else:
        _run_or_message(
            request,
            lambda: services.record_table_decider(actor=request.user, teams=form.ordered_teams()),
            "Decider recorded: "
            + ", ".join(f"{n}. {t.label}" for n, t in enumerate(form.ordered_teams(), 1))
            + ".",
        )
    return back


# ── Fixtures ─────────────────────────────────────────────────────────────────


@login_required
def event_fixtures(request, pk):
    event = _event_or_404(request, pk)
    return _render_fixtures(request, event, MatchForm(event=event))


def _render_fixtures(request, event, form):
    matches = event.matches.select_related(
        "group", "home_team__department", "away_team__department", "winner"
    )
    league = (
        _standings(standings.league_table(event), standings.LEAGUE_LINES)
        if event.format == Format.LEAGUE
        else None
    )
    return render(
        request,
        "console/event_fixtures.html",
        {"event": event, "tab": "fixtures", "matches": matches, "form": form, "league": league},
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


# ── Results (P5-08, API_SPEC §5.5) ───────────────────────────────────────────


def _match_or_404(request, pk) -> Match:
    match = get_object_or_404(_matches().select_related("winner", "group"), pk=pk)
    require_event_permission(request.user, match.event)
    return match


def _picked_team(request, match):
    """The team a winner radio button names, or None."""
    teams = {str(match.home_team_id): match.home_team, str(match.away_team_id): match.away_team}
    return teams.get(request.POST.get("winner", ""))


def _back_to_match(match):
    return redirect("console:match_score", pk=match.pk)


@login_required
def match_score(request, pk):
    """The phone screen for one match: start, score, finish, walkover."""
    match = _match_or_404(request, pk)
    decider = results.decider_for(match)
    by_events = results.scores_by_events(match.event.sport)
    return render(
        request,
        "console/match_score.html",
        {
            "match": match,
            "event": match.event,
            "sport": match.event.sport,
            "manual_score": not by_events,
            "event_columns": _event_columns(match) if by_events else None,
            "timeline": _timeline(match) if by_events else None,
            "decider_label": match.DecidedBy(decider).label if decider else "",
            "show_tiebreak": decider in results.SCORED_DECIDERS and results.needs_decider(match),
            "pick_winner": results.winner_is_picked(match),
            "walkover_kinds": [
                (Match.ResultType.WALKOVER, "Walkover (opponent didn't turn up)"),
                (Match.ResultType.DISQUALIFIED, "Disqualification"),
            ],
        },
    )


@login_required
@require_POST
def match_start(request, pk):
    match = _match_or_404(request, pk)
    _run_or_message(
        request, lambda: results.start_match(actor=request.user, match=match), "Match started."
    )
    return _back_to_match(match)


@login_required
@require_POST
def match_undo_start(request, pk):
    match = _match_or_404(request, pk)
    _run_or_message(
        request,
        lambda: results.undo_start(actor=request.user, match=match),
        "Back to scheduled.",
    )
    return _back_to_match(match)


@login_required
@require_POST
def match_adjust(request, pk):
    """One +1 / -1 tap. No success message: the new score is the feedback."""
    match = _match_or_404(request, pk)
    try:
        delta = int(request.POST.get("delta", ""))
    except ValueError:
        delta = 0  # the service refuses it
    try:
        results.adjust_score(
            actor=request.user,
            match=match,
            side=request.POST.get("side", ""),
            field=request.POST.get("field", ""),
            delta=delta,
        )
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    return _back_to_match(match)


@login_required
@require_POST
def match_finish(request, pk):
    match = _match_or_404(request, pk)
    winner = _picked_team(request, match)
    _run_or_message(
        request,
        lambda: results.finish_match(actor=request.user, match=match, winner=winner),
        "Match finished.",
    )
    return _back_to_match(match)


@login_required
@require_POST
def match_walkover(request, pk):
    match = _match_or_404(request, pk)
    winner = _picked_team(request, match)
    if winner is None:
        messages.error(request, "Pick the entry that goes through.")
        return _back_to_match(match)
    _run_or_message(
        request,
        lambda: results.record_walkover(
            actor=request.user,
            match=match,
            winner=winner,
            result_type=request.POST.get("result_type", ""),
        ),
        f"Recorded: {winner.label} goes through.",
    )
    return _back_to_match(match)


@login_required
def match_result(request, pk):
    """FR-28: correct a completed result."""
    match = _match_or_404(request, pk)
    form = ResultForm(request.POST or None, match=match)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        winner_pk = data.get("winner")
        winner = next((t for t in (match.home_team, match.away_team) if t.pk == winner_pk), None)
        saved = _run(
            form,
            lambda: results.correct_result(
                actor=request.user,
                match=match,
                home_score=data["home_score"],
                away_score=data["away_score"],
                home_tiebreak=data.get("home_tiebreak"),
                away_tiebreak=data.get("away_tiebreak"),
                winner=winner,
            ),
        )
        if saved:
            messages.success(request, "Result corrected.")
            return _back_to_match(match)
    return render(
        request,
        "console/match_result.html",
        {"match": match, "event": match.event, "form": form},
    )


# ── Player events and live scoring (P5-11b, API_SPEC §5.5) ───────────────────
# Each button sits under the team whose score it changes (an own goal under the
# team that gains it, a wicket under the batting side); the event itself is
# recorded for the player's team, and part A's effect rules do the rest.


def _other(match, team):
    return match.away_team if team.pk == match.home_team_id else match.home_team


def _event_columns(match) -> list[dict]:
    """For each side: its score buttons and its 'more stats' buttons."""
    columns = []
    for team in (match.home_team, match.away_team):
        scoring, more = [], []
        for stat_type in match.event.sport.stat_types.all():
            opponent_effect = stat_type.effect_side == StatType.EffectSide.OPPONENT
            recorded_for = _other(match, team) if opponent_effect else team
            label = stat_type.label + (f" · by {recorded_for.label}" if opponent_effect else "")
            button = {
                "stat_type": stat_type,
                "team": recorded_for,
                "label": label,
                # Team runs and extras need no player: one tap per value, each
                # form with its own one-time key so a double tap counts once.
                "values": [
                    (value, uuid.uuid4())
                    for value in range(stat_type.value_min, stat_type.value_max + 1)
                ]
                if stat_type.player_rule == StatType.PlayerRule.NONE
                else None,
            }
            (scoring if stat_type.changes_score else more).append(button)
        columns.append({"team": team, "scoring": scoring, "more": more})
    return columns


def _timeline(match) -> list[dict]:
    rows = match.events.select_related(
        "stat_type", "player", "team__department", "team__event"
    ).order_by("-created_at", "-pk")
    return [{"event": event, "text": events.describe(event)} for event in rows]


def _picked_event_parts(match, team_id, stat_type_id) -> tuple[Team, StatType]:
    """The team and stat type a request names; 404 unless they fit this match."""
    teams = {str(match.home_team_id): match.home_team, str(match.away_team_id): match.away_team}
    team = teams.get(str(team_id))
    if team is None or not str(stat_type_id).isdigit():
        raise Http404("No such team or event type in this match.")
    stat_type = get_object_or_404(StatType, pk=stat_type_id, sport=match.event.sport)
    return team, stat_type


@login_required
def event_new(request, pk):
    """The player picker for one event type and team (FR-32)."""
    match = _match_or_404(request, pk)
    team, stat_type = _picked_event_parts(
        match, request.GET.get("team", ""), request.GET.get("type", "")
    )
    if stat_type.player_rule == StatType.PlayerRule.NONE:
        raise Http404("Team runs and extras are recorded from the match screen.")
    if match.status == Match.Status.SCHEDULED:
        messages.error(request, "Start the match before recording events.")
        return _back_to_match(match)
    if match.result_type != Match.ResultType.PLAYED:
        messages.error(
            request, f"This match was a {match.get_result_type_display().lower()}: no events."
        )
        return _back_to_match(match)

    change = events.effect(match, stat_type, team.pk, 1)
    gains = None
    if change:
        gains = match.home_team if change[0].startswith("home") else match.away_team
    roster = team.roster.select_related("player").order_by("jersey_number", "player__full_name")
    return render(
        request,
        "console/event_new.html",
        {
            "match": match,
            "event": match.event,
            "stat_type": stat_type,
            "team": team,
            "gains": gains,
            "roster": roster,
            "optional": stat_type.player_rule == StatType.PlayerRule.OPTIONAL,
            "is_runs": stat_type.code == events.RUNS,
            "multiplier": [n for n in range(stat_type.value_min, stat_type.value_max + 1)]
            if stat_type.value_max > 1 and stat_type.code != events.RUNS
            else None,
            "time_field": "over_number" if match.event.sport.uses_wickets else "minute",
            "request_key": uuid.uuid4(),
        },
    )


def _uuid_or_none(raw: str):
    try:
        return uuid.UUID(raw)
    except TypeError, ValueError:
        return None


def _int_or_none(raw: str) -> int | None:
    raw = (raw or "").strip()
    return int(raw) if raw.isdigit() else None


@login_required
@require_POST
def event_record(request, pk):
    """Record one player event; errors come back as a message (FR-32, FR-33)."""
    match = _match_or_404(request, pk)
    team, stat_type = _picked_event_parts(
        match, request.POST.get("team", ""), request.POST.get("stat_type", "")
    )
    raw_player = request.POST.get("player", "none")
    player = None
    if raw_player != "none":
        if not raw_player.isdigit():
            raise Http404("No such player.")
        player = get_object_or_404(Player, pk=raw_player)
    value = _int_or_none(request.POST.get("value", "")) if "value" in request.POST else 1
    was_completed = match.status == Match.Status.COMPLETED
    try:
        if value is None:
            raise ValidationError({"value": "Enter a number."})
        recorded = events.record_event(
            actor=request.user,
            match=match,
            stat_type=stat_type,
            team=team,
            player=player,
            value=value,
            minute=_int_or_none(request.POST.get("minute", "")),
            over_number=_int_or_none(request.POST.get("over_number", "")),
            request_key=_uuid_or_none(request.POST.get("request_key", "")),
        )
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
        if stat_type.player_rule == StatType.PlayerRule.NONE:
            return _back_to_match(match)
        query = urlencode({"team": team.pk, "type": stat_type.pk})
        return redirect(f"{reverse('console:event_new', args=[match.pk])}?{query}")
    if recorded.already_recorded:  # a double tap or a resubmitted form
        messages.info(request, f"Already recorded: {events.describe(recorded)}.")
    else:
        messages.success(request, f"Recorded: {events.describe(recorded)}.")
        _say_if_reopened(request, match, was_completed)
    return _back_to_match(match)


@login_required
@require_POST
def event_undo(request, pk):
    """Undo or delete one player event (FR-32, FR-33)."""
    event = (
        PlayerEvent.objects.select_related(
            "match", "stat_type", "player", "team__department", "team__event"
        )
        .filter(pk=pk)
        .first()
    )
    if event is None:  # a double tap on Undo: the first tap already removed it
        match_id = request.POST.get("match", "")
        if not match_id.isdigit():
            raise Http404("No such player event.")
        match = _match_or_404(request, match_id)
        messages.info(request, "Already removed.")
        return _back_to_match(match)
    match = _match_or_404(request, event.match_id)
    was_completed = match.status == Match.Status.COMPLETED
    text = events.describe(event)
    _run_or_message(
        request,
        lambda: events.delete_event(actor=request.user, event=event),
        f"Removed: {text}.",
    )
    _say_if_reopened(request, match, was_completed)
    return _back_to_match(match)


def _say_if_reopened(request, match, was_completed: bool) -> None:
    """A correction that left a knockout level sent the match back to live."""
    match.refresh_from_db(fields=["status"])
    if was_completed and match.status == Match.Status.LIVE:
        messages.warning(request, events.reopened_for_decider(match))
