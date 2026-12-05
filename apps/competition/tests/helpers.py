"""Shared test setup for matches (P5-20: a team match needs both squads to start)."""

from apps.competition import squads
from apps.competition.models import Match
from apps.meet import services as meet
from apps.meet.models import EntryKind
from apps.meet.tests.factories import PlayerFactory


def pick_squads(admin, match):
    """
    Give each team of a team event a full squad, as an admin would before Start:
    the roster is topped up to the event's players on the field (`squad_min`), the
    players already on it become starters first, and any extra sit on the bench.
    Singles and doubles need nothing (Start takes their roster).
    """
    event = match.event
    if event.entry_kind != EntryKind.TEAM:
        return match
    needed = event.squad_min
    for team in (match.home_team, match.away_team):
        for _ in range(needed - team.roster.count()):
            player = PlayerFactory(department=team.department, gender=event.gender)
            meet.add_player(actor=admin, team=team, player=player)
        entries = list(team.roster.order_by("pk"))
        squads.save_squad(
            actor=admin,
            match=match,
            team=team,
            starters=[entry.pk for entry in entries[:needed]],
            bench=[entry.pk for entry in entries[needed:]],
        )
    return match


def live_without_squads(match):
    """
    Make a match live the way one from before P5-20 was: no squads, so its roster
    counts. For tests about tables, medals or the timeline, where a topped-up
    roster would change who gets a medal (BR-14 gives one to every roster player).
    """
    Match.objects.filter(pk=match.pk).update(
        status=Match.Status.LIVE,
        **({"home_wickets": 0, "away_wickets": 0} if match.event.sport.uses_wickets else {}),
    )
    match.refresh_from_db()
    return match
