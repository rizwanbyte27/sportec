"""
P5-22: the match clock (BR-36, BR-37) and kabaddi's points and All out (BR-22,
BR-33, BR-42). Time is moved by rewriting `clock_running_since`, the one fact the
clock keeps, so no test waits.
"""

from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from apps.accounts.models import EventAssignment
from apps.competition import clock, events, results
from apps.competition.models import Match, PlayerEvent
from apps.competition.tests.test_results import new_match
from apps.meet.models import Event, StatType
from apps.meet.tests.factories import event

pytestmark = pytest.mark.django_db
P = Match.ClockPeriod


def started(admin, sport="football"):
    return results.start_match(actor=admin, match=new_match(admin, sport))


def act(admin, match, action):
    return clock.act(actor=admin, match=match, action=action, expected=fresh(match).clock_period)


def fresh(match):
    return Match.objects.get(pk=match.pk)


def run_for(match, seconds):
    """As if the clock had been running for `seconds` more."""
    m = fresh(match)
    Match.objects.filter(pk=m.pk).update(
        clock_running_since=m.clock_running_since - timedelta(seconds=seconds)
    )
    return fresh(match)


def stat(code, sport="kabaddi"):
    return StatType.objects.get(sport__code=sport, code=code)


def record(admin, match, code, team, **kwargs):
    stat_type = stat(code)
    player = kwargs.pop("player", "auto")
    if player == "auto":
        player = (
            None if stat_type.player_rule == "NONE" else team.roster.order_by("pk").first().player
        )
    return events.record_event(
        actor=admin, match=match, stat_type=stat_type, team=team, player=player, **kwargs
    )


# ── The clock (BR-36) ─────────────────────────────────


def test_start_pause_resume_bank_the_time_played(college_admin):
    match = started(college_admin)
    act(college_admin, match, "start")
    match = run_for(match, 90)

    act(college_admin, match, "pause")
    paused = fresh(match)
    act(college_admin, match, "resume")

    assert (paused.clock_period, paused.clock_running_since) == (P.FIRST_HALF, None)
    assert paused.clock_banked_seconds == 90
    assert clock.seconds_played(fresh(match)) == 90  # resumed from where it stopped


def test_halves_break_and_full_time(college_admin):
    match = started(college_admin)
    act(college_admin, match, "start")
    run_for(match, 20 * 60 + 30)

    act(college_admin, match, "end_half")
    on_break = fresh(match)
    act(college_admin, match, "second_half")
    second = fresh(match)
    act(college_admin, match, "full_time")

    assert (on_break.clock_period, clock.face(on_break).text) == (P.BREAK, "Break")
    assert (second.clock_first_half_seconds, second.clock_banked_seconds) == (1230, 0)
    assert fresh(match).clock_period == P.FULL_TIME


def test_back_to_the_half_after_a_mistaken_end(college_admin):
    match = started(college_admin)
    act(college_admin, match, "start")
    run_for(match, 300)
    act(college_admin, match, "end_half")

    act(college_admin, match, "back_to_first")

    match = fresh(match)
    assert (match.clock_period, match.clock_banked_seconds) == (P.FIRST_HALF, 300)
    assert match.clock_running_since is None  # paused: press Resume to go on


def test_a_double_tap_moves_the_clock_once(college_admin):
    match = started(college_admin)
    clock.act(actor=college_admin, match=match, action="start", expected=P.NOT_STARTED)

    with pytest.raises(ValidationError, match="already moved on"):
        clock.act(actor=college_admin, match=match, action="start", expected=P.NOT_STARTED)


def test_the_clock_only_runs_live_and_only_for_timed_sports(college_admin):
    with pytest.raises(ValidationError, match="while the match is live"):
        clock.act(
            actor=college_admin,
            match=new_match(college_admin, "football"),
            action="start",
            expected="",
        )
    with pytest.raises(ValidationError, match="has no match clock"):
        clock.act(
            actor=college_admin, match=started(college_admin, "chess"), action="start", expected=""
        )


# ── Minutes (BR-37) ───────────────────────────────────


def test_minutes_run_on_across_halves(college_admin):
    Event.objects.filter(sport__code="football").update(half_minutes=20)
    match = started(college_admin)
    act(college_admin, match, "start")
    assert clock.minute(run_for(match, 0)) == 1
    run_for(match, 20 * 60 + 40)
    act(college_admin, match, "end_half")
    act(college_admin, match, "second_half")

    match = run_for(match, 4 * 60 + 10)

    assert clock.minute(match) == 25  # 20 + 4 full minutes + the 1st
    assert clock.face(match).text == "24:10"


def test_football_without_a_half_length_numbers_on_from_the_first_half(college_admin):
    match = started(college_admin)  # no half length: football doesn't need one
    act(college_admin, match, "start")
    run_for(match, 23 * 60)
    act(college_admin, match, "end_half")
    act(college_admin, match, "second_half")

    assert clock.minute(fresh(match)) == 24


# ── Kabaddi's countdown ───────────────────────────────


def test_kabaddi_counts_down_and_shows_time_up(college_admin):
    match = started(college_admin, "kabaddi")  # pick_squads: 20-minute halves
    act(college_admin, match, "start")

    assert clock.face(run_for(match, 75)).text == "18:45 left"
    assert clock.face(run_for(match, 20 * 60)).text == "Time up"


def test_kabaddi_cannot_start_without_a_half_length(college_admin):
    match = new_match(college_admin, "kabaddi")
    Event.objects.filter(pk=match.event_id).update(half_minutes=None)

    with pytest.raises(ValidationError, match="has no half length yet"):
        results.start_match(actor=college_admin, match=Match.objects.get(pk=match.pk))


def test_kabaddi_finishes_only_at_full_time(college_admin):
    match = started(college_admin, "kabaddi")
    record(college_admin, match, "RAID_POINT", match.home_team, value=2)

    with pytest.raises(ValidationError, match="finishes at full time"):
        results.finish_match(actor=college_admin, match=fresh(match))
    act(college_admin, match, "start")
    for action in ("end_half", "second_half", "full_time"):
        act(college_admin, match, action)
    assert results.finish_match(actor=college_admin, match=fresh(match)).winner == match.home_team


def test_undo_start_is_refused_once_the_clock_has_started(college_admin):
    match = started(college_admin)
    act(college_admin, match, "start")

    with pytest.raises(ValidationError, match="clock has started"):
        results.undo_start(actor=college_admin, match=fresh(match))


def test_a_half_length_change_after_the_start_doesnt_touch_the_match(college_admin):
    match = started(college_admin, "kabaddi")
    Event.objects.filter(pk=match.event_id).update(half_minutes=15)

    assert fresh(match).half_minutes == 20


def test_sport_admin_outside_the_event_cannot_run_the_clock(college_admin, sport_admin):
    match = started(college_admin)
    EventAssignment.objects.create(user=sport_admin, event=event("cricket"))

    with pytest.raises(PermissionDenied):
        clock.act(actor=sport_admin, match=match, action="start", expected="")


# ── Kabaddi points (BR-22, BR-33) ─────────────────────


def test_raid_and_bonus_need_the_raider_and_their_values(college_admin):
    match = started(college_admin, "kabaddi")

    with pytest.raises(ValidationError, match="Pick the player"):
        record(college_admin, match, "RAID_POINT", match.home_team, player=None)
    with pytest.raises(ValidationError, match="between 1 and 1"):
        record(college_admin, match, "BONUS_POINT", match.home_team, value=2)
    with pytest.raises(ValidationError, match="between 1 and 2"):
        record(college_admin, match, "TACKLE_POINT", match.away_team, value=3)
    record(college_admin, match, "TACKLE_POINT", match.away_team, value=2, player=None)
    assert fresh(match).away_score == 2


# ── All out (BR-42) ───────────────────────────────────


def test_an_all_out_with_the_raid_is_one_update_and_one_undo(college_admin):
    match = started(college_admin, "kabaddi")

    raid = record(college_admin, match, "RAID_POINT", match.home_team, value=2, all_out=True)

    assert fresh(match).home_score == 4  # 2 raid points + 2 for the all out
    all_out = PlayerEvent.objects.get(stat_type__code="ALL_OUT")
    assert (all_out.linked_to, all_out.team) == (raid, match.home_team)
    assert events.describe_with_links(raid).endswith("+ All out")

    events.delete_event(actor=college_admin, event=raid)

    assert (fresh(match).home_score, PlayerEvent.objects.count()) == (0, 0)


def test_deleting_the_all_out_line_removes_its_raid_too(college_admin):
    match = started(college_admin, "kabaddi")
    record(college_admin, match, "TACKLE_POINT", match.away_team, value=1, all_out=True)

    events.delete_event(
        actor=college_admin, event=PlayerEvent.objects.get(stat_type__code="ALL_OUT")
    )

    assert (fresh(match).away_score, PlayerEvent.objects.count()) == (0, 0)
    assert events.recount(fresh(match)) == {"home_score": 0, "away_score": 0}


def test_an_all_out_comes_only_with_raid_or_tackle_points(college_admin):
    match = started(college_admin, "kabaddi")

    with pytest.raises(ValidationError, match="comes with raid or tackle points"):
        record(college_admin, match, "BONUS_POINT", match.home_team, all_out=True)
    assert not PlayerEvent.objects.exists()


def test_an_all_out_on_its_own(college_admin):
    match = started(college_admin, "kabaddi")

    record(college_admin, match, "ALL_OUT", match.away_team)

    assert fresh(match).away_score == 2


def test_the_clock_fills_in_the_minute_but_events_dont_need_it(college_admin):
    match = started(college_admin)
    record_goal = events.record_event(
        actor=college_admin, match=match, stat_type=stat("GOAL", "football"), team=match.home_team
    )
    act(college_admin, match, "start")

    assert record_goal.minute is None  # before the clock started: no minute, still saved
    assert clock.minute(run_for(match, 600)) == 11
