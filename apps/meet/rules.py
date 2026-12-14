"""
Business rules for entries and rosters (PRD BR-01..05, BR-16, BR-24, BR-25).

These functions are the single source of the rules: model clean() calls them
(so the Django admin and ModelForms check them) and the services call them
(so the console and tests check them). The database constraints in models.py
are the backstop for the rules that fit in one row.

Each failure raises ValidationError with a message an admin can act on,
keyed to the field that is wrong, e.g. {"player": "..."}.
"""

from collections.abc import Callable

from django.core.exceptions import ValidationError

from apps.meet.models import EntryKind, Player, RosterEntry, Team


def check_team(team: Team) -> None:
    """BR-01: one team per department in team events; up to the limit otherwise."""
    event = team.event
    if not event.is_active:
        raise ValidationError({"event": f"{event} is not being held this year."})

    # Most specific message first: "COMP already has a team" says more than
    # "at most 1 entry".
    others = Team.objects.filter(event=event, department=team.department).exclude(pk=team.pk)
    if event.entry_kind == EntryKind.TEAM and others.exists():
        raise ValidationError(
            {"department": f"{team.department.short_code} already has a team in {event}."}
        )

    limit = event.max_entries_per_department
    if team.entry_number > limit:
        noun = "entry" if limit == 1 else "entries"
        raise ValidationError(
            {"entry_number": f"{event} allows at most {limit} {noun} per department."}
        )

    if others.filter(entry_number=team.entry_number).exists():
        raise ValidationError(
            {
                "entry_number": f"{team.department.short_code} already has entry "
                f"{team.entry_number} in {event}."
            }
        )


def check_roster_entry(entry: RosterEntry) -> None:
    """BR-02..05, BR-24, BR-25 for one player joining one entry."""
    team, player = entry.team, entry.player
    event = team.event
    errors: dict[str, str] = {}

    # BR-25: rulebook eligibility (active ERP, not a year-drop student).
    if not player.eligibility_confirmed:
        errors["player"] = (
            f"{player.full_name}'s eligibility isn't confirmed yet (active ERP, not year-drop). "
            "Confirm it on the player's page first."
        )
    # BR-02: own department only.
    elif player.department_id != team.department_id:
        errors["player"] = (
            f"{player.full_name} is in {player.department.short_code}; "
            f"this entry is {team.department.short_code}'s."
        )
    # BR-03: gender must match the event.
    elif player.gender != event.gender:
        errors["player"] = f"{event} is a {event.get_gender_display().lower()}'s event."
    else:
        # BR-04: at most one entry per player per event.
        clash = (
            RosterEntry.objects.filter(event=event, player=player)
            .exclude(pk=entry.pk)
            .select_related("team__department")
            .first()
        )
        if clash:
            errors["player"] = (
                f"{player.full_name} already plays for {clash.team.label} in {event}."
            )

    # BR-24: squad size.
    current = team.roster.exclude(pk=entry.pk).count() if team.pk else 0
    if current >= event.squad_max:
        errors.setdefault(
            "team",
            f"{team.label}'s roster is full: {event} allows {event.squad_max} "
            f"player{'s' if event.squad_max != 1 else ''}.",
        )

    # BR-05: unique jersey number within the entry.
    if entry.jersey_number is not None:
        taken = (
            team.roster.filter(jersey_number=entry.jersey_number)
            .exclude(pk=entry.pk)
            .select_related("player")
            .first()
        )
        if taken:
            errors["jersey_number"] = (
                f"Jersey {entry.jersey_number} is already used by {taken.player.full_name}."
            )

    # Captains exist only in team events, and only one per entry.
    if entry.is_captain:
        if event.entry_kind != EntryKind.TEAM:
            errors["is_captain"] = f"{event} is not a team event, so it has no captain."
        elif team.roster.filter(is_captain=True).exclude(pk=entry.pk).exists():
            errors["is_captain"] = f"{team.label} already has a captain."

    if errors:
        raise ValidationError(errors)


def check_player_change(player: Player) -> None:
    """BR-02, BR-03: department and gender are frozen while the player is on a roster."""
    if not player.roster_entries.exists():
        return
    saved = Player.objects.get(pk=player.pk)
    changed = []
    if player.department_id != saved.department_id:
        changed.append("department")
    if player.gender != saved.gender:
        changed.append("gender")
    if changed:
        raise ValidationError(
            {
                field: f"{saved.full_name} is on a roster, so their {field} can't change. "
                "Remove them from their rosters first."
                for field in changed
            }
        )


def roster_is_complete(team: Team) -> bool:
    """BR-24: an entry below squad_min can't start a match (shown as a warning)."""
    return team.roster.count() >= team.event.squad_min


# ── Roster lock (BR-16) ──────────────────────────────────────────────────────
# Whether an event is completed is known only by the competition app (its final,
# or its league table), and `meet` must not import `competition` (ARCHITECTURE §3).
# So meet defines the question and competition plugs in the answer at startup
# (CompetitionConfig.ready). Until then, no event counts as completed.


def _never_completed(event) -> bool:
    return False


_completion_check: Callable = _never_completed


def register_completion_check(check: Callable) -> None:
    global _completion_check
    _completion_check = check


def event_is_completed(event) -> bool:
    return _completion_check(event)
