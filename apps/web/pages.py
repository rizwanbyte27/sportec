"""
The data behind the public pages (P5-13). Views stay thin; this module reads.

Nothing here is per-visitor: every page is the same for everyone, so it can be
edge-cached. Roll numbers and admin data are never selected (NFR-03).
Placements are computed once per page and reused for the championship and both
medal tables.
"""

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from itertools import groupby

from django.core.paginator import Paginator
from django.db.models import Count, F, Q
from django.http import Http404
from django.utils import timezone

from apps.competition import awards, clock, cricket, events, leaders, sets, squads, standings, subs
from apps.competition.models import (
    DRAWABLE_STAGES,
    GroupEntry,
    Match,
    PlayerEvent,
    ResultType,
    Stage,
    Status,
)
from apps.meet.models import Department, Event, Format, Gender, MeetInfo, RosterEntry, Sport, Team

from . import marks

HOME_LIST_SIZE = 5

MATCH_RELATED = (
    "event__sport",
    "group",
    "winner__department",  # the match row prints winner.label, which needs both
    "winner__event",
    "home_team__department",
    "home_team__event",
    "away_team__department",
    "away_team__event",
)


# ── Event status (the home page's sports grid) ────────────────────────────


def event_statuses(event_ids, finished_ids: set[int]) -> dict[int, str]:
    """
    One word per event, from a single grouped query: Not started, Groups, League,
    Knockouts, Live (any match being played now), or Finished (placed: BR-26).
    """
    seen: dict[int, set[tuple[str, str]]] = defaultdict(set)
    for row in (
        Match.objects.filter(event_id__in=event_ids)
        .values("event_id", "stage", "status")
        .annotate(n=Count("id"))
    ):
        seen[row["event_id"]].add((row["stage"], row["status"]))

    statuses = {}
    for event_id in event_ids:
        rows = seen.get(event_id, set())
        if event_id in finished_ids:
            statuses[event_id] = "Finished"
        elif any(status == Status.LIVE for _, status in rows):
            statuses[event_id] = "Live"
        elif any(stage not in DRAWABLE_STAGES for stage, _ in rows):
            statuses[event_id] = "Knockouts"
        elif any(stage == Match.Stage.LEAGUE for stage, _ in rows):
            statuses[event_id] = "League"
        elif rows:
            statuses[event_id] = "Groups"
        else:
            statuses[event_id] = "Not started"
    return statuses


# ── Home (FR-01, FR-08, FR-40) ────────────────────────────────────────────


def _midnight(day: date) -> datetime:
    """The start of `day` in the site's time zone (Asia/Kolkata), as an aware datetime."""
    return timezone.make_aware(datetime.combine(day, time.min))


def _start_of_today() -> datetime:
    return _midnight(timezone.localdate())


def _leaders(rows):
    """Everyone sharing first place (BR-15 can leave a tie), or [] before any medal."""
    return [row for row in rows if row.rank == 1]


def home_context() -> dict:
    found = standings.placements()
    active = list(Event.objects.filter(is_active=True).select_related("sport"))
    statuses = event_statuses([e.pk for e in active], {p.event.pk for p in found})

    by_sport: dict[int, list] = defaultdict(list)
    for event in active:
        by_sport[event.sport_id].append({"event": event, "status": statuses[event.pk]})
    sports = [
        {"sport": sport, "events": by_sport[sport.pk]}
        for sport in Sport.objects.order_by("display_order")
        if by_sport[sport.pk]
    ]

    table = standings.championship(found)
    public = Match.objects.filter(event__is_active=True).select_related(*MATCH_RELATED)
    return {
        "meet": MeetInfo.load(),
        "counts": {
            "sports": len(sports),
            "departments": Department.objects.count(),
        },
        # Only departments that have scored: a row of "0 points, joint 3rd" says nothing.
        "championship": [row for row in table if row.points],
        "championship_started": any(row.points for row in table),
        "mr_sportec": _leaders(awards.sportec_awards("M", found)),
        "ms_sportec": _leaders(awards.sportec_awards("F", found)),
        "sports": sports,
        # From today (Indian time) onwards, plus untimed ones: a fixture left unstarted
        # from an earlier day would otherwise sit at the top for good. Those still show
        # on the event and fixtures pages.
        "up_next": list(
            public.filter(status=Status.SCHEDULED)
            .filter(Q(scheduled_at__isnull=True) | Q(scheduled_at__gte=_start_of_today()))
            .order_by(F("scheduled_at").asc(nulls_last=True), "pk")[:HOME_LIST_SIZE]
        ),
        # Recently finished: updated_at is when the result was last saved (a later
        # correction moves a match up the list, which is fine for "recent").
        "recent": list(
            public.filter(status=Status.COMPLETED).order_by("-updated_at")[:HOME_LIST_SIZE]
        ),
    }


# ── Match page (FR-41) ────────────────────────────────────────────────────


def public_match_or_404(pk) -> Match:
    match = (
        Match.objects.filter(event__is_active=True)
        .select_related(*MATCH_RELATED)
        .filter(pk=pk)
        .first()
    )
    if match is None:
        raise Http404("No such match.")
    return match


def result_line(match: Match) -> str:
    """What happened, in words: "COMP won", "MECH won on penalty shoot-out, 4–3", "Draw"."""
    if match.status != Status.COMPLETED:
        return ""
    if match.result_type != ResultType.PLAYED:
        return f"{match.winner.label} goes through · {match.get_result_type_display().lower()}"
    if match.winner is None:
        return "Draw"
    line = f"{match.winner.label} won"
    if match.decided_by:
        line += f" on {match.get_decided_by_display().lower()}"
        if match.home_tiebreak is not None:
            line += f", {match.home_tiebreak}–{match.away_tiebreak}"
    if match.clock_normal_seconds is not None:  # P5-24: extra time was played
        line += " (after extra time)"
    return line


def _timeline_lines(rows, substitutions) -> list[str]:
    """
    Events (cards marked, P5-23) and substitutions (P5-25) in minute order, so a goal
    entered late still reads where it happened. A line without a minute keeps its
    place after the line recorded before it (cricket has no minutes: recording order).
    """

    def at_minute(row):
        return None if row.minute is None else (row.minute, row.added_minute)  # BR-58

    lines = [(event.created_at, at_minute(event), text) for event, text in events.timeline(rows)]
    for sub in substitutions:
        lines.append((sub.created_at, at_minute(sub), subs.describe(sub)))
    ordered, latest = [], (0, 0)
    for at, minute, text in sorted(lines, key=lambda line: line[0]):
        latest = max(latest, minute or (0, 0))
        ordered.append((minute if minute is not None else latest, at, text))
    return [text for *_, text in sorted(ordered, key=lambda line: line[:2])]


def match_context(match: Match) -> dict:
    # Recording order here: _timeline_lines puts the lines in minute order afterwards.
    rows = list(
        PlayerEvent.objects.filter(match=match, linked_to__isnull=True)  # P5-22: merged
        .select_related("stat_type", "player", "team__department", "team__event")
        .prefetch_related("linked__stat_type")
        .order_by("created_at", "pk")
    )
    substitutions = list(
        match.substitutions.select_related(
            "player_on__player", "player_off__player", "team__department", "team__event"
        )
    )
    innings = cricket.cards(match) if match.event.sport.uses_wickets else []  # P5-21b
    player_marks, score_lines = marks.for_match(match, rows, substitutions, innings)
    # P5-20: a team event's played match only (a walkover has no line-ups).
    lineups = (
        squads.lineups(match)
        if match.event.entry_kind == "TEAM" and match.result_type == ResultType.PLAYED
        else []
    )
    for side in lineups:
        for entry in (*side["starters"], *side["bench"]):
            entry.marks = player_marks.get(entry.player_id, [])
    return {
        "match": match,
        "timeline": _timeline_lines(rows, substitutions),
        "score_lines": score_lines,
        "clock": clock.face(match) if clock.has_clock(match) and match.clock_period else None,
        "result": result_line(match),
        "set_lines": sets.lines(match) if match.event.sport.uses_sets else [],  # P5-19
        "innings": innings,
        "lineups": lineups,
        "since": match.updated_at.isoformat(),
        # A finished match rarely changes; its page cache is enough.
        "polling": match.status != Status.COMPLETED,
    }


# ── Sport, event and team pages (P5-13b: FR-02, FR-03, FR-04) ─────────────

GENDERS = {"men": Gender.MEN, "women": Gender.WOMEN}
KNOCKOUT_ORDER = [stage for stage in Stage if stage not in DRAWABLE_STAGES]  # R16 … Final


def _in_play_order(matches):
    """Timed fixtures first, by time; untimed ones after, in the order they were drawn."""
    return matches.order_by(F("scheduled_at").asc(nulls_last=True), "pk")


def placement_of(event: Event, league=None, matches=None) -> standings.Placement | None:
    """The event's winner and runner-up once decided (BR-26), else None."""
    if event.format == Format.LEAGUE:
        return standings.placement_from_league(event, league or standings.league_table(event))
    finals = [
        m
        for m in (matches if matches is not None else event.matches.select_related(*MATCH_RELATED))
        if m.stage == Stage.FINAL and m.status == Status.COMPLETED
    ]
    return standings.placement_from_final(finals[0]) if finals else None


def sport_context(code: str) -> dict:
    sport = Sport.objects.filter(code=code).first()
    active = list(sport.events.filter(is_active=True).select_related("sport")) if sport else []
    if not active:  # unknown, or nothing held this year: nothing to show
        raise Http404("No such sport.")

    found = {p.event.pk: p for p in standings.placements() if p.event.sport_id == sport.pk}
    statuses = event_statuses([e.pk for e in active], set(found))
    entries = Team.objects.filter(event__in=active).select_related("department", "event")
    groups: dict[int, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for row in (
        GroupEntry.objects.filter(group__event__in=active)
        .select_related("group", "team__department", "team__event")
        .order_by("team__department__short_code", "team__entry_number")
    ):
        groups[row.group.event_id][row.group.name].append(row.team)
    counts = defaultdict(int)
    for team in entries:
        counts[team.event_id] += 1

    return {
        "sport": sport,
        "events": [
            {
                "event": event,
                "status": statuses[event.pk],
                "entries": counts[event.pk],
                "groups": sorted(groups[event.pk].items()),
                "placement": found.get(event.pk),
            }
            for event in active
        ],
    }


def public_event_or_404(sport: str, gender: str, discipline: str = "") -> Event:
    if gender not in GENDERS:
        raise Http404("No such event.")
    events = Event.objects.filter(sport__code=sport, gender=GENDERS[gender], is_active=True)
    # No discipline in the URL means the event has none: /events/carrom/men/ is ambiguous
    # (Singles or Doubles), so it is a 404 rather than a guess.
    if discipline:
        events = events.filter(discipline__iexact=discipline)
    else:
        events = events.filter(discipline="")
    event = events.select_related("sport").first()
    if event is None:
        raise Http404("No such event.")
    return event


def event_context(event: Event) -> dict:
    matches = list(_in_play_order(event.matches.select_related(*MATCH_RELATED)))
    by_group = defaultdict(list)
    for match in matches:
        if match.group_id:
            by_group[match.group_id].append(match)

    league = None
    if event.format == Format.LEAGUE:
        league = standings.summarise(standings.league_table(event), standings.LEAGUE_LINES)
    groups = [
        {
            "group": group,
            "s": standings.summarise(standings.group_table(group), (event.qualifiers_per_group,)),
            "matches": by_group[group.pk],
        }
        for group in event.groups.all()
    ]
    rounds = [
        (label, [m for m in matches if m.stage == stage])
        for stage, label in ((s, s.label) for s in KNOCKOUT_ORDER)
    ]
    placement = placement_of(event, league.table if league else None, matches)
    return {
        "event": event,
        "status": event_statuses([event.pk], {event.pk} if placement else set())[event.pk],
        "placement": placement,
        "league": league,
        "league_matches": [m for m in matches if m.stage == Stage.LEAGUE],
        "groups": groups,
        "rounds": [(label, ms) for label, ms in rounds if ms],
        "teams": list(event.teams.select_related("department", "event")),
        "leaders": leaders.boards(event),  # FR-42 (P5-14)
    }


def team_context(pk) -> dict:
    team = (
        Team.objects.filter(pk=pk, event__is_active=True)
        .select_related("department", "event__sport")
        .first()
    )
    if team is None:
        raise Http404("No such team.")
    # Names, jersey and captain only: never a roll number (NFR-03).
    roster = (
        RosterEntry.objects.filter(team=team)
        .select_related("player")
        .only("jersey_number", "is_captain", "player__full_name", "team_id", "player_id")
    )
    matches = _in_play_order(
        Match.objects.filter(Q(home_team=team) | Q(away_team=team)).select_related(*MATCH_RELATED)
    )
    return {"team": team, "roster": list(roster), "matches": list(matches)}


# ── Fixtures, championship and awards (P5-13c: FR-06, FR-01, FR-40) ──────

FIXTURES_PER_PAGE = 50  # API_SPEC §2
STATUSES = {"scheduled": Status.SCHEDULED, "live": Status.LIVE, "finished": Status.COMPLETED}


def _day(match: Match):
    """The match's day in Indian time, or None when it has no time yet."""
    return timezone.localdate(match.scheduled_at) if match.scheduled_at else None


def _matches_on(day: date) -> Q:
    return Q(scheduled_at__gte=_midnight(day), scheduled_at__lt=_midnight(day + timedelta(days=1)))


def today_context() -> dict:
    """
    Today's matches in time order (FR-44), plus any being played now whatever their
    planned time: a late or untimed match must not be missing while it is live. With
    none, the next day that still has a match to play.
    """
    today = day = timezone.localdate()
    public = (
        Match.objects.filter(event__is_active=True)
        .select_related(*MATCH_RELATED)
        .order_by(F("scheduled_at").asc(nulls_first=True), "pk")
    )
    matches = list(public.filter(_matches_on(today) | Q(status=Status.LIVE)))
    if not matches:
        upcoming = public.filter(
            status=Status.SCHEDULED, scheduled_at__gte=_midnight(today + timedelta(days=1))
        ).first()
        if upcoming:
            day = _day(upcoming)
            matches = list(public.filter(_matches_on(day)))
    return {
        "today": today,
        "day": day,
        "is_today": day == today,
        "matches": matches,
        "departments": list(Department.objects.order_by("short_code")),
    }


def fixtures_context(params) -> dict:
    """
    Every match of an active event, filtered by sport, gender, status and department
    (FR-06, FR-43). The filters live in the URL, so a filtered list can be
    shared and is still the same page for everyone (edge-cacheable). A value we
    don't recognise is ignored rather than an error: a stale bookmark still works.
    """
    sports = list(Sport.objects.filter(events__is_active=True).distinct())
    departments = list(Department.objects.order_by("short_code"))
    dept = params.get("dept", "").upper()
    chosen = {
        "dept": dept if dept in {d.short_code for d in departments} else "",
        "sport": params.get("sport", "") if params.get("sport") in {s.code for s in sports} else "",
        "gender": params.get("gender", "") if params.get("gender") in GENDERS else "",
        "status": params.get("status", "") if params.get("status") in STATUSES else "",
    }

    matches = Match.objects.filter(event__is_active=True).select_related(*MATCH_RELATED)
    if chosen["sport"]:
        matches = matches.filter(event__sport__code=chosen["sport"])
    if chosen["gender"]:
        matches = matches.filter(event__gender=GENDERS[chosen["gender"]])
    if chosen["status"]:
        matches = matches.filter(status=STATUSES[chosen["status"]])
    if chosen["dept"]:
        matches = matches.filter(
            Q(home_team__department__short_code=chosen["dept"])
            | Q(away_team__department__short_code=chosen["dept"])
        )
    if chosen["status"] == "finished":  # results: newest first
        matches = matches.order_by(F("scheduled_at").desc(nulls_last=True), "-pk")
    else:  # the schedule: by time, untimed fixtures last
        matches = _in_play_order(matches)

    # get_page, not page: a missing, junk or too-high ?page= gives a real page, not a 404.
    page = Paginator(matches, FIXTURES_PER_PAGE).get_page(params.get("page"))
    return {
        "sports": sports,
        "departments": departments,
        "chosen": chosen,
        "filtered": any(chosen.values()),
        "page": page,
        "days": [(day, list(rows)) for day, rows in groupby(page.object_list, key=_day)],
    }


def championship_context() -> dict:
    found = standings.placements()
    meet = MeetInfo.load()
    points = []
    for placement in sorted(
        # The Event model's own order: sport, discipline, men before women.
        found,
        key=lambda p: (
            p.event.sport.display_order,
            p.event.discipline,
            p.event.gender != Gender.MEN,
        ),
    ):
        winner_points, runner_up_points = meet.points_for(placement.event.sport.category)
        points.append(
            {
                "placement": placement,
                "winner_points": winner_points,
                "runner_up_points": runner_up_points,
            }
        )
    return {"meet": meet, "championship": standings.championship(found), "points": points}


def awards_context() -> dict:
    found = standings.placements()  # once for both tables
    return {
        "mr_sportec": awards.sportec_awards("M", found),
        "ms_sportec": awards.sportec_awards("F", found),
    }
