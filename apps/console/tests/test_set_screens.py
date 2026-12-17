"""P5-19: the set sports' console screen and the public set scores (BR-50–BR-52)."""

import pytest
from django.urls import reverse

from apps.accounts.models import EventAssignment
from apps.competition import results, sets
from apps.competition.models import SetPoint, Status
from apps.competition.tests.test_results import new_match
from apps.competition.tests.test_sets import finished_before_p5_19
from apps.meet.models import Event
from apps.meet.tests.factories import event

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin_client(client, college_admin):
    client.force_login(college_admin)
    return client


def started(admin, sport="volleyball"):
    return results.start_match(actor=admin, match=new_match(admin, sport))


def url(match, action):
    return reverse(f"console:{action}", args=[match.pk])


def page(client, match):
    return client.get(url(match, "match_score")).content.decode()


def test_the_set_screen_shows_the_set_and_one_tap_points(admin_client, college_admin):
    Event.objects.filter(sport__code="volleyball", gender="M").update(set_target=15)
    match = started(college_admin)

    html = page(admin_client, match)

    assert "Set 1 · to 15 · best of 3" in html
    assert html.count(url(match, "set_point")) == 2  # +1 COMP, +1 MECH
    assert 'aria-label="+1 point to COMP"' in html  # screen readers hear the team
    assert "End set 1" in html
    assert "Finish match" not in html  # not decided yet
    assert 'value="home:1"' not in html  # no typed score for set sports
    assert "recorded as player events" not in html  # browser check: wrong label for sets


def test_tapping_points_then_ending_the_set(admin_client, college_admin):
    match = started(college_admin)

    for _ in range(3):
        admin_client.post(url(match, "set_point"), {"team": match.home_team_id})
    admin_client.post(url(match, "set_point"), {"team": match.away_team_id})
    html = page(admin_client, match)
    response = admin_client.post(url(match, "set_end"), follow=True)

    assert 'COMP wins set 1, <span class="num">3–1</span>.' in html
    assert "Set 1 to COMP." in response.content.decode()
    match.refresh_from_db()
    assert (match.home_score, match.away_score) == (1, 0)


def test_a_level_set_reopens_the_end_panel_with_the_reason(admin_client, college_admin):
    match = started(college_admin)
    sets.add_point(actor=college_admin, match=match, team=match.home_team)
    sets.add_point(actor=college_admin, match=match, team=match.away_team)

    html = page(admin_client, match)
    response = admin_client.post(url(match, "set_end"), follow=True)

    assert "a set can't end level" in html and "disabled" in html  # template text: not escaped
    assert response.context["open_panel"] == "set-end"
    body = response.content.decode()
    panel = body[body.index('id="set-end"') :]
    assert "Set 1 is level at 1–1" in panel[: panel.index("</details>")]


def test_decided_shows_finish_and_no_more_point_buttons(admin_client, college_admin):
    match = started(college_admin)
    for _ in range(2):
        sets.add_point(actor=college_admin, match=match, team=match.home_team)
        sets.end_set(actor=college_admin, match=match)

    html = page(admin_client, match)

    assert "has won 2 sets: finish the match below." in html
    assert url(match, "set_point") not in html
    assert "Finish match" in html
    assert "↶ Undo: End of set 2 (won by COMP)" in html


def test_undo_from_the_screen(admin_client, college_admin):
    match = started(college_admin)
    admin_client.post(url(match, "set_point"), {"team": match.away_team_id})

    response = admin_client.post(url(match, "set_undo"), follow=True)

    assert "Removed: Point to MECH (set 1)." in response.content.decode()
    assert SetPoint.objects.count() == 0


def test_tug_of_war_names_the_winner_of_each_pull(admin_client, college_admin):
    match = started(college_admin, "tug-of-war")

    html = page(admin_client, match)
    admin_client.post(url(match, "set_end"), {"winner": match.away_team_id})

    assert "Who won pull 1?" in html and url(match, "set_point") not in html
    match.refresh_from_db()
    assert match.away_score == 1


def test_a_finished_set_match_offers_reopen(admin_client, college_admin):
    match = started(college_admin)
    for _ in range(2):
        sets.add_point(actor=college_admin, match=match, team=match.home_team)
        sets.end_set(actor=college_admin, match=match)
    match = results.finish_match(actor=college_admin, match=match)

    html = page(admin_client, match)
    response = admin_client.post(url(match, "match_reopen"), follow=True)

    assert "Reopen to correct" in html and "Correct the result" not in html
    assert 'num">1–0</span> · <span class="num">1–0</span>' in html  # sets shown when finished
    assert "Reopened: correct the sets" in response.content.decode()
    match.refresh_from_db()
    assert match.status == Status.LIVE


def test_a_point_for_a_team_not_in_the_match_is_a_404(admin_client, college_admin):
    match = started(college_admin)

    assert admin_client.post(url(match, "set_point"), {"team": "abc"}).status_code == 404


def test_sport_admin_outside_the_event_gets_403(client, college_admin, sport_admin):
    match = started(college_admin)
    EventAssignment.objects.create(user=sport_admin, event=event("cricket"))
    client.force_login(sport_admin)

    responses = [
        client.post(url(match, "set_point"), {"team": match.home_team_id}),
        client.post(url(match, "set_end")),
        client.post(url(match, "set_undo")),
        client.post(url(match, "match_reopen")),
    ]

    assert [r.status_code for r in responses] == [403, 403, 403, 403]


def test_the_public_match_page_shows_each_set(client, college_admin):
    match = started(college_admin)
    for _ in range(2):
        sets.add_point(actor=college_admin, match=match, team=match.home_team)
    sets.end_set(actor=college_admin, match=match)
    sets.add_point(actor=college_admin, match=match, team=match.away_team)

    html = client.get(f"/matches/{match.pk}/").content.decode()

    # P5-17: each number is named (data-score) so a change can animate; the text is unchanged.
    assert (
        'Set 1 <span class="num"><span data-score="set-1-home">2</span>–'
        '<span data-score="set-1-away">0</span></span>'
    ) in html
    assert (
        'Set 2 <span class="num"><span data-score="set-2-home">0</span>–'
        '<span data-score="set-2-away">1</span></span> · now'
    ) in html


def test_live_cards_show_the_points_of_the_set_being_played(client, college_admin):
    # Review fix: the score on a live card counts sets won, so 0–0 for the whole
    # first set; the card now also shows the set being played.
    match = started(college_admin)
    sets.add_point(actor=college_admin, match=match, team=match.home_team)

    html = client.get("/live/").content.decode()

    assert (
        'Set 1: <span class="num"><span data-score="set-home">1</span>–'
        '<span data-score="set-away">0</span></span>'
    ) in html


def test_an_older_finished_set_match_offers_the_form_not_reopen(admin_client, college_admin):
    match = finished_before_p5_19(college_admin)

    html = page(admin_client, match)

    assert "Correct the result" in html and "Reopen to correct" not in html


def test_a_double_tap_on_undo_removes_one_point(admin_client, college_admin):
    # P5-21b review: Undo removes "the newest", so a repeated request would take two.
    match = started(college_admin)
    sets.add_point(actor=college_admin, match=match, team=match.home_team)
    sets.add_point(actor=college_admin, match=match, team=match.away_team)
    token = sets.undo_token(match)

    admin_client.post(url(match, "set_undo"), {"undo": token})
    again = admin_client.post(url(match, "set_undo"), {"undo": token}, follow=True)

    assert list(SetPoint.objects.values_list("team", flat=True)) == [match.home_team_id]
    assert "Already undone" in again.content.decode()


def test_the_end_set_form_sends_the_set_it_shows(admin_client, college_admin):
    match = started(college_admin, "tug-of-war")

    html = page(admin_client, match)

    assert '<input type="hidden" name="set" value="1">' in html


def test_a_double_tap_on_end_pull_from_the_screen_counts_once(admin_client, college_admin):
    match = started(college_admin, "tug-of-war")
    form = {"winner": match.home_team_id, "set": 1}

    admin_client.post(url(match, "set_end"), form)
    again = admin_client.post(url(match, "set_end"), form, follow=True)

    match.refresh_from_db()
    assert (match.home_score, match.away_score) == (1, 0)
    assert "Pull 1 has already ended" in again.content.decode()


def test_undo_names_a_pull_in_tug_of_war(admin_client, college_admin):
    """Demo nit: Undo said "End of set 1" for a pull."""
    match = started(college_admin, "tug-of-war")
    sets.end_set(actor=college_admin, match=match, winner=match.home_team)

    html = page(admin_client, match)

    assert f"Undo: End of pull 1 (won by {match.home_team.label})" in html


def test_undo_still_names_a_set_on_points(admin_client, college_admin):
    match = started(college_admin)
    sets.add_point(actor=college_admin, match=match, team=match.home_team)
    sets.end_set(actor=college_admin, match=match)

    assert "Undo: End of set 1" in page(admin_client, match)


def test_ending_and_undoing_a_pull_say_pull(admin_client, college_admin):
    match = started(college_admin, "tug-of-war")

    ended = admin_client.post(
        url(match, "set_end"), {"winner": match.home_team_id, "set": 1}, follow=True
    ).content.decode()
    undone = admin_client.post(
        url(match, "set_undo"), {"undo": sets.undo_token(match)}, follow=True
    ).content.decode()

    assert f"Pull 1 to {match.home_team.label}." in ended
    assert f"Removed: End of pull 1 (won by {match.home_team.label})." in undone
