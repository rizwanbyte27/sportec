"""P5-23: the card buttons, the Goal panel's "Assisted by", and the timelines."""

import pytest
from django.urls import reverse

from apps.competition import events
from apps.competition.models import PlayerEvent
from apps.competition.tests.test_cards_assists import players, record, started
from apps.meet.models import StatType

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin_client(client, college_admin):
    client.force_login(college_admin)
    return client


def url(match, name):
    return reverse(f"console:{name}", args=[match.pk])


def stat(code):
    return StatType.objects.get(sport__code="football", code=code)


def panel(html, stat_type, team):
    start = html.index(f'id="ev-{stat_type.pk}-{team.pk}"')
    return html[start : html.index("</details>", start)]


def test_only_the_goal_panel_offers_an_assist(admin_client, college_admin):
    match = started(college_admin)

    html = admin_client.get(url(match, "match_score")).content.decode()

    goal = panel(html, stat("GOAL"), match.home_team)
    assert "Assisted by (optional)" in goal and "No assist" in goal
    assert "Assisted by" not in panel(html, stat("PENALTY_GOAL"), match.home_team)
    assert "Assisted by" not in panel(html, stat("YELLOW_CARD"), match.home_team)
    assert " checked" not in goal  # nothing picked in advance (BR-30)


def test_a_goal_with_an_assist_from_the_screen(admin_client, college_admin):
    match = started(college_admin)
    rohan, kunal = players(match.home_team)[:2]

    response = admin_client.post(
        url(match, "event_record"),
        {
            "stat_type": stat("GOAL").pk,
            "team": match.home_team_id,
            "player": rohan.pk,
            "assist": kunal.pk,
            "minute": "23",
        },
        follow=True,
    )

    html = response.content.decode()
    assert f"↶ Undo: 23&#x27; · Goal · {rohan.full_name} (COMP), assist {kunal.full_name}" in html
    assert PlayerEvent.objects.filter(stat_type__code="ASSIST", player=kunal).exists()


def test_no_assist_saves_just_the_goal(admin_client, college_admin):
    match = started(college_admin)
    rohan = players(match.home_team)[0]

    admin_client.post(
        url(match, "event_record"),
        {
            "stat_type": stat("GOAL").pk,
            "team": match.home_team_id,
            "player": rohan.pk,
            "assist": "",
        },
    )

    assert list(PlayerEvent.objects.values_list("stat_type__code", flat=True)) == ["GOAL"]


def test_a_sent_off_player_is_refused_with_the_reason_in_the_panel(admin_client, college_admin):
    match = started(college_admin)
    rohan = players(match.home_team)[0]
    record(college_admin, match, "RED_CARD", match.home_team, rohan)

    response = admin_client.post(
        url(match, "event_record"),
        {"stat_type": stat("GOAL").pk, "team": match.home_team_id, "player": rohan.pk},
        follow=True,
    )

    assert "was sent off in this match." in panel(
        response.content.decode(), stat("GOAL"), match.home_team
    )


def test_the_public_timeline_marks_the_sending_off(client, college_admin):
    match = started(college_admin)
    rohan, kunal = players(match.home_team)[:2]
    record(college_admin, match, "YELLOW_CARD", match.home_team, rohan, minute=10)
    record(college_admin, match, "YELLOW_CARD", match.home_team, rohan, minute=40)
    record(
        college_admin,
        match,
        "GOAL",
        match.home_team,
        kunal,
        minute=55,
        assist=players(match.home_team)[2],
    )

    html = client.get(f"/matches/{match.pk}/").content.decode()

    assert "Yellow card" in html and "· 2nd yellow: sent off" in html
    assert ", assist " in html
    assert html.count("Assist ·") == 0  # the assist is part of the goal's line
    assert events.sent_off(match, rohan)
