"""P5-42: changing a jersey number or the captain on the roster page (FR-25, BR-05, BR-16)."""

import pytest
from django.urls import reverse

from apps.accounts.models import EventAssignment
from apps.competition.models import Match
from apps.competition.tests.helpers import pick_squads
from apps.competition.tests.test_squads import fixture
from apps.meet import services as meet
from apps.meet.tests.factories import PlayerFactory, department, event

pytestmark = pytest.mark.django_db


@pytest.fixture
def comp(college_admin):
    return meet.create_team(
        actor=college_admin, event=event("football"), department=department("COMP")
    )


def add(admin, team, name, **fields):
    player = PlayerFactory(full_name=name, department=team.department, gender=team.event.gender)
    return meet.add_player(actor=admin, team=team, player=player, **fields)


def edit_url(entry):
    return reverse("console:roster_edit", args=[entry.pk])


def test_the_roster_page_changes_a_jersey_and_makes_a_captain(client, college_admin, comp):
    entry = add(college_admin, comp, "Rohan Verma", jersey_number=7)
    client.force_login(college_admin)

    response = client.post(edit_url(entry), {"jersey_number": "0", "is_captain": "on"}, follow=True)

    entry.refresh_from_db()
    assert (entry.jersey_number, entry.is_captain) == (0, True)
    html = response.content.decode()
    assert "Saved Rohan Verma" in html
    assert '<td class="num cell">0</td>' in html  # number 0 is a number, not "none"


def test_a_used_jersey_is_refused_in_that_players_own_form(client, college_admin, comp):
    add(college_admin, comp, "Rohan Verma", jersey_number=7)
    entry = add(college_admin, comp, "Karan Patil", jersey_number=8)
    client.force_login(college_admin)

    html = client.post(edit_url(entry), {"jersey_number": "7"}).content.decode()

    row = html[html.index(f'id="entry-{entry.pk}"') :]
    row = row[: row.index("</details>")]
    assert "<details open>" in row
    assert "Jersey 7 is already used by Rohan Verma." in row
    assert html.count("<details open>") == 1
    entry.refresh_from_db()
    assert entry.jersey_number == 8


def test_a_player_in_a_match_squad_can_still_be_edited(client, college_admin):
    # The reason for the feature: removing and adding them again is refused (BR-35).
    match = fixture(college_admin)
    pick_squads(college_admin, match)
    entry = match.home_team.roster.first()
    client.force_login(college_admin)

    client.post(edit_url(entry), {"jersey_number": "99"})

    entry.refresh_from_db()
    assert entry.jersey_number == 99


def test_only_the_events_own_sport_admin_may_edit(client, college_admin, sport_admin, comp):
    entry = add(college_admin, comp, "Rohan Verma", jersey_number=7)
    client.force_login(sport_admin)

    assert client.post(edit_url(entry), {"jersey_number": "9"}).status_code == 403
    EventAssignment.objects.create(user=sport_admin, event=comp.event)
    assert client.post(edit_url(entry), {"jersey_number": "9"}).status_code == 302

    entry.refresh_from_db()
    assert entry.jersey_number == 9
    assert client.get(edit_url(entry)).status_code == 405


def test_a_completed_events_roster_cannot_be_edited_even_by_a_college_admin(client, college_admin):
    match = fixture(college_admin)
    pick_squads(college_admin, match)
    Match.objects.filter(pk=match.pk).update(
        stage="FINAL", status="COMPLETED", home_score=1, winner=match.home_team
    )
    entry = match.home_team.roster.first()
    before = entry.jersey_number
    client.force_login(college_admin)

    page = client.get(reverse("console:roster", args=[match.home_team_id])).content.decode()
    refused = client.post(edit_url(entry), {"jersey_number": "99"}, follow=True)

    assert edit_url(entry) not in page
    assert "its rosters are locked" in refused.content.decode()
    entry.refresh_from_db()
    assert entry.jersey_number == before


def test_a_singles_roster_has_nothing_to_edit(client, college_admin):
    team = meet.create_team(
        actor=college_admin, event=event("chess"), department=department("COMP")
    )
    entry = add(college_admin, team, "Rohan Verma")
    client.force_login(college_admin)

    html = client.get(reverse("console:roster", args=[team.pk])).content.decode()

    assert "Rohan Verma" in html and edit_url(entry) not in html
