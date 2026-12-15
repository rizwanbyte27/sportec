"""
Two people recording one match (P5-28a, BR-55).

A one-time key stops one person's double tap, but two admins who both enter the same goal
send two different keys, and the score would move twice. So a page remembers the newest
record it was showing (`seen`), and a save is refused if someone else has recorded
anything in the match after that.

Record ids, not times: every save locks the match row first, so ids within one match grow
in the order the saves became visible, whatever the servers' clocks say.
"""

from django.core.exceptions import ValidationError
from django.db.models import Max
from django.utils import timezone

from config.numbers import whole_number

from .models import Match, PlayerEvent, SetPoint, Substitution


def _records(match: Match) -> list:
    """Everything that counts as recording, in the order `seen` lists it."""
    return [
        PlayerEvent.objects.filter(match=match, linked_to__isnull=True),
        SetPoint.objects.filter(match_set__match=match),
        Substitution.objects.filter(match=match),
    ]


def seen_token(match: Match) -> str:
    """The newest record of each kind, e.g. "41-0-7", for the page's forms."""
    newest = [rows.aggregate(pk=Max("pk"))["pk"] or 0 for rows in _records(match)]
    return "-".join(str(pk) for pk in newest)


def ago(moment) -> str:
    seconds = max(0, int((timezone.now() - moment).total_seconds()))
    if seconds < 10:
        return "just now"
    if seconds < 60:
        return f"{seconds} seconds ago"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} minute{'' if minutes == 1 else 's'} ago"
    local = timezone.localtime(moment)
    if local.date() == timezone.localdate():
        return f"at {local:%H:%M}"
    return f"on {local.day} {local:%b, %H:%M}"


def _describe(record) -> str:
    from . import events, subs  # local import: both build on this module

    if isinstance(record, PlayerEvent):
        return events.describe_with_links(record)
    if isinstance(record, Substitution):
        return subs.describe(record)
    return f"a point to {record.team.label}"


def refuse_if_someone_else_recorded(match: Match, actor, seen: str | None) -> None:
    """
    Call it with the match row locked. `seen` is the page's seen_token; None (code, or a
    page from before this existed) or anything unreadable checks nothing: it protects an
    honest admin from a clash, it isn't a permission.
    """
    marks = [whole_number(part) for part in (seen or "").split("-")]
    records = _records(match)
    if len(marks) != len(records) or None in marks:
        return
    others = [
        row
        for rows, mark in zip(records, marks, strict=True)
        if (row := rows.filter(pk__gt=mark).exclude(created_by=actor).order_by("pk").last())
    ]
    if not others:
        return
    newest = max(others, key=lambda row: row.created_at)
    who = newest.created_by.full_name if newest.created_by else "Someone else"
    raise ValidationError(
        f"Not saved: {who} recorded {_describe(newest)}, {ago(newest.created_at)}. "
        "Record yours again only if it is a different one."
    )
