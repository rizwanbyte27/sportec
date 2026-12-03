"""
Write operations for groups and fixtures (ADR 0004). Every function takes the
acting admin as `actor` and checks their event permission first (FR-12), then
the rules that span several rows, which database CHECKs can't see:

- groups exist only in "groups, then knockouts" events (BR-26);
- a group's entries belong to its event and to no other group;
- a fixture's entries belong to its event (BR-06), its stage fits the event's
  format (BR-26), and a group fixture is between two entries of that group,
  played at most once;
- a fixture can be changed or deleted only while it is scheduled;
- BR-11: once an event has groups, only each group's top N play its knockouts,
  and a later correction or decider can't push out an entry already drawn in;
- an event has one final, and league entries meet once.

An event in "groups, then knockouts" format with no groups at all (say only
four departments entered) goes straight to its knockouts.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import ProtectedError, Q

from apps.accounts.permissions import require_event_permission
from apps.meet.models import Event, Format, Team

from . import standings
from .models import DRAWABLE_STAGES, Group, GroupEntry, Match, Stage, TableDecider

KNOCKOUT_STAGES = [s for s in Stage.values if s not in DRAWABLE_STAGES]

# BR-26: which stages each format plays.
STAGES_BY_FORMAT = {
    Format.GROUPS_KNOCKOUT: [Stage.GROUP, *KNOCKOUT_STAGES],
    Format.LEAGUE: [Stage.LEAGUE],
    Format.KNOCKOUT: KNOCKOUT_STAGES,
}


def stages_for(event: Event) -> list[str]:
    return STAGES_BY_FORMAT[event.format]


# ── Groups (FR-26) ───────────────────────────────────────────────────────────


@transaction.atomic
def create_group(*, actor, event: Event, name: str) -> Group:
    require_event_permission(actor, event)
    if event.format != Format.GROUPS_KNOCKOUT:
        raise ValidationError(
            {
                "name": f"{event} is played as "
                f"{event.get_format_display().lower()}: it has no groups."
            }
        )
    if event.matches.filter(stage__in=KNOCKOUT_STAGES).exists():
        raise ValidationError({"name": f"{event} already has knockout fixtures."})
    group = Group(event=event, name=name.strip().upper())
    group.full_clean()  # unique name per event
    group.save()
    return group


@transaction.atomic
def delete_group(*, actor, group: Group) -> None:
    require_event_permission(actor, group.event)
    try:
        group.delete()
    except ProtectedError as exc:
        raise ValidationError(
            f"Group {group.name} has fixtures. Delete its fixtures first."
        ) from exc


@transaction.atomic
def set_group_entries(*, actor, group: Group, teams: list[Team]) -> None:
    """Make `teams` exactly the group's entries."""
    group = Group.objects.select_for_update().select_related("event").get(pk=group.pk)
    require_event_permission(actor, group.event)
    if group.matches.exists():
        raise ValidationError(
            {"teams": f"Group {group.name} already has fixtures, so its entries are fixed."}
        )
    errors = []
    for team in teams:
        if team.event_id != group.event_id:
            errors.append(f"{team.label} is not in {group.event}.")
        else:
            other = GroupEntry.objects.filter(team=team).exclude(group=group).first()
            if other:
                errors.append(f"{team.label} is already in Group {other.group.name}.")
    if errors:
        raise ValidationError({"teams": errors})

    group.entries.exclude(team__in=teams).delete()
    for team in teams:
        GroupEntry.objects.get_or_create(group=group, team=team)


# ── Fixtures (FR-27) ─────────────────────────────────────────────────────────


@transaction.atomic
def create_match(
    *,
    actor,
    event: Event,
    stage: str,
    home_team: Team,
    away_team: Team,
    group: Group | None = None,
    scheduled_at=None,
    venue: str = "",
) -> Match:
    require_event_permission(actor, event)
    # Lock the event so two admins can't both add the same group pairing.
    event = Event.objects.select_for_update().get(pk=event.pk)
    errors: dict[str, str] = {}

    if not event.is_active:
        errors["stage"] = f"{event} is not being held this year."
    elif stage not in stages_for(event):
        errors["stage"] = (
            f"{event} is played as {event.get_format_display().lower()}: "
            f"no {Stage(stage).label.lower()} matches."
        )

    for field, team in (("home_team", home_team), ("away_team", away_team)):
        if team.event_id != event.pk:
            errors[field] = f"{team.label} is not in {event}."

    if stage == Stage.GROUP and not errors:
        if group is None or group.event_id != event.pk:
            errors["group"] = "Pick one of this event's groups."
        else:
            members = set(group.entries.values_list("team_id", flat=True))
            picked = dict.fromkeys((home_team, away_team))  # MECH v MECH names MECH once
            outside = [t.label for t in picked if t.pk not in members]
            if outside:
                errors["group"] = f"{' and '.join(outside)} not in Group {group.name}."
            elif _pairing(group.matches, home_team, away_team):
                errors["away_team"] = (
                    f"{home_team.label} and {away_team.label} already play in Group {group.name}."
                )
    elif stage != Stage.GROUP:
        group = None  # only group-stage matches belong to a group

    if stage == Stage.LEAGUE and not errors and _pairing(event.matches, home_team, away_team):
        errors["away_team"] = f"{home_team.label} and {away_team.label} already meet in the league."
    if stage == Stage.FINAL and not errors and event.matches.filter(stage=Stage.FINAL).exists():
        errors["stage"] = f"{event} already has a final."
    if stage in KNOCKOUT_STAGES and not errors and event.groups.exists():
        tables: dict = {}
        for field, team in (("home_team", home_team), ("away_team", away_team)):
            problem = _not_qualified(event, team, tables)
            if problem:
                errors[field] = problem

    # Checked last so a pick that is wrong twice over reports both problems at once.
    if home_team == away_team:
        errors.setdefault("away_team", "Pick two different entries.")

    if errors:
        raise ValidationError(errors)

    return Match.objects.create(
        event=event,
        stage=stage,
        group=group,
        home_team=home_team,
        away_team=away_team,
        scheduled_at=scheduled_at,
        venue=venue.strip(),
        updated_by=actor,
    )


def _pairing(matches, home_team: Team, away_team: Team) -> bool:
    return matches.filter(
        Q(home_team=home_team, away_team=away_team) | Q(home_team=away_team, away_team=home_team)
    ).exists()


def ordinal(n: int) -> str:
    return {1: "1st", 2: "2nd", 3: "3rd"}.get(n, f"{n}th")


def _not_qualified(event: Event, team: Team, tables: dict) -> str | None:
    """BR-11: why `team` can't play a knockout match, or None if it qualified."""
    entry = GroupEntry.objects.filter(team=team).select_related("group").first()
    if entry is None:
        return f"{team.label} is in no group, so it can't play the knockouts."
    group = entry.group
    if group.pk not in tables:
        tables[group.pk] = standings.group_table(group)
    table, places = tables[group.pk], event.qualifiers_per_group
    if not table.finished:
        left = table.matches_left
        matches = "1 match" if left == 1 else f"{left} matches"
        return f"Group {group.name} isn't finished: {matches} to play."
    if table.needs_decider(places):
        return f"Group {group.name} is level on the qualifying line: record the decider first."
    if team not in table.top(places):
        return (
            f"{team.label} finished {ordinal(table.row_for(team).rank)} in Group {group.name}; "
            f"only the top {places} go through."
        )
    return None


def check_knockouts_still_qualify(event: Event) -> None:
    """
    BR-11 after the fact: a corrected group result or a new decider must not
    knock out an entry already drawn into a knockout. Call it inside the
    service's transaction, after saving, so raising undoes the change.
    """
    if not event.groups.exists():
        return
    tables: dict = {}
    knockouts = event.matches.filter(stage__in=KNOCKOUT_STAGES).select_related(
        "home_team__department", "home_team__event", "away_team__department", "away_team__event"
    )
    for match in knockouts:
        for team in (match.home_team, match.away_team):
            problem = _not_qualified(event, team, tables)
            if problem:
                raise ValidationError(
                    f"Not saved: {problem} But {team.label} already plays in the "
                    f"{match.get_stage_display()}. Delete that fixture first."
                )


# ── Table deciders (BR-28) ───────────────────────────────────────────────────


def decider_table(team: Team) -> tuple[standings.Table, tuple[int, ...]]:
    """The table `team` is ranked in, and the lines that matter on it."""
    event = team.event
    if event.format == Format.LEAGUE:
        return standings.league_table(event), standings.LEAGUE_LINES
    entry = GroupEntry.objects.filter(team=team).select_related("group__event__sport").first()
    if entry is None:
        raise ValidationError(f"{team.label} is in no group or league table.")
    return standings.group_table(entry.group), (event.qualifiers_per_group,)


def level_on_a_line(table: standings.Table, lines) -> list:
    """The rows level across one of `lines`: the tie a decider must settle."""
    for places in lines:
        level = table.level_across(places)
        if level:
            return level
    return []


@transaction.atomic
def record_table_decider(*, actor, teams: list[Team]) -> None:
    """BR-28: `teams` are the entries level on a line, in the order the decider put them."""
    if len(teams) < 2:
        raise ValidationError("A decider orders at least two entries.")
    event = Event.objects.select_for_update().get(pk=teams[0].event_id)
    require_event_permission(actor, event)
    table, lines = decider_table(teams[0])
    if not table.finished:
        raise ValidationError("Finish every match in the table before recording a decider.")
    level = {row.team.pk for row in level_on_a_line(table, lines)}
    if level != {team.pk for team in teams} or len(teams) != len(level):
        raise ValidationError("Those entries aren't level on a qualifying line. Reload the page.")
    for rank, team in enumerate(teams, start=1):
        TableDecider.objects.update_or_create(
            team=team, defaults={"rank_in_tie": rank, "recorded_by": actor}
        )
    check_knockouts_still_qualify(event)


def _require_scheduled(match: Match, action: str) -> None:
    if match.status != Match.Status.SCHEDULED:
        raise ValidationError(
            f"{match} is {match.get_status_display().lower()}, so it can't be {action}."
        )


@transaction.atomic
def reschedule_match(*, actor, match: Match, scheduled_at, venue: str) -> Match:
    match = Match.objects.select_for_update().select_related("event").get(pk=match.pk)
    require_event_permission(actor, match.event)
    _require_scheduled(match, "rescheduled")
    match.scheduled_at = scheduled_at
    match.venue = venue.strip()
    match.updated_by = actor
    match.save(update_fields=["scheduled_at", "venue", "updated_by", "updated_at"])
    return match


@transaction.atomic
def delete_match(*, actor, match: Match) -> None:
    match = Match.objects.select_for_update().select_related("event").get(pk=match.pk)
    require_event_permission(actor, match.event)
    _require_scheduled(match, "deleted")
    match.delete()
