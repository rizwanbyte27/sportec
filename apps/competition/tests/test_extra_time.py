"""P5-24: football extra time in knockouts, and penalties only when they're due (BR-40)."""

import pytest
from django.core.exceptions import ValidationError

from apps.competition import clock, events, results
from apps.competition.models import Match, Stage
from apps.competition.tests.test_clock import act, fresh, run_for
from apps.competition.tests.test_results import new_match
from apps.meet.models import Event, StatType
from apps.web.pages import result_line

pytestmark = pytest.mark.django_db
P = Match.ClockPeriod


def started(admin, stage=Stage.FINAL):
    """COMP v MECH in football, 0–0: level, so a knockout needs a decider."""
    return results.start_match(actor=admin, match=new_match(admin, "football", stage))


def to_full_time(admin, match, first=45 * 60, second=47 * 60 + 30):
    act(admin, match, "start")
    run_for(match, first)
    act(admin, match, "end_half")
    act(admin, match, "second_half")
    run_for(match, second)
    return act(admin, match, "full_time")


def score(match, home, away):
    Match.objects.filter(pk=match.pk).update(home_score=home, away_score=away)
    return fresh(match)


def penalty(admin, match, side="home"):
    return results.adjust_score(
        actor=admin, match=fresh(match), side=side, field="tiebreak", delta=1
    )


# ── When extra time is offered ────────────────────────


def test_a_level_knockout_at_full_time_goes_to_extra_time(college_admin):
    match = started(college_admin)
    to_full_time(college_admin, match)
    assert clock.can_go_to_extra_time(fresh(match))

    match = act(college_admin, match, "extra_time")

    assert match.clock_period == P.ET_FIRST and match.clock_running_since is not None
    assert match.clock_normal_seconds == 45 * 60 + 47 * 60 + 30


@pytest.mark.parametrize("case", ["group", "not level", "penalties started"])
def test_extra_time_is_refused(college_admin, case):
    match = started(college_admin, Stage.GROUP if case == "group" else Stage.FINAL)
    to_full_time(college_admin, match)
    if case == "not level":
        score(match, 1, 0)
    if case == "penalties started":
        penalty(college_admin, match)

    assert not clock.can_go_to_extra_time(fresh(match))
    with pytest.raises(ValidationError, match="only for a knockout that is level"):
        act(college_admin, match, "extra_time")


def test_extra_time_only_from_full_time(college_admin):
    match = started(college_admin)
    act(college_admin, match, "start")

    with pytest.raises(ValidationError, match="Not possible in the first half"):
        act(college_admin, match, "extra_time")


def test_a_double_tap_starts_extra_time_once(college_admin):
    match = started(college_admin)
    to_full_time(college_admin, match)
    clock.act(actor=college_admin, match=fresh(match), action="extra_time", expected=P.FULL_TIME)

    with pytest.raises(ValidationError, match="already moved on"):
        clock.act(
            actor=college_admin, match=fresh(match), action="extra_time", expected=P.FULL_TIME
        )


# ── The extra-time clock ──────────────────────────────


def test_the_extra_time_steps_and_their_way_back(college_admin):
    match = started(college_admin)
    to_full_time(college_admin, match)
    act(college_admin, match, "extra_time")
    run_for(match, 15 * 60)

    assert act(college_admin, match, "end_et_half").clock_period == P.ET_BREAK
    assert act(college_admin, match, "back_to_et_first").clock_period == P.ET_FIRST
    act(college_admin, match, "end_et_half")
    match = act(college_admin, match, "et_second_half")
    assert match.clock_period == P.ET_SECOND and match.clock_et_first_seconds == 15 * 60
    assert act(college_admin, match, "end_extra_time").clock_period == P.ET_END
    assert act(college_admin, match, "back_to_et_second").clock_period == P.ET_SECOND


def test_back_to_full_time_undoes_a_mistaken_extra_time(college_admin):
    match = started(college_admin)
    to_full_time(college_admin, match, second=47 * 60 + 30)
    act(college_admin, match, "extra_time")
    run_for(match, 40)

    match = act(college_admin, match, "back_to_full_time")

    assert match.clock_period == P.FULL_TIME and match.clock_normal_seconds is None
    match = act(college_admin, match, "back_to_second")  # the second half's time is kept
    assert match.clock_banked_seconds == 47 * 60 + 30 and clock.minute(match) == 93


def test_extra_time_minutes_run_on_from_the_time_played(college_admin):
    match = started(college_admin)  # no half length
    to_full_time(college_admin, match, first=45 * 60, second=47 * 60 + 30)  # 92 full minutes
    act(college_admin, match, "extra_time")
    match = run_for(match, 3 * 60)
    assert clock.minute(match) == 96  # 92 + 3 + the 1st

    run_for(match, 13 * 60)  # extra time's first half: 16 minutes
    act(college_admin, match, "end_et_half")
    match = act(college_admin, match, "et_second_half")

    assert clock.minute(match) == 92 + 16 + 1
    assert clock.face(match).text == "108:00"


def test_extra_time_minutes_follow_a_half_length(college_admin):
    Event.objects.filter(sport__code="football").update(half_minutes=45)
    match = started(college_admin)
    to_full_time(college_admin, match, first=46 * 60, second=48 * 60)

    match = act(college_admin, match, "extra_time")

    assert clock.minute(match) == 91


# ── Penalties only when they're due ───────────────────


def test_penalties_wait_for_full_time_and_for_the_end_of_extra_time(college_admin):
    match = started(college_admin)
    act(college_admin, match, "start")
    with pytest.raises(ValidationError, match="Penalties come after full time"):
        penalty(college_admin, match)

    to_full_time_from_first = act(college_admin, match, "end_half")
    assert to_full_time_from_first.clock_period == P.BREAK
    act(college_admin, match, "second_half")
    act(college_admin, match, "full_time")
    assert results.penalties_due(fresh(match))

    act(college_admin, match, "extra_time")
    assert not results.penalties_due(fresh(match))
    with pytest.raises(ValidationError, match="Penalties come after"):
        penalty(college_admin, match)

    act(college_admin, match, "end_et_half")
    act(college_admin, match, "et_second_half")
    act(college_admin, match, "end_extra_time")
    penalty(college_admin, match)
    assert fresh(match).home_tiebreak == 1


def test_without_the_clock_penalties_are_there_whenever_level(college_admin):
    """A match scored without the clock keeps the old behaviour: no full time to wait for."""
    match = started(college_admin)

    penalty(college_admin, match)

    assert fresh(match).home_tiebreak == 1


# ── Finishing ─────────────────────────────────────────


def test_a_level_match_cant_finish_during_extra_time(college_admin):
    match = started(college_admin)
    to_full_time(college_admin, match)
    act(college_admin, match, "extra_time")

    with pytest.raises(ValidationError, match="end normal time \\(or extra time\\)"):
        results.finish_match(actor=college_admin, match=fresh(match))


def test_a_goal_in_extra_time_wins_it(college_admin):
    match = started(college_admin)
    to_full_time(college_admin, match)
    act(college_admin, match, "extra_time")
    score(match, 1, 0)

    match = results.finish_match(actor=college_admin, match=fresh(match))

    assert match.winner == match.home_team
    assert result_line(match) == "COMP won (after extra time)"


def test_still_level_after_extra_time_goes_to_penalties(college_admin):
    match = started(college_admin)
    to_full_time(college_admin, match)
    for action in ("extra_time", "end_et_half", "et_second_half", "end_extra_time"):
        act(college_admin, match, action)
    for side in ("home", "home", "away"):
        penalty(college_admin, match, side)

    match = results.finish_match(actor=college_admin, match=fresh(match))

    assert match.winner == match.home_team
    assert result_line(match) == "COMP won on penalty shoot-out, 2–1 (after extra time)"


# ── Review fix: Finish stops the clock ────────────────


def goal(admin, match):
    return events.record_event(
        actor=admin,
        match=fresh(match),
        stat_type=StatType.objects.get(sport__code="football", code="GOAL"),
        team=match.home_team,
        player=None,
        minute=60,
    )


def test_finish_stops_the_clock_so_a_later_correction_shows_the_penalties(college_admin):
    """Finished mid-half at 1–0; deleting the goal makes it level, so it's live again."""
    match = started(college_admin)
    act(college_admin, match, "start")
    run_for(match, 45 * 60)
    act(college_admin, match, "end_half")
    act(college_admin, match, "second_half")
    run_for(match, 10 * 60)
    scored = goal(college_admin, match)

    match = results.finish_match(actor=college_admin, match=fresh(match))
    assert (match.clock_period, match.clock_running_since) == (P.FULL_TIME, None)
    assert match.clock_banked_seconds >= 10 * 60  # the second half's time is kept

    events.delete_event(actor=college_admin, event=scored)
    match = fresh(match)
    assert match.status == Match.Status.LIVE
    assert results.penalties_due(match) and clock.can_go_to_extra_time(match)


def test_finish_during_extra_time_ends_extra_time(college_admin):
    match = started(college_admin)
    to_full_time(college_admin, match)
    act(college_admin, match, "extra_time")
    score(match, 1, 0)

    match = results.finish_match(actor=college_admin, match=fresh(match))

    assert (match.clock_period, match.clock_running_since) == (P.ET_END, None)
