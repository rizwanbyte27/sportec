"""
P5-10: roster lock (BR-16). Once an event is completed (its final played, or
its league table settled), only a College Admin can change its rosters, with a
reason, recorded as a RosterOverride.

These live in competition's tests: completing an event needs matches.
"""

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from apps.accounts.models import EventAssignment
from apps.competition import awards, services, standings
from apps.competition.models import Match, TableDecider
from apps.meet import rules
from apps.meet import services as meet
from apps.meet.models import RosterEntry, RosterOverride
from apps.meet.tests.factories import PlayerFactory, department, event

pytestmark = pytest.mark.django_db
Stage, Status = Match.Stage, Match.Status


def entries(admin, ev, *codes):
    return [meet.create_team(actor=admin, event=ev, department=department(c)) for c in codes]


def play(admin, home, away, score, stage):
    match = services.create_match(
        actor=admin, event=home.event, stage=stage, home_team=home, away_team=away
    )
    winner = None if score[0] == score[1] else (home if score[0] > score[1] else away)
    Match.objects.filter(pk=match.pk).update(
        status=Status.COMPLETED, home_score=score[0], away_score=score[1], winner=winner
    )
    return match


@pytest.fixture
def football():
    return event("football")


@pytest.fixture
def finalists(college_admin, football):
    """COMP and MECH in Football (Men), COMP with one player; no final yet."""
    comp, mech = entries(college_admin, football, "COMP", "MECH")
    meet.add_player(actor=college_admin, team=comp, player=comp_player("Rahul"))
    return comp, mech


@pytest.fixture
def sport_admin_for(sport_admin, football):
    EventAssignment.objects.create(user=sport_admin, event=football)
    return sport_admin


def comp_player(name):
    return PlayerFactory(full_name=name, department=department("COMP"))


def finish_final(admin, comp, mech):
    play(admin, comp, mech, (2, 1), Stage.FINAL)


# ── When an event counts as completed ──────────────────


def test_a_completed_final_completes_the_event(college_admin, finalists, football):
    comp, mech = finalists
    final = services.create_match(
        actor=college_admin, event=football, stage=Stage.FINAL, home_team=comp, away_team=mech
    )
    assert not standings.event_is_completed(football)  # scheduled

    Match.objects.filter(pk=final.pk).update(status=Status.LIVE)
    assert not standings.event_is_completed(football)  # being played

    Match.objects.filter(pk=final.pk).update(status=Status.COMPLETED, winner=comp)
    assert standings.event_is_completed(football)


def test_a_league_completes_once_first_and_second_are_settled(college_admin):
    league = event("cricket", gender="F")
    comp, mech, it = entries(college_admin, league, "COMP", "MECH", "IT")
    play(college_admin, comp, it, (60, 40), Stage.LEAGUE)
    play(college_admin, mech, it, (60, 40), Stage.LEAGUE)
    play(college_admin, comp, mech, (50, 50), Stage.LEAGUE)  # COMP and MECH level on top

    assert not standings.event_is_completed(league)  # waits for the decider

    TableDecider.objects.create(team=mech, rank_in_tie=1)
    TableDecider.objects.create(team=comp, rank_in_tie=2)
    assert standings.event_is_completed(league)


def test_competition_plugs_its_answer_into_meet():
    # CompetitionConfig.ready() registers the check that meet asks (BR-16).
    assert rules._completion_check is standings.event_is_completed


def test_meet_alone_never_locks(monkeypatch, college_admin, finalists):
    comp, mech = finalists
    finish_final(college_admin, comp, mech)
    monkeypatch.setattr(rules, "_completion_check", rules._never_completed)

    assert not rules.event_is_completed(comp.event)


# ── Sport Admin: locked out once completed ─────────────


def test_sport_admin_changes_rosters_while_the_event_is_open(sport_admin_for, finalists):
    comp, _ = finalists

    entry = meet.add_player(actor=sport_admin_for, team=comp, player=comp_player("Aman"))
    meet.remove_player(actor=sport_admin_for, entry=entry)

    assert not RosterOverride.objects.exists()  # nothing to record while open


def test_sport_admin_cannot_change_a_completed_events_rosters(
    college_admin, sport_admin_for, finalists
):
    comp, mech = finalists
    finish_final(college_admin, comp, mech)
    on_roster = comp.roster.get()

    with pytest.raises(PermissionDenied, match="rosters are locked"):
        meet.add_player(actor=sport_admin_for, team=comp, player=comp_player("Late"))
    with pytest.raises(PermissionDenied, match="rosters are locked"):
        meet.remove_player(actor=sport_admin_for, entry=on_roster, reason="trying anyway")

    assert comp.roster.count() == 1
    assert not RosterOverride.objects.exists()


# ── College Admin: override with a reason, recorded ────


def test_college_admin_override_needs_a_reason(college_admin, finalists):
    comp, mech = finalists
    finish_final(college_admin, comp, mech)

    with pytest.raises(ValidationError) as exc:
        meet.add_player(actor=college_admin, team=comp, player=comp_player("Late"), reason="  ")

    assert "give a reason" in exc.value.message_dict["reason"][0]
    assert comp.roster.count() == 1


def test_college_admin_override_is_recorded(college_admin, finalists):
    comp, mech = finalists
    finish_final(college_admin, comp, mech)
    late = comp_player("Late")
    rahul = comp.roster.get()

    meet.add_player(actor=college_admin, team=comp, player=late, reason=" Missed at entry ")
    meet.remove_player(actor=college_admin, entry=rahul, reason="Did not play")

    assert set(comp.roster.values_list("player__full_name", flat=True)) == {"Late"}
    removed, added = RosterOverride.objects.order_by("-pk")
    assert (added.action, added.player, added.reason, added.made_by) == (
        RosterOverride.Action.ADDED,
        late,
        "Missed at entry",
        college_admin,
    )
    assert (removed.action, removed.player.full_name, removed.team) == (
        RosterOverride.Action.REMOVED,
        "Rahul",
        comp,
    )


def test_override_changes_the_medals_as_recorded(college_admin, finalists):
    # The reason for the lock: rosters decide medals (BR-14), read at request time.
    comp, mech = finalists
    finish_final(college_admin, comp, mech)

    meet.add_player(actor=college_admin, team=comp, player=comp_player("Late"), reason="Approved")

    golds = {row.player.full_name for row in awards.sportec_awards("M") if row.gold}
    assert golds == {"Rahul", "Late"}


def test_a_player_named_in_an_override_is_kept(college_admin, finalists):
    comp, mech = finalists
    finish_final(college_admin, comp, mech)
    rahul_entry = comp.roster.get()
    meet.remove_player(actor=college_admin, entry=rahul_entry, reason="Did not play")

    with pytest.raises(ValidationError, match="named in a recorded roster change"):
        meet.delete_player(actor=college_admin, player=rahul_entry.player)

    assert not RosterEntry.objects.filter(pk=rahul_entry.pk).exists()


def test_an_over_long_reason_is_refused_not_a_crash(college_admin, finalists):
    # Review fix: the remove form has no server-side length cap of its own.
    comp, mech = finalists
    finish_final(college_admin, comp, mech)

    with pytest.raises(ValidationError) as exc:
        meet.remove_player(actor=college_admin, entry=comp.roster.get(), reason="x" * 201)

    assert exc.value.message_dict["reason"] == ["Keep the reason to 200 characters."]
    assert comp.roster.count() == 1


# ── The Django admin can't skip the record ─────────────


@pytest.fixture
def head(db):
    """A Django admin user: superusers are College Admins (DB constraint)."""
    from apps.accounts.models import User

    return User.objects.create_superuser("head@terna.ac.in", "s3cure-pass!", full_name="Head")


def test_admin_roster_inline_is_read_only_once_completed(rf, head, college_admin, finalists):
    from django.contrib import admin as django_admin

    from apps.meet.admin import RosterEntryInline
    from apps.meet.models import Team

    comp, mech = finalists
    inline = RosterEntryInline(Team, django_admin.site)
    request = rf.get("/")
    request.user = head
    can = (
        inline.has_add_permission(request, comp),
        inline.has_change_permission(request, comp),
        inline.has_delete_permission(request, comp),
    )
    assert can == (True, True, True)  # open event: the admin may still edit

    finish_final(college_admin, comp, mech)

    can = (
        inline.has_add_permission(request, comp),
        inline.has_change_permission(request, comp),
        inline.has_delete_permission(request, comp),
    )
    assert can == (False, False, False)


def test_admin_team_page_still_opens_for_a_completed_event(client, head, college_admin, finalists):
    comp, mech = finalists
    finish_final(college_admin, comp, mech)
    client.force_login(head)

    response = client.get(f"/django-admin/meet/team/{comp.pk}/change/")

    assert response.status_code == 200
    assert "Rahul" in response.content.decode()  # the roster is shown, read-only
