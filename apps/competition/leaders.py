"""
Player stat leaderboards per event (FR-42, BR-22), worked out from recorded match
events when read, never stored (ADR 0005), so a deleted or corrected event changes
the board at once. Live matches count as they are played.

Ranking: the board's number, then its tie-breaker where FR-42 names one, then fewer
matches played (match-day squads, P5-20); players still level share the rank. Only
events with a named player count: a goal saved as "not recorded" has nobody to credit.
"""

from collections import defaultdict
from dataclasses import dataclass, field

from django.db.models import Count, Sum

from apps.meet.models import Event, Player

from .cricket import BAT, WICKET
from .models import PlayerEvent, SquadMember
from .standings import share_ranks

TOP = 5  # rows shown per board; players tied on the 5th place all show


@dataclass
class Leader:
    player: Player
    total: int
    tiebreak: int = 0
    matches: int = 0
    rank: int = 0

    @property
    def key(self) -> tuple[int, int, int]:
        return (-self.total, -self.tiebreak, self.matches)


@dataclass
class Board:
    title: str
    unit: str  # "goals", "runs"...: shown after the number
    rows: list[Leader] = field(default_factory=list)

    @property
    def unit_one(self) -> str:
        """The unit after a 1: "goal", "six", "tackle point"."""
        return SINGULAR.get(self.unit, self.unit.removesuffix("s"))


@dataclass(frozen=True)
class Spec:
    title: str
    unit: str
    codes: tuple[str, ...]  # stat types whose values are summed
    tiebreak: tuple[str, ...] = ()  # stat types summed to break a tie (FR-42)


SINGULAR = {"sixes": "six"}

SPECS = {
    "football": (
        Spec("Top scorer", "goals", ("GOAL", "PENALTY_GOAL"), tiebreak=("ASSIST",)),
        Spec("Most assists", "assists", ("ASSIST",)),
        Spec("Best goalkeeper", "saves", ("SAVE",)),
        Spec("Best defender", "tackles", ("TACKLE",)),
    ),
    "kabaddi": (
        Spec("Top raider", "points", ("RAID_POINT", "BONUS_POINT")),
        Spec("Top defender", "tackle points", ("TACKLE_POINT",)),
    ),
    "volleyball": (Spec("Most points", "points", ("SPIKE", "ACE", "BLOCK")),),
    "throwball": (Spec("Most points", "points", ("POINT",)),),
}


# A board before ranking: its title, unit, each player's number and tie-breaker.
Tally = tuple[str, str, dict[int, int], dict[int, int]]


def _rank_all(event: Event, tallies: list[Tally]) -> list[Board]:
    """Rank every board with one player query and one squad query, whatever their number."""
    wanted = {pk for _t, _u, totals, _b in tallies for pk, n in totals.items() if n > 0}
    if not wanted:
        return []
    players = Player.objects.select_related("department").in_bulk(list(wanted))
    played = dict(
        SquadMember.objects.filter(match__event=event, roster_entry__player__in=wanted)
        .values_list("roster_entry__player")
        .annotate(n=Count("match", distinct=True))
    )
    found = []
    for title, unit, totals, tiebreaks in tallies:
        rows = [
            Leader(
                player=players[pk],
                total=total,
                tiebreak=tiebreaks.get(pk, 0),
                matches=played.get(pk, 0),
            )
            for pk, total in totals.items()
            if total > 0
        ]
        rows.sort(key=lambda r: (r.key, r.player.full_name))
        share_ranks(rows, key=lambda r: r.key)
        if rows:
            found.append(Board(title=title, unit=unit, rows=[r for r in rows if r.rank <= TOP]))
    return found


def _tallies(events, specs: tuple[Spec, ...]) -> list[Tally]:
    """Every spec's numbers from one grouped query (stat type x player)."""
    codes = {code for spec in specs for code in spec.codes + spec.tiebreak}
    by_code: dict[str, dict[int, int]] = defaultdict(dict)
    for code, player, total in (
        events.filter(stat_type__code__in=codes, player__isnull=False)
        .values_list("stat_type__code", "player")
        .annotate(total=Sum("value"))
    ):
        by_code[code][player] = total

    def add(codes: tuple[str, ...]) -> dict[int, int]:
        summed: dict[int, int] = defaultdict(int)
        for code in codes:
            for player, total in by_code[code].items():
                summed[player] += total
        return summed

    return [(spec.title, spec.unit, add(spec.codes), add(spec.tiebreak)) for spec in specs]


def _cricket(events) -> list[Tally]:
    runs: dict[int, int] = defaultdict(int)
    innings: dict[tuple[int, int], int] = defaultdict(int)
    sixes: dict[int, int] = defaultdict(int)
    fours: dict[int, int] = defaultdict(int)
    # One query: how many balls of each value each batter scored in each innings.
    for player, inns, value, n in (
        events.filter(stat_type__code=BAT, player__isnull=False)
        .values_list("player", "over__innings", "value")
        .annotate(n=Count("id"))
    ):
        runs[player] += value * n
        innings[player, inns] += value * n
        if value == 6:
            sixes[player] += n
        elif value == 4:
            fours[player] += n
    best_innings: dict[int, int] = defaultdict(int)  # FR-42: the tie-breaker for runs
    for (player, _inns), total in innings.items():
        best_innings[player] = max(best_innings[player], total)
    # BR-48: every wicket counts for the bowler of its over.
    wickets = dict(
        events.filter(stat_type__code=WICKET, over__isnull=False)
        .values_list("over__bowler__player")
        .annotate(n=Count("id"))
    )
    return [
        ("Most runs", "runs", runs, best_innings),
        ("Most wickets", "wickets", wickets, {}),
        ("Most sixes", "sixes", sixes, {}),
        ("Most fours", "fours", fours, {}),
    ]


def boards(event: Event) -> list[Board]:
    """
    The event's leaderboards that have at least one player (FR-42); [] for other
    sports. At most four queries, however many boards or matches (the event page
    has a query budget: apps/web/tests/test_event_pages.py).
    """
    events = PlayerEvent.objects.filter(match__event=event)
    sport = event.sport.code
    if sport == "cricket":
        return _rank_all(event, _cricket(events))
    if sport not in SPECS:
        return []
    return _rank_all(event, _tallies(events, SPECS[sport]))
