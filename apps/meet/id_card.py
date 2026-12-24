"""
P5-34 (FR-51, BR-56): make sense of one scanned Terna ID card.

The phone reads the card (its barcode, and the printed text by OCR) and sends
only that text here; the photo never leaves the phone. This module turns the
text into a player's fields and decides what the card proves. Read-only:
`services.add_scanned_players` saves.

A card prints, one per line (OCR may add noise, drop the colon or misread a
letter):
    Name        : RIZWAN KHAN
    Student Id  : TU3F2425135
    Class       : TE-B(COMP)
    Year        : 2026-2027
and a barcode that holds the Student Id. A first-year card says GEN instead of a
department, e.g. FE-A(GEN), so the admin picks it (BR-57).
"""

import datetime
import re
from collections import Counter
from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.meet.models import Department, Gender, MeetInfo, Player, Year, roll_number_validator

# OCR confuses these; a card whose printed id differs from its barcode only by
# them was misread, not mismatched.
_LOOKALIKE = str.maketrans(
    {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "S": "5", "B": "8", "Z": "2"}
)

# OCR turns the colon into almost anything ("+", "*", "!", "1", nothing at all) and
# garbles a label on a tilted card, so Class and Year are found by the shape of their
# value: nothing else on the card looks like "TE-B(COMP)" or "2026-2027".
_SEP = r"(?:[^A-Z0-9\n]*(?:[1il]\s+)?)"
_NAME = re.compile(rf"\bName\b{_SEP}(?P<value>[A-Z].*)$", re.I | re.M)
_ID = re.compile(rf"\bStudent\s*[I1l|][dD]{_SEP}(?P<value>[A-Z0-9]{{3,20}})", re.I | re.M)
_CLASS = re.compile(
    r"(?:\bClass\b.{0,6}?\b(?P<year>[FSTB]E)\b(?P<rest>.*)"
    r"|\b(?P<bare_year>[FSTB]E)\s*[-–—]\s*[A-Z]?(?P<bare_rest>\s*[(\[{].*))$",
    re.I | re.M,
)
_BRACKETS = re.compile(r"[(\[{]\s*(?P<dept>[A-Z&\s]+?)\s*[)\]}]", re.I)
_YEAR = re.compile(r"(?<!\d)(?P<start>20\d{2})\s*\W\s*(?P<end>20\d{2})(?!\d)")

GENERAL = ("GEN", "GENERAL")
CONFIRMED_NOTE = "Confirmed by ID scan"
PICKED_NOTE = "First-year card (GEN): department picked by hand."
NOTE_MAX = Player._meta.get_field("eligibility_note").max_length


def academic_year(today: datetime.date | None = None) -> tuple[int, int]:
    """
    The academic year of the meet (June to May): a meet in January 2027 is in
    2026-2027. Taken from the meet's start date, else from today.
    """
    start = MeetInfo.objects.filter(pk=1).values_list("start_date", flat=True).first()
    day = start or today or timezone.localdate()
    first = day.year if day.month >= 6 else day.year - 1
    return first, first + 1


def same_id(printed: str, barcode: str) -> bool:
    return printed.upper().translate(_LOOKALIKE) == barcode.upper().translate(_LOOKALIKE)


@dataclass
class Card:
    """What one card says, and what it proves (BR-56)."""

    data: dict  # full_name, roll_number, department, year; empty when unusable
    problems: list[str]  # the card can't be used: scan it again
    confirm: bool = False  # barcode matches and the card is of this year
    note: str = ""  # CONFIRMED_NOTE, or why a College Admin must check
    # What the admin must fill in (BR-57): the data holds "" or None for it until then.
    ask_name: bool = False
    ask_department: bool = False
    first_year: bool = False  # a first-year card, which prints GEN for the department
    check_name: bool = False  # the reads disagreed about the name


def _letters(text: str) -> str:
    return re.sub(r"[^A-Z]", "", text.upper())


def _department_code(rest: str, codes: list[str]) -> str:
    """
    The department in the rest of a Class line, e.g. "-B(COMP)". The brackets decide
    ("AI & DS" -> "AIDS"); when one of them was misread ("-BICOMP)"), a line that ends
    in a known code still counts. "" when there is nothing to go by.
    """
    if brackets := _BRACKETS.search(rest):
        return _letters(brackets["dept"])
    letters = _letters(rest)
    return next((c for c in sorted(codes, key=len, reverse=True) if letters.endswith(c)), "")


def _clean_name(text: str) -> str:
    return " ".join(re.sub(r"[^A-Za-z .'-]", " ", text).split()).title()


def _most_read(values: list) -> tuple:
    """The value most reads agree on (the first one on a tie), and how many said it."""
    return Counter(values).most_common(1)[0] if values else (None, 0)


def read_card(
    text: str,
    barcode: str,
    *,
    departments: dict[str, Department],
    year: tuple[int, int],
    typed_name: str = "",
    picked_department: str = "",
) -> Card:
    """
    `text` holds the lines of one or more reads of the same card: each field takes the
    value most reads agree on. `typed_name` and `picked_department` (a short code) are
    what the admin filled in for this card (BR-57).
    """
    barcode = barcode.strip().upper()
    problems = []

    try:
        roll_number_validator(barcode)
    except ValidationError:
        problems.append("The barcode wasn't read. Scan the card again.")

    names = [name for m in _NAME.finditer(text) if len(name := _clean_name(m["value"])) >= 2]
    full_name, agreed = _most_read(names)
    typed_name = " ".join(typed_name.split())
    full_name = typed_name or full_name or ""

    known = [*departments, *GENERAL]
    classes = [
        ((m["year"] or m["bare_year"]).upper(), code)
        for m in _CLASS.finditer(text)
        if (code := _department_code(m["rest"] or m["bare_rest"], known))
    ]
    usable = [c for c in classes if c[1] in known]  # a good read beats a garbled one
    klass, _ = _most_read(usable or classes)
    department, general = None, False
    if klass is None:
        problems.append("The Class line (e.g. TE-B(COMP)) wasn't read. Scan the card again.")
    elif klass[1] in GENERAL and klass[0] == Year.FE:
        general = True
        department = departments.get(picked_department.upper())
    elif klass[1] in GENERAL:
        problems.append(f"Only first-year cards say {klass[1]}, but this one says {klass[0]}.")
    elif klass[1] not in departments:
        problems.append(
            f"The department “{klass[1]}” isn't one of {', '.join(sorted(departments))}."
        )
    else:
        department = departments[klass[1]]

    years = [(int(m["start"]), int(m["end"])) for m in _YEAR.finditer(text)]
    shown, _ = _most_read([y for y in years if y[1] == y[0] + 1])  # else a digit was misread
    if shown is None:
        problems.append("The Year line wasn't read. Scan the card again.")

    if problems:
        return Card(data={}, problems=problems)

    card = Card(
        data={
            "full_name": full_name,
            "roll_number": barcode,  # the barcode, not the OCR'd text: read exactly or not at all
            "department": department,
            "year": Year(klass[0]),
        },
        problems=[],
        ask_name=len(full_name) < 2,
        ask_department=general and department is None,
        first_year=general,
        check_name=not typed_name and agreed == 1 and len(names) > 1,
    )
    reasons = []
    # A piece of an id is a bad read, not another student's id.
    printed = [m["value"] for m in _ID.finditer(text) if len(m["value"]) == len(barcode)]
    if not printed:
        reasons.append("Student Id line not read, so the barcode couldn't be checked")
    elif not any(same_id(value, barcode) for value in printed):
        reasons.append(
            f"Barcode {barcode} doesn't match the printed Student Id {printed[0].upper()}"
        )
    if shown != year:
        reasons.append(f"Card is for {shown[0]}-{shown[1]}, not {year[0]}-{year[1]}")
    card.confirm = not reasons
    card.note = ". ".join(reasons) + "." if reasons else CONFIRMED_NOTE
    if general:
        card.note = f"{card.note.rstrip('.')}. {PICKED_NOTE}"
    card.note = card.note[:NOTE_MAX]
    return card


# ── A batch of cards ─────────────────────────────────────

MAX_CARDS = 50
NEW, CONFIRM, ALREADY, PROBLEM = "new", "confirm", "already", "problem"
ASK = "ask"  # usable once the admin fills in the name or the department


@dataclass
class ScanRow:
    number: int  # 1-based, in scan order
    card: Card
    status: str = NEW
    problems: list[str] = field(default_factory=list)
    player: Player | None = None  # the existing player this card is for


def check_batch(cards: list[dict], gender: str) -> list[ScanRow]:
    """
    Sort a batch of scanned cards ({"text", "barcode"}, and "name" or "department" when
    the admin filled them in) as FR-51 shows them:
    NEW (added, confirmed or not, BR-56), CONFIRM (an existing unconfirmed
    player this clean card confirms), ALREADY (nothing to do), ASK (a new player
    whose name or department the admin must fill in, BR-57) or PROBLEM.
    Reads the database, never writes.
    """
    departments = {d.short_code.upper(): d for d in Department.objects.all()}
    year = academic_year()
    rows = []
    for number, scanned in enumerate(cards, start=1):
        card = read_card(
            str(scanned.get("text", "")),
            str(scanned.get("barcode", "")),
            departments=departments,
            year=year,
            typed_name=str(scanned.get("name", "")),
            picked_department=str(scanned.get("department", "")),
        )
        rows.append(ScanRow(number=number, card=card, problems=list(card.problems)))

    usable = [row for row in rows if row.card.data]
    first: dict[str, int] = {}
    for row in usable:
        roll = row.card.data["roll_number"]
        if roll in first:
            row.problems.append(f"Card {first[roll]} is the same student.")
        else:
            first[roll] = row.number

    existing = Player.objects.select_related("department").in_bulk(
        [row.card.data["roll_number"] for row in usable], field_name="roll_number"
    )
    for row in usable:
        player = existing.get(row.card.data["roll_number"])
        if row.problems:
            continue
        if player is None:
            if row.card.ask_name or row.card.ask_department:
                row.status = ASK
            continue
        row.player = player
        if row.card.first_year:  # GEN says nothing about the department: keep the saved one
            row.card.data["department"] = player.department
            row.card.note = row.card.note.replace(f". {PICKED_NOTE}", "")
        if player.department_id != row.card.data["department"].pk:
            row.problems.append(
                f"Roll number {player.roll_number} belongs to {player.full_name} "
                f"({player.department.short_code}), but the card says "
                f"{row.card.data['department'].short_code}. Edit that player first."
            )
        elif row.card.confirm and not player.eligibility_confirmed:
            row.status = CONFIRM
        else:
            row.status = ALREADY
    for row in rows:
        if row.problems:
            row.status = PROBLEM
    if gender not in Gender.values:  # a tampered form; the page always sends one
        for row in rows:
            row.status = PROBLEM
            row.problems.append("Pick Men or Women for this batch.")
    return rows
