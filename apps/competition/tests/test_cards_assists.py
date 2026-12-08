"""P5-23: football cards (BR-39) and goal assists saved with their goal."""

import uuid

import pytest
from django.core.exceptions import ValidationError

from apps.competition import events, results
from apps.competition.models import Match, PlayerEvent
from apps.competition.tests.test_results import new_match
from apps.meet.models import StatType
from apps.meet.tests.factories import PlayerFactory, department

pytestmark = pytest.mark.django_db


def started(admin):
    return results.start_match(actor=admin, match=new_match(admin, "football"))


def players(team):
    return [e.player for e in team.roster.order_by("pk")]


def record(admin, match, code, team, player, **kwargs):
    return events.record_event(
        actor=admin,
        match=match,
        stat_type=StatType.objects.get(sport__code="football", code=code),
        team=team,
        player=player,
        **kwargs,
    )


def score(match):
    m = Match.objects.get(pk=match.pk)
    return m.home_score, m.away_score


# ── Cards (BR-39) ─────────────────────────────────────


def test_a_second_yellow_sends_the_player_off(college_admin):
    match = started(college_admin)
    rohan = players(match.home_team)[0]

    record(college_admin, match, "YELLOW_CARD", match.home_team, rohan)
    assert not events.sent_off(match, rohan)
    record(college_admin, match, "YELLOW_CARD", match.home_team, rohan)

    assert events.sent_off(match, rohan)
    with pytest.raises(ValidationError, match="was sent off in this match"):
        record(college_admin, match, "GOAL", match.home_team, rohan)
    with pytest.raises(ValidationError, match="was sent off in this match"):
        record(college_admin, match, "YELLOW_CARD", match.home_team, rohan)


def test_a_red_card_sends_the_player_off_at_once(college_admin):
    match = started(college_admin)
    rohan = players(match.home_team)[0]

    record(college_admin, match, "RED_CARD", match.home_team, rohan)

    assert events.sent_off(match, rohan)
    assert not events.sent_off(match, players(match.home_team)[1])  # only them


def test_undoing_the_second_yellow_brings_the_player_back(college_admin):
    match = started(college_admin)
    rohan = players(match.home_team)[0]
    record(college_admin, match, "YELLOW_CARD", match.home_team, rohan)
    second = record(college_admin, match, "YELLOW_CARD", match.home_team, rohan)

    events.delete_event(actor=college_admin, event=second)

    assert not events.sent_off(match, rohan)
    record(college_admin, match, "GOAL", match.home_team, rohan)
    assert score(match) == (1, 0)


def test_cards_dont_change_the_score_and_the_timeline_marks_a_sending_off(college_admin):
    match = started(college_admin)
    rohan, kunal = players(match.home_team)[:2]
    record(college_admin, match, "YELLOW_CARD", match.home_team, rohan, minute=10)
    record(college_admin, match, "YELLOW_CARD", match.home_team, rohan, minute=40)
    record(college_admin, match, "RED_CARD", match.home_team, kunal, minute=50)

    lines = [text for _, text in events.timeline(match.events.order_by("created_at", "pk"))]

    assert score(match) == (0, 0)
    assert not lines[0].endswith("sent off")
    assert lines[1].endswith("· 2nd yellow: sent off")
    assert lines[2].endswith("· sent off")


def test_a_card_needs_a_player(college_admin):
    match = started(college_admin)

    with pytest.raises(ValidationError, match="Pick the player"):
        record(college_admin, match, "YELLOW_CARD", match.home_team, None)


# ── Assists ───────────────────────────────────────────


def test_a_goal_and_its_assist_are_saved_and_undone_together(college_admin):
    match = started(college_admin)
    rohan, kunal = players(match.home_team)[:2]

    goal = record(college_admin, match, "GOAL", match.home_team, rohan, minute=23, assist=kunal)

    assist = PlayerEvent.objects.get(stat_type__code="ASSIST")
    assert (assist.linked_to, assist.player, assist.team, assist.minute) == (
        goal,
        kunal,
        match.home_team,
        23,
    )
    assert (
        events.describe_with_links(goal)
        == f"23' · Goal · {rohan.full_name} (COMP), assist {kunal.full_name}"
    )
    assert score(match) == (1, 0)

    events.delete_event(actor=college_admin, event=goal)

    assert (score(match), PlayerEvent.objects.count()) == ((0, 0), 0)


def test_assist_rules(college_admin):
    match = started(college_admin)
    rohan, kunal = players(match.home_team)[:2]
    other_side = players(match.away_team)[0]
    outsider = PlayerFactory(department=department("COMP"))  # not in the squad

    cases = [
        ("GOAL", rohan, "can't assist their own goal"),
        ("GOAL", other_side, "not in COMP's squad"),
        ("GOAL", outsider, "not in COMP's squad"),
        ("PENALTY_GOAL", kunal, "has no assist"),
    ]
    for code, assister, message in cases:
        with pytest.raises(ValidationError, match=message):
            record(college_admin, match, code, match.home_team, rohan, assist=assister)
    record(college_admin, match, "RED_CARD", match.home_team, kunal)
    with pytest.raises(ValidationError, match="was sent off"):
        record(college_admin, match, "GOAL", match.home_team, rohan, assist=kunal)

    assert score(match) == (0, 0)
    assert not PlayerEvent.objects.filter(stat_type__code__in=["GOAL", "ASSIST"]).exists()


def test_a_goal_by_someone_unknown_can_still_have_an_assist(college_admin):
    match = started(college_admin)
    kunal = players(match.home_team)[1]

    record(college_admin, match, "GOAL", match.home_team, None, assist=kunal)

    assert PlayerEvent.objects.get(stat_type__code="ASSIST").player == kunal


def test_a_double_tap_saves_one_goal_and_one_assist(college_admin):
    match = started(college_admin)
    rohan, kunal = players(match.home_team)[:2]
    key = uuid.uuid4()

    record(college_admin, match, "GOAL", match.home_team, rohan, assist=kunal, request_key=key)
    record(college_admin, match, "GOAL", match.home_team, rohan, assist=kunal, request_key=key)

    assert PlayerEvent.objects.count() == 2 and score(match) == (1, 0)


# ── Review fix: an earlier event entered late ─────────


def test_an_earlier_goal_entered_late_is_kept_after_a_sending_off(college_admin):
    match = started(college_admin)
    rohan, kunal = players(match.home_team)[:2]
    record(college_admin, match, "RED_CARD", match.home_team, rohan, minute=70)

    record(college_admin, match, "GOAL", match.home_team, rohan, minute=30, assist=kunal)

    assert score(match) == (1, 0)
    with pytest.raises(ValidationError, match="was sent off"):  # after the red: refused
        record(college_admin, match, "GOAL", match.home_team, rohan, minute=75)
    with pytest.raises(ValidationError, match="was sent off"):  # no minute: can't place it
        record(college_admin, match, "GOAL", match.home_team, rohan)


def test_a_finished_match_can_be_corrected_before_the_sending_off(college_admin):
    match = started(college_admin)
    rohan, kunal = players(match.home_team)[:2]
    record(college_admin, match, "GOAL", match.home_team, kunal, minute=10)
    record(college_admin, match, "YELLOW_CARD", match.home_team, rohan, minute=40)
    record(college_admin, match, "YELLOW_CARD", match.home_team, rohan, minute=60)
    results.finish_match(actor=college_admin, match=Match.objects.get(pk=match.pk))

    record(college_admin, match, "GOAL", match.home_team, rohan, minute=50)  # one yellow by then

    assert score(match) == (2, 0)
    with pytest.raises(ValidationError, match="was sent off"):
        record(college_admin, match, "GOAL", match.home_team, rohan, minute=61)


def test_a_card_without_a_minute_always_counts(college_admin):
    match = started(college_admin)
    rohan = players(match.home_team)[0]
    record(college_admin, match, "RED_CARD", match.home_team, rohan)  # minute unknown

    with pytest.raises(ValidationError, match="was sent off"):
        record(college_admin, match, "GOAL", match.home_team, rohan, minute=5)
