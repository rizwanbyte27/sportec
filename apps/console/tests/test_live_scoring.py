"""
P5-11b: the live scoring screens (FR-32, FR-33, FR-41 in the console).
The event rules are tested in apps/competition/tests/test_player_events.py;
these check the buttons, the picker and the flows wire them up.
"""

import pytest
from django.urls import reverse

from apps.accounts.models import EventAssignment
from apps.competition import events, results, services
from apps.competition.models import Match, PlayerEvent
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
    return results.start_match(actor=admin, match=match) if start else match


def stat(sport, code):
    return StatType.objects.get(sport__code=sport, code=code)


def score_page(client, match):
    return client.get(reverse("console:match_score", args=[match.pk]))


def picker_url(match, team, stat_type):
    return f"{reverse('console:event_new', args=[match.pk])}?team={team.pk}&type={stat_type.pk}"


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
    assert away["scoring"][2]["team"].label == "COMP"  # MECH's own-goal button


def test_cricket_wicket_sits_under_the_batting_side(admin_client, college_admin):
    match = live(college_admin, "cricket")

    home, _ = score_page(admin_client, match).context["event_columns"]

    wicket = next(b for b in home["scoring"] if b["stat_type"].code == "WICKET")
    team_runs = next(b for b in home["scoring"] if b["stat_type"].code == "TEAM_RUNS")
    assert (wicket["label"], wicket["team"].label) == ("Wicket · by MECH", "MECH")
    assert [value for value, _ in team_runs["values"]] == [1, 2, 3]  # one tap each, no picker


def test_manual_sports_keep_their_plus_minus_buttons(admin_client, college_admin):
    match = live(college_admin, "volleyball")

    response = score_page(admin_client, match)

    assert response.context["event_columns"] is None
    assert reverse("console:match_adjust", args=[match.pk]) in response.content.decode()


# ── The player picker ──────────────────────────────────


def test_picker_shows_the_roster_the_event_is_recorded_for(admin_client, college_admin):
    match = live(college_admin, "football")

    goal = admin_client.get(picker_url(match, match.home_team, stat("football", "GOAL")))
    own_goal = admin_client.get(picker_url(match, match.away_team, stat("football", "OWN_GOAL")))

    assert "Goal for COMP: who?" in goal.content.decode()
    assert [e.player.full_name for e in goal.context["roster"]] == ["COMP Ace"]
    assert "Own goal for COMP: which MECH player?" in own_goal.content.decode()
    assert [e.player.full_name for e in own_goal.context["roster"]] == ["MECH Ace"]
    assert goal.context["optional"] and "Not recorded" in goal.content.decode()


def test_picker_rejects_a_team_or_type_not_in_this_match(admin_client, college_admin):
    match = live(college_admin, "football")
    it = meet.create_team(actor=college_admin, event=match.event, department=department("IT"))
    url = reverse("console:event_new", args=[match.pk])

    responses = [
        admin_client.get(picker_url(match, it, stat("football", "GOAL"))),
        admin_client.get(picker_url(match, match.home_team, stat("cricket", "SIX"))),
        admin_client.get(f"{url}?team=abc&type=1"),
        admin_client.get(f"{url}?team={match.home_team_id}&type=x"),
    ]

    assert [r.status_code for r in responses] == [404, 404, 404, 404]


# ── Recording and undoing ──────────────────────────────


def test_record_a_goal_then_undo_it(admin_client, college_admin):
    match = live(college_admin, "football")
    scorer = match.home_team.roster.get().player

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
    raider = kabaddi.away_team.roster.get().player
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
    batter = cricket.home_team.roster.get().player
    response = post_event(
        admin_client,
        cricket,
        stat("cricket", "RUNS"),
        cricket.home_team,
        player=batter.pk,
        value="",
    )
    assert "Enter a number." in response.content.decode()  # back on the picker
    post_event(
        admin_client,
        cricket,
        stat("cricket", "RUNS"),
        cricket.home_team,
        player=batter.pk,
        value="38",
    )
    assert PlayerEvent.objects.get(is_runs=True).value == 38


def test_a_refused_event_goes_back_to_the_picker_with_the_reason(admin_client, college_admin):
    match = live(college_admin, "football")
    stranger = PlayerFactory(department=department("COMP"))  # not on the roster

    response = post_event(
        admin_client, match, stat("football", "GOAL"), match.home_team, player=stranger.pk
    )

    assert response.redirect_chain[-1][0] == picker_url(
        match, match.home_team, stat("football", "GOAL")
    )
    assert "is not on COMP&#x27;s roster" in response.content.decode()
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
        client.get(picker_url(match, match.home_team, stat("football", "GOAL"))),
        client.post(
            reverse("console:event_record", args=[match.pk]),
            {"stat_type": stat("football", "GOAL").pk, "team": match.home_team_id},
        ),
        client.post(reverse("console:event_undo", args=[goal.pk])),
    ]

    assert [r.status_code for r in responses] == [403, 403, 403]
    assert PlayerEvent.objects.count() == 1


def test_picker_before_the_start_goes_back_with_a_message(admin_client, college_admin):
    match = live(college_admin, "football", start=False)

    response = admin_client.get(
        picker_url(match, match.home_team, stat("football", "GOAL")), follow=True
    )

    assert "Start the match before recording events." in response.content.decode()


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
    goal_picker = admin_client.get(picker_url(match, match.home_team, stat("cricket", "SIX")))
    keys = {
        key
        for column in score_page(admin_client, match).context["event_columns"]
        for button in column["scoring"]
        for _, key in button["values"] or []
    }

    assert len(keys) == 8  # team runs +1 +2 +3 and an extra, for both sides
    assert goal_picker.context["request_key"] not in keys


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


def test_picker_refuses_a_walkover_and_team_events(admin_client, college_admin):
    walkover = live(college_admin, "football")
    results.record_walkover(
        actor=college_admin, match=walkover, winner=walkover.home_team, result_type="WALKOVER"
    )
    cricket = live(college_admin, "cricket")

    response = admin_client.get(
        picker_url(walkover, walkover.home_team, stat("football", "GOAL")), follow=True
    )
    team_runs = admin_client.get(
        picker_url(cricket, cricket.home_team, stat("cricket", "TEAM_RUNS"))
    )

    assert "This match was a walkover: no events." in response.content.decode()
    assert team_runs.status_code == 404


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
    scorer = match.home_team.roster.get().player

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

    picker = admin_client.get(picker_url(match, match.home_team, stat("football", "PENALTY_GOAL")))
    goal_picker = admin_client.get(picker_url(match, match.home_team, stat("football", "GOAL")))
    screen = score_page(admin_client, match).content.decode()

    assert "Shoot-out kicks go in the" in picker.content.decode()
    assert "Shoot-out kicks go in the" not in goal_picker.content.decode()
    assert "Shoot-out kicks are not goals" in screen
