"""
Database constraints are the last line of defence (DATABASE.md §4): these
tests write straight to the database with .create()/.save(), skipping Django
validation, and expect PostgreSQL itself to refuse bad rows.
"""

import pytest
from django.db import DataError, IntegrityError

from apps.meet.models import Department, Event, Gender, MeetInfo, Sport, StatType

pytestmark = pytest.mark.django_db


@pytest.fixture
def football():
    return Sport.objects.get(code="football")


# ── Sport ─────────────────────────────────────────────


def test_sport_category_must_be_indoor_or_outdoor():
    with pytest.raises(IntegrityError):
        Sport.objects.create(code="hockey", name="Hockey", score_label="Goals", category="BEACH")


def test_sport_without_draws_cannot_award_draw_points():
    with pytest.raises(IntegrityError):
        Sport.objects.create(
            code="hockey", name="Hockey", score_label="Goals", allows_draw=False, draw_points=1
        )


def test_sport_win_cannot_be_worth_less_than_a_draw():
    with pytest.raises(IntegrityError):
        Sport.objects.create(
            code="hockey",
            name="Hockey",
            score_label="Goals",
            allows_draw=True,
            win_points=1,
            draw_points=2,
        )


# ── Event ─────────────────────────────────────────────


def _team_event(**fields):
    """Fields for a valid team event, so each test breaks exactly one rule."""
    return {"entry_kind": "TEAM", "squad_min": 9, "squad_max": 13, **fields}


def test_only_one_event_per_sport_gender_and_discipline(football):
    # Football (Men) already exists from the seed migration.
    with pytest.raises(IntegrityError):
        Event.objects.create(sport=football, gender=Gender.MEN, **_team_event())


def test_same_sport_and_gender_allowed_with_another_discipline(football):
    Event.objects.create(sport=football, gender=Gender.MEN, discipline="Futsal", **_team_event())


def test_event_gender_must_be_m_or_f(football):
    with pytest.raises(IntegrityError):
        Event.objects.create(sport=football, gender="X", discipline="X", **_team_event())


@pytest.mark.parametrize(
    ("fields", "why"),
    [
        ({"entry_kind": "SINGLES", "squad_min": 1, "squad_max": 2}, "singles with 2 players"),
        ({"entry_kind": "DOUBLES", "squad_min": 1, "squad_max": 2}, "doubles with 1 player"),
        ({"entry_kind": "TEAM", "squad_min": 1, "squad_max": 5}, "a one-player team"),
        ({"entry_kind": "TEAM", "squad_min": 9, "squad_max": 7}, "max below min"),
        (
            {
                "entry_kind": "TEAM",
                "squad_min": 9,
                "squad_max": 13,
                "max_entries_per_department": 2,
            },
            "two teams from one department",
        ),
        (
            {
                "entry_kind": "SINGLES",
                "squad_min": 1,
                "squad_max": 1,
                "max_entries_per_department": 0,
            },
            "no entries allowed",
        ),
        (
            {"entry_kind": "TEAM", "squad_min": 9, "squad_max": 13, "format": "ROUND_ROBIN"},
            "unknown format",
        ),
        ({"entry_kind": "TRIOS", "squad_min": 3, "squad_max": 3}, "unknown entry kind"),
    ],
)
def test_invalid_event_shapes_are_rejected(football, fields, why):
    with pytest.raises(IntegrityError):
        Event.objects.create(sport=football, gender=Gender.WOMEN, discipline=why[:20], **fields)


@pytest.mark.parametrize("qualifiers", [0, 3])
def test_event_qualifiers_must_be_one_or_two(football, qualifiers):
    event = Event.objects.get(sport=football, gender=Gender.MEN)
    event.qualifiers_per_group = qualifiers

    with pytest.raises(IntegrityError):
        event.save()


# ── StatType ──────────────────────────────────────────


def test_stat_type_code_unique_within_a_sport(football):
    with pytest.raises(IntegrityError):
        StatType.objects.create(sport=football, code="GOAL", label="Another goal")


def test_same_stat_code_allowed_in_another_sport():
    throwball = Sport.objects.get(code="throwball")
    StatType.objects.create(
        sport=throwball, code="ACE", label="Ace"
    )  # ACE also exists in volleyball


@pytest.mark.parametrize(
    ("fields", "why"),
    [
        ({"effect_field": "NONE", "effect_amount": 2}, "stat-only type with a score effect"),
        ({"effect_field": "SCORE", "effect_amount": 0}, "scoring type that adds nothing"),
        ({"effect_field": "SCORE", "effect_amount": 7}, "more than a six"),
        ({"effect_field": "POINTS", "effect_amount": 1}, "unknown effect field"),
        ({"effect_side": "BOTH"}, "unknown side"),
        ({"player_rule": "SOMETIMES"}, "unknown player rule"),
        ({"value_min": 3, "value_max": 1}, "min above max"),
        ({"value_max": 1000}, "value above 999"),
    ],
)
def test_invalid_stat_types_are_rejected(football, fields, why):
    with pytest.raises(IntegrityError):
        StatType.objects.create(sport=football, code="NEW", label=why, **fields)


# ── Department ────────────────────────────────────────


# The 8 real departments are seeded, e.g. "Computer Engineering" (COMP).


def test_department_names_are_unique_ignoring_case():
    with pytest.raises(IntegrityError):
        Department.objects.create(name="computer engineering", short_code="CMPN")


def test_department_short_code_is_unique():
    with pytest.raises(IntegrityError):
        Department.objects.create(name="Computer Science", short_code="COMP")


def test_a_new_department_can_be_added():
    Department.objects.create(name="Biomedical Engineering", short_code="BIOM")

    assert Department.objects.count() == 9


@pytest.mark.parametrize("code", ["biom", "B", "TOOLONGCODE", "BI OM"])
def test_department_short_code_format(code):
    # Too long is refused by the varchar(8) column type (DataError) before the
    # CHECK constraint runs; the others by the CHECK (IntegrityError). Either
    # way the database itself rejects the row.
    with pytest.raises((IntegrityError, DataError)):
        Department.objects.create(name="Biomedical Engineering", short_code=code)


# ── MeetInfo ──────────────────────────────────────────


def test_second_meet_info_row_is_impossible():
    with pytest.raises(IntegrityError):
        MeetInfo.objects.create(id=2)


@pytest.mark.parametrize("field", ["outdoor_runner_up_points", "indoor_runner_up_points"])
def test_runner_up_cannot_earn_more_than_the_winner(field):
    info = MeetInfo.load()
    setattr(info, field, 6)  # more than either winner (5 outdoor, 3 indoor)

    with pytest.raises(IntegrityError):
        info.save()


def test_meet_cannot_end_before_it_starts():
    import datetime

    info = MeetInfo.load()
    info.start_date = datetime.date(2027, 1, 10)
    info.end_date = datetime.date(2027, 1, 9)

    with pytest.raises(IntegrityError):
        info.save()
