"""
What each player did, on the public match page: beside their name in the line-ups,
and summed up under each team's score.

- Football: goals, cards and substitutions as symbols with their minute.
- Kabaddi: raid, bonus and tackle points as totals (30 or more a match, so not one by
  one), the top scorers under the score, and the all outs.
- Cricket: runs and wickets, taken from the scorecard, so the two always agree.

Worked out from the recorded events every time, never stored, so undoing or
correcting an event changes them too. The page turns `kind` into a symbol.
"""

from collections import Counter
from dataclasses import dataclass, field

from apps.competition.events import ALL_OUT, effect
from apps.competition.models import Match, PlayerEvent
from apps.competition.subs import RED, YELLOW

GOALS = {"GOAL": "goal", "PENALTY_GOAL": "penalty", "OWN_GOAL": "own_goal"}
LABELS = {
    "goal": "Goal",
    "penalty": "Penalty goal",
    "own_goal": "Own goal",
    "yellow": "Yellow card",
    "second_yellow": "Second yellow card, sent off",
    "red": "Red card, sent off",
    "on": "Came on",
    "off": "Went off",
    "all_out": "All out",
}
KABADDI_POINTS = {"RAID_POINT": "raid", "BONUS_POINT": "bonus", "TACKLE_POINT": "tackle"}
TOP_SCORERS = 3  # per side


@dataclass(frozen=True)
class Mark:
    kind: str
    minute: int | None = None
    text: str = ""  # a total in words ("2 raid"), for kind "total"
    added: int = 0  # P5-43, BR-58: the 2 of 15+2

    @property
    def label(self) -> str:
        return LABELS.get(self.kind, "")


@dataclass
class Line:
    """One player under a team's score, with everything of one sort they did: "Yash 12', 40'"."""

    name: str
    marks: list[Mark] = field(default_factory=list)


def _order(row):
    """By minute; rows without one last, in the order they were recorded."""
    return (row.minute is None, row.minute or 0, row.added_minute, row.created_at)


def _kabaddi(events) -> tuple[dict[int, list[Mark]], dict[int, list[list[Line]]]]:
    """(player id -> point totals; team id -> [top scorers, all outs])."""
    points: dict[int, Counter] = {}  # player id -> raid/bonus/tackle points
    scorers: dict[int, tuple] = {}  # player id -> (team id, name)
    all_outs: dict[int, list[Mark]] = {}
    for event in sorted(events, key=_order):
        code = event.stat_type.code
        # An all out is an event of its own, or saved together with the raid or tackle.
        if code == ALL_OUT or any(
            linked.stat_type.code == ALL_OUT for linked in event.linked.all()
        ):
            all_outs.setdefault(event.team_id, []).append(
                Mark("all_out", event.minute, added=event.added_minute)
            )
        if code in KABADDI_POINTS and event.player_id is not None:
            scored = event.stat_type.effect_amount * event.value
            points.setdefault(event.player_id, Counter())[KABADDI_POINTS[code]] += scored
            scorers[event.player_id] = (event.team_id, event.player.full_name)

    totals = {
        player_id: [
            Mark("total", text=f"{counts[sort]} {sort}")
            for sort in KABADDI_POINTS.values()
            if counts[sort]
        ]
        for player_id, counts in points.items()
    }
    groups: dict[int, list[list[Line]]] = {}
    for player_id in sorted(points, key=lambda pk: -points[pk].total()):  # level: first to score
        team_id, name = scorers[player_id]
        best = groups.setdefault(team_id, [[], []])[0]
        if len(best) < TOP_SCORERS:
            best.append(Line(name, totals[player_id]))
    for team_id, outs in all_outs.items():
        groups.setdefault(team_id, [[], []])[1].append(Line("All out", outs))
    return totals, groups


def _count(number: int, word: str) -> str:
    return f"{number} {word}{'' if number == 1 else 's'}"


def _cricket(innings) -> tuple[dict[int, list[Mark]], dict[int, list[list[Line]]]]:
    """(player id -> runs and wickets; team id -> [its top batter, its best bowler])."""
    totals: dict[int, list[Mark]] = {}
    groups: dict[int, list[list[Line]]] = {}
    for card in innings:
        for line in card["batting"]:
            text = _count(line.runs, "run") + ("" if line.out else " not out")
            totals.setdefault(line.entry.player_id, []).append(Mark("total", text=text))
        wicket_takers = [line for line in card["bowling"] if line.wickets]
        for line in wicket_takers:
            mark = Mark("total", text=_count(line.wickets, "wicket"))
            totals.setdefault(line.entry.player_id, []).append(mark)

        top = max(card["batting"], key=lambda line: line.runs, default=None)
        if top is not None and top.runs:
            found = Line(top.entry.player.full_name, [Mark("total", text=_count(top.runs, "run"))])
            groups.setdefault(top.entry.team_id, [[], []])[0].append(found)
        # Most wickets, then fewest runs given away.
        best = min(wicket_takers, key=lambda line: (-line.wickets, line.runs), default=None)
        if best is not None:
            text = f"{_count(best.wickets, 'wicket')} for {best.runs}"
            found = Line(best.entry.player.full_name, [Mark("total", text=text)])
            groups.setdefault(best.entry.team_id, [[], []])[1].append(found)
    return totals, groups


def for_match(
    match: Match, events, substitutions, innings=()
) -> tuple[dict[int, list[Mark]], list[dict]]:
    """
    (player id -> marks; per side, groups of lines for under the score: goals then
    cards in football, or the kabaddi and cricket groups above).

    An own goal sits under the side it counted for, but beside the player who
    scored it. A goal with no scorer recorded still shows, so the list always
    adds up to the score.
    """
    players: dict[int, list[Mark]] = {}
    goals: dict[int, dict] = {match.home_team_id: {}, match.away_team_id: {}}
    cards: dict[int, dict] = {match.home_team_id: {}, match.away_team_id: {}}
    yellows: set[int] = set()
    moves = []  # (row, player id, mark), sorted at the end: events and substitutions mix

    for event in sorted(events, key=_order):
        code = event.stat_type.code
        if code in GOALS:
            mark = Mark(GOALS[code], event.minute, added=event.added_minute)
            column, _ = effect(match, event.stat_type, event.team_id, event.value)
            side = match.home_team_id if column == "home_score" else match.away_team_id
            found = goals[side]
        elif code == YELLOW:
            second = event.player_id in yellows
            yellows.add(event.player_id)
            mark = Mark(
                "second_yellow" if second else "yellow", event.minute, added=event.added_minute
            )
            found = cards[event.team_id]
        elif code == RED:
            mark = Mark("red", event.minute, added=event.added_minute)
            found = cards[event.team_id]
        else:
            continue
        name = event.player.full_name if event.player else "Scorer not recorded"
        found.setdefault(event.player_id, Line(name)).marks.append(mark)
        if event.player_id is not None:
            moves.append((event, event.player_id, mark))

    for sub in substitutions:
        moves.append(
            (sub, sub.player_off.player_id, Mark("off", sub.minute, added=sub.added_minute))
        )
        moves.append((sub, sub.player_on.player_id, Mark("on", sub.minute, added=sub.added_minute)))

    for _, player_id, mark in sorted(moves, key=lambda move: _order(move[0])):
        players.setdefault(player_id, []).append(mark)

    # Only for kabaddi: it reads each event's linked all out, a query per event unless prefetched.
    kabaddi = match.event.sport.code == "kabaddi"
    kabaddi_totals, kabaddi_groups = _kabaddi(events) if kabaddi else ({}, {})
    cricket_totals, cricket_groups = _cricket(innings)
    for totals in (kabaddi_totals, cricket_totals):
        for player_id, found in totals.items():
            players[player_id] = found + players.get(player_id, [])

    sides = [
        {
            "team": team,
            "groups": [
                list(goals[team.pk].values()),
                list(cards[team.pk].values()),
                *kabaddi_groups.get(team.pk, []),
                *cricket_groups.get(team.pk, []),
            ],
        }
        for team in (match.home_team, match.away_team)
    ]
    return players, sides if any(any(side["groups"]) for side in sides) else []


def attach_goals(matches: list[Match]) -> None:
    """
    Set `goal_lines` on live matches for the live cards: each football side's scorers
    and minutes. One query however many football matches, none without one.
    """
    football = {m.pk: [] for m in matches if m.event.sport.code == "football"}
    if football:
        goals = PlayerEvent.objects.filter(match_id__in=football, stat_type__code__in=GOALS)
        for goal in goals.select_related("stat_type", "player"):
            football[goal.match_id].append(goal)
    for match in matches:
        rows = football.get(match.pk)
        match.goal_lines = for_match(match, rows, [])[1] if rows else []
