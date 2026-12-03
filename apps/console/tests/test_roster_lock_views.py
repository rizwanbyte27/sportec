"""P5-10: the roster editor once its event is completed (BR-16)."""

import pytest
from django.urls import reverse

from apps.accounts.models import EventAssignment
from apps.competition import services as competition
from apps.competition.models import Match
from apps.meet import services as meet
from apps.meet.models import RosterOverride
from apps.meet.tests.factories import PlayerFactory, department, event

pytestmark = pytest.mark.django_db


@pytest.fixture
def football():
    return event("football")


@pytest.fixture
def comp(college_admin, football):
    """COMP, with Rahul on the roster, won the completed final against MECH."""
    comp, mech = (
        meet.create_team(actor=college_admin, event=football, department=department(code))
        for code in ("COMP", "MECH")
    )
    meet.add_player(
        actor=college_admin,
        team=comp,
        player=PlayerFactory(full_name="Rahul", department=department("COMP")),
    )
    final = competition.create_match(
        actor=college_admin, event=football, stage="FINAL", home_team=comp, away_team=mech
    )
    Match.objects.filter(pk=final.pk).update(status="COMPLETED", home_score=1, winner=comp)
    return comp


@pytest.fixture
def late():
    return PlayerFactory(full_name="Late Player", department=department("COMP"))


def roster_url(team):
    return reverse("console:roster", args=[team.pk])


def test_sport_admin_sees_a_locked_roster_without_controls(client, sport_admin, football, comp):
    EventAssignment.objects.create(user=sport_admin, event=football)
    client.force_login(sport_admin)

    html = client.get(roster_url(comp)).content.decode()

    assert "rosters are locked" in html
    assert "Add player" not in html
    assert reverse("console:roster_remove", args=[comp.roster.get().pk]) not in html


def test_sport_admin_forced_posts_get_403(client, sport_admin, football, comp, late):
    EventAssignment.objects.create(user=sport_admin, event=football)
    client.force_login(sport_admin)
    entry = comp.roster.get()

    add = client.post(reverse("console:roster_add", args=[comp.pk]), {"player": late.pk})
    remove = client.post(reverse("console:roster_remove", args=[entry.pk]), {"reason": "x"})

    assert (add.status_code, remove.status_code) == (403, 403)
    assert comp.roster.count() == 1


def test_college_admin_sees_the_reason_fields(client, college_admin, comp):
    client.force_login(college_admin)

    html = client.get(roster_url(comp)).content.decode()

    assert "a change needs a reason" in html
    assert "Reason for the change" in html
    assert "Add player" in html


def test_college_admin_override_without_a_reason_shows_the_error(client, college_admin, comp, late):
    client.force_login(college_admin)

    response = client.post(reverse("console:roster_add", args=[comp.pk]), {"player": late.pk})

    assert response.status_code == 200
    assert "give a reason for changing its roster" in response.content.decode()
    assert comp.roster.count() == 1


def test_college_admin_override_with_a_reason_is_saved(client, college_admin, comp, late):
    client.force_login(college_admin)
    entry = comp.roster.get()

    client.post(
        reverse("console:roster_add", args=[comp.pk]), {"player": late.pk, "reason": "Approved"}
    )
    response = client.post(
        reverse("console:roster_remove", args=[entry.pk]), {"reason": "Did not play"}, follow=True
    )

    assert "Removed Rahul from COMP." in response.content.decode()
    assert list(comp.roster.values_list("player__full_name", flat=True)) == ["Late Player"]
    assert RosterOverride.objects.count() == 2


def test_removal_without_a_reason_is_refused_with_a_message(client, college_admin, comp):
    client.force_login(college_admin)
    entry = comp.roster.get()

    response = client.post(reverse("console:roster_remove", args=[entry.pk]), follow=True)

    assert "give a reason" in response.content.decode()
    assert comp.roster.count() == 1


def test_open_event_roster_has_no_lock_notice(client, college_admin, football):
    team = meet.create_team(actor=college_admin, event=football, department=department("IT"))
    client.force_login(college_admin)

    html = client.get(roster_url(team)).content.decode()

    assert "completed" not in html
    assert "Reason for the change" not in html
