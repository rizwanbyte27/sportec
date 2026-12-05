"""
P5-11a: player events drive the score in Football, Kabaddi and Cricket
(BR-18–23, FR-32, FR-33). The score is a cache of the events' effects: every
test that changes events also checks it still equals a recount.
"""

import contextlib
import random

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import CommandError, call_command

from apps.competition import events, results, services
from apps.competition.models import Match, PlayerEvent
from apps.competition.tests.helpers import pick_squads
from apps.meet import services as meet
from apps.meet.models import StatType
from apps.meet.tests.factories import PlayerFactory, department, event

pytestmark = pytest.mark.django_db
Stage, Status, ResultType = Match.Stage, Match.Status, Match.ResultType


def stat(sport, code):
    return StatType.objects.get(sport__code=sport, code=code)


def fixture(admin, sport, stage=Stage.FINAL, start=True, codes=("COMP", "MECH")):
    """COMP (home) v MECH (away) in the men's event, one rostered player each, started."""
    ev = event(sport)
    home, away = (meet.create_team(actor=admin, event=ev, department=department(c)) for c in codes)
    for team in (home, away):
        player = PlayerFactory(full_name=f"{team.label} Player", department=team.department)
        meet.add_player(actor=admin, team=team, player=player)
    group = None
    if stage == Stage.GROUP:
        group = services.create_group(actor=admin, event=ev, name="A")
        services.set_group_entries(actor=admin, group=group, teams=[home, away])
    match = services.create_match(
        actor=admin, event=ev, stage=stage, group=group, home_team=home, away_team=away
    )
    return results.start_match(actor=admin, match=pick_squads(admin, match)) if start else match


def player_of(team):
    return team.roster.order_by("pk").first().player


def record(admin, match, sport, code, team, value=1, player="auto", **extra):
    stat_type = stat(sport, code)
    if player == "auto":
        player = None if stat_type.player_rule == "NONE" else player_of(team)
    return events.record_event(
        actor=admin,
        match=match,
        stat_type=stat_type,
        team=team,
        player=player,
        value=value,
        **extra,
    )


def score(match):
    match.refresh_from_db()
    return (match.home_score, match.away_score, match.home_wickets, match.away_wickets)


def assert_cache_matches(match):
    match.refresh_from_db()
    for column, expected in events.recount(match).items():
        assert getattr(match, column) == expected, column


# ── Effects: each type moves the right column (BR-18, BR-20) ──


@pytest.mark.parametrize(
    ("sport", "code", "side", "value", "expected"),
    [
        ("football", "GOAL", "home", 1, (1, 0, None, None)),
        ("football", "OWN_GOAL", "away", 1, (1, 0, None, None)),  # +1 to the opponent
        ("football", "ASSIST", "home", 1, (0, 0, None, None)),  # stat only
        ("cricket", "SIX", "home", 1, (6, 0, 0, 0)),
        ("cricket", "WICKET", "away", 1, (0, 0, 1, 0)),  # bowler's opponent loses a wicket
        ("cricket", "TEAM_RUNS", "home", 2, (2, 0, 0, 0)),
        ("cricket", "EXTRA", "away", 1, (0, 1, 0, 0)),
        ("cricket", "RUNS", "home", 38, (0, 0, 0, 0)),  # a batter's total: already counted
        ("kabaddi", "RAID_POINT", "away", 3, (0, 3, None, None)),  # raid ×3
    ],
)
def test_each_type_moves_the_right_column(college_admin, sport, code, side, value, expected):
    match = fixture(college_admin, sport)
    team = match.home_team if side == "home" else match.away_team

    record(college_admin, match, sport, code, team, value=value)

    assert score(match) == expected
    assert_cache_matches(match)


def test_deleting_an_event_reverses_its_effect(college_admin):
    match = fixture(college_admin, "kabaddi")
    raid = record(college_admin, match, "kabaddi", "RAID_POINT", match.home_team, value=4)

    events.delete_event(actor=college_admin, event=raid)

    assert score(match)[:2] == (0, 0)
    assert not PlayerEvent.objects.exists()


def test_scoring_event_may_leave_the_player_blank(college_admin):
    match = fixture(college_admin, "football")

    goal = record(college_admin, match, "football", "GOAL", match.home_team, player=None)

    assert goal.player is None  # "not recorded": the score is never blocked (BR-19)
    assert score(match)[0] == 1


# ── Rules (BR-19, BR-22, BR-23) ────────────────────────


def test_event_rules_are_checked(college_admin):
    match = fixture(college_admin, "football")
    outsider = PlayerFactory(department=department("COMP"))  # not on COMP's roster
    it = meet.create_team(actor=college_admin, event=match.event, department=department("IT"))

    cases = [
        (dict(stat_type=stat("cricket", "SIX"), team=match.home_team), "stat_type"),
        (dict(stat_type=stat("football", "GOAL"), team=it), "team"),
        (dict(stat_type=stat("football", "GOAL"), team=match.home_team, player=outsider), "player"),
        (dict(stat_type=stat("football", "TACKLE"), team=match.home_team), "player"),  # required
        (dict(stat_type=stat("football", "GOAL"), team=match.home_team, value=2), "value"),
        (dict(stat_type=stat("football", "GOAL"), team=match.home_team, minute=201), "minute"),
    ]
    for kwargs, field in cases:
        with pytest.raises(ValidationError) as exc:
            events.record_event(actor=college_admin, match=match, **kwargs)
        assert field in exc.value.message_dict, kwargs

    assert not PlayerEvent.objects.exists()
    assert score(match)[:2] == (0, 0)


def test_team_events_take_no_player(college_admin):
    match = fixture(college_admin, "cricket")

    with pytest.raises(ValidationError, match="team event: no player"):
        record(
            college_admin,
            match,
            "cricket",
            "EXTRA",
            match.home_team,
            player=player_of(match.home_team),
        )


def test_a_side_has_at_most_ten_wickets(college_admin):
    match = fixture(college_admin, "cricket")
    for _ in range(10):
        record(college_admin, match, "cricket", "WICKET", match.away_team)

    with pytest.raises(ValidationError, match="COMP already has 10 wickets down"):
        record(college_admin, match, "cricket", "WICKET", match.away_team)

    assert score(match)[2] == 10


def test_a_second_runs_entry_replaces_the_first(college_admin):
    match = fixture(college_admin, "cricket")
    first = record(college_admin, match, "cricket", "RUNS", match.home_team, value=30)

    second = record(college_admin, match, "cricket", "RUNS", match.home_team, value=38)

    assert second.pk == first.pk  # BR-23: replaced, not added
    assert list(PlayerEvent.objects.values_list("value", flat=True)) == [38]


# ── When events can change (BR-21) ─────────────────────


def test_no_events_before_the_start(college_admin):
    match = fixture(college_admin, "football", start=False)

    with pytest.raises(ValidationError, match="start it before recording"):
        record(college_admin, match, "football", "GOAL", match.home_team)


def test_a_walkover_has_no_events(college_admin):
    match = fixture(college_admin, "football")
    results.record_walkover(
        actor=college_admin, match=match, winner=match.home_team, result_type=ResultType.WALKOVER
    )

    with pytest.raises(ValidationError, match="walkover, so it has no score"):
        record(college_admin, match, "football", "GOAL", match.home_team)


def test_undo_start_is_refused_once_there_are_events(college_admin):
    match = fixture(college_admin, "football")
    record(college_admin, match, "football", "SAVE", match.away_team)  # 0-0, but a save

    with pytest.raises(ValidationError, match="already has player events"):
        results.undo_start(actor=college_admin, match=match)


def test_sport_admin_outside_the_event_is_refused(college_admin, sport_admin):
    match = fixture(college_admin, "football")

    with pytest.raises(PermissionDenied):
        record(sport_admin, match, "football", "GOAL", match.home_team)


# ── Corrections to a completed match (FR-33) ───────────


def finished(admin, sport, goals, stage=Stage.FINAL):
    """A completed match whose home team scored `goals[0]` and away `goals[1]` events."""
    match = fixture(admin, sport, stage=stage)
    for team, n in ((match.home_team, goals[0]), (match.away_team, goals[1])):
        for _ in range(n):
            record(admin, match, sport, "GOAL", team)
    return results.finish_match(actor=admin, match=match)


def test_a_correction_resettles_the_winner(college_admin):
    match = finished(college_admin, "football", (1, 2))
    assert match.winner == match.away_team

    record(college_admin, match, "football", "GOAL", match.home_team)  # 2-2: level
    match.refresh_from_db()
    assert match.status == Status.LIVE  # a level final needs its decider: reopened

    record(college_admin, match, "football", "GOAL", match.home_team)  # it was really 3-2
    match = results.finish_match(actor=college_admin, match=match)

    assert (match.status, match.winner) == (Status.COMPLETED, match.home_team)
    assert_cache_matches(match)


def test_a_correction_that_keeps_a_winner_stays_completed(college_admin):
    match = finished(college_admin, "football", (1, 3))

    record(college_admin, match, "football", "GOAL", match.home_team)  # it was 2-3

    match.refresh_from_db()
    assert (match.status, match.winner, match.home_score) == (
        Status.COMPLETED,
        match.away_team,
        2,
    )


def test_a_correction_that_levels_a_knockout_reopens_it(college_admin):
    match = finished(college_admin, "football", (2, 1))
    home_goal = match.events.filter(team=match.home_team).first()

    events.delete_event(actor=college_admin, event=home_goal)  # 1-1 in a final

    match.refresh_from_db()
    assert (match.status, match.winner) == (Status.LIVE, None)  # enter the shoot-out next
    assert "penalty shoot-out" in events.reopened_for_decider(match)


def test_a_correction_in_a_group_can_make_a_draw(college_admin):
    match = finished(college_admin, "football", (1, 0), stage=Stage.GROUP)

    events.delete_event(actor=college_admin, event=match.events.get())

    match.refresh_from_db()
    assert (match.status, match.winner, match.home_score) == (Status.COMPLETED, None, 0)


def test_a_correction_cannot_swap_out_a_winner_already_in_the_next_round(college_admin):
    semi = finished(college_admin, "football", (1, 0), stage=Stage.SF)
    it = meet.create_team(actor=college_admin, event=semi.event, department=department("IT"))
    services.create_match(
        actor=college_admin,
        event=semi.event,
        stage=Stage.FINAL,
        home_team=semi.home_team,
        away_team=it,
    )

    with pytest.raises(ValidationError, match="COMP already plays in the Final"):
        events.delete_event(actor=college_admin, event=semi.events.get())

    semi.refresh_from_db()
    assert (semi.status, semi.home_score, semi.events.count()) == (Status.COMPLETED, 1, 1)


def test_a_stat_only_correction_leaves_the_result_alone(college_admin):
    match = finished(college_admin, "football", (2, 1))
    before = (match.status, match.winner_id, match.home_score, match.updated_at)

    assist = record(college_admin, match, "football", "ASSIST", match.home_team)

    match.refresh_from_db()
    assert (match.status, match.winner_id, match.home_score) == before[:3]
    # P5-12: the timeline changed, so live pages polling for changes must see it.
    assert match.updated_at > before[3]

    touched = match.updated_at
    events.delete_event(actor=college_admin, event=assist)
    match.refresh_from_db()
    assert match.updated_at > touched  # a deletion leaves no row: only this shows it


# ── The cache always equals a recount (BR-20) ──────────


def test_cache_equals_recount_after_a_random_mix(college_admin):
    match = fixture(college_admin, "cricket")
    rng = random.Random(20261220)  # fixed seed: the same "random" match every run
    codes = ["FOUR", "SIX", "WICKET", "TEAM_RUNS", "EXTRA"]

    for _ in range(60):
        team = rng.choice([match.home_team, match.away_team])
        existing = list(match.events.all())
        if existing and rng.random() < 0.3:
            events.delete_event(actor=college_admin, event=rng.choice(existing))
            continue
        code = rng.choice(codes)
        value = rng.randint(1, 3) if code == "TEAM_RUNS" else 1
        with contextlib.suppress(ValidationError):  # the 11th wicket: refused, nothing changed
            record(college_admin, match, "cricket", code, team, value=value)

    assert_cache_matches(match)


def test_check_scores_reports_a_score_out_of_step(college_admin, capsys):
    match = fixture(college_admin, "football")
    record(college_admin, match, "football", "GOAL", match.home_team)

    call_command("check_scores")
    assert "All 1 event-scored matches match their events." in capsys.readouterr().out

    Match.objects.filter(pk=match.pk).update(home_score=5)  # someone edited it behind the service
    with pytest.raises(CommandError, match="1 score column"):
        call_command("check_scores")
    assert "home_score is 5, events say 1" in capsys.readouterr().err


def test_the_same_request_key_records_once(college_admin):
    match = fixture(college_admin, "kabaddi")
    key = "6f1c1f36-0000-4000-8000-000000000002"

    first = record(college_admin, match, "kabaddi", "RAID_POINT", match.home_team, request_key=key)
    again = record(college_admin, match, "kabaddi", "RAID_POINT", match.home_team, request_key=key)

    assert (again.pk, again.already_recorded, first.already_recorded) == (first.pk, True, False)
    assert score(match)[0] == 1
