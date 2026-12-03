"""
P5-09: group and league tables in the console, and recording a table decider.
The table maths is tested in apps/competition/tests; these check the screens.
"""

import pytest
from django.urls import reverse

from apps.competition import services as competition
from apps.competition.models import Match, TableDecider
from apps.meet import services as meet
from apps.meet.tests.factories import department, event

pytestmark = pytest.mark.django_db
Stage, Status = Match.Stage, Match.Status


def entries(admin, ev, *codes):
    return [meet.create_team(actor=admin, event=ev, department=department(c)) for c in codes]


def play(admin, home, away, score, stage=Stage.GROUP, group=None):
    match = competition.create_match(
        actor=admin, event=home.event, stage=stage, group=group, home_team=home, away_team=away
    )
    winner = None if score[0] == score[1] else (home if score[0] > score[1] else away)
    Match.objects.filter(pk=match.pk).update(
        status=Status.COMPLETED, home_score=score[0], away_score=score[1], winner=winner
    )


@pytest.fixture
def admin_client(client, college_admin):
    client.force_login(college_admin)
    return client


@pytest.fixture
def football():
    return event("football")


@pytest.fixture
def level_group(college_admin, football):
    """Group A: COMP 1st; MECH and CIVIL level for the second place."""
    comp, mech, civil = entries(college_admin, football, "COMP", "MECH", "CIVIL")
    group = competition.create_group(actor=college_admin, event=football, name="A")
    competition.set_group_entries(actor=college_admin, group=group, teams=[comp, mech, civil])
    play(college_admin, comp, mech, (1, 0), group=group)
    play(college_admin, comp, civil, (1, 0), group=group)
    play(college_admin, mech, civil, (0, 0), group=group)
    return group, comp, mech, civil


def decide(client, football, group, ranks):
    data = {"group": group.pk} | {f"rank_{team.pk}": place for team, place in ranks}
    return client.post(reverse("console:table_decider", args=[football.pk]), data, follow=True)


def test_group_card_shows_the_table_and_asks_for_the_decider(admin_client, football, level_group):
    response = admin_client.get(reverse("console:event_groups", args=[football.pk]))

    html = response.content.decode()
    assert "Record the decider" in html
    assert "Level on points and score difference" in html
    standings = response.context["cards"][0]["standings"]
    assert [(r.team.label, r.rank) for r in standings["table"].rows] == [
        ("COMP", 1),
        ("CIVIL", 2),
        ("MECH", 2),
    ]
    assert standings["through"] == set()  # nobody is through until the decider


def test_recording_the_decider_settles_the_table(admin_client, football, level_group):
    group, comp, mech, civil = level_group

    response = decide(admin_client, football, group, [(mech, 1), (civil, 2)])

    assert response.redirect_chain[-1][0] == reverse("console:event_groups", args=[football.pk])
    assert "Decider recorded: 1. MECH, 2. CIVIL." in response.content.decode()
    standings = response.context["cards"][0]["standings"]
    assert standings["through"] == {comp.pk, mech.pk}
    assert "Change the decider" in response.content.decode()  # folded, for a mistake


def test_every_place_must_be_picked(admin_client, football, level_group):
    group, comp, mech, civil = level_group

    response = decide(admin_client, football, group, [(mech, 1), (civil, "")])

    assert "Pick a place for each entry." in response.content.decode()
    assert not TableDecider.objects.exists()


def test_two_entries_in_the_same_place_are_refused(admin_client, football, level_group):
    group, comp, mech, civil = level_group

    response = decide(admin_client, football, group, [(mech, 1), (civil, 1)])

    assert "Give each entry a different place." in response.content.decode()
    assert not TableDecider.objects.exists()


def test_decider_for_a_group_of_another_event_is_404(admin_client, level_group):
    group, *_ = level_group
    kabaddi = event("kabaddi")

    response = admin_client.post(
        reverse("console:table_decider", args=[kabaddi.pk]), {"group": group.pk}
    )
    bad_id = admin_client.post(
        reverse("console:table_decider", args=[group.event.pk]), {"group": "x"}
    )

    assert (response.status_code, bad_id.status_code) == (404, 404)


def test_sport_admin_gets_403_recording_another_events_decider(
    client, sport_admin, football, level_group
):
    group, comp, mech, civil = level_group
    client.force_login(sport_admin)

    response = client.post(
        reverse("console:table_decider", args=[football.pk]),
        {"group": group.pk, f"rank_{mech.pk}": 1, f"rank_{civil.pk}": 2},
    )

    assert response.status_code == 403
    assert not TableDecider.objects.exists()


def test_league_table_on_the_fixtures_tab(admin_client, college_admin):
    league = event("cricket", gender="F")
    comp, mech = entries(college_admin, league, "COMP", "MECH")
    play(college_admin, comp, mech, (60, 50), stage=Stage.LEAGUE)

    response = admin_client.get(reverse("console:event_fixtures", args=[league.pk]))

    html = response.content.decode()
    assert "League table" in html
    assert "winner" in html and "runner-up" in html
    assert response.context["league"]["through"] == {comp.pk, mech.pk}


def test_knockout_fixtures_tab_has_no_table(admin_client, football):
    response = admin_client.get(reverse("console:event_fixtures", args=[football.pk]))

    assert response.context["league"] is None
    assert "League table" not in response.content.decode()
