"""
P5-19: set sports (PRD v1.12, BR-31, BR-34, BR-50–BR-53). Points, End set,
best of N, Undo, Reopen to correct, and the settings a match keeps from its start.
"""

import uuid

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction

from apps.accounts.models import EventAssignment
from apps.competition import results, services, sets
from apps.competition.models import MatchSet, ResultType, SetPoint, Stage, Status
from apps.competition.tests.test_results import new_match
from apps.meet import services as meet_services
from apps.meet.models import Event, Scoring, Sport
from apps.meet.tests.factories import department, event

pytestmark = pytest.mark.django_db


def started(admin, sport="volleyball", stage=Stage.FINAL):
    return results.start_match(actor=admin, match=new_match(admin, sport, stage))


def points(admin, match, home=0, away=0):
    for team, n in ((match.home_team, home), (match.away_team, away)):
        for _ in range(n):
            sets.add_point(actor=admin, match=match, team=team)


def play_set(admin, match, home, away):
    points(admin, match, home, away)
    return sets.end_set(actor=admin, match=match)


def refreshed(match):
    match.refresh_from_db()
    return match


# ── Seed and settings (BR-34, BR-51) ──────────────────


def test_each_sport_has_its_scoring_and_set_sports_are_best_of_3():
    scoring = dict(Sport.objects.values_list("code", "scoring"))
    assert scoring == {
        "football": Scoring.EVENTS,
        "cricket": Scoring.EVENTS,
        "kabaddi": Scoring.EVENTS,
        "volleyball": Scoring.SET_POINTS,
        "throwball": Scoring.SET_POINTS,
        "table-tennis": Scoring.SET_POINTS,
        "carrom": Scoring.SET_POINTS,
        "tug-of-war": Scoring.SETS,
        "chess": Scoring.RESULT,
    }
    assert set(
        Event.objects.filter(sport__scoring__in=["SET_POINTS", "SETS"]).values_list(
            "best_of", flat=True
        )
    ) == {3}
    assert (
        not Event.objects.exclude(sport__scoring__in=["SET_POINTS", "SETS"])
        .filter(best_of__isnull=False)
        .exists()
    )


def test_the_database_refuses_an_even_number_of_sets():
    volleyball = event("volleyball")
    volleyball.best_of = 4
    with pytest.raises(IntegrityError), transaction.atomic():
        volleyball.save()


def test_a_setting_must_fit_the_sport():
    volleyball, football = event("volleyball"), event("football")
    volleyball.best_of = None
    football.best_of = 3
    football.set_target = 15

    with pytest.raises(ValidationError) as missing:
        volleyball.full_clean()
    with pytest.raises(ValidationError) as wrong:
        football.full_clean()

    assert "number of sets" in str(missing.value)
    assert set(wrong.value.message_dict) == {"best_of", "set_target"}


def test_a_match_keeps_the_best_of_it_started_with(college_admin):
    match = started(college_admin)
    Event.objects.filter(pk=match.event_id).update(best_of=5)  # changed mid-meet

    play_set(college_admin, match, 1, 0)
    play_set(college_admin, match, 1, 0)

    match = refreshed(match)
    assert (match.best_of, sets.is_decided(match)) == (3, True)


def test_start_opens_the_first_set(college_admin):
    match = started(college_admin)

    assert [(s.number, s.winner_id) for s in match.sets.all()] == [(1, None)]
    assert match.best_of == 3


# ── Points and End set (BR-50) ────────────────────────


def test_end_set_gives_it_to_the_side_with_more_points(college_admin):
    match = started(college_admin)

    ended = play_set(college_admin, match, home=15, away=10)

    match = refreshed(match)
    assert ended.winner == match.home_team
    assert (match.home_score, match.away_score) == (1, 0)
    assert [(line.number, line.home, line.away) for line in sets.lines(match)] == [
        (1, 15, 10),
        (2, 0, 0),  # the next set is open
    ]


def test_a_level_set_cannot_end(college_admin):
    match = started(college_admin)
    points(college_admin, match, 14, 14)

    with pytest.raises(ValidationError, match="Set 1 is level at 14–14"):
        sets.end_set(actor=college_admin, match=match)
    assert refreshed(match).home_score == 0


def test_a_double_tap_counts_one_point(college_admin):
    match = started(college_admin)
    key = uuid.uuid4()

    first = sets.add_point(actor=college_admin, match=match, team=match.home_team, request_key=key)
    second = sets.add_point(actor=college_admin, match=match, team=match.home_team, request_key=key)

    assert (first.already_recorded, second.already_recorded) == (False, True)
    assert SetPoint.objects.count() == 1


def test_a_point_needs_a_team_in_this_match(college_admin):
    match = started(college_admin)
    outsider = meet_services.create_team(
        actor=college_admin, event=match.event, department=department("IT")
    )

    with pytest.raises(ValidationError, match="is not playing in"):
        sets.add_point(actor=college_admin, match=match, team=outsider)


def test_points_only_while_live(college_admin):
    match = new_match(college_admin, "volleyball")

    with pytest.raises(ValidationError, match="sets are scored while it is live"):
        sets.add_point(actor=college_admin, match=match, team=match.home_team)


# ── Decided: no extra set (E1, BR-51) ─────────────────


def test_no_third_set_once_a_side_has_won_two(college_admin):
    match = started(college_admin)
    play_set(college_admin, match, 15, 10)
    play_set(college_admin, match, 15, 12)

    with pytest.raises(ValidationError, match="is decided"):
        sets.add_point(actor=college_admin, match=match, team=match.away_team)
    with pytest.raises(ValidationError, match="is decided"):
        sets.end_set(actor=college_admin, match=match)

    match = results.finish_match(actor=college_admin, match=refreshed(match))
    assert (match.status, match.winner) == (Status.COMPLETED, match.home_team)
    assert match.sets.count() == 2  # no third set was ever opened


def test_finish_is_refused_until_a_side_has_won_enough_sets(college_admin):
    match = started(college_admin)
    play_set(college_admin, match, 15, 10)

    with pytest.raises(ValidationError, match="1–0 in sets: a best of 3 needs 2 won"):
        results.finish_match(actor=college_admin, match=match)


def test_best_of_five_needs_three_sets(college_admin):
    Event.objects.filter(sport__code="table-tennis", gender="M").update(best_of=5)
    match = started(college_admin, "table-tennis")
    for home, away in ((11, 5), (11, 7), (4, 11)):
        play_set(college_admin, match, home, away)

    match = refreshed(match)
    assert not sets.is_decided(match)  # 2–1 isn't enough in a best of 5
    play_set(college_admin, match, 11, 9)
    assert sets.is_decided(refreshed(match))


def test_manual_scores_are_refused_for_set_sports(college_admin):
    match = started(college_admin)

    with pytest.raises(ValidationError, match="won with points and End set"):
        results.adjust_score(actor=college_admin, match=match, side="home", field="score", delta=1)


# ── Tug of war: no points ─────────────────────────────


def test_a_pull_is_won_outright(college_admin):
    match = started(college_admin, "tug-of-war")

    with pytest.raises(ValidationError, match="has no points"):
        sets.add_point(actor=college_admin, match=match, team=match.home_team)
    with pytest.raises(ValidationError, match="Pick who won pull 1"):
        sets.end_set(actor=college_admin, match=match)

    sets.end_set(actor=college_admin, match=match, winner=match.away_team)
    assert refreshed(match).away_score == 1


# ── Undo (BR-31) ──────────────────────────────────────


def test_undo_removes_the_newest_point(college_admin):
    match = started(college_admin)
    points(college_admin, match, home=2, away=1)

    removed = sets.undo_last(actor=college_admin, match=match)

    assert removed == f"Point to {match.away_team.label} (set 1)"
    assert [(line.home, line.away) for line in sets.lines(match)] == [(2, 0)]


def test_undo_after_end_set_reopens_that_set(college_admin):
    match = started(college_admin)
    play_set(college_admin, match, 15, 10)

    removed = sets.undo_last(actor=college_admin, match=match)

    match = refreshed(match)
    assert removed == f"End of set 1 (won by {match.home_team.label})"
    assert (match.home_score, match.away_score) == (0, 0)
    assert [(line.number, line.home, line.away, line.is_open) for line in sets.lines(match)] == [
        (1, 15, 10, True)  # the empty set 2 is gone
    ]


def test_undo_reopens_the_deciding_set(college_admin):
    match = started(college_admin)
    play_set(college_admin, match, 15, 10)
    play_set(college_admin, match, 15, 10)

    sets.undo_last(actor=college_admin, match=match)

    assert not sets.is_decided(refreshed(match))
    assert sets.open_set(match).number == 2


def test_nothing_to_undo_at_the_start(college_admin):
    with pytest.raises(ValidationError, match="Nothing to undo"):
        sets.undo_last(actor=college_admin, match=started(college_admin))


# ── Reopen to correct (BR-52) ─────────────────────────


def test_reopen_then_correct_the_winner(college_admin):
    match = started(college_admin)
    play_set(college_admin, match, 15, 10)
    play_set(college_admin, match, 15, 10)
    match = results.finish_match(actor=college_admin, match=refreshed(match))

    match = sets.reopen(actor=college_admin, match=match)
    assert (match.status, match.winner) == (Status.LIVE, None)
    sets.undo_last(actor=college_admin, match=match)  # reopens set 2: it was really MECH's
    for _ in range(25):  # its 15 + 10 points
        sets.undo_last(actor=college_admin, match=match)
    play_set(college_admin, match, 10, 15)
    play_set(college_admin, match, 5, 15)
    match = results.finish_match(actor=college_admin, match=refreshed(match))

    assert (match.home_score, match.away_score, match.winner) == (1, 2, match.away_team)


def test_reopen_is_refused_when_the_winner_already_plays_on(college_admin):
    semi = started(college_admin, stage=Stage.SF)
    play_set(college_admin, semi, 15, 10)
    play_set(college_admin, semi, 15, 10)
    semi = results.finish_match(actor=college_admin, match=refreshed(semi))
    other = meet_services.create_team(
        actor=college_admin, event=semi.event, department=department("IT")
    )
    services.create_match(
        actor=college_admin,
        event=semi.event,
        stage=Stage.FINAL,
        home_team=semi.home_team,
        away_team=other,
    )

    with pytest.raises(ValidationError, match="COMP already plays in the Final"):
        sets.reopen(actor=college_admin, match=semi)
    assert refreshed(semi).status == Status.COMPLETED


def test_only_a_finished_played_set_match_reopens(college_admin):
    with pytest.raises(ValidationError, match="Only a finished"):
        sets.reopen(actor=college_admin, match=started(college_admin))
    chess = results.start_match(actor=college_admin, match=new_match(college_admin, "chess"))
    with pytest.raises(ValidationError, match="corrected with the result form"):
        sets.reopen(actor=college_admin, match=chess)


def test_the_result_form_is_refused_for_set_sports(college_admin):
    match = started(college_admin)
    play_set(college_admin, match, 15, 10)
    play_set(college_admin, match, 15, 10)
    match = results.finish_match(actor=college_admin, match=refreshed(match))

    with pytest.raises(ValidationError, match="Reopen to correct"):
        results.correct_result(actor=college_admin, match=match, home_score=0, away_score=2)


# ── Start, walkover, permissions, older matches ───────


def test_undo_start_only_before_the_first_point(college_admin):
    match = started(college_admin)
    match = results.undo_start(actor=college_admin, match=match)
    assert (match.status, match.best_of, match.sets.count()) == (Status.SCHEDULED, None, 0)

    match = results.start_match(actor=college_admin, match=match)
    points(college_admin, match, home=1)
    with pytest.raises(ValidationError, match="already has points"):
        results.undo_start(actor=college_admin, match=match)


def test_a_walkover_has_no_sets(college_admin):
    match = started(college_admin)
    points(college_admin, match, home=3)

    match = results.record_walkover(
        actor=college_admin, match=match, winner=match.away_team, result_type=ResultType.WALKOVER
    )

    assert (MatchSet.objects.count(), SetPoint.objects.count()) == (0, 0)


def test_sport_admin_outside_the_event_cannot_score_sets(college_admin, sport_admin):
    match = started(college_admin)
    EventAssignment.objects.create(user=sport_admin, event=event("cricket"))

    with pytest.raises(PermissionDenied):
        sets.add_point(actor=sport_admin, match=match, team=match.home_team)
    with pytest.raises(PermissionDenied):
        sets.undo_last(actor=sport_admin, match=match)
    assert SetPoint.objects.count() == 0


def test_a_match_started_before_p5_19_continues_with_its_next_set(college_admin):
    match = new_match(college_admin, "volleyball")
    match.status, match.home_score = Status.LIVE, 1  # live at deploy: 1–0 in sets, no rows
    match.save()

    sets.add_point(actor=college_admin, match=match, team=match.away_team)

    assert [line.number for line in sets.lines(match)] == [2]
    assert sets.sets_to_win(refreshed(match)) == 2  # the event's best of 3


# ── Review fixes ──────────────────────────────────────


def finished_before_p5_19(admin, home=2, away=0):
    """A set match finished with a typed score, before sets were recorded."""
    match = started(admin)
    match.sets.all().delete()
    match.best_of = None
    match.save()
    match.home_score, match.away_score = home, away
    match.save()
    return results.finish_match(actor=admin, match=refreshed(match))


def test_an_older_finished_set_match_is_corrected_with_the_form(college_admin):
    match = finished_before_p5_19(college_admin)

    with pytest.raises(ValidationError, match="scored before sets were recorded"):
        sets.reopen(actor=college_admin, match=match)
    with pytest.raises(ValidationError, match="one side has 2 sets and the other fewer"):
        results.correct_result(actor=college_admin, match=match, home_score=3, away_score=0)
    match = results.correct_result(actor=college_admin, match=match, home_score=1, away_score=2)

    assert match.winner == match.away_team


def test_the_database_allows_one_open_set_per_match(college_admin):
    match = started(college_admin)  # set 1 is open

    with pytest.raises(IntegrityError), transaction.atomic():
        MatchSet.objects.create(match=match, number=2)


# ── A stale or repeated End set (demo finding, 2026-12-09) ─────


def test_a_double_tap_on_end_pull_counts_one_pull(college_admin):
    # Without the set number, the second tap ended pull 2 too and decided the match 2–0.
    match = started(college_admin, "tug-of-war")

    sets.end_set(actor=college_admin, match=match, winner=match.home_team, expected=1)
    with pytest.raises(ValidationError, match="Pull 1 has already ended"):
        sets.end_set(actor=college_admin, match=match, winner=match.home_team, expected=1)

    match = refreshed(match)
    assert (match.home_score, match.away_score) == (1, 0)
    assert [line.number for line in sets.lines(match)] == [1, 2]


def test_a_stale_end_set_leaves_the_next_set_alone(college_admin):
    match = started(college_admin)
    points(college_admin, match, home=2, away=1)
    sets.end_set(actor=college_admin, match=match, expected=1)
    points(college_admin, match, home=3, away=5)  # set 2 under way

    with pytest.raises(ValidationError, match="Set 1 has already ended"):
        sets.end_set(actor=college_admin, match=match, expected=1)

    assert (refreshed(match).home_score, match.away_score) == (1, 0)
    assert sets.open_set(match).number == 2
    assert sets.end_set(actor=college_admin, match=match, expected=2).winner == match.away_team


def test_a_stale_end_set_after_the_match_is_decided_says_so(college_admin):
    match = started(college_admin)
    play_set(college_admin, match, 2, 0)
    points(college_admin, match, home=2)
    sets.end_set(actor=college_admin, match=match, expected=2)

    with pytest.raises(ValidationError, match="Set 2 has already ended"):
        sets.end_set(actor=college_admin, match=match, expected=2)


def test_an_older_live_match_without_set_rows_ends_its_next_pull(college_admin):
    match = new_match(college_admin, "tug-of-war")
    match.status, match.home_score = Status.LIVE, 1  # live at deploy: no set rows yet
    match.save()

    ended = sets.end_set(actor=college_admin, match=match, winner=match.away_team, expected=2)

    assert (ended.number, refreshed(match).away_score) == (2, 1)
