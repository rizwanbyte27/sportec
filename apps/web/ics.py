"""
One fixture as a calendar file (FR-45), in the iCalendar format (RFC 5545).

Times are written in UTC, so no time zone table is needed and every calendar app
shows the visitor's local time. No METHOD line: it marks an invitation, which must
name an organiser (RFC 5546), and this is only a file to save.
"""

from datetime import UTC, datetime, timedelta

from apps.competition.models import Match

LENGTH = timedelta(hours=1)  # match lengths aren't stored
MAX_LINE = 75  # bytes, not characters (RFC 5545 §3.1)


def _text(value: str) -> str:
    """Escape a value: a comma, semicolon or line break would otherwise end it."""
    value = value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return value.replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n")


def _utc(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def _fold(line: str) -> str:
    """Break a long line into pieces of at most 75 bytes, never inside a character."""
    pieces, piece = [], ""
    for char in line:
        if len((piece + char).encode()) > MAX_LINE:
            pieces.append(piece)
            piece = " "  # a continuation line starts with one space
        piece += char
    return "\r\n".join([*pieces, piece])


def calendar_file(match: Match, url: str) -> str:
    """The .ics text for a match that has a time; `url` is its page's full address."""
    title = f"{match.home_team.label} v {match.away_team.label}: {match.event}"
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Sportec 2027//Fixtures//EN",
        "BEGIN:VEVENT",
        f"UID:match-{match.pk}@sportec-2027",
        f"DTSTAMP:{_utc(match.updated_at)}",
        f"DTSTART:{_utc(match.scheduled_at)}",
        f"DTEND:{_utc(match.scheduled_at + LENGTH)}",
        f"SUMMARY:{_text(title)}",
        f"DESCRIPTION:{_text(f'Times can change: check the match page.\n{url}')}",
        f"URL:{url}",
    ]
    if match.venue:
        lines.append(f"LOCATION:{_text(match.venue)}")
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"
