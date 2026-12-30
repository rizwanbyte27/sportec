"""
Who is on the field, and substitutions (P5-25, PRD v1.12 BR-38, BR-41), for
football and kabaddi: the sports whose points and cards go to a named player.

On the field is replayed, never stored: the starters, then each substitution in
minute order, minus anyone sent off (a red card or a second yellow). Asked "at
minute m", only substitutions up to m and cards before m count, so an event from
earlier, entered late, is checked against the field as it was then.

A substitution is one off (on the field) and one on (in the squad, off the field,
not sent off). Re-entry is unlimited; there is no limit on how many. The newest
one can always be undone; an older one only while neither player has anything
recorded after it.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from apps.meet.models import Player, RosterEntry, Team

from .clock import check_added
from .models import (
    Match,
    PlayerEvent,
    ResultType,
    SquadMember,
    Status,
    Substitution,
    minute_text,
)
from .results import _locked
from .together import refuse_if_someone_else_recorded

SUB_SPORTS = ("football", "kabaddi")
YELLOW, RED = "YELLOW_CARD", "RED_CARD"
CARDS = (YELLOW, RED)


def _before(minute: int, added: int) -> Q:
    """Recorded before this moment: 15+1 comes after 15 and before 16 (BR-58)."""
    return Q(minute__lt=minute) | Q(minute=minute, added_minute__lt=added)


def _after(minute: int, added: int) -> Q:
    return Q(minute__gt=minute) | Q(minute=minute, added_minute__gt=added)


def sent_off(
    match: Match, player: Player, before_minute: int | None = None, before_added: int = 0
) -> bool:
    """
    BR-39: a red card, or a second yellow, in this match. Worked out from the cards,
    not stored, so undoing the second yellow brings the player back.

    `before_minute`: only cards before that minute count, so a goal or card from
    earlier, entered late (live, or as a correction), is not refused (P5-23 review).
    A card without a minute can't be placed, so it always counts.
    """
    return player.pk in sent_off_ids(match, before_minute, before_added, player=player)


def sent_off_ids(
    match: Match, before_minute: int | None = None, before_added: int = 0, player=None
) -> set[int]:
    """The players sent off in this match (BR-39): one query, for a whole field."""
    cards = PlayerEvent.objects.filter(match=match, stat_type__code__in=CARDS)
    if player is not None:
        cards = cards.filter(player=player)
    if before_minute is not None:
        cards = cards.filter(Q(minute__isnull=True) | _before(before_minute, before_added))
    yellows: dict[int, int] = {}
    gone = set()
    for player_id, code in cards.exclude(player=None).values_list("player_id", "stat_type__code"):
        if code == RED:
            gone.add(player_id)
        else:
            yellows[player_id] = yellows.get(player_id, 0) + 1
            if yellows[player_id] >= 2:
                gone.add(player_id)
    return gone


def uses_subs(match: Match) -> bool:
    """Football and kabaddi with a match-day squad (P5-20); older matches use the roster."""
    return match.event.sport.code in SUB_SPORTS and SquadMember.objects.filter(match=match).exists()


def on_field(
    match: Match, team: Team, at_minute: int | None = None, at_added: int = 0
) -> list[RosterEntry]:
    """
    The team's players on the field (BR-38), in shirt-number order: now, or at a
    minute (substitutions up to it, cards before it).
    """
    starters = SquadMember.objects.filter(match=match, roster_entry__team=team, is_starter=True)
    playing = {place.roster_entry_id for place in starters}
    subs = Substitution.objects.filter(match=match, team=team)
    if at_minute is not None:
        subs = subs.filter(_before(at_minute, at_added + 1))
    for sub in subs.order_by("minute", "added_minute", "created_at", "pk"):
        playing.discard(sub.player_off_id)
        playing.add(sub.player_on_id)
    entries = (
        RosterEntry.objects.filter(pk__in=playing)
        .select_related("player")
        .order_by("jersey_number", "player__full_name")
    )
    gone = sent_off_ids(match, at_minute, at_added)
    return [e for e in entries if e.player_id not in gone]


def is_on_field(
    match: Match, team: Team, player: Player, at_minute: int | None = None, at_added: int = 0
) -> bool:
    return any(e.player_id == player.pk for e in on_field(match, team, at_minute, at_added))


def off_field(match: Match, team: Team) -> list[RosterEntry]:
    """Squad players who could come on now: not on the field, not sent off."""
    playing = {e.pk for e in on_field(match, team)}
    gone = sent_off_ids(match)
    squad = (
        SquadMember.objects.filter(match=match, roster_entry__team=team)
        .select_related("roster_entry__player")
        .order_by("roster_entry__jersey_number", "roster_entry__player__full_name")
    )
    return [
        place.roster_entry
        for place in squad
        if place.roster_entry_id not in playing and place.roster_entry.player_id not in gone
    ]


def describe(sub: Substitution) -> str:
    """One timeline line: "60' · Substitution · Kunal on, Rohan off (COMP)"."""
    return (
        f"{sub.when} · Substitution · {sub.player_on.player.full_name} on, "
        f"{sub.player_off.player.full_name} off ({sub.team.label})"
    )


@transaction.atomic
def record(
    *,
    actor,
    match: Match,
    team: Team,
    off: RosterEntry,
    on: RosterEntry,
    minute: int | None,
    added: int = 0,
    request_key=None,
    seen: str | None = None,
) -> Substitution:
    """One off, one on, at a minute (BR-38). A repeated `request_key` counts once."""
    match = _locked(match, actor)
    if request_key is not None:
        existing = Substitution.objects.filter(request_key=request_key).first()
        if existing is not None:
            existing.already_recorded = True
            return existing
    refuse_if_someone_else_recorded(match, actor, seen)  # P5-28a, BR-55
    # Live, or as a correction once finished (like events, FR-33): a substitution
    # forgotten during the match can be added so the goals after it can be.
    if match.status == Status.SCHEDULED:
        raise ValidationError(f"{match} hasn't started: start it before substitutions.")
    if match.result_type != ResultType.PLAYED:
        raise ValidationError(
            f"{match} was a {match.get_result_type_display().lower()}, so it has no substitutions."
        )
    if not uses_subs(match):
        raise ValidationError(f"{match.event.sport} matches have no substitutions here.")
    if team.pk not in (match.home_team_id, match.away_team_id):
        raise ValidationError(f"{team.label} is not playing in {match}.")
    if minute is None or not 0 <= minute <= 200:
        raise ValidationError({"minute": "Give the minute of the substitution."})
    if problem := check_added(match, minute, added):
        raise ValidationError({"minute": problem})
    when = minute_text(minute, added)
    errors = {}
    playing = {e.pk for e in on_field(match, team, minute, added)}
    if off is None or off.team_id != team.pk or off.pk not in playing:
        errors["off"] = f"Pick a {team.label} player on the field at {when}."
    if on is None or on.team_id != team.pk:
        errors["on"] = f"Pick a {team.label} squad player to come on."
    elif not SquadMember.objects.filter(match=match, roster_entry=on).exists():
        errors["on"] = f"{on.player.full_name} is not in {team.label}'s squad for this match."
    elif on.pk in playing:
        errors["on"] = f"{on.player.full_name} is already on the field at {when}."
    elif sent_off(match, on.player, minute, added + 1):
        errors["on"] = f"{on.player.full_name} was sent off and can't come back on."
    if errors:
        raise ValidationError(errors)
    # The minute must not rewrite later history (BR-41): the player going off has
    # nothing recorded after it, and neither player is in a later substitution.
    later = (
        PlayerEvent.objects.filter(_after(minute, added), match=match, player=off.player).exists()
        or Substitution.objects.filter(_after(minute, added), match=match)
        .filter(Q(player_off__in=[off, on]) | Q(player_on__in=[off, on]))
        .exists()
    )
    if later:
        name = off.player.full_name
        raise ValidationError(
            {"minute": f"{name} has later events or substitutions: check the minute."}
        )
    sub = Substitution.objects.create(
        match=match,
        team=team,
        player_off=off,
        player_on=on,
        minute=minute,
        added_minute=added,
        request_key=request_key,
        created_by=actor,
    )
    match.updated_by = actor
    match.save(update_fields=["updated_by", "updated_at"])  # live pages poll on it
    sub.already_recorded = False
    return sub


@transaction.atomic
def delete(*, actor, sub: Substitution) -> Match:
    """BR-41: undo the newest substitution, or delete an older one with nothing after it."""
    match = _locked(sub.match, actor)
    sub = Substitution.objects.select_related("player_off", "player_on").get(pk=sub.pk)
    players = [sub.player_off.player_id, sub.player_on.player_id]
    later = PlayerEvent.objects.filter(
        match=match, player_id__in=players, created_at__gt=sub.created_at
    ).exists() or (
        Substitution.objects.filter(match=match, created_at__gt=sub.created_at)
        .filter(Q(player_off__player_id__in=players) | Q(player_on__player_id__in=players))
        .exists()
    )
    if later:
        raise ValidationError(
            "Later events or substitutions involve these players: undo those first."
        )
    sub.delete()
    match.updated_by = actor
    match.save(update_fields=["updated_by", "updated_at"])
    return match
