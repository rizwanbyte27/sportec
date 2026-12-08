"""
P5-21: cricket (PRD v1.12, BR-43–BR-49). The toss, one innings at a time, runs to
the striker, extras, wickets, End over and the next bowler, strike replay, the end
of an innings, Undo and the scorecard. Mostly women's box cricket: 7 starters, so
all out is 6 wickets; pick_squads sets 5 overs per innings when the event has none.
"""

import importlib
import uuid

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from apps.accounts.models import EventAssignment
from apps.competition import cricket, events, results, services
from apps.competition.models import Innings, Match, OutEnd, Over, PlayerEvent, Stage, Status
from apps.competition.tests.helpers import pick_squads
from apps.meet import services as meet
from apps.meet.models import Event, RosterEntry, StatType
from apps.meet.tests.factories import department, event

pytestmark = pytest.mark.django_db


def scheduled(admin, gender="F"):
    ev = event("cricket", gender=gender)
    home, away = (
        meet.create_team(actor=admin, event=ev, department=department(code))
        for code in ("COMP", "MECH")
    )
    stage = Stage.LEAGUE if gender == "F" else Stage.FINAL  # women's cricket is a league
    return services.create_match(actor=admin, event=ev, stage=stage, home_team=home, away_team=away)


def started(admin, gender="F"):
    """COMP won the toss and bats (pick_squads); 7 starters each in the women's event."""
    return results.start_match(actor=admin, match=pick_squads(admin, scheduled(admin, gender)))


def starters(team):
    return list(team.roster.order_by("pk"))[: team.event.squad_min]


def opened(admin, match):
    """Innings 1: COMP's first two starters open, MECH's first starter bowls."""
    bat, bowl = starters(match.home_team), starters(match.away_team)
    cricket.open_innings(
        actor=admin, match=match, striker=bat[0], non_striker=bat[1], bowler=bowl[0]
    )
    return bat, bowl


def ball(admin, match, code, value=1, **extra):
    return cricket.record_ball(actor=admin, match=match, code=code, value=value, **extra)


def now(match):
    return cricket.current(Match.objects.get(pk=match.pk))


# ── The toss and Start (BR-43, BR-34) ─────────────────


def test_start_needs_the_toss_and_the_overs(college_admin):
    match = pick_squads(college_admin, scheduled(college_admin))
    Match.objects.filter(pk=match.pk).update(toss_winner=None, toss_choice="")
    match.refresh_from_db()

    with pytest.raises(ValidationError, match="Record the toss first"):
        results.start_match(actor=college_admin, match=match)

    cricket.record_toss(actor=college_admin, match=match, winner=match.away_team, choice="BOWL")
    Event.objects.filter(pk=match.event_id).update(overs_per_innings=None)
    with pytest.raises(ValidationError, match="has no overs per innings yet"):
        results.start_match(actor=college_admin, match=Match.objects.get(pk=match.pk))


def test_the_toss_decides_who_bats_and_the_overs_are_copied_at_start(college_admin):
    match = pick_squads(college_admin, scheduled(college_admin))
    cricket.record_toss(actor=college_admin, match=match, winner=match.away_team, choice="BOWL")

    match = results.start_match(actor=college_admin, match=Match.objects.get(pk=match.pk))
    Event.objects.filter(pk=match.event_id).update(overs_per_innings=20)  # changed mid-meet

    assert cricket.batting_first(match) == match.home_team  # MECH won and chose to bowl
    assert Match.objects.get(pk=match.pk).overs_per_innings == 5


def test_the_toss_is_only_before_the_start(college_admin):
    match = started(college_admin)

    with pytest.raises(ValidationError, match="before the match starts"):
        cricket.record_toss(actor=college_admin, match=match, winner=match.home_team, choice="BAT")


# ── Opening an innings (BR-44) ────────────────────────


def test_openers_are_two_batting_starters_and_the_bowler_a_fielding_starter(college_admin):
    match = started(college_admin)
    bat, bowl = starters(match.home_team), starters(match.away_team)

    with pytest.raises(ValidationError, match="two different openers"):
        cricket.open_innings(
            actor=college_admin, match=match, striker=bat[0], non_striker=bat[0], bowler=bowl[0]
        )
    with pytest.raises(ValidationError, match="Pick a MECH starter"):
        cricket.open_innings(
            actor=college_admin, match=match, striker=bat[0], non_striker=bat[1], bowler=bat[2]
        )

    innings = cricket.open_innings(
        actor=college_admin, match=match, striker=bat[0], non_striker=bat[1], bowler=bowl[0]
    )
    assert (innings.number, innings.batting_team) == (1, match.home_team)
    assert innings.overs.get().bowler == bowl[0]


def test_innings_two_waits_for_innings_one(college_admin):
    match = started(college_admin)
    opened(college_admin, match)
    bat, bowl = starters(match.away_team), starters(match.home_team)

    with pytest.raises(ValidationError, match="COMP's innings isn't over yet"):
        cricket.open_innings(
            actor=college_admin, match=match, striker=bat[0], non_striker=bat[1], bowler=bowl[0]
        )


# ── Balls and strike (BR-45, BR-46, BR-49) ────────────


def test_runs_go_to_the_striker_and_odd_runs_swap_strike(college_admin):
    match = started(college_admin)
    bat, _ = opened(college_admin, match)

    ball(college_admin, match, "BAT", 4)  # bat[0] stays on strike
    ball(college_admin, match, "BAT", 1)  # swap: bat[1] on strike
    ball(college_admin, match, "BAT", 2)  # bat[1] stays

    st = now(match)
    assert (st.runs, st.striker, st.non_striker) == (7, bat[1], bat[0])
    assert list(PlayerEvent.objects.values_list("player", "value")) == [
        (bat[0].player_id, 4),
        (bat[0].player_id, 1),
        (bat[1].player_id, 2),
    ]
    match.refresh_from_db()
    assert (match.home_score, match.away_score) == (7, 0)  # the batting side's total


def test_extras_count_and_swap_on_the_runs_actually_run(college_admin):
    match = started(college_admin)
    bat, _ = opened(college_admin, match)

    ball(college_admin, match, "WIDE", 1)  # the penalty only: no swap
    ball(college_admin, match, "WIDE", 2)  # 1 run run: swap
    ball(college_admin, match, "BYE", 2)  # no swap
    ball(college_admin, match, "LEG_BYE", 1)  # swap back

    st = now(match)
    assert (st.runs, st.striker) == (6, bat[0])
    assert PlayerEvent.objects.filter(player__isnull=False).count() == 0  # extras: no batter


def test_end_over_swaps_strike_and_starts_the_next_with_its_bowler(college_admin):
    match = started(college_admin)
    bat, bowl = opened(college_admin, match)

    with pytest.raises(ValidationError, match="Pick a MECH starter"):
        cricket.end_over(actor=college_admin, match=match)  # no next bowler
    cricket.end_over(actor=college_admin, match=match, next_bowler=bowl[1])

    st = now(match)
    assert (st.overs_done, st.current_over.number, st.current_over.bowler) == (1, 2, bowl[1])
    assert st.striker == bat[1]


def test_a_double_tap_records_one_ball(college_admin):
    match = started(college_admin)
    opened(college_admin, match)
    key = uuid.uuid4()

    ball(college_admin, match, "BAT", 4, request_key=key)
    again = ball(college_admin, match, "BAT", 4, request_key=key)

    assert again.already_recorded and PlayerEvent.objects.count() == 1


# ── Wickets (BR-46, BR-48) ────────────────────────────


def test_a_wicket_brings_in_a_new_batter_at_that_end(college_admin):
    match = started(college_admin)
    bat, _ = opened(college_admin, match)

    ball(college_admin, match, "WICKET", incoming=bat[2])  # striker out
    ball(college_admin, match, "WICKET", out_end=OutEnd.NON_STRIKER, incoming=bat[3])  # run out

    st = now(match)
    assert (st.striker, st.non_striker, st.wickets) == (bat[2], bat[3], 2)
    assert st.out == {bat[0].pk, bat[1].pk}
    assert Match.objects.get(pk=match.pk).home_wickets == 2


def test_the_incoming_batter_must_be_a_starter_yet_to_bat(college_admin):
    match = started(college_admin)
    bat, bowl = opened(college_admin, match)

    for wrong in (None, bat[1], bowl[2]):  # nobody, already batting, the other side
        with pytest.raises(ValidationError, match="starter yet to bat"):
            ball(college_admin, match, "WICKET", incoming=wrong)
    assert not PlayerEvent.objects.exists()


def test_all_out_ends_the_innings_and_the_last_wicket_needs_nobody_in(college_admin):
    match = started(college_admin)  # 7 starters: all out at 6
    bat, _ = opened(college_admin, match)
    for n in range(5):
        ball(college_admin, match, "WICKET", incoming=bat[2 + n])

    ball(college_admin, match, "WICKET")  # the 6th: nobody left to come in

    st = now(match)
    assert (st.wickets, st.is_over, st.reason) == (6, True, "all out")
    with pytest.raises(ValidationError, match="innings is over \\(all out\\)"):
        ball(college_admin, match, "BAT", 1)


# ── The end of an innings, the chase, Finish (BR-47) ──


def play_overs(admin, match, bowlers, runs_each=1):
    """One BAT ball per over, then End over, until the innings is over."""
    n = 0
    while not now(match).is_over:
        ball(admin, match, "BAT", runs_each)
        n += 1
        cricket.end_over(actor=admin, match=match, next_bowler=bowlers[n % len(bowlers)])


def test_the_innings_ends_when_its_overs_run_out(college_admin):
    match = started(college_admin)  # 5 overs
    _, bowl = opened(college_admin, match)

    play_overs(college_admin, match, bowl)

    st = now(match)
    assert (st.overs_done, st.is_over, st.reason, st.current_over) == (5, True, "overs", None)


def test_the_chase_ends_once_the_target_is_passed_and_then_it_can_finish(college_admin):
    match = started(college_admin)
    _, bowl = opened(college_admin, match)
    play_overs(college_admin, match, bowl, runs_each=2)  # COMP 10 in 5 overs
    chasers, home_bowlers = starters(match.away_team), starters(match.home_team)

    with pytest.raises(ValidationError, match="once the second innings is over"):
        results.finish_match(actor=college_admin, match=Match.objects.get(pk=match.pk))
    cricket.open_innings(
        actor=college_admin,
        match=match,
        striker=chasers[0],
        non_striker=chasers[1],
        bowler=home_bowlers[0],
    )
    ball(college_admin, match, "BAT", 6)
    ball(college_admin, match, "BAT", 4)
    assert now(match).target == 11 and not now(match).is_over
    ball(college_admin, match, "BAT", 1)

    st = now(match)
    assert (st.runs, st.is_over, st.reason) == (11, True, "target")
    match = results.finish_match(actor=college_admin, match=Match.objects.get(pk=match.pk))
    assert (match.status, match.winner) == (Status.COMPLETED, match.away_team)


def test_balls_need_an_open_innings(college_admin):
    match = started(college_admin)

    with pytest.raises(ValidationError, match="Start the innings first"):
        ball(college_admin, match, "BAT", 1)


def test_the_general_event_path_is_closed_for_new_cricket_matches(college_admin):
    match = started(college_admin)
    opened(college_admin, match)

    with pytest.raises(ValidationError, match="innings controls"):
        events.record_event(
            actor=college_admin,
            match=match,
            stat_type=StatType.objects.get(sport__code="cricket", code="WIDE"),
            team=match.home_team,
        )


# ── Undo (BR-31) ──────────────────────────────────────


def test_undo_removes_a_ball_then_an_end_over_then_the_innings(college_admin):
    match = started(college_admin)
    bat, bowl = opened(college_admin, match)
    ball(college_admin, match, "BAT", 1)
    cricket.end_over(actor=college_admin, match=match, next_bowler=bowl[1])

    assert cricket.undo_last(actor=college_admin, match=match) == "End of over 1"
    assert now(match).current_over.number == 1 and Over.objects.count() == 1
    assert cricket.undo_last(actor=college_admin, match=match).startswith("Over 1 · Runs 1")
    assert now(match).striker == bat[0]  # the swap went with the ball
    assert cricket.undo_last(actor=college_admin, match=match) == "Start of innings 1"
    assert not Innings.objects.exists()
    with pytest.raises(ValidationError, match="Nothing to undo"):
        cricket.undo_last(actor=college_admin, match=match)


def test_undo_start_removes_an_innings_with_no_balls(college_admin):
    match = started(college_admin)
    opened(college_admin, match)

    match = results.undo_start(actor=college_admin, match=match)

    assert (match.status, match.overs_per_innings, Innings.objects.count()) == (
        Status.SCHEDULED,
        None,
        0,
    )


# ── Scorecard (BR-48, BR-49) ──────────────────────────


def test_the_scorecard_adds_up_batters_and_charges_bowlers(college_admin):
    match = started(college_admin)
    bat, bowl = opened(college_admin, match)
    ball(college_admin, match, "BAT", 4)  # bat[0]: 4, bowl[0] concedes 4
    ball(college_admin, match, "BAT", 2)  # bat[0]: 6
    ball(college_admin, match, "BYE", 1)  # not the bowler's; swap: bat[1] on strike
    ball(college_admin, match, "WIDE", 1)  # the bowler's
    cricket.end_over(actor=college_admin, match=match, next_bowler=bowl[1])  # bat[0] on strike
    ball(college_admin, match, "WICKET", out_end=OutEnd.NON_STRIKER, incoming=bat[2])  # run out

    batting, bowling = cricket.scorecard(Innings.objects.get())

    assert [(b.entry, b.runs, b.out) for b in batting] == [
        (bat[0], 6, False),
        (bat[1], 0, True),
        (bat[2], 0, False),
    ]
    assert [(b.entry, b.overs, b.runs, b.wickets) for b in bowling] == [
        (bowl[0], 1, 7, 0),
        (bowl[1], 0, 0, 1),  # a run out still counts for the bowler (BR-48, known)
    ]


# ── Permissions ───────────────────────────────────────


def test_sport_admin_outside_the_event_cannot_score_cricket(college_admin, sport_admin):
    match = started(college_admin)
    opened(college_admin, match)
    EventAssignment.objects.create(user=sport_admin, event=event("football"))

    with pytest.raises(PermissionDenied):
        ball(sport_admin, match, "BAT", 4)
    with pytest.raises(PermissionDenied):
        cricket.undo_last(actor=sport_admin, match=match)
    assert not PlayerEvent.objects.exists()


def test_mens_cricket_is_all_out_at_ten(college_admin):
    match = started(college_admin, gender="M")  # 11 starters
    bat, _ = opened(college_admin, match)
    for n in range(9):
        ball(college_admin, match, "WICKET", incoming=bat[2 + n])
    assert not now(match).is_over

    ball(college_admin, match, "WICKET")

    assert now(match).reason == "all out" and now(match).wickets == 10


# ── Review fixes ──────────────────────────────────────


def test_only_the_newest_ball_can_be_deleted(college_admin):
    match = started(college_admin)
    bat, _ = opened(college_admin, match)
    wicket = ball(college_admin, match, "WICKET", incoming=bat[2])
    ball(college_admin, match, "BAT", 4)  # bat[2], who came in, scores

    with pytest.raises(ValidationError, match="later balls depend on it"):
        events.delete_event(actor=college_admin, event=wicket)
    assert now(match).striker == bat[2] and PlayerEvent.objects.count() == 2


def test_the_migration_refuses_to_replace_types_while_cricket_events_exist(college_admin):
    from django.apps import apps

    to_balls = importlib.import_module("apps.competition.migrations.0008_cricket").to_balls
    match = started(college_admin)
    opened(college_admin, match)
    ball(college_admin, match, "BAT", 4)
    before = StatType.objects.filter(sport__code="cricket").count()

    with pytest.raises(RuntimeError, match="1 cricket player events exist"):
        to_balls(apps, None)
    assert StatType.objects.filter(sport__code="cricket").count() == before

    PlayerEvent.objects.all().delete()
    to_balls(apps, None)  # no events: it runs, and running it again changes nothing
    assert StatType.objects.filter(sport__code="cricket").count() == before


def test_starters_are_listed_by_shirt_number(college_admin):
    # Found in the 2026-12-08 demo: the openers and bowler lists came out in database
    # order ("IT 1" last). Shirt numbers here run against creation order on purpose.
    match = pick_squads(college_admin, scheduled(college_admin))
    roster = list(match.away_team.roster.order_by("pk"))
    for number, entry in zip(range(len(roster), 0, -1), roster, strict=True):
        RosterEntry.objects.filter(pk=entry.pk).update(jersey_number=number)

    listed = cricket.starters(match, match.away_team)

    assert [e.jersey_number for e in listed] == sorted(e.jersey_number for e in listed)
    assert [e.pk for e in listed] == [e.pk for e in reversed(roster)][: len(listed)]
