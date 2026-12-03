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


def test_only_one_event_per_sport_and_gender(football):
    # Football (Men) already exists from the seed migration.
    with pytest.raises(IntegrityError):
        Event.objects.create(sport=football, gender=Gender.MEN)


def test_event_gender_must_be_m_or_f(football):
    Event.objects.filter(sport=football).delete()
    with pytest.raises(IntegrityError):
        Event.objects.create(sport=football, gender="X")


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


def test_placement_points_must_not_increase_down_the_table():
    info = MeetInfo.load()
    info.points_third = 8  # more than 2nd place (7)

    with pytest.raises(IntegrityError):
        info.save()


def test_meet_cannot_end_before_it_starts():
    import datetime

    info = MeetInfo.load()
    info.start_date = datetime.date(2027, 1, 10)
    info.end_date = datetime.date(2027, 1, 9)

    with pytest.raises(IntegrityError):
        info.save()
