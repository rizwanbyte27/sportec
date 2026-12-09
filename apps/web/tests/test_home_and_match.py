"""
P5-13a: the home page (FR-01, FR-08, FR-40), the match page (FR-41) and the
site header. Pages are the same for everyone (edge-cached, no cookies), show no
roll numbers or admin data (NFR-03), and work on an empty database, which is
what production has until the admins enter the meet.
"""

import pytest
from django.urls import reverse

from apps.competition import events, results, services
from apps.competition.models import Match
from apps.competition.tests.helpers import live_without_squads, pick_squads
from apps.meet import services as meet
from apps.meet.models import Department, Event, StatType
from apps.meet.tests.factories import PlayerFactory, department, event
from apps.web.pages import event_statuses, result_line
from apps.web.tests.test_live import changed, live_match, settle, since_of, unchanged

pytestmark = pytest.mark.django_db

HOME = reverse("web:home")


def match_url(match, fragment=False):
    return reverse("web:match_fragment" if fragment else "web:match", args=[match.pk])


def rostered(admin, team, name):
    player = PlayerFactory(full_name=name, department=team.department, roll_number=f"RN{team.pk}X")
    meet.add_player(actor=admin, team=team, player=player)
    return player


def record(admin, match, code, team, player=None, **extra):
    stat_type = StatType.objects.get(sport=match.event.sport, code=code)
    return events.record_event(
        actor=admin, match=match, stat_type=stat_type, team=team, player=player, **extra
    )


def won_final(admin, sport="football"):
    """A finished final: COMP beat MECH 1-0, COMP's scorer on the roster."""
    match = live_without_squads(live_match(admin, sport, start=False))  # medals: the roster
    scorer = rostered(admin, match.home_team, "Rohan Verma")
    record(admin, match, "GOAL", match.home_team, scorer, minute=23)
    return results.finish_match(actor=admin, match=match), scorer


# ── Home: an empty meet (production before the admins enter data) ──


def test_home_works_on_an_empty_meet(client):
    response = client.get(HOME)

    assert response.status_code == 200
    html = response.content.decode()
    for empty in (
        "No event has finished yet",
        "No medals yet",
        "Fixtures appear here once they're drawn",
        "No results yet",
        "No matches are being played right now",
    ):
        assert empty in html, empty
    assert "Sixteen events" not in html  # the old placeholder is gone


def test_home_counts_come_from_the_database(client):
    counts = client.get(HOME).context["counts"]

    assert counts == {
        "sports": 9,
        "events": Event.objects.filter(is_active=True).count(),
        "departments": Department.objects.count(),
        "matches": 0,
    }


def test_meet_dates_and_venue_show_only_when_set(client):
    from apps.meet.models import MeetInfo

    assert "Dates" not in client.get(HOME).content.decode()
    MeetInfo.objects.filter(pk=1).update(venue="Terna Sports Ground")

    assert "Terna Sports Ground" in client.get(HOME).content.decode()


# ── Home: a meet in progress ───────────────────────────


def test_home_shows_live_first_then_championship_leaders_and_lists(client, college_admin):
    final, scorer = won_final(college_admin)
    kabaddi_live = live_match(college_admin, "kabaddi")
    volleyball = live_match(college_admin, "volleyball", start=False)

    response = client.get(HOME)
    ctx, html = response.context, response.content.decode()

    assert [m.pk for m in ctx["matches"]] == [kabaddi_live.pk]  # live now
    assert html.index("Live now") < html.index("General championship")  # FR-08
    # Only departments with points (no "0 points, joint 3rd" rows on the home page).
    assert [(r.department.short_code, r.points) for r in ctx["championship"]] == [
        ("COMP", 5),
        ("MECH", 3),
    ]
    assert [r.player for r in ctx["mr_sportec"]] == [scorer]  # the winning roster's gold
    assert ctx["ms_sportec"] == []
    assert [m.pk for m in ctx["up_next"]] == [volleyball.pk]
    assert [m.pk for m in ctx["recent"]] == [final.pk]
    assert reverse("web:match", args=[final.pk]) in html  # rows link to the match page
    assert "Time not fixed" in html and "Finished" in html  # untimed: scheduled v finished


def test_event_status_from_one_grouped_query(college_admin, django_assert_num_queries):
    final, _ = won_final(college_admin, "football")
    live = live_match(college_admin, "kabaddi")
    scheduled = live_match(college_admin, "volleyball", start=False)
    untouched = event("chess")
    ids = [final.event_id, live.event_id, scheduled.event_id, untouched.pk]

    with django_assert_num_queries(1):
        statuses = event_statuses(ids, finished_ids={final.event_id})

    assert statuses == {
        final.event_id: "Finished",
        live.event_id: "Live",
        scheduled.event_id: "Knockouts",  # a final drawn, not yet played
        untouched.pk: "Not started",
    }


def test_home_query_budget_does_not_grow_with_matches(
    client, college_admin, django_assert_max_num_queries
):
    won_final(college_admin, "football")
    for sport in ("kabaddi", "volleyball", "chess"):
        live_match(college_admin, sport)

    with django_assert_max_num_queries(22):
        client.get(HOME)


# ── Match page (FR-41) ─────────────────────────────────


def test_match_page_shows_score_result_and_timeline(client, college_admin):
    final, _ = won_final(college_admin)

    response = client.get(match_url(final))

    html = response.content.decode()
    assert response.status_code == 200
    assert "COMP won" in html
    assert "23&#x27; · Goal · Rohan Verma (COMP)" in html
    assert 'hx-get="' not in html  # finished: no polling


def test_penalty_goal_and_shoot_out_read_correctly(client, college_admin):
    match = live_match(college_admin, start=False)
    scorer = rostered(college_admin, match.home_team, "Kunal Shah")  # P5-20: before the squad
    match = results.start_match(actor=college_admin, match=pick_squads(college_admin, match))
    record(college_admin, match, "PENALTY_GOAL", match.home_team, scorer, minute=67)
    record(college_admin, match, "GOAL", match.away_team)
    Match.objects.filter(pk=match.pk).update(home_tiebreak=4, away_tiebreak=3)
    match = results.finish_match(actor=college_admin, match=Match.objects.get(pk=match.pk))

    html = client.get(match_url(match)).content.decode()

    assert "67&#x27; · Penalty goal · Kunal Shah (COMP)" in html
    assert "COMP won on penalty shoot-out, 4–3" in html
    assert result_line(match) == "COMP won on penalty shoot-out, 4–3"


def test_a_walkover_and_a_draw_read_correctly(college_admin):
    walkover = live_match(college_admin)
    walkover = results.record_walkover(
        actor=college_admin, match=walkover, winner=walkover.away_team, result_type="WALKOVER"
    )
    assert result_line(walkover) == "MECH goes through · walkover"

    league = event("cricket", gender="F")
    comp, mech = (
        meet.create_team(actor=college_admin, event=league, department=department(c))
        for c in ("COMP", "MECH")
    )
    draw = services.create_match(
        actor=college_admin, event=league, stage="LEAGUE", home_team=comp, away_team=mech
    )
    draw = results.finish_match(
        actor=college_admin,
        match=results.start_match(actor=college_admin, match=pick_squads(college_admin, draw)),
    )
    assert result_line(draw) == "Draw"


def test_live_match_page_polls_and_its_fragment_follows_changes(client, college_admin):
    match = live_match(college_admin)
    page = client.get(match_url(match))
    assert match_url(match, fragment=True) in page.content.decode()  # polling while live

    settle()
    fragment = match_url(match, fragment=True)
    assert (
        client.get(fragment, {"since": since_of(client.get(fragment))}).get("HX-Reswap") == "none"
    )

    record(college_admin, match, "GOAL", match.home_team)
    response = client.get(fragment, {"since": since_of(page)})
    assert response.status_code == 200 and "HX-Reswap" not in response
    assert b"Goal" in response.content


def test_match_of_an_inactive_event_or_unknown_id_is_404(client, college_admin):
    match = live_match(college_admin)
    assert client.get(reverse("web:match", args=[999999])).status_code == 404

    Event.objects.filter(pk=match.event_id).update(is_active=False)
    assert client.get(match_url(match)).status_code == 404
    assert client.get(match_url(match, fragment=True)).status_code == 404


# ── Shared rules for public pages ──────────────────────


def test_no_roll_numbers_or_admin_data_on_public_pages(client, college_admin):
    final, scorer = won_final(college_admin)

    for url in (HOME, match_url(final)):
        html = client.get(url).content.decode()
        assert scorer.roll_number not in html, url  # NFR-03
        assert college_admin.email not in html, url


@pytest.mark.parametrize("logged_in", [False, True])
def test_pages_are_shared_and_never_per_visitor(client, college_admin, logged_in):
    final, _ = won_final(college_admin)
    if logged_in:
        client.force_login(college_admin)

    for url in (HOME, match_url(final)):
        response = client.get(url)
        assert response["Cache-Control"] == "public, s-maxage=30", url
        assert "Cookie" not in response.get("Vary", ""), url
        assert not response.cookies, url


def test_header_shows_the_live_count_and_admin_login(client, college_admin):
    assert "matches live" not in client.get(HOME).content.decode()

    live_match(college_admin, "kabaddi")
    html = client.get(HOME).content.decode()

    assert '1<span class="sr-only"> matches live</span>' in html
    assert reverse("login") in html


def test_404_never_touches_the_database_and_links_home(client, django_assert_num_queries):
    with django_assert_num_queries(0):  # the database may be what failed
        response = client.get("/no-such-page/")

    assert response.status_code == 404
    assert 'href="/"' in response.content.decode()
    assert "Admin console" not in response.content.decode()


def test_404_offers_the_console_to_a_signed_in_admin(client, college_admin):
    client.force_login(college_admin)

    html = client.get("/no-such-page/").content.decode()

    assert 'href="/"' in html and "Admin console" in html


# ── Review fixes ───────────────────────────────────────


def test_a_walkover_shows_no_score(client, college_admin):
    # BR-27: no score; the stored 0-0 is a placeholder and must never be shown.
    match = live_match(college_admin, start=False)
    match = results.record_walkover(
        actor=college_admin, match=match, winner=match.away_team, result_type="WALKOVER"
    )

    row = client.get(HOME).content.decode()
    page = client.get(match_url(match)).content.decode()

    assert "0–0" not in row and "MECH through · walkover" in row
    assert ">Walkover</p>" in page and "MECH goes through · walkover" in page
    assert '<span class="text-muted" aria-hidden="true"> – </span>' not in page  # no score line


def test_up_next_starts_today(client, college_admin):
    from datetime import timedelta

    from django.utils import timezone

    overdue = live_match(college_admin, "football", start=False)
    later = live_match(college_admin, "kabaddi", start=False)
    untimed = live_match(college_admin, "volleyball", start=False)
    Match.objects.filter(pk=overdue.pk).update(scheduled_at=timezone.now() - timedelta(days=2))
    Match.objects.filter(pk=later.pk).update(scheduled_at=timezone.now() + timedelta(hours=1))

    up_next = [m.pk for m in client.get(HOME).context["up_next"]]

    assert up_next == [later.pk, untimed.pk]  # timed first, untimed last, overdue gone


def test_live_skips_inactive_events_everywhere(client, college_admin):
    match = live_match(college_admin, "kabaddi")
    Event.objects.filter(pk=match.event_id).update(is_active=False)

    assert client.get(HOME).context["matches"] == []
    assert client.get(reverse("web:live")).context["matches"] == []
    assert client.get(reverse("web:live_fragment")).context["matches"] == []
    assert "matches live" not in client.get(HOME).content.decode()  # header count too


# Keep the helpers used, so a refactor of test_live doesn't silently drop them here.
assert changed and unchanged


# ── Demo nits (2026-12-09) ──────────────────────────────


def test_the_public_timeline_reads_in_minute_order(client, college_admin):
    """A goal entered late for the 1st minute was listed after the 41st minute."""
    match = live_without_squads(live_match(college_admin, start=False))
    scorer = rostered(college_admin, match.home_team, "Rohan Verma")
    record(college_admin, match, "GOAL", match.home_team, scorer, minute=41)
    record(college_admin, match, "GOAL", match.home_team, scorer)  # no minute: after the 41'
    record(college_admin, match, "GOAL", match.home_team, scorer, minute=1)  # entered late

    html = client.get(match_url(match)).content.decode()
    timeline = html[html.index('id="timeline-heading"') :]
    lines = [li.split(">", 1)[1].split("</li>")[0] for li in timeline.split("<li")[1:]]

    assert lines == [
        "1&#x27; · Goal · Rohan Verma (COMP)",
        "41&#x27; · Goal · Rohan Verma (COMP)",
        "Goal · Rohan Verma (COMP)",
    ]
