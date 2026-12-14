"""
Symbols on the match page: who scored, was booked, came on or went off, in the
line-ups and under the score, and kabaddi's and cricket's totals (apps/web/marks.py).
"""

import pytest
from django.urls import reverse

from apps.competition import events, results, subs
from apps.competition.models import Match
from apps.competition.tests.helpers import pick_squads
from apps.competition.tests.test_cricket import ball, opened, started
from apps.competition.tests.test_squads import entries, fixture
from apps.competition.tests.test_subs import football, goal, sub
from apps.meet.models import StatType
from apps.web.pages import match_context

pytestmark = pytest.mark.django_db


def marks_of(match):
    """{shirt number: ["goal 12", ...]} over both line-ups, home numbers first ("h1", "a1")."""
    found = {}
    for prefix, side in zip("ha", match_context(match)["lineups"], strict=True):
        for entry in (*side["starters"], *side["bench"]):
            if entry.marks:
                found[f"{prefix}{entry.jersey_number}"] = [
                    f"{mark.kind} {mark.minute}" for mark in entry.marks
                ]
    return found


def under_the_score(match):
    """Per side, its goal lines and card lines as (name, ["goal 12", ...])."""
    return [
        [
            [(line.name, [f"{m.kind} {m.minute}" for m in line.marks]) for line in lines]
            for lines in side["groups"]
        ]
        for side in match_context(match)["score_lines"]
    ]


def test_every_kind_of_event_marks_its_player(college_admin):
    match = football(college_admin)
    home, away = entries(match.home_team), entries(match.away_team)
    goal(college_admin, match, home[0], 40)
    goal(college_admin, match, home[0], 12, code="PENALTY_GOAL")  # entered late
    goal(college_admin, match, home[1], 20, code="YELLOW_CARD")
    goal(college_admin, match, away[2], 25, code="RED_CARD")
    sub(college_admin, match, home[3], home[9], 50)

    assert marks_of(match) == {
        "h1": ["penalty 12", "goal 40"],  # minute order, not recording order
        "h2": ["yellow 20"],
        "h4": ["off 50"],
        "h10": ["on 50"],  # from the bench
        "a3": ["red 25"],
    }


def test_a_second_yellow_shows_as_a_sending_off(college_admin):
    match = football(college_admin)
    booked = entries(match.home_team)[4]
    goal(college_admin, match, booked, 10, code="YELLOW_CARD")
    goal(college_admin, match, booked, 30, code="YELLOW_CARD")

    assert marks_of(match) == {"h5": ["yellow 10", "second_yellow 30"]}


def test_the_lists_under_the_score_add_up_to_it(college_admin):
    match = football(college_admin)
    home, away = entries(match.home_team), entries(match.away_team)
    goal(college_admin, match, home[0], 5)
    goal(college_admin, match, home[0], 50)
    goal(college_admin, match, away[1], 33, code="OWN_GOAL")  # counts for home
    goal(college_admin, match, away[2], 60)
    goal(college_admin, match, away[2], 61, code="YELLOW_CARD")

    match.refresh_from_db()
    (home_goals, home_cards), (away_goals, away_cards) = under_the_score(match)

    assert home_goals == [
        (home[0].player.full_name, ["goal 5", "goal 50"]),  # one line per player
        (away[1].player.full_name, ["own_goal 33"]),
    ]
    assert away_goals == [(away[2].player.full_name, ["goal 60"])]
    assert (home_cards, away_cards) == ([], [(away[2].player.full_name, ["yellow 61"])])
    assert sum(len(marks) for _, marks in home_goals) == match.home_score == 3
    assert sum(len(marks) for _, marks in away_goals) == match.away_score == 1
    assert marks_of(match)["a2"] == ["own_goal 33"]  # in the line-up, beside who did it


def test_a_goal_without_a_scorer_is_still_listed(college_admin):
    match = football(college_admin)
    stat_type = match.event.sport.stat_types.get(code="GOAL")
    events.record_event(
        actor=college_admin, match=match, stat_type=stat_type, team=match.home_team, minute=9
    )

    assert under_the_score(match)[0][0] == [("Scorer not recorded", ["goal 9"])]


def test_undo_removes_the_symbol(college_admin):
    match = football(college_admin)
    home = entries(match.home_team)
    goal(college_admin, match, home[0], 12)
    sub(college_admin, match, home[1], home[9], 20)
    assert len(marks_of(match)) == 3

    subs.delete(actor=college_admin, sub=match.substitutions.get())
    events.delete_event(actor=college_admin, event=match.events.get())

    assert marks_of(match) == {}
    assert match_context(Match.objects.get(pk=match.pk))["score_lines"] == []


def test_the_page_says_each_symbol_in_words(client, college_admin):
    match = football(college_admin)
    home = entries(match.home_team)
    goal(college_admin, match, home[0], 12)
    goal(college_admin, match, home[1], 20, code="RED_CARD")
    sub(college_admin, match, home[2], home[9], 30)

    html = client.get(reverse("web:match", args=[match.pk])).content.decode()

    for words in ("Goal", "Red card, sent off", "Went off", "Came on"):
        assert f'<span class="sr-only">{words}</span>' in html, words
    assert html.count('title="Goal, 12\'"') == 2  # under the score and in the line-up


def test_more_events_cost_no_more_queries(client, college_admin, django_assert_max_num_queries):
    match = football(college_admin)
    home = entries(match.home_team)
    url = reverse("web:match", args=[match.pk])
    goal(college_admin, match, home[0], 1)
    sub(college_admin, match, home[1], home[9], 2)
    with django_assert_max_num_queries(100) as first:
        client.get(url)
    before = len(first)

    for minute in (10, 20, 30):
        goal(college_admin, match, home[0], minute)
    sub(college_admin, match, home[2], home[10], 40)

    with django_assert_max_num_queries(before):
        client.get(url)


# ── Kabaddi: totals, top scorers and all outs ───────────


def texts(match):
    """{"h1": ["2 raid", ...]} over both line-ups; a symbol shows as its kind."""
    found = {}
    for prefix, side in zip("ha", match_context(match)["lineups"], strict=True):
        for entry in (*side["starters"], *side["bench"]):
            if entry.marks:
                found[f"{prefix}{entry.jersey_number}"] = [m.text or m.kind for m in entry.marks]
    return found


def groups(match):
    """Per side, its non-empty groups as (name, [text or "kind minute", ...])."""
    return [
        [
            [(line.name, [m.text or f"{m.kind} {m.minute}" for m in line.marks]) for line in lines]
            for lines in side["groups"]
            if lines
        ]
        for side in match_context(match)["score_lines"]
    ]


def kabaddi(admin):
    """COMP v MECH: shirts 1–7 on the court, 8 and 9 on the bench."""
    match = fixture(admin, sport="kabaddi", players=9)
    return results.start_match(actor=admin, match=pick_squads(admin, match))


def point(admin, match, entry, code, value=1, minute=None, **kwargs):
    return events.record_event(
        actor=admin,
        match=match,
        stat_type=StatType.objects.get(sport__code="kabaddi", code=code),
        team=entry.team,
        player=entry.player,
        value=value,
        minute=minute,
        **kwargs,
    )


def test_kabaddi_points_are_totalled_by_player(college_admin):
    match = kabaddi(college_admin)
    p = entries(match.home_team)
    point(college_admin, match, p[0], "RAID_POINT", 3)  # one raid worth 3
    point(college_admin, match, p[0], "RAID_POINT")
    point(college_admin, match, p[0], "BONUS_POINT")
    point(college_admin, match, p[1], "TACKLE_POINT", 2)
    sub(college_admin, match, p[1], p[7], 10)

    assert texts(match) == {
        "h1": ["4 raid", "1 bonus"],
        "h2": ["2 tackle", "off"],
        "h8": ["on"],
    }


def test_kabaddi_shows_only_the_top_three_scorers_best_first(college_admin):
    match = kabaddi(college_admin)
    p = entries(match.home_team)
    for entry, value in ((p[0], 1), (p[1], 4), (p[2], 2), (p[3], 2)):
        point(college_admin, match, entry, "RAID_POINT", value)

    home, away = groups(match)

    assert [name for name, _ in home[0]] == [e.player.full_name for e in (p[1], p[2], p[3])]
    assert away == []


def test_an_all_out_shows_however_it_was_saved(college_admin):
    match = kabaddi(college_admin)
    home = entries(match.home_team)
    point(college_admin, match, home[0], "RAID_POINT", minute=6, all_out=True)  # with its raid
    events.record_event(  # and on its own
        actor=college_admin,
        match=match,
        stat_type=StatType.objects.get(sport__code="kabaddi", code="ALL_OUT"),
        team=match.away_team,
        minute=9,
    )

    ours, theirs = groups(match)

    assert ours == [[(home[0].player.full_name, ["1 raid"])], [("All out", ["all_out 6"])]]
    assert theirs == [[("All out", ["all_out 9"])]]
    assert texts(match) == {"h1": ["1 raid"]}  # its 2 points are the team's, not the raider's


def test_undoing_a_raid_removes_its_points_and_all_out(college_admin):
    match = kabaddi(college_admin)
    raid = point(
        college_admin, match, entries(match.home_team)[0], "RAID_POINT", minute=6, all_out=True
    )

    events.delete_event(actor=college_admin, event=raid)

    assert texts(match) == {}
    assert match_context(Match.objects.get(pk=match.pk))["score_lines"] == []


# ── Cricket: from the scorecard ─────────────────────────


def test_cricket_shows_runs_wickets_and_the_best_of_each(client, college_admin):
    match = started(college_admin)
    bat, bowl = opened(college_admin, match)
    ball(college_admin, match, "BAT", 4)
    ball(college_admin, match, "BAT", 6)
    ball(college_admin, match, "WICKET", incoming=bat[2])
    ball(college_admin, match, "BAT", 2)

    context = match_context(Match.objects.get(pk=match.pk))
    beside = {
        entry.pk: [mark.text for mark in entry.marks]
        for side in context["lineups"]
        for entry in side["starters"]
        if entry.marks
    }

    assert beside == {
        bat[0].pk: ["10 runs"],
        bat[1].pk: ["0 runs not out"],
        bat[2].pk: ["2 runs not out"],
        bowl[0].pk: ["1 wicket"],
    }
    assert groups(match) == [
        [[(bat[0].player.full_name, ["10 runs"])]],
        [[(bowl[0].player.full_name, ["1 wicket for 12"])]],
    ]
    html = client.get(reverse("web:match", args=[match.pk])).content.decode()
    assert "Top batter and best bowler" in html


def test_a_cricket_match_without_balls_has_no_summary(college_admin):
    match = started(college_admin)

    assert match_context(match)["score_lines"] == []
