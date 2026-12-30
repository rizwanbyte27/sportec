"""
Write operations for entries, players and rosters (ADR 0004: views stay thin,
services hold the rules). Every function:

1. takes the acting admin (`actor`, keyword-only and required, so a caller
   can't forget it) and checks their permission first (FR-12, FR-24),
2. runs inside a transaction,
3. locks the row whose count matters (SELECT ... FOR UPDATE), so two admins
   clicking at the same moment can't both pass a "room for one more" check,
4. calls the shared rule checks in apps.meet.rules,
5. turns a database IntegrityError (a race the checks didn't see) into the
   same kind of ValidationError the checks raise.
"""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.utils import timezone

from apps.accounts.permissions import (
    is_college_admin,
    require_admin,
    require_college_admin,
    require_event_permission,
)
from apps.meet import id_card, player_import
from apps.meet.models import Department, Event, Player, RosterEntry, RosterOverride, Team
from apps.meet.rules import check_roster_entry, check_team, event_is_completed

ROSTER_LOCKED = "This event is completed, so its rosters are locked."


def _override_reason(actor, event: Event, reason: str) -> str:
    """
    BR-16: '' while the event is open. Once it is completed only a College
    Admin may change a roster, and must say why; returns that reason.
    """
    if not event_is_completed(event):
        return ""
    if not is_college_admin(actor):
        raise PermissionDenied(ROSTER_LOCKED)
    reason = reason.strip()
    if not reason:
        raise ValidationError(
            {"reason": "This event is completed: give a reason for changing its roster."}
        )
    limit = RosterOverride._meta.get_field("reason").max_length
    if len(reason) > limit:
        raise ValidationError({"reason": f"Keep the reason to {limit} characters."})
    return reason


@transaction.atomic
def create_team(*, actor, event: Event, department: Department) -> Team:
    """Enter a department in an event; individual events get the next free entry number."""
    require_event_permission(actor, event)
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
def delete_team(*, actor, team: Team) -> None:
    """Withdraw an entry; its roster rows and group place go with it. Not once it has fixtures."""
    require_event_permission(actor, team.event)
    try:
        team.delete()
    except ProtectedError as exc:  # Match.home_team / away_team are PROTECT
        raise ValidationError(
            f"{team.label} has fixtures in {team.event}. Delete its fixtures first."
        ) from exc


@transaction.atomic
def add_player(
    *,
    actor,
    team: Team,
    player: Player,
    jersey_number: int | None = None,
    is_captain: bool = False,
    reason: str = "",
) -> RosterEntry:
    """
    Put a player on an entry's roster, enforcing BR-02..05, BR-24, BR-25, and
    BR-16: a completed event's roster changes only by a College Admin, with a
    `reason` recorded as a RosterOverride.
    """
    # Lock the team row so the squad-size count (BR-24) can't be raced.
    team = Team.objects.select_for_update().select_related("event", "department").get(pk=team.pk)
    require_event_permission(actor, team.event)
    reason = _override_reason(actor, team.event, reason)
    entry = RosterEntry(
        team=team,
        player=player,
        jersey_number=jersey_number,
        is_captain=is_captain,
        added_by=actor,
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
    if reason:
        RosterOverride.objects.create(
            team=team,
            player=player,
            action=RosterOverride.Action.ADDED,
            reason=reason,
            made_by=actor,
        )
    return entry


@transaction.atomic
def edit_roster_entry(
    *, actor, entry: RosterEntry, jersey_number: int | None, is_captain: bool
) -> RosterEntry:
    """
    P5-42: change the jersey number and captain of a player already on a roster, under the
    same rules as adding them (BR-05, one captain). Refused for everyone once the event is
    completed (BR-16): neither decides a medal, so there is nothing worth an override.
    """
    # The same lock as add_player, so two admins can't give out one number or two captains.
    team = (
        Team.objects.select_for_update().select_related("event", "department").get(pk=entry.team_id)
    )
    require_event_permission(actor, team.event)
    if event_is_completed(team.event):
        raise ValidationError(ROSTER_LOCKED)
    entry = RosterEntry.objects.select_related("player__department").filter(pk=entry.pk).first()
    if entry is None:
        raise ValidationError("That player was just taken off this roster. Refresh the page.")
    entry.team = team
    entry.jersey_number = jersey_number
    entry.is_captain = is_captain
    check_roster_entry(entry)
    entry.save(update_fields=["jersey_number", "is_captain"])
    return entry


@transaction.atomic
def remove_player(*, actor, entry: RosterEntry, reason: str = "") -> None:
    """Take a player off a roster; once the event is completed, see add_player (BR-16)."""
    require_event_permission(actor, entry.event)
    reason = _override_reason(actor, entry.event, reason)
    try:
        entry.delete()
    except ProtectedError as exc:  # BR-35: in a match's squad (competition, PROTECT)
        place = next(iter(exc.protected_objects))
        raise ValidationError(
            f"{entry.player.full_name} is in the squad for {place.match}: "
            "take them out of that squad first."
        ) from exc
    if reason:
        RosterOverride.objects.create(
            team=entry.team,
            player=entry.player,
            action=RosterOverride.Action.REMOVED,
            reason=reason,
            made_by=actor,
        )


@transaction.atomic
def confirm_eligibility(*, actor, player: Player) -> Player:
    """BR-25: record that a College Admin checked the player's active ERP and year status."""
    require_college_admin(actor)  # FR-24: player core details are College Admin only
    player.eligibility_confirmed = True
    player.eligibility_confirmed_by = actor
    player.eligibility_confirmed_at = timezone.now()
    player.save(
        update_fields=[
            "eligibility_confirmed",
            "eligibility_confirmed_by",
            "eligibility_confirmed_at",
        ]
    )
    return player


# ── Departments (FR-20, College Admin only) ──────────────────────────────────


def _save_department(department: Department, name: str, short_code: str) -> Department:
    department.name = name.strip()
    department.short_code = short_code.strip().upper()
    department.full_clean()  # name unique (any case), code format and uniqueness
    try:
        with transaction.atomic():  # savepoint: see add_player
            department.save()
    except IntegrityError as exc:  # another admin saved it since full_clean looked
        raise ValidationError(
            "A department with that name or code was just added. Refresh and check the list."
        ) from exc
    return department


@transaction.atomic
def create_department(*, actor, name: str, short_code: str) -> Department:
    require_college_admin(actor)
    return _save_department(Department(), name, short_code)


@transaction.atomic
def rename_department(*, actor, department: Department, name: str, short_code: str) -> Department:
    require_college_admin(actor)
    return _save_department(department, name, short_code)


@transaction.atomic
def delete_department(*, actor, department: Department) -> None:
    """Blocked while the department has teams or players (PROTECT foreign keys)."""
    require_college_admin(actor)
    try:
        department.delete()
    except ProtectedError as exc:
        raise ValidationError(
            f"{department.short_code} still has teams or players. Remove them first."
        ) from exc


# ── Players (FR-23 any admin creates; FR-24 College Admin edits/deletes) ─────

PLAYER_FIELDS = ("full_name", "roll_number", "department", "gender", "year")


def _apply_player_fields(player: Player, data: dict) -> Player:
    for field in PLAYER_FIELDS:
        setattr(player, field, data[field])
    player.full_name = player.full_name.strip()
    player.roll_number = player.roll_number.strip().upper()  # stored in capitals (BR-13)
    player.full_clean()  # also BR-02, BR-03: rules.check_player_change
    try:
        with transaction.atomic():  # savepoint: see add_player
            player.save()
    except IntegrityError as exc:  # another admin saved it since full_clean looked
        raise ValidationError(
            {"roll_number": "A player with this roll number was just added. Search for them."}
        ) from exc
    return player


@transaction.atomic
def create_player(*, actor, data: dict) -> Player:
    """A new player starts unconfirmed: a College Admin confirms eligibility (BR-25)."""
    require_admin(actor)
    return _apply_player_fields(Player(), data)


@transaction.atomic
def import_players(*, actor, text: str) -> int:
    """
    FR-50 (P5-33): add every new player in a pasted sheet, or none. The rows are
    sorted again here, inside the transaction, so a player another admin added
    since the preview is caught. Rows already added are skipped, so pasting the
    same sheet twice (or tapping twice) adds nothing more. New players start
    unconfirmed (BR-25). Returns how many were added.
    """
    require_college_admin(actor)
    sheet = player_import.preview(text)
    if sheet.too_many:
        raise ValidationError(f"Paste at most {player_import.MAX_ROWS} rows at a time.")
    if sheet.count(player_import.PROBLEM):
        raise ValidationError("Some rows have problems. Fix them and check again.")
    players = []
    for row in sheet.new_rows:
        player = Player(**row.data)
        player.full_clean(validate_unique=False)  # the preview checked roll numbers in one query
        players.append(player)
    try:
        with transaction.atomic():  # savepoint: see add_player
            Player.objects.bulk_create(players)
    except IntegrityError as exc:  # another admin added one of them since the check
        raise ValidationError(
            "Another admin just added one of these players. Check again to see which."
        ) from exc
    return len(players)


@transaction.atomic
def add_scanned_players(*, actor, cards: list[dict], gender: str) -> dict[str, int]:
    """
    FR-51, BR-56 (P5-34): save a batch of scanned ID cards, all or none. Any admin
    may scan. A clean card of this year confirms eligibility (for a new player, or an
    existing unconfirmed one); any other card adds the player unconfirmed, with the
    reason in `eligibility_note` for a College Admin. Cards are checked again here,
    so an unchanged batch sent twice adds nothing more. Returns how many were added,
    how many confirmed, and how many new players wait for a College Admin.
    """
    require_admin(actor)
    if len(cards) > id_card.MAX_CARDS:
        raise ValidationError(f"Scan at most {id_card.MAX_CARDS} cards at a time.")
    rows = id_card.check_batch(cards, gender)
    if any(row.status == id_card.PROBLEM for row in rows):
        raise ValidationError("Some cards have problems. Remove or rescan them.")
    if any(row.status == id_card.ASK for row in rows):
        raise ValidationError("Some cards still need a name or a department.")
    now = timezone.now()
    added, confirmed = [], 0
    for row in rows:
        card = row.card
        if row.status == id_card.NEW:
            player = Player(**card.data, gender=gender, eligibility_note=card.note)
            if card.confirm:
                player.eligibility_confirmed = True
                player.eligibility_confirmed_by = actor
                player.eligibility_confirmed_at = now
            player.full_clean(validate_unique=False)  # roll numbers were checked in one query
            added.append(player)
        elif row.status == id_card.CONFIRM:
            confirmed += Player.objects.filter(
                pk=row.player.pk, eligibility_confirmed=False
            ).update(
                eligibility_confirmed=True,
                eligibility_confirmed_by=actor,
                eligibility_confirmed_at=now,
                eligibility_note=card.note,
            )
    try:
        with transaction.atomic():  # savepoint: see add_player
            Player.objects.bulk_create(added)
    except IntegrityError as exc:  # another admin added one of them meanwhile
        raise ValidationError(
            "Another admin just added one of these students. Check the cards again."
        ) from exc
    confirmed += sum(player.eligibility_confirmed for player in added)
    waiting = sum(not player.eligibility_confirmed for player in added)
    return {"added": len(added), "confirmed": confirmed, "waiting": waiting}


@transaction.atomic
def update_player(*, actor, player: Player, data: dict) -> Player:
    """Department and gender are frozen while the player is on a roster (BR-02, BR-03)."""
    require_college_admin(actor)
    player = Player.objects.select_for_update().get(pk=player.pk)
    return _apply_player_fields(player, data)


@transaction.atomic
def delete_player(*, actor, player: Player) -> None:
    """Blocked while the player is on any roster (PROTECT foreign key)."""
    require_college_admin(actor)
    try:
        player.delete()
    except ProtectedError as exc:
        if player.roster_entries.exists():
            message = f"{player.full_name} is on a roster. Remove them from it first."
        else:  # BR-16: a late roster change named them; that record is kept
            message = f"{player.full_name} is named in a recorded roster change, so they are kept."
        raise ValidationError(message) from exc
