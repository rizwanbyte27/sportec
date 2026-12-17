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
and a barcode that holds the Student Id.
"""

import datetime
import re
from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.meet.models import Department, Gender, MeetInfo, Player, Year, roll_number_validator

# OCR confuses these; a card whose printed id differs from its barcode only by
# them was misread, not mismatched.
_LOOKALIKE = str.maketrans(
    {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "S": "5", "B": "8", "Z": "2"}
)

_SEP = r"[\s:;.,~_|-]*"  # OCR turns the colon into ";", "~~:", "|" and the like
_NAME = re.compile(rf"^\W*Name{_SEP}(?P<value>.+)$", re.I | re.M)
_ID = re.compile(rf"^\W*Student\s*[I1l|][dD]{_SEP}(?P<value>[A-Z0-9]{{3,20}})", re.I | re.M)
_CLASS = re.compile(
    rf"^\W*Class{_SEP}(?P<year>FE|SE|TE|BE)\s*[-–]?\s*[A-Z]?\s*[(\[{{]\s*(?P<dept>[A-Z&\s]+?)\s*[)\]}}]",
    re.I | re.M,
)
_YEAR = re.compile(rf"^\W*Year{_SEP}(?P<start>\d{{4}})\s*[-–]\s*(?P<end>\d{{4}})", re.I | re.M)

CONFIRMED_NOTE = "Confirmed by ID scan"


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


def _department(text: str, departments: dict[str, Department]) -> Department | None:
    code = re.sub(r"[^A-Z]", "", text.upper())  # "AI & DS" -> "AIDS"
    return departments.get(code)


def read_card(
    text: str, barcode: str, *, departments: dict[str, Department], year: tuple[int, int]
) -> Card:
    barcode = barcode.strip().upper()
    problems = []

    try:
        roll_number_validator(barcode)
    except ValidationError:
        problems.append("The barcode wasn't read. Scan the card again.")

    name = _NAME.search(text)
    full_name = (
        " ".join(re.sub(r"[^A-Za-z .'-]", " ", name["value"]).split()).title() if name else ""
    )
    if len(full_name) < 2:
        problems.append("The name wasn't read. Scan the card again.")

    klass = _CLASS.search(text)
    department = _department(klass["dept"], departments) if klass else None
    if klass is None:
        problems.append("The Class line (e.g. TE-B(COMP)) wasn't read. Scan the card again.")
    elif department is None:
        problems.append(
            f"The department “{klass['dept'].strip()}” isn't one of "
            f"{', '.join(sorted(departments))}."
        )

    card_year = _YEAR.search(text)
    if card_year is None:
        problems.append("The Year line wasn't read. Scan the card again.")

    if problems:
        return Card(data={}, problems=problems)

    data = {
        "full_name": full_name,
        "roll_number": barcode,  # the barcode, not the OCR'd text: it is read exactly or not at all
        "department": department,
        "year": Year(klass["year"].upper()),
    }
    reasons = []
    printed = _ID.search(text)
    if printed is None:
        reasons.append("Student Id line not read, so the barcode couldn't be checked")
    elif not same_id(printed["value"], barcode):
        reasons.append(
            f"Barcode {barcode} doesn't match the printed Student Id {printed['value'].upper()}"
        )
    shown = (int(card_year["start"]), int(card_year["end"]))
    if shown != year:
        reasons.append(f"Card is for {shown[0]}-{shown[1]}, not {year[0]}-{year[1]}")
    if reasons:
        return Card(data=data, problems=[], note=". ".join(reasons) + ".")
    return Card(data=data, problems=[], confirm=True, note=CONFIRMED_NOTE)


# ── A batch of cards ─────────────────────────────────────

MAX_CARDS = 50
NEW, CONFIRM, ALREADY, PROBLEM = "new", "confirm", "already", "problem"


@dataclass
class ScanRow:
    number: int  # 1-based, in scan order
    card: Card
    status: str = NEW
    problems: list[str] = field(default_factory=list)
    player: Player | None = None  # the existing player this card is for


def check_batch(cards: list[dict], gender: str) -> list[ScanRow]:
    """
    Sort a batch of scanned cards ({"text", "barcode"}) as FR-51 shows them:
    NEW (added, confirmed or not, BR-56), CONFIRM (an existing unconfirmed
    player this clean card confirms), ALREADY (nothing to do) or PROBLEM.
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
        if player is None or row.problems:
            continue
        row.player = player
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
