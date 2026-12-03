"""
Write operations for entries, players and rosters (ADR 0004: views stay thin,
services hold the rules). Every function:

1. runs inside a transaction,
2. locks the row whose count matters (SELECT ... FOR UPDATE), so two admins
   clicking at the same moment can't both pass a "room for one more" check,
3. calls the shared rule checks in apps.meet.rules,
4. turns a database IntegrityError (a race the checks didn't see) into the
   same kind of ValidationError the checks raise.

Permission checks (can_manage_event, FR-12) are added in P5-04.
"""

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.meet.models import Department, Event, Player, RosterEntry, Team
from apps.meet.rules import check_roster_entry, check_team


@transaction.atomic
def create_team(*, event: Event, department: Department) -> Team:
    """Enter a department in an event; individual events get the next free entry number."""
    # Lock the event row: concurrent creates for this event now queue up, so
    # they can't both pick the same entry number.
    event = Event.objects.select_for_update().get(pk=event.pk)
    taken = set(
        Team.objects.filter(event=event, department=department).values_list(
            "entry_number", flat=True
        )
    )
    number = next(n for n in range(1, len(taken) + 2) if n not in taken)

    team = Team(event=event, department=department, entry_number=number)
    check_team(team)
    try:
        team.save()
    except IntegrityError as exc:  # pragma: no cover - only reachable in a real race
        raise ValidationError(
            {
                "department": f"{department.short_code} was entered in {event} at the same moment. "
                "Refresh and check the list."
            }
        ) from exc
    return team


@transaction.atomic
def add_player(
    *,
    team: Team,
    player: Player,
    jersey_number: int | None = None,
    is_captain: bool = False,
    added_by=None,
) -> RosterEntry:
    """Put a player on an entry's roster, enforcing BR-02..05, BR-24, BR-25."""
    # Lock the team row so the squad-size count (BR-24) can't be raced.
    team = Team.objects.select_for_update().select_related("event", "department").get(pk=team.pk)
    entry = RosterEntry(
        team=team,
        player=player,
        jersey_number=jersey_number,
        is_captain=is_captain,
        added_by=added_by,
    )
    check_roster_entry(entry)
    try:
        with transaction.atomic():  # savepoint, so the outer transaction survives an IntegrityError
            entry.save()
    except IntegrityError as exc:
        raise ValidationError(
            {
                "player": f"{player.full_name} was just added elsewhere in {team.event}, or that "
                "jersey or captain was just taken. Refresh and try again."
            }
        ) from exc
    return entry


@transaction.atomic
def remove_player(*, entry: RosterEntry) -> None:
    """Take a player off a roster. (BR-16 roster lock is added with match data in Sprint 3.)"""
    entry.delete()


@transaction.atomic
def confirm_eligibility(*, player: Player, confirmed_by) -> Player:
    """BR-25: record that an admin checked the player's active ERP and year status."""
    player.eligibility_confirmed = True
    player.eligibility_confirmed_by = confirmed_by
    player.eligibility_confirmed_at = timezone.now()
    player.save(
        update_fields=[
            "eligibility_confirmed",
            "eligibility_confirmed_by",
            "eligibility_confirmed_at",
        ]
    )
    return player
