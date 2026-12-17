"""
P5-33 (FR-50): read players pasted from a spreadsheet and sort every row into
new, already added or a problem. Read-only: `services.import_players` does the
saving, after running this again inside its transaction.

A row copied from Google Sheets or Excel arrives as tab-separated text; a typed
or CSV line may use commas instead. Columns, in order:
    Name, Roll number, Department code, Gender (M/F), Year (FE/SE/TE/BE)
"""

from dataclasses import dataclass, field

from django.core.exceptions import ValidationError

from apps.meet.models import Department, Gender, Player, Year, roll_number_validator

MAX_ROWS = 500
COLUMNS = ("Name", "Roll number", "Department", "Gender", "Year")
NAME_MAX = Player._meta.get_field("full_name").max_length

NEW, ALREADY, PROBLEM = "new", "already", "problem"

GENDERS = {"M": Gender.MEN, "MALE": Gender.MEN, "MEN": Gender.MEN, "BOY": Gender.MEN}
GENDERS |= {"F": Gender.WOMEN, "FEMALE": Gender.WOMEN, "WOMEN": Gender.WOMEN, "GIRL": Gender.WOMEN}
YEARS = {code: code for code in Year.values} | {
    "1": Year.FE,
    "2": Year.SE,
    "3": Year.TE,
    "4": Year.BE,
}


@dataclass
class Row:
    line: int  # 1-based line in the pasted text, so the admin can find it in the sheet
    cells: list[str]
    status: str = NEW
    problems: list[str] = field(default_factory=list)
    data: dict = field(default_factory=dict)  # the player's fields, when the row is usable


@dataclass
class Preview:
    rows: list[Row]
    too_many: bool = False

    def count(self, status: str) -> int:
        return sum(row.status == status for row in self.rows)

    @property
    def counts(self) -> dict[str, int]:  # for the template, which can't pass arguments
        return {status: self.count(status) for status in (NEW, ALREADY, PROBLEM)}

    @property
    def new_rows(self) -> list[Row]:
        return [row for row in self.rows if row.status == NEW]

    @property
    def can_add(self) -> bool:
        return not self.too_many and not self.count(PROBLEM) and bool(self.new_rows)


def _split(line: str) -> list[str]:
    cells = line.split("\t") if "\t" in line else line.split(",")
    return [cell.strip() for cell in cells]


def _is_header(cells: list[str]) -> bool:
    return bool(cells) and cells[0].strip().lower() in {
        "name",
        "full name",
        "player",
        "student name",
    }


def read_rows(text: str) -> list[Row]:
    """Non-empty lines as rows; a first line that names the columns is skipped."""
    rows = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        cells = _split(line)
        if not rows and _is_header(cells):
            continue
        rows.append(Row(line=number, cells=cells))
    return rows


def _check_cells(row: Row, departments: dict[str, Department]) -> None:
    cells = list(row.cells)
    while len(cells) > len(COLUMNS) and not cells[-1]:
        cells.pop()  # trailing empty cells from a wider sheet
    if len(cells) != len(COLUMNS):
        row.problems.append(
            f"Has {len(cells)} columns; needs {len(COLUMNS)}: {', '.join(COLUMNS)}."
        )
        return
    name, roll, dept, gender, year = cells
    name = " ".join(name.split())
    roll = roll.upper()
    if not name:
        row.problems.append("Name is missing.")
    elif len(name) > NAME_MAX:
        row.problems.append(f"Name is longer than {NAME_MAX} characters.")
    try:
        roll_number_validator(roll)
    except ValidationError:
        row.problems.append(
            f"Roll number “{roll}” must be 3–20 capital letters, digits, '/' or '-'."
            if roll
            else "Roll number is missing."
        )
    department = departments.get(dept.upper())
    if department is None:
        known = ", ".join(sorted(departments))
        row.problems.append(f"Department “{dept}” is not one of {known}.")
    if gender.upper() not in GENDERS:
        row.problems.append(f"Gender “{gender}” must be M or F.")
    if year.upper() not in YEARS:
        row.problems.append(f"Year “{year}” must be FE, SE, TE or BE.")
    if not row.problems:
        row.data = {
            "full_name": name,
            "roll_number": roll,
            "department": department,
            "gender": GENDERS[gender.upper()],
            "year": YEARS[year.upper()],
        }


def _same_player(player: Player, data: dict) -> bool:
    return (
        player.full_name.casefold() == data["full_name"].casefold()
        and player.department_id == data["department"].pk
        and player.gender == data["gender"]
        and player.year == data["year"]
    )


def preview(text: str) -> Preview:
    """Sort every pasted row. Reads the database, never writes."""
    rows = read_rows(text)
    if len(rows) > MAX_ROWS:
        return Preview(rows=[], too_many=True)
    departments = {d.short_code.upper(): d for d in Department.objects.all()}
    for row in rows:
        _check_cells(row, departments)

    usable = [row for row in rows if row.data]
    first_line: dict[str, int] = {}
    for row in usable:  # the same roll number twice in one paste
        roll = row.data["roll_number"]
        if roll in first_line:
            row.problems.append(f"Roll number {roll} is also on line {first_line[roll]}.")
        else:
            first_line[roll] = row.line

    existing = Player.objects.select_related("department").in_bulk(
        [row.data["roll_number"] for row in usable], field_name="roll_number"
    )
    for row in usable:
        player = existing.get(row.data["roll_number"])
        if player is None or row.problems:
            continue
        if _same_player(player, row.data):
            row.status = ALREADY
        else:
            row.problems.append(
                f"Roll number {player.roll_number} already belongs to {player.full_name} "
                f"({player.department.short_code}, {player.get_gender_display()}, {player.year}). "
                "Fix the roll number, or edit that player."
            )
    for row in rows:
        if row.problems:
            row.status = PROBLEM
    return Preview(rows=rows)
