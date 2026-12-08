"""Shared test setup for matches (P5-20: a team match needs both squads to start)."""

from apps.competition import squads
from apps.competition.models import Match
from apps.meet import services as meet
from apps.meet.models import Clock, EntryKind, Event
from apps.meet.tests.factories import PlayerFactory


def pick_squads(admin, match):
    """
    Everything a match needs before Start, as an admin would do it. Each team of a
    team event gets a full squad: the roster is topped up to the event's players on
    the field (`squad_min`), the players already on it become starters first, and
    any extra sit on the bench (singles and doubles need nothing). A cricket match
    also gets its toss (home wins and bats) and, if the event has none yet, 5 overs
    per innings (P5-21); a kabaddi event without a half length gets 20 minutes (P5-22).
    """
    event = match.event
    if event.sport.clock == Clock.DOWN and event.half_minutes is None:  # P5-22: kabaddi
        Event.objects.filter(pk=event.pk).update(half_minutes=20)
        event.half_minutes = 20
    if event.sport.uses_wickets:
        if event.overs_per_innings is None:
            Event.objects.filter(pk=event.pk).update(overs_per_innings=5)
            event.overs_per_innings = 5
        match.toss_winner, match.toss_choice = match.home_team, "BAT"
        match.save(update_fields=["toss_winner", "toss_choice"])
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
