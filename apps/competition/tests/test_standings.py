"""
P5-09: the table maths as pure functions (BR-08, BR-09, BR-15, BR-27, BR-28).

Plain stand-in objects, no database: these pin down every tie-breaker.
"""

from types import SimpleNamespace as Obj

from apps.competition.awards import rank_medals
from apps.competition.models import ResultType, Status
from apps.competition.standings import (
    Placement,
    build_table,
    placement_from_league,
    rank_championship,
)

FOOTBALL = Obj(win_points=3, draw_points=1, loss_points=0)
VOLLEYBALL = Obj(win_points=2, draw_points=0, loss_points=0)

A, B, C, D = (Obj(pk=n, label=label) for n, label in enumerate("ABCD", start=1))


def higher(home, away, home_score, away_score):
    if home_score == away_score:
        return None
    return home if home_score > away_score else away


def result(home, away, home_score, away_score, winner="score", status=Status.COMPLETED):
    if winner == "score":
        winner = higher(home, away, home_score, away_score)
    return Obj(
        home_team_id=home.pk,
        away_team_id=away.pk,
        home_score=home_score,
        away_score=away_score,
        winner_id=winner.pk if winner else None,
        status=status,
        result_type=ResultType.PLAYED,
    )


def walkover(home, away, winner):
    match = result(home, away, 0, 0, winner=winner)
    match.result_type = ResultType.WALKOVER
    return match


def order(table):
    return [(row.team.label, row.rank) for row in table.rows]


# ── Counting ───────────────────────────────────────────


def test_win_draw_and_loss_use_the_sports_points():
    table = build_table([A, B, C], [result(A, B, 2, 0), result(B, C, 1, 1)], FOOTBALL)

    a, b, c = (table.row_for(t) for t in (A, B, C))
    assert (a.played, a.won, a.points, a.score_for, a.difference) == (1, 1, 3, 2, 2)
    assert (b.played, b.drawn, b.lost, b.points, b.difference) == (2, 1, 1, 1, -2)
    assert (c.drawn, c.points) == (1, 1)
    assert table.matches_left == 1


def test_walkover_is_a_win_and_a_loss_with_no_score():
    table = build_table([A, B], [walkover(A, B, winner=B)], FOOTBALL)

    b, a = table.rows
    assert (b.team, b.won, b.points, b.score_for, b.difference) == (B, 1, 3, 0, 0)
    assert (a.lost, a.score_against) == (1, 0)


def test_only_completed_matches_count():
    live = result(A, B, 5, 0, status=Status.LIVE)
    scheduled = result(A, C, 0, 0, winner=None, status=Status.SCHEDULED)

    table = build_table([A, B, C], [live, scheduled], FOOTBALL)

    assert all(row.played == 0 for row in table.rows)
    assert table.matches_left == 3 and not table.finished


def test_a_winner_after_a_level_score_takes_the_win_points():
    # A level group match settled by a decider (sports without draws) is still a win.
    table = build_table([A, B], [result(A, B, 1, 1, winner=B)], VOLLEYBALL)

    assert order(table) == [("B", 1), ("A", 2)]
    assert table.row_for(B).points == 2


# ── Ordering: points, then difference, then the decider (BR-08, BR-28) ──


def test_points_beat_score_difference():
    # A: one big win and a loss (3 pts, +4); B: two narrow wins (6 pts, +2).
    matches = [result(A, C, 6, 0), result(B, A, 1, 0), result(B, C, 1, 0)]

    assert order(build_table([A, B, C], matches, FOOTBALL)) == [("B", 1), ("A", 2), ("C", 3)]


def test_score_difference_separates_level_points():
    matches = [result(A, C, 3, 0), result(B, C, 1, 0), result(A, B, 1, 1)]

    assert order(build_table([A, B, C], matches, FOOTBALL)) == [("A", 1), ("B", 2), ("C", 3)]


def level_pair():
    """A and B: 4 points and +1 each, C bottom on 0."""
    return [result(A, C, 1, 0), result(B, C, 1, 0), result(A, B, 2, 2)]


def test_level_entries_share_a_place_until_a_decider():
    table = build_table([A, B, C], level_pair(), FOOTBALL)

    assert order(table) == [("A", 1), ("B", 1), ("C", 3)]
    assert table.needs_decider(1) and table.top(1) is None
    assert not table.needs_decider(2) and table.top(2) == [A, B]  # both go through anyway


def test_decider_orders_the_level_entries():
    table = build_table([A, B, C], level_pair(), FOOTBALL, deciders={B.pk: 1, A.pk: 2})

    assert order(table) == [("B", 1), ("A", 2), ("C", 3)]
    assert table.top(1) == [B]
    assert [row.team for row in table.level_across(1)] == [B, A]  # still level on the scores


def test_decider_never_beats_points_or_difference():
    # A decider recorded for A against B, but B is now clear on difference.
    matches = [result(A, C, 1, 0), result(B, C, 3, 0), result(A, B, 2, 2)]

    table = build_table([A, B, C], matches, FOOTBALL, deciders={A.pk: 1, B.pk: 2})

    assert order(table) == [("B", 1), ("A", 2), ("C", 3)]
    assert table.row_for(A).decider_rank is None  # stale decider ignored


def test_three_way_tie_needs_a_decider_for_every_entry():
    # A, B and C each beat one other 1-0: 3 points and 0 difference each; D lost all.
    matches = [
        result(A, B, 1, 0),
        result(B, C, 1, 0),
        result(C, A, 1, 0),
        result(A, D, 0, 0, winner=A),
        result(B, D, 0, 0, winner=B),
        result(C, D, 0, 0, winner=C),
    ]
    half = build_table([A, B, C, D], matches, FOOTBALL, deciders={A.pk: 1, B.pk: 2})
    full = build_table([A, B, C, D], matches, FOOTBALL, deciders={C.pk: 1, A.pk: 2, B.pk: 3})

    assert [rank for _, rank in order(half)] == [1, 1, 1, 4]  # C has none: still level
    assert order(full) == [("C", 1), ("A", 2), ("B", 3), ("D", 4)]
    assert full.finished and full.top(2) == [C, A]


def test_qualifiers_wait_for_the_last_match():
    table = build_table([A, B, C], [result(A, B, 1, 0), result(A, C, 1, 0)], FOOTBALL)

    assert table.matches_left == 1
    assert table.top(2) is None


def test_league_placement_needs_first_and_second_settled():
    unsettled = build_table([A, B, C], level_pair(), FOOTBALL)
    settled = build_table([A, B, C], level_pair(), FOOTBALL, deciders={A.pk: 2, B.pk: 1})

    assert placement_from_league("league", unsettled) is None
    placement = placement_from_league("league", settled)
    assert (placement.winner, placement.runner_up) == (B, A)


# ── Championship (BR-09) ───────────────────────────────


COMP, MECH, IT = (Obj(pk=n, short_code=code) for n, code in enumerate(["COMP", "MECH", "IT"], 1))


def entry(department):
    return Obj(pk=department.pk * 10, department_id=department.pk)


def placement(category, winner, runner_up):
    return Placement(Obj(sport=Obj(category=category)), entry(winner), entry(runner_up))


def points_for(category):
    return (5, 3) if category == "OUTDOOR" else (3, 1)


def test_championship_adds_winner_and_runner_up_points_by_category():
    found = [placement("OUTDOOR", COMP, MECH), placement("INDOOR", MECH, IT)]

    table = rank_championship([COMP, MECH, IT], found, points_for)

    # MECH: runner-up outdoors (3) + indoor winner (3); IT: indoor runner-up (1).
    assert [(s.department.short_code, s.points, s.rank) for s in table] == [
        ("MECH", 6, 1),
        ("COMP", 5, 2),
        ("IT", 1, 3),
    ]


def test_one_department_can_take_both_places():
    found = [placement("OUTDOOR", COMP, COMP)]

    comp = rank_championship([COMP, MECH], found, points_for)[0]

    assert (comp.points, comp.wins, comp.runner_ups) == (8, 1, 1)


def test_level_departments_share_the_place():
    found = [placement("OUTDOOR", COMP, IT), placement("OUTDOOR", MECH, IT)]

    table = rank_championship([COMP, MECH, IT], found, points_for)

    assert [(s.department.short_code, s.rank) for s in table] == [
        ("IT", 1),
        ("COMP", 2),
        ("MECH", 2),
    ]


# ── Mr./Ms. Sportec (BR-14, BR-15) ─────────────────────


def player(n, name):
    return Obj(pk=n, full_name=name)


def test_medals_rank_by_total_then_gold_then_silver_then_events_played():
    asha, bina, chitra, devi, esha = (
        player(n, name) for n, name in enumerate(["Asha", "Bina", "Chitra", "Devi", "Esha"], 1)
    )
    t1, t2, t3, t4 = (Obj(pk=n) for n in range(1, 5))
    found = [Placement("e1", t1, t2), Placement("e2", t3, t4)]
    rosters = {1: [asha, bina], 2: [chitra, devi], 3: [chitra], 4: [asha, esha]}
    played = {asha.pk: 3, bina.pk: 1, chitra.pk: 2, devi.pk: 1, esha.pk: 1}

    table = rank_medals(found, rosters, played)

    assert [(r.player.full_name, r.gold, r.silver, r.rank) for r in table] == [
        ("Asha", 1, 1, 1),  # 2 medals, 3 events
        ("Chitra", 1, 1, 2),  # 2 medals, 2 events
        ("Bina", 1, 0, 3),
        ("Devi", 0, 1, 4),
        ("Esha", 0, 1, 4),  # level with Devi on everything: shared
    ]
