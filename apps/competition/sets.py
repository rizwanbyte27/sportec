"""
Set sports (P5-19, PRD v1.12 BR-50–BR-52): volleyball, throwball, table tennis
and carrom win sets on points; tug of war wins each pull outright.

Facts are rows and everything else is worked out from them: a set's points are
a count of its SetPoint rows, and the match's home/away score is the number of
sets each side has won, moved in the same transaction as End set. So Undo is
"delete the newest row": the newest point, or, if the open set has none yet,
the last End set (that set is reopened).

A match is decided as soon as one side has (best_of + 1) / 2 sets: no new set
starts, and Finish (results.finish_match) is refused before that.

Every write locks the match row (results._locked) and checks the actor's
permission for the event first.
"""

from dataclasses import dataclass

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, F, Q
from django.utils import timezone

from apps.meet.models import Scoring, Team

from .models import Match, MatchSet, ResultType, SetPoint, Stage, Status
from .results import _locked, _refuse_if_winner_plays_on, sets_to_win
from .services import check_knockouts_still_qualify
from .together import refuse_if_someone_else_recorded

# ── Questions about a match ───────────────────────────────────────────────


def is_decided(match: Match) -> bool:
    return max(match.home_score, match.away_score) >= sets_to_win(match)


@dataclass(frozen=True)
class SetLine:
    number: int
    home: int
    away: int
    winner_id: int | None

    @property
    def is_open(self) -> bool:
        return self.winner_id is None


def lines(match: Match) -> list[SetLine]:
    """Every set with its points, in order: one query."""
    rows = match.sets.annotate(
        home=Count("points", filter=Q(points__team_id=match.home_team_id)),
        away=Count("points", filter=Q(points__team_id=match.away_team_id)),
    ).order_by("number")
    return [SetLine(row.number, row.home, row.away, row.winner_id) for row in rows]


def attach_current_sets(matches: list[Match]) -> None:
    """
    For live cards: set `match.current_set` (a SetLine, or None) on each match, so
    fans see "set 1: 14–10" and not just the sets won. One query for all the set
    matches in the list; none at all when the list has no set match.
    """
    for match in matches:
        match.current_set = None
    wanted = {m.pk: m for m in matches if m.event.sport.uses_sets}
    if not wanted:
        return
    rows = MatchSet.objects.filter(match_id__in=wanted, winner__isnull=True).annotate(
        home=Count("points", filter=Q(points__team_id=F("match__home_team_id"))),
        away=Count("points", filter=Q(points__team_id=F("match__away_team_id"))),
    )
    for row in rows:
        wanted[row.match_id].current_set = SetLine(row.number, row.home, row.away, None)


def open_set(match: Match) -> MatchSet | None:
    return match.sets.filter(winner__isnull=True).order_by("number").last()


def unit(match: Match) -> str:
    """What one set is called: a "pull" in tug of war, a "set" on points."""
    return "set" if match.event.sport.scoring == Scoring.SET_POINTS else "pull"


def undo_token(match: Match) -> str:
    """Names what Undo would remove (the newest point, else the last ended set)."""
    current = open_set(match)
    if current is not None:
        point = current.points.last()
        if point is not None:
            return f"point:{point.pk}"
    last = match.sets.filter(winner__isnull=False).order_by("number").last()
    return f"set:{last.pk}" if last is not None else ""


def describe_last(match: Match) -> str:
    """What Undo would remove, for its button: "Point to COMP (set 2)"; "" if nothing."""
    current = open_set(match)
    if current is not None:
        point = current.points.select_related("team__department", "team__event").last()
        if point is not None:
            return f"Point to {point.team.label} (set {current.number})"
    ended = match.sets.filter(winner__isnull=False).select_related(
        "winner__department", "winner__event"
    )
    last = ended.order_by("number").last()
    if last is not None:
        return f"End of {unit(match)} {last.number} (won by {last.winner.label})"
    return ""


# ── Shared checks ─────────────────────────────────────────────────────────


def _require_live_set_match(match: Match) -> None:
    sport = match.event.sport
    if not sport.uses_sets:
        raise ValidationError(f"{sport} is not played in sets.")
    if match.status != Status.LIVE:
        raise ValidationError(
            f"{match} is {match.get_status_display().lower()}: sets are scored while it is live."
        )


def _team_in(match: Match, team: Team) -> None:
    if team.pk not in (match.home_team_id, match.away_team_id):
        raise ValidationError(f"{team.label} is not playing in {match}.")


def _current_or_new_set(match: Match) -> MatchSet:
    """The set being played; a match started before P5-19 gets its next set here."""
    current = open_set(match)
    if current is not None:
        return current
    if is_decided(match):
        raise ValidationError(
            f"{match} is decided ({match.home_score}–{match.away_score} in sets): finish it."
        )
    return MatchSet.objects.create(match=match, number=match.home_score + match.away_score + 1)


def _touch(match: Match, actor) -> None:
    """A point changes no stored score, but live pages poll on updated_at (P5-12)."""
    match.updated_by = actor
    match.save(update_fields=["updated_by", "updated_at"])


# ── Writes ────────────────────────────────────────────────────────────────


@transaction.atomic
def add_point(
    *, actor, match: Match, team: Team, request_key=None, seen: str | None = None
) -> SetPoint:
    """BR-50: one rally point, one tap. A repeated `request_key` counts once."""
    match = _locked(match, actor)
    if request_key is not None:
        existing = SetPoint.objects.filter(request_key=request_key).first()
        if existing is not None:
            existing.already_recorded = True
            return existing
    refuse_if_someone_else_recorded(match, actor, seen)  # P5-28a, BR-55
    _require_live_set_match(match)
    if match.event.sport.scoring != Scoring.SET_POINTS:
        raise ValidationError(f"{match.event.sport} has no points: end each pull with its winner.")
    _team_in(match, team)
    point = SetPoint.objects.create(
        match_set=_current_or_new_set(match), team=team, request_key=request_key, created_by=actor
    )
    _touch(match, actor)
    point.already_recorded = False
    return point


@transaction.atomic
def end_set(
    *, actor, match: Match, winner: Team | None = None, expected: int | None = None
) -> MatchSet:
    """
    BR-50/51: close the set being played. On points, the side with more wins it
    and a level set is refused; tug of war names the winner. The sets-won score
    moves in the same transaction, and a new set starts only if nobody has won.
    `expected` is the set the form was showing: a repeated or stale request finds
    that set already ended and changes nothing (a double tap on a pull would
    otherwise end the next one too).
    """
    match = _locked(match, actor)
    _require_live_set_match(match)
    if expected is not None:
        playing = open_set(match)
        number = playing.number if playing else match.home_score + match.away_score + 1
        if number != expected:
            raise ValidationError(f"{unit(match).capitalize()} {expected} has already ended.")
    current = _current_or_new_set(match)
    if match.event.sport.scoring == Scoring.SET_POINTS:
        line = next(line for line in lines(match) if line.number == current.number)
        if line.home == line.away:
            raise ValidationError(
                f"Set {current.number} is level at {line.home}–{line.away}: "
                "play on until one side leads."
            )
        winner = match.home_team if line.home > line.away else match.away_team
    elif winner is None:
        raise ValidationError({"winner": f"Pick who won pull {current.number}."})
    else:
        _team_in(match, winner)

    current.winner = winner
    current.ended_at = timezone.now()
    current.save(update_fields=["winner", "ended_at"])
    side = "home" if winner.pk == match.home_team_id else "away"
    setattr(match, f"{side}_score", getattr(match, f"{side}_score") + 1)
    if not is_decided(match):
        MatchSet.objects.create(match=match, number=current.number + 1)
    match.updated_by = actor
    match.save()
    return current


@transaction.atomic
def undo_last(*, actor, match: Match, expected: str | None = None) -> str:
    """
    BR-31: remove the newest point; if the open set has none, reopen the last set.
    `expected` (undo_token) is what the button showed: a repeated tap finds it
    gone and removes nothing more (P5-21b review).
    """
    match = _locked(match, actor)
    _require_live_set_match(match)
    if expected is not None and undo_token(match) != expected:
        raise ValidationError("Already undone: an earlier tap removed it.")
    current = open_set(match)
    if current is not None:
        point = current.points.select_related("team__department", "team__event").last()
        if point is not None:
            text = f"Point to {point.team.label} (set {current.number})"
            point.delete()
            _touch(match, actor)
            return text
    last = (
        match.sets.filter(winner__isnull=False)
        .select_related("winner__department", "winner__event")
        .order_by("number")
        .last()
    )
    if last is None:
        raise ValidationError("Nothing to undo yet.")
    if current is not None:
        current.delete()  # the empty set that ending `last` started
    side = "home" if last.winner_id == match.home_team_id else "away"
    setattr(match, f"{side}_score", getattr(match, f"{side}_score") - 1)
    text = f"End of {unit(match)} {last.number} (won by {last.winner.label})"
    last.winner, last.ended_at = None, None
    last.save(update_fields=["winner", "ended_at"])
    match.updated_by = actor
    match.save()
    return text


@transaction.atomic
def reopen(*, actor, match: Match) -> Match:
    """
    BR-52: a finished set match is corrected by reopening it, fixing its sets with
    the same controls, and finishing it again. Refused when its winner already
    plays in a later round, or when reopening a group match would unsettle a
    knockout already drawn (BR-11).
    """
    match = _locked(match, actor)
    if not match.event.sport.uses_sets:
        raise ValidationError(f"{match.event.sport} results are corrected with the result form.")
    if match.status != Status.COMPLETED or match.result_type != ResultType.PLAYED:
        raise ValidationError(f"Only a finished, played {match.event.sport} match can be reopened.")
    if not match.sets.exists():  # finished before P5-19: nothing to undo set by set
        raise ValidationError(
            f"{match} was scored before sets were recorded: correct it with the result form."
        )
    old_winner = match.winner
    match.status = Status.LIVE
    match.winner = None
    _refuse_if_winner_plays_on(match, old_winner)  # no winner now = a changed winner
    match.updated_by = actor
    match.save()
    if match.stage == Stage.GROUP:
        check_knockouts_still_qualify(match.event)
    return match
