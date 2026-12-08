"""P5-22: the clock card, the minute filled in, the All out tick box, public clock."""

import pytest
from django.urls import reverse

from apps.competition import clock, events
from apps.competition.models import Match, PlayerEvent
from apps.competition.tests.test_clock import act, fresh, run_for, started

pytestmark = pytest.mark.django_db
P = Match.ClockPeriod


@pytest.fixture
def admin_client(client, college_admin):
    client.force_login(college_admin)
    return client


def url(match, name):
    return reverse(f"console:{name}", args=[match.pk])


def page(client, match):
    return client.get(url(match, "match_score")).content.decode()


def clock_card(html):
    start = html.index('aria-label="Match clock"')
    return html[start : html.index("</div>\n</div>", start)]


def test_the_clock_card_offers_the_next_step(admin_client, college_admin):
    match = started(college_admin)

    before = clock_card(page(admin_client, match))
    admin_client.post(url(match, "clock_act"), {"action": "start", "expected": ""})
    running = clock_card(page(admin_client, match))

    assert "Start the clock" in before
    assert "Pause" in running and "End half" in running and "data-clock" in running
    assert fresh(match).clock_period == P.FIRST_HALF


def test_a_double_tap_on_a_clock_button_moves_it_once(admin_client, college_admin):
    match = started(college_admin)
    data = {"action": "start", "expected": ""}

    admin_client.post(url(match, "clock_act"), data)
    again = admin_client.post(url(match, "clock_act"), data, follow=True)

    assert "The clock has already moved on." in again.content.decode()


def test_the_goal_panel_fills_in_the_minute(admin_client, college_admin):
    match = started(college_admin)
    act(college_admin, match, "start")
    run_for(match, 22 * 60 + 5)

    html = page(admin_client, match)

    assert (
        'name="minute" min="0" max="200" inputmode="numeric" placeholder="optional" value="23"'
        in html
    )


def test_raid_and_tackle_panels_offer_the_all_out_tick(admin_client, college_admin):
    match = started(college_admin, "kabaddi")
    columns = admin_client.get(url(match, "match_score")).context["event_columns"]

    flagged = {p["stat_type"].code for c in columns for p in c["scoring"] if p["all_out"]}
    codes = {p["stat_type"].code for c in columns for p in c["scoring"]}

    assert flagged == {"RAID_POINT", "TACKLE_POINT"}
    assert "ALL_OUT" in codes  # an All out on its own, for each side


def test_raid_with_all_out_from_the_screen_then_one_undo(admin_client, college_admin):
    match = started(college_admin, "kabaddi")
    raider = match.home_team.roster.order_by("pk").first().player
    raid = events.StatType.objects.get(sport__code="kabaddi", code="RAID_POINT")

    admin_client.post(
        url(match, "event_record"),
        {
            "stat_type": raid.pk,
            "team": match.home_team_id,
            "player": raider.pk,
            "value": "2",
            "all_out": "1",
        },
    )
    html = page(admin_client, match)
    main = PlayerEvent.objects.get(stat_type=raid)
    admin_client.post(reverse("console:event_undo", args=[main.pk]), {"match": match.pk})

    assert "↶ Undo: Raid point ×2" in html and "+ All out" in html
    assert html.count("+ All out") == 2  # the Undo button and the timeline line
    assert (fresh(match).home_score, PlayerEvent.objects.count()) == (0, 0)


def test_the_public_page_shows_the_clock(client, college_admin):
    match = started(college_admin, "kabaddi")
    act(college_admin, match, "start")
    run_for(match, 60)

    html = client.get(f"/matches/{match.pk}/").content.decode()

    assert "First half · " in html
    assert "19:00 left" in html and 'data-down="1"' in html
    assert clock.face(fresh(match)).limit == 1200


# ── Review fixes ──────────────────────────────────────


def test_live_cards_show_the_clock(client, college_admin):
    # The design's decision 3: the minute on the Live and Home pages' cards too.
    match = started(college_admin)
    act(college_admin, match, "start")
    run_for(match, 23 * 60)

    html = client.get("/live/").content.decode()

    assert "First half · " in html and ">23:00<" in html and "data-clock" in html


def test_only_the_console_corrects_the_phones_clock(admin_client, client, college_admin):
    # Public pages may be up to 30 s old at the edge: a server time in them would set
    # the clock back by that much, so they rely on the phone's own clock.
    match = started(college_admin)
    act(college_admin, match, "start")

    public = client.get(f"/matches/{match.pk}/").content.decode()
    live = client.get("/live/").content.decode()
    console = page(admin_client, match)

    assert "data-clock" in public and "data-now" not in public
    assert "data-clock" in live and "data-now" not in live
    assert "data-now=" in console
