"""
Player events (P5-11, BR-18–23, FR-32, FR-33): record and delete what players
did in a match. In Football, Kabaddi and Cricket the match score is a cached sum
of these events' effects (BR-20): every record or delete moves it in the same
transaction, with the match row locked, so the score always equals a recount.

Each StatType declares its own effect (field, amount, own side or opponent's),
so there is no per-sport code: change = effect_amount × value.

When:
- SCHEDULED: refused (start the match first).
- LIVE: record and delete (undo) freely.
- COMPLETED: a correction (FR-33). A scoring correction re-settles the result
  with the same rules as a result correction (results._settle); if it leaves a
  knockout level, the match goes back to LIVE so its decider can be entered.
- A walkover or disqualification has no score (BR-27): its events are frozen.

There is no "edit": delete the event and record it again (PRD v1.9 decision).
"""

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.meet.models import Player, StatType, Team

from . import squads, subs
from .clock import check_added
from .models import (
    DecidedBy,
    Match,
    PlayerEvent,
    ResultType,
    Stage,
    Status,
    minute_text,
)
from .results import _locked, _refuse_if_winner_plays_on, _settle, decider_for, needs_decider
from .services import check_knockouts_still_qualify
from .subs import CARDS, RED, YELLOW, sent_off  # noqa: F401 (part of this module's API)
from .together import refuse_if_someone_else_recorded

MAX_WICKETS = 10
ALL_OUT = "ALL_OUT"
ALL_OUT_WITH = ("RAID_POINT", "TACKLE_POINT")  # BR-42: what can cause an all out
ASSIST = "ASSIST"
ASSIST_WITH = ("GOAL",)  # P5-23: penalty goals and own goals have no assist


# ── Effects ───────────────────────────────────────────────────────────────


def effect(match: Match, stat_type: StatType, team_id: int, value: int):
    """
    (column, change) this event makes to the match, or None for a stat only.
    E.g. an own goal by MECH in COMP v MECH is ("home_score", 1).
    """
    if stat_type.effect_field == StatType.EffectField.NONE:
        return None
    own_is_home = team_id == match.home_team_id
    is_home = own_is_home if stat_type.effect_side == StatType.EffectSide.OWN else not own_is_home
    field = "score" if stat_type.effect_field == StatType.EffectField.SCORE else "wickets"
    return f"{'home' if is_home else 'away'}_{field}", stat_type.effect_amount * value


def recount(match: Match) -> dict[str, int]:
    """The score columns as the sum of the match's events (what the cache must equal)."""
    totals = {"home_score": 0, "away_score": 0}
    if match.event.sport.uses_wickets:
        totals.update(home_wickets=0, away_wickets=0)
    for event in match.events.select_related("stat_type"):
        change = effect(match, event.stat_type, event.team_id, event.value)
        if change:
            column, amount = change
            totals[column] += amount
    return totals


def _apply(match: Match, change, sign: int) -> None:
    if change is None:
        return
    column, amount = change
    new_value = (getattr(match, column) or 0) + sign * amount
    if column.endswith("wickets") and new_value > MAX_WICKETS:
        side = match.home_team if column.startswith("home") else match.away_team
        raise ValidationError(f"{side.label} already has {MAX_WICKETS} wickets down.")
    if new_value < 0:  # only if the stored score no longer matches the events
        raise ValidationError(
            "The score is out of step with its events. Run `manage.py check_scores`."
        )
    setattr(match, column, new_value)


def describe_with_links(event: PlayerEvent) -> str:
    """One timeline line for an event and what was saved with it.

    "… + All out" for kabaddi; "…, assist Kunal" for a goal's assist (P5-23).
    """
    text = describe(event)
    for linked in event.linked.all():
        if linked.stat_type.code == ASSIST and linked.player is not None:
            text += f", assist {linked.player.full_name}"
        else:
            text += f" + {linked.stat_type.label}"
    return text


def timeline(rows) -> list[tuple[PlayerEvent, str]]:
    """
    The timeline lines for a match's main events in recording order (FR-41): each
    with what was saved with it, and a player's second yellow marked (BR-39).
    """
    yellows: dict[int, int] = {}
    lines = []
    for event in rows:
        text = describe_with_links(event)
        if event.stat_type.code == YELLOW and event.player_id is not None:
            yellows[event.player_id] = yellows.get(event.player_id, 0) + 1
            if yellows[event.player_id] == 2:
                text += " · 2nd yellow: sent off"
        elif event.stat_type.code == RED:
            text += " · sent off"
        lines.append((event, text))
    return lines


def describe(event: PlayerEvent) -> str:
    """One timeline line (FR-41): "23' · Goal · Rohan (COMP)", "Over 14 · Team runs +2 (IT)"."""
    stat_type = event.stat_type
    what = stat_type.label
    if stat_type.code == "BAT":  # cricket runs off the bat: "Runs 4"; 0 is a dot ball (P5-29)
        what = "Dot ball" if event.value == 0 else f"{what} {event.value}"
    elif stat_type.code == "SWAP":
        pass
    elif stat_type.player_rule == StatType.PlayerRule.NONE:
        what += f" +{stat_type.effect_amount * event.value}"
    elif event.value > 1:
        what += f" ×{event.value}"  # a kabaddi raid ×3
    if event.minute is not None:
        when = event.when
    elif event.over_number is not None:
        when = f"Over {event.over_number}"
    else:
        when = ""
    if event.player is not None:
        who = f"{event.player.full_name} ({event.team.label})"
    elif stat_type.player_rule == StatType.PlayerRule.NONE:
        who = f"({event.team.label})"
    else:
        who = f"not recorded ({event.team.label})"
    return " · ".join(part for part in (when, what, who) if part)


# ── Shared checks ─────────────────────────────────────────────────────────


def _require_open_for_events(match: Match) -> None:
    if match.status == Status.SCHEDULED:
        raise ValidationError(f"{match} hasn't started: start it before recording events.")
    if match.result_type != ResultType.PLAYED:
        raise ValidationError(
            f"{match} was a {match.get_result_type_display().lower()}, so it has no score."
        )


def _resettle_if_completed(match: Match, old_winner: Team | None) -> None:
    """A correction to a completed match's score: decide the result again (P5-08 rules)."""
    if match.status != Status.COMPLETED:
        return
    if needs_decider(match):
        # The score is now level but no decider was played on record: reopen the
        # match so the admin enters it and finishes the match again.
        match.status = Status.LIVE
        match.winner = None
        match.decided_by = DecidedBy.NONE
        match.home_tiebreak = match.away_tiebreak = None
    else:
        _settle(match, picked_winner=match.winner)
    _refuse_if_winner_plays_on(match, old_winner)


def _touch(match: Match, actor) -> None:
    """
    A stat-only change leaves the score alone but changes the timeline: move
    the match's updated_at, so live pages polling for changes (P5-12) see it.
    """
    match.updated_by = actor
    match.save(update_fields=["updated_by", "updated_at"])


def _after_save(match: Match) -> None:
    if match.stage == Stage.GROUP:  # BR-11: the knockouts may already be drawn
        check_knockouts_still_qualify(match.event)


# ── Record ────────────────────────────────────────────────────────────────


@transaction.atomic
def record_event(
    *,
    actor,
    match: Match,
    stat_type: StatType,
    team: Team,
    player: Player | None = None,
    value: int = 1,
    minute: int | None = None,
    added: int = 0,
    over_number: int | None = None,
    request_key=None,
    over=None,
    out_end: str = "",
    incoming_batter=None,
    all_out: bool = False,
    assist: Player | None = None,
    seen: str | None = None,
) -> PlayerEvent:
    """
    FR-32 (live) and FR-33 (correction): record one player event.

    Cricket with innings (P5-21) records balls through `competition.cricket`,
    which checks the innings and passes `over` (and a wicket's details); a ball
    without its over is refused here, so no path can skip those checks.

    `request_key` makes a resubmitted form harmless: if an event with that key
    exists, it is returned unchanged with `already_recorded = True`. The match
    row lock below makes a second, simultaneous request wait and then see it.
    `seen` (together.seen_token) refuses a save made without seeing another admin's.
    """
    match = _locked(match, actor)
    if request_key is not None:
        existing = PlayerEvent.objects.filter(request_key=request_key).first()
        if existing is not None:
            existing.already_recorded = True
            return existing
    refuse_if_someone_else_recorded(match, actor, seen)  # P5-28a, BR-55
    _require_open_for_events(match)
    # A cricket match started under P5-21 rules (it copied its overs at Start)
    # takes balls only through competition.cricket, which passes the over.
    if over is None and match.event.sport.uses_wickets and match.overs_per_innings is not None:
        raise ValidationError("Record cricket balls with the innings controls.")

    errors: dict[str, str] = {}
    if stat_type.sport_id != match.event.sport_id:
        errors["stat_type"] = f"{stat_type.label} is not a {match.event.sport} event."
    if team.pk not in (match.home_team_id, match.away_team_id):
        errors["team"] = f"{team.label} is not playing in {match}."

    rule = stat_type.player_rule
    if rule == StatType.PlayerRule.NONE and player is not None:
        errors["player"] = f"{stat_type.label} is a team event: no player."
    elif rule == StatType.PlayerRule.REQUIRED and player is None:
        errors["player"] = f"Pick the player for the {stat_type.label.lower()}."
    elif player is not None and "team" not in errors and not squads.may_play(match, team, player):
        # BR-32 (was BR-19): the match's squad; the roster for a match from before P5-20.
        where = "squad for this match" if squads.has_squad(match) else "roster"
        errors["player"] = f"{player.full_name} is not in {team.label}'s {where}."

    if not stat_type.value_min <= value <= stat_type.value_max:
        errors["value"] = (
            f"{stat_type.label}: between {stat_type.value_min} and {stat_type.value_max}."
        )
    if minute is not None and minute > 200:
        errors["minute"] = "A minute between 0 and 200."
    elif problem := check_added(match, minute, added):  # P5-43, BR-58
        errors["minute"] = problem
    if over_number is not None and over_number > 50:
        errors["over_number"] = "An over between 0 and 50."
    if all_out and stat_type.code not in ALL_OUT_WITH:
        errors["all_out"] = f"An all out comes with raid or tackle points, not a {stat_type.label}."
    # BR-39: a player sent off takes no further part in this match.
    if player is not None and "player" not in errors and sent_off(match, player, minute, added):
        errors["player"] = f"{player.full_name} was sent off in this match."
    # BR-38 (P5-25): football and kabaddi credit only a player on the field then.
    elif (
        player is not None
        and "player" not in errors
        and "team" not in errors
        and subs.uses_subs(match)
        and not subs.is_on_field(match, team, player, minute, added)
    ):
        when = f" at {minute_text(minute, added)}" if minute is not None else ""
        errors["player"] = f"{player.full_name} is not on the field{when}."
    if assist is not None:  # P5-23: saved with its goal
        if stat_type.code not in ASSIST_WITH:
            errors["assist"] = f"A {stat_type.label.lower()} has no assist."
        elif assist == player:
            errors["assist"] = "The scorer can't assist their own goal."
        elif "team" not in errors and not squads.may_play(match, team, assist):
            errors["assist"] = f"{assist.full_name} is not in {team.label}'s squad for this match."
        elif sent_off(match, assist, minute, added):
            errors["assist"] = f"{assist.full_name} was sent off in this match."
        elif subs.uses_subs(match) and not subs.is_on_field(match, team, assist, minute, added):
            errors["assist"] = f"{assist.full_name} is not on the field."
    if errors:
        raise ValidationError(errors)

    old_winner = match.winner
    change = effect(match, stat_type, team.pk, value)
    _apply(match, change, +1)
    event = PlayerEvent.objects.create(
        match=match,
        stat_type=stat_type,
        team=team,
        player=player,
        value=value,
        minute=minute,
        added_minute=added,
        over_number=over.number if over is not None else over_number,
        over=over,
        out_end=out_end,
        incoming_batter=incoming_batter,
        request_key=request_key,
        created_by=actor,
    )
    if all_out:
        # BR-42: +2 to the same team, saved by the same Update score and linked, so
        # one Undo or Delete removes both.
        all_out_type = StatType.objects.get(sport=stat_type.sport, code=ALL_OUT)
        extra = effect(match, all_out_type, team.pk, 1)
        _apply(match, extra, +1)
        PlayerEvent.objects.create(
            match=match,
            stat_type=all_out_type,
            team=team,
            minute=minute,
            added_minute=added,
            linked_to=event,
            created_by=actor,
        )
        change = change or extra
    if assist is not None:  # P5-23: linked, so one Undo or Delete removes both
        PlayerEvent.objects.create(
            match=match,
            stat_type=StatType.objects.get(sport=stat_type.sport, code=ASSIST),
            team=team,
            player=assist,
            minute=minute,
            added_minute=added,
            linked_to=event,
            created_by=actor,
        )
    if change:
        _resettle_if_completed(match, old_winner)
        match.updated_by = actor
        match.save()
        _after_save(match)
    else:
        _touch(match, actor)
    event.already_recorded = False
    return event


# ── Delete (undo, or a correction) ────────────────────────────────────────


@transaction.atomic
def delete_event(*, actor, event: PlayerEvent) -> Match:
    """Undo a live event, or remove a wrong one from a completed match (FR-32, FR-33)."""
    match = _locked(event.match, actor)
    _require_open_for_events(match)
    event = PlayerEvent.objects.select_related("stat_type").get(pk=event.pk)
    if event.over_id is not None:
        # P5-21 review: a cricket innings is replayed ball by ball (strike, who came
        # in, whether it is over), so only the newest ball can go: later ones depend
        # on it. Undo walks back one ball at a time.
        newest = (
            PlayerEvent.objects.filter(match=match, over__isnull=False)
            .order_by("created_at", "pk")
            .last()
        )
        if newest.pk != event.pk:
            raise ValidationError("Undo back to it: later balls depend on it.")

    if event.linked_to_id is not None:
        # It was saved with another event: remove that one, and this goes with it.
        return delete_event(actor=actor, event=event.linked_to)
    old_winner = match.winner
    change = effect(match, event.stat_type, event.team_id, event.value)
    _apply(match, change, -1)
    for linked in event.linked.select_related("stat_type"):  # e.g. its All out
        extra = effect(match, linked.stat_type, linked.team_id, linked.value)
        _apply(match, extra, -1)
        change = change or extra
    event.delete()  # its linked events go with it (CASCADE)
    if change:
        _resettle_if_completed(match, old_winner)
        match.updated_by = actor
        match.save()
        _after_save(match)
    else:
        _touch(match, actor)
    return match


def reopened_for_decider(match: Match) -> str:
    """The message to show when a correction sent a completed match back to LIVE."""
    decider = decider_for(match)
    label = DecidedBy(decider).label.lower() if decider else "decider"
    return (
        f"The score is now level, so the match is live again. Make any other corrections, "
        f"then enter the {label} if it's still level, and finish it."
    )
