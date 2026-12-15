"""P5-21b: the cricket console screen and the public scorecard (BR-43–BR-49)."""

import pytest
from django.urls import reverse

from apps.accounts.models import EventAssignment
from apps.competition import cricket
from apps.competition.models import Match, PlayerEvent
from apps.competition.tests.helpers import pick_squads
from apps.competition.tests.test_cricket import opened, scheduled, started, starters
from apps.meet.tests.factories import event

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin_client(client, college_admin):
    client.force_login(college_admin)
    return client


def url(match, name):
    return reverse(f"console:{name}", args=[match.pk])


def page(client, match):
    return client.get(url(match, "match_score"))


def post_ball(client, match, code, **data):
    return client.post(url(match, "cricket_ball"), {"code": code, **data}, follow=True)


def panel_of(html, panel_id):
    start = html.index(f'id="{panel_id}"')
    return html[start : html.index("</details>", start)]


# ── Before Start: the toss ────────────────────────────


def test_a_scheduled_cricket_match_asks_for_the_toss(admin_client, college_admin):
    match = pick_squads(college_admin, scheduled(college_admin))
    Match.objects.filter(pk=match.pk).update(toss_winner=None, toss_choice="")

    html = page(admin_client, match).content.decode()
    response = admin_client.post(
        url(match, "cricket_toss"), {"winner": match.away_team_id, "choice": "BOWL"}, follow=True
    )

    assert "Who won the toss?" in html and "Not recorded" in html
    assert "Toss: MECH chose to bowl." in response.content.decode()
    match.refresh_from_db()
    assert (match.toss_winner, match.toss_choice) == (match.away_team, "BOWL")


def test_a_toss_without_a_winner_reopens_its_panel(admin_client, college_admin):
    match = scheduled(college_admin)

    response = admin_client.post(url(match, "cricket_toss"), {"choice": "BAT"}, follow=True)

    assert response.context["open_panel"] == "ck-toss"
    assert "Pick who won the toss." in panel_of(response.content.decode(), "ck-toss")


# ── Live: opening an innings ──────────────────────────


def test_live_without_an_innings_offers_only_the_openers_panel(admin_client, college_admin):
    match = started(college_admin)

    response = page(admin_client, match)
    html = response.content.decode()

    assert "Innings 1:" in html and "Start innings 1" in html
    panel = panel_of(html, "ck-innings")
    for entry in starters(match.home_team):
        assert f'name="striker" value="{entry.pk}"' in panel
    for entry in starters(match.away_team):
        assert f'name="bowler" value="{entry.pk}"' in panel
    assert response.context["event_columns"] is None  # no general event panels
    assert "Finish match" not in html  # not before the second innings is over


def test_opening_the_innings_from_the_screen(admin_client, college_admin):
    match = started(college_admin)
    bat, bowl = starters(match.home_team), starters(match.away_team)

    response = admin_client.post(
        url(match, "cricket_innings"),
        {"striker": bat[0].pk, "non_striker": bat[1].pk, "bowler": bowl[0].pk},
        follow=True,
    )

    html = response.content.decode()
    assert "Innings 1 under way." in html
    assert f"★ {bat[0].player.full_name}" in html
    assert f"Bowling: {bowl[0].player.full_name}" in html


def test_two_same_openers_reopen_the_panel_with_the_reason(admin_client, college_admin):
    match = started(college_admin)
    bat, bowl = starters(match.home_team), starters(match.away_team)

    response = admin_client.post(
        url(match, "cricket_innings"),
        {"striker": bat[0].pk, "non_striker": bat[0].pk, "bowler": bowl[0].pk},
        follow=True,
    )

    assert "Pick two different openers." in panel_of(response.content.decode(), "ck-innings")


# ── Live: balls ───────────────────────────────────────


def test_runs_extras_and_a_wicket_from_the_screen(admin_client, college_admin):
    match = started(college_admin)
    bat, _ = opened(college_admin, match)

    post_ball(admin_client, match, "BAT", value="4")
    post_ball(admin_client, match, "WIDE", value="2")  # 1 run run: strike swaps
    response = post_ball(admin_client, match, "WICKET", out_end="STRIKER", incoming=bat[2].pk)

    match.refresh_from_db()
    assert (match.home_score, match.home_wickets) == (6, 1)
    html = response.content.decode()
    assert "Recorded: Over 1 · Wicket" in html
    assert f"★ {bat[2].player.full_name}" in html  # came in at the striker's end


def test_a_wicket_without_who_comes_in_reopens_its_panel(admin_client, college_admin):
    match = started(college_admin)
    opened(college_admin, match)

    response = post_ball(admin_client, match, "WICKET", out_end="STRIKER")

    assert "starter yet to bat" in panel_of(response.content.decode(), "ck-wicket")
    assert not PlayerEvent.objects.exists()


def test_every_ball_form_saves_only_on_its_button(admin_client, college_admin):
    # BR-30: one submit per form, nothing picked in advance.
    match = started(college_admin)
    opened(college_admin, match)

    html = page(admin_client, match).content.decode()

    for panel_id in ("ck-runs", "ck-extras", "ck-wicket", "ck-swap", "ck-end"):
        panel = panel_of(html, panel_id)
        assert panel.count("<button") == 1, panel_id
        assert " checked" not in panel, panel_id


def test_an_unknown_ball_is_a_404(admin_client, college_admin):
    match = started(college_admin)

    assert admin_client.post(url(match, "cricket_ball"), {"code": "SIX"}).status_code == 404


# ── End over, Undo ────────────────────────────────────


def test_end_over_needs_the_next_bowler(admin_client, college_admin):
    match = started(college_admin)
    _, bowl = opened(college_admin, match)

    refused = admin_client.post(url(match, "cricket_end_over"), follow=True)
    done = admin_client.post(
        url(match, "cricket_end_over"), {"next_bowler": bowl[1].pk}, follow=True
    )

    assert "Pick a MECH starter." in panel_of(refused.content.decode(), "ck-end")
    assert "Over 1 ended." in done.content.decode()
    assert f"Bowling: {bowl[1].player.full_name}" in done.content.decode()


def test_undo_from_the_screen(admin_client, college_admin):
    match = started(college_admin)
    opened(college_admin, match)
    cricket.record_ball(actor=college_admin, match=match, code="BAT", value=4)

    html = page(admin_client, match).content.decode()
    response = admin_client.post(url(match, "cricket_undo"), follow=True)

    assert "↶ Undo: Over 1 · Runs 4" in html
    assert html.count("↶ Undo") == 1  # browser check: the general Undo showed too
    assert html.index('id="ck-runs"') < html.index('aria-label="Squads"')  # controls first
    assert "Removed: Over 1 · Runs 4" in response.content.decode()
    assert not PlayerEvent.objects.exists()


# ── The end: a tie goes to the super over ─────────────


def play_innings(admin, match, bowlers, runs):
    """`runs` off the first ball, then End over until the innings is over."""
    cricket.record_ball(actor=admin, match=match, code="BAT", value=runs)
    n = 0
    while not cricket.current(Match.objects.get(pk=match.pk)).is_over:
        n += 1
        cricket.end_over(actor=admin, match=match, next_bowler=bowlers[n % len(bowlers)])


def test_a_tie_after_both_innings_asks_who_won_the_super_over(admin_client, college_admin):
    match = started(college_admin, gender="M")  # a men's final: a tie needs a winner
    _, bowl = opened(college_admin, match)
    play_innings(college_admin, match, bowl, runs=3)
    bat2, bowl2 = starters(match.away_team), starters(match.home_team)
    html = page(admin_client, match).content.decode()
    assert "Innings 2:" in html and "target 4" in html

    cricket.open_innings(
        actor=college_admin, match=match, striker=bat2[0], non_striker=bat2[1], bowler=bowl2[0]
    )
    play_innings(college_admin, match, bowl2, runs=3)  # level at 3

    html = page(admin_client, match).content.decode()
    assert "The second innings is over (overs)" in html
    assert "who won the super over?" in html
    admin_client.post(url(match, "match_finish"), {"winner": match.away_team_id})
    match.refresh_from_db()
    assert (match.status, match.winner, match.decided_by) == (
        Match.Status.COMPLETED,
        match.away_team,
        Match.DecidedBy.SUPER_OVER,
    )
    finished = page(admin_client, match).content.decode()
    assert "Scorecard:" in finished and "↶ Undo" not in finished


# ── Public page ───────────────────────────────────────


def test_the_public_page_shows_the_innings_target_and_scorecard(client, college_admin):
    match = started(college_admin)
    bat, bowl = opened(college_admin, match)
    cricket.record_ball(actor=college_admin, match=match, code="BAT", value=4)

    html = client.get(f"/matches/{match.pk}/").content.decode()

    assert '<span class="num font-semibold">4/0</span>' in html
    assert "(0.1 ov)" in html  # P5-29: overs and balls, cricket style (was "0 ov · over 1")
    assert "Scorecard" in html and bat[0].player.full_name in html
    assert bowl[0].player.full_name in html
    assert bat[0].player.roll_number not in html  # never roll numbers in public


# ── Permissions, older matches ────────────────────────


def test_sport_admin_outside_the_event_gets_403(client, college_admin, sport_admin):
    match = started(college_admin)
    EventAssignment.objects.create(user=sport_admin, event=event("football"))
    client.force_login(sport_admin)

    codes = [
        client.post(url(match, name)).status_code
        for name in (
            "cricket_toss",
            "cricket_innings",
            "cricket_end_over",
            "cricket_undo",
        )
    ] + [client.post(url(match, "cricket_ball"), {"code": "BAT"}).status_code]

    assert codes == [403] * 5


def test_a_cricket_match_from_before_p5_21_keeps_the_general_panels(admin_client, college_admin):
    match = started(college_admin)
    Match.objects.filter(pk=match.pk).update(overs_per_innings=None)  # live at deploy

    response = page(admin_client, match)

    assert response.context["cricket"] is None
    assert response.context["event_columns"]  # the general panels, as before


def test_finish_only_after_the_second_innings(admin_client, college_admin):
    match = started(college_admin)
    opened(college_admin, match)

    response = admin_client.post(url(match, "match_finish"), follow=True)

    assert "once the second innings is over" in response.content.decode()


# ── Review fixes: a double tap ────────────────────────


def test_a_double_tap_on_end_over_ends_one_over(admin_client, college_admin):
    match = started(college_admin)
    _, bowl = opened(college_admin, match)
    data = {"over": 1, "next_bowler": bowl[1].pk}

    admin_client.post(url(match, "cricket_end_over"), data)
    again = admin_client.post(url(match, "cricket_end_over"), data, follow=True)

    st = cricket.current(Match.objects.get(pk=match.pk))
    assert (st.overs_done, st.current_over.number) == (1, 2)  # over 2 not skipped
    assert "Over 1 has already ended." in again.content.decode()


def test_a_double_tap_on_undo_removes_one_thing(admin_client, college_admin):
    match = started(college_admin)
    opened(college_admin, match)
    cricket.record_ball(actor=college_admin, match=match, code="BAT", value=4)
    cricket.record_ball(actor=college_admin, match=match, code="BAT", value=2)
    token = cricket.undo_token(match)

    admin_client.post(url(match, "cricket_undo"), {"undo": token})
    again = admin_client.post(url(match, "cricket_undo"), {"undo": token}, follow=True)

    assert list(PlayerEvent.objects.values_list("value", flat=True)) == [4]
    assert "Already undone" in again.content.decode()


def test_the_public_page_says_who_won_the_toss(client, college_admin):
    # The developer's request after the 2026-12-08 demo.
    match = pick_squads(college_admin, scheduled(college_admin))  # COMP won, chose to bat
    before = client.get(f"/matches/{match.pk}/").content.decode()
    cricket.record_toss(actor=college_admin, match=match, winner=match.away_team, choice="BOWL")

    after = client.get(f"/matches/{match.pk}/").content.decode()

    assert "COMP won the toss and chose to bat." in before  # shown before the first ball
    assert "MECH won the toss and chose to bowl." in after


def test_the_fixtures_list_shows_wickets(admin_client, college_admin):
    """Demo nit: lists read "14–0" for a side on 14/1."""
    from apps.web.tests.test_live import live_match

    match = live_match(college_admin, "cricket")
    Match.objects.filter(pk=match.pk).update(
        home_score=14, home_wickets=1, away_score=0, away_wickets=0
    )

    html = admin_client.get(url(match.event, "event_fixtures")).content.decode()

    assert "14/1–0/0" in html
