"""Department and player services: FR-20, FR-23, FR-24, BR-02, BR-03, BR-13."""

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from apps.meet import services
from apps.meet.models import Department, Gender, Player, Year
from apps.meet.tests.factories import PlayerFactory, department, event

pytestmark = pytest.mark.django_db


def player_data(**overrides) -> dict:
    data = {
        "full_name": "  Sahil Kadam ",
        "roll_number": "22ce1077",
        "department": department("COMP"),
        "gender": Gender.MEN,
        "year": Year.SE,
    }
    return data | overrides


# ── Departments ────────────────────────────────────────


def test_college_admin_creates_a_department(college_admin):
    dept = services.create_department(actor=college_admin, name=" Biomedical ", short_code="biom")

    assert (dept.name, dept.short_code) == ("Biomedical", "BIOM")


def test_department_name_is_unique_whatever_the_case(college_admin):
    with pytest.raises(ValidationError) as exc:
        services.create_department(
            actor=college_admin, name="COMPUTER ENGINEERING", short_code="CMP2"
        )

    assert exc.value.messages  # the seeded "Computer Engineering" already exists


def test_sport_admin_cannot_manage_departments(sport_admin):
    with pytest.raises(PermissionDenied):
        services.create_department(actor=sport_admin, name="Biomedical", short_code="BIOM")
    with pytest.raises(PermissionDenied):
        services.delete_department(actor=sport_admin, department=department("COMP"))


def test_rename_department(college_admin):
    dept = services.rename_department(
        actor=college_admin, department=department("CIVIL"), name="Civil Eng.", short_code="CIVIL"
    )

    assert Department.objects.get(pk=dept.pk).name == "Civil Eng."


def test_empty_department_can_be_deleted(college_admin):
    dept = services.create_department(actor=college_admin, name="Biomedical", short_code="BIOM")

    services.delete_department(actor=college_admin, department=dept)

    assert not Department.objects.filter(short_code="BIOM").exists()


def test_department_with_players_is_not_deleted(college_admin):
    PlayerFactory()  # a COMP student

    with pytest.raises(ValidationError, match="still has teams or players"):
        services.delete_department(actor=college_admin, department=department("COMP"))

    assert Department.objects.filter(short_code="COMP").exists()


# ── Players ────────────────────────────────────────────


@pytest.mark.parametrize("who", ["college_admin", "sport_admin"])
def test_any_admin_creates_an_unconfirmed_player(request, who):
    player = services.create_player(actor=request.getfixturevalue(who), data=player_data())

    assert player.full_name == "Sahil Kadam"
    assert player.roll_number == "22CE1077"
    assert not player.eligibility_confirmed


def test_roll_number_is_unique(college_admin):
    services.create_player(actor=college_admin, data=player_data())

    with pytest.raises(ValidationError) as exc:
        services.create_player(actor=college_admin, data=player_data(full_name="Someone Else"))

    assert "roll_number" in exc.value.message_dict


def test_sport_admin_cannot_edit_or_delete_players(sport_admin):
    player = PlayerFactory()

    with pytest.raises(PermissionDenied):
        services.update_player(actor=sport_admin, player=player, data=player_data())
    with pytest.raises(PermissionDenied):
        services.delete_player(actor=sport_admin, player=player)


def test_college_admin_edits_a_player(college_admin):
    player = PlayerFactory()

    services.update_player(actor=college_admin, player=player, data=player_data(year=Year.BE))

    player.refresh_from_db()
    assert (player.full_name, player.year) == ("Sahil Kadam", Year.BE)


def _rostered_player(college_admin) -> Player:
    team = services.create_team(
        actor=college_admin, event=event("football"), department=department("COMP")
    )
    player = PlayerFactory()
    services.add_player(actor=college_admin, team=team, player=player)
    return player


@pytest.mark.parametrize(
    "change",
    [{"gender": Gender.WOMEN}, {"department": "MECH"}],
    ids=["gender", "department"],
)
def test_rostered_player_keeps_department_and_gender(college_admin, change):
    """BR-02/BR-03 would silently break for the roster they're on."""
    player = _rostered_player(college_admin)
    if "department" in change:
        change = {"department": department(change["department"])}
    data = player_data(roll_number=player.roll_number) | change

    with pytest.raises(ValidationError, match="is on a roster"):
        services.update_player(actor=college_admin, player=player, data=data)


def test_rostered_player_can_still_fix_a_typo(college_admin):
    player = _rostered_player(college_admin)

    services.update_player(
        actor=college_admin,
        player=player,
        data=player_data(roll_number=player.roll_number, full_name="Fixed Name"),
    )

    player.refresh_from_db()
    assert player.full_name == "Fixed Name"


def test_rostered_player_is_not_deleted(college_admin):
    player = _rostered_player(college_admin)

    with pytest.raises(ValidationError, match="is on a roster"):
        services.delete_player(actor=college_admin, player=player)

    assert Player.objects.filter(pk=player.pk).exists()
