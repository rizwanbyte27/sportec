"""Milestone B of P5-05: department and player screens (API_SPEC §5.2, §5.3)."""

import pytest

from apps.meet import services
from apps.meet.models import Department, Player
from apps.meet.tests.factories import PlayerFactory, department, event

pytestmark = pytest.mark.django_db


@pytest.fixture
def as_college(client, college_admin):
    client.force_login(college_admin)
    return client


@pytest.fixture
def as_sport(client, sport_admin):
    client.force_login(sport_admin)
    return client


def messages_of(response) -> list[str]:
    return [str(m) for m in response.context["messages"]]


# ── Departments: College Admin only ────────────────────


@pytest.mark.parametrize("url", ["/console/departments/", "/console/departments/1/edit/"])
def test_sport_admin_gets_403_on_department_pages(as_sport, url):
    assert as_sport.get(url).status_code == 403


def test_sport_admin_cannot_delete_a_department(as_sport):
    dept = department("CIVIL")

    assert as_sport.post(f"/console/departments/{dept.pk}/delete/").status_code == 403
    assert Department.objects.filter(pk=dept.pk).exists()


def test_department_list_shows_the_seeded_departments(as_college):
    response = as_college.get("/console/departments/")

    assert response.status_code == 200
    assert len(response.context["departments"]) == 8


def test_add_department(as_college):
    response = as_college.post(
        "/console/departments/", {"name": "Biomedical", "short_code": "biom"}, follow=True
    )

    assert Department.objects.filter(short_code="BIOM").exists()
    assert "Added Biomedical (BIOM)." in messages_of(response)


def test_invalid_department_shows_errors_and_saves_nothing(as_college):
    response = as_college.post("/console/departments/", {"name": "", "short_code": "x!"})

    assert response.status_code == 200
    assert set(response.context["form"].errors) == {"name", "short_code"}
    assert Department.objects.count() == 8


def test_rename_department(as_college):
    dept = department("CIVIL")

    as_college.post(
        f"/console/departments/{dept.pk}/edit/", {"name": "Civil Eng.", "short_code": "CIVIL"}
    )

    dept.refresh_from_db()
    assert dept.name == "Civil Eng."


def test_delete_is_post_only(as_college):
    assert (
        as_college.get(f"/console/departments/{department('CIVIL').pk}/delete/").status_code == 405
    )


def test_deleting_a_department_in_use_explains_why(as_college):
    PlayerFactory()  # COMP student

    response = as_college.post(f"/console/departments/{department('COMP').pk}/delete/", follow=True)

    assert "COMP still has teams or players. Remove them first." in messages_of(response)
    assert Department.objects.filter(short_code="COMP").exists()


# ── Players ────────────────────────────────────────────


def test_search_by_name_or_roll_number(as_sport):
    PlayerFactory(full_name="Sahil Kadam", roll_number="22CE1077")
    PlayerFactory(full_name="Rohan Verma", roll_number="21CE1015")

    by_name = as_sport.get("/console/players/", {"q": "sahil"}).context["page"]
    by_roll = as_sport.get("/console/players/", {"q": "21ce"}).context["page"]

    assert [p.full_name for p in by_name] == ["Sahil Kadam"]
    assert [p.full_name for p in by_roll] == ["Rohan Verma"]


def test_filter_by_department(as_sport):
    PlayerFactory()
    PlayerFactory(department=department("MECH"))

    page = as_sport.get("/console/players/", {"department": department("MECH").pk}).context["page"]

    assert [p.department.short_code for p in page] == ["MECH"]


def test_players_are_paginated_by_25(as_sport):
    PlayerFactory.create_batch(26)

    first = as_sport.get("/console/players/").context["page"]
    second = as_sport.get("/console/players/", {"page": 2}).context["page"]

    assert (len(first), len(second)) == (25, 1)


def test_sport_admin_creates_a_player(as_sport):
    response = as_sport.post(
        "/console/players/new/",
        {
            "full_name": "Sahil Kadam",
            "roll_number": "22ce1077",
            "department": department("COMP").pk,
            "gender": "M",
            "year": "SE",
        },
        follow=True,
    )

    player = Player.objects.get(roll_number="22CE1077")
    assert not player.eligibility_confirmed
    assert response.redirect_chain[-1][0] == "/console/players/?q=22CE1077"
    assert "must confirm eligibility" in messages_of(response)[0]


def test_duplicate_roll_number_is_shown_on_the_field(as_sport):
    PlayerFactory(roll_number="22CE1077")

    response = as_sport.post(
        "/console/players/new/",
        {
            "full_name": "Another",
            "roll_number": "22ce1077",
            "department": department("COMP").pk,
            "gender": "M",
            "year": "SE",
        },
    )

    assert response.status_code == 200
    assert "roll_number" in response.context["form"].errors


@pytest.mark.parametrize("action", ["edit", "delete", "confirm"])
def test_sport_admin_cannot_change_existing_players(as_sport, action):
    player = PlayerFactory(eligibility_confirmed=False, eligibility_confirmed_at=None)
    url = f"/console/players/{player.pk}/{action}/"

    response = as_sport.get(url) if action == "edit" else as_sport.post(url)

    assert response.status_code == 403
    player.refresh_from_db()
    assert not player.eligibility_confirmed


def test_sport_admin_sees_no_edit_buttons(as_sport):
    PlayerFactory()

    html = as_sport.get("/console/players/").content.decode()

    assert "Confirm eligibility" not in html
    assert "/edit/" not in html


def test_college_admin_confirms_eligibility(as_college, college_admin):
    player = PlayerFactory(eligibility_confirmed=False, eligibility_confirmed_at=None)

    as_college.post(f"/console/players/{player.pk}/confirm/")

    player.refresh_from_db()
    assert player.eligibility_confirmed
    assert player.eligibility_confirmed_by == college_admin


def test_confirming_returns_to_the_same_list(as_college):
    # Bug report 2026-12-04: after Confirm, the list showed only that player (a search
    # for their roll number), so confirming several players meant searching again.
    comp = department("COMP")
    players = [
        PlayerFactory(department=comp, eligibility_confirmed=False, eligibility_confirmed_at=None)
        for _ in range(3)
    ]
    PlayerFactory(department=department("MECH"))  # filtered out by the department

    response = as_college.post(
        f"/console/players/{players[0].pk}/confirm/",
        {"back": f"department={comp.pk}&page=1&evil=https://example.com"},
    )

    assert response.url == f"/console/players/?department={comp.pk}&page=1#player-{players[0].pk}"
    listed = as_college.get(response.url.split("#")[0]).context["page"].object_list
    assert {p.pk for p in listed} == {p.pk for p in players}
    assert as_college.post(f"/console/players/{players[1].pk}/confirm/").url == (
        f"/console/players/#player-{players[1].pk}"  # no list given: the whole list
    )


def test_the_confirm_button_carries_the_current_list(as_college):
    PlayerFactory(full_name="Arjun Rao", eligibility_confirmed=False, eligibility_confirmed_at=None)

    html = as_college.get("/console/players/?q=arjun").content.decode()

    assert 'name="back" value="q=arjun"' in html


def test_editing_a_rostered_players_gender_shows_why(as_college, college_admin):
    team = services.create_team(
        actor=college_admin, event=event("football"), department=department("COMP")
    )
    player = PlayerFactory(full_name="Arjun Rao")
    services.add_player(actor=college_admin, team=team, player=player)

    response = as_college.post(
        f"/console/players/{player.pk}/edit/",
        {
            "full_name": "Arjun Rao",
            "roll_number": player.roll_number,
            "department": player.department.pk,
            "gender": "F",
            "year": player.year,
        },
    )

    assert response.status_code == 200
    assert "is on a roster" in response.context["form"].errors["gender"][0]


def test_deleting_a_player(as_college):
    player = PlayerFactory()

    response = as_college.post(f"/console/players/{player.pk}/delete/", follow=True)

    assert not Player.objects.filter(pk=player.pk).exists()
    assert messages_of(response) == [f"Deleted {player}."]
