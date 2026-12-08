"""
P5-08 screens: the match screen and result correction (API_SPEC §5.5).
The rules are tested in apps/competition/tests/test_results.py; these check
the wiring: permission, PRG, messages, and which controls each state shows.
"""

import pytest

from apps.accounts.models import EventAssignment
from apps.competition import results
from apps.competition.models import Match
from apps.competition.tests.test_results import live, new_match
from apps.meet.tests.factories import event

pytestmark = pytest.mark.django_db
Status = Match.Status


@pytest.fixture
def admin_client(client, college_admin):
    client.force_login(college_admin)
    return client


def messages_of(response) -> list[str]:
    return [str(m) for m in response.context["messages"]]


SCORE_BUTTON = 'name="field" value="score"'


def url(match, action) -> str:
    return f"/console/matches/{match.pk}/{action}/"


# ── Permissions ────────────────────────────────────────


def test_sport_admin_gets_403_on_another_events_match(client, college_admin, sport_admin):
    EventAssignment.objects.create(user=sport_admin, event=event("cricket"))
    client.force_login(sport_admin)
    match = live(college_admin, "volleyball")

    responses = [client.get(url(match, "score")), client.get(url(match, "result"))] + [
        client.post(url(match, action), {"side": "home", "field": "score", "delta": 1})
        for action in ("start", "unstart", "adjust", "finish", "walkover", "result")
    ]

    assert [r.status_code for r in responses] == [403] * 8
    match.refresh_from_db()
    assert (match.status, match.home_score) == (Status.LIVE, 0)


@pytest.mark.parametrize("action", ["start", "unstart", "adjust", "finish", "walkover"])
def test_buttons_are_post_only(admin_client, action):
    assert admin_client.get(f"/console/matches/1/{action}/").status_code == 405


# ── Running a match ────────────────────────────────────


def test_start_score_and_finish_a_match(admin_client, college_admin):
    # P5-19: a best-of-3 volleyball match played through the set buttons.
    match = new_match(college_admin, "volleyball")
    home, away = match.home_team_id, match.away_team_id

    admin_client.post(url(match, "start"))
    for winner in (home, away, home):  # sets: COMP, MECH, COMP
        admin_client.post(url(match, "sets/point"), {"team": winner})
        admin_client.post(url(match, "sets/end"))
    response = admin_client.post(url(match, "finish"), follow=True)

    match.refresh_from_db()
    assert (match.status, match.home_score, match.away_score) == (Status.COMPLETED, 2, 1)
    assert match.winner == match.home_team
    assert messages_of(response)[-1] == "Match finished."
    assert "COMP won" in response.content.decode()


def test_refused_tap_shows_the_reason(admin_client, college_admin):
    match = live(college_admin, "football")

    response = admin_client.post(
        url(match, "adjust"), {"side": "home", "field": "score", "delta": 1}, follow=True
    )

    assert messages_of(response) == ["Football goals are recorded as player events."]


def test_score_screen_shows_controls_for_the_state(admin_client, college_admin):
    scheduled = new_match(
        college_admin, "chess"
    )  # P5-19: set sports have their own controls; chess keeps the panel
    page = admin_client.get(url(scheduled, "score")).content.decode()
    assert "Start match" in page and SCORE_BUTTON not in page

    manual = results.start_match(actor=college_admin, match=scheduled)
    page = admin_client.get(url(manual, "score")).content.decode()
    assert SCORE_BUTTON in page and "Finish match" in page

    by_events = live(college_admin, "kabaddi")
    page = admin_client.get(url(by_events, "score")).content.decode()
    assert SCORE_BUTTON not in page and "recorded as player events" in page


def test_level_knockout_shows_the_shootout_controls(admin_client, college_admin):
    match = live(college_admin, "football", score=(1, 1))

    page = admin_client.get(url(match, "score")).content.decode()

    assert "Level at the end? Penalty shoot-out" in page
    assert 'name="field" value="tiebreak"' in page
    assert '<details class="card mt-4 p-4 sm:p-6" >' in page  # folded until started


def test_level_super_over_asks_who_won(admin_client, college_admin):
    match = live(college_admin, "cricket", score=(120, 120))
    # A score set directly, with no innings: a cricket match from before P5-21 (no overs
    # copied). Under the P5-21 rules a tie is played out (test_cricket_screens.py).
    Match.objects.filter(pk=match.pk).update(overs_per_innings=None)

    page = admin_client.get(url(match, "score")).content.decode()
    assert "who won the super over?" in page

    response = admin_client.post(url(match, "finish"), follow=True)
    assert messages_of(response) == ["The score is level: pick who won the super over."]

    admin_client.post(url(match, "finish"), {"winner": match.away_team_id})
    match.refresh_from_db()
    assert (match.winner, match.decided_by) == (match.away_team, Match.DecidedBy.SUPER_OVER)


def test_walkover_needs_a_team(admin_client, college_admin):
    match = new_match(college_admin, "chess")

    response = admin_client.post(url(match, "walkover"), {"result_type": "WALKOVER"}, follow=True)
    assert messages_of(response) == ["Pick the entry that goes through."]

    admin_client.post(
        url(match, "walkover"), {"result_type": "WALKOVER", "winner": match.away_team_id}
    )
    match.refresh_from_db()
    assert (match.status, match.winner) == (Status.COMPLETED, match.away_team)


# ── Correcting a result ────────────────────────────────


def test_correct_a_manual_result(admin_client, college_admin):
    match = results.finish_match(
        actor=college_admin, match=live(college_admin, "chess", score=(1, 0))
    )  # P5-19: set sports are corrected by reopening; chess keeps the form

    response = admin_client.post(url(match, "result"), {"home_score": 0, "away_score": 1})

    match.refresh_from_db()
    assert response.status_code == 302
    assert (match.away_score, match.winner) == (1, match.away_team)


def test_event_scored_result_keeps_its_score(admin_client, college_admin):
    match = results.finish_match(
        actor=college_admin, match=live(college_admin, "kabaddi", score=(30, 25))
    )

    form = admin_client.get(url(match, "result")).context["form"]
    assert form.fields["home_score"].disabled

    admin_client.post(url(match, "result"), {"home_score": 0, "away_score": 99})
    match.refresh_from_db()
    assert (match.home_score, match.away_score) == (30, 25)  # disabled fields are ignored


def test_fixtures_list_offers_the_next_step(admin_client, college_admin):
    match = new_match(college_admin, "volleyball")
    fixtures = f"/console/events/{match.event_id}/fixtures/"

    assert ">Start<" in admin_client.get(fixtures).content.decode()
    results.start_match(actor=college_admin, match=match)
    assert ">Score<" in admin_client.get(fixtures).content.decode()
