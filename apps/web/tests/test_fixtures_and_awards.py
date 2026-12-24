"""
P5-13c: the fixtures list (FR-06, reduced to sport, gender and status in PRD §10),
the general championship (FR-01, BR-09) and the Mr./Ms. Sportec tables (FR-40,
BR-14, BR-15). Same rules as every public page: identical for everyone, no roll
numbers, inactive events left out, query count flat.
"""

from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.competition import services
from apps.competition.models import Match
from apps.meet import services as meet
from apps.meet.models import Department, Event, Gender
from apps.meet.tests.factories import PlayerFactory, department, event
from apps.web import pages
from apps.web.tests.test_event_pages import play, teams_in
from apps.web.tests.test_live import live_match

pytestmark = pytest.mark.django_db

FIXTURES = reverse("web:fixtures")
CHAMPIONSHIP = reverse("web:championship")
AWARDS = reverse("web:awards")
Stage = Match.Stage


def group_of(admin, sport, gender=Gender.MEN, codes=("COMP", "MECH", "IT")):
    """A Group A holding every code's team (entries are fixed once it has fixtures)."""
    ev = event(sport, gender)
    teams = {c: meet.create_team(actor=admin, event=ev, department=department(c)) for c in codes}
    group = services.create_group(actor=admin, event=ev, name="A")
    services.set_group_entries(actor=admin, group=group, teams=list(teams.values()))
    return group, teams


def fixture(admin, group, home, away, when=None):
    """One unplayed group fixture, timed `when` from now if given."""
    match = services.create_match(
        actor=admin,
        event=group.event,
        stage=Stage.GROUP,
        group=group,
        home_team=home,
        away_team=away,
    )
    if when is not None:
        Match.objects.filter(pk=match.pk).update(scheduled_at=timezone.now() + when)
    return Match.objects.get(pk=match.pk)


def listed(response):
    return [m.pk for _, matches in response.context["days"] for m in matches]


@pytest.fixture
def meet_day(college_admin):
    """Football (men) scheduled, kabaddi (men) live, cricket (women) finished,
    volleyball (women) scheduled."""
    group, t = group_of(college_admin, "football")
    football = fixture(college_admin, group, t["COMP"], t["MECH"], when=timedelta(hours=2))
    kabaddi = live_match(college_admin, "kabaddi")
    cricket_ev = event("cricket", Gender.WOMEN)
    comp, mech = teams_in(college_admin, cricket_ev, ("COMP", "MECH"))
    cricket = play(college_admin, cricket_ev, comp, mech, (50, 40), stage=Stage.LEAGUE)
    group, t = group_of(college_admin, "volleyball", Gender.WOMEN)
    volleyball = fixture(college_admin, group, t["COMP"], t["MECH"])
    return {"football": football, "kabaddi": kabaddi, "cricket": cricket, "volleyball": volleyball}


# ── Fixtures (FR-06) ──────────────────────────────────


@pytest.mark.parametrize(
    "query, expected",
    [
        ({}, {"football", "kabaddi", "cricket", "volleyball"}),
        ({"sport": "football"}, {"football"}),
        ({"gender": "women"}, {"cricket", "volleyball"}),
        ({"status": "live"}, {"kabaddi"}),
        ({"status": "finished"}, {"cricket"}),
        ({"status": "scheduled", "gender": "women"}, {"volleyball"}),
    ],
)
def test_filters_alone_and_combined(client, meet_day, query, expected):
    response = client.get(FIXTURES, query)

    assert set(listed(response)) == {meet_day[name].pk for name in expected}


def test_an_unknown_filter_value_is_ignored_not_an_error(client, meet_day):
    response = client.get(
        FIXTURES, {"sport": "hockey", "gender": "boys", "status": "soon", "dept": "ARTS"}
    )

    assert response.status_code == 200
    assert response.context["chosen"] == {"sport": "", "gender": "", "status": "", "dept": ""}
    assert len(listed(response)) == 4


def test_no_match_for_the_filters_says_so(client, meet_day):
    html = client.get(FIXTURES, {"sport": "cricket", "gender": "men"}).content.decode()

    assert "No matches match these filters." in html


def test_empty_meet(client):
    html = client.get(FIXTURES).content.decode()

    assert "Fixtures appear here once they're drawn." in html  # template text: not escaped


def test_schedule_order_by_time_untimed_last_under_day_headings(client, college_admin):
    group, t = group_of(college_admin, "football")
    later = fixture(college_admin, group, t["COMP"], t["MECH"], when=timedelta(days=1))
    untimed = fixture(college_admin, group, t["COMP"], t["IT"])
    sooner = fixture(college_admin, group, t["MECH"], t["IT"], when=timedelta(hours=1))

    response = client.get(FIXTURES)

    assert listed(response) == [sooner.pk, later.pk, untimed.pk]
    assert [day for day, _ in response.context["days"]][-1] is None  # "Time not fixed"
    assert "Time not fixed" in response.content.decode()


def test_finished_results_newest_first(client, college_admin):
    ev = event("cricket", Gender.WOMEN)
    comp, mech, it = teams_in(college_admin, ev, ("COMP", "MECH", "IT"))
    older = play(college_admin, ev, comp, mech, (50, 40), stage=Stage.LEAGUE)
    newer = play(college_admin, ev, comp, it, (60, 30), stage=Stage.LEAGUE)
    Match.objects.filter(pk=older.pk).update(scheduled_at=timezone.now() - timedelta(days=2))
    Match.objects.filter(pk=newer.pk).update(scheduled_at=timezone.now() - timedelta(days=1))

    assert listed(client.get(FIXTURES, {"status": "finished"})) == [newer.pk, older.pk]


def test_inactive_events_are_left_out(client, meet_day):
    Event.objects.filter(pk=meet_day["football"].event_id).update(is_active=False)

    response = client.get(FIXTURES)

    assert meet_day["football"].pk not in listed(response)
    assert "football" not in {s.code for s in response.context["sports"]}  # nor offered as a filter


def test_pages_keep_the_filters_and_a_bad_page_number_still_shows_a_page(
    client, college_admin, monkeypatch
):
    monkeypatch.setattr(pages, "FIXTURES_PER_PAGE", 2)
    group, t = group_of(college_admin, "football")
    for home, away in (("COMP", "MECH"), ("COMP", "IT"), ("MECH", "IT")):
        fixture(college_admin, group, t[home], t[away])
    group, t = group_of(college_admin, "kabaddi")
    fixture(college_admin, group, t["COMP"], t["MECH"])

    first = client.get(FIXTURES, {"sport": "football"})
    html = first.content.decode()

    assert len(listed(first)) == 2 and "page 1 of 2" in html
    assert 'href="?sport=football&amp;page=2"' in html  # page 2 of football, not of everything
    assert len(listed(client.get(FIXTURES, {"sport": "football", "page": "2"}))) == 1
    assert client.get(FIXTURES, {"sport": "football", "page": "99"}).context["page"].number == 2
    assert client.get(FIXTURES, {"sport": "football", "page": "abc"}).context["page"].number == 1


# ── Championship (FR-01, BR-09) ───────────────────────


def test_championship_lists_every_department_and_how_points_were_won(client, college_admin):
    ev = event("football")
    comp, mech = teams_in(college_admin, ev, ("COMP", "MECH"))
    play(college_admin, ev, comp, mech, (2, 1), stage=Stage.FINAL)

    response = client.get(CHAMPIONSHIP)

    table = response.context["championship"]
    assert len(table) == Department.objects.count()  # 0 points included, unlike the home page
    assert [(r.department.short_code, r.points) for r in table[:2]] == [("COMP", 5), ("MECH", 3)]
    html = response.content.decode()
    assert "How the points were won" in html
    assert 'winner <span class="num font-bold">+5</span>' in html
    assert 'runner-up <span class="num font-bold">+3</span>' in html


def test_departments_level_on_points_share_their_place(client, college_admin):
    for sport, (home, away) in (("football", ("COMP", "MECH")), ("kabaddi", ("MECH", "COMP"))):
        ev = event(sport)
        h, a = teams_in(college_admin, ev, (home, away))
        play(college_admin, ev, h, a, (2, 1), stage=Stage.FINAL)

    table = client.get(CHAMPIONSHIP).context["championship"]

    assert [(r.department.short_code, r.points, r.rank) for r in table[:2]] == [
        ("COMP", 8, 1),
        ("MECH", 8, 1),
    ]


def test_one_department_first_and_second_earns_both_indoor_points(client, college_admin):
    ev = event("chess")  # indoor: 3 and 1
    first, second = (
        meet.create_team(actor=college_admin, event=ev, department=department("COMP"))
        for _ in range(2)
    )
    play(college_admin, ev, first, second, (1, 0), stage=Stage.FINAL)

    table = client.get(CHAMPIONSHIP).context["championship"]

    assert (table[0].department.short_code, table[0].points) == ("COMP", 4)


def test_points_lines_follow_the_event_order_men_first(client, college_admin):
    for gender in (Gender.WOMEN, Gender.MEN):  # women's final recorded first
        ev = event("kabaddi", gender)
        h, a = teams_in(college_admin, ev, ("COMP", "MECH"))
        play(college_admin, ev, h, a, (2, 1), stage=Stage.FINAL)

    lines = client.get(CHAMPIONSHIP).context["points"]

    assert [str(line["placement"].event) for line in lines] == ["Kabaddi (Men)", "Kabaddi (Women)"]


def test_championship_before_any_event_finishes(client):
    html = client.get(CHAMPIONSHIP).content.decode()

    assert "No event has finished yet." in html


# ── Awards (FR-40, BR-14, BR-15) ──────────────────────


def won_with_rosters(admin, sport="football"):
    """A men's final, COMP beat MECH; two players each side."""
    ev = event(sport)
    comp, mech = teams_in(admin, ev, ("COMP", "MECH"))
    players = {}
    for team, names in ((comp, ("Aarav", "Kabir")), (mech, ("Rohan", "Vivaan"))):
        for n, name in enumerate(names):
            player = PlayerFactory(
                full_name=name,
                department=team.department,
                roll_number=f"RN-{sport[:4]}-{name[:4]}{n}",
            )
            meet.add_player(actor=admin, team=team, player=player)
            players[name] = player
    play(admin, ev, comp, mech, (2, 1), stage=Stage.FINAL)
    return players


def test_awards_rank_gold_above_silver_and_ties_share_a_place(client, college_admin):
    won_with_rosters(college_admin)

    response = client.get(AWARDS)

    rows = [(r.player.full_name, r.gold, r.silver, r.rank) for r in response.context["mr_sportec"]]
    assert rows == [("Aarav", 1, 0, 1), ("Kabir", 1, 0, 1), ("Rohan", 0, 1, 3), ("Vivaan", 0, 1, 3)]
    assert response.context["ms_sportec"] == []
    html = response.content.decode()
    assert 'id="mr"' in html and 'id="ms"' in html and "No medals yet." in html


def test_awards_show_no_roll_numbers(client, college_admin):
    players = won_with_rosters(college_admin)

    html = client.get(AWARDS).content.decode()

    for player in players.values():
        assert player.full_name in html
        assert player.roll_number not in html  # NFR-03


# ── Header, links and shared rules ────────────────────


def test_header_links_every_public_page_and_marks_the_current_one(client):
    html = client.get(FIXTURES).content.decode()

    for name in ("home", "live", "fixtures", "championship", "awards"):
        assert f'href="{reverse(f"web:{name}")}"' in html, name
    assert f'href="{FIXTURES}" class="site-link whitespace-nowrap" aria-current="page"' in html
    assert 'aria-label="Admin login"' in html
    assert "img/sportec-badge.png" in html and "img/favicon-32.png" in html


def test_home_links_to_the_full_pages(client):
    html = client.get(reverse("web:home")).content.decode()

    for href in (CHAMPIONSHIP, AWARDS, FIXTURES, f"{FIXTURES}?status=finished"):
        assert f'href="{href}"' in html, href


@pytest.mark.parametrize("logged_in", [False, True])
def test_pages_are_shared_and_never_per_visitor(client, college_admin, logged_in):
    won_with_rosters(college_admin)
    if logged_in:
        client.force_login(college_admin)

    for path in (FIXTURES, f"{FIXTURES}?sport=football", CHAMPIONSHIP, AWARDS):
        response = client.get(path)
        assert response.status_code == 200, path
        assert response["Cache-Control"] == "public, s-maxage=30", path
        assert "Cookie" not in response.get("Vary", ""), path
        assert not response.cookies, path


def query_counts(client, paths):
    counts = []
    for path in paths:
        with CaptureQueriesContext(connection) as queries:
            client.get(path)
        counts.append(len(queries))
    return counts


def test_query_count_does_not_grow_with_matches(client, college_admin, meet_day):
    # Start with medals in both genders: a gender's first medal adds its two roster
    # queries once (a fixed cost), so only growth after that would be a problem.
    won_with_rosters(college_admin, "volleyball")
    paths = [FIXTURES, CHAMPIONSHIP, AWARDS]
    before = query_counts(client, paths)
    won_with_rosters(college_admin, "tug-of-war")
    group = event("volleyball", Gender.WOMEN).groups.get()
    comp, it = (group.entries.get(team__department__short_code=c).team for c in ("COMP", "IT"))
    fixture(college_admin, group, comp, it)

    after = query_counts(client, paths)

    assert all(a <= b for a, b in zip(after, before, strict=True)), (before, after)


def test_a_cricket_result_shows_its_wickets_in_the_lists(client, college_admin):
    """Demo nit: the fixtures list read "14–0" for a side on 14/1."""
    match = live_match(college_admin, "cricket")
    Match.objects.filter(pk=match.pk).update(
        home_score=14, home_wickets=1, away_score=0, away_wickets=0
    )

    html = client.get(reverse("web:fixtures")).content.decode()

    assert "14/1–0/0" in html
