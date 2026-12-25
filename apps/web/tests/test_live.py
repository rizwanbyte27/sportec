"""
P5-12: live scores refresh themselves (FR-08, FR-09, NFR-09).

The contract: /live/fragment/?since=<newest change seen> answers "unchanged"
(an empty 200 with `HX-Reswap: none`: Vercel's edge caches 200s, never 204s)
when nothing changed, or "changed" (200 with the whole live section, whose next
poll carries the new `since`). "Unchanged" also needs the newest change to be
SETTLE_SECONDS old
(see apps/web/views.py), so tests that expect one first move every match's
`updated_at` into the past with `settle()`. Responses are shared by everyone, so
they must never depend on, or set, a cookie.
"""

import hashlib
from datetime import timedelta
from pathlib import Path

import pytest
from django.conf import settings
from django.db.models import F
from django.urls import reverse

from apps.competition import events, results, services, squads
from apps.competition.models import Match
from apps.competition.tests.helpers import pick_squads
from apps.meet import services as meet
from apps.meet.models import StatType
from apps.meet.tests.factories import department, event

pytestmark = pytest.mark.django_db

FRAGMENT = reverse("web:live_fragment")

# The vendored file, byte for byte as published in htmx.org 2.0.11 on npm (whose
# tarball matched npm's SHA-512 integrity when it was downloaded on 2026-12-04).
HTMX_SHA256 = "d6fdc75f204e6bdefa99b69bf1e6d4ac69b8a364f77929f45c13476b4000f717"


def live_match(
    admin, sport="football", codes=("COMP", "MECH"), start=True, stage=Match.Stage.FINAL
):
    ev = event(sport)
    home, away = (meet.create_team(actor=admin, event=ev, department=department(c)) for c in codes)
    match = services.create_match(
        actor=admin, event=ev, stage=stage, home_team=home, away_team=away
    )
    return results.start_match(actor=admin, match=pick_squads(admin, match)) if start else match


def goal(admin, match, code="GOAL"):
    """Record an event for the home side; a type that needs a player gets a rostered one."""
    stat_type = StatType.objects.get(sport=match.event.sport, code=code)
    player = None
    if stat_type.player_rule == StatType.PlayerRule.REQUIRED:  # P5-20: a squad starter
        player = squads.players_for(match, match.home_team)[0].player
    return events.record_event(
        actor=admin, match=match, stat_type=stat_type, team=match.home_team, player=player
    )


def since_of(response) -> str:
    return response.context["since"]


def unchanged(response) -> bool:
    """Nothing to swap: an empty 200 that tells HTMX to leave the page alone."""
    return (
        response.status_code == 200
        and response.get("HX-Reswap") == "none"
        and response.content == b""
    )


def changed(response) -> bool:
    """A full answer: the live section, to be swapped in."""
    return (
        response.status_code == 200
        and "HX-Reswap" not in response
        and b'id="live-section"' in response.content
    )


def settle():
    """Make every change a minute old: past the settle window, as if time had passed."""
    Match.objects.update(updated_at=F("updated_at") - timedelta(seconds=60))


# ── The unchanged / changed contract ─────────────────────────────


def test_first_poll_returns_the_live_cards(client, college_admin):
    match = live_match(college_admin)

    response = client.get(FRAGMENT)

    assert changed(response)
    assert [m.pk for m in response.context["matches"]] == [match.pk]
    html = response.content.decode()
    assert 'hx-swap="outerHTML"' in html
    assert "every 15s [document.visibilityState === 'visible']" in html


def test_nothing_changed_is_unchanged(client, college_admin):
    live_match(college_admin)
    settle()
    since = since_of(client.get(FRAGMENT))

    response = client.get(FRAGMENT, {"since": since})

    assert unchanged(response)


def test_a_goal_after_since_returns_the_new_score_and_a_newer_since(client, college_admin):
    match = live_match(college_admin)
    since = since_of(client.get(FRAGMENT))

    goal(college_admin, match)
    response = client.get(FRAGMENT, {"since": since})

    assert changed(response)
    assert response.context["matches"][0].home_score == 1
    assert since_of(response) > since
    # Inside the settle window a poll is answered in full, even with the newest `since`.
    assert changed(client.get(FRAGMENT, {"since": since_of(response)}))
    settle()
    assert unchanged(client.get(FRAGMENT, {"since": since_of(client.get(FRAGMENT))}))


def test_a_stat_only_event_counts_as_a_change(client, college_admin):
    match = live_match(college_admin)
    since = since_of(client.get(FRAGMENT))

    goal(college_admin, match, code="SAVE")  # no score change, but the timeline changed

    assert changed(client.get(FRAGMENT, {"since": since}))


def test_a_finished_match_leaves_the_live_section(client, college_admin):
    match = live_match(college_admin)
    goal(college_admin, match)
    since = since_of(client.get(FRAGMENT))

    results.finish_match(actor=college_admin, match=match)
    response = client.get(FRAGMENT, {"since": since})

    assert changed(response)
    assert response.context["matches"] == []
    assert "No matches are being played right now" in response.content.decode()


def test_missing_or_bad_since_gives_the_full_section(client, college_admin):
    live_match(college_admin)

    for since in ("", "yesterday", "2026-12-14T10:15:30", "2026-13-45T99:99:99Z"):
        response = client.get(FRAGMENT, {"since": since})
        assert changed(response), since  # naive or invalid: a full answer
        assert len(response.context["matches"]) == 1


# ── The event filter (event pages, P5-13) ──────────────


def test_event_filter_ignores_changes_in_other_events(client, college_admin):
    football = live_match(college_admin, "football")
    kabaddi = live_match(college_admin, "kabaddi")
    settle()
    since = since_of(client.get(FRAGMENT, {"event": football.event_id}))

    goal(college_admin, kabaddi, code="RAID_POINT")

    assert unchanged(client.get(FRAGMENT, {"event": football.event_id, "since": since}))
    assert changed(client.get(FRAGMENT, {"since": since}))  # the all-events view sees it


def test_bad_event_filter_is_404(client):
    assert client.get(FRAGMENT, {"event": "abc"}).status_code == 404
    assert client.get(FRAGMENT, {"event": "999999"}).status_code == 404


# ── Shared caching must be safe ────────────────────────


@pytest.mark.parametrize("logged_in", [False, True])
def test_responses_are_shared_and_never_per_visitor(client, college_admin, logged_in):
    live_match(college_admin)
    if logged_in:
        client.force_login(college_admin)

    for response in (client.get(FRAGMENT), client.get(reverse("web:live"))):
        assert response["Cache-Control"] == "public, s-maxage=5"
        assert "Cookie" not in response.get("Vary", "")  # same answer for everyone
        assert not response.cookies  # no Set-Cookie


def test_unchanged_is_cacheable_too(client, college_admin):
    live_match(college_admin)
    settle()
    response = client.get(FRAGMENT, {"since": since_of(client.get(FRAGMENT))})

    assert unchanged(response)
    assert response["Cache-Control"] == "public, s-maxage=5"


# ── The settle window: late commits are never missed (review fix) ──


def late_commit(client, college_admin):
    """
    Match B changes last and a poll hands out since = B's timestamp. Match A's
    update took its timestamp just before B's but commits just after that poll:
    two requests in flight, or two serverless instances whose clocks differ.
    """
    a = live_match(college_admin, "football")
    b = live_match(college_admin, "kabaddi")
    since = since_of(client.get(FRAGMENT))
    b.refresh_from_db()
    Match.objects.filter(pk=a.pk).update(
        home_score=1, updated_at=b.updated_at - timedelta(milliseconds=5)
    )
    return a, since


def test_a_late_commit_is_picked_up_by_the_next_poll(client, college_admin):
    a, since = late_commit(client, college_admin)

    response = client.get(FRAGMENT, {"since": since})

    assert changed(response)  # within the settle window: a full answer
    scores = {match.pk: match.home_score for match in response.context["matches"]}
    assert scores[a.pk] == 1


def test_once_settled_the_late_commit_is_already_shown_and_polls_are_unchanged(
    client, college_admin
):
    a, since = late_commit(client, college_admin)
    shown = client.get(FRAGMENT, {"since": since})  # the poll inside the window
    settle()

    response = client.get(FRAGMENT, {"since": since_of(shown)})

    assert unchanged(response)


def test_no_admin_data_in_the_fragment(client, college_admin):
    match = live_match(college_admin)
    goal(college_admin, match)

    html = client.get(FRAGMENT).content.decode()

    assert college_admin.email not in html  # updated_by stays private (NFR-03)


def test_a_poll_costs_a_fixed_few_queries_however_many_matches(
    client, college_admin, django_assert_num_queries
):
    live_match(college_admin, "kabaddi")
    with django_assert_num_queries(2):  # newest change + the live matches
        client.get(FRAGMENT)

    # P5-37: live football adds one query (every card's scorers), the same one for
    # any number of football matches.
    for codes, stage in (
        (("COMP", "MECH"), Match.Stage.FINAL),
        (("IT", "EXTC"), Match.Stage.SF),
    ):
        goal(college_admin, live_match(college_admin, "football", codes, stage=stage))
        with django_assert_num_queries(3):
            client.get(FRAGMENT)

    # P5-19: a live set match adds one query (every open set's points), the same
    # one for any number of set matches.
    live_match(college_admin, "volleyball")
    with django_assert_num_queries(4):
        client.get(FRAGMENT)
    live_match(college_admin, "tug-of-war")
    with django_assert_num_queries(4):
        client.get(FRAGMENT)


# ── The /live/ page and the vendored HTMX ──────────────


def test_live_page_shows_live_matches_and_loads_htmx(client, college_admin):
    live_match(college_admin, "football")
    live_match(college_admin, "kabaddi", start=False)  # scheduled: not live

    response = client.get(reverse("web:live"))

    assert response.status_code == 200
    assert len(response.context["matches"]) == 1
    html = response.content.decode()
    assert "js/htmx.min.js" in html
    assert 'id="live-section"' in html
    assert '<span aria-hidden="true">●</span> Live' in html  # FR-08: text, not colour alone
    # The live region is a stable wrapper: the section inside replaces itself.
    assert '<div class="mt-6" aria-live="polite">' in html
    assert html.count("aria-live") == 1


def test_vendored_htmx_is_the_published_file():
    # Supply-chain guard: any change to the file, accidental or not, fails CI.
    path = Path(settings.BASE_DIR) / "static" / "js" / "htmx.min.js"

    assert hashlib.sha256(path.read_bytes()).hexdigest() == HTMX_SHA256


@pytest.mark.django_db
@pytest.mark.parametrize("odd", ["\u00b2", "9" * 5000, "1 OR 1=1"])
def test_an_odd_event_number_is_not_found_rather_than_an_error(client, odd):
    """P7-03: anyone could cause a 500 here and use up the error tracker's monthly quota."""
    assert client.get("/live/fragment/", {"event": odd}).status_code == 404
