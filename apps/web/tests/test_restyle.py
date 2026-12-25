"""P5-37 (FR-53): the public look, the scorers on live cards and the championship bars."""

import pytest
from django.conf import settings
from django.urls import reverse

from apps.competition.models import Match
from apps.competition.tests.helpers import live_without_squads
from apps.web.tests.test_home_and_match import record, rostered, won_final
from apps.web.tests.test_live import live_match

pytestmark = pytest.mark.django_db

SITE = '<html lang="en-IN" class="site">'


@pytest.mark.parametrize("url", ["/", "/live/", "/fixtures/", "/accounts/login/", "/nope/"])
def test_public_and_login_pages_wear_the_site_look(client, url):
    html = client.get(url).content.decode()

    assert SITE in html and "Barlow+Condensed" in html and "Sofia+Sans" not in html


def test_the_console_keeps_its_own_look(client, college_admin):
    client.force_login(college_admin)

    html = client.get(reverse("console:dashboard")).content.decode()

    assert '<html lang="en-IN">' in html and SITE not in html
    assert "Sofia+Sans" in html and "Barlow+Condensed" not in html


def test_a_live_football_card_names_the_scorers_on_the_side_they_count_for(client, college_admin):
    match = live_without_squads(live_match(college_admin, "football", start=False))
    scorer = rostered(college_admin, match.home_team, "Rohan Verma")
    unlucky = rostered(college_admin, match.away_team, "Karan Patil")
    record(college_admin, match, "GOAL", match.home_team, scorer, minute=12)
    record(college_admin, match, "OWN_GOAL", match.away_team, unlucky, minute=30)
    record(college_admin, match, "YELLOW_CARD", match.away_team, unlucky, minute=31)

    response = client.get(reverse("web:live"))

    (card,) = response.context["matches"]
    home, away = card.goal_lines
    assert [line.name for line in home["groups"][0]] == ["Rohan Verma", "Karan Patil"]
    assert away["groups"][0] == []
    html = response.content.decode()
    assert (
        "Rohan Verma" in html and scorer.roll_number not in html
    )  # names, never roll numbers (NFR-03)


def test_a_live_match_without_goals_or_of_another_sport_has_no_scorer_lines(client, college_admin):
    live_match(college_admin, "football")
    live_match(college_admin, "kabaddi")

    cards = client.get(reverse("web:live")).context["matches"]

    assert [card.goal_lines for card in cards] == [[], []]


def test_championship_bars_compare_with_the_leader(client, college_admin):
    won_final(college_admin)  # COMP 5, MECH 3

    html = client.get("/").content.decode()

    assert "width: 100%" in html and "width: 60%" in html


@pytest.mark.parametrize(("score", "wide"), [(9, False), (10, True)])
def test_a_two_digit_score_leaves_room_for_the_team_names(client, college_admin, score, wide):
    """36-41 beside "COMP" broke the name in two on a narrow card."""
    match = live_match(college_admin, "kabaddi")
    Match.objects.filter(pk=match.pk).update(away_score=score)

    html = client.get(reverse("web:live")).content.decode()

    assert ("is-wide" in html) is wide


def test_names_and_long_scores_follow_the_width_of_the_card():
    css = (settings.BASE_DIR / "static" / "css" / "sportec.css").read_text(encoding="utf-8")

    assert "article[data-match]{container-type:inline-size}" in css
    for part in (".side", ".score.is-wide", ".score.is-long"):
        assert f"article[data-match] {part}{{font-size:clamp(" in css, part
