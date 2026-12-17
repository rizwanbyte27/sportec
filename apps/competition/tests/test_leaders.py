"""
P5-14 (FR-42, BR-22): stat leaderboards per event. Events are written straight to
the table here: the boards only read them, and recording (with its score effects)
is tested in test_player_events.py and test_cricket.py.
"""

import pytest

from apps.competition import leaders, services
from apps.competition.models import Innings, Match, Over, PlayerEvent, SquadMember
from apps.competition.tests.helpers import live_without_squads
from apps.meet import services as meet
from apps.meet.models import Event, StatType
from apps.meet.tests.factories import PlayerFactory, department, event

pytestmark = pytest.mark.django_db


def teams(admin, sport, gender="M"):
    ev = event(sport, gender)
    home, away = (
        meet.create_team(actor=admin, event=ev, department=department(code))
        for code in ("COMP", "MECH")
    )
    return ev, home, away


def player(admin, team, name):
    p = PlayerFactory(full_name=name, department=team.department, gender=team.event.gender)
    meet.add_player(actor=admin, team=team, player=p)
    return p


def match(admin, ev, home, away, stage=Match.Stage.FINAL):
    m = services.create_match(actor=admin, event=ev, stage=stage, home_team=home, away_team=away)
    return live_without_squads(m)


def log(m, team, who, code, value=1, **extra):
    stat_type = StatType.objects.get(sport=m.event.sport, code=code)
    return PlayerEvent.objects.create(
        match=m, stat_type=stat_type, team=team, player=who, value=value, **extra
    )


def board(ev, title):
    found = {b.title: b for b in leaders.boards(ev)}
    if title not in found:
        return []
    return [(row.rank, row.player.full_name, row.total) for row in found[title].rows]


# ── Football ─────────────────────────────────────────────


def test_top_scorer_counts_penalty_goals_and_breaks_ties_on_assists(college_admin):
    ev, home, away = teams(college_admin, "football")
    rohan, kabir = player(college_admin, home, "Rohan"), player(college_admin, home, "Kabir")
    aman = player(college_admin, away, "Aman")
    m = match(college_admin, ev, home, away)
    log(m, home, rohan, "GOAL")
    log(m, home, rohan, "PENALTY_GOAL")
    log(m, home, kabir, "GOAL")
    log(m, home, kabir, "GOAL")
    log(m, home, kabir, "ASSIST")  # level on 2 goals: Kabir's assist puts him first
    log(m, away, aman, "GOAL")

    assert board(ev, "Top scorer") == [(1, "Kabir", 2), (2, "Rohan", 2), (3, "Aman", 1)]
    assert board(ev, "Most assists") == [(1, "Kabir", 1)]


def test_an_own_goal_and_a_goal_with_no_player_credit_nobody(college_admin):
    ev, home, away = teams(college_admin, "football")
    aman = player(college_admin, away, "Aman")
    m = match(college_admin, ev, home, away)
    log(m, away, aman, "OWN_GOAL")
    log(m, home, None, "GOAL")  # saved as "not recorded"

    assert board(ev, "Top scorer") == []


def test_saves_and_tackles_have_their_own_boards(college_admin):
    ev, home, away = teams(college_admin, "football")
    keeper, back = player(college_admin, home, "Keeper"), player(college_admin, away, "Back")
    m = match(college_admin, ev, home, away)
    for _ in range(3):
        log(m, home, keeper, "SAVE")
    log(m, away, back, "TACKLE")

    assert board(ev, "Best goalkeeper") == [(1, "Keeper", 3)]
    assert board(ev, "Best defender") == [(1, "Back", 1)]


def test_level_players_share_a_rank_and_fewer_matches_wins_first(college_admin):
    ev, home, away = teams(college_admin, "football")
    rohan, kabir = player(college_admin, home, "Rohan"), player(college_admin, home, "Kabir")
    dev = player(college_admin, away, "Dev")
    first = match(college_admin, ev, home, away, stage=Match.Stage.SF)
    second = match(college_admin, ev, home, away)
    log(first, home, rohan, "GOAL")
    log(second, home, kabir, "GOAL")
    log(second, away, dev, "GOAL")
    for m, who in ((first, rohan), (second, rohan), (second, kabir)):
        SquadMember.objects.create(match=m, roster_entry=who.roster_entries.get())

    # Kabir and Dev scored once in one match (Dev: no squad recorded, 0) ; Rohan in two.
    assert board(ev, "Top scorer") == [(1, "Dev", 1), (2, "Kabir", 1), (3, "Rohan", 1)]

    SquadMember.objects.create(match=second, roster_entry=dev.roster_entries.get())
    assert board(ev, "Top scorer") == [(1, "Dev", 1), (1, "Kabir", 1), (3, "Rohan", 1)]


def test_only_the_top_five_show_but_a_tie_for_fifth_shows_all(college_admin):
    ev, home, away = teams(college_admin, "football")
    m = match(college_admin, ev, home, away)
    for n, goals in enumerate((6, 5, 4, 3, 1, 1, 0)):
        scorer = player(college_admin, home, f"P{n}")
        for _ in range(goals):
            log(m, home, scorer, "GOAL")

    assert [rank for rank, _name, _n in board(ev, "Top scorer")] == [1, 2, 3, 4, 5, 5]


def test_a_deleted_event_leaves_the_board(college_admin):
    ev, home, away = teams(college_admin, "football")
    rohan = player(college_admin, home, "Rohan")
    goal = log(match(college_admin, ev, home, away), home, rohan, "GOAL")
    assert board(ev, "Top scorer") == [(1, "Rohan", 1)]

    goal.delete()

    assert leaders.boards(ev) == []


def test_another_events_points_do_not_count(college_admin):
    men, home, away = teams(college_admin, "kabaddi")
    women, w_home, w_away = teams(college_admin, "kabaddi", gender="F")
    asha = player(college_admin, w_home, "Asha")
    log(match(college_admin, women, w_home, w_away), w_home, asha, "RAID_POINT")

    assert leaders.boards(men) == []
    assert board(women, "Top raider") == [(1, "Asha", 1)]


# ── Kabaddi, volleyball, throwball ───────────────────────


def test_kabaddi_raider_sums_raid_and_bonus_values(college_admin):
    ev, home, away = teams(college_admin, "kabaddi")
    raider, stopper = player(college_admin, home, "Raider"), player(college_admin, away, "Stopper")
    m = match(college_admin, ev, home, away)
    log(m, home, raider, "RAID_POINT", value=3)  # a ×3 raid is 3 points (BR-22)
    log(m, home, raider, "BONUS_POINT")
    log(m, away, stopper, "TACKLE_POINT", value=2)

    assert board(ev, "Top raider") == [(1, "Raider", 4)]
    assert board(ev, "Top defender") == [(1, "Stopper", 2)]


def test_volleyball_points_add_spikes_aces_and_blocks(college_admin):
    ev, home, away = teams(college_admin, "volleyball")
    setter = player(college_admin, home, "Setter")
    m = match(college_admin, ev, home, away)
    for code in ("SPIKE", "SPIKE", "ACE", "BLOCK"):
        log(m, home, setter, code)

    assert board(ev, "Most points") == [(1, "Setter", 4)]


def test_sports_without_player_stats_have_no_boards(college_admin):
    ev, home, away = teams(college_admin, "tug-of-war")
    match(college_admin, ev, home, away)

    assert leaders.boards(ev) == []


# ── Cricket ──────────────────────────────────────────────


def innings(m, batting, number, bowler):
    entries = list(batting.roster.order_by("pk"))
    inn = Innings.objects.create(
        match=m,
        number=number,
        batting_team=batting,
        opener_striker=entries[0],
        opener_non_striker=entries[1],
    )
    return Over.objects.create(innings=inn, number=1, bowler=bowler.roster_entries.get())


def test_cricket_runs_wickets_sixes_and_fours(college_admin):
    ev, home, away = teams(college_admin, "cricket")
    sahil, nikhil = player(college_admin, home, "Sahil"), player(college_admin, home, "Nikhil")
    bowler, other = player(college_admin, away, "Bowler"), player(college_admin, away, "Other")
    m = match(college_admin, ev, home, away)
    over = innings(m, home, 1, bowler)
    for runs in (6, 6, 4, 0, 1):
        log(m, home, sahil, "BAT", value=runs, over=over)
    log(m, home, nikhil, "BAT", value=4, over=over)
    log(m, home, nikhil, "WICKET", over=over)  # Nikhil out: the wicket is the bowler's

    assert board(ev, "Most runs") == [(1, "Sahil", 17), (2, "Nikhil", 4)]
    assert board(ev, "Most wickets") == [(1, "Bowler", 1)]
    assert board(ev, "Most sixes") == [(1, "Sahil", 2)]
    assert board(ev, "Most fours") == [(1, "Nikhil", 1), (1, "Sahil", 1)]
    assert other.full_name not in str(leaders.boards(ev))


def test_level_run_scorers_are_split_by_their_best_innings(college_admin):
    ev, home, away = teams(college_admin, "cricket")
    steady, big = player(college_admin, home, "Steady"), player(college_admin, home, "Big")
    player(college_admin, away, "A1")
    bowler = player(college_admin, away, "Bowler")
    first = match(college_admin, ev, home, away, stage=Match.Stage.SF)
    second = match(college_admin, ev, home, away)
    over1, over2 = innings(first, home, 1, bowler), innings(second, home, 1, bowler)
    log(first, home, steady, "BAT", value=10, over=over1)
    log(second, home, steady, "BAT", value=10, over=over2)
    log(first, home, big, "BAT", value=20, over=over1)  # same 20 runs, in one innings

    assert board(ev, "Most runs") == [(1, "Big", 20), (2, "Steady", 20)]


# ── The public event page ────────────────────────────────


def test_the_event_page_shows_leaders_without_roll_numbers(client, college_admin):
    ev, home, away = teams(college_admin, "football")
    rohan = player(college_admin, home, "Rohan Verma")
    log(match(college_admin, ev, home, away), home, rohan, "GOAL")

    html = client.get("/events/football/men/").content.decode()

    assert "Leaders" in html and "Top scorer" in html and "Rohan Verma" in html
    assert rohan.roll_number not in html


def test_a_count_of_one_is_singular():
    units = {"goals": "goal", "sixes": "six", "tackle points": "tackle point", "runs": "run"}

    for unit, one in units.items():
        assert leaders.Board(title="", unit=unit).unit_one == one


def test_an_event_with_no_player_stats_shows_no_leaders_section(client, college_admin):
    ev, home, away = teams(college_admin, "football")
    match(college_admin, ev, home, away)

    assert 'id="leaders-heading"' not in client.get("/events/football/men/").content.decode()


@pytest.mark.parametrize("sport", ["football", "cricket"])
def test_the_boards_take_at_most_four_queries_however_many_players(
    college_admin, sport, django_assert_max_num_queries
):
    ev, home, away = teams(college_admin, sport)
    bowler = player(college_admin, away, "Bowler")
    batters = [player(college_admin, home, f"P{n}") for n in range(12)]
    m = match(college_admin, ev, home, away)
    over = innings(m, home, 1, bowler) if sport == "cricket" else None
    for who in batters:
        if over is None:
            log(m, home, who, "GOAL")
            log(m, home, who, "SAVE")
        else:
            log(m, home, who, "BAT", value=6, over=over)
    if over is not None:
        log(m, home, None, "WICKET", over=over)

    ev = Event.objects.select_related("sport").get(pk=ev.pk)  # as the event page loads it

    with django_assert_max_num_queries(4):
        found = leaders.boards(ev)

    assert found
