"""
Medals and the Mr./Ms. Sportec leaderboards (BR-14, BR-15, FR-40), computed
from placements and rosters when read, never stored (ADR 0005).

Every player on a finished event's winning entry gets gold, every player on
its runner-up silver (no bronze: there is no 3rd place). Ranking, separately
for men and women: total medals, then golds, then silvers, then events played
(events whose roster they are on); players still level share the rank.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from django.db.models import Count

from apps.meet.models import Player, RosterEntry

from .standings import Placement, placements, share_ranks


@dataclass
class MedalRow:
    player: Player
    gold: int = 0
    silver: int = 0
    events_played: int = 0
    rank: int = 0

    @property
    def total(self) -> int:
        return self.gold + self.silver

    @property
    def ranking_key(self) -> tuple[int, int, int, int]:
        return (self.total, self.gold, self.silver, self.events_played)


def rank_medals(
    found: Iterable[Placement],
    rosters: dict[int, list[Player]],
    events_played: dict[int, int],
) -> list[MedalRow]:
    """`rosters` maps a team id to its players; `events_played` a player id to a count."""
    rows: dict[int, MedalRow] = {}

    def row(player: Player) -> MedalRow:
        if player.pk not in rows:
            rows[player.pk] = MedalRow(player=player, events_played=events_played.get(player.pk, 0))
        return rows[player.pk]

    for placement in found:
        for player in rosters.get(placement.winner.pk, []):
            row(player).gold += 1
        for player in rosters.get(placement.runner_up.pk, []):
            row(player).silver += 1

    ordered = sorted(
        rows.values(),
        key=lambda r: tuple(-n for n in r.ranking_key) + (r.player.full_name,),
    )
    share_ranks(ordered, key=lambda r: r.ranking_key)
    return ordered


def sportec_awards(gender: str, found: list[Placement] | None = None) -> list[MedalRow]:
    """
    Mr. Sportec (gender "M") or Ms. Sportec ("F"): every medal holder, ranked.
    `found`: placements already computed by the caller (the home page reuses them).
    """
    if found is None:
        found = placements()
    found = [p for p in found if p.event.gender == gender]
    team_ids = {t.pk for p in found for t in (p.winner, p.runner_up)}

    rosters: dict[int, list[Player]] = defaultdict(list)
    for entry in RosterEntry.objects.filter(team_id__in=team_ids).select_related(
        "player__department"
    ):
        rosters[entry.team_id].append(entry.player)

    medallists = {player.pk for players in rosters.values() for player in players}
    events_played = dict(
        RosterEntry.objects.filter(player_id__in=medallists, event__is_active=True)
        .values("player")
        .annotate(n=Count("id"))
        .values_list("player", "n")
    )
    return rank_medals(found, rosters, events_played)
