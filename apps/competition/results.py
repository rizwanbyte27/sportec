"""
Match results (P5-08): start, score, finish, walkover/disqualification and
correction. Every write takes the acting admin as `actor`, checks their event
permission first (FR-12), locks the match row, and records `updated_by`.

Who won is decided in one place, `_settle`, for both finishing and correcting:

1. Scores differ: the higher score wins.
2. Level, in a group or league match of a sport that allows draws: a draw.
3. Level otherwise (BR-07, BR-29): the sport's decider settles it.
   Penalties and five raids have their own score (home/away_tiebreak) and the
   winner follows from it; a super over or Armageddon records only the winner,
   picked by the admin. A best-of-3 sport has no decider: it can't end level.

In Football, Kabaddi and Cricket the score changes only through player events
(BR-20, P5-11), so the manual score controls here refuse them.

Locking: the score buttons read-modify-write one row. `select_for_update` makes
a second admin's tap wait for the first, so no tap is lost.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.permissions import require_event_permission
from apps.meet.models import Clock, Sport, StatType, Team

from . import squads
from .models import ClockPeriod, DecidedBy, Match, MatchSet, ResultType, SetPoint, Stage, Status
from .services import check_knockouts_still_qualify

# BR-07, BR-29: how each sport settles a level match that needs a winner.
# Sports missing here are best-of-3 (volleyball, throwball, tug of war, carrom,
# table tennis): they can't end level.
DECIDERS = {
    "football": DecidedBy.PENALTIES,
    "kabaddi": DecidedBy.FIVE_RAIDS,
    "cricket": DecidedBy.SUPER_OVER,
    "chess": DecidedBy.ARMAGEDDON,
}
SCORED_DECIDERS = {DecidedBy.PENALTIES, DecidedBy.FIVE_RAIDS}

KNOCKOUT_ORDER = [Stage.R16, Stage.QF, Stage.SF, Stage.FINAL]
SIDES = ("home", "away")
SCORE_FIELDS = ("score", "tiebreak")


# ── Questions about a match (used by the screens too) ─────────────────────


def scores_by_events(sport: Sport) -> bool:
    """BR-20: does this sport's score come from player events?"""
    return sport.stat_types.exclude(effect_field=StatType.EffectField.NONE).exists()


def best_of(match: Match) -> int:
    """A set match's best-of: its own copy (BR-34), else its event's (a match started earlier)."""
    return match.best_of or match.event.best_of or 3


def sets_to_win(match: Match) -> int:
    return (best_of(match) + 1) // 2


def decider_for(match: Match) -> str | None:
    return DECIDERS.get(match.event.sport.code)


def needs_decider(match: Match) -> bool:
    """Level score, and the match can't end as a draw."""
    level = match.home_score == match.away_score
    can_draw = not match.is_knockout and match.event.sport.allows_draw
    return level and not can_draw


def penalties_due(match: Match) -> bool:
    """
    BR-40 (P5-24): a level match that needs its decider score may take it now. In
    football with the clock in use, only at full time (if extra time isn't played)
    or at the end of extra time; a match scored without the clock: whenever level.
    """
    if not needs_decider(match):
        return False
    if match.event.sport.clock != Clock.UP or match.clock_period == ClockPeriod.NOT_STARTED:
        return True
    return match.clock_period in (ClockPeriod.FULL_TIME, ClockPeriod.ET_END)


def winner_is_picked(match: Match) -> bool:
    """The admin names the winner (super over, Armageddon) instead of a score showing it."""
    decider = decider_for(match)
    return needs_decider(match) and decider is not None and decider not in SCORED_DECIDERS


# ── Lifecycle ─────────────────────────────────────────────────────────────


def _locked(match: Match, actor) -> Match:
    match = (
        Match.objects.select_for_update()
        .select_related("event__sport", "home_team", "away_team")
        .get(pk=match.pk)
    )
    require_event_permission(actor, match.event)
    return match


def _require_status(match: Match, status: str, action: str) -> None:
    if match.status != status:
        raise ValidationError(
            f"{match} is {match.get_status_display().lower()}, so it can't be {action}."
        )


@transaction.atomic
def start_match(*, actor, match: Match) -> Match:
    match = _locked(match, actor)
    _require_status(match, Status.SCHEDULED, "started")
    if not match.event.is_active:
        raise ValidationError(f"{match.event} is not being held this year.")
    sport = match.event.sport
    if sport.uses_sets:  # P5-19, BR-34: the match keeps the best-of it started with
        if match.event.best_of is None:
            raise ValidationError(
                f"{match.event} has no number of sets yet: a College Admin sets it in the admin."
            )
        match.best_of = match.event.best_of
    if sport.uses_wickets:  # P5-21: the toss (BR-43) and the overs (BR-34) first
        if match.toss_winner_id is None:
            raise ValidationError("Record the toss first.")
        if match.event.overs_per_innings is None:
            raise ValidationError(
                f"{match.event} has no overs per innings yet: a College Admin sets it in the admin."
            )
        match.overs_per_innings = match.event.overs_per_innings
        match.max_overs_per_bowler = match.event.max_overs_per_bowler  # P5-26; empty = none
    if sport.clock != Clock.NONE:  # P5-22, BR-36: the half length, copied
        if sport.clock == Clock.DOWN and match.event.half_minutes is None:
            raise ValidationError(
                f"{match.event} has no half length yet: a College Admin sets it in the admin."
            )
        match.half_minutes = match.event.half_minutes
    squads.ready_to_start(match)  # P5-20, BR-32: both squads picked
    match.status = Status.LIVE
    if sport.uses_wickets:
        match.home_wickets = match.away_wickets = 0
    match.updated_by = actor
    match.save()
    if sport.uses_sets:
        MatchSet.objects.create(match=match, number=1)
    return match


@transaction.atomic
def undo_start(*, actor, match: Match) -> Match:
    """Back to scheduled after a mistaken Start, while nothing has been scored."""
    match = _locked(match, actor)
    _require_status(match, Status.LIVE, "moved back to scheduled")
    scored = (match.home_score, match.away_score, match.home_wickets or 0, match.away_wickets or 0)
    if any(scored) or match.home_tiebreak is not None:
        raise ValidationError(f"{match} already has a score, so it stays live.")
    if match.events.exists():  # e.g. a save or a tackle at 0-0 (P5-11)
        raise ValidationError(f"{match} already has player events, so it stays live.")
    if SetPoint.objects.filter(match_set__match=match).exists():  # P5-19
        raise ValidationError(f"{match} already has points, so it stays live.")
    if match.substitutions.exists():  # P5-25 review: they fix the starters
        raise ValidationError(f"{match} already has substitutions, so it stays live.")
    match.sets.all().delete()  # only the empty first set is left: it is started again
    squads.undo_auto_squads(match)  # singles/doubles: Start filled them; Start will again
    match.innings.all().delete()  # cricket: an innings opened but not a ball bowled
    match.overs_per_innings = None
    match.max_overs_per_bowler = None
    if match.clock_period:  # P5-22: the clock may have started; nothing was scored
        raise ValidationError(f"{match}'s clock has started, so it stays live.")
    match.half_minutes = None
    match.best_of = None
    match.status = Status.SCHEDULED
    match.home_wickets = match.away_wickets = None
    match.updated_by = actor
    match.save()
    return match


def score_token(match: Match, field: str) -> str:
    """The score a manual panel shows, e.g. "1-0" ("None-None" before a decider starts)."""
    return f"{getattr(match, f'home_{field}')}-{getattr(match, f'away_{field}')}"


@transaction.atomic
def adjust_score(
    *, actor, match: Match, side: str, field: str, delta: int, expected: str | None = None
) -> Match:
    """
    FR-28a: one tap on +1 / -1 (-1 undoes a mis-tap). `expected` (score_token) is the
    score the panel was showing: a double tap finds it already changed and counts once.
    """
    if side not in SIDES or field not in SCORE_FIELDS or delta not in (1, -1):
        raise ValidationError("Unknown score button.")
    match = _locked(match, actor)
    _require_status(match, Status.LIVE, "scored")
    if expected is not None and expected != score_token(match, field):
        raise ValidationError("The score has already changed: check it before changing it again.")
    sport = match.event.sport

    if field == "score" and scores_by_events(sport):
        raise ValidationError(f"{sport} {sport.score_label.lower()} are recorded as player events.")
    if field == "score" and sport.uses_sets:  # P5-19: sets are won with End set
        raise ValidationError(f"{sport} sets are won with points and End set.")
    if field == "tiebreak":
        decider = decider_for(match)
        if decider not in SCORED_DECIDERS or not needs_decider(match):
            raise ValidationError("A tie-breaker score only when a level match needs a winner.")
        if not penalties_due(match):  # P5-24: after full time or extra time
            raise ValidationError("Penalties come after full time or extra time on the clock.")
        if match.home_tiebreak is None:  # first tap starts both sides at 0
            match.home_tiebreak = match.away_tiebreak = 0

    column = f"{side}_{field}"
    new_value = getattr(match, column) + delta
    if new_value < 0:
        raise ValidationError("The score is already 0.")
    setattr(match, column, new_value)
    match.updated_by = actor
    match.save()
    return match


# ── Finishing and correcting ──────────────────────────────────────────────


def _settle(match: Match, picked_winner: Team | None) -> None:
    """Set winner, decided_by and the decider score from the score (see module doc)."""
    home, away = match.home_team, match.away_team
    match.result_type = ResultType.PLAYED
    match.decided_by = DecidedBy.NONE

    if match.home_score != match.away_score:
        match.winner = home if match.home_score > match.away_score else away
        match.home_tiebreak = match.away_tiebreak = None
        return
    if not needs_decider(match):
        match.winner = None  # a draw
        match.home_tiebreak = match.away_tiebreak = None
        return

    sport = match.event.sport
    decider = decider_for(match)
    if decider is None:
        raise ValidationError(f"A {sport} match can't end level. Correct the score first.")
    label = DecidedBy(decider).label.lower()
    if decider in SCORED_DECIDERS:
        if match.home_tiebreak is None or match.home_tiebreak == match.away_tiebreak:
            raise ValidationError(
                f"The score is level: enter the {label} score, and it can't be level."
            )
        match.winner = home if match.home_tiebreak > match.away_tiebreak else away
    else:
        if picked_winner not in (home, away):
            raise ValidationError({"winner": f"The score is level: pick who won the {label}."})
        match.winner = picked_winner
        match.home_tiebreak = match.away_tiebreak = None
    match.decided_by = decider


def _refuse_if_winner_plays_on(match: Match, old_winner: Team | None) -> None:
    """A knockout winner already drawn into a later round can't be swapped out."""
    if old_winner is None or match.winner == old_winner or not match.is_knockout:
        return
    later = KNOCKOUT_ORDER[KNOCKOUT_ORDER.index(match.stage) + 1 :]
    next_match = (
        Match.objects.filter(event=match.event, stage__in=later)
        .filter(Q(home_team=old_winner) | Q(away_team=old_winner))
        .first()
    )
    if next_match:
        raise ValidationError(
            f"{old_winner.label} already plays in the {next_match.get_stage_display()}. "
            "Delete that fixture first."
        )


@transaction.atomic
def finish_match(*, actor, match: Match, winner: Team | None = None) -> Match:
    match = _locked(match, actor)
    _require_status(match, Status.LIVE, "finished")
    if match.event.sport.uses_wickets and match.innings.exists():
        # BR-47: a cricket match finishes once its second innings is over. (Imported
        # here: cricket builds on this module.)
        from .cricket import current

        live = current(match)
        if live.innings.number < 2 or not live.is_over:
            raise ValidationError("A cricket match finishes once the second innings is over.")
    if (
        match.event.sport.clock == Clock.DOWN
        and match.half_minutes is not None
        and match.clock_period != ClockPeriod.FULL_TIME
    ):  # P5-22: kabaddi's time is compulsory
        raise ValidationError("Kabaddi finishes at full time: end the second half on the clock.")
    if match.event.sport.uses_sets:  # BR-51: only once a side has won enough sets
        needed = sets_to_win(match)
        if max(match.home_score, match.away_score) != needed:
            raise ValidationError(
                f"{match} is {match.home_score}–{match.away_score} in sets: "
                f"a best of {best_of(match)} needs {needed} won."
            )
        match.sets.filter(winner__isnull=True, points__isnull=True).delete()
    if needs_decider(match) and not penalties_due(match):  # P5-24, BR-40
        raise ValidationError(
            "The score is level: end normal time (or extra time) on the clock, then "
            "enter the penalties."
        )
    _settle(match, winner)
    _stop_clock(match)
    match.status = Status.COMPLETED
    match.updated_by = actor
    match.save()
    return match


def _stop_clock(match: Match) -> None:
    """
    P5-24 review: a finished match's clock is at an end point, never in a half. A
    correction that later makes a knockout level then shows the penalties at once
    (they are due at full time or the end of extra time), and no clock runs on.
    """
    extra = (ClockPeriod.ET_FIRST, ClockPeriod.ET_BREAK, ClockPeriod.ET_SECOND)
    if match.clock_period in (ClockPeriod.FIRST_HALF, ClockPeriod.BREAK, ClockPeriod.SECOND_HALF):
        end = ClockPeriod.FULL_TIME
    elif match.clock_period in extra:
        end = ClockPeriod.ET_END
    else:
        return  # not started, or already at full time / the end of extra time
    if match.clock_running_since is not None:
        played = int((timezone.now() - match.clock_running_since).total_seconds())
        match.clock_banked_seconds += max(0, played)
        match.clock_running_since = None
    match.clock_period = end


@transaction.atomic
def record_walkover(*, actor, match: Match, winner: Team, result_type: str) -> Match:
    """BR-27: the opponent didn't turn up or was disqualified. Winner, no score."""
    if result_type not in (ResultType.WALKOVER, ResultType.DISQUALIFIED):
        raise ValidationError("Pick walkover or disqualification.")
    match = _locked(match, actor)
    if winner not in (match.home_team, match.away_team):
        raise ValidationError({"winner": "Pick one of the two entries."})
    old_winner = match.winner if match.status == Status.COMPLETED else None
    match.status = Status.COMPLETED
    match.result_type = result_type
    match.winner = winner
    match.decided_by = DecidedBy.NONE
    match.home_score = match.away_score = 0
    match.sets.all().delete()  # BR-53: a walkover has no sets
    match.substitutions.all().delete()  # ... no substitutions (P5-25 review)
    match.squad.all().delete()  # ... and no squads (review fix, P5-20)
    match.home_wickets = match.away_wickets = None
    match.home_tiebreak = match.away_tiebreak = None
    _refuse_if_winner_plays_on(match, old_winner)
    match.updated_by = actor
    match.save()
    if match.stage == Stage.GROUP:  # BR-11: the knockouts may already be drawn
        check_knockouts_still_qualify(match.event)
    return match


@transaction.atomic
def correct_result(
    *,
    actor,
    match: Match,
    home_score: int,
    away_score: int,
    home_tiebreak: int | None = None,
    away_tiebreak: int | None = None,
    winner: Team | None = None,
) -> Match:
    """FR-28: fix a completed, played match. Standings follow (ADR 0005)."""
    match = _locked(match, actor)
    _require_status(match, Status.COMPLETED, "corrected")
    if match.result_type != ResultType.PLAYED:
        raise ValidationError(f"{match} was a {match.get_result_type_display().lower()}.")
    sport = match.event.sport
    if sport.uses_sets:
        if match.sets.exists():  # BR-52: recorded sets are corrected by reopening the match
            raise ValidationError(
                f"{sport} results are corrected with Reopen to correct, set by set."
            )
        # A set match finished before P5-19 has no set records: its typed score is
        # corrected here, and must still be a finished best-of (BR-51).
        needed = sets_to_win(match)
        if max(home_score, away_score) != needed or min(home_score, away_score) >= needed:
            raise ValidationError(
                f"A best of {best_of(match)} ends when one side has {needed} sets "
                f"and the other fewer."
            )
    if scores_by_events(sport) and (home_score, away_score) != (
        match.home_score,
        match.away_score,
    ):
        raise ValidationError(
            f"{sport} {sport.score_label.lower()} are corrected through the player events."
        )
    if (home_tiebreak is None) != (away_tiebreak is None):
        raise ValidationError("Enter the tie-breaker score for both sides, or neither.")

    old_winner = match.winner
    match.home_score, match.away_score = home_score, away_score
    match.home_tiebreak, match.away_tiebreak = home_tiebreak, away_tiebreak
    _settle(match, winner)
    _refuse_if_winner_plays_on(match, old_winner)
    match.updated_by = actor
    match.save()
    if match.stage == Stage.GROUP:  # BR-11: the knockouts may already be drawn
        check_knockouts_still_qualify(match.event)
    return match
