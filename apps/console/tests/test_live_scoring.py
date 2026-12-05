"""
P5-11b, P5-18: the live scoring screens (FR-32, FR-33, FR-41 in the console).
The event rules are tested in apps/competition/tests/test_player_events.py;
these check the panels and the flows wire them up. P5-18 replaced the separate
player-picker page with panels that open in place and save only on Update score
(BR-30), so the picker-page tests became panel tests.
"""

import re

import pytest
from django.urls import reverse

from apps.accounts.models import EventAssignment
from apps.competition import events, results, services
from apps.competition.models import Match, PlayerEvent
from apps.competition.tests.helpers import pick_squads
from apps.meet import services as meet
from apps.meet.models import StatType
from apps.meet.tests.factories import PlayerFactory, department, event

pytestmark = pytest.mark.django_db
Status = Match.Status


@pytest.fixture
def admin_client(client, college_admin):
    client.force_login(college_admin)
    return client


def live(admin, sport, start=True, stage=Match.Stage.FINAL):
    """COMP (home) v MECH (away), one rostered player each: 'COMP Ace' and 'MECH Ace'."""
    ev = event(sport)
    home, away = (
        meet.create_team(actor=admin, event=ev, department=department(c)) for c in ("COMP", "MECH")
    )
    for team in (home, away):
        player = PlayerFactory(full_name=f"{team.label} Ace", department=team.department)
        meet.add_player(actor=admin, team=team, player=player, jersey_number=7)
    match = services.create_match(
        actor=admin, event=ev, stage=stage, home_team=home, away_team=away
    )
    return results.start_match(actor=admin, match=pick_squads(admin, match)) if start else match


def stat(sport, code):
    return StatType.objects.get(sport__code=sport, code=code)


def score_page(client, match):
    return client.get(reverse("console:match_score", args=[match.pk]))


def panel(columns, code, team):
    """The panel of one event type recorded for `team`, wherever it sits."""
    return next(
        p
        for column in columns
        for p in column["scoring"] + column["more"]
        if p["stat_type"].code == code and p["team"] == team
    )


def panel_id(stat_type, team):
    return f"ev-{stat_type.pk}-{team.pk}"


def writing_forms(html):
    """Every form on the page that changes a score or records an event."""
    return re.findall(r'<form[^>]*action="[^"]*/(?:events|adjust)/"[^>]*>.*?</form>', html, re.S)


def post_event(client, match, stat_type, team, **data):
    payload = {"stat_type": stat_type.pk, "team": team.pk} | data
    return client.post(reverse("console:event_record", args=[match.pk]), payload, follow=True)


# ── The match screen ───────────────────────────────────


def test_football_screen_puts_each_button_under_the_score_it_changes(admin_client, college_admin):
    match = live(college_admin, "football")

    columns = score_page(admin_client, match).context["event_columns"]

    home, away = columns
    assert [(b["label"], b["team"].label) for b in home["scoring"]] == [
        ("Goal", "COMP"),
        ("Penalty goal", "COMP"),  # PRD v1.10
        ("Own goal · by MECH", "MECH"),  # under COMP (it gains), recorded for MECH
    ]
    assert [b["label"] for b in home["more"]] == ["Assist", "Save", "Tackle"]
    # Review fix: screen readers name the team whose score the button changes.
    html = score_page(admin_client, match).content.decode()
    assert 'Own goal · by MECH<span class="sr-only"> for COMP</span>' in html
    assert away["scoring"][2]["team"].label == "COMP"  # MECH's own-goal button


def test_cricket_wicket_sits_under_the_batting_side(admin_client, college_admin):
    match = live(college_admin, "cricket")

    home, _ = score_page(admin_client, match).context["event_columns"]

    wicket = next(b for b in home["scoring"] if b["stat_type"].code == "WICKET")
    team_runs = next(b for b in home["scoring"] if b["stat_type"].code == "TEAM_RUNS")
    assert (wicket["label"], wicket["team"].label) == ("Wicket · by MECH", "MECH")
    assert team_runs["values"] == [1, 2, 3]  # picked in the panel, saved on Update score
    assert team_runs["roster"] is None  # a team event: no player to pick


def test_manual_sports_change_the_score_through_a_panel(admin_client, college_admin):
    match = live(
        college_admin, "chess"
    )  # P5-19: set sports have their own controls; chess keeps the panel

    response = score_page(admin_client, match)

    assert response.context["event_columns"] is None
    assert reverse("console:match_adjust", args=[match.pk]) in response.content.decode()


# ── The panels (P5-18) ─────────────────────────────────


def test_a_panel_lists_the_roster_the_event_is_recorded_for(admin_client, college_admin):
    match = live(college_admin, "football")

    columns = score_page(admin_client, match).context["event_columns"]

    goal = panel(columns, "GOAL", match.home_team)
    own_goal = panel(columns, "OWN_GOAL", match.away_team)  # under COMP, recorded for MECH
    # P5-20: the panel lists that team's squad, the original player first.
    assert goal["roster"][0].player.full_name == "COMP Ace"
    assert {e.team_id for e in goal["roster"]} == {match.home_team_id}
    assert own_goal["roster"][0].player.full_name == "MECH Ace"
    assert {e.team_id for e in own_goal["roster"]} == {match.away_team_id}
    assert goal["optional"]


def test_nothing_is_saved_without_update_score(admin_client, college_admin):
    # BR-30: every form that writes has exactly one submit button, Update score,
    # and no player is picked in advance, so opening a panel or tapping a player
    # changes nothing on its own.
    for sport in ("football", "kabaddi", "cricket", "chess"):
        html = score_page(admin_client, live(college_admin, sport)).content.decode()
        forms = writing_forms(html)

        assert forms, sport
        for form in forms:
            assert form.count("<button") == 1, sport
            assert "Update score" in form, sport
            assert not re.search(r'name="player"[^>]*checked', form), sport


def test_a_record_without_a_player_reopens_its_panel(admin_client, college_admin):
    match = live(college_admin, "football")
    goal = stat("football", "GOAL")

    response = post_event(admin_client, match, goal, match.home_team)  # Update, no player

    assert "Pick the player first (or Not sure)." in response.content.decode()
    assert f'id="{panel_id(goal, match.home_team)}"' in response.content.decode()
    assert response.context["open_panel"] == panel_id(goal, match.home_team)
    html = response.content.decode()
    opened = html[html.index(f'id="{panel_id(goal, match.home_team)}"') :]
    assert "Pick the player first" in opened[: opened.index("</details>")]  # reason in view
    assert html.count("Pick the player first") == 1  # not repeated at the top
    assert not PlayerEvent.objects.exists()


def test_a_request_for_a_team_or_type_not_in_this_match_is_a_404(admin_client, college_admin):
    match = live(college_admin, "football")
    it = meet.create_team(actor=college_admin, event=match.event, department=department("IT"))
    url = reverse("console:event_record", args=[match.pk])

    responses = [
        admin_client.post(url, {"stat_type": stat("football", "GOAL").pk, "team": it.pk}),
        admin_client.post(
            url, {"stat_type": stat("cricket", "SIX").pk, "team": match.home_team_id}
        ),
        admin_client.post(url, {"stat_type": 1, "team": "abc"}),
        admin_client.post(url, {"stat_type": "x", "team": match.home_team_id}),
    ]

    assert [r.status_code for r in responses] == [404, 404, 404, 404]


def test_the_undo_button_sits_in_the_scoreboard(admin_client, college_admin):
    match = live(college_admin, "football")
    events.record_event(
        actor=college_admin, match=match, stat_type=stat("football", "GOAL"), team=match.home_team
    )

    html = score_page(admin_client, match).content.decode()

    scoreboard = html[html.index('id="score"') : html.index("</section>", html.index('id="score"'))]
    assert "↶ Undo: Goal · not recorded (COMP)" in scoreboard
    assert html.count("↶ Undo") == 1


def test_a_manual_score_changes_only_on_update(admin_client, college_admin):
    match = live(
        college_admin, "chess"
    )  # P5-19: set sports have their own controls; chess keeps the panel
    url = reverse("console:match_adjust", args=[match.pk])

    admin_client.post(url, {"field": "score", "change": "home:1"})
    admin_client.post(url, {"field": "score", "change": "away:1"})
    admin_client.post(url, {"field": "score", "change": "away:-1"})
    refused = admin_client.post(url, {"field": "score"}, follow=True)  # Update, nothing picked

    match.refresh_from_db()
    assert (match.home_score, match.away_score) == (1, 0)
    assert refused.context["open_panel"] == "score-score"  # back with the panel open
    assert "Pick a change first." in refused.content.decode()
    assert 'value="home:1"' in refused.content.decode()


def test_the_shoot_out_score_is_a_panel_too(admin_client, college_admin):
    match = live(college_admin, "football")  # a final at 0-0: needs penalties

    html = score_page(admin_client, match).content.decode()
    admin_client.post(
        reverse("console:match_adjust", args=[match.pk]), {"field": "tiebreak", "change": "home:1"}
    )

    assert "Change the penalty shoot-out score" in html
    match.refresh_from_db()
    assert (match.home_tiebreak, match.away_tiebreak) == (1, 0)


# ── Recording and undoing ──────────────────────────────


def test_record_a_goal_then_undo_it(admin_client, college_admin):
    match = live(college_admin, "football")
    scorer = match.home_team.roster.order_by("pk").first().player

    response = post_event(
        admin_client,
        match,
        stat("football", "GOAL"),
        match.home_team,
        player=scorer.pk,
        minute="23",
    )

    html = response.content.decode()
    assert "Recorded: 23&#x27; · Goal · COMP Ace (COMP)." in html
    assert "Undo: 23&#x27; · Goal · COMP Ace (COMP)" in html
    match.refresh_from_db()
    assert match.home_score == 1

    goal = PlayerEvent.objects.get()
    response = admin_client.post(reverse("console:event_undo", args=[goal.pk]), follow=True)

    assert "Removed: 23&#x27; · Goal · COMP Ace (COMP)." in response.content.decode()
    match.refresh_from_db()
    assert (match.home_score, PlayerEvent.objects.count()) == (0, 0)


def test_team_runs_and_extras_are_one_tap(admin_client, college_admin):
    match = live(college_admin, "cricket")

    post_event(admin_client, match, stat("cricket", "TEAM_RUNS"), match.home_team, value="2")
    post_event(admin_client, match, stat("cricket", "EXTRA"), match.away_team, value="1")

    match.refresh_from_db()
    assert (match.home_score, match.away_score) == (2, 1)


def test_kabaddi_multiplier_and_a_batters_runs(admin_client, college_admin):
    kabaddi = live(college_admin, "kabaddi")
    raider = kabaddi.away_team.roster.order_by("pk").first().player
    post_event(
        admin_client,
        kabaddi,
        stat("kabaddi", "RAID_POINT"),
        kabaddi.away_team,
        player=raider.pk,
        value="3",
    )
    kabaddi.refresh_from_db()
    assert kabaddi.away_score == 3

    cricket = live(college_admin, "cricket")
    batter = cricket.home_team.roster.order_by("pk").first().player
    response = post_event(
        admin_client,
        cricket,
        stat("cricket", "RUNS"),
        cricket.home_team,
        player=batter.pk,
        value="",
    )
    assert "Enter a number." in response.content.decode()  # back, with the panel open
    post_event(
        admin_client,
        cricket,
        stat("cricket", "RUNS"),
        cricket.home_team,
        player=batter.pk,
        value="38",
    )
    assert PlayerEvent.objects.get(is_runs=True).value == 38


def test_a_refused_event_reopens_its_panel_with_the_reason(admin_client, college_admin):
    match = live(college_admin, "football")
    stranger = PlayerFactory(department=department("COMP"))  # not on the roster

    response = post_event(
        admin_client, match, stat("football", "GOAL"), match.home_team, player=stranger.pk
    )

    goal_panel = panel_id(stat("football", "GOAL"), match.home_team)
    assert response.redirect_chain[-1][0].endswith(f"?open={goal_panel}#{goal_panel}")
    assert "is not in COMP&#x27;s squad for this match" in response.content.decode()
    assert not PlayerEvent.objects.exists()


# ── Corrections on a finished match ────────────────────


def test_finished_match_shows_events_folded_for_correction(admin_client, college_admin):
    match = live(college_admin, "football")
    events.record_event(
        actor=college_admin, match=match, stat_type=stat("football", "GOAL"), team=match.home_team
    )
    results.finish_match(actor=college_admin, match=match)

    html = score_page(admin_client, match).content.decode()

    assert "Correct player events" in html
    assert "Undo: Goal · not recorded (COMP)" in html


def test_a_correction_that_levels_a_final_says_it_is_live_again(admin_client, college_admin):
    match = live(college_admin, "football")
    goal = events.record_event(
        actor=college_admin, match=match, stat_type=stat("football", "GOAL"), team=match.home_team
    )
    results.finish_match(actor=college_admin, match=match)

    response = admin_client.post(reverse("console:event_undo", args=[goal.pk]), follow=True)

    assert "the match is live again" in response.content.decode()
    match.refresh_from_db()
    assert match.status == Status.LIVE


# ── Permissions ────────────────────────────────────────


def test_sport_admin_outside_the_event_gets_403(client, sport_admin, college_admin):
    match = live(college_admin, "football")
    goal = events.record_event(
        actor=college_admin, match=match, stat_type=stat("football", "GOAL"), team=match.home_team
    )
    EventAssignment.objects.create(user=sport_admin, event=event("cricket"))
    client.force_login(sport_admin)

    responses = [
        client.get(reverse("console:match_score", args=[match.pk])),
        client.post(
            reverse("console:event_record", args=[match.pk]),
            {"stat_type": stat("football", "GOAL").pk, "team": match.home_team_id},
        ),
        client.post(reverse("console:event_undo", args=[goal.pk])),
    ]

    assert [r.status_code for r in responses] == [403, 403, 403]
    assert PlayerEvent.objects.count() == 1


def test_an_event_before_the_start_is_refused_with_a_message(admin_client, college_admin):
    match = live(college_admin, "football", start=False)

    page = score_page(admin_client, match)
    response = post_event(
        admin_client, match, stat("football", "GOAL"), match.home_team, player="none"
    )

    assert page.context["event_columns"] and not writing_forms(page.content.decode())
    assert "start it before recording events" in response.content.decode()  # at the top
    assert response.context["open_panel"] == ""  # no such panel before the start
    assert not PlayerEvent.objects.exists()


# ── Review fixes: double taps, walkovers, team-run pickers, warning colour ──


def test_a_double_tap_records_the_goal_once(admin_client, college_admin):
    match = live(college_admin, "football")
    form = {"player": "none", "request_key": "6f1c1f36-0000-4000-8000-000000000001"}

    post_event(admin_client, match, stat("football", "GOAL"), match.home_team, **form)
    response = post_event(admin_client, match, stat("football", "GOAL"), match.home_team, **form)

    assert "Already recorded: Goal · not recorded (COMP)." in response.content.decode()
    match.refresh_from_db()
    assert (PlayerEvent.objects.count(), match.home_score) == (1, 1)


def test_each_rendered_form_has_its_own_key(admin_client, college_admin):
    match = live(college_admin, "cricket")
    panels = [
        p
        for column in score_page(admin_client, match).context["event_columns"]
        for p in column["scoring"] + column["more"]
    ]

    assert len({p["request_key"] for p in panels}) == len(panels) == 12  # 6 types, 2 sides


def test_a_double_tap_on_undo_says_already_removed(admin_client, college_admin):
    match = live(college_admin, "football")
    goal = events.record_event(
        actor=college_admin, match=match, stat_type=stat("football", "GOAL"), team=match.home_team
    )
    url = reverse("console:event_undo", args=[goal.pk])

    admin_client.post(url, {"match": match.pk})
    response = admin_client.post(url, {"match": match.pk}, follow=True)

    assert response.redirect_chain[-1][0] == reverse("console:match_score", args=[match.pk])
    assert "Already removed." in response.content.decode()
    assert admin_client.post(url).status_code == 404  # no match to go back to


def test_a_walkover_and_a_player_on_team_runs_are_refused(admin_client, college_admin):
    walkover = live(college_admin, "football")
    results.record_walkover(
        actor=college_admin, match=walkover, winner=walkover.home_team, result_type="WALKOVER"
    )
    cricket = live(college_admin, "cricket")
    batter = cricket.home_team.roster.order_by("pk").first().player

    response = post_event(
        admin_client, walkover, stat("football", "GOAL"), walkover.home_team, player="none"
    )
    team_runs = post_event(
        admin_client, cricket, stat("cricket", "TEAM_RUNS"), cricket.home_team, player=batter.pk
    )

    assert "was a walkover, so it has no score" in response.content.decode()
    assert "Team runs is a team event: no player." in team_runs.content.decode()
    assert not PlayerEvent.objects.exists()


def test_live_again_is_shown_as_a_warning(admin_client, college_admin):
    match = live(college_admin, "football")
    goal = events.record_event(
        actor=college_admin, match=match, stat_type=stat("football", "GOAL"), team=match.home_team
    )
    results.finish_match(actor=college_admin, match=match)

    response = admin_client.post(
        reverse("console:event_undo", args=[goal.pk]), {"match": match.pk}, follow=True
    )

    html = response.content.decode()
    warning = html[
        html.index("the match is live again") - 300 : html.index("the match is live again")
    ]
    assert "bg-warning-cont" in warning


def test_a_penalty_goal_counts_and_shows_in_the_timeline(admin_client, college_admin):
    match = live(college_admin, "football")
    scorer = match.home_team.roster.order_by("pk").first().player

    response = post_event(
        admin_client,
        match,
        stat("football", "PENALTY_GOAL"),
        match.home_team,
        player=scorer.pk,
        minute="67",
    )

    assert "Recorded: 67&#x27; · Penalty goal · COMP Ace (COMP)." in response.content.decode()
    match.refresh_from_db()
    assert match.home_score == 1
    assert (match.home_tiebreak, match.away_tiebreak) == (None, None)  # not a shoot-out kick


def test_penalty_goal_and_shoot_out_are_told_apart(admin_client, college_admin):
    # Review fix: on a level knockout, shoot-out kicks must not be recorded as goals.
    match = live(college_admin, "football")

    screen = score_page(admin_client, match).content.decode()
    forms = writing_forms(screen)
    penalty_goal, goal = (
        f'name="stat_type" value="{stat("football", code).pk}"' for code in ("PENALTY_GOAL", "GOAL")
    )

    assert all("Shoot-out kicks go in the" in f for f in forms if penalty_goal in f)
    assert not any("Shoot-out kicks go in the" in f for f in forms if goal in f)
    assert "Shoot-out kicks are not goals" in screen
