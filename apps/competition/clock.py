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

from .models import ClockPeriod, Match, Status
from .results import _locked

P = ClockPeriod
HALVES = (P.FIRST_HALF, P.SECOND_HALF)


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
    """Minutes before this period starts: 20 in a second half of 20-minute halves (BR-37)."""
    if match.clock_period != P.SECOND_HALF:
        return 0
    if match.half_minutes:
        return match.half_minutes
    return (match.clock_first_half_seconds or 0) // 60  # football without a half length


def minute(match: Match, now: datetime | None = None) -> int | None:
    """The match minute for an event now: 1-based, running on across halves (BR-37)."""
    if match.clock_period not in HALVES:
        return None
    return offset_minutes(match) + seconds_played(match, now) // 60 + 1


@dataclass(frozen=True)
class Face:
    """What a clock shows; the template and clock.js render it."""

    period: str
    label: str
    running: bool
    since_ms: int | None  # when it last started running, epoch milliseconds
    banked: int
    down: bool
    limit: int | None  # seconds in a half, for a countdown
    offset: int  # minutes before this half
    text: str  # the value right now, for pages without JavaScript


def face(match: Match, now: datetime | None = None) -> Face:
    now = now or timezone.now()
    played = seconds_played(match, now)
    down = counts_down(match)
    limit = (match.half_minutes or 0) * 60 if down else None
    if match.clock_period not in HALVES:
        text = {P.BREAK: "Break", P.FULL_TIME: "Full time"}.get(match.clock_period, "")
    elif down:
        left = max(0, limit - played)
        text = "Time up" if left == 0 else f"{left // 60:02d}:{left % 60:02d} left"
    else:
        total = offset_minutes(match) * 60 + played
        text = f"{total // 60:02d}:{total % 60:02d}"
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
    elif action in ("end_half", "full_time"):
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
