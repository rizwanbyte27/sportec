"""
Milestone C of P5-05: event workspace and roster editor (API_SPEC §5.4).
Acceptance criterion 2: a Sport Admin runs their own event and gets 403 in another.
"""

import pytest

from apps.accounts.models import EventAssignment
from apps.meet import services
from apps.meet.models import Gender, RosterEntry, Team
from apps.meet.tests.factories import PlayerFactory, department, event

pytestmark = pytest.mark.django_db


@pytest.fixture
def football():
    return event("football")  # team event, squad 9..13


@pytest.fixture
def football_admin(client, sport_admin, football):
    """Logged in as a Sport Admin who manages Football (Men) only."""
    EventAssignment.objects.create(user=sport_admin, event=football)
    client.force_login(sport_admin)
    return sport_admin


@pytest.fixture
def comp_team(college_admin, football):
    return services.create_team(actor=college_admin, event=football, department=department("COMP"))


def messages_of(response) -> list[str]:
    return [str(m) for m in response.context["messages"]]


# ── Permissions: the acceptance criterion ──────────────


def test_sport_admin_runs_their_own_event_end_to_end(client, football_admin, football):
    """Workspace → add team → roster → add player → remove player, all as the Sport Admin."""
    assert client.get(f"/console/events/{football.pk}/").status_code == 200

    client.post(f"/console/events/{football.pk}/teams/new/", {"department": department("COMP").pk})
    team = Team.objects.get(event=football)
    assert client.get(f"/console/teams/{team.pk}/roster/").status_code == 200

    player = PlayerFactory()
    client.post(
        f"/console/teams/{team.pk}/roster/add/",
        {"player": player.pk, "jersey_number": 10, "is_captain": "on"},
    )
    entry = RosterEntry.objects.get(team=team)
    assert (entry.player, entry.jersey_number, entry.is_captain) == (player, 10, True)
    assert entry.added_by == football_admin

    client.post(f"/console/roster/{entry.pk}/remove/")
    assert not RosterEntry.objects.exists()


def test_sport_admin_gets_403_everywhere_in_another_event(client, football_admin, college_admin):
    cricket = event("cricket")
    team = services.create_team(actor=college_admin, event=cricket, department=department("COMP"))
    entry = services.add_player(actor=college_admin, team=team, player=PlayerFactory())

    responses = [
        client.get(f"/console/events/{cricket.pk}/"),
        client.post(
            f"/console/events/{cricket.pk}/teams/new/", {"department": department("MECH").pk}
        ),
        client.get(f"/console/teams/{team.pk}/roster/"),
        client.post(f"/console/teams/{team.pk}/roster/add/", {"player": PlayerFactory().pk}),
        client.post(f"/console/roster/{entry.pk}/remove/"),
        client.post(f"/console/teams/{team.pk}/delete/"),
    ]

    assert [r.status_code for r in responses] == [403] * 6
    assert "You don&#x27;t manage Cricket (Men)." in responses[0].content.decode()
    assert Team.objects.filter(event=cricket).count() == 1
    assert RosterEntry.objects.filter(team=team).count() == 1


def test_sidebar_links_only_to_own_events(client, football_admin, football):
    cricket = event("cricket")

    html = client.get("/console/").content.decode()

    assert f'href="/console/events/{football.pk}/"' in html
    assert f'href="/console/events/{cricket.pk}/"' not in html


def nav_of(response) -> dict[str, tuple[list[str], bool]]:
    """{"Men": (["Football", ...], starts open), ...} as the sidebar shows it."""
    return {
        s["label"]: ([e.short_name for e in s["events"]], s["open"])
        for s in response.context["nav_sections"]
    }


def test_sidebar_splits_events_into_men_and_women(client, college_admin):
    client.force_login(college_admin)

    nav = nav_of(client.get("/console/"))

    assert list(nav) == ["Men", "Women"]
    assert nav["Men"][1] is nav["Women"][1] is False  # all 20 events: sections start closed
    assert "Football" in nav["Men"][0]
    assert "Throwball" in nav["Women"][0]


def test_section_holding_the_current_event_opens_itself(client, college_admin):
    client.force_login(college_admin)
    women_chess = event("chess", gender="F")

    html = client.get(f"/console/events/{women_chess.pk}/").content.decode()

    opened = html.split('<details class="group/sec" open>')
    summaries = [part.split("</summary>")[0] for part in opened[1:]]
    open_sections = [text.split(">", 1)[1].split()[0] for text in summaries]
    assert open_sections == ["Women", "Women"]  # phone menu and desktop sidebar


def test_few_events_are_all_shown_open(client, football_admin, football):
    assert nav_of(client.get("/console/")) == {"Men": (["Football"], True)}


@pytest.mark.parametrize(
    "url", ["/console/teams/1/delete/", "/console/teams/1/roster/add/", "/console/roster/1/remove/"]
)
def test_writes_are_post_only(client, college_admin, url):
    client.force_login(college_admin)

    assert client.get(url).status_code == 405


# ── Workspace ──────────────────────────────────────────


def test_second_team_from_a_department_is_refused_with_a_message(client, college_admin, comp_team):
    client.force_login(college_admin)

    response = client.post(
        f"/console/events/{comp_team.event_id}/teams/new/", {"department": department("COMP").pk}
    )

    assert response.status_code == 200
    assert response.context["form"].errors  # BR-01, shown on the form
    assert Team.objects.count() == 1


def test_individual_event_numbers_entries(client, college_admin):
    chess = event("chess")
    client.force_login(college_admin)

    for _ in range(2):
        client.post(f"/console/events/{chess.pk}/teams/new/", {"department": department("COMP").pk})

    html = client.get(f"/console/events/{chess.pk}/").content.decode()
    assert "COMP 1" in html and "COMP 2" in html


def test_removing_a_team_removes_its_roster(client, college_admin, comp_team):
    services.add_player(actor=college_admin, team=comp_team, player=PlayerFactory())
    client.force_login(college_admin)

    response = client.post(f"/console/teams/{comp_team.pk}/delete/", follow=True)

    assert not Team.objects.exists()
    assert not RosterEntry.objects.exists()
    assert "Removed COMP from Football (Men)." in messages_of(response)


# ── Roster editor ──────────────────────────────────────


def test_default_suggestions_are_the_entrys_department_and_category(
    client, college_admin, comp_team
):
    suggested = PlayerFactory(full_name="Kunal Mehta")
    PlayerFactory(department=department("MECH"))
    PlayerFactory(gender=Gender.WOMEN)
    client.force_login(college_admin)

    results = client.get(f"/console/teams/{comp_team.pk}/roster/").context["results"]

    assert [r["player"] for r in results] == [suggested]


def test_search_explains_why_a_player_cannot_be_added(client, college_admin, comp_team):
    PlayerFactory(full_name="Sahil Kadam")
    PlayerFactory(full_name="Sahil Shaikh", department=department("IT"))
    PlayerFactory(full_name="Sahiba Ansari", gender=Gender.WOMEN)
    PlayerFactory(full_name="Sahil New", eligibility_confirmed=False, eligibility_confirmed_at=None)
    client.force_login(college_admin)

    results = client.get(f"/console/teams/{comp_team.pk}/roster/", {"q": "sahi"}).context["results"]

    assert {r["player"].full_name: r["blocked"] for r in results} == {
        "Sahil Kadam": "",
        "Sahil Shaikh": "Other department",
        "Sahiba Ansari": "Women's category",
        "Sahil New": "Eligibility not confirmed",
    }


def test_taken_jersey_is_shown_next_to_the_field(client, college_admin, comp_team):
    services.add_player(
        actor=college_admin,
        team=comp_team,
        player=PlayerFactory(full_name="Rohan Verma"),
        jersey_number=10,
    )
    newcomer = PlayerFactory(full_name="Sahil Kadam")
    client.force_login(college_admin)

    response = client.post(
        f"/console/teams/{comp_team.pk}/roster/add/", {"player": newcomer.pk, "jersey_number": 10}
    )

    assert response.status_code == 200
    row = next(r for r in response.context["results"] if r["player"] == newcomer)
    assert row["form"].errors["jersey_number"] == ["Jersey 10 is already used by Rohan Verma."]
    assert "Jersey 10 is already used by Rohan Verma." in response.content.decode()


def test_full_roster_error_is_shown_form_wide(client, college_admin):
    """BR-24 reports on "team", which isn't a form field: it must not crash the page."""
    singles = event("chess")  # 1 player per entry
    entry = services.create_team(actor=college_admin, event=singles, department=department("COMP"))
    services.add_player(actor=college_admin, team=entry, player=PlayerFactory())
    client.force_login(college_admin)

    response = client.post(f"/console/teams/{entry.pk}/roster/add/", {"player": PlayerFactory().pk})

    assert response.status_code == 200
    assert "roster is full" in response.content.decode()
    assert entry.roster.count() == 1


def test_singles_roster_has_no_jersey_or_captain_fields(client, college_admin):
    entry = services.create_team(
        actor=college_admin, event=event("chess"), department=department("COMP")
    )
    PlayerFactory()
    client.force_login(college_admin)

    html = client.get(f"/console/teams/{entry.pk}/roster/").content.decode()

    assert 'name="jersey_number"' not in html
    assert 'name="is_captain"' not in html
