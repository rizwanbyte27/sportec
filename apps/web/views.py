"""
Public pages (API_SPEC §3). P5-12 added live scores; P5-13a adds the home and
match pages (pages.py holds their data). Every public page is the same for
everyone and is edge-cached briefly: pages for PAGE_CACHE_SECONDS, live polls
for EDGE_CACHE_SECONDS.

Live updates (FR-09, ADR 0003): the live section polls
`/live/fragment/?since=<newest change it has seen>` every 15 s.

- Nothing changed since `since`: an empty 200 with `HX-Reswap: none`, so HTMX
  leaves the page alone. Not a 204: measured on production (2026-12-04),
  Vercel's edge caches 200s but never 204s, and this is the common answer.
- Something changed (a score, a match starting or finishing, any player event):
  200 with the whole live section re-rendered, including its own polling
  attributes carrying the new `since`. No JavaScript of ours is needed.

Settle window: a save stamps `updated_at` a moment before it commits, so two
updates in flight (or two serverless instances with clocks a few ms apart) can
commit out of timestamp order, and a poll could hand out a `since` newer than an
update that hasn't committed yet. So "nothing changed" also needs the newest change to be
SETTLE_SECONDS old: for that long after any change every poll gets a full 200,
and the next poll (at most POLL_SECONDS later) is sure to include a straggler.

Every visitor whose page is up to date sends the same `since`, so identical
polls can be answered by Vercel's edge cache for 5 s without running Django
(`Cache-Control: public, s-maxage=5`). These views must therefore never read
the session or the user: the response is the same for everyone.
"""

from datetime import datetime, timedelta

from django.db.models import Max
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.utils.cache import patch_cache_control
from django.utils.dateparse import parse_datetime

from apps.competition import clock, cricket, sets
from apps.competition.models import Match
from apps.meet.models import Event
from config.numbers import whole_number

from . import ics, marks, pages

EDGE_CACHE_SECONDS = 5
PAGE_CACHE_SECONDS = 30  # pages; the live parts inside them poll on their own
POLL_SECONDS = 15
SETTLE_SECONDS = 20  # > POLL_SECONDS, so at least one full poll follows every change


def _since(raw: str) -> datetime | None:
    """The `since` a poll sends, or None when missing or not a timezone-aware time."""
    try:
        moment = parse_datetime(raw or "")
    except ValueError:
        return None
    if moment is None or moment.tzinfo is None:
        return None
    return moment


def _event_filter(raw: str | None) -> Event | None:
    if raw in (None, ""):
        return None
    pk = whole_number(raw)
    if pk is None:
        raise Http404("No such event.")
    return get_object_or_404(Event, pk=pk, is_active=True)


def _live_section(event: Event | None) -> dict:
    """
    The live matches and the newest change: two queries, one more if
    a set match is live, one more if a football match is, and a few for each live cricket
    match (who is batting and bowling).
    """
    # Active events only: an inactive event's match page is a 404, so no card may link there.
    matches = Match.objects.filter(event__is_active=True)
    if event is not None:
        matches = matches.filter(event=event)
    newest = matches.aggregate(newest=Max("updated_at"))["newest"]
    live = (
        matches.filter(status=Match.Status.LIVE)
        .select_related(
            "event__sport",
            "group",
            "home_team__department",
            "home_team__event",
            "away_team__department",
            "away_team__event",
        )
        .order_by("event__sport__display_order", "event__gender", "pk")
    )
    live = list(live)
    sets.attach_current_sets(live)  # P5-19: the points of the set being played
    marks.attach_goals(live)  # P5-37: football's scorers
    for match in live:  # P5-22: the clock, from fields already loaded (no query)
        match.clock_face = (
            clock.face(match) if clock.has_clock(match) and match.clock_period else None
        )
        # Who is batting and bowling: a few queries per live cricket match, however long
        # its innings (cricket.state replays it from its overs and balls).
        match.cricket_now = cricket.live_now(match) if match.event.sport.uses_wickets else None
    return {
        "matches": live,
        "newest": newest,
        "since": newest.isoformat() if newest else "",
        "filter_event": event,
        "poll_seconds": POLL_SECONDS,
    }


def _settled(newest: datetime | None, since: datetime) -> bool:
    """Nothing changed after `since`, and the last change is old enough to trust (see above)."""
    if newest is None:
        return True
    quiet_since = timezone.now() - timedelta(seconds=SETTLE_SECONDS)
    return newest <= since and newest < quiet_since


def _no_change() -> HttpResponse:
    """
    Tell HTMX to swap nothing. An empty 200 would otherwise replace the section
    with nothing (it swaps outerHTML); `HX-Reswap: none` overrides that.
    """
    response = HttpResponse(b"", content_type="text/html; charset=utf-8")
    response["HX-Reswap"] = "none"
    return response


def _shared_cache(response, seconds: int = EDGE_CACHE_SECONDS):
    patch_cache_control(response, public=True, s_maxage=seconds)
    return response


def home(request):
    """FR-01, FR-08, FR-40: the meet at a glance."""
    context = pages.home_context() | _live_section(None)
    return _shared_cache(render(request, "web/home.html", context), PAGE_CACHE_SECONDS)


def match_detail(request, pk):
    """FR-41: one match, its result and its timeline; refreshes while not finished."""
    match = pages.public_match_or_404(pk)
    context = pages.match_context(match) | {"poll_seconds": POLL_SECONDS}
    return _shared_cache(render(request, "web/match.html", context), PAGE_CACHE_SECONDS)


def match_fragment(request, pk):
    """The match page's score and timeline if they changed since `since` (same rules as live)."""
    match = pages.public_match_or_404(pk)
    since = _since(request.GET.get("since", ""))
    if since is not None and _settled(match.updated_at, since):
        return _shared_cache(_no_change())
    context = pages.match_context(match) | {"poll_seconds": POLL_SECONDS}
    return _shared_cache(render(request, "web/_match_section.html", context))


def match_calendar(request, pk):
    """FR-45: one fixture as a calendar file; 404 while it has no time."""
    match = pages.public_match_or_404(pk)
    if match.scheduled_at is None:
        raise Http404("This match has no time yet.")
    url = request.build_absolute_uri(reverse("web:match", args=[match.pk]))
    response = HttpResponse(
        ics.calendar_file(match, url), content_type="text/calendar; charset=utf-8"
    )
    # inline, not attachment: an iPhone then offers "Add to calendar" straight away.
    response["Content-Disposition"] = f'inline; filename="sportec-match-{match.pk}.ics"'
    return _shared_cache(response, PAGE_CACHE_SECONDS)


def live(request):
    """FR-08: every match being played now, refreshing itself."""
    return _shared_cache(render(request, "web/live.html", _live_section(None)))


def live_fragment(request):
    """FR-09: the live section if anything changed since `since`, else a "no change" answer."""
    event = _event_filter(request.GET.get("event"))
    section = _live_section(event)
    since = _since(request.GET.get("since", ""))
    if since is not None and _settled(section["newest"], since):
        return _shared_cache(_no_change())
    return _shared_cache(render(request, "web/_live_section.html", section))


def sport_detail(request, code):
    """FR-02: a sport's events (men's and women's) with status, groups and entries."""
    context = pages.sport_context(code)
    return _shared_cache(render(request, "web/sport.html", context), PAGE_CACHE_SECONDS)


def event_detail(request, sport, gender, discipline=""):
    """FR-03: an event's tables, knockout rounds, matches and entries."""
    event = pages.public_event_or_404(sport, gender, discipline)
    context = pages.event_context(event)
    if not context["placement"]:  # a finished event has nothing left to go live
        context |= _live_section(event)
    return _shared_cache(render(request, "web/event.html", context), PAGE_CACHE_SECONDS)


def team_detail(request, pk):
    """FR-04: a team's department, event, roster (no roll numbers) and matches."""
    context = pages.team_context(pk)
    return _shared_cache(render(request, "web/team.html", context), PAGE_CACHE_SECONDS)


def today(request):
    """FR-44: the day's matches in Indian time, or the next match day's."""
    return _shared_cache(
        render(request, "web/today.html", pages.today_context()), PAGE_CACHE_SECONDS
    )


def fixtures(request):
    """FR-06: every fixture and result, filtered by sport, gender, status and department."""
    context = pages.fixtures_context(request.GET)
    return _shared_cache(render(request, "web/fixtures.html", context), PAGE_CACHE_SECONDS)


def championship(request):
    """FR-01, BR-09: every department's points, and how each event's points were won."""
    context = pages.championship_context()
    return _shared_cache(render(request, "web/championship.html", context), PAGE_CACHE_SECONDS)


def awards(request):
    """FR-40, BR-14, BR-15: the Mr. and Ms. Sportec medal tables in full."""
    context = pages.awards_context()
    return _shared_cache(render(request, "web/awards.html", context), PAGE_CACHE_SECONDS)
