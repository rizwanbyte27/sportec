"""P5-08: starting, scoring, finishing and correcting matches (BR-07, BR-20, BR-27, BR-29)."""

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from apps.accounts.models import EventAssignment
from apps.competition import results, services
from apps.competition.models import Match
from apps.competition.tests.helpers import pick_squads
from apps.meet import services as meet_services
from apps.meet.tests.factories import department, event

pytestmark = pytest.mark.django_db
Stage, Status, DecidedBy, ResultType = Match.Stage, Match.Status, Match.DecidedBy, Match.ResultType


def new_match(admin, sport, stage=Stage.FINAL, gender="M"):
    """COMP (home) v MECH (away) in that sport's event; a group match gets Group A."""
    ev = event(sport, gender=gender)
    home, away = (
        meet_services.create_team(actor=admin, event=ev, department=department(code))
        for code in ("COMP", "MECH")
    )
    group = None
    if stage == Stage.GROUP:
        group = services.create_group(actor=admin, event=ev, name="A")
        services.set_group_entries(actor=admin, group=group, teams=[home, away])
    match = services.create_match(
        actor=admin, event=ev, stage=stage, group=group, home_team=home, away_team=away
    )
    return pick_squads(admin, match)  # P5-20: a team match needs its squads to start


def live(admin, sport, stage=Stage.FINAL, gender="M", score=None, tiebreak=None):
    """A started match, with its score set directly (as player events would in P5-11)."""
    match = results.start_match(actor=admin, match=new_match(admin, sport, stage, gender))
    fields = {}
    if score:
        fields.update(home_score=score[0], away_score=score[1])
    if tiebreak:
        fields.update(home_tiebreak=tiebreak[0], away_tiebreak=tiebreak[1])
    if match.event.sport.code == "kabaddi":
        # P5-22: kabaddi finishes only at full time. These tests are about results; the
        # clock rule has its own tests (test_clock.py), so the clock is put there directly.
        fields.update(clock_period=Match.ClockPeriod.FULL_TIME)
    Match.objects.filter(pk=match.pk).update(**fields) if fields else None
    match.refresh_from_db()
    return match


# ── Start / undo start ─────────────────────────────────


def test_start_makes_the_match_live(college_admin):
    match = results.start_match(actor=college_admin, match=new_match(college_admin, "cricket"))

    assert match.status == Status.LIVE
    assert (match.home_wickets, match.away_wickets) == (0, 0)  # cricket only
    with pytest.raises(ValidationError, match="is live, so it can't be started"):
        results.start_match(actor=college_admin, match=match)


def test_undo_start_only_while_nothing_is_scored(college_admin):
    match = live(
        college_admin, "chess"
    )  # P5-19: set sports no longer take typed scores; chess still does

    assert results.undo_start(actor=college_admin, match=match).status == Status.SCHEDULED

    match = results.start_match(actor=college_admin, match=match)
    results.adjust_score(actor=college_admin, match=match, side="home", field="score", delta=1)
    with pytest.raises(ValidationError, match="already has a score"):
        results.undo_start(actor=college_admin, match=match)


# ── Manual score controls (FR-28a, BR-20) ──────────────


def test_plus_and_minus_one(college_admin):
    match = live(
        college_admin, "chess"
    )  # P5-19: set sports no longer take typed scores; chess still does

    results.adjust_score(actor=college_admin, match=match, side="away", field="score", delta=1)
    results.adjust_score(actor=college_admin, match=match, side="away", field="score", delta=1)
    match = results.adjust_score(
        actor=college_admin, match=match, side="away", field="score", delta=-1
    )

    assert (match.home_score, match.away_score, match.updated_by) == (0, 1, college_admin)


def test_score_never_goes_below_zero(college_admin):
    match = live(
        college_admin, "chess"
    )  # P5-19: set sports no longer take typed scores; chess still does

    with pytest.raises(ValidationError, match="already 0"):
        results.adjust_score(actor=college_admin, match=match, side="home", field="score", delta=-1)


@pytest.mark.parametrize("sport", ["football", "kabaddi", "cricket"])
def test_event_scored_sports_refuse_manual_scores(college_admin, sport):
    match = live(college_admin, sport)

    with pytest.raises(ValidationError, match="recorded as player events"):
        results.adjust_score(actor=college_admin, match=match, side="home", field="score", delta=1)


def test_scoring_needs_a_live_match(college_admin):
    match = new_match(
        college_admin, "chess"
    )  # P5-19: set sports no longer take typed scores; chess still does

    with pytest.raises(ValidationError, match="is scheduled, so it can't be scored"):
        results.adjust_score(actor=college_admin, match=match, side="home", field="score", delta=1)


def test_shootout_score_only_when_a_level_knockout_needs_it(college_admin):
    level = live(college_admin, "football", score=(1, 1))
    match = results.adjust_score(
        actor=college_admin, match=level, side="home", field="tiebreak", delta=1
    )
    assert (match.home_tiebreak, match.away_tiebreak) == (1, 0)  # first tap starts both at 0

    not_level = live(college_admin, "kabaddi", score=(30, 25))
    with pytest.raises(ValidationError, match="only when a level match needs a winner"):
        results.adjust_score(
            actor=college_admin, match=not_level, side="home", field="tiebreak", delta=1
        )


def test_best_of_three_sports_have_no_tiebreak(college_admin):
    match = live(college_admin, "volleyball")

    with pytest.raises(ValidationError, match="only when a level match"):
        results.adjust_score(
            actor=college_admin, match=match, side="home", field="tiebreak", delta=1
        )


# ── Finish: who won? ───────────────────────────────────


def finish(admin, match, winner=None):
    return results.finish_match(actor=admin, match=match, winner=winner)


def test_higher_score_wins(college_admin):
    match = finish(college_admin, live(college_admin, "volleyball", score=(1, 2)))

    assert (match.status, match.winner, match.decided_by) == (
        Status.COMPLETED,
        match.away_team,
        DecidedBy.NONE,
    )


@pytest.mark.parametrize(
    ("sport", "stage", "gender"),
    [("football", Stage.GROUP, "M"), ("cricket", Stage.LEAGUE, "F")],
)
def test_level_group_or_league_match_is_a_draw_where_allowed(college_admin, sport, stage, gender):
    match = finish(college_admin, live(college_admin, sport, stage, gender, score=(2, 2)))

    assert match.winner is None
    assert match.decided_by == DecidedBy.NONE


@pytest.mark.parametrize(
    ("sport", "stage"), [("volleyball", Stage.GROUP), ("table-tennis", Stage.QF)]
)
def test_best_of_three_sport_cannot_end_level(college_admin, sport, stage):
    match = live(college_admin, sport, stage, score=(1, 1))

    # P5-19: refused because nobody has won 2 sets yet (BR-51).
    with pytest.raises(ValidationError, match="1–1 in sets: a best of 3 needs 2 won"):
        finish(college_admin, match)
    match.refresh_from_db()
    assert match.status == Status.LIVE


@pytest.mark.parametrize(
    ("sport", "tiebreak", "decider", "home_wins"),
    [
        ("football", (4, 3), DecidedBy.PENALTIES, True),
        ("kabaddi", (2, 3), DecidedBy.FIVE_RAIDS, False),
    ],
)
def test_scored_decider_picks_the_winner(college_admin, sport, tiebreak, decider, home_wins):
    match = live(college_admin, sport, score=(1, 1), tiebreak=tiebreak)

    match = finish(college_admin, match, winner=match.away_team)  # ignored: the score decides

    assert match.decided_by == decider
    assert match.winner == (match.home_team if home_wins else match.away_team)


@pytest.mark.parametrize("tiebreak", [None, (3, 3)])
def test_level_knockout_needs_a_decisive_shootout(college_admin, tiebreak):
    match = live(college_admin, "football", score=(0, 0), tiebreak=tiebreak)

    with pytest.raises(ValidationError, match="enter the penalty shoot-out score"):
        finish(college_admin, match)


@pytest.mark.parametrize(
    ("sport", "decider"), [("cricket", DecidedBy.SUPER_OVER), ("chess", DecidedBy.ARMAGEDDON)]
)
def test_admin_picks_the_winner_of_a_super_over_or_armageddon(college_admin, sport, decider):
    match = live(college_admin, sport, score=(1, 1))

    with pytest.raises(ValidationError) as exc:
        finish(college_admin, match)
    assert "winner" in exc.value.message_dict

    match = finish(college_admin, match, winner=match.away_team)
    assert (match.winner, match.decided_by) == (match.away_team, decider)


def test_a_clear_score_drops_a_stale_shootout(college_admin):
    match = live(college_admin, "football", score=(2, 1), tiebreak=(4, 5))

    match = finish(college_admin, match)

    assert (match.winner, match.home_tiebreak) == (match.home_team, None)


# ── Walkover / disqualification (BR-27) ────────────────


@pytest.mark.parametrize("kind", [ResultType.WALKOVER, ResultType.DISQUALIFIED])
def test_walkover_records_a_winner_without_a_score(college_admin, kind):
    match = new_match(college_admin, "football")  # straight from scheduled

    match = results.record_walkover(
        actor=college_admin, match=match, winner=match.home_team, result_type=kind
    )

    assert (match.status, match.result_type, match.winner) == (
        Status.COMPLETED,
        kind,
        match.home_team,
    )
    assert (match.home_score, match.away_score) == (0, 0)


def test_walkover_needs_one_of_the_two_entries(college_admin):
    match = new_match(college_admin, "chess")
    outsider = meet_services.create_team(
        actor=college_admin, event=match.event, department=department("IT")
    )

    with pytest.raises(ValidationError, match="one of the two entries"):
        results.record_walkover(
            actor=college_admin, match=match, winner=outsider, result_type=ResultType.WALKOVER
        )


# ── Corrections (FR-28) ────────────────────────────────


def test_correct_a_manual_score_changes_the_winner(college_admin):
    # P5-19: set sports are corrected by reopening (test_sets.py); chess keeps the form.
    match = finish(college_admin, live(college_admin, "chess", score=(1, 0)))

    match = results.correct_result(actor=college_admin, match=match, home_score=0, away_score=1)

    assert match.winner == match.away_team


def test_event_scored_sport_corrects_scores_through_events(college_admin):
    match = finish(college_admin, live(college_admin, "kabaddi", score=(30, 25)))

    with pytest.raises(ValidationError, match="corrected through the player events"):
        results.correct_result(actor=college_admin, match=match, home_score=25, away_score=30)


def test_correction_needs_a_completed_played_match(college_admin):
    match = live(
        college_admin, "chess"
    )  # P5-19: set sports no longer take typed scores; chess still does
    with pytest.raises(ValidationError, match="is live, so it can't be corrected"):
        results.correct_result(actor=college_admin, match=match, home_score=1, away_score=0)

    walkover = new_match(college_admin, "chess", Stage.SF)  # chess has one final
    walkover = results.record_walkover(
        actor=college_admin,
        match=walkover,
        winner=walkover.home_team,
        result_type=ResultType.WALKOVER,
    )
    with pytest.raises(ValidationError, match="was a walkover"):
        results.correct_result(actor=college_admin, match=walkover, home_score=1, away_score=0)


def test_knockout_winner_already_in_the_next_round_cannot_change(college_admin):
    semi = finish(
        college_admin, live(college_admin, "chess", Stage.SF, score=(1, 0))
    )  # P5-19: set sports no longer take typed scores; chess still does
    other = meet_services.create_team(
        actor=college_admin, event=semi.event, department=department("IT")
    )
    services.create_match(
        actor=college_admin,
        event=semi.event,
        stage=Stage.FINAL,
        home_team=semi.home_team,  # COMP won the semi
        away_team=other,
    )

    with pytest.raises(ValidationError, match="COMP 1 already plays in the Final"):
        results.correct_result(actor=college_admin, match=semi, home_score=0, away_score=1)
    # Fixing the score without changing the winner is fine.
    results.correct_result(actor=college_admin, match=semi, home_score=2, away_score=1)


# ── Permissions (FR-12) ────────────────────────────────


def test_sport_admin_cannot_run_another_events_match(college_admin, sport_admin):
    EventAssignment.objects.create(user=sport_admin, event=event("cricket"))
    match = new_match(college_admin, "volleyball")

    with pytest.raises(PermissionDenied):
        results.start_match(actor=sport_admin, match=match)
    match.refresh_from_db()
    assert match.status == Status.SCHEDULED
