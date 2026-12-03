"""
The seed migration must produce exactly what the PRD specifies.
pytest-django runs all migrations on the test database, so these rows exist.
"""

import pytest

from apps.meet.models import Department, Event, Gender, MeetInfo, Sport, StatType

pytestmark = pytest.mark.django_db


def test_nine_sports_in_display_order():
    assert list(Sport.objects.values_list("code", flat=True)) == [
        "football",
        "cricket",
        "kabaddi",
        "volleyball",
        "throwball",
        "tug-of-war",
        "chess",
        "carrom",
        "table-tennis",
    ]


def test_sixteen_events_in_total():
    assert Event.objects.count() == 16


@pytest.mark.parametrize(
    ("sport", "genders"),
    [
        ("football", {Gender.MEN}),  # men only (organiser's list, 2026-12-03)
        ("throwball", {Gender.WOMEN}),  # women only
        ("cricket", {Gender.MEN, Gender.WOMEN}),
        ("volleyball", {Gender.MEN, Gender.WOMEN}),
        ("kabaddi", {Gender.MEN, Gender.WOMEN}),
        ("tug-of-war", {Gender.MEN, Gender.WOMEN}),
        ("chess", {Gender.MEN, Gender.WOMEN}),
        ("carrom", {Gender.MEN, Gender.WOMEN}),
        ("table-tennis", {Gender.MEN, Gender.WOMEN}),
    ],
)
def test_which_genders_play_each_sport(sport, genders):
    assert set(Event.objects.filter(sport__code=sport).values_list("gender", flat=True)) == genders


def test_eight_departments_with_short_codes():
    assert dict(Department.objects.values_list("short_code", "name")) == {
        "COMP": "Computer Engineering",
        "AIDS": "Artificial Intelligence & Data Science",
        "EXTC": "Electronics & Telecommunication Engineering",
        "ELEC": "Electronics Engineering",
        "MECH": "Mechanical Engineering",
        "MCT": "Mechatronics Engineering",
        "IT": "Information Technology",
        "CIVIL": "Civil Engineering",
    }


def test_table_tennis_has_no_draws_and_counts_games():
    tt = Sport.objects.get(code="table-tennis")

    assert (tt.score_label, tt.allows_draw, tt.win_points, tt.draw_points) == ("Games", False, 2, 0)


def test_events_start_active_with_two_qualifiers_per_group():
    assert not Event.objects.filter(is_active=False).exists()
    assert set(Event.objects.values_list("qualifiers_per_group", flat=True)) == {2}


@pytest.mark.parametrize(
    ("code", "win", "draw", "loss", "allows_draw"),
    [
        ("football", 3, 1, 0, True),  # BR-08: football 3/1/0
        ("kabaddi", 2, 1, 0, True),
        ("cricket", 2, 1, 0, True),
        ("volleyball", 2, 0, 0, False),  # no draws
        ("throwball", 2, 0, 0, False),
        ("chess", 2, 1, 0, True),
    ],
)
def test_points_rules_per_sport(code, win, draw, loss, allows_draw):
    sport = Sport.objects.get(code=code)

    assert (sport.win_points, sport.draw_points, sport.loss_points) == (win, draw, loss)
    assert sport.allows_draw is allows_draw


def test_only_cricket_uses_wickets_and_only_football_has_penalties():
    assert list(Sport.objects.filter(uses_wickets=True).values_list("code", flat=True)) == [
        "cricket"
    ]
    assert list(Sport.objects.filter(has_penalty_shootout=True).values_list("code", flat=True)) == [
        "football"
    ]


@pytest.mark.parametrize(
    ("sport", "codes"),
    [
        ("football", ["GOAL", "OWN_GOAL", "ASSIST", "SAVE", "TACKLE"]),
        ("cricket", ["FOUR", "SIX", "WICKET", "TEAM_RUNS", "EXTRA", "RUNS"]),
        ("kabaddi", ["RAID_POINT", "BONUS_POINT", "TACKLE_POINT"]),
        ("volleyball", ["SPIKE", "ACE", "BLOCK"]),
        ("throwball", ["POINT"]),
        ("tug-of-war", []),
        ("chess", []),
        ("carrom", []),
        ("table-tennis", []),
    ],
)
def test_stat_types_per_sport(sport, codes):
    # BR-18: the fixed list of event types for each sport, in display order.
    assert list(StatType.objects.filter(sport__code=sport).values_list("code", flat=True)) == codes


def _stat(sport, code):
    return StatType.objects.get(sport__code=sport, code=code)


def test_goal_adds_one_to_own_score_and_scorer_is_optional():
    goal = _stat("football", "GOAL")

    assert (goal.effect_field, goal.effect_amount, goal.effect_side) == ("SCORE", 1, "OWN")
    assert goal.player_rule == "OPTIONAL"  # BR-19: "scorer not recorded" is allowed
    assert goal.changes_score


def test_own_goal_scores_for_the_opponent():
    assert _stat("football", "OWN_GOAL").effect_side == "OPPONENT"


def test_tackle_is_a_stat_only_and_needs_a_player():
    tackle = _stat("football", "TACKLE")

    assert tackle.effect_field == "NONE"
    assert not tackle.changes_score
    assert tackle.player_rule == "REQUIRED"


def test_six_adds_six_runs_and_wicket_counts_against_the_batting_side():
    six = _stat("cricket", "SIX")
    wicket = _stat("cricket", "WICKET")

    assert (six.effect_field, six.effect_amount) == ("SCORE", 6)
    assert (wicket.effect_field, wicket.effect_side) == ("WICKETS", "OPPONENT")


def test_team_runs_have_no_player_and_take_one_to_three():
    team_runs = _stat("cricket", "TEAM_RUNS")

    assert team_runs.player_rule == "NONE"
    assert (team_runs.value_min, team_runs.value_max) == (1, 3)


def test_batter_runs_entry_takes_any_score_and_does_not_change_the_total():
    runs = _stat("cricket", "RUNS")

    assert (runs.value_min, runs.value_max) == (0, 999)
    assert not runs.changes_score  # those runs were already counted (BR-18)


def test_kabaddi_points_take_a_multiplier_up_to_four():
    for code in ("RAID_POINT", "BONUS_POINT", "TACKLE_POINT"):
        stat = _stat("kabaddi", code)
        assert (stat.value_min, stat.value_max) == (1, 4)
        assert stat.changes_score


def test_meet_info_single_row_with_default_placement_points():
    info = MeetInfo.load()

    assert info.pk == 1
    assert (info.points_first, info.points_second, info.points_third, info.points_fourth) == (
        10,
        7,
        5,
        3,
    )


def test_event_names_and_url_slugs():
    women_cricket = Event.objects.get(sport__code="cricket", gender=Gender.WOMEN)

    assert str(women_cricket) == "Cricket (Women)"
    assert women_cricket.gender_slug == "women"
