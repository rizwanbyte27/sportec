"""
The match clock (P5-22, PRD v1.12 BR-36, BR-37): football counts up (the
referee's whistle ends a half), kabaddi counts down from the half length.

There is no running timer anywhere (Vercel is serverless, F3). The match stores
facts: which period it is in, when the clock last started running (empty while
paused), and the seconds already played in this period. Time played is worked
out when asked: banked + (now - running_since). A page shows it ticking with a
few lines of JavaScript (static/js/clock.js); closing it changes nothing.

Every action names the period it expects, so a repeated request (a double tap)
finds the clock already moved on and changes nothing.
"""

from dataclasses import dataclass
from datetime import datetime

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.meet.models import Clock

from .models import MAX_ADDED, PLAYING_PERIODS, ClockPeriod, Match, Status
from .results import _locked, needs_decider

P = ClockPeriod
MAX_MINUTE = 200  # the latest minute an event may carry (events.py and the database agree)
# P5-38: halves here last 15 to 20 minutes, so one still running after 30 was forgotten.
FORGOTTEN_AFTER = 30
STOPPAGE = 10  # ... or, where a longer half is set, this many minutes past its end
HALVES = tuple(PLAYING_PERIODS)  # P5-24: the extra-time halves too


def has_clock(match: Match) -> bool:
    return match.event.sport.clock != Clock.NONE


def counts_down(match: Match) -> bool:
    return match.event.sport.clock == Clock.DOWN


def seconds_played(match: Match, now: datetime | None = None) -> int:
    """Seconds played in the current period (BR-36)."""
    running = 0
    if match.clock_running_since is not None:
        now = now or timezone.now()
        running = max(0, int((now - match.clock_running_since).total_seconds()))
    return match.clock_banked_seconds + running


def offset_minutes(match: Match) -> int:
    """
    Minutes before this period starts: 20 in a second half of 20-minute halves (BR-37).
    Extra time runs on from normal time (P5-24): 90 in its first half after 45-minute
    halves; its second half adds the time its first half took (it has no set length).
    """
    period = match.clock_period
    if period == P.SECOND_HALF:
        if match.half_minutes:
            return match.half_minutes
        return (match.clock_first_half_seconds or 0) // 60  # football without a half length
    if period in (P.ET_FIRST, P.ET_SECOND):
        if match.half_minutes:
            normal = 2 * match.half_minutes
        else:
            normal = (match.clock_normal_seconds or 0) // 60
        if period == P.ET_SECOND:
            return normal + (match.clock_et_first_seconds or 0) // 60
        return normal
    return 0


def can_go_to_extra_time(match: Match) -> bool:
    """BR-40: a football knockout level at full time, with no penalties entered yet."""
    return (
        match.event.sport.clock == Clock.UP
        and match.is_knockout
        and match.clock_period == P.FULL_TIME
        and needs_decider(match)
        and match.home_tiebreak is None
    )


def normal_seconds(match: Match) -> int | None:
    """
    Seconds in this half before added time begins (BR-58), or None where there is none:
    football's two halves have it once a half length is set. Kabaddi stops at 0:00, and
    extra time's halves have no set length.
    """
    if counts_down(match) or not match.half_minutes:
        return None
    if match.clock_period not in (P.FIRST_HALF, P.SECOND_HALF):
        return None
    return match.half_minutes * 60


def moment(match: Match, now: datetime | None = None) -> tuple[int | None, int]:
    """
    (minute, added minute) for an event now: 1-based, running on across halves (BR-37),
    then 15+1, 15+2 in a half's added time (BR-58). (None, 0) past the most an event may
    carry (a half nobody ended): filled into a form, it would only get the goal refused.
    """
    if match.clock_period not in HALVES:
        return None, 0
    played, normal = seconds_played(match, now), normal_seconds(match)
    if normal is not None and played >= normal:
        added = (played - normal) // 60 + 1
        return (offset_minutes(match) + normal // 60, added) if added <= MAX_ADDED else (None, 0)
    now_minute = offset_minutes(match) + played // 60 + 1
    return (now_minute, 0) if now_minute <= MAX_MINUTE else (None, 0)


def minute(match: Match, now: datetime | None = None) -> int | None:
    return moment(match, now)[0]


def check_added(match: Match, minute: int | None, added: int) -> str | None:
    """Why these added minutes can't be recorded (BR-58), or None. 0 is always fine."""
    if not added:
        return None
    if match.event.sport.clock != Clock.UP:
        return f"{match.event.sport} has no added time."
    if minute is None:
        return "Give the minute before the added time, like 15 + 2."
    if added > MAX_ADDED:
        return f"Added time between 0 and {MAX_ADDED} minutes."
    half = match.half_minutes
    if half and minute not in (half, 2 * half):
        return f"Added time comes after minute {half} or {2 * half}: check the minute."
    return None


def is_forgotten(match: Match, played: int) -> bool:
    """P5-38: this half has run so long that nobody can still be playing it."""
    limit = max(FORGOTTEN_AFTER, (match.half_minutes or 0) + STOPPAGE)
    return match.clock_period in HALVES and played >= limit * 60


@dataclass(frozen=True)
class Face:
    """What a clock shows; the template and clock.js render it."""

    period: str
    label: str
    running: bool
    since_ms: int | None  # when it last started running, epoch milliseconds
    banked: int
    down: bool
    limit: int | None  # seconds in a half: counting down, or before added time (BR-58)
    offset: int  # minutes before this half
    text: str  # the value right now, for pages without JavaScript
    in_play: bool = False  # a half is being played (running or paused): show the time
    forgotten: bool = False  # is_forgotten: public pages show no time


def face(match: Match, now: datetime | None = None) -> Face:
    now = now or timezone.now()
    played = seconds_played(match, now)
    down = counts_down(match)
    limit = (match.half_minutes or 0) * 60 if down else normal_seconds(match)
    if match.clock_period not in HALVES:
        text = {
            P.BREAK: "Break",
            P.FULL_TIME: "Full time",
            P.ET_BREAK: "Extra time break",
            P.ET_END: "End of extra time",
        }.get(match.clock_period, "")
    elif down:
        left = max(0, limit - played)
        text = "Time up" if left == 0 else f"{left // 60:02d}:{left % 60:02d} left"
    else:
        extra = max(0, played - limit) if limit is not None else 0
        total = offset_minutes(match) * 60 + played - extra
        text = f"{total // 60:02d}:{total % 60:02d}"
        if limit is not None and played >= limit:  # clock.js draws the same
            text += f" +{extra // 60}:{extra % 60:02d}"
    since = match.clock_running_since
    return Face(
        period=match.clock_period,
        label=match.get_clock_period_display(),
        running=since is not None,
        since_ms=int(since.timestamp() * 1000) if since else None,
        banked=match.clock_banked_seconds,
        down=down,
        limit=limit,
        offset=offset_minutes(match),
        text=text,
        in_play=match.clock_period in HALVES,
        forgotten=is_forgotten(match, played),
    )


# ── Actions ───────────────────────────────────────────────────────────────

ACTIONS = {
    # action: (periods it is allowed from, the period it goes to)
    "start": ((P.NOT_STARTED,), P.FIRST_HALF),
    "pause": (HALVES, None),
    "resume": (HALVES, None),
    "end_half": ((P.FIRST_HALF,), P.BREAK),
    "second_half": ((P.BREAK,), P.SECOND_HALF),
    "full_time": ((P.SECOND_HALF,), P.FULL_TIME),
    "back_to_first": ((P.BREAK,), P.FIRST_HALF),
    "back_to_second": ((P.FULL_TIME,), P.SECOND_HALF),
    # P5-24 (BR-40): extra time, the same steps again; "back to" undoes a mis-tap.
    "extra_time": ((P.FULL_TIME,), P.ET_FIRST),
    "end_et_half": ((P.ET_FIRST,), P.ET_BREAK),
    "et_second_half": ((P.ET_BREAK,), P.ET_SECOND),
    "end_extra_time": ((P.ET_SECOND,), P.ET_END),
    "back_to_full_time": ((P.ET_FIRST,), P.FULL_TIME),
    "back_to_et_first": ((P.ET_BREAK,), P.ET_FIRST),
    "back_to_et_second": ((P.ET_END,), P.ET_SECOND),
}


@transaction.atomic
def act(*, actor, match: Match, action: str, expected: str) -> Match:
    """
    Move the clock: `action` from ACTIONS, `expected` the period the button showed.
    Ending a period banks its time and stops the clock; going back to a half carries
    on from where it was (the time played is never lost).
    """
    match = _locked(match, actor)
    if not has_clock(match):
        raise ValidationError(f"{match.event.sport} has no match clock.")
    if match.status != Status.LIVE:
        raise ValidationError("The clock runs while the match is live.")
    if action not in ACTIONS:
        raise ValidationError("Unknown clock button.")
    if match.clock_period != expected:
        raise ValidationError("The clock has already moved on.")
    allowed, goes_to = ACTIONS[action]
    if match.clock_period not in allowed:
        raise ValidationError(f"Not possible in the {match.get_clock_period_display().lower()}.")
    now = timezone.now()
    running = match.clock_running_since is not None

    if action == "pause":
        if not running:
            raise ValidationError("The clock is already paused.")
        match.clock_banked_seconds = seconds_played(match, now)
        match.clock_running_since = None
    elif action == "resume":
        if running:
            raise ValidationError("The clock is already running.")
        match.clock_running_since = now
    elif action == "start":
        match.clock_period, match.clock_banked_seconds = goes_to, 0
        match.clock_running_since = now
    elif action == "extra_time":
        if not can_go_to_extra_time(match):
            raise ValidationError(
                "Extra time is only for a knockout that is level at full time, before penalties."
            )
        match.clock_normal_seconds = (match.clock_first_half_seconds or 0) + seconds_played(
            match, now
        )
        match.clock_period, match.clock_banked_seconds = goes_to, 0
        match.clock_running_since = now
    elif action == "et_second_half":
        match.clock_et_first_seconds = match.clock_banked_seconds
        match.clock_period, match.clock_banked_seconds = goes_to, 0
        match.clock_running_since = now
    elif action == "back_to_full_time":  # a mis-tap: normal time as it was, paused
        match.clock_banked_seconds = (match.clock_normal_seconds or 0) - (
            match.clock_first_half_seconds or 0
        )
        match.clock_normal_seconds = None
        match.clock_running_since = None
        match.clock_period = goes_to
    elif action in ("end_half", "full_time", "end_et_half", "end_extra_time"):
        match.clock_banked_seconds = seconds_played(match, now)  # kept: "back to" uses it
        match.clock_running_since = None
        match.clock_period = goes_to
    elif action == "second_half":
        match.clock_first_half_seconds = match.clock_banked_seconds
        match.clock_period, match.clock_banked_seconds = goes_to, 0
        match.clock_running_since = now
    else:  # back_to_first / back_to_second: carry on, paused, from where it stopped
        match.clock_period = goes_to
    match.updated_by = actor
    match.save()
    return match
