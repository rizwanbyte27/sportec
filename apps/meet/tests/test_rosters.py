"""
Entries, players and rosters: PRD BR-01..05, BR-13, BR-17, BR-24, BR-25.

Service tests check the friendly error (which field, what message); the
"database backstop" tests bypass the services to prove PostgreSQL itself
refuses the bad row.
"""

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError

from apps.meet import services
from apps.meet.models import Gender, Player, RosterEntry, Team
from apps.meet.rules import roster_is_complete
from apps.meet.tests.factories import PlayerFactory, department, event

pytestmark = pytest.mark.django_db


def errors_of(exc_info) -> dict:
    return exc_info.value.message_dict


@pytest.fixture
def admin(college_admin):
    """These tests are about the rules, not permissions: act as a College Admin."""
    return college_admin


@pytest.fixture
def football():
    return event("football")  # Football (Men): team event, squad 9..13


@pytest.fixture
def comp():
    return department("COMP")


@pytest.fixture
def comp_football(admin, football, comp):
    return services.create_team(actor=admin, event=football, department=comp)


# ── BR-01: entries per department ─────────────────────


def test_department_enters_a_team_event_once(admin, football, comp):
    team = services.create_team(actor=admin, event=football, department=comp)

    assert (team.entry_number, team.label) == (1, "COMP")
    with pytest.raises(ValidationError) as exc:
        services.create_team(actor=admin, event=football, department=comp)
    assert "already has a team" in errors_of(exc)["department"][0]


def test_individual_event_allows_four_entries_per_department(admin, comp):
    chess = event("chess")
    teams = [services.create_team(actor=admin, event=chess, department=comp) for _ in range(4)]

    assert [t.label for t in teams] == ["COMP 1", "COMP 2", "COMP 3", "COMP 4"]
    with pytest.raises(ValidationError) as exc:
        services.create_team(actor=admin, event=chess, department=comp)
    assert "at most 4 entries" in errors_of(exc)["entry_number"][0]


def test_entry_numbers_fill_gaps(admin, comp):
    chess = event("chess")
    first, second, third = (
        services.create_team(actor=admin, event=chess, department=comp) for _ in range(3)
    )
    second.delete()

    assert services.create_team(actor=admin, event=chess, department=comp).entry_number == 2


def test_inactive_event_cannot_take_entries(admin, football, comp):
    football.is_active = False
    football.save()

    with pytest.raises(ValidationError) as exc:
        services.create_team(actor=admin, event=football, department=comp)
    assert "not being held" in errors_of(exc)["event"][0]


def test_database_backstop_same_entry_number_twice(football, comp):
    Team.objects.create(event=football, department=comp, entry_number=1)

    with pytest.raises(IntegrityError):
        Team.objects.create(event=football, department=comp, entry_number=1)


# ── Adding players: the happy path ────────────────────


def test_add_players_with_jerseys_and_a_captain(admin, comp_football):
    captain = PlayerFactory(full_name="Rohan Verma")

    entry = services.add_player(
        actor=admin, team=comp_football, player=captain, jersey_number=10, is_captain=True
    )

    assert entry.event == comp_football.event  # BR-04 copy set from the team
    assert entry.is_captain


def test_roster_complete_only_at_the_rulebook_minimum(admin, comp_football):
    for n in range(8):
        services.add_player(
            actor=admin, team=comp_football, player=PlayerFactory(), jersey_number=n + 1
        )
    assert not roster_is_complete(comp_football)  # football needs 9 on the field

    services.add_player(actor=admin, team=comp_football, player=PlayerFactory(), jersey_number=9)
    assert roster_is_complete(comp_football)


# ── BR-25: eligibility ────────────────────────────────


def test_unconfirmed_player_is_refused(admin, comp_football):
    player = PlayerFactory(eligibility_confirmed=False, eligibility_confirmed_at=None)

    with pytest.raises(ValidationError) as exc:
        services.add_player(actor=admin, team=comp_football, player=player)
    assert "eligibility isn't confirmed" in errors_of(exc)["player"][0]


def test_confirm_eligibility_records_who_and_when(admin, comp_football):
    player = PlayerFactory(eligibility_confirmed=False, eligibility_confirmed_at=None)

    services.confirm_eligibility(actor=admin, player=player)

    player.refresh_from_db()
    assert player.eligibility_confirmed
    assert player.eligibility_confirmed_by == admin
    assert player.eligibility_confirmed_at is not None
    services.add_player(actor=admin, team=comp_football, player=player)  # now allowed


# ── BR-02 / BR-03: department and gender ──────────────


def test_player_from_another_department_is_refused(admin, comp_football):
    mech_player = PlayerFactory(full_name="Aditya K", department=department("MECH"))

    with pytest.raises(ValidationError) as exc:
        services.add_player(actor=admin, team=comp_football, player=mech_player)
    assert errors_of(exc)["player"] == ["Aditya K is in MECH; this entry is COMP's."]


def test_woman_cannot_join_a_mens_event(admin, comp_football):
    with pytest.raises(ValidationError) as exc:
        services.add_player(
            actor=admin, team=comp_football, player=PlayerFactory(gender=Gender.WOMEN)
        )
    assert "men's event" in errors_of(exc)["player"][0]


# ── BR-04: one entry per player per event ─────────────


def test_player_cannot_be_in_two_entries_of_the_same_event(admin, comp):
    singles = event("carrom", discipline="Singles")
    first = services.create_team(actor=admin, event=singles, department=comp)
    second = services.create_team(actor=admin, event=singles, department=comp)
    player = PlayerFactory(full_name="Harsh S")
    services.add_player(actor=admin, team=first, player=player)

    with pytest.raises(ValidationError) as exc:
        services.add_player(actor=admin, team=second, player=player)
    assert "already plays for COMP 1" in errors_of(exc)["player"][0]


def test_player_can_play_singles_and_doubles(admin, comp):
    # Different events, so BR-04 doesn't apply (BR-17: created once, reused).
    player = PlayerFactory()
    singles = services.create_team(
        actor=admin, event=event("carrom", discipline="Singles"), department=comp
    )
    doubles = services.create_team(
        actor=admin, event=event("carrom", discipline="Doubles"), department=comp
    )

    services.add_player(actor=admin, team=singles, player=player)
    services.add_player(actor=admin, team=doubles, player=player)

    assert player.roster_entries.count() == 2


def test_database_backstop_one_entry_per_event(comp_football):
    player = PlayerFactory()
    RosterEntry.objects.create(team=comp_football, player=player)
    other = Team.objects.create(event=comp_football.event, department=department("MECH"))

    with pytest.raises(IntegrityError):  # skips the rules entirely
        RosterEntry.objects.create(team=other, player=player)


# ── BR-24: squad size ─────────────────────────────────


def test_fourteenth_footballer_is_refused(admin, comp_football):
    for n in range(13):  # 9 + 4 subs
        services.add_player(
            actor=admin, team=comp_football, player=PlayerFactory(), jersey_number=n + 1
        )

    with pytest.raises(ValidationError) as exc:
        services.add_player(actor=admin, team=comp_football, player=PlayerFactory())
    assert "roster is full" in errors_of(exc)["team"][0]


@pytest.mark.parametrize(("discipline", "size"), [("Singles", 1), ("Doubles", 2)])
def test_carrom_entries_hold_exactly_their_size(admin, comp, discipline, size):
    entry = services.create_team(
        actor=admin, event=event("carrom", discipline=discipline), department=comp
    )
    for _ in range(size):
        services.add_player(actor=admin, team=entry, player=PlayerFactory())

    with pytest.raises(ValidationError):
        services.add_player(actor=admin, team=entry, player=PlayerFactory())
    assert roster_is_complete(entry)


# ── BR-05 and captains ────────────────────────────────


def test_jersey_number_unique_within_an_entry(admin, comp_football):
    services.add_player(
        actor=admin, team=comp_football, player=PlayerFactory(full_name="Rohan V"), jersey_number=10
    )

    with pytest.raises(ValidationError) as exc:
        services.add_player(
            actor=admin, team=comp_football, player=PlayerFactory(), jersey_number=10
        )
    assert errors_of(exc)["jersey_number"] == ["Jersey 10 is already used by Rohan V."]


def test_players_without_jerseys_are_allowed(admin, comp_football):
    services.add_player(actor=admin, team=comp_football, player=PlayerFactory())
    services.add_player(actor=admin, team=comp_football, player=PlayerFactory())

    assert comp_football.roster.count() == 2


def test_only_one_captain_per_entry(admin, comp_football):
    services.add_player(actor=admin, team=comp_football, player=PlayerFactory(), is_captain=True)

    with pytest.raises(ValidationError) as exc:
        services.add_player(
            actor=admin, team=comp_football, player=PlayerFactory(), is_captain=True
        )
    assert "already has a captain" in errors_of(exc)["is_captain"][0]


def test_singles_entries_have_no_captain(admin, comp):
    entry = services.create_team(actor=admin, event=event("chess"), department=comp)

    with pytest.raises(ValidationError) as exc:
        services.add_player(actor=admin, team=entry, player=PlayerFactory(), is_captain=True)
    assert "not a team event" in errors_of(exc)["is_captain"][0]


def test_database_backstop_one_captain(comp_football):
    RosterEntry.objects.create(team=comp_football, player=PlayerFactory(), is_captain=True)

    with pytest.raises(IntegrityError):
        RosterEntry.objects.create(team=comp_football, player=PlayerFactory(), is_captain=True)


# ── Admin path: model clean() runs the same rules ─────


def test_model_full_clean_enforces_the_same_rules(comp_football):
    entry = RosterEntry(team=comp_football, player=PlayerFactory(department=department("IT")))

    with pytest.raises(ValidationError) as exc:
        entry.full_clean()
    assert "this entry is COMP's" in errors_of(exc)["player"][0]


# ── BR-13: roll numbers ───────────────────────────────


def test_roll_number_is_stored_in_capitals():
    player = PlayerFactory(roll_number=" 21ce1015 ")

    assert player.roll_number == "21CE1015"


def test_roll_number_unique_whatever_the_case():
    PlayerFactory(roll_number="21CE1015")

    with pytest.raises(IntegrityError):
        PlayerFactory(roll_number="21ce1015")


def test_database_rejects_a_lowercase_roll_number_written_directly():
    player = PlayerFactory()

    with pytest.raises(IntegrityError):
        Player.objects.filter(pk=player.pk).update(roll_number="21ce9999")


def test_database_requires_a_date_for_confirmed_eligibility():
    player = PlayerFactory()

    with pytest.raises(IntegrityError):
        Player.objects.filter(pk=player.pk).update(eligibility_confirmed_at=None)


# ── P5-42: jersey and captain after adding ────────────


def on_roster(admin, team, **fields):
    player = PlayerFactory(department=team.department, gender=team.event.gender)
    return services.add_player(actor=admin, team=team, player=player, **fields)


def test_jersey_and_captain_can_change_after_adding(admin, comp_football):
    entry = on_roster(admin, comp_football, jersey_number=7)

    services.edit_roster_entry(actor=admin, entry=entry, jersey_number=10, is_captain=True)
    entry.refresh_from_db()
    assert (entry.jersey_number, entry.is_captain) == (10, True)

    # Saving the same values again, and clearing them, is fine too.
    services.edit_roster_entry(actor=admin, entry=entry, jersey_number=10, is_captain=True)
    services.edit_roster_entry(actor=admin, entry=entry, jersey_number=None, is_captain=False)
    entry.refresh_from_db()
    assert (entry.jersey_number, entry.is_captain) == (None, False)


def test_an_edit_cannot_take_a_used_jersey_or_add_a_second_captain(admin, comp_football):
    on_roster(admin, comp_football, jersey_number=7, is_captain=True)
    entry = on_roster(admin, comp_football, jersey_number=8)

    with pytest.raises(ValidationError) as exc:
        services.edit_roster_entry(actor=admin, entry=entry, jersey_number=7, is_captain=True)

    assert set(errors_of(exc)) == {"jersey_number", "is_captain"}
    entry.refresh_from_db()
    assert (entry.jersey_number, entry.is_captain) == (8, False)


def test_a_full_roster_can_still_be_edited(admin, comp_football):
    entries = [on_roster(admin, comp_football) for _ in range(comp_football.event.squad_max)]

    services.edit_roster_entry(actor=admin, entry=entries[0], jersey_number=1, is_captain=False)

    assert comp_football.roster.filter(jersey_number=1).count() == 1


def test_a_sport_admin_edits_only_their_own_events_rosters(admin, sport_admin, comp_football):
    entry = on_roster(admin, comp_football, jersey_number=7)

    with pytest.raises(PermissionDenied):
        services.edit_roster_entry(
            actor=sport_admin, entry=entry, jersey_number=9, is_captain=False
        )

    entry.refresh_from_db()
    assert entry.jersey_number == 7


def test_an_edit_of_a_removed_player_is_refused(admin, comp_football):
    entry = on_roster(admin, comp_football)
    stale = RosterEntry.objects.get(pk=entry.pk)
    services.remove_player(actor=admin, entry=entry)

    with pytest.raises(ValidationError, match="just taken off"):
        services.edit_roster_entry(actor=admin, entry=stale, jersey_number=1, is_captain=False)
