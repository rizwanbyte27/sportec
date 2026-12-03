"""
P5-09 with the database: BR-11 qualification, table deciders (BR-28), results
that change after the knockouts are drawn, and the placement, championship and
medal loaders (BR-09, BR-10, BR-14).
"""

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from apps.competition import awards, results, services, standings
from apps.competition.models import Match, TableDecider
from apps.meet import services as meet_services
from apps.meet.tests.factories import PlayerFactory, department, event

pytestmark = pytest.mark.django_db
Stage, Status, ResultType = Match.Stage, Match.Status, Match.ResultType


def entries(admin, ev, *codes):
    return [
        meet_services.create_team(actor=admin, event=ev, department=department(code))
        for code in codes
    ]


def play(admin, home, away, score, stage=Stage.GROUP, group=None):
    """A completed match with that score (set directly, as player events would)."""
    match = services.create_match(
        actor=admin, event=home.event, stage=stage, group=group, home_team=home, away_team=away
    )
    winner = None if score[0] == score[1] else (home if score[0] > score[1] else away)
    Match.objects.filter(pk=match.pk).update(
        status=Status.COMPLETED, home_score=score[0], away_score=score[1], winner=winner
    )
    match.refresh_from_db()
    return match


@pytest.fixture
def football():
    return event("football")  # groups, then knockouts; top 2 of each group go through


@pytest.fixture
def group_a(college_admin, football):
    """Group A: COMP, MECH and CIVIL. Matches are played by each test."""
    comp, mech, civil = entries(college_admin, football, "COMP", "MECH", "CIVIL")
    group = services.create_group(actor=college_admin, event=football, name="A")
    services.set_group_entries(actor=college_admin, group=group, teams=[comp, mech, civil])
    return group, comp, mech, civil


@pytest.fixture
def finished_group(college_admin, group_a):
    """COMP 1st (6 pts), MECH 2nd (3), CIVIL 3rd (0)."""
    group, comp, mech, civil = group_a
    play(college_admin, comp, mech, (2, 0), group=group)
    play(college_admin, comp, civil, (1, 0), group=group)
    mech_civil = play(college_admin, mech, civil, (1, 0), group=group)
    return group, comp, mech, civil, mech_civil


@pytest.fixture
def level_on_the_line(college_admin, group_a):
    """COMP 1st; MECH and CIVIL level on 1 point and -1 for the second place."""
    group, comp, mech, civil = group_a
    play(college_admin, comp, mech, (1, 0), group=group)
    play(college_admin, comp, civil, (1, 0), group=group)
    play(college_admin, mech, civil, (0, 0), group=group)
    return group, comp, mech, civil


def semi(admin, home, away):
    return services.create_match(
        actor=admin, event=home.event, stage=Stage.SF, home_team=home, away_team=away
    )


# ── BR-11: only qualifiers play the knockouts ──────────


def test_knockouts_wait_for_the_group_to_finish(college_admin, group_a):
    group, comp, mech, civil = group_a
    play(college_admin, comp, mech, (1, 0), group=group)

    with pytest.raises(ValidationError) as exc:
        semi(college_admin, comp, mech)

    assert exc.value.message_dict["home_team"] == ["Group A isn't finished: 2 matches to play."]


def test_only_the_top_two_go_through(college_admin, finished_group, football):
    group, comp, mech, civil, _ = finished_group
    (it,) = entries(college_admin, football, "IT")  # entered, but in no group

    assert semi(college_admin, comp, mech).stage == Stage.SF
    with pytest.raises(ValidationError) as exc:
        semi(college_admin, it, civil)

    errors = exc.value.message_dict
    assert errors["home_team"] == ["IT is in no group, so it can't play the knockouts."]
    assert errors["away_team"] == ["CIVIL finished 3rd in Group A; only the top 2 go through."]


def test_a_tie_on_the_line_waits_for_the_decider(college_admin, level_on_the_line):
    group, comp, mech, civil = level_on_the_line

    with pytest.raises(ValidationError, match="level on the qualifying line"):
        semi(college_admin, comp, civil)

    services.record_table_decider(actor=college_admin, teams=[civil, mech])  # CIVIL won it

    assert semi(college_admin, comp, civil).away_team == civil
    table = standings.group_table(group)
    assert [(r.team.label, r.rank) for r in table.rows] == [("COMP", 1), ("CIVIL", 2), ("MECH", 3)]
    assert TableDecider.objects.get(team=civil).recorded_by == college_admin


def test_decider_only_for_the_entries_level_on_the_line(college_admin, group_a, level_on_the_line):
    group, comp, mech, civil = level_on_the_line

    with pytest.raises(ValidationError, match="aren't level"):
        services.record_table_decider(actor=college_admin, teams=[comp, mech])
    with pytest.raises(ValidationError, match="aren't level"):
        services.record_table_decider(actor=college_admin, teams=[mech, civil, comp])
    with pytest.raises(ValidationError, match="at least two"):
        services.record_table_decider(actor=college_admin, teams=[mech])


def test_decider_waits_for_the_last_match(college_admin, group_a):
    group, comp, mech, civil = group_a
    play(college_admin, mech, civil, (0, 0), group=group)

    with pytest.raises(ValidationError, match="Finish every match"):
        services.record_table_decider(actor=college_admin, teams=[mech, civil])


def test_sport_admin_records_deciders_only_in_own_events(sport_admin, level_on_the_line):
    group, comp, mech, civil = level_on_the_line

    with pytest.raises(PermissionDenied):
        services.record_table_decider(actor=sport_admin, teams=[civil, mech])


# ── Changes after the knockouts are drawn (BR-10 meets BR-11) ──


def test_correction_that_would_knock_out_a_drawn_entry_is_refused(college_admin, finished_group):
    group, comp, mech, civil, mech_civil = finished_group
    semi(college_admin, comp, mech)

    # Awarding MECH v CIVIL to CIVIL would put CIVIL 2nd and MECH 3rd.
    with pytest.raises(ValidationError, match="MECH already plays in the Semi-final"):
        results.record_walkover(
            actor=college_admin, match=mech_civil, winner=civil, result_type=ResultType.WALKOVER
        )

    mech_civil.refresh_from_db()
    assert (mech_civil.winner, mech_civil.result_type) == (mech, ResultType.PLAYED)  # rolled back


def test_correction_that_keeps_the_qualifiers_is_allowed(college_admin, finished_group):
    group, comp, mech, civil, mech_civil = finished_group
    semi(college_admin, comp, mech)

    results.record_walkover(
        actor=college_admin, match=mech_civil, winner=mech, result_type=ResultType.WALKOVER
    )

    assert standings.group_table(group).top(2) == [comp, mech]


def test_changing_a_decider_cannot_swap_out_a_drawn_entry(college_admin, level_on_the_line):
    group, comp, mech, civil = level_on_the_line
    services.record_table_decider(actor=college_admin, teams=[civil, mech])
    semi(college_admin, comp, civil)

    with pytest.raises(ValidationError, match="CIVIL already plays in the Semi-final"):
        services.record_table_decider(actor=college_admin, teams=[mech, civil])

    assert TableDecider.objects.get(team=civil).rank_in_tie == 1


def test_no_new_groups_once_knockouts_are_drawn(college_admin, football):
    comp, mech = entries(college_admin, football, "COMP", "MECH")
    semi(college_admin, comp, mech)  # no groups: this event goes straight to knockouts

    with pytest.raises(ValidationError, match="already has knockout fixtures"):
        services.create_group(actor=college_admin, event=football, name="A")


# ── One final per event; league entries meet once ──────


def test_an_event_has_one_final(college_admin, football):
    comp, mech, it = entries(college_admin, football, "COMP", "MECH", "IT")
    services.create_match(
        actor=college_admin, event=football, stage=Stage.FINAL, home_team=comp, away_team=mech
    )

    with pytest.raises(ValidationError, match="already has a final"):
        services.create_match(
            actor=college_admin, event=football, stage=Stage.FINAL, home_team=comp, away_team=it
        )


def test_league_entries_meet_once(college_admin):
    league = event("cricket", gender="F")
    comp, mech = entries(college_admin, league, "COMP", "MECH")
    services.create_match(
        actor=college_admin, event=league, stage=Stage.LEAGUE, home_team=comp, away_team=mech
    )

    with pytest.raises(ValidationError, match="already meet in the league"):
        services.create_match(
            actor=college_admin, event=league, stage=Stage.LEAGUE, home_team=mech, away_team=comp
        )


# ── Placements, championship and medals from the database ──


def points(table):
    return {s.department.short_code: s.points for s in table if s.points}


def test_championship_follows_finals_and_corrections(college_admin, football):
    comp, mech = entries(college_admin, football, "COMP", "MECH")
    final = play(college_admin, comp, mech, (2, 1), stage=Stage.FINAL)
    chess = event("chess")
    comp_chess, it_chess = entries(college_admin, chess, "COMP", "IT")
    play(college_admin, comp_chess, it_chess, (0, 1), stage=Stage.FINAL)

    assert points(standings.championship()) == {"COMP": 6, "MECH": 3, "IT": 3}  # 5 + 1, 3, 3

    results.record_walkover(  # BR-10: the final's result changes, the championship follows
        actor=college_admin, match=final, winner=mech, result_type=ResultType.DISQUALIFIED
    )
    assert points(standings.championship()) == {"MECH": 5, "COMP": 4, "IT": 3}


def test_league_event_is_placed_from_its_table(college_admin):
    league = event("cricket", gender="F")
    comp, mech, it = entries(college_admin, league, "COMP", "MECH", "IT")
    play(college_admin, comp, mech, (50, 40), stage=Stage.LEAGUE)
    play(college_admin, comp, it, (60, 30), stage=Stage.LEAGUE)
    assert standings.placements() == []  # MECH v IT still to play

    play(college_admin, mech, it, (45, 44), stage=Stage.LEAGUE)

    (placement,) = standings.placements()
    assert (placement.winner, placement.runner_up) == (comp, mech)


def test_finalists_rosters_get_gold_and_silver(college_admin, football):
    comp, mech = entries(college_admin, football, "COMP", "MECH")
    gold = PlayerFactory(full_name="Gold Player", department=department("COMP"))
    silver = PlayerFactory(full_name="Silver Player", department=department("MECH"))
    meet_services.add_player(actor=college_admin, team=comp, player=gold)
    meet_services.add_player(actor=college_admin, team=mech, player=silver)
    play(college_admin, comp, mech, (3, 0), stage=Stage.FINAL)

    table = awards.sportec_awards("M")

    assert [(r.player.full_name, r.gold, r.silver, r.events_played, r.rank) for r in table] == [
        ("Gold Player", 1, 0, 1, 1),
        ("Silver Player", 0, 1, 1, 2),
    ]
    assert awards.sportec_awards("F") == []
