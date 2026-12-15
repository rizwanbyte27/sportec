"""
P5-29 (BR-45, PRD v1.15): the balls of an over are counted. A dot ball is a Runs
ball worth 0; runs, byes, leg-byes and wickets count; wides, no-balls and strike
swaps don't. The count is worked out on read and only shown: End over stays a press.
"""

import pytest
from django.urls import reverse

from apps.competition import cricket, events
from apps.competition.models import Match, PlayerEvent
from apps.competition.tests.test_cricket import ball, now, opened, started

pytestmark = pytest.mark.django_db


def test_a_dot_ball_is_saved_as_zero_runs_and_keeps_the_strike(college_admin):
    match = started(college_admin)
    bat, _ = opened(college_admin, match)

    dot = ball(college_admin, match, "BAT", 0)

    st = now(match)
    assert (dot.value, st.runs, st.striker, st.balls) == (0, 0, bat[0], 1)
    match.refresh_from_db()
    assert match.home_score == 0
    assert events.describe(dot) == f"Over 1 · Dot ball · {bat[0].player.full_name} (COMP)"


def test_only_legal_balls_count_towards_the_over(college_admin):
    match = started(college_admin)
    opened(college_admin, match)

    for code, value in [("BAT", 0), ("BAT", 4), ("BYE", 1), ("LEG_BYE", 2)]:
        ball(college_admin, match, code, value)
    ball(college_admin, match, "WIDE", 1)  # bowled again
    ball(college_admin, match, "NO_BALL", 1)  # bowled again
    ball(college_admin, match, "SWAP")  # a correction, not a ball

    st = now(match)
    assert (st.balls, st.next_ball, st.overs_text) == (4, 5, "0.4")
    assert st.dots == [True, True, True, True, False, False]
    assert not st.over_full


def test_a_wicket_is_a_ball(college_admin):
    match = started(college_admin)
    bat, _ = opened(college_admin, match)

    ball(college_admin, match, "WICKET", out_end="STRIKER", incoming=bat[2])

    assert now(match).balls == 1


def test_six_balls_make_the_over_full_and_end_over_starts_the_count_again(college_admin):
    match = started(college_admin)
    _, bowl = opened(college_admin, match)

    for _ in range(6):
        ball(college_admin, match, "BAT", 0)
    st = now(match)
    assert (st.over_full, st.overs_text) == (True, "1.0")

    cricket.end_over(actor=college_admin, match=match, next_bowler=bowl[1])
    st = now(match)
    assert (st.balls, st.overs_done, st.overs_text, st.over_full) == (0, 1, "1", False)


def test_undo_takes_the_ball_out_of_the_count(college_admin):
    match = started(college_admin)
    opened(college_admin, match)
    ball(college_admin, match, "BAT", 1)
    ball(college_admin, match, "BAT", 0)

    cricket.undo_last(actor=college_admin, match=match)

    assert now(match).balls == 1


# ── The screen ────────────────────────────────────────


@pytest.fixture
def admin_client(client, college_admin):
    client.force_login(college_admin)
    return client


def score_page(client, match):
    return client.get(reverse("console:match_score", args=[match.pk])).content.decode()


def test_the_zero_tile_records_a_dot_ball_not_one_run(admin_client, college_admin):
    """The view once read a 0 as "no value" and saved 1 run."""
    match = started(college_admin)
    opened(college_admin, match)
    assert 'name="value" value="0"' in score_page(admin_client, match)

    admin_client.post(
        reverse("console:cricket_ball", args=[match.pk]), {"code": "BAT", "value": "0"}
    )

    assert list(PlayerEvent.objects.values_list("value", flat=True)) == [0]
    assert Match.objects.get(pk=match.pk).home_score == 0


def test_the_screen_shows_the_next_ball_then_asks_for_end_over(admin_client, college_admin):
    match = started(college_admin)
    opened(college_admin, match)
    for _ in range(3):
        ball(college_admin, match, "BAT", 0)

    html = score_page(admin_client, match)
    assert "Ball 4 of 6" in html and "0.3 ov" in html
    assert "press End over" not in html

    for _ in range(3):
        ball(college_admin, match, "BAT", 0)
    html = score_page(admin_client, match)
    assert "6 balls bowled: press End over and pick the next bowler." in html
    assert "1.0 ov" in html


def test_the_public_page_shows_overs_and_balls(client, college_admin):
    match = started(college_admin)
    opened(college_admin, match)
    ball(college_admin, match, "BAT", 4)
    ball(college_admin, match, "BAT", 0)

    html = client.get(f"/matches/{match.pk}/").content.decode()

    assert "(0.2 ov)" in html
