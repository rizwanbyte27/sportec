"""P5-34 (BR-56): reading one scanned Terna ID card."""

import datetime
import json
import re

import pytest
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied, ValidationError

from apps.meet import id_card, services
from apps.meet.models import Department, Gender, MeetInfo, Player, Year
from apps.meet.tests.factories import PlayerFactory, department

pytestmark = pytest.mark.django_db

CARD = """terna
Knowledge to Empower
Name : ASHA PATIL
Program : B.E.
Student Id : TU3F2425001
Class : TE-B(COMP)
Year : 2026-2027
Date of Birth : 2005-01-01
"""
THIS_YEAR = (2026, 2027)


def read(text=CARD, barcode="TU3F2425001", year=THIS_YEAR):
    departments = {d.short_code.upper(): d for d in Department.objects.all()}
    return id_card.read_card(text, barcode, departments=departments, year=year)


def test_a_clean_card_of_this_year_is_read_and_confirmed():
    card = read()

    assert card.problems == []
    assert card.data == {
        "full_name": "Asha Patil",
        "roll_number": "TU3F2425001",
        "department": department("COMP"),
        "year": Year.TE,
    }
    assert card.confirm and card.note == "Confirmed by ID scan"


def test_ocr_noise_is_tolerated():
    noisy = """Name ; ASHA  PATIL.
    Student ld TU3F2425OO1
    Class: SE - A (it)
    Year 2026 – 2027"""

    card = read(noisy)

    assert card.confirm  # "ld" for Id, O for 0: a misread, not a mismatch
    assert (card.data["department"], card.data["year"]) == (department("IT"), Year.SE)


def test_the_text_read_from_the_developers_own_card_is_confirmed():
    # Tesseract's actual output for a photo of a real card (2026-12-17), name changed.
    read_from_photo = (
        "Name : ASHA PATIL\n| Student Id ~~: TU3F2425001\nClass : TE-B(COMP)\nYear : 2026-2027"
    )

    card = read(read_from_photo)

    assert card.confirm, card.note


def test_the_roll_number_comes_from_the_barcode_not_the_printed_text():
    card = read(CARD.replace("TU3F2425001", "TU3F24250O1"))

    assert card.data["roll_number"] == "TU3F2425001"


def test_a_barcode_that_differs_from_the_printed_id_goes_to_a_college_admin():
    card = read(barcode="TU3F2425999")

    assert not card.confirm
    assert card.data["roll_number"] == "TU3F2425999"
    assert card.note == "Barcode TU3F2425999 doesn't match the printed Student Id TU3F2425001."


def test_an_old_card_is_read_but_not_confirmed_and_says_its_year():
    card = read(CARD.replace("2026-2027", "2025-2026"))

    assert card.data and not card.confirm
    assert card.note == "Card is for 2025-2026, not 2026-2027."


def test_both_reasons_are_given():
    card = read(CARD.replace("2026-2027", "2024-2025"), barcode="TU3F2425999")

    assert card.note.startswith("Barcode TU3F2425999 doesn't match")
    assert card.note.endswith("Card is for 2024-2025, not 2026-2027.")


def test_an_unreadable_student_id_line_cannot_confirm():
    card = read(CARD.replace("Student Id : TU3F2425001\n", ""))

    assert card.data and not card.confirm
    assert "Student Id line not read" in card.note


def test_a_department_written_with_symbols_is_found():
    card = read(CARD.replace("TE-B(COMP)", "BE-A(AI & DS)"))

    assert card.data["department"] == department("AIDS")
    assert card.data["year"] == Year.BE


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (lambda t: t.replace("Class : TE-B(COMP)\n", ""), "The Class line"),
        (lambda t: t.replace("TE-B(COMP)", "TE-B(XYZ)"), "The department “XYZ” isn't one of"),
        (lambda t: t.replace("Year : 2026-2027\n", ""), "The Year line wasn't read."),
    ],
)
def test_a_card_missing_a_line_must_be_scanned_again(change, problem):
    card = read(change(CARD))

    assert card.data == {}
    assert any(problem in text for text in card.problems), card.problems


@pytest.mark.parametrize("colon", [":", "+", "*", "!", "1", ".", "=", "©", ""])
def test_a_colon_read_as_something_else_does_not_matter(colon):
    """The real cause of most failed scans: "Year + 2026-2027" was refused."""
    card = read(CARD.replace(" : ", f" {colon} "))

    assert card.problems == [] and card.confirm
    assert (card.data["full_name"], card.data["year"]) == ("Asha Patil", Year.TE)


def test_class_and_year_are_found_when_their_labels_are_garbled():
    card = read(CARD.replace("Class :", "- °").replace("Year :", "we ."))

    assert card.confirm
    assert card.data["department"] == department("COMP")


def test_a_bracket_read_as_a_letter_still_gives_the_department():
    card = read(CARD.replace("TE-B(COMP)", "TE-BICOMP)"))

    assert card.data["department"] == department("COMP")


def test_several_reads_of_a_card_vote():
    bad = (
        CARD.replace("ASHA PATIL", "ASNA PATI")
        .replace("TU3F2425001", "TUN")
        .replace("2026-2027", "2008-2027")
    )

    card = read("\n".join([bad, CARD, CARD]))

    assert card.data["full_name"] == "Asha Patil"
    assert card.confirm and not card.check_name


def test_reads_that_disagree_about_the_name_ask_for_a_look():
    card = read("\n".join([CARD, CARD.replace("ASHA PATIL", "ASNA PATIL")]))

    assert card.check_name


def test_years_that_do_not_follow_each_other_are_a_misread():
    card = read(CARD.replace("2026-2027", "2008-2027"))

    assert card.problems == ["The Year line wasn't read. Scan the card again."]


# ── First-year cards and unread names (BR-57) ────────────

FIRST_YEAR = CARD.replace("TE-B(COMP)", "FE-A(GEN)")


def test_a_first_year_card_asks_for_the_department():
    card = read(FIRST_YEAR)

    assert card.problems == [] and card.ask_department
    assert card.data["department"] is None and card.data["year"] == Year.FE


def test_only_first_year_cards_may_say_gen():
    card = read(CARD.replace("TE-B(COMP)", "SE-A(GEN)"))

    assert card.problems == ["Only first-year cards say GEN, but this one says SE."]


def test_an_unread_name_can_be_typed():
    text = CARD.replace("Name : ASHA PATIL\n", "")
    assert read(text).ask_name and read(text).problems == []

    typed = id_card.read_card(
        text,
        "TU3F2425001",
        departments={d.short_code: d for d in Department.objects.all()},
        year=THIS_YEAR,
        typed_name="  Asha  Patil ",
    )
    assert typed.data["full_name"] == "Asha Patil" and not typed.ask_name


def test_a_missing_barcode_must_be_scanned_again():
    assert read(barcode="").problems == ["The barcode wasn't read. Scan the card again."]


@pytest.mark.parametrize(
    ("start", "expected"),
    [
        (datetime.date(2027, 1, 25), (2026, 2027)),  # a January meet
        (datetime.date(2026, 6, 1), (2026, 2027)),  # June starts the new year
        (datetime.date(2026, 5, 31), (2025, 2026)),
    ],
)
def test_the_academic_year_comes_from_the_meet_start_date(start, expected):
    MeetInfo.objects.filter(pk=1).update(start_date=start)

    assert id_card.academic_year() == expected


def test_without_a_meet_date_the_academic_year_comes_from_today():
    MeetInfo.objects.filter(pk=1).update(start_date=None)

    assert id_card.academic_year(today=datetime.date(2027, 1, 10)) == (2026, 2027)


# ── A batch, saved (services.add_scanned_players) ────────


@pytest.fixture(autouse=True)
def january_meet():
    MeetInfo.objects.filter(pk=1).update(start_date=datetime.date(2027, 1, 25))


def scanned(
    name="ASHA PATIL", roll="TU3F2425001", klass="TE-B(COMP)", year="2026-2027", barcode=None
):
    text = f"Name : {name}\nStudent Id : {roll}\nClass : {klass}\n"
    text += f"Year : {year}\n" if year else ""
    return {"text": text, "barcode": roll if barcode is None else barcode}


def test_a_sport_admin_scans_a_batch_and_clean_cards_are_confirmed(sport_admin):
    cards = [scanned(), scanned(name="RAHUL NAIR", roll="TU3F2425002", klass="SE-A(IT)")]

    result = services.add_scanned_players(actor=sport_admin, cards=cards, gender=Gender.MEN)

    assert result == {"added": 2, "confirmed": 2, "waiting": 0}
    asha = Player.objects.get(roll_number="TU3F2425001")
    assert (asha.full_name, asha.gender, asha.year) == ("Asha Patil", Gender.MEN, Year.TE)
    assert asha.eligibility_confirmed and asha.eligibility_confirmed_by == sport_admin
    assert asha.eligibility_note == "Confirmed by ID scan"


def test_a_first_year_card_is_saved_only_with_a_department(sport_admin):
    card = scanned(klass="FE-A(GEN)")
    assert id_card.check_batch([card], Gender.MEN)[0].status == "ask"
    with pytest.raises(ValidationError, match="need a name or a department"):
        services.add_scanned_players(actor=sport_admin, cards=[card], gender=Gender.MEN)
    with pytest.raises(ValidationError):  # a department that doesn't exist is no answer
        services.add_scanned_players(
            actor=sport_admin, cards=[{**card, "department": "XYZ"}], gender=Gender.MEN
        )
    assert not Player.objects.filter(roll_number="TU3F2425001").exists()

    result = services.add_scanned_players(
        actor=sport_admin, cards=[{**card, "department": "MECH"}], gender=Gender.MEN
    )

    assert result == {"added": 1, "confirmed": 1, "waiting": 0}
    player = Player.objects.get(roll_number="TU3F2425001")
    assert (player.department, player.year) == (department("MECH"), Year.FE)
    assert player.eligibility_note == (
        "Confirmed by ID scan. First-year card (GEN): department picked by hand."
    )


def test_a_first_year_already_added_keeps_their_department(sport_admin):
    PlayerFactory(
        roll_number="TU3F2425001",
        department=department("IT"),
        eligibility_confirmed=False,
        eligibility_confirmed_at=None,
    )
    cards = [{**scanned(klass="FE-A(GEN)"), "department": "MECH"}]

    assert id_card.check_batch(cards, Gender.MEN)[0].status == "confirm"
    services.add_scanned_players(actor=sport_admin, cards=cards, gender=Gender.MEN)

    player = Player.objects.get(roll_number="TU3F2425001")
    assert player.department == department("IT") and player.eligibility_confirmed
    assert player.eligibility_note == "Confirmed by ID scan"


def test_a_picked_department_never_overrides_a_printed_one(sport_admin):
    cards = [{**scanned(), "department": "MECH"}]

    services.add_scanned_players(actor=sport_admin, cards=cards, gender=Gender.MEN)

    assert Player.objects.get(roll_number="TU3F2425001").department == department("COMP")


def test_the_longest_note_still_fits_its_column():
    barcode = "TU3F2425001" + "9" * 9
    card = read(
        FIRST_YEAR.replace("TU3F2425001", "X" * 20).replace("2026-2027", "2024-2025"),
        barcode=barcode,
    )

    assert not card.confirm and len(card.note) <= 160


def test_an_old_or_mismatched_card_adds_the_player_unconfirmed_with_the_reason(college_admin):
    cards = [scanned(year="2025-2026"), scanned(roll="TU3F2425002", barcode="TU3F2425009")]

    result = services.add_scanned_players(actor=college_admin, cards=cards, gender=Gender.WOMEN)

    assert result == {"added": 2, "confirmed": 0, "waiting": 2}
    old = Player.objects.get(roll_number="TU3F2425001")
    assert not old.eligibility_confirmed
    assert old.eligibility_note == "Card is for 2025-2026, not 2026-2027."
    assert "doesn't match" in Player.objects.get(roll_number="TU3F2425009").eligibility_note


def test_a_clean_card_confirms_a_player_added_earlier_without_a_copy(college_admin):
    PlayerFactory(
        full_name="Asha Patil",
        roll_number="TU3F2425001",
        eligibility_confirmed=False,
        eligibility_confirmed_at=None,
    )

    result = services.add_scanned_players(
        actor=college_admin, cards=[scanned()], gender=Gender.WOMEN
    )

    assert result == {"added": 0, "confirmed": 1, "waiting": 0}
    assert Player.objects.filter(roll_number="TU3F2425001").count() == 1
    assert Player.objects.get(roll_number="TU3F2425001").eligibility_confirmed


def test_an_old_card_never_confirms_a_player_added_earlier(college_admin):
    PlayerFactory(
        roll_number="TU3F2425001", eligibility_confirmed=False, eligibility_confirmed_at=None
    )

    rows = id_card.check_batch([scanned(year="2025-2026")], Gender.MEN)

    assert rows[0].status == "already"
    services.add_scanned_players(actor=college_admin, cards=[scanned(year="2025-2026")], gender="M")
    assert not Player.objects.get(roll_number="TU3F2425001").eligibility_confirmed


def test_sending_the_same_batch_twice_adds_nothing_more(sport_admin):
    services.add_scanned_players(actor=sport_admin, cards=[scanned()], gender=Gender.MEN)

    again = services.add_scanned_players(actor=sport_admin, cards=[scanned()], gender=Gender.MEN)

    assert again == {"added": 0, "confirmed": 0, "waiting": 0}


def test_the_same_card_twice_in_a_batch_is_a_problem_and_saves_nothing(sport_admin):
    rows = id_card.check_batch([scanned(), scanned()], Gender.MEN)
    assert rows[1].problems == ["Card 1 is the same student."]

    with pytest.raises(ValidationError, match="Some cards have problems"):
        services.add_scanned_players(actor=sport_admin, cards=[scanned(), scanned()], gender="M")
    assert not Player.objects.filter(roll_number="TU3F2425001").exists()


def test_a_card_whose_roll_number_belongs_to_another_department_is_a_problem():
    PlayerFactory(full_name="Rohan Verma", roll_number="TU3F2425001", department=department("IT"))

    (row,) = id_card.check_batch([scanned()], Gender.MEN)

    assert row.status == "problem"
    assert "belongs to Rohan Verma (IT), but the card says COMP" in row.problems[0]


def test_a_batch_without_men_or_women_is_refused(sport_admin):
    with pytest.raises(ValidationError):
        services.add_scanned_players(actor=sport_admin, cards=[scanned()], gender="X")


def test_more_than_50_cards_is_refused(sport_admin):
    cards = [scanned(roll=f"TU3F24{n:05d}") for n in range(51)]

    with pytest.raises(ValidationError, match="at most 50"):
        services.add_scanned_players(actor=sport_admin, cards=cards, gender=Gender.MEN)


def test_a_visitor_cannot_save_scanned_cards():
    with pytest.raises(PermissionDenied):
        services.add_scanned_players(actor=AnonymousUser(), cards=[scanned()], gender="M")


# ── The console pages ────────────────────────────────────


def post_cards(client, url, cards, gender="M", **extra):
    return client.post(url, {"cards": json.dumps(cards), "gender": gender, **extra}, follow=True)


def test_both_admin_roles_see_the_scan_button_and_page(client, college_admin, sport_admin):
    for admin in (college_admin, sport_admin):
        client.force_login(admin)
        assert "/console/players/scan/" in client.get("/console/players/").content.decode()
        assert client.get("/console/players/scan/").status_code == 200


def test_the_scan_page_loads_the_readers_only_when_asked(client, sport_admin):
    client.force_login(sport_admin)

    html = client.get("/console/players/scan/").content.decode()

    assert "js/id-scan.js" in html
    assert '<script src="/static/vendor/' not in html  # the 8 MB readers load on Start only


def test_a_visitor_is_sent_to_log_in(client):
    response = client.get("/console/players/scan/")

    assert response.status_code == 302 and "/accounts/login/" in response["Location"]


def test_check_returns_the_list_and_saves_nothing(client, sport_admin):
    client.force_login(sport_admin)

    response = client.post(
        "/console/players/scan/check/",
        {
            "cards": json.dumps([scanned(), scanned(roll="TU3F2425002", year="2025-2026")]),
            "gender": "F",
        },
    )

    html = response.content.decode()
    assert "New · confirmed" in html and "New · needs checking" in html
    assert "Card is for 2025-2026, not 2026-2027." in html
    assert "Save 2 players" in html
    assert not Player.objects.filter(roll_number="TU3F2425001").exists()


def test_a_first_year_row_shows_a_department_list_and_holds_save(client, sport_admin):
    client.force_login(sport_admin)
    url = "/console/players/scan/check/"
    card = scanned(klass="FE-A(GEN)")

    asked = post_cards(client, url, [card]).content.decode()
    picked = post_cards(client, url, [{**card, "department": "MECH"}]).content.decode()

    assert "First-year card: pick the department" in asked and 'value="MECH"' in asked
    assert re.search(r'<button type="submit"[^>]*disabled>', asked)
    assert '<option value="MECH" selected>' in picked
    assert not re.search(r'<button type="submit"[^>]*disabled>', picked)


def test_the_scan_page_tells_the_phone_every_class_code(client, sport_admin):
    client.force_login(sport_admin)

    html = client.get("/console/players/scan/").content.decode()

    codes = re.search(r'data-class-codes="([^"]*)"', html)[1].split(",")
    assert set(codes) == {
        *Department.objects.values_list("short_code", flat=True),
        "GEN",
        "GENERAL",
    }


def test_a_problem_card_disables_save(client, sport_admin):
    client.force_login(sport_admin)

    response = client.post(
        "/console/players/scan/check/",
        {"cards": json.dumps([scanned(), scanned(year="")]), "gender": "M"},
    )

    assert re.search(r'<button type="submit"[^>]*disabled', response.content.decode())


def test_saving_a_batch_redirects_with_what_happened(client, sport_admin):
    client.force_login(sport_admin)
    cards = [scanned(), scanned(roll="TU3F2425002", year="2025-2026")]

    response = post_cards(client, "/console/players/scan/", cards, gender="F")

    assert response.redirect_chain[-1][0] == "/console/players/"
    assert [str(m) for m in response.context["messages"]] == [
        "Added 2 players, 1 confirmed by ID scan. 1 needs a College Admin to check the card."
    ]
    page = client.get("/console/players/?q=TU3F2425002").content.decode()
    assert "Card is for 2025-2026, not 2026-2027." in page  # the reason, on the player list


def test_tampered_cards_are_refused_not_crashed(client, sport_admin):
    client.force_login(sport_admin)

    for cards in (
        "not json",
        json.dumps({"a": 1}),
        json.dumps([{"text": 5, "barcode": "X"}]),
        json.dumps([{**scanned(), "name": 5}]),
        json.dumps([{**scanned(), "department": "M" * 11}]),
    ):
        response = client.post("/console/players/scan/", {"cards": cards, "gender": "M"})
        assert response.status_code == 200
        assert "The scanned cards couldn&#x27;t be read. Start again." in response.content.decode()
