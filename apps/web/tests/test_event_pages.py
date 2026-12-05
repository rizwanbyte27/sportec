"""
P5-13b: the sport page (FR-02), the event page (FR-03) and the team page (FR-04).
Same rules as every public page: identical for everyone, no roll numbers, an
inactive event is a 404 everywhere, and the query count doesn't grow with matches.
"""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.competition import results, services
from apps.competition.models import Match
from apps.competition.tests.helpers import live_without_squads
from apps.meet import services as meet
from apps.meet.models import Event, Gender
from apps.meet.tests.factories import PlayerFactory, department, event
from apps.web.tests.test_live import live_match

pytestmark = pytest.mark.django_db

Stage = Match.Stage


# ── Building an event ─────────────────────────────────


def teams_in(admin, ev, codes):
    return [meet.create_team(actor=admin, event=ev, department=department(c)) for c in codes]


def play(admin, ev, home, away, score, stage=Stage.GROUP, group=None, finish=True):
    """A match played to `score` (home, away); left live when finish=False."""
    match = services.create_match(
        actor=admin, event=ev, stage=stage, group=group, home_team=home, away_team=away
    )
    match = live_without_squads(match)  # tables and medals: the roster counts
    Match.objects.filter(pk=match.pk).update(home_score=score[0], away_score=score[1])
    match = Match.objects.get(pk=match.pk)
    return results.finish_match(actor=admin, match=match) if finish else match


def football_group(admin, scores=((2, 0), (1, 0), (1, 0))):
    """Football (Men), Group A of COMP, MECH, IT; top 2 go through. Default: COMP, MECH."""
    ev = event("football")
    comp, mech, it = teams_in(admin, ev, ("COMP", "MECH", "IT"))
    group = services.create_group(actor=admin, event=ev, name="A")
    services.set_group_entries(actor=admin, group=group, teams=[comp, mech, it])
    for (home, away), score in zip(((comp, mech), (comp, it), (mech, it)), scores, strict=True):
        play(admin, ev, home, away, score, group=group)
    return ev, group, (comp, mech, it)


def url(ev):
    return ev.get_absolute_url()


# ── URLs (API_SPEC §3) ────────────────────────────────


def test_event_urls_follow_sport_gender_and_only_carrom_needs_a_discipline(client):
    doubles = event("carrom", Gender.WOMEN, "Doubles")

    assert url(event("football")) == "/events/football/men/"
    assert url(doubles) == "/events/carrom/women/doubles/"
    assert client.get("/events/carrom/women/doubles/").context["event"] == doubles
    assert client.get("/events/carrom/women/DOUBLES/").context["event"] == doubles


@pytest.mark.parametrize(
    "path",
    [
        "/events/carrom/men/",  # Singles or Doubles? A 404, never a guess.
        "/events/football/boys/",
        "/events/football/men/doubles/",
        "/events/no-such-sport/men/",
        "/sports/no-such-sport/",
        "/teams/999999/",
    ],
)
def test_unknown_or_ambiguous_pages_are_404(client, path):
    assert client.get(path).status_code == 404


def test_an_inactive_event_is_404_on_every_page_that_would_show_it(client, college_admin):
    ev = event("throwball", Gender.WOMEN)  # throwball has only a women's event
    (team,) = teams_in(college_admin, ev, ("COMP",))
    assert client.get(url(ev)).status_code == 200

    Event.objects.filter(pk=ev.pk).update(is_active=False)

    assert client.get(url(ev)).status_code == 404
    assert client.get(team.get_absolute_url()).status_code == 404
    assert client.get("/sports/throwball/").status_code == 404  # nothing left to show


# ── Sport page (FR-02) ────────────────────────────────


def test_sport_page_lists_each_event_with_status_groups_and_entries(client, college_admin):
    ev, group, (comp, mech, it) = football_group(college_admin)
    Event.objects.filter(sport__code="football", gender=Gender.WOMEN).update(is_active=False)

    response = client.get("/sports/football/")

    (row,) = response.context["events"]  # the inactive women's event is left out
    assert (row["event"], row["status"], row["entries"]) == (ev, "Groups", 3)
    assert row["groups"] == [("A", [comp, it, mech])]
    assert url(ev) in response.content.decode()


def test_sport_page_shows_the_winner_once_an_event_is_placed(client, college_admin):
    final = live_match(college_admin, "chess")
    results.finish_match(actor=college_admin, match=final, winner=final.home_team)

    rows = client.get("/sports/chess/").context["events"]

    men = next(r for r in rows if r["event"].gender == Gender.MEN)
    assert men["status"] == "Finished"
    assert (men["placement"].winner.label, men["placement"].runner_up.label) == ("COMP 1", "MECH 1")


def test_carrom_lists_all_four_events_each_with_its_own_page(client):
    html = client.get("/sports/carrom/").content.decode()

    for path in (
        "/events/carrom/men/singles/",
        "/events/carrom/men/doubles/",
        "/events/carrom/women/singles/",
        "/events/carrom/women/doubles/",
    ):
        assert f'href="{path}"' in html, path


# ── Event page (FR-03) ────────────────────────────────


def test_group_event_shows_the_table_with_who_is_through(client, college_admin):
    ev, group, (comp, mech, it) = football_group(college_admin)

    response = client.get(url(ev))

    (card,) = response.context["groups"]
    assert [r.team for r in card["s"].table.rows] == [comp, mech, it]
    assert card["s"].through == {comp.pk, mech.pk}
    html = response.content.decode()
    assert "Played out: the top 2 go through." in html
    assert html.count(">through</span>") == 2
    assert "Group A matches" in html
    assert "No knockout matches yet." in html


def test_a_level_qualifying_line_says_a_decider_will_settle_it(client, college_admin):
    # A beats B, B beats C, C beats A: all three level, so the line after 2nd is tied.
    ev, group, _ = football_group(college_admin, scores=((1, 0), (0, 1), (1, 0)))

    response = client.get(url(ev))

    assert response.context["groups"][0]["s"].through == set()
    assert "a decider will settle it" in response.content.decode()
    assert "Record the decider" not in response.content.decode()  # the console's form


def test_knockout_rounds_in_order_and_the_winner_once_the_final_is_played(client, college_admin):
    ev, group, (comp, mech, it) = football_group(college_admin)
    play(college_admin, ev, comp, mech, (3, 1), stage=Stage.FINAL)

    response = client.get(url(ev))

    ctx, html = response.context, response.content.decode()
    assert [label for label, _ in ctx["rounds"]] == ["Final"]
    assert (ctx["placement"].winner, ctx["placement"].runner_up) == (comp, mech)
    assert ctx["status"] == "Finished"
    assert "Runner-up" in html
    assert 'id="live-section"' not in html  # nothing left to go live


def test_a_live_match_shows_in_the_events_own_live_section(client, college_admin):
    match = live_match(college_admin, "kabaddi")
    live_match(college_admin, "volleyball")  # another event's: not shown here

    response = client.get(url(match.event))

    assert [m.pk for m in response.context["matches"]] == [match.pk]
    assert response.context["status"] == "Live"
    assert f"event={match.event_id}" in response.content.decode()  # polls this event only


def test_league_event_has_one_table_and_decides_winner_and_runner_up(client, college_admin):
    ev = event("cricket", Gender.WOMEN)
    comp, mech, it = teams_in(college_admin, ev, ("COMP", "MECH", "IT"))
    for home, away, score in ((comp, mech, (50, 40)), (comp, it, (60, 30)), (mech, it, (45, 44))):
        play(college_admin, ev, home, away, score, stage=Stage.LEAGUE)

    response = client.get(url(ev))

    ctx, html = response.context, response.content.decode()
    assert ctx["groups"] == [] and len(ctx["league_matches"]) == 3
    assert (ctx["placement"].winner, ctx["placement"].runner_up) == (comp, mech)
    assert "Knockout rounds" not in html and "Groups" not in html
    assert ">winner</span>" in html and ">runner-up</span>" in html


def test_knockout_only_event_has_no_table(client, college_admin):
    match = live_match(college_admin, "chess", start=False)

    html = client.get(url(match.event)).content.decode()

    assert "Knockout rounds" in html and "Final" in html
    assert "Groups" not in html and "Table" not in html


def test_knockouts_drawn_without_groups_say_nothing_about_groups(client, college_admin):
    match = live_match(college_admin, "football", start=False)  # straight to a final

    html = client.get(url(match.event)).content.decode()

    assert "Groups aren&#x27;t drawn yet" not in html and "Groups aren't drawn yet" not in html
    assert "Final" in html


def test_an_empty_event_explains_itself(client):
    html = client.get(url(event("football"))).content.decode()

    for empty in ("Groups aren't drawn yet.", "No knockout matches yet.", "No entries yet."):
        assert empty in html, empty


def test_the_console_and_the_public_page_agree_on_who_is_through(client, college_admin):
    ev, group, _ = football_group(college_admin)
    public = client.get(url(ev)).context["groups"][0]["s"].through

    client.force_login(college_admin)
    console = client.get(reverse("console:event_groups", args=[ev.pk]))

    assert console.context["cards"][0]["standings"]["through"] == public


# ── Team page (FR-04) ─────────────────────────────────


def test_team_page_shows_roster_captain_and_matches_but_no_roll_numbers(client, college_admin):
    match = live_match(college_admin, start=False)
    team = match.home_team
    captain = PlayerFactory(
        full_name="Aarav Mehta", department=team.department, roll_number="RN-X1"
    )
    meet.add_player(
        actor=college_admin, team=team, player=captain, jersey_number=7, is_captain=True
    )

    response = client.get(team.get_absolute_url())

    html = response.content.decode()
    assert "Aarav Mehta" in html and ">7</span>" in html and 'title="Captain"' in html
    assert "RN-X1" not in html  # NFR-03
    assert [m.pk for m in response.context["matches"]] == [match.pk]
    assert url(match.event) in html


# ── Links and shared rules ────────────────────────────


def test_home_and_match_pages_link_to_sports_events_and_teams(client, college_admin):
    match = live_match(college_admin, start=False)

    home = client.get(reverse("web:home")).content.decode()
    page = client.get(reverse("web:match", args=[match.pk])).content.decode()

    assert 'href="/sports/football/"' in home and 'href="/events/football/men/"' in home
    assert 'href="/events/carrom/men/doubles/"' in home
    assert url(match.event) in page and match.home_team.get_absolute_url() in page


def pages_of(admin):
    ev, group, (comp, *_) = football_group(admin)
    return ["/sports/football/", url(ev), comp.get_absolute_url()]


@pytest.mark.parametrize("logged_in", [False, True])
def test_pages_are_shared_and_never_per_visitor(client, college_admin, logged_in):
    paths = pages_of(college_admin)
    if logged_in:
        client.force_login(college_admin)

    for path in paths:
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


def test_query_count_does_not_grow_with_matches(client, college_admin):
    # The match row prints the winner's label: without winner__department and
    # winner__event preloaded, each finished match cost two more queries.
    paths = pages_of(college_admin)
    before = query_counts(client, paths)
    ev = event("football")
    comp, mech = (ev.teams.get(department__short_code=code) for code in ("COMP", "MECH"))
    play(college_admin, ev, comp, mech, (1, 0), stage=Stage.SF)
    play(college_admin, ev, comp, mech, (2, 0), stage=Stage.FINAL)

    after = query_counts(client, paths)

    assert all(a <= b for a, b in zip(after, before, strict=True)), (before, after)
    assert max(after) <= 12, after
