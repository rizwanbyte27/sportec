"""
P5-06: the database refuses impossible matches by itself (DATABASE.md §3).

These tests write rows directly, bypassing services, to prove the CHECK and
UNIQUE constraints hold even if application code has a bug.
"""

import pytest
from django.db import IntegrityError
from django.db.models import ProtectedError

from apps.competition.models import Group, GroupEntry, Match
from apps.meet import services
from apps.meet.tests.factories import department, event

pytestmark = pytest.mark.django_db

Stage, Status, ResultType = Match.Stage, Match.Status, Match.ResultType


@pytest.fixture
def football():
    return event("football")


@pytest.fixture
def teams(college_admin, football):
    """COMP and MECH entries in Football (Men)."""
    return [
        services.create_team(actor=college_admin, event=football, department=department(code))
        for code in ("COMP", "MECH")
    ]


@pytest.fixture
def group_a(football):
    return Group.objects.create(event=football, name="A")


def make(football, teams, group=None, **fields) -> Match:
    home, away = teams
    values = {
        "event": football,
        "stage": Stage.GROUP if group else Stage.FINAL,
        "group": group,
        "home_team": home,
        "away_team": away,
    }
    return Match.objects.create(**(values | fields))


# ── Valid rows are accepted ────────────────────────────


def test_scheduled_group_match(football, teams, group_a):
    match = make(football, teams, group_a)

    assert (match.status, match.home_score, match.result_type) == (
        Status.SCHEDULED,
        0,
        ResultType.PLAYED,
    )
    assert str(match) == "COMP v MECH – Football (Men)"


def test_completed_group_match_may_be_a_draw(football, teams, group_a):
    make(football, teams, group_a, status=Status.COMPLETED, home_score=1, away_score=1)


def test_completed_final_with_winner_and_shootout_score(football, teams):
    home, _ = teams
    match = make(
        football,
        teams,
        status=Status.COMPLETED,
        winner=home,
        decided_by=Match.DecidedBy.PENALTIES,
        home_tiebreak=4,
        away_tiebreak=3,
    )

    assert match.is_knockout


def test_walkover_records_a_winner_without_a_score(football, teams, group_a):
    _, away = teams
    make(
        football,
        teams,
        group_a,
        status=Status.COMPLETED,
        result_type=ResultType.WALKOVER,
        winner=away,
    )


# ── Impossible rows are refused ────────────────────────


# Each row breaks exactly one CHECK. "group" is filled in for group-stage rows.
BAD_MATCHES = {
    "same team twice": {"away_team": "HOME"},
    "knockout with a group": {"stage": Stage.FINAL, "group": "A"},
    "group stage without a group": {"stage": Stage.GROUP},
    "completed knockout without a winner": {"stage": Stage.SF, "status": Status.COMPLETED},
    "winner before completion": {"status": Status.LIVE, "winner": "HOME"},
    "walkover without a winner": {"status": Status.COMPLETED, "result_type": ResultType.WALKOVER},
    "eleven wickets": {"home_wickets": 11},
    "decider score for one side only": {"home_tiebreak": 4},
    "negative score": {"home_score": -1},
    "unknown status": {"status": "PAUSED"},
    "unknown stage": {"stage": "XX"},
}


@pytest.mark.parametrize("fields", BAD_MATCHES.values(), ids=BAD_MATCHES.keys())
def test_database_refuses(football, teams, group_a, fields):
    swap = {"HOME": teams[0], "A": group_a}
    fields = {key: swap.get(value, value) for key, value in fields.items()}

    with pytest.raises(IntegrityError):
        make(football, teams, **fields)


def test_winner_must_be_one_of_the_two_teams(college_admin, football, teams, group_a):
    outsider = services.create_team(
        actor=college_admin, event=football, department=department("CIVIL")
    )

    with pytest.raises(IntegrityError):
        make(football, teams, group_a, status=Status.COMPLETED, winner=outsider)


def test_group_names_are_unique_per_event(football, group_a):
    Group.objects.create(event=event("cricket"), name="A")  # another event: fine

    with pytest.raises(IntegrityError):
        Group.objects.create(event=football, name="A")


def test_a_team_is_in_one_group_at_most(football, teams, group_a):
    group_b = Group.objects.create(event=football, name="B")
    GroupEntry.objects.create(group=group_a, team=teams[0])

    with pytest.raises(IntegrityError):
        GroupEntry.objects.create(group=group_b, team=teams[0])


def test_a_team_with_matches_cannot_be_deleted(football, teams, group_a):
    """DATABASE.md §5: results are history (PROTECT)."""
    make(football, teams, group_a)

    with pytest.raises(ProtectedError):
        teams[0].delete()
