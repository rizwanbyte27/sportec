"""
Group and league tables, event placements and the department championship,
computed from results whenever they are read and never stored (ADR 0005), so a
corrected result changes them with nothing to recalculate (BR-10).

The maths lives in pure functions (`build_table`, `rank_championship`) that take
plain objects, so every tie-breaker is tested without a database. The loaders
(`group_table`, `league_table`, `placements`, `championship`) fetch the facts.

Table order (rulebook, BR-08 and BR-28): points, then score difference. Entries
still level are ordered by their recorded decider (TableDecider) and share their
place until one is recorded. Only completed matches count. A walkover or
disqualification is a win and a loss with no score (BR-27).
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from itertools import groupby

from apps.meet.models import Department, Event, Format, MeetInfo, Sport, Team

from .models import GroupEntry, Match, ResultType, Stage, Status, TableDecider

# ── Tables ────────────────────────────────────────────────────────────────


@dataclass
class Row:
    team: Team
    played: int = 0
    won: int = 0
    drawn: int = 0
    lost: int = 0
    score_for: int = 0
    score_against: int = 0
    points: int = 0
    rank: int = 0
    decider_rank: int | None = None  # set only when a decider separates this row

    @property
    def difference(self) -> int:
        return self.score_for - self.score_against

    @property
    def level_key(self) -> tuple[int, int]:
        """What the rulebook compares: points, then score difference."""
        return (self.points, self.difference)


@dataclass
class Table:
    rows: list[Row]
    matches_left: int  # pairings of the round robin not yet completed

    @property
    def finished(self) -> bool:
        return self.matches_left == 0

    def level_across(self, places: int) -> list[Row]:
        """
        The entries level on points and difference across the line after
        `places` (e.g. 2nd and 3rd when 2 go through), decider or not.
        Empty when the line falls between two different scores.
        """
        if not 0 < places < len(self.rows):
            return []
        key = self.rows[places].level_key
        if self.rows[places - 1].level_key != key:
            return []
        return [row for row in self.rows if row.level_key == key]

    def needs_decider(self, places: int) -> bool:
        """A tie on the line that no decider has settled yet."""
        return 0 < places < len(self.rows) and self.rows[places - 1].rank == self.rows[places].rank

    def top(self, places: int) -> list[Team] | None:
        """The first `places` entries, or None until the table is final on that line."""
        if not self.finished or self.needs_decider(places):
            return None
        return [row.team for row in self.rows[:places]]

    def row_for(self, team: Team) -> Row:
        return next(row for row in self.rows if row.team.pk == team.pk)


def build_table(
    teams: Iterable[Team],
    matches: Iterable[Match],
    sport: Sport,
    deciders: dict[int, int] | None = None,
) -> Table:
    """
    One round-robin table. `matches` are the group's (or league's) matches;
    `deciders` maps a team id to its rank in a decider (BR-28).
    """
    deciders = deciders or {}
    rows = {team.pk: Row(team=team) for team in teams}
    pairs_done = set()

    for match in matches:
        if match.status != Status.COMPLETED:
            continue
        pairs_done.add(frozenset((match.home_team_id, match.away_team_id)))
        home, away = rows[match.home_team_id], rows[match.away_team_id]
        home.played += 1
        away.played += 1
        if match.result_type == ResultType.PLAYED:  # a walkover has no score
            home.score_for += match.home_score
            home.score_against += match.away_score
            away.score_for += match.away_score
            away.score_against += match.home_score
        if match.winner_id is None:
            for row in (home, away):
                row.drawn += 1
                row.points += sport.draw_points
        else:
            won, lost = (home, away) if match.winner_id == match.home_team_id else (away, home)
            won.won += 1
            won.points += sport.win_points
            lost.lost += 1
            lost.points += sport.loss_points

    ordered = sorted(rows.values(), key=lambda r: (-r.points, -r.difference, r.team.label))
    position = 1
    ranked: list[Row] = []
    for _, level in groupby(ordered, key=lambda r: r.level_key):
        level = list(level)
        ranks = [deciders.get(row.team.pk) for row in level]
        # A decider counts only if it orders every entry still level, each differently;
        # one recorded for an older tie that a correction has since broken is ignored.
        if len(level) > 1 and None not in ranks and len(set(ranks)) == len(ranks):
            level.sort(key=lambda r: deciders[r.team.pk])
            for offset, row in enumerate(level):
                row.rank = position + offset
                row.decider_rank = deciders[row.team.pk]
        else:
            for row in level:
                row.rank = position  # sharing the place
        ranked += level
        position += len(level)

    n = len(rows)
    return Table(rows=ranked, matches_left=n * (n - 1) // 2 - len(pairs_done))


def _deciders(teams: list[Team]) -> dict[int, int]:
    return dict(TableDecider.objects.filter(team__in=teams).values_list("team_id", "rank_in_tie"))


def group_table(group) -> Table:
    teams = [
        entry.team
        for entry in GroupEntry.objects.filter(group=group).select_related(
            "team__department", "team__event"
        )
    ]
    return build_table(teams, group.matches.all(), group.event.sport, _deciders(teams))


def league_table(event: Event) -> Table:
    teams = list(event.teams.select_related("department", "event"))
    matches = event.matches.filter(stage=Stage.LEAGUE)
    return build_table(teams, matches, event.sport, _deciders(teams))


LEAGUE_LINES = (1, 2)  # a league decides its winner and its runner-up


@dataclass
class TableSummary:
    """
    What a table card shows, the same in the console and on the public site:
    the rows, and who is through once that is settled. Kept here, beside the
    rules, so the two sites can never disagree on who qualified.
    """

    table: Table
    places: int  # rows that go through (or win and finish second, in a league)
    through: set[int]  # team ids marked through; empty until settled
    settled: bool
    needs_decider: bool  # played out, but level on a line with no decider yet


def summarise(table: Table, lines: tuple[int, ...]) -> TableSummary:
    places = max(lines)
    settled = table.finished and not any(table.needs_decider(line) for line in lines)
    return TableSummary(
        table=table,
        places=places,
        through={row.team.pk for row in table.rows[:places]} if settled else set(),
        settled=settled,
        needs_decider=table.finished and not settled,
    )


# ── Placements (BR-26) ────────────────────────────────────────────────────


@dataclass(frozen=True)
class Placement:
    event: Event
    winner: Team
    runner_up: Team


def placement_from_final(final: Match) -> Placement:
    home_won = final.winner_id == final.home_team_id
    return Placement(
        event=final.event,
        winner=final.home_team if home_won else final.away_team,
        runner_up=final.away_team if home_won else final.home_team,
    )


def placement_from_league(event: Event, table: Table) -> Placement | None:
    """Both lines must be settled: 1st from 2nd, and 2nd from 3rd."""
    if len(table.rows) < 2 or any(table.top(line) is None for line in LEAGUE_LINES):
        return None
    return Placement(event=event, winner=table.rows[0].team, runner_up=table.rows[1].team)


def event_is_completed(event: Event) -> bool:
    """Has a winner and a runner-up: its final is completed, or its league table is settled."""
    if event.format == Format.LEAGUE:
        return placement_from_league(event, league_table(event)) is not None
    return Match.objects.filter(event=event, stage=Stage.FINAL, status=Status.COMPLETED).exists()


def placements() -> list[Placement]:
    """Every finished event's winner and runner-up: from its final, or its league table."""
    finals = Match.objects.filter(
        stage=Stage.FINAL, status=Status.COMPLETED, event__is_active=True
    ).select_related(
        "event__sport",
        "home_team__department",
        "home_team__event",
        "away_team__department",
        "away_team__event",
    )
    found = [placement_from_final(final) for final in finals]
    for event in Event.objects.filter(format=Format.LEAGUE, is_active=True).select_related("sport"):
        placement = placement_from_league(event, league_table(event))
        if placement:
            found.append(placement)
    return found


# ── Department championship (BR-09) ───────────────────────────────────────


@dataclass
class Standing:
    department: Department
    points: int = 0
    wins: int = 0
    runner_ups: int = 0
    rank: int = 0


def share_ranks(rows: list, key: Callable) -> None:
    """1, 2, 2, 4: rows already sorted; equal keys share a rank."""
    for position, row in enumerate(rows, start=1):
        previous = rows[position - 2] if position > 1 else None
        row.rank = previous.rank if previous and key(previous) == key(row) else position


def rank_championship(
    departments: Iterable[Department],
    found: Iterable[Placement],
    points_for: Callable[[str], tuple[int, int]],
) -> list[Standing]:
    """
    Winner and runner-up points per finished event, by sport category; a
    department whose entries finish 1st and 2nd earns both. The rulebook names
    no tie-breaker, so departments level on points share their place.
    """
    rows = {department.pk: Standing(department=department) for department in departments}
    for placement in found:
        winner_points, runner_up_points = points_for(placement.event.sport.category)
        winner = rows[placement.winner.department_id]
        winner.points += winner_points
        winner.wins += 1
        runner_up = rows[placement.runner_up.department_id]
        runner_up.points += runner_up_points
        runner_up.runner_ups += 1
    ordered = sorted(rows.values(), key=lambda s: (-s.points, s.department.short_code))
    share_ranks(ordered, key=lambda s: s.points)
    return ordered


def championship(found: list[Placement] | None = None) -> list[Standing]:
    """`found`: placements already computed by the caller (the home page reuses them)."""
    if found is None:
        found = placements()
    return rank_championship(Department.objects.all(), found, MeetInfo.load().points_for)
