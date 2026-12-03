"""P5-07: group and fixture services (BR-06, BR-26, FR-12, FR-26, FR-27)."""

from datetime import UTC, datetime

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from apps.accounts.models import EventAssignment
from apps.competition import services
from apps.competition.models import Group, GroupEntry, Match
from apps.meet import services as meet_services
from apps.meet.tests.factories import department, event

pytestmark = pytest.mark.django_db
Stage = Match.Stage


def make_entries(admin, ev, *codes):
    return [
        meet_services.create_team(actor=admin, event=ev, department=department(code))
        for code in codes
    ]


@pytest.fixture
def football():
    return event("football")  # groups, then knockouts


@pytest.fixture
def teams(college_admin, football):
    """COMP, MECH, CIVIL and IT entries in Football (Men)."""
    return make_entries(college_admin, football, "COMP", "MECH", "CIVIL", "IT")


@pytest.fixture
def group_a(college_admin, football, teams):
    """Group A holds COMP, MECH and CIVIL; IT is in no group."""
    group = services.create_group(actor=college_admin, event=football, name=" a ")
    services.set_group_entries(actor=college_admin, group=group, teams=teams[:3])
    return group


def errors_of(exc) -> dict:
    return exc.value.message_dict


# ── Groups ─────────────────────────────────────────────


def test_group_name_is_stored_in_capitals(group_a):
    assert group_a.name == "A"
    assert {e.team.label for e in group_a.entries.all()} == {"COMP", "MECH", "CIVIL"}


def test_group_names_are_unique_per_event(college_admin, football, group_a):
    with pytest.raises(ValidationError):
        services.create_group(actor=college_admin, event=football, name="A")


@pytest.mark.parametrize("sport_event", [("chess", ""), ("cricket", "F")])
def test_only_group_events_have_groups(college_admin, sport_event):
    sport, gender = sport_event
    ev = event(sport, gender=gender or "M")

    with pytest.raises(ValidationError, match="has no groups"):
        services.create_group(actor=college_admin, event=ev, name="A")


def test_set_entries_replaces_the_list(college_admin, group_a, teams):
    services.set_group_entries(actor=college_admin, group=group_a, teams=[teams[0], teams[3]])

    assert {e.team.label for e in group_a.entries.all()} == {"COMP", "IT"}


def test_entry_already_in_another_group_is_refused(college_admin, football, group_a, teams):
    group_b = services.create_group(actor=college_admin, event=football, name="B")

    with pytest.raises(ValidationError) as exc:
        services.set_group_entries(actor=college_admin, group=group_b, teams=[teams[0]])

    assert errors_of(exc)["teams"] == ["COMP is already in Group A."]
    assert not GroupEntry.objects.filter(group=group_b).exists()


def test_entry_from_another_event_is_refused(college_admin, group_a):
    (cricket_comp,) = make_entries(college_admin, event("cricket"), "COMP")

    with pytest.raises(ValidationError, match="not in Football"):
        services.set_group_entries(actor=college_admin, group=group_a, teams=[cricket_comp])


def test_entries_are_fixed_once_the_group_has_fixtures(college_admin, football, group_a, teams):
    services.create_match(
        actor=college_admin,
        event=football,
        stage=Stage.GROUP,
        group=group_a,
        home_team=teams[0],
        away_team=teams[1],
    )

    with pytest.raises(ValidationError, match="already has fixtures"):
        services.set_group_entries(actor=college_admin, group=group_a, teams=teams[:2])
    with pytest.raises(ValidationError, match="has fixtures"):
        services.delete_group(actor=college_admin, group=group_a)


# ── Fixtures ───────────────────────────────────────────


def test_create_a_group_fixture(college_admin, football, group_a, teams):
    kickoff = datetime(2027, 1, 15, 10, 0, tzinfo=UTC)

    match = services.create_match(
        actor=college_admin,
        event=football,
        stage=Stage.GROUP,
        group=group_a,
        home_team=teams[0],
        away_team=teams[1],
        scheduled_at=kickoff,
        venue=" Main ground ",
    )

    assert (match.scheduled_at, match.venue, match.updated_by) == (
        kickoff,
        "Main ground",
        college_admin,
    )


def test_a_pair_plays_once_per_group(college_admin, football, group_a, teams):
    services.create_match(
        actor=college_admin,
        event=football,
        stage=Stage.GROUP,
        group=group_a,
        home_team=teams[0],
        away_team=teams[1],
    )

    with pytest.raises(ValidationError) as exc:
        services.create_match(
            actor=college_admin,
            event=football,
            stage=Stage.GROUP,
            group=group_a,
            home_team=teams[1],  # reversed home/away is the same pairing
            away_team=teams[0],
        )

    assert "already play in Group A" in errors_of(exc)["away_team"][0]


def test_group_fixture_needs_both_entries_in_the_group(college_admin, football, group_a, teams):
    with pytest.raises(ValidationError) as exc:
        services.create_match(
            actor=college_admin,
            event=football,
            stage=Stage.GROUP,
            group=group_a,
            home_team=teams[0],
            away_team=teams[3],  # IT is in no group
        )

    assert errors_of(exc)["group"] == ["IT not in Group A."]


def test_group_fixture_needs_a_group(college_admin, football, teams):
    with pytest.raises(ValidationError) as exc:
        services.create_match(
            actor=college_admin,
            event=football,
            stage=Stage.GROUP,
            home_team=teams[0],
            away_team=teams[1],
        )

    assert "group" in errors_of(exc)


def test_entries_from_another_event_are_refused(college_admin, football, teams):
    (cricket_mech,) = make_entries(college_admin, event("cricket"), "MECH")

    with pytest.raises(ValidationError) as exc:
        services.create_match(
            actor=college_admin,
            event=football,
            stage=Stage.FINAL,
            home_team=teams[0],
            away_team=cricket_mech,
        )

    assert errors_of(exc)["away_team"] == ["MECH is not in Football (Men)."]


def test_same_entry_twice_is_refused(college_admin, football, teams):
    with pytest.raises(ValidationError) as exc:
        services.create_match(
            actor=college_admin,
            event=football,
            stage=Stage.FINAL,
            home_team=teams[0],
            away_team=teams[0],
        )

    assert errors_of(exc)["away_team"] == ["Pick two different entries."]


def test_same_entry_outside_the_group_reports_both_problems(
    college_admin, football, group_a, teams
):
    with pytest.raises(ValidationError) as exc:
        services.create_match(
            actor=college_admin,
            event=football,
            stage=Stage.GROUP,
            group=group_a,
            home_team=teams[3],  # IT v IT, and IT is in no group
            away_team=teams[3],
        )

    assert errors_of(exc) == {
        "group": ["IT not in Group A."],
        "away_team": ["Pick two different entries."],
    }


@pytest.mark.parametrize(
    ("sport", "gender", "stage", "allowed"),
    [
        ("football", "M", Stage.LEAGUE, False),
        ("football", "M", Stage.SF, True),
        ("cricket", "F", Stage.LEAGUE, True),  # girls' box cricket: league only
        ("cricket", "F", Stage.FINAL, False),
        ("chess", "M", Stage.QF, True),  # knockout only
        ("chess", "M", Stage.GROUP, False),
    ],
)
def test_stage_must_fit_the_event_format(college_admin, sport, gender, stage, allowed):
    ev = event(sport, gender=gender)
    home, away = make_entries(college_admin, ev, "COMP", "MECH")

    def create():
        return services.create_match(
            actor=college_admin, event=ev, stage=stage, home_team=home, away_team=away
        )

    if allowed:
        assert create().stage == stage
    else:
        with pytest.raises(ValidationError) as exc:
            create()
        assert "stage" in errors_of(exc)


def test_knockout_match_never_keeps_a_group(college_admin, football, group_a, teams):
    # BR-11 (P5-09): Group A must be played out before its top two meet in a final.
    for home, away in ((0, 1), (0, 2), (1, 2)):
        played = services.create_match(
            actor=college_admin,
            event=football,
            stage=Stage.GROUP,
            group=group_a,
            home_team=teams[home],
            away_team=teams[away],
        )
        Match.objects.filter(pk=played.pk).update(
            status=Match.Status.COMPLETED, home_score=1, winner=teams[home]
        )

    match = services.create_match(
        actor=college_admin,
        event=football,
        stage=Stage.FINAL,
        group=group_a,
        home_team=teams[0],
        away_team=teams[1],
    )

    assert match.group is None


def test_reschedule_and_delete_only_while_scheduled(college_admin, football, teams):
    match = services.create_match(
        actor=college_admin,
        event=football,
        stage=Stage.FINAL,
        home_team=teams[0],
        away_team=teams[1],
    )
    services.reschedule_match(actor=college_admin, match=match, scheduled_at=None, venue="Court 2")
    match.refresh_from_db()
    assert match.venue == "Court 2"

    Match.objects.filter(pk=match.pk).update(status=Match.Status.LIVE)
    with pytest.raises(ValidationError, match="is live, so it can't be rescheduled"):
        services.reschedule_match(actor=college_admin, match=match, scheduled_at=None, venue="")
    with pytest.raises(ValidationError, match="can't be deleted"):
        services.delete_match(actor=college_admin, match=match)


# ── Permissions ────────────────────────────────────────


def test_sport_admin_manages_only_their_event(sport_admin, college_admin, football, group_a, teams):
    cricket = event("cricket")
    EventAssignment.objects.create(user=sport_admin, event=cricket)

    with pytest.raises(PermissionDenied):
        services.create_group(actor=sport_admin, event=football, name="B")
    with pytest.raises(PermissionDenied):
        services.set_group_entries(actor=sport_admin, group=group_a, teams=[])
    with pytest.raises(PermissionDenied):
        services.create_match(
            actor=sport_admin,
            event=football,
            stage=Stage.FINAL,
            home_team=teams[0],
            away_team=teams[1],
        )

    assert Group.objects.count() == 1
    assert not Match.objects.exists()
