"""P5-24: the Extra time button beside the penalties, and the extra-time clock buttons."""

import pytest
from django.urls import reverse

from apps.competition.models import Stage
from apps.competition.tests.test_clock import act
from apps.competition.tests.test_extra_time import started, to_full_time

pytestmark = pytest.mark.django_db
PENALTIES = 'id="score-tiebreak"'


@pytest.fixture
def admin_client(client, college_admin):
    client.force_login(college_admin)
    return client


def page(client, match):
    return client.get(reverse("console:match_score", args=[match.pk])).content.decode()


def clock_buttons(html):
    start = html.index('aria-label="Match clock"')
    card = html[start : html.index("</div>\n</div>", start)]
    return [part.split("</button>")[0].split(">")[-1] for part in card.split("<button")[1:]]


def test_full_time_in_a_level_knockout_offers_extra_time_and_penalties(admin_client, college_admin):
    match = started(college_admin)
    to_full_time(college_admin, match)

    html = page(admin_client, match)

    assert clock_buttons(html) == ["Extra time", "Back to second half"]
    assert PENALTIES in html


def test_a_level_group_match_gets_no_extra_time(admin_client, college_admin):
    match = started(college_admin, Stage.GROUP)
    to_full_time(college_admin, match)

    assert clock_buttons(page(admin_client, match)) == ["Back to second half"]


def test_no_penalties_panel_while_the_halves_are_played(admin_client, college_admin):
    match = started(college_admin)
    act(college_admin, match, "start")

    assert PENALTIES not in page(admin_client, match)


def test_extra_time_has_its_own_buttons_and_hides_the_penalties(admin_client, college_admin):
    match = started(college_admin)
    to_full_time(college_admin, match)
    act(college_admin, match, "extra_time")

    html = page(admin_client, match)

    assert "Extra time, first half" in html
    assert clock_buttons(html) == ["Pause", "End half", "Back to full time"]
    assert PENALTIES not in html

    act(college_admin, match, "end_et_half")
    assert clock_buttons(page(admin_client, match)) == [
        "Start 2nd half of extra time",
        "Back to 1st half of extra time",
    ]
    act(college_admin, match, "et_second_half")
    assert clock_buttons(page(admin_client, match)) == ["Pause", "End extra time"]
    act(college_admin, match, "end_extra_time")
    html = page(admin_client, match)
    assert clock_buttons(html) == ["Back to 2nd half of extra time"] and PENALTIES in html


def test_extra_time_from_the_screen(admin_client, college_admin):
    match = started(college_admin)
    to_full_time(college_admin, match)

    response = admin_client.post(
        reverse("console:clock_act", args=[match.pk]),
        {"action": "extra_time", "expected": "FULL_TIME"},
        follow=True,
    )

    assert "Extra time, first half" in response.content.decode()


def test_public_pages_show_a_break_or_full_time_once(client, college_admin):
    """The label and the clock text were both shown at a break: "Full time · Full time"."""
    match = started(college_admin)
    to_full_time(college_admin, match)
    act(college_admin, match, "extra_time")

    playing = client.get(f"/matches/{match.pk}/").content.decode()
    assert "Extra time, first half · " in playing  # in play: label · time

    act(college_admin, match, "end_et_half")
    for url in ("/", f"/matches/{match.pk}/"):
        html = client.get(url).content.decode()
        assert "Extra time break" in html and "Extra time break · " not in html


def test_the_console_clock_names_a_break_or_full_time_once(admin_client, college_admin):
    """Demo nit: the card said "End of extra time" as its label and again as its time."""
    match = started(college_admin)
    to_full_time(college_admin, match)

    assert page(admin_client, match).count("Full time") == 1

    for action in ("extra_time", "end_et_half", "et_second_half", "end_extra_time"):
        act(college_admin, match, action)
    html = page(admin_client, match)
    card = html[html.index('aria-label="Match clock"') :]
    assert card[: card.index("<form")].count("End of extra time") == 1


def test_the_console_clock_still_shows_the_time_in_a_half(admin_client, college_admin):
    match = started(college_admin)
    act(college_admin, match, "start")

    card = page(admin_client, match).split('aria-label="Match clock"')[1]
    assert "First half" in card and "00:00" in card
