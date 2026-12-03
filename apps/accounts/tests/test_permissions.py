"""
Per-event permissions: FR-11..13, FR-22, FR-24, FR-25; acceptance criterion 2.

Three layers are tested: the EventAssignment table, the can_/require_ rule
functions, and the services, which must refuse an unauthorised actor *before*
writing anything.
"""

import pytest
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError

from apps.accounts.models import EventAssignment, Role, User
from apps.accounts.permissions import (
    can_manage_event,
    is_college_admin,
    require_college_admin,
    require_event_permission,
)
from apps.meet import services
from apps.meet.models import RosterEntry, Team
from apps.meet.tests.factories import PlayerFactory, department, event

pytestmark = pytest.mark.django_db


@pytest.fixture
def football():
    return event("football")


@pytest.fixture
def cricket():
    return event("cricket")


@pytest.fixture
def football_admin(sport_admin, football):
    """A Sport Admin assigned to Football (Men) only."""
    EventAssignment.objects.create(user=sport_admin, event=football)
    return sport_admin


# ── EventAssignment table ──────────────────────────────


def test_same_assignment_twice_is_refused_by_the_database(football_admin, football):
    with pytest.raises(IntegrityError):
        EventAssignment.objects.create(user=football_admin, event=football)


def test_deleting_a_user_deletes_their_assignments(football_admin):
    football_admin.delete()

    assert not EventAssignment.objects.exists()


def test_a_sport_admin_can_manage_several_events(football_admin, football, cricket):
    EventAssignment.objects.create(user=football_admin, event=cricket)

    assert can_manage_event(football_admin, football)
    assert can_manage_event(football_admin, cricket)


# ── Only College Admins reach the Django admin (API_SPEC 5.6) ──


@pytest.mark.parametrize("flags", [{"is_staff": True}, {"is_superuser": True}])
def test_database_refuses_a_sport_admin_with_staff_access(flags):
    with pytest.raises(IntegrityError):
        User.objects.create(email="x@terna.ac.in", full_name="X", role=Role.SPORT_ADMIN, **flags)


def test_full_clean_explains_the_staff_rule():
    """The admin form runs full_clean, so a College Admin sees a message, not a 500."""
    user = User(email="x@terna.ac.in", full_name="X", role=Role.SPORT_ADMIN, is_staff=True)
    user.set_unusable_password()

    with pytest.raises(ValidationError, match="Only College Admins can have staff"):
        user.full_clean()


def test_college_admin_may_be_staff():
    user = User.objects.create(
        email="x@terna.ac.in", full_name="X", role=Role.COLLEGE_ADMIN, is_staff=True
    )

    assert user.is_staff


# ── can_manage_event / require_event_permission ────────


def test_college_admin_manages_every_event(college_admin, football, cricket):
    assert can_manage_event(college_admin, football)
    assert can_manage_event(college_admin, cricket)


def test_sport_admin_manages_only_assigned_events(football_admin, football, cricket):
    assert can_manage_event(football_admin, football)
    assert not can_manage_event(football_admin, cricket)


def test_sport_admin_without_assignments_manages_nothing(sport_admin, football):
    assert not can_manage_event(sport_admin, football)


def test_assignment_of_another_admin_does_not_count(football_admin, football):
    other = User.objects.create_user("other@terna.ac.in", "s3cure-pass!", full_name="Other")

    assert not can_manage_event(other, football)


@pytest.mark.parametrize("who", ["college_admin", "football_admin"])
def test_disabled_admin_manages_nothing(request, who, football):
    user = request.getfixturevalue(who)
    user.is_active = False
    user.save()

    assert not can_manage_event(user, football)


@pytest.mark.parametrize("user", [None, AnonymousUser()])
def test_visitor_manages_nothing(user, football):
    assert not can_manage_event(user, football)
    assert not is_college_admin(user)


def test_require_event_permission_names_the_event(football_admin, cricket):
    with pytest.raises(PermissionDenied, match=r"You don't manage Cricket \(Men\)\."):
        require_event_permission(football_admin, cricket)


def test_require_college_admin(college_admin, sport_admin):
    require_college_admin(college_admin)  # no exception

    with pytest.raises(PermissionDenied, match="College Admin"):
        require_college_admin(sport_admin)


# ── Services enforce it (FR-12: "enforced by the backend") ──


def test_sport_admin_runs_their_own_event(football_admin, football):
    team = services.create_team(actor=football_admin, event=football, department=department("COMP"))
    entry = services.add_player(actor=football_admin, team=team, player=PlayerFactory())

    assert entry.added_by == football_admin
    services.remove_player(actor=football_admin, entry=entry)
    assert not RosterEntry.objects.exists()


def test_sport_admin_cannot_enter_a_team_in_another_event(football_admin, cricket):
    with pytest.raises(PermissionDenied):
        services.create_team(actor=football_admin, event=cricket, department=department("COMP"))

    assert not Team.objects.exists()


def test_sport_admin_cannot_edit_another_events_roster(college_admin, football_admin, cricket):
    team = services.create_team(actor=college_admin, event=cricket, department=department("COMP"))
    entry = services.add_player(actor=college_admin, team=team, player=PlayerFactory())

    with pytest.raises(PermissionDenied):
        services.add_player(actor=football_admin, team=team, player=PlayerFactory())
    with pytest.raises(PermissionDenied):
        services.remove_player(actor=football_admin, entry=entry)

    assert list(team.roster.all()) == [entry]


def test_disabled_admin_cannot_use_the_services(college_admin, football):
    college_admin.is_active = False
    college_admin.save()

    with pytest.raises(PermissionDenied):
        services.create_team(actor=college_admin, event=football, department=department("COMP"))


def test_only_college_admin_confirms_eligibility(college_admin, football_admin):
    player = PlayerFactory(eligibility_confirmed=False, eligibility_confirmed_at=None)

    with pytest.raises(PermissionDenied):
        services.confirm_eligibility(actor=football_admin, player=player)
    player.refresh_from_db()
    assert not player.eligibility_confirmed

    services.confirm_eligibility(actor=college_admin, player=player)
    assert player.eligibility_confirmed_by == college_admin


def test_college_admin_assigns_events_on_the_user_admin_page(client, football_admin):
    superuser = User.objects.create_superuser("head@terna.ac.in", "s3cure-pass!", full_name="Head")
    client.force_login(superuser)

    response = client.get(f"/django-admin/accounts/user/{football_admin.pk}/change/")

    assert response.status_code == 200
    assert b"Managed events" in response.content
