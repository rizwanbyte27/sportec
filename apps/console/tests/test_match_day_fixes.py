"""
P5-38: fixes from the UX audit of 2026-12-30: a half nobody ended, both teams' buttons
side by side, buttons told apart by more than their label, Undo above the openers panel
and fold-outs big enough for a thumb.
"""

import re

import pytest
from django.urls import reverse

from apps.competition import clock
from apps.competition.tests.test_clock import act, fresh, run_for, started
from apps.meet.models import Event

pytestmark = pytest.mark.django_db

HOUR = 60 * 60
WARNING = "This half has run longer than it should."


@pytest.fixture
def admin_client(client, college_admin):
    client.force_login(college_admin)
    return client


def page(client, match):
    return client.get(reverse("console:match_score", args=[match.pk])).content.decode()


def running_for(admin, seconds):
    match = started(admin)
    act(admin, match, "start")
    return run_for(match, seconds)


# ── A half nobody ended ───────────────────────────────


def test_a_forgotten_half_leaves_the_minute_empty_so_a_goal_is_not_refused(
    admin_client, college_admin
):
    match = running_for(college_admin, 4 * HOUR)

    html = page(admin_client, match)

    minutes = re.findall(r'<input[^>]*name="minute"[^>]*>', html)
    assert minutes and not any("value=" in field for field in minutes)


def test_the_last_minute_an_event_may_carry_is_still_filled_in(college_admin):
    match = running_for(college_admin, 199 * 60)
    assert clock.minute(match) == clock.MAX_MINUTE == 200

    assert clock.minute(run_for(match, 60)) is None


def test_the_scorer_is_warned_after_thirty_minutes_in_one_half(admin_client, college_admin):
    match = running_for(college_admin, 29 * 60)
    assert WARNING not in page(admin_client, match)

    run_for(match, 60)

    assert WARNING in page(admin_client, match)


def test_a_longer_half_is_not_called_forgotten_before_its_end(college_admin):
    Event.objects.filter(sport__code="football").update(half_minutes=45)
    match = running_for(college_admin, 54 * 60)
    assert not clock.face(match).forgotten

    assert clock.face(run_for(match, 60)).forgotten


def test_public_pages_show_the_half_but_not_a_forgotten_time(client, college_admin):
    match = running_for(college_admin, 3 * HOUR)

    for path in (f"/matches/{match.pk}/", "/live/"):
        html = client.get(path).content.decode()
        assert "First half" in html and "data-clock" not in html, path


def test_ending_a_forgotten_half_clears_the_warning(admin_client, college_admin):
    match = running_for(college_admin, 3 * HOUR)

    act(college_admin, match, "end_half")

    assert not clock.face(fresh(match)).forgotten
    assert WARNING not in page(admin_client, match)


# ── The scoring buttons ───────────────────────────────


def test_each_kind_of_button_has_its_own_look(admin_client, college_admin):
    match = started(college_admin)

    columns = admin_client.get(reverse("console:match_score", args=[match.pk])).context[
        "event_columns"
    ]

    tones = {panel["stat_type"].code: panel["tone"] for panel in columns[0]["scoring"]}
    assert tones == {
        "GOAL": "main",
        "PENALTY_GOAL": "second",
        "OWN_GOAL": "second",
        "YELLOW_CARD": "yellow",
        "RED_CARD": "red",
    }


@pytest.mark.parametrize("sport", ["football", "kabaddi"])
def test_the_shared_grid_has_a_row_for_every_button(admin_client, college_admin, sport):
    # Too few rows and the away team's buttons would start in the home team's column.
    match = started(college_admin, sport)

    response = admin_client.get(reverse("console:match_score", args=[match.pk]))

    home, away = response.context["event_columns"]
    assert len(home["scoring"]) == len(away["scoring"])
    assert len(home["more"]) == len(away["more"])
    rows = 1 + len(home["scoring"]) + bool(home["sub"])
    assert f'class="pair-grid mt-4" style="--rows: {rows}"' in response.content.decode()


# ── Undo and fold-outs ────────────────────────────────


def test_undo_comes_before_the_openers_panel_of_the_next_innings(admin_client, college_admin):
    from apps.console.tests.test_cricket_screens import opened, play_innings
    from apps.console.tests.test_cricket_screens import started as started_cricket

    match = started_cricket(college_admin)
    _, bowl = opened(college_admin, match)
    play_innings(college_admin, match, bowl, 4)

    html = page(admin_client, match)

    assert html.count("↶ Undo") == 1
    assert html.index("↶ Undo") < html.index('id="ck-innings"')


@pytest.mark.parametrize("sport", ["football", "kabaddi"])
def test_every_fold_out_on_a_live_score_page_is_a_thumb_tall(admin_client, college_admin, sport):
    html = page(admin_client, started(college_admin, sport))

    main = html[html.index('<main id="main"') :]
    summaries = re.findall(r'<summary class="([^"]*)"', main)
    assert summaries
    assert all("min-h-11" in classes or "h-14" in classes for classes in summaries)
