"""P5-33 (FR-50): players pasted from a spreadsheet."""

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from apps.meet import player_import, services
from apps.meet.models import Gender, Player, Year
from apps.meet.tests.factories import PlayerFactory, department

pytestmark = pytest.mark.django_db


def tsv(*rows: str) -> str:
    """Rows written with '|' for readability, pasted as a spreadsheet would (tabs)."""
    return "\n".join(row.replace("|", "\t") for row in rows)


def statuses(text: str) -> list[str]:
    return [row.status for row in player_import.preview(text).rows]


# ── Reading the paste ────────────────────────────────────


def test_a_copied_sheet_with_a_header_row_reads_every_player():
    sheet = player_import.preview(
        tsv(
            "Name|Roll number|Department|Gender|Year",
            "Asha Patil|tu3f2425001|comp|F|te",
            "",
            "Rahul  Nair|TU3F2425002|IT|m|2",
        )
    )

    assert [row.status for row in sheet.rows] == ["new", "new"]
    asha, rahul = (row.data for row in sheet.rows)
    assert asha["roll_number"] == "TU3F2425001"  # stored in capitals (BR-13)
    assert asha["department"] == department("COMP")
    assert (asha["gender"], asha["year"]) == (Gender.WOMEN, Year.TE)
    assert rahul["full_name"] == "Rahul Nair"  # doubled spaces squeezed
    assert rahul["year"] == Year.SE  # "2" means second year
    assert sheet.rows[1].line == 4  # line numbers count the blank line, as the sheet does


def test_comma_separated_lines_are_read_too():
    assert statuses("Asha Patil, TU3F2425001, COMP, F, TE") == ["new"]


def test_empty_cells_past_the_last_column_are_ignored():
    assert statuses(tsv("Asha Patil|TU3F2425001|COMP|F|TE||")) == ["new"]


@pytest.mark.parametrize(
    ("row", "problem"),
    [
        ("Asha Patil|TU3F2425001|COMP|F", "Has 4 columns; needs 5"),
        ("|TU3F2425001|COMP|F|TE", "Name is missing."),
        ("Asha Patil||COMP|F|TE", "Roll number is missing."),
        ("Asha Patil|TU 3F|COMP|F|TE", "must be 3–20 capital letters"),
        ("Asha Patil|TU3F2425001|XYZ|F|TE", "Department “XYZ” is not one of"),
        ("Asha Patil|TU3F2425001|COMP|X|TE", "Gender “X” must be M or F."),
        ("Asha Patil|TU3F2425001|COMP|F|ME", "Year “ME” must be FE, SE, TE or BE."),
    ],
)
def test_a_bad_row_names_its_problem(row, problem):
    (checked,) = player_import.preview(tsv(row)).rows

    assert checked.status == "problem"
    assert any(problem in text for text in checked.problems), checked.problems


def test_one_roll_number_twice_in_a_paste_points_to_the_first_line():
    rows = player_import.preview(
        tsv("Asha Patil|TU3F2425001|COMP|F|TE", "Asha P|tu3f2425001|COMP|F|TE")
    ).rows

    assert [row.status for row in rows] == ["new", "problem"]
    assert rows[1].problems == ["Roll number TU3F2425001 is also on line 1."]


def test_a_player_already_added_with_the_same_details_is_skipped_not_a_problem():
    PlayerFactory(
        full_name="Asha Patil", roll_number="TU3F2425001", gender=Gender.WOMEN, year=Year.TE
    )

    assert statuses(tsv("asha patil|TU3F2425001|COMP|F|TE")) == ["already"]


def test_a_roll_number_that_belongs_to_someone_else_is_a_problem_naming_them():
    PlayerFactory(full_name="Rohan Verma", roll_number="TU3F2425001")

    (row,) = player_import.preview(tsv("Asha Patil|TU3F2425001|COMP|F|TE")).rows

    assert row.status == "problem"
    assert "already belongs to Rohan Verma (COMP, Men, TE)" in row.problems[0]


def test_more_than_500_rows_is_refused_whole():
    text = "\n".join(f"P {n}\tTU{n:06d}\tCOMP\tM\tFE" for n in range(501))

    sheet = player_import.preview(text)

    assert sheet.too_many and not sheet.can_add


# ── Saving ───────────────────────────────────────────────


def test_a_college_admin_adds_every_new_player_unconfirmed(college_admin):
    PlayerFactory(full_name="Old Player", roll_number="TU3F2425000")
    text = tsv(
        "Old Player|TU3F2425000|COMP|M|TE",
        "Asha Patil|TU3F2425001|COMP|F|TE",
        "Rahul Nair|TU3F2425002|IT|M|SE",
    )

    added = services.import_players(actor=college_admin, text=text)

    assert added == 2
    asha = Player.objects.get(roll_number="TU3F2425001")
    assert (asha.full_name, asha.department.short_code) == ("Asha Patil", "COMP")
    assert not asha.eligibility_confirmed  # a College Admin still confirms (BR-25)


def test_pasting_the_same_sheet_twice_adds_nothing_more(college_admin):
    text = tsv("Asha Patil|TU3F2425001|COMP|F|TE")
    services.import_players(actor=college_admin, text=text)

    assert services.import_players(actor=college_admin, text=text) == 0
    assert Player.objects.filter(roll_number="TU3F2425001").count() == 1


def test_one_problem_row_saves_nothing(college_admin):
    text = tsv("Asha Patil|TU3F2425001|COMP|F|TE", "Rahul Nair|TU3F2425002|XYZ|M|SE")

    with pytest.raises(ValidationError, match="Some rows have problems"):
        services.import_players(actor=college_admin, text=text)
    assert not Player.objects.filter(roll_number="TU3F2425001").exists()


def test_a_player_added_by_someone_else_after_the_preview_is_caught(college_admin):
    text = tsv("Asha Patil|TU3F2425001|COMP|F|TE")
    assert statuses(text) == ["new"]
    PlayerFactory(full_name="Rohan Verma", roll_number="TU3F2425001")  # another admin, meanwhile

    with pytest.raises(ValidationError):
        services.import_players(actor=college_admin, text=text)
    assert Player.objects.get(roll_number="TU3F2425001").full_name == "Rohan Verma"


def test_a_sport_admin_may_not_import(sport_admin):
    with pytest.raises(PermissionDenied):
        services.import_players(actor=sport_admin, text=tsv("Asha|TU3F2425001|COMP|F|TE"))
    assert not Player.objects.filter(roll_number="TU3F2425001").exists()


# ── The console page ─────────────────────────────────────

ROWS = "Name\tRoll number\tDepartment\tGender\tYear\nAsha Patil\tTU3F2425001\tCOMP\tF\tTE\n"


def test_the_players_page_links_to_the_paste_page_for_a_college_admin_only(
    client, college_admin, sport_admin
):
    client.force_login(college_admin)
    assert "/console/players/import/" in client.get("/console/players/").content.decode()
    client.force_login(sport_admin)
    assert "/console/players/import/" not in client.get("/console/players/").content.decode()


def test_a_sport_admin_gets_403_on_the_paste_page(client, sport_admin):
    client.force_login(sport_admin)

    assert client.get("/console/players/import/").status_code == 403
    assert (
        client.post("/console/players/import/", {"rows": ROWS, "action": "add"}).status_code == 403
    )
    assert not Player.objects.filter(roll_number="TU3F2425001").exists()


def test_check_shows_each_row_and_saves_nothing(client, college_admin):
    client.force_login(college_admin)

    page = client.post(
        "/console/players/import/", {"rows": ROWS + "Bad\tX\tXYZ\tQ\tME\n", "action": "check"}
    )

    html = page.content.decode()
    assert "Asha Patil" in html and "TU3F2425001" in html
    assert "Department “XYZ” is not one of" in html
    assert "Add 1 player" not in html  # a problem row hides the Add button
    assert not Player.objects.filter(roll_number="TU3F2425001").exists()


def test_a_clean_check_offers_add_and_add_saves_them(client, college_admin):
    client.force_login(college_admin)

    checked = client.post("/console/players/import/", {"rows": ROWS, "action": "check"})
    assert "Add 1 player" in checked.content.decode()

    added = client.post("/console/players/import/", {"rows": ROWS, "action": "add"}, follow=True)
    assert added.redirect_chain[-1][0] == "/console/players/"
    assert "Added 1 player." in [str(m) for m in added.context["messages"]][0]
    assert Player.objects.filter(roll_number="TU3F2425001").exists()


def test_a_second_tap_on_add_says_nothing_new(client, college_admin):
    client.force_login(college_admin)
    client.post(
        "/console/players/import/", {"rows": ROWS, "action": "add"}, follow=True
    )  # reads "Added"

    again = client.post("/console/players/import/", {"rows": ROWS, "action": "add"}, follow=True)

    assert [str(m) for m in again.context["messages"]] == [
        "Nothing new to add: every player is already there."
    ]
    assert Player.objects.filter(roll_number="TU3F2425001").count() == 1


def test_add_with_a_problem_row_stays_on_the_page_and_saves_nothing(client, college_admin):
    client.force_login(college_admin)

    page = client.post(
        "/console/players/import/", {"rows": ROWS + "Bad\tX\tXYZ\tQ\tME\n", "action": "add"}
    )

    assert page.status_code == 200
    assert "Some rows have problems" in page.content.decode()
    assert not Player.objects.filter(roll_number="TU3F2425001").exists()
