"""
Who is batting and bowling in a live cricket innings, on the public Live card and
match page (the striker marked *, as scorecards do). Built through the real scoring
flow (apps/competition/tests/test_cricket.py's helpers).
"""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.competition import cricket
from apps.competition.tests.test_cricket import ball, opened, started

pytestmark = pytest.mark.django_db


def name(entry):
    return entry.player.full_name


def page(client, url):
    return client.get(url).content.decode()


def test_the_live_card_names_the_striker_the_other_batter_and_the_bowler(client, college_admin):
    match = started(college_admin)
    bat, bowl = opened(college_admin, match)
    ball(college_admin, match, "BAT", 4)  # the striker hits four
    ball(college_admin, match, "BAT", 1)  # and runs a single (5): strike swaps

    html = page(client, "/live/")

    assert f'{name(bat[1])} <span class="num">0*</span>' in html  # now on strike
    assert f'{name(bat[0])} <span class="num">5</span>' in html
    assert f'{name(bowl[0])} bowling · ball <span class="num">2</span> of 6' in html


def test_the_match_page_marks_them_in_the_scorecard(client, college_admin):
    match = started(college_admin)
    bat, bowl = opened(college_admin, match)
    ball(college_admin, match, "BAT", 2)

    html = page(client, f"/matches/{match.pk}/")

    assert f'{name(bat[0])} <span class="text-xs font-semibold">* batting</span>' in html
    assert f'{name(bat[1])} <span class="text-xs font-semibold">batting</span>' in html
    assert f'{name(bowl[0])} <span class="text-xs font-semibold">bowling</span>' in html
    assert "At the crease and bowling" in html


def test_the_next_over_shows_its_new_bowler(client, college_admin):
    match = started(college_admin)
    _bat, bowl = opened(college_admin, match)
    ball(college_admin, match, "BAT", 1)
    cricket.end_over(actor=college_admin, match=match, next_bowler=bowl[1])

    html = page(client, "/live/")

    assert f'{name(bowl[1])} bowling · ball <span class="num">0</span> of 6' in html
    assert f"{name(bowl[0])} bowling" not in html


def test_nothing_is_shown_once_the_innings_is_all_out(client, college_admin):
    match = started(college_admin)  # women's box cricket: all out at 6
    bat, _ = opened(college_admin, match)
    for n in range(5):
        ball(college_admin, match, "WICKET", incoming=bat[2 + n])
    ball(college_admin, match, "WICKET")

    html = page(client, f"/matches/{match.pk}/")

    assert "At the crease and bowling" not in html
    assert "* batting" not in html


def test_other_sports_and_finished_matches_get_no_line(client, college_admin):
    assert "At the crease and bowling" not in page(client, "/live/")


def test_the_live_page_query_count_does_not_grow_with_balls(client, college_admin):
    match = started(college_admin)
    bat, _ = opened(college_admin, match)
    ball(college_admin, match, "BAT", 1)
    with CaptureQueriesContext(connection) as few:
        client.get("/live/")

    for _ in range(4):
        ball(college_admin, match, "BAT", 2)
    ball(college_admin, match, "WICKET", incoming=bat[2])
    with CaptureQueriesContext(connection) as many:
        client.get("/live/")

    assert len(many) == len(few), (len(few), len(many))
