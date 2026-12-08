"""
Match-day squads (P5-20, PRD v1.12 BR-32, BR-35, BR-53): the roster is the
department's whole entry; a squad is who plays this match, starters and bench.

- A team event can't start until both squads have exactly the event's number of
  players on the field (`Event.squad_min`) as starters; singles and doubles take
  their roster automatically at Start.
- Only squad players appear in player events. A match that was already live or
  finished before P5-20 has no squad, and keeps using the roster.
- A squad can change while the match is live (a late arrival, a mistake), but a
  player with events in the match stays in it; once the match is finished, its
  squads are fixed.
- A roster player in any squad can't be removed from the roster (PROTECT, BR-35).

Kept free of `results` and `events` (they call into this module), so it locks
the match row itself.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from apps.accounts.permissions import require_event_permission
from apps.meet.models import EntryKind, Player, RosterEntry, Team

from .models import Match, PlayerEvent, ResultType, SquadMember, Status

STARTER, BENCH = "start", "bench"


def is_team_event(match: Match) -> bool:
    return match.event.entry_kind == EntryKind.TEAM


def has_squad(match: Match) -> bool:
    """False for a match that was live or finished before P5-20 (it uses the roster)."""
    return match.squad.exists()


def may_play(match: Match, team: Team, player: Player) -> bool:
    """BR-32: in this match's squad for `team`; the roster for an older match."""
    if has_squad(match):
        return SquadMember.objects.filter(
            match=match, roster_entry__team=team, roster_entry__player=player
        ).exists()
    return RosterEntry.objects.filter(team=team, player=player).exists()


def players_for(match: Match, team: Team) -> list[RosterEntry]:
    """Who an event panel offers: the squad, starters first; the roster for an older match."""
    if has_squad(match):
        places = (
            SquadMember.objects.filter(match=match, roster_entry__team=team)
            .select_related("roster_entry__player")
            .order_by(
                "-is_starter", "roster_entry__jersey_number", "roster_entry__player__full_name"
            )
        )
        return [place.roster_entry for place in places]
    return list(team.roster.select_related("player").order_by("jersey_number", "player__full_name"))


def lineups(match: Match) -> list[dict]:
    """
    The public match page's line-ups (P5-20): per team, its starters and bench, in
    one query. Empty for a match without squads. Names and numbers only.
    """
    places = (
        SquadMember.objects.filter(match=match)
        .select_related("roster_entry__player")
        .order_by("roster_entry__jersey_number", "roster_entry__player__full_name")
    )
    by_team = {match.home_team_id: ([], []), match.away_team_id: ([], [])}
    for place in places:
        starters, bench = by_team[place.roster_entry.team_id]
        (starters if place.is_starter else bench).append(place.roster_entry)
    if not any(starters or bench for starters, bench in by_team.values()):
        return []
    return [
        {"team": team, "starters": by_team[team.pk][0], "bench": by_team[team.pk][1]}
        for team in (match.home_team, match.away_team)
    ]


def picks(match: Match, team: Team) -> dict[int, str]:
    """
    The squad form's starting values, roster entry id -> "start" / "bench": this
    match's saved squad, else the team's most recent other match with a squad (so a
    team that plays again changes only what differs). Players since removed from the
    roster drop out.
    """
    source = match
    if not SquadMember.objects.filter(match=match, roster_entry__team=team).exists():
        # The squad the team saved most recently: "last time" for the admin. Not the
        # latest date, which puts undated and future matches first (review fix).
        latest = (
            SquadMember.objects.filter(roster_entry__team=team)
            .exclude(match=match)
            .order_by("-created_at", "-pk")
            .first()
        )
        if latest is None:
            return {}
        source = latest.match_id
    return {
        entry_id: STARTER if starter else BENCH
        for entry_id, starter in SquadMember.objects.filter(
            match=source, roster_entry__team=team
        ).values_list("roster_entry_id", "is_starter")
    }


def starters_needed(match: Match) -> int:
    return match.event.squad_min


def _locked(match: Match, actor) -> Match:
    match = (
        Match.objects.select_for_update()
        .select_related("event__sport", "home_team", "away_team")
        .get(pk=match.pk)
    )
    require_event_permission(actor, match.event)
    return match


@transaction.atomic
def save_squad(*, actor, match: Match, team: Team, starters, bench) -> list[SquadMember]:
    """
    Replace `team`'s squad for `match` with these roster entries (ids). Exactly the
    event's number of starters; every entry on that team's roster; nobody twice.
    """
    match = _locked(match, actor)
    if match.result_type != ResultType.PLAYED:
        raise ValidationError(
            f"{match} was a {match.get_result_type_display().lower()}: no squads."
        )
    if match.status == Status.COMPLETED:
        raise ValidationError(f"{match} is finished, so its squads are fixed.")
    if team.pk not in (match.home_team_id, match.away_team_id):
        raise ValidationError(f"{team.label} is not playing in {match}.")
    starters, bench = {int(pk) for pk in starters}, {int(pk) for pk in bench}
    if starters & bench:
        raise ValidationError("A player is either a starter or on the bench, not both.")
    wanted = starters | bench
    entries = {
        entry.pk: entry
        for entry in RosterEntry.objects.filter(team=team, pk__in=wanted).select_related("player")
    }
    if len(entries) != len(wanted):
        raise ValidationError(f"Pick only players on {team.label}'s roster.")
    needed = starters_needed(match)
    if len(starters) != needed:
        raise ValidationError(
            f"{team.label} needs exactly {needed} starters ({len(starters)} picked)."
        )

    current = {
        place.roster_entry_id: place for place in match.squad.filter(roster_entry__team=team)
    }
    # P5-25: once a substitution is made, the starters are history; changes go
    # through substitutions (a late arrival can still join the bench).
    if match.substitutions.filter(team=team).exists():
        was = {pk for pk, place in current.items() if place.is_starter}
        if was != starters:
            raise ValidationError(
                "The starters are fixed after the first substitution: use a substitution."
            )
    leaving = [current[pk] for pk in current.keys() - wanted]
    if leaving and match.status == Status.LIVE:
        busy = set(
            PlayerEvent.objects.filter(
                match=match, team=team, player__in=[p.roster_entry.player_id for p in leaving]
            ).values_list("player__full_name", flat=True)
        )
        # P5-25: a player in a substitution is part of the match's history too.
        gone = [p.roster_entry_id for p in leaving]
        for sub in match.substitutions.filter(
            Q(player_off__in=gone) | Q(player_on__in=gone)
        ).select_related("player_off__player", "player_on__player"):
            busy |= {e.player.full_name for e in (sub.player_off, sub.player_on) if e.pk in gone}
        if busy:
            raise ValidationError(
                f"{', '.join(sorted(busy))} already {'has' if len(busy) == 1 else 'have'} "
                "events in this match, so they stay in the squad."
            )
    SquadMember.objects.filter(pk__in=[place.pk for place in leaving]).delete()
    for pk in wanted:
        place = current.get(pk)
        if place is None:
            SquadMember.objects.create(match=match, roster_entry_id=pk, is_starter=pk in starters)
        elif place.is_starter != (pk in starters):
            place.is_starter = pk in starters
            place.save(update_fields=["is_starter"])
    match.updated_by = actor
    match.save(update_fields=["updated_by", "updated_at"])
    return list(match.squad.filter(roster_entry__team=team))


def undo_auto_squads(match: Match) -> None:
    """Undo start: a singles/doubles squad was filled by Start, so it goes with it (BR-35)."""
    if not is_team_event(match):
        match.squad.all().delete()


def ready_to_start(match: Match) -> None:
    """
    Called by results.start_match, inside its transaction: a team event needs both
    squads complete (BR-32); singles and doubles take their roster as the squad.
    """
    if not is_team_event(match):
        for team in (match.home_team, match.away_team):
            for entry in team.roster.all():
                SquadMember.objects.get_or_create(
                    match=match, roster_entry=entry, defaults={"is_starter": True}
                )
        return
    needed = starters_needed(match)
    missing = [
        team.label
        for team in (match.home_team, match.away_team)
        if SquadMember.objects.filter(match=match, roster_entry__team=team, is_starter=True).count()
        != needed
    ]
    if missing:
        raise ValidationError(
            f"Save the squad first: {' and '.join(missing)} "
            f"{'needs' if len(missing) == 1 else 'need'} {needed} starters."
        )
