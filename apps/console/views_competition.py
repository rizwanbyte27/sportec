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
from django.utils import timezone
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from apps.accounts.permissions import require_event_permission
from apps.competition import (
    clock,
    cricket,
    events,
    results,
    services,
    sets,
    squads,
    standings,
    subs,
    together,
)
from apps.competition.models import Group, Match, PlayerEvent, Substitution
from apps.meet.models import Clock, Event, Format, Player, RosterEntry, StatType, Team
from config.numbers import whole_number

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
    """The shared table summary, plus a decider form when entries are level on a line."""
    level = services.level_on_a_line(table, lines) if table.finished else []
    return vars(standings.summarise(table, lines)) | {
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
        group = get_object_or_404(event.groups, pk=whole_number(request.POST.get("group")))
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


def _picked_team_named(request, match, field: str):
    """The match's team a POST field names; 404 for anything else."""
    team = {str(match.home_team_id): match.home_team, str(match.away_team_id): match.away_team}.get(
        request.POST.get(field, "")
    )
    if team is None:
        raise Http404("No such team in this match.")
    return team


def _picked_team(request, match):
    """The team a winner radio button names, or None."""
    teams = {str(match.home_team_id): match.home_team, str(match.away_team_id): match.away_team}
    return teams.get(request.POST.get("winner", ""))


def _back_to_match(match, panel: str = ""):
    """
    Back to the match screen (PRG). After a save it opens at the top, where the
    message and the new score are both in view; after a refusal it re-opens and
    scrolls to the panel that failed.
    """
    url = reverse("console:match_score", args=[match.pk])
    if panel:
        return redirect(f"{url}?{urlencode({'open': panel})}#{panel}")
    return redirect(url)


SCORE_PANEL = "score-{field}"  # the manual score and decider-score panels
SET_END_PANEL = "set-end"
SQUAD_PANEL = "squad-{team}"
SUB_PANEL = "sub-{team}"
CLOCK_BUTTONS = {
    # period: buttons as (action, label, primary), running / paused
    "": [("start", "Start the clock", True)],
    "BREAK": [
        ("second_half", "Start second half", True),
        ("back_to_first", "Back to first half", False),
    ],
    "FULL_TIME": [("back_to_second", "Back to second half", False)],
    # P5-24 (BR-40): extra time
    "ET_BREAK": [
        ("et_second_half", "Start 2nd half of extra time", True),
        ("back_to_et_first", "Back to 1st half of extra time", False),
    ],
    "ET_END": [("back_to_et_second", "Back to 2nd half of extra time", False)],
}
CLOCK_LABEL_PAIRS = 10  # characters: longer clock labels get a full-width button each
# The button that ends each half, and (extra time) a way back from a mis-tap.
HALF_ENDS = {
    "FIRST_HALF": ("end_half", "End half"),
    "SECOND_HALF": ("full_time", "Full time"),
    "ET_FIRST": ("end_et_half", "End half"),
    "ET_SECOND": ("end_extra_time", "End extra time"),
}


def _clock_context(match) -> dict | None:
    """P5-22: the clock card for a live football or kabaddi match (BR-36)."""
    if match.status != Match.Status.LIVE or not clock.has_clock(match):
        return None
    face = clock.face(match)
    if face.period in clock.HALVES:
        action, ending = HALF_ENDS[face.period]
        toggle = ("pause", "Pause", False) if face.running else ("resume", "Resume", True)
        buttons = [toggle, (action, ending, not face.running)]
        if face.period == "ET_FIRST":
            buttons.append(("back_to_full_time", "Back to full time", False))
    else:
        buttons = list(CLOCK_BUTTONS.get(face.period, []))
        if clock.can_go_to_extra_time(match):  # P5-24: beside the penalties panel
            buttons.insert(0, ("extra_time", "Extra time", True))
    return {
        "face": face,
        "buttons": buttons,
        # Long labels ("Start second half") stack full width: side by side they broke
        # onto three lines on a 320 px phone. Short pairs (Pause | Full time) stay paired.
        "stack": any(len(label) > CLOCK_LABEL_PAIRS for _, label, _ in buttons),
        "halves": list(clock.HALVES),
        "server_ms": int(timezone.now().timestamp() * 1000),
    }


CRICKET_PANELS = {
    "toss": "ck-toss",
    "innings": "ck-innings",
    cricket.BAT: "ck-runs",
    cricket.WIDE: "ck-extras",
    cricket.NO_BALL: "ck-extras",
    cricket.BYE: "ck-extras",
    cricket.LEG_BYE: "ck-extras",
    cricket.WICKET: "ck-wicket",
    cricket.SWAP: "ck-swap",
    "end": "ck-end",
}
BALL_CODES = {cricket.BAT, *cricket.EXTRAS, cricket.WICKET, cricket.SWAP}
EXTRA_CHOICES = [
    (cricket.WIDE, "Wide"),
    (cricket.NO_BALL, "No-ball"),
    (cricket.BYE, "Bye"),
    (cricket.LEG_BYE, "Leg-bye"),
]


def _cricket_context(match) -> dict | None:
    """
    P5-21b: the cricket screen for a match under the P5-21 rules (scheduled, or
    started with its overs copied). A cricket match live from before keeps the
    general panels. Everything shown is replayed from the innings (cricket.state).
    """
    if not cricket.is_cricket(match) or match.result_type != Match.ResultType.PLAYED:
        return None
    if match.status != Match.Status.SCHEDULED and match.overs_per_innings is None:
        return None
    ctx = {
        "teams": [match.home_team, match.away_team],
        "choices": Match._meta.get_field("toss_choice").choices,
        "batting_first": cricket.batting_first(match),
        "innings": [],
    }
    if match.status == Match.Status.SCHEDULED:
        return ctx
    ctx["innings"] = cricket.cards(match)
    if match.status != Match.Status.LIVE:
        return ctx  # finished: the scorecards only
    current = ctx["innings"][-1]["state"] if ctx["innings"] else None
    ctx["current"] = current if current is not None and not current.is_over else None
    ctx["can_finish"] = current is not None and current.innings.number == 2 and current.is_over
    if current is None or (current.is_over and current.innings.number == 1):
        batting = (
            ctx["batting_first"] if current is None else cricket.other(match, current.batting_team)
        )
        ctx["open"] = {
            "number": 1 if current is None else 2,
            "team": batting,
            "batters": cricket.starters(match, batting),
            "bowlers": cricket.starters(match, cricket.other(match, batting)),
            "target": None if current is None else current.runs + 1,
        }
    if ctx["current"] is not None:
        st = ctx["current"]
        batters = {line.entry.pk: line for line in ctx["innings"][-1]["batting"]}
        team_starters = cricket.starters(match, st.batting_team)
        ctx["striker"] = batters.get(st.striker.pk) if st.striker else None
        ctx["non_striker"] = batters.get(st.non_striker.pk) if st.non_striker else None
        ctx["waiting"] = [e for e in team_starters if e.pk not in st.batted]
        ctx["last_wicket"] = st.wickets + 1 >= max(len(team_starters), match.event.squad_min) - 1
        # P5-26: each with their overs so far; at the limit = shown but can't be picked.
        bowled, limit = cricket.overs_by(st.innings), match.max_overs_per_bowler
        ctx["bowlers"] = [
            {
                "entry": entry,
                "overs": bowled.get(entry.pk, 0),
                "limit": limit,
                "full": limit is not None and bowled.get(entry.pk, 0) >= limit,
            }
            for entry in cricket.starters(match, cricket.other(match, st.batting_team))
        ]
        ctx["last_over"] = st.overs_done + 1 >= match.overs_per_innings
        ctx["need"] = st.target - st.runs if st.target else None
        ctx["runs"] = [0, 1, 2, 3, 4, 5, 6]  # 0: a dot ball (P5-29)
        ctx["extra_choices"] = EXTRA_CHOICES
        ctx["extra_values"] = [1, 2, 3, 4, 5]
        ctx["keys"] = {name: uuid.uuid4() for name in ("runs", "extras", "wicket", "swap")}
    ctx["undo"] = cricket.describe_last(match)
    ctx["undo_token"] = cricket.undo_token(match)
    return ctx


PICKS = (("out", "Out"), (squads.BENCH, "Bench"), (squads.STARTER, "Start"))


def _setup_steps(match, squad_forms, cricket_ctx) -> dict | None:
    """
    Before Start, where the admin is in setting the match up: "Step 2 of 3: Toss".
    Squads (team events), the toss (cricket), then Start. Nothing to show when Start is
    the only step (a singles match).
    """
    if match.status != Match.Status.SCHEDULED or match.result_type != Match.ResultType.PLAYED:
        return None
    steps = []
    if squad_forms:
        steps.append(("Squads", all(form["is_saved"] for form in squad_forms)))
    if cricket_ctx is not None:
        steps.append(("Toss", match.toss_winner_id is not None))
    if not steps:
        return None
    steps.append(("Start", False))
    current = next(i for i, (_, done) in enumerate(steps) if not done)
    return {
        "number": current + 1,
        "total": len(steps),
        "name": steps[current][0],
        "steps": [
            {"name": name, "done": done, "current": i == current}
            for i, (name, done) in enumerate(steps)
        ],
    }


def _squad_forms(match) -> list[dict] | None:
    """
    P5-20: one squad form per team, for a team event that is scheduled or live.
    Each roster player starts as last saved (or as in the team's last match), else
    on the bench, so the admin mostly picks the starters.
    """
    if not squads.is_team_event(match) or match.result_type != Match.ResultType.PLAYED:
        return None
    if match.status == Match.Status.COMPLETED:
        return None
    forms = []
    for team in (match.home_team, match.away_team):
        saved = squads.picks(match, team)
        roster = team.roster.select_related("player").order_by("jersey_number", "player__full_name")
        rows = [
            (entry, saved.get(entry.pk, squads.BENCH if not saved else "out")) for entry in roster
        ]
        forms.append(
            {
                "team": team,
                "id": SQUAD_PANEL.format(team=team.pk),
                "rows": rows,
                "starters": sum(pick == squads.STARTER for _, pick in rows),
                "is_saved": match.squad.filter(roster_entry__team=team).exists(),
            }
        )
    return forms


def _set_context(match) -> dict:
    """The set sports' screen (P5-19): the set being played, past sets, what Undo removes."""
    lines = sets.lines(match)
    current = next((line for line in lines if line.is_open), None)
    leader = None
    if current is not None and current.home != current.away:
        leader = match.home_team if current.home > current.away else match.away_team
    return {
        "on_points": match.event.sport.scoring == "SET_POINTS",
        "best_of": results.best_of(match),
        "to_win": results.sets_to_win(match),
        "decided": sets.is_decided(match),
        "current": current,
        "leader": leader,
        "past": [line for line in lines if not line.is_open],
        "undo": sets.describe_last(match) if match.status == Match.Status.LIVE else "",
        "undo_token": sets.undo_token(match) if match.status == Match.Status.LIVE else "",
        # One key per rendered tile: a double tap on +1 counts once.
        "keys": {"home": uuid.uuid4(), "away": uuid.uuid4()},
        "sides": [(match.home_team, "home"), (match.away_team, "away")],
    }


def _open_panel(
    request,
    match,
    columns,
    by_events: bool,
    show_tiebreak: bool,
    squad_forms=None,
    cricket_ctx=None,
) -> str:
    """
    The panel a refusal asked to re-open (`?open=`), if this page shows it. Its
    reason is then shown inside it instead of at the top; a panel that isn't on
    the page (the match isn't live any more, or was a walkover) leaves the
    reason at the top, so it is never lost.
    """
    wanted = request.GET.get("open", "")
    shown = {form["id"] for form in squad_forms or ()}
    if cricket_ctx is not None:
        shown.update(CRICKET_PANELS.values())
    for column in columns or ():
        if column.get("sub"):
            shown.add(column["sub"]["id"])
    if match.status == Match.Status.LIVE:
        if match.event.sport.uses_sets:
            shown.add(SET_END_PANEL)
        elif not by_events:
            shown.add(SCORE_PANEL.format(field="score"))
        if show_tiebreak:
            shown.add(SCORE_PANEL.format(field="tiebreak"))
    events_shown = match.status == Match.Status.LIVE or (
        match.status == Match.Status.COMPLETED and match.result_type == Match.ResultType.PLAYED
    )
    if columns and events_shown:
        shown.update(p["id"] for c in columns for p in c["scoring"] + c["more"])
    return wanted if wanted in shown else ""


def _score_changes(match, field: str) -> list[tuple[str, str]]:
    """The choices of a manual score panel: +1 or −1 for either side (BR-30)."""
    teams = (("home", match.home_team.label), ("away", match.away_team.label))
    return [
        (f"{side}:{delta}", f"{sign}1 {label}")
        for delta, sign in ((1, "+"), (-1, "−"))
        for side, label in teams
    ]


@login_required
def match_score(request, pk):
    """The phone screen for one match: start, score, finish, walkover."""
    match = _match_or_404(request, pk)
    seen = together.seen_token(match)  # first: anything saved while this page is built counts
    decider = results.decider_for(match)
    by_events = results.scores_by_events(match.event.sport)
    show_tiebreak = decider in results.SCORED_DECIDERS and results.penalties_due(match)
    columns = _event_columns(match) if by_events else None
    uses_sets = match.event.sport.uses_sets
    squad_forms = _squad_forms(match)
    cricket_ctx = _cricket_context(match)
    if cricket_ctx is not None:
        columns = None  # cricket balls go through the cricket panels (P5-21b)
    return render(
        request,
        "console/match_score.html",
        {
            "match": match,
            "seen": seen,
            "event": match.event,
            "sport": match.event.sport,
            "manual_score": not by_events and not uses_sets,
            "sets": _set_context(match) if uses_sets else None,
            "cricket": cricket_ctx,
            "clock": _clock_context(match),
            "squad_forms": squad_forms,
            "setup": _setup_steps(match, squad_forms, cricket_ctx),
            "picks": PICKS,
            "starters_needed": squads.starters_needed(match),
            "score_changes": _score_changes(match, "score"),
            "tiebreak_changes": _score_changes(match, "tiebreak"),
            "score_shown": results.score_token(match, "score"),
            "tiebreak_shown": results.score_token(match, "tiebreak"),
            "open_panel": _open_panel(
                request, match, columns, by_events, show_tiebreak, squad_forms, cricket_ctx
            ),
            "event_columns": columns,
            "timeline": _timeline(match) if by_events else None,
            "decider_label": match.DecidedBy(decider).label if decider else "",
            "tiebreak_title": f"Change the {match.DecidedBy(decider).label.lower()} score"
            if decider
            else "",
            "show_tiebreak": show_tiebreak,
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
    """
    One prepared +1 / −1, sent by Update score (BR-30). The panel sends `change`
    ("home:1", "away:-1"); `side` + `delta` are still accepted. No success
    message: the new score is the feedback.
    """
    match = _match_or_404(request, pk)
    field = request.POST.get("field", "")
    shown = request.POST.get("shown")  # the score the panel was showing
    side, _, raw_delta = request.POST.get("change", "").partition(":")
    if not side:
        side, raw_delta = request.POST.get("side", ""), request.POST.get("delta", "")
    if not side:  # Update score with nothing picked
        messages.error(request, "Pick a change first.")
        return _back_to_match(match, SCORE_PANEL.format(field=field))
    try:
        delta = int(raw_delta)
    except ValueError:
        delta = 0  # the service refuses it
    try:
        results.adjust_score(
            actor=request.user, match=match, side=side, field=field, delta=delta, expected=shown
        )
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
        return _back_to_match(match, SCORE_PANEL.format(field=field))
    return _back_to_match(match)


def _entry(request, field: str) -> RosterEntry | None:
    """A roster entry a POST field names; the cricket service checks it fits."""
    return RosterEntry.objects.filter(pk=whole_number(request.POST.get(field))).first()


def _cricket_call(request, match, panel: str, call, success: str = ""):
    """Run one cricket service call; on a refusal, back with that panel open."""
    try:
        result = call()
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
        return _back_to_match(match, panel)
    if success:
        messages.success(request, success.format(result=result))
    return _back_to_match(match)


@login_required
@require_POST
def cricket_toss(request, pk):
    """BR-43: who won the toss, and bat or bowl."""
    match = _match_or_404(request, pk)
    winner = _picked_team(request, match)
    if winner is None:
        messages.error(request, "Pick who won the toss.")
        return _back_to_match(match, CRICKET_PANELS["toss"])
    choice = request.POST.get("choice", "")
    return _cricket_call(
        request,
        match,
        CRICKET_PANELS["toss"],
        lambda: cricket.record_toss(actor=request.user, match=match, winner=winner, choice=choice),
        f"Toss: {winner.label} chose to {'bat' if choice == 'BAT' else 'bowl'}.",
    )


@login_required
@require_POST
def cricket_innings(request, pk):
    """BR-44: open an innings with its openers and first bowler."""
    match = _match_or_404(request, pk)
    return _cricket_call(
        request,
        match,
        CRICKET_PANELS["innings"],
        lambda: cricket.open_innings(
            actor=request.user,
            match=match,
            striker=_entry(request, "striker"),
            non_striker=_entry(request, "non_striker"),
            bowler=_entry(request, "bowler"),
        ),
        "Innings {result.number} under way.",
    )


@login_required
@require_POST
def cricket_ball(request, pk):
    """BR-45: one ball that counts, sent by its panel's Update score."""
    match = _match_or_404(request, pk)
    code = request.POST.get("code", "")
    if code not in BALL_CODES:
        raise Http404("No such ball.")
    value = whole_number(request.POST.get("value", ""))
    # P5-29: 0 is a dot ball, so only a missing or unreadable value means 1.
    return _ball(request, match, code, 1 if value is None else value)


def _ball(request, match, code, value):
    try:
        ball = cricket.record_ball(
            actor=request.user,
            match=match,
            code=code,
            value=value,
            out_end=request.POST.get("out_end", "STRIKER"),
            incoming=_entry(request, "incoming"),
            request_key=_uuid_or_none(request.POST.get("request_key", "")),
            seen=request.POST.get("seen"),
        )
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
        return _back_to_match(match, CRICKET_PANELS[code])
    if ball.already_recorded:
        messages.info(request, f"Already recorded: {events.describe(ball)}.")
    else:
        messages.success(request, f"Recorded: {events.describe(ball)}.")
    return _back_to_match(match)


@login_required
@require_POST
def cricket_end_over(request, pk):
    """BR-45: close the over; the next starts with the bowler picked."""
    match = _match_or_404(request, pk)
    return _cricket_call(
        request,
        match,
        CRICKET_PANELS["end"],
        lambda: cricket.end_over(
            actor=request.user,
            match=match,
            next_bowler=_entry(request, "next_bowler"),
            expected_over=whole_number(request.POST.get("over", "")),
        ),
        "Over {result.number} ended.",
    )


@login_required
@require_POST
def cricket_undo(request, pk):
    """BR-31: remove the newest ball, End over or innings opening."""
    match = _match_or_404(request, pk)
    try:
        removed = cricket.undo_last(
            actor=request.user, match=match, expected=request.POST.get("undo")
        )
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, f"Removed: {removed}.")
    return _back_to_match(match)


@login_required
@require_POST
def sub_record(request, pk):
    """P5-25, BR-38: one player off, one on, at a minute."""
    match = _match_or_404(request, pk)
    team = _picked_team_named(request, match, "team")
    try:
        sub = subs.record(
            actor=request.user,
            match=match,
            team=team,
            off=_entry(request, "off"),
            on=_entry(request, "on"),
            minute=whole_number(request.POST.get("minute", "")),
            added=whole_number(request.POST.get("added_minute", "")) or 0,
            request_key=_uuid_or_none(request.POST.get("request_key", "")),
            seen=request.POST.get("seen"),
        )
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
        return _back_to_match(match, SUB_PANEL.format(team=team.pk))
    if not sub.already_recorded:
        messages.success(request, f"Recorded: {subs.describe(sub)}.")
    return _back_to_match(match)


@login_required
@require_POST
def sub_delete(request, pk):
    """BR-41: undo the newest substitution, or delete an older one with nothing after it."""
    sub = (
        Substitution.objects.select_related(
            "player_on__player", "player_off__player", "team__department", "team__event"
        )
        .filter(pk=pk)
        .first()
    )
    if sub is None:  # a double tap: the first already removed it
        match_id = whole_number(request.POST.get("match"))
        if match_id is None:
            raise Http404("No such substitution.")
        match = _match_or_404(request, match_id)
        messages.info(request, "Already removed.")
        return _back_to_match(match)
    match = _match_or_404(request, sub.match_id)
    text = subs.describe(sub)
    _run_or_message(request, lambda: subs.delete(actor=request.user, sub=sub), f"Removed: {text}.")
    return _back_to_match(match)


@login_required
@require_POST
def clock_act(request, pk):
    """P5-22, BR-36: one clock button (start, pause, end half...)."""
    match = _match_or_404(request, pk)
    try:
        clock.act(
            actor=request.user,
            match=match,
            action=request.POST.get("action", ""),
            expected=request.POST.get("expected", ""),
        )
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    return _back_to_match(match)


@login_required
@require_POST
def squad_save(request, pk):
    """P5-20, BR-32: save one team's squad: each roster player Out, Bench or Start."""
    match = _match_or_404(request, pk)
    team = _picked_team_named(request, match, "team")
    starters, bench = [], []
    for key, pick in request.POST.items():
        entry_id = whole_number(key.removeprefix("pick-")) if key.startswith("pick-") else None
        if entry_id is None:
            continue
        if pick == squads.STARTER:
            starters.append(entry_id)
        elif pick == squads.BENCH:
            bench.append(entry_id)
    try:
        squads.save_squad(
            actor=request.user, match=match, team=team, starters=starters, bench=bench
        )
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
        return _back_to_match(match, SQUAD_PANEL.format(team=team.pk))
    messages.success(
        request, f"{team.label} squad saved: {len(starters)} starters, {len(bench)} on the bench."
    )
    return _back_to_match(match)


@login_required
@require_POST
def set_point(request, pk):
    """BR-50: one tap, one point. No message: the new score is the feedback."""
    match = _match_or_404(request, pk)
    team = _picked_team_named(request, match, "team")
    try:
        point = sets.add_point(
            actor=request.user,
            match=match,
            team=team,
            request_key=_uuid_or_none(request.POST.get("request_key", "")),
            seen=request.POST.get("seen"),
        )
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        if point.already_recorded:
            messages.info(request, "Already counted: that tap was sent twice.")
    return _back_to_match(match)


@login_required
@require_POST
def set_end(request, pk):
    """BR-50/51: close the set; on points its winner follows from them."""
    match = _match_or_404(request, pk)
    winner = _picked_team(request, match)
    try:
        ended = sets.end_set(
            actor=request.user,
            match=match,
            winner=winner,
            expected=whole_number(request.POST.get("set", "")),
        )
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
        return _back_to_match(match, SET_END_PANEL)
    messages.success(
        request, f"{sets.unit(match).capitalize()} {ended.number} to {ended.winner.label}."
    )
    return _back_to_match(match)


@login_required
@require_POST
def set_undo(request, pk):
    """BR-31: remove the newest point, or reopen the last set."""
    match = _match_or_404(request, pk)
    try:
        removed = sets.undo_last(actor=request.user, match=match, expected=request.POST.get("undo"))
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, f"Removed: {removed}.")
    return _back_to_match(match)


@login_required
@require_POST
def match_reopen(request, pk):
    """BR-52: a finished set match goes back to live to be corrected set by set."""
    match = _match_or_404(request, pk)
    _run_or_message(
        request,
        lambda: sets.reopen(actor=request.user, match=match),
        "Reopened: correct the sets with Undo and the point buttons, then finish it again.",
    )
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


# ── Player events and live scoring (P5-11b, P5-18, API_SPEC §5.5) ─────────────
# Each panel sits under the team whose score it changes (an own goal under the
# team that gains it, a wicket under the batting side); the event itself is
# recorded for the player's team, and the effect rules do the rest. A panel only
# prepares the entry: nothing is saved until Update score (BR-30).


def _other(match, team):
    return match.away_team if team.pk == match.home_team_id else match.home_team


def event_panel_id(stat_type_id: int, team_id: int) -> str:
    return f"ev-{stat_type_id}-{team_id}"


# P5-38: one glance tells the buttons apart. The goal is solid, the rarer goals are tinted
# and the cards wear their colour; the label still says which is which.
BUTTON_TONES = {
    "PENALTY_GOAL": "second",
    "OWN_GOAL": "second",
    events.YELLOW: "yellow",
    events.RED: "red",
}


def _event_columns(match) -> list[dict]:
    """For each side: its scoring panels and its 'more stats' panels."""
    # P5-20: the match's squad (starters first); the roster for a match from before squads.
    # P5-25: in football and kabaddi, only the players on the field now.
    on = subs.uses_subs(match)
    rosters = {
        team.pk: subs.on_field(match, team) if on else squads.players_for(match, team)
        for team in (match.home_team, match.away_team)
    }
    time_field = "over_number" if match.event.sport.uses_wickets else "minute"
    # P5-22, BR-37: filled in, editable before Update; clock.js freshens it when a panel opens.
    minute_now, added_now = clock.moment(match)
    has_added = match.event.sport.clock == Clock.UP  # P5-43, BR-58
    columns = []
    for team in (match.home_team, match.away_team):
        scoring, more = [], []
        for stat_type in match.event.sport.stat_types.all():
            if stat_type.code == events.ASSIST:
                continue  # P5-23: an assist is saved with its goal, not on its own
            opponent_effect = stat_type.effect_side == StatType.EffectSide.OPPONENT
            recorded_for = _other(match, team) if opponent_effect else team
            team_event = stat_type.player_rule == StatType.PlayerRule.NONE
            panel = {
                "id": event_panel_id(stat_type.pk, recorded_for.pk),
                "stat_type": stat_type,
                "team": recorded_for,
                "gains": team,  # the column it sits in: whose score it changes
                "label": stat_type.label
                + (f" · by {recorded_for.label}" if opponent_effect else ""),
                "tone": BUTTON_TONES.get(
                    stat_type.code, "main" if stat_type.changes_score else "plain"
                ),
                "roster": None if team_event else rosters[recorded_for.pk],
                "optional": stat_type.player_rule == StatType.PlayerRule.OPTIONAL,
                "values": list(range(stat_type.value_min, stat_type.value_max + 1))
                if stat_type.value_max > 1
                else None,
                "time_field": time_field,
                "minute_now": minute_now,
                "added_now": added_now,
                "has_added": has_added,
                "all_out": stat_type.code in events.ALL_OUT_WITH,  # BR-42
                "assist": stat_type.code in events.ASSIST_WITH,  # P5-23
                # One key per rendered form: a double tap on Update records once.
                "request_key": uuid.uuid4(),
            }
            # Cards sit with the main buttons (P5-23): they're needed fast in a match.
            main = stat_type.changes_score or stat_type.code in events.CARDS
            (scoring if main else more).append(panel)
        sub_panel = None
        if on:  # live, or a correction in a finished match (review fix)
            sub_panel = {
                "id": SUB_PANEL.format(team=team.pk),
                "off": rosters[team.pk],
                "on": subs.off_field(match, team),
                "minute_now": minute_now,
                "added_now": added_now,
                "has_added": has_added,
                "request_key": uuid.uuid4(),
            }
        columns.append({"team": team, "scoring": scoring, "more": more, "sub": sub_panel})
    return columns


def _timeline(match) -> list[dict]:
    """Events and (P5-25) substitutions, newest first, each with its Undo/Delete URL."""
    rows = [
        {
            "text": line["text"],
            "url": reverse("console:event_undo", args=[line["event"].pk]),
            "at": line["event"].created_at,
        }
        for line in _event_lines(match)
    ]
    for sub in match.substitutions.select_related(
        "player_on__player", "player_off__player", "team__department", "team__event"
    ):
        rows.append(
            {
                "text": subs.describe(sub),
                "url": reverse("console:sub_delete", args=[sub.pk]),
                "at": sub.created_at,
            }
        )
    return sorted(rows, key=lambda row: row["at"], reverse=True)


def _event_lines(match) -> list[dict]:
    # P5-22: an event saved with another (an All out with its raid) is part of that
    # line, not a line of its own, so Undo and Delete take both together.
    rows = (
        match.events.filter(linked_to__isnull=True)
        .select_related("stat_type", "player", "team__department", "team__event")
        .prefetch_related("linked__stat_type")
        .order_by("created_at", "pk")
    )
    # Worked out in recording order (a second yellow is marked), shown newest first.
    lines = events.timeline(rows)
    return [{"event": event, "text": text} for event, text in reversed(lines)]


def _picked_event_parts(match, team_id, stat_type_id) -> tuple[Team, StatType]:
    """The team and stat type a request names; 404 unless they fit this match."""
    teams = {str(match.home_team_id): match.home_team, str(match.away_team_id): match.away_team}
    team = teams.get(str(team_id))
    stat_type_id = whole_number(stat_type_id)
    if team is None or stat_type_id is None:
        raise Http404("No such team or event type in this match.")
    stat_type = get_object_or_404(StatType, pk=stat_type_id, sport=match.event.sport)
    return team, stat_type


def _assist(request):
    """P5-23: the "Assisted by" pick, or None (none picked, or "No assist")."""
    pk = whole_number(request.POST.get("assist"))
    return get_object_or_404(Player, pk=pk) if pk is not None else None


def _uuid_or_none(raw: str):
    try:
        return uuid.UUID(raw)
    except TypeError, ValueError:
        return None


@login_required
@require_POST
def event_record(request, pk):
    """Record one player event; errors come back as a message (FR-32, FR-33)."""
    match = _match_or_404(request, pk)
    team, stat_type = _picked_event_parts(
        match, request.POST.get("team", ""), request.POST.get("stat_type", "")
    )
    raw_player = request.POST.get("player", "")
    player = None
    if raw_player == "" and stat_type.player_rule != StatType.PlayerRule.NONE:
        messages.error(request, "Pick the player first (or Not sure).")
        return _back_to_match(match, event_panel_id(stat_type.pk, team.pk))
    if raw_player not in ("", "none"):
        player = get_object_or_404(Player, pk=whole_number(raw_player))
    value = whole_number(request.POST.get("value", "")) if "value" in request.POST else 1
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
            minute=whole_number(request.POST.get("minute", "")),
            added=whole_number(request.POST.get("added_minute", "")) or 0,
            over_number=whole_number(request.POST.get("over_number", "")),
            request_key=_uuid_or_none(request.POST.get("request_key", "")),
            seen=request.POST.get("seen"),
            all_out=request.POST.get("all_out") == "1",
            assist=_assist(request),
        )
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
        return _back_to_match(match, event_panel_id(stat_type.pk, team.pk))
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
        match_id = whole_number(request.POST.get("match"))
        if match_id is None:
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
