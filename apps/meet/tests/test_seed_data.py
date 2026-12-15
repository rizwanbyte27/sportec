"""
The seed migration must produce exactly what the Sportec rulebook and the
organiser's list specify (PRD v1.5). pytest-django runs all migrations on the
test database, so these rows exist.
"""

import pytest

from apps.meet.models import Department, Event, Gender, MeetInfo, Sport, StatType

pytestmark = pytest.mark.django_db


# ── Sports ────────────────────────────────────────────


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


def test_chess_carrom_and_table_tennis_are_indoor_the_rest_outdoor():
    indoor = set(Sport.objects.filter(category="INDOOR").values_list("code", flat=True))

    assert indoor == {"chess", "carrom", "table-tennis"}
    assert Sport.objects.filter(category="OUTDOOR").count() == 6


@pytest.mark.parametrize(
    ("code", "win", "draw", "loss", "allows_draw"),
    [
        ("football", 3, 1, 0, True),  # rulebook: 3 / 1 / 0
        ("kabaddi", 2, 1, 0, True),
        ("cricket", 2, 1, 0, True),
        ("volleyball", 2, 0, 0, False),  # best of 3 sets: always a winner
        ("throwball", 2, 0, 0, False),
        ("tug-of-war", 2, 0, 0, False),  # best of 3 pulls
        ("chess", 2, 0, 0, False),  # a draw goes to Armageddon, which has a winner
        ("table-tennis", 2, 0, 0, False),
    ],
)
def test_points_rules_per_sport(code, win, draw, loss, allows_draw):
    sport = Sport.objects.get(code=code)

    assert (sport.win_points, sport.draw_points, sport.loss_points) == (win, draw, loss)
    assert sport.allows_draw is allows_draw


def test_only_cricket_uses_wickets():
    assert list(Sport.objects.filter(uses_wickets=True).values_list("code", flat=True)) == [
        "cricket"
    ]


# ── Events ────────────────────────────────────────────


def test_eighteen_events_in_display_order():
    assert [str(e) for e in Event.objects.all()] == [
        "Football (Men)",
        "Cricket (Men)",
        "Cricket (Women)",
        "Kabaddi (Men)",
        "Kabaddi (Women)",
        "Volleyball (Men)",
        "Volleyball (Women)",
        "Throwball (Women)",
        "Tug of War (Men)",
        "Tug of War (Women)",
        "Chess (Men)",
        "Chess (Women)",
        "Carrom Doubles (Men)",
        "Carrom Doubles (Women)",
        "Carrom Singles (Men)",
        "Carrom Singles (Women)",
        "Table Tennis (Men)",
        "Table Tennis (Women)",
    ]


def _event(sport, gender, discipline=""):
    return Event.objects.get(sport__code=sport, gender=gender, discipline=discipline)


@pytest.mark.parametrize(
    ("sport", "gender", "squad_min", "squad_max"),
    [
        ("football", Gender.MEN, 9, 13),  # 9 + 4 subs
        ("cricket", Gender.MEN, 11, 16),  # 11 + 5
        ("cricket", Gender.WOMEN, 7, 10),  # 7 + 3 (box cricket)
        ("kabaddi", Gender.MEN, 7, 12),  # 7 + 5
        ("volleyball", Gender.WOMEN, 6, 10),  # 6 + 4
        ("throwball", Gender.WOMEN, 7, 11),  # 7 + 4
        ("tug-of-war", Gender.MEN, 8, 11),  # 8 + 3
    ],
)
def test_team_squad_sizes_follow_the_rulebook(sport, gender, squad_min, squad_max):
    event = _event(sport, gender)

    assert event.entry_kind == "TEAM"
    assert (event.squad_min, event.squad_max) == (squad_min, squad_max)
    assert event.max_entries_per_department == 1  # BR-01: one team per department


@pytest.mark.parametrize(
    ("sport", "discipline", "kind", "players"),
    [
        ("chess", "", "SINGLES", 1),
        ("table-tennis", "", "SINGLES", 1),
        ("carrom", "Singles", "SINGLES", 1),
        ("carrom", "Doubles", "DOUBLES", 2),
    ],
)
def test_individual_events_allow_several_entries_per_department(sport, discipline, kind, players):
    for gender in (Gender.MEN, Gender.WOMEN):
        event = _event(sport, gender, discipline)

        assert event.entry_kind == kind
        assert event.squad_min == event.squad_max == players
        assert event.max_entries_per_department > 1


@pytest.mark.parametrize(
    ("sport", "gender", "fmt"),
    [
        ("football", Gender.MEN, "GROUPS_KNOCKOUT"),  # top 2 per group qualify
        ("cricket", Gender.MEN, "GROUPS_KNOCKOUT"),  # league stage, super over in knockouts
        ("cricket", Gender.WOMEN, "LEAGUE"),  # "matches will be played in a league format"
        ("kabaddi", Gender.MEN, "GROUPS_KNOCKOUT"),  # confirmed by the organiser, 2026-12-03
        ("volleyball", Gender.WOMEN, "GROUPS_KNOCKOUT"),  # confirmed
        ("tug-of-war", Gender.MEN, "GROUPS_KNOCKOUT"),  # confirmed: league, then knockout
        ("throwball", Gender.WOMEN, "KNOCKOUT"),
        ("chess", Gender.MEN, "KNOCKOUT"),  # "all the matches will be knockout matches"
        ("table-tennis", Gender.WOMEN, "KNOCKOUT"),
    ],
)
def test_formats_stated_in_the_rulebook(sport, gender, fmt):
    assert _event(sport, gender).format == fmt


def test_carrom_singles_and_doubles_are_both_knockout():
    assert set(Event.objects.filter(sport__code="carrom").values_list("format", flat=True)) == {
        "KNOCKOUT"
    }


def test_events_start_active_with_two_qualifiers_per_group():
    assert not Event.objects.filter(is_active=False).exists()
    assert set(Event.objects.values_list("qualifiers_per_group", flat=True)) == {2}


def test_event_url_slug():
    assert _event("cricket", Gender.WOMEN).gender_slug == "women"


# ── Stat types ────────────────────────────────────────


@pytest.mark.parametrize(
    ("sport", "codes"),
    [
        # v1.10 Penalty goal; P5-23 (meet.0010) the two cards.
        (
            "football",
            [
                "GOAL",
                "PENALTY_GOAL",
                "OWN_GOAL",
                "YELLOW_CARD",
                "RED_CARD",
                "ASSIST",
                "SAVE",
                "TACKLE",
            ],
        ),
        # P5-21 (competition.0008): ball by scoring ball, for the batting side.
        ("cricket", ["BAT", "WIDE", "NO_BALL", "BYE", "LEG_BYE", "WICKET", "SWAP"]),
        ("kabaddi", ["RAID_POINT", "BONUS_POINT", "TACKLE_POINT", "ALL_OUT"]),  # P5-22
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


def test_penalty_goal_scores_like_a_goal():
    # PRD v1.10: a penalty kick during the match. Shoot-out kicks are not events.
    penalty, goal = _stat("football", "PENALTY_GOAL"), _stat("football", "GOAL")
    fields = ("effect_field", "effect_amount", "effect_side", "player_rule", "value_max")

    assert penalty.label == "Penalty goal"
    assert [getattr(penalty, f) for f in fields] == [getattr(goal, f) for f in fields]


def test_own_goal_scores_for_the_opponent():
    assert _stat("football", "OWN_GOAL").effect_side == "OPPONENT"


def test_tackle_is_a_stat_only_and_needs_a_player():
    tackle = _stat("football", "TACKLE")

    assert tackle.effect_field == "NONE"
    assert not tackle.changes_score
    assert tackle.player_rule == "REQUIRED"


def test_cricket_runs_go_to_a_batter_and_a_wicket_to_the_batting_side():
    # P5-21: replaces Four/Six/Team runs/Extra/Batter's runs (BR-23 -> BR-49).
    runs, wicket = _stat("cricket", "BAT"), _stat("cricket", "WICKET")

    assert (runs.effect_field, runs.effect_amount, runs.player_rule) == ("SCORE", 1, "REQUIRED")
    assert (runs.value_min, runs.value_max) == (0, 6)  # P5-29: 0 is a dot ball (was 1, 6)
    assert (wicket.effect_field, wicket.effect_side, wicket.player_rule) == (
        "WICKETS",
        "OWN",
        "REQUIRED",
    )


def test_cricket_extras_have_no_player_and_swap_changes_no_score():
    for code, high in (("WIDE", 5), ("NO_BALL", 7), ("BYE", 4), ("LEG_BYE", 4)):
        extra = _stat("cricket", code)
        assert (extra.player_rule, extra.value_min, extra.value_max) == ("NONE", 1, high)
        assert extra.changes_score
    assert not _stat("cricket", "SWAP").changes_score


def test_kabaddi_points_as_the_developer_confirmed():
    # P5-22 (competition.0009): raid 1–4 and bonus 1 name the raider; tackle 1–2
    # (2 = super tackle); All out is +2 for a team, no player.
    expected = {
        "RAID_POINT": ("REQUIRED", 1, 4, 1),
        "BONUS_POINT": ("REQUIRED", 1, 1, 1),
        "TACKLE_POINT": ("OPTIONAL", 1, 2, 1),
        "ALL_OUT": ("NONE", 1, 1, 2),
    }
    for code, (rule, low, high, amount) in expected.items():
        stat = _stat("kabaddi", code)
        assert (stat.player_rule, stat.value_min, stat.value_max, stat.effect_amount) == (
            rule,
            low,
            high,
            amount,
        ), code


# ── Departments and meet info ─────────────────────────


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


def test_championship_points_follow_the_rulebook():
    info = MeetInfo.load()

    assert info.points_for("OUTDOOR") == (5, 3)  # winner, runner-up
    assert info.points_for("INDOOR") == (3, 1)
