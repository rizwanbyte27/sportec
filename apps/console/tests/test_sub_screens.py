"""P5-25: the Substitution panel, its refusals, and substitutions in the timelines and Undo."""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.competition import results
from apps.competition.models import Substitution
from apps.competition.tests.test_squads import entries
from apps.competition.tests.test_subs import football, goal, sub

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin_client(client, college_admin):
    client.force_login(college_admin)
    return client


def url(match, name):
    return reverse(f"console:{name}", args=[match.pk])


def panel(html, team):
    start = html.index(f'id="sub-{team.pk}"')
    return html[start : html.index("</details>", start)]


def test_the_panel_lists_who_is_on_and_who_can_come_on(admin_client, college_admin):
    match = football(college_admin)
    p = entries(match.home_team)

    html = panel(admin_client.get(url(match, "match_score")).content.decode(), match.home_team)

    off, on = html.split("<legend", 2)[1:]
    assert p[0].player.full_name in off and p[9].player.full_name not in off
    assert p[9].player.full_name in on and p[0].player.full_name not in on
    assert " checked" not in html  # nothing picked in advance (BR-30)


def test_a_substitution_from_the_screen_shows_in_the_timeline_and_undo(admin_client, college_admin):
    match = football(college_admin)
    p = entries(match.home_team)

    response = admin_client.post(
        url(match, "sub_record"),
        {"team": match.home_team_id, "off": p[0].pk, "on": p[9].pk, "minute": "60"},
        follow=True,
    )

    html = response.content.decode()
    line = f"60&#x27; · Substitution · {p[9].player.full_name} on, {p[0].player.full_name} off"
    assert f"↶ Undo: {line}" in html
    # The scoring tiles now offer the player who came on, not the one who went off.
    assert p[9].player.full_name in html.split('id="sub-')[0]


def test_a_refusal_reopens_the_panel_with_the_reason(admin_client, college_admin):
    match = football(college_admin)
    p = entries(match.home_team)

    response = admin_client.post(
        url(match, "sub_record"),
        {"team": match.home_team_id, "off": p[9].pk, "on": p[10].pk, "minute": "10"},
        follow=True,
    )

    html = response.content.decode()
    assert f"open=sub-{match.home_team_id}" in response.redirect_chain[-1][0]
    assert "Pick a COMP player on the field at 10&#x27;." in panel(html, match.home_team)
    assert not Substitution.objects.exists()


def test_undo_removes_the_substitution_and_a_double_tap_is_harmless(admin_client, college_admin):
    match = football(college_admin)
    p = entries(match.home_team)
    made = sub(college_admin, match, p[0], p[9], 30)
    delete = reverse("console:sub_delete", args=[made.pk])

    admin_client.post(delete, {"match": match.pk})
    again = admin_client.post(delete, {"match": match.pk}, follow=True)

    assert not Substitution.objects.exists()
    assert "Already removed." in again.content.decode()


def test_the_public_timeline_shows_the_substitution(client, college_admin):
    match = football(college_admin)
    p = entries(match.home_team)
    sub(college_admin, match, p[0], p[9], 60)

    html = client.get(f"/matches/{match.pk}/").content.decode()

    assert f"{p[9].player.full_name} on, {p[0].player.full_name} off" in html


def test_the_scoring_screen_query_count_doesnt_grow_with_the_match(admin_client, college_admin):
    """Review fix: "sent off" was 2 queries per player, ~114 queries a page on Neon."""
    match = football(college_admin)
    p = entries(match.home_team)
    page = url(match, "match_score")
    with CaptureQueriesContext(connection) as before:
        admin_client.get(page)
    sub(college_admin, match, p[0], p[9], 30)
    sub(college_admin, match, p[1], p[10], 40)
    goal(college_admin, match, p[2], 41, code="YELLOW_CARD")
    with CaptureQueriesContext(connection) as after:
        admin_client.get(page)

    assert len(after) <= len(before) + 2
    assert len(after) < 60


def test_a_finished_match_offers_the_substitution_as_a_correction(admin_client, college_admin):

    match = football(college_admin)
    p = entries(match.home_team)
    goal(college_admin, match, p[3], 10)
    match = results.finish_match(actor=college_admin, match=match)

    html = admin_client.get(url(match, "match_score")).content.decode()
    assert "Correct player events" in html and f'id="sub-{match.home_team_id}"' in html

    response = admin_client.post(
        url(match, "sub_record"),
        {"team": match.home_team_id, "off": p[9].pk, "on": p[10].pk, "minute": "50"},
        follow=True,
    )
    html = response.content.decode()
    assert '<details class="card mt-4 p-4" open>' in html  # the corrections stay open
    assert "Pick a COMP player on the field at 50&#x27;." in panel(html, match.home_team)
