"""P5-20: match-day squads (PRD v1.12 BR-32, BR-35, BR-53)."""

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from apps.accounts.models import EventAssignment
from apps.competition import events, results, services, squads
from apps.competition.models import Match, ResultType, SquadMember, Stage, Status
from apps.competition.tests.helpers import pick_squads
from apps.meet import services as meet
from apps.meet.models import StatType
from apps.meet.tests.factories import PlayerFactory, department, event

pytestmark = pytest.mark.django_db


def fixture(admin, sport="football", gender="M", players=11):
    """COMP v MECH, scheduled; each roster has `players` players (football: 9 start)."""
    ev = event(sport, gender=gender)
    home, away = (
        meet.create_team(actor=admin, event=ev, department=department(code))
        for code in ("COMP", "MECH")
    )
    for team in (home, away):
        for n in range(players):
            meet.add_player(
                actor=admin,
                team=team,
                player=PlayerFactory(department=team.department, gender=ev.gender),
                jersey_number=n + 1,
            )
    return services.create_match(
        actor=admin, event=ev, stage=Stage.FINAL, home_team=home, away_team=away
    )


def entries(team):
    return list(team.roster.order_by("jersey_number"))


def save(admin, match, team, starters=9, bench=0):
    roster = entries(team)
    return squads.save_squad(
        actor=admin,
        match=match,
        team=team,
        starters=[e.pk for e in roster[:starters]],
        bench=[e.pk for e in roster[starters : starters + bench]],
    )


def goal(admin, match, team, player):
    stat_type = StatType.objects.get(sport__code="football", code="GOAL")
    return events.record_event(
        actor=admin, match=match, stat_type=stat_type, team=team, player=player
    )


# ── Saving a squad ────────────────────────────────────


def test_a_squad_has_starters_and_a_bench(college_admin):
    match = fixture(college_admin)

    save(college_admin, match, match.home_team, starters=9, bench=2)

    places = SquadMember.objects.filter(match=match)
    assert (places.filter(is_starter=True).count(), places.filter(is_starter=False).count()) == (
        9,
        2,
    )


@pytest.mark.parametrize("starters", [8, 10])
def test_exactly_the_number_on_the_field_must_start(college_admin, starters):
    match = fixture(college_admin)

    with pytest.raises(ValidationError, match=f"needs exactly 9 starters \\({starters} picked\\)"):
        save(college_admin, match, match.home_team, starters=starters)


def test_only_that_teams_roster_can_be_picked(college_admin):
    match = fixture(college_admin)
    home, away = entries(match.home_team), entries(match.away_team)

    with pytest.raises(ValidationError, match="Pick only players on COMP's roster"):
        squads.save_squad(
            actor=college_admin,
            match=match,
            team=match.home_team,
            starters=[e.pk for e in home[:8]] + [away[0].pk],  # a MECH player
            bench=[],
        )


def test_a_player_is_a_starter_or_on_the_bench_not_both(college_admin):
    match = fixture(college_admin)
    roster = entries(match.home_team)

    with pytest.raises(ValidationError, match="not both"):
        squads.save_squad(
            actor=college_admin,
            match=match,
            team=match.home_team,
            starters=[e.pk for e in roster[:9]],
            bench=[roster[0].pk],
        )


def test_saving_again_replaces_the_squad(college_admin):
    match = fixture(college_admin)
    save(college_admin, match, match.home_team, starters=9, bench=2)

    save(college_admin, match, match.home_team, starters=9, bench=0)

    assert SquadMember.objects.filter(match=match).count() == 9


# ── Start (BR-32) ─────────────────────────────────────


def test_start_needs_both_squads(college_admin):
    match = fixture(college_admin)
    save(college_admin, match, match.home_team)

    with pytest.raises(ValidationError, match="Save the squad first: MECH needs 9 starters"):
        results.start_match(actor=college_admin, match=match)

    save(college_admin, match, match.away_team)
    assert results.start_match(actor=college_admin, match=match).status == Status.LIVE


def test_singles_take_their_roster_at_start(college_admin):
    ev = event("chess")
    home, away = (
        meet.create_team(actor=college_admin, event=ev, department=department(code))
        for code in ("COMP", "MECH")
    )
    for team in (home, away):
        meet.add_player(
            actor=college_admin, team=team, player=PlayerFactory(department=team.department)
        )
    match = services.create_match(
        actor=college_admin, event=ev, stage=Stage.FINAL, home_team=home, away_team=away
    )

    results.start_match(actor=college_admin, match=match)

    assert SquadMember.objects.filter(match=match, is_starter=True).count() == 2


# ── Who may take part (BR-32) ─────────────────────────


def test_only_squad_players_can_score(college_admin):
    match = fixture(college_admin)
    save(college_admin, match, match.home_team, starters=9, bench=1)
    save(college_admin, match, match.away_team)
    match = results.start_match(actor=college_admin, match=match)
    roster = entries(match.home_team)

    goal(college_admin, match, match.home_team, roster[0].player)  # a starter
    with pytest.raises(ValidationError, match="is not in COMP's squad for this match"):
        goal(college_admin, match, match.home_team, roster[10].player)  # out
    # P5-25 (BR-38): in football the bench is in the squad but not on the field, so it
    # can't score until it comes on (until P5-25 a bench player could be credited).
    with pytest.raises(ValidationError, match="is not on the field"):
        goal(college_admin, match, match.home_team, roster[9].player)


def test_the_panels_list_the_squad_starters_first(college_admin):
    match = fixture(college_admin)
    roster = entries(match.home_team)
    squads.save_squad(
        actor=college_admin,
        match=match,
        team=match.home_team,
        starters=[e.pk for e in roster[2:11]],
        bench=[roster[0].pk],
    )

    listed = squads.players_for(match, match.home_team)

    assert [e.pk for e in listed] == [e.pk for e in roster[2:11]] + [roster[0].pk]


def test_a_match_live_before_squads_keeps_using_the_roster(college_admin):
    match = fixture(college_admin)
    Match.objects.filter(pk=match.pk).update(status=Status.LIVE)  # live at deploy, no squad
    match.refresh_from_db()

    goal(college_admin, match, match.home_team, entries(match.home_team)[10].player)

    assert match.events.count() == 1
    assert len(squads.players_for(match, match.home_team)) == 11


# ── Changing a squad during and after the match ───────


def test_a_live_squad_can_change_but_not_drop_a_player_with_events(college_admin):
    match = fixture(college_admin)
    save(college_admin, match, match.home_team)
    save(college_admin, match, match.away_team)
    match = results.start_match(actor=college_admin, match=match)
    roster = entries(match.home_team)
    goal(college_admin, match, match.home_team, roster[0].player)

    save(college_admin, match, match.home_team, starters=9, bench=2)  # a late arrival: fine
    with pytest.raises(ValidationError, match="already has events in this match"):
        squads.save_squad(
            actor=college_admin,
            match=match,
            team=match.home_team,
            starters=[e.pk for e in roster[1:10]],  # drops the scorer
            bench=[],
        )


def test_a_finished_matchs_squad_is_fixed(college_admin):
    match = fixture(college_admin)
    save(college_admin, match, match.home_team)
    save(college_admin, match, match.away_team)
    match = results.start_match(actor=college_admin, match=match)
    goal(
        college_admin, match, match.home_team, entries(match.home_team)[0].player
    )  # a final can't end 0-0
    match = results.finish_match(actor=college_admin, match=Match.objects.get(pk=match.pk))

    with pytest.raises(ValidationError, match="is finished, so its squads are fixed"):
        save(college_admin, match, match.home_team)


def test_a_walkover_has_no_squads(college_admin):
    match = fixture(college_admin)
    results.record_walkover(
        actor=college_admin, match=match, winner=match.home_team, result_type=ResultType.WALKOVER
    )

    with pytest.raises(ValidationError, match="walkover: no squads"):
        save(college_admin, match, match.home_team)


# ── The roster (BR-35) ────────────────────────────────


def test_a_player_in_a_squad_cant_leave_the_roster(college_admin):
    match = fixture(college_admin)
    save(college_admin, match, match.home_team)
    picked = entries(match.home_team)[0]

    with pytest.raises(ValidationError, match="is in the squad for COMP v MECH"):
        meet.remove_player(actor=college_admin, entry=picked)
    meet.remove_player(actor=college_admin, entry=entries(match.home_team)[10])  # not picked


# ── Filling in from the last match ────────────────────


def test_a_new_squad_starts_from_the_teams_last_match(college_admin):
    first = fixture(college_admin)
    roster = entries(first.home_team)
    squads.save_squad(
        actor=college_admin,
        match=first,
        team=first.home_team,
        starters=[e.pk for e in roster[:9]],
        bench=[roster[9].pk],
    )
    second = services.create_match(
        actor=college_admin,
        event=first.event,
        stage=Stage.SF,
        home_team=first.home_team,
        away_team=first.away_team,
    )

    picks = squads.picks(second, second.home_team)

    assert [picks[e.pk] for e in roster[:10]] == [squads.STARTER] * 9 + [squads.BENCH]
    assert roster[10].pk not in picks  # was out last time


# ── Permissions ───────────────────────────────────────


def test_sport_admin_outside_the_event_cannot_pick_a_squad(college_admin, sport_admin):
    match = fixture(college_admin)
    EventAssignment.objects.create(user=sport_admin, event=event("cricket"))

    with pytest.raises(PermissionDenied):
        save(sport_admin, match, match.home_team)


def test_the_test_helper_gives_a_startable_match(college_admin):
    ev = event("kabaddi", gender="F")
    home, away = (
        meet.create_team(actor=college_admin, event=ev, department=department(code))
        for code in ("COMP", "MECH")
    )
    match = services.create_match(
        actor=college_admin, event=ev, stage=Stage.FINAL, home_team=home, away_team=away
    )

    match = results.start_match(actor=college_admin, match=pick_squads(college_admin, match))

    assert SquadMember.objects.filter(match=match, is_starter=True).count() == 14  # 7 each


# ── Review fixes ──────────────────────────────────────


def test_a_walkover_clears_saved_squads(client, college_admin):
    match = fixture(college_admin)
    save(college_admin, match, match.home_team)

    results.record_walkover(
        actor=college_admin, match=match, winner=match.home_team, result_type=ResultType.WALKOVER
    )

    assert not SquadMember.objects.filter(match=match).exists()
    assert "Line-ups" not in client.get(f"/matches/{match.pk}/").content.decode()


def test_the_fill_in_uses_the_squad_saved_most_recently(college_admin):
    undated = fixture(college_admin)  # no date: sorts first by date, newest first
    roster = entries(undated.home_team)
    squads.save_squad(
        actor=college_admin,
        match=undated,
        team=undated.home_team,
        starters=[e.pk for e in roster[:9]],
        bench=[],
    )
    dated = services.create_match(
        actor=college_admin,
        event=undated.event,
        stage=Stage.SF,
        home_team=undated.home_team,
        away_team=undated.away_team,
        scheduled_at=timezone.now(),
    )
    squads.save_squad(  # saved later: this is "last time"
        actor=college_admin,
        match=dated,
        team=dated.home_team,
        starters=[e.pk for e in roster[2:11]],
        bench=[],
    )
    third = services.create_match(
        actor=college_admin,
        event=undated.event,
        stage=Stage.QF,
        home_team=undated.home_team,
        away_team=undated.away_team,
    )

    picks = squads.picks(third, third.home_team)

    assert {pk for pk, pick in picks.items() if pick == squads.STARTER} == {
        e.pk for e in roster[2:11]
    }


def test_undo_start_releases_a_singles_squad(college_admin):
    ev = event("chess")
    home, away = (
        meet.create_team(actor=college_admin, event=ev, department=department(code))
        for code in ("COMP", "MECH")
    )
    for team in (home, away):
        meet.add_player(
            actor=college_admin, team=team, player=PlayerFactory(department=team.department)
        )
    match = services.create_match(
        actor=college_admin, event=ev, stage=Stage.FINAL, home_team=home, away_team=away
    )
    match = results.start_match(actor=college_admin, match=match)

    results.undo_start(actor=college_admin, match=match)

    assert not SquadMember.objects.filter(match=match).exists()
    meet.remove_player(actor=college_admin, entry=home.roster.get())  # no longer blocked
