"""
Console layout on a phone and on a desktop: existing data before the add forms, compact
"Add player" rows, a sidebar whose footer stays put, short rosters above the events, and
row buttons side by side. The widths themselves are checked in a browser.
"""

import re

import pytest
from django.conf import settings
from django.urls import reverse

from apps.accounts.models import EventAssignment
from apps.competition import services as competition
from apps.competition.models import Match
from apps.meet import services as meet
from apps.meet.models import EntryKind
from apps.meet.tests.factories import PlayerFactory, department, event

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin_client(client, college_admin):
    client.force_login(college_admin)
    return client


@pytest.fixture
def football():
    return event("football")  # groups, then knockouts; squad 9..13


@pytest.fixture
def teams(college_admin, football):
    return [
        meet.create_team(actor=college_admin, event=football, department=department(code))
        for code in ("COMP", "MECH")
    ]


@pytest.fixture
def final(college_admin, football, teams):
    return competition.create_match(
        actor=college_admin,
        event=football,
        stage=Match.Stage.FINAL,
        home_team=teams[0],
        away_team=teams[1],
        venue="Main ground",
    )


def page(client, name, *args, **query):
    return client.get(reverse(f"console:{name}", args=args), query).content.decode()


def element(html, marker, end):
    """The page from the tag holding `marker` to the next `end`."""
    start = html.rindex("<", 0, html.index(marker))
    return html[start : html.index(end, start)]


def ids(html):
    return re.findall(r'\sid="([^"]+)"', html)


# ── Data first, then the add form ───────────────────────


def test_the_roster_comes_before_its_add_form(admin_client, teams):
    html = page(admin_client, "roster", teams[0].pk)

    assert html.index(">Players</h2>") < html.index('id="add-player"')
    assert "order-first" not in html


def test_the_roster_has_a_phone_link_down_to_add_player(admin_client, teams):
    html = page(admin_client, "roster", teams[0].pk)

    link = element(html, 'href="#add-player"', "</a>")
    assert "xl:hidden" in link and "Add player" in link
    assert html.index(link) < html.index(">Players</h2>")


@pytest.mark.parametrize(
    ("screen", "anchor", "data"),
    [("event_fixtures", "add-fixture", "<table"), ("event_groups", "add-group", "Not in a group")],
)
def test_an_event_page_shows_its_data_then_a_folded_add_form(
    admin_client, football, final, screen, anchor, data
):
    html = page(admin_client, screen, football.pk)

    section = element(html, f'id="{anchor}"', "</section>")
    assert html.index(data) < html.index(f'id="{anchor}"')
    assert re.search(r"<details[^>]*>", section) and not re.search(r"<details[^>]*\sopen", section)
    assert "min-h-11" in re.search(r"<summary[^>]*>", section)[0]
    # Desktop shows the closed content without its summary, so the form is always open there.
    assert "xl:details-content:[content-visibility:visible]" in section
    assert section.count("<form") == 1 and f'#{anchor}" class="mt-2' in section
    # Fixtures can be a long list, so a link above it jumps to the form (below xl only).
    jump = html.find(f'href="#{anchor}"')
    assert (0 < jump < html.index(data)) == (screen == "event_fixtures")
    assert len(ids(html)) == len(set(ids(html)))


def test_a_refused_fixture_opens_the_form_and_lands_on_it(admin_client, football, teams):
    url = reverse("console:match_add", args=[football.pk])
    assert f'action="{url}#add-fixture"' in page(admin_client, "event_fixtures", football.pk)

    html = admin_client.post(url, {"stage": "SF"}).content.decode()

    section = element(html, 'id="add-fixture"', "</section>")
    assert re.search(r"<details[^>]*\sopen>", section) and "This field is required." in section


def test_a_refused_group_opens_the_form_and_lands_on_it(admin_client, football):
    url = reverse("console:group_add", args=[football.pk])
    assert f'action="{url}#add-group"' in page(admin_client, "event_groups", football.pk)

    html = admin_client.post(url, {"name": ""}).content.decode()

    section = element(html, 'id="add-group"', "</section>")
    assert re.search(r"<details[^>]*\sopen>", section) and "This field is required." in section


def test_a_fixture_shows_its_time_and_venue_on_a_phone_too(admin_client, football, final):
    html = page(admin_client, "event_fixtures", football.pk)

    phone = element(html, "text-muted sm:hidden", "</span>")
    assert "Not fixed · Main ground" in phone


# ── Adding a player ─────────────────────────────────────


def test_searching_and_adding_come_back_to_the_add_section(admin_client, teams):
    player = PlayerFactory(full_name="Kunal Mehta")
    roster = reverse("console:roster", args=[teams[0].pk])
    add = reverse("console:roster_add", args=[teams[0].pk])

    first = page(admin_client, "roster", teams[0].pk)
    refused = admin_client.post(add, {"player": player.pk, "jersey_number": -1}).content.decode()

    for html in (first, refused):  # after a refusal the address is the add one: POST only
        assert f'<form method="get" action="{roster}#add-player"' in html
        assert f'<form method="post" action="{add}#add-player"' in html


def test_a_refused_add_says_who_and_links_to_the_reason(admin_client, college_admin, teams):
    taken, player = PlayerFactory(full_name="Rohan Verma"), PlayerFactory(full_name="Kunal Mehta")
    meet.add_player(actor=college_admin, team=teams[0], player=taken, jersey_number=10)

    html = admin_client.post(
        reverse("console:roster_add", args=[teams[0].pk]),
        {"player": player.pk, "jersey_number": 10},
    ).content.decode()

    top = html[html.index('id="add-player"') : html.index('role="search"')]
    assert "Kunal Mehta was not added." in top and f'href="#candidate-{player.pk}"' in top
    row = element(html, f'id="candidate-{player.pk}"', "</li>")
    assert "Jersey 10 is already used by Rohan Verma." in row
    assert f'id="id_{player.pk}_jersey_number_error"' in row  # what aria-describedby names


def test_every_candidate_row_labels_its_own_inputs(admin_client, teams):
    players = [PlayerFactory(full_name="Kunal Mehta"), PlayerFactory(full_name="Om Raut")]

    html = page(admin_client, "roster", teams[0].pk)

    assert len(ids(html)) == len(set(ids(html)))
    for player in players:
        row = element(html, f'id="candidate-{player.pk}"', "</li>")
        jersey = f"id_{player.pk}_jersey_number"
        assert f'<label for="{jersey}" class="sr-only">Jersey for {player.full_name}' in row
        assert f'id="{jersey}"' in row
        assert 'name="is_captain"' in row and player.roll_number in row
        assert f'Add<span class="sr-only"> {player.full_name}</span>' in row


def test_a_blocked_player_shows_why_and_has_no_form(admin_client, teams):
    player = PlayerFactory(
        full_name="Sahil New", eligibility_confirmed=False, eligibility_confirmed_at=None
    )

    row = element(page(admin_client, "roster", teams[0].pk), f'id="candidate-{player.pk}"', "</li>")

    assert "Eligibility not confirmed" in row and "<form" not in row


# ── The sidebar ─────────────────────────────────────────


def test_only_the_links_in_the_sidebar_scroll(admin_client):
    html = page(admin_client, "dashboard")

    sidebar = element(html, "<aside", "</aside>")
    nav = re.search(r'<nav aria-label="Console"[^>]*>', sidebar)[0]
    assert "lg:overflow-y-auto" in nav and "lg:flex-1" in nav
    footer = sidebar[sidebar.index("</nav>") :]
    assert "lg:shrink-0" in footer
    for link in ("Settings (Django admin)", "View public site", "Change password", "Log out"):
        assert link in footer


# ── The dashboard ───────────────────────────────────────


def test_short_rosters_come_before_the_events_and_link_to_their_roster(
    admin_client, college_admin, football, teams
):
    more = [
        meet.create_team(actor=college_admin, event=football, department=department(code))
        for code in ("CIVIL", "IT")
    ]

    html = page(admin_client, "dashboard")

    alert = element(html, 'aria-labelledby="short-rosters"', "</section>")
    assert "4 rosters below minimum" in alert
    assert html.index(alert) < html.index(">Events</h2>")
    first, rest = alert.split("<details>")
    assert first.count("<li>") == 3 and rest.count("<li>") == 1 and "Show 1 more" in rest
    for team in (*teams, *more):
        assert html.count(f'href="{reverse("console:roster", args=[team.pk])}"') == 1


def test_a_sport_admin_sees_only_their_own_short_rosters(client, sport_admin, football, teams):
    EventAssignment.objects.create(user=sport_admin, event=event("cricket"))
    client.force_login(sport_admin)

    assert "short-rosters" not in page(client, "dashboard")


# ── Row buttons ─────────────────────────────────────────


def test_row_buttons_sit_side_by_side_and_are_tall_enough(admin_client, football, final):
    for html in (
        page(admin_client, "departments"),
        page(admin_client, "event_workspace", football.pk),
        page(admin_client, "event_fixtures", football.pk),
    ):
        table = html[html.index("<tbody>") : html.index("</tbody>")]
        assert '<div class="flex items-start justify-end' in table  # no flex-wrap
        buttons = re.findall(r'class="btn-(?:ghost|primary) ([^"]*)"', table)
        assert buttons and all("min-h-10" in classes for classes in buttons)


def test_a_singles_candidate_row_is_just_the_add_button(admin_client, college_admin):
    chess = event("chess")
    assert chess.entry_kind != EntryKind.TEAM
    entry = meet.create_team(actor=college_admin, event=chess, department=department("COMP"))
    player = PlayerFactory()

    row = element(page(admin_client, "roster", entry.pk), f'id="candidate-{player.pk}"', "</li>")

    assert 'name="jersey_number"' not in row and 'name="is_captain"' not in row
    assert f'name="player" value="{player.pk}"' in row and "csrfmiddlewaretoken" in row


def test_the_date_and_time_box_is_styled_like_the_other_boxes():
    """It was missing from the shared rule: no border, and 24 px tall on a phone."""
    css = (settings.BASE_DIR / "static/css/sportec.css").read_text(encoding="utf-8")
    rules = re.findall(r"input:where\(([^)]*)\)[^{]*\{([^}]*)\}", css)
    boxes = [body for kinds, body in rules if "search" in kinds and "datetime-local" in kinds]
    assert any("min-height" in body and "border" in body for body in boxes)


def test_row_buttons_are_a_thumb_tall_on_a_phone(admin_client, football):
    player = PlayerFactory(department=department("COMP"), gender=football.gender)
    page = admin_client.get(reverse("console:players")).content.decode()
    link = re.search(rf'<a href="[^"]*/players/{player.pk}/edit/" class="([^"]*)"', page)
    assert "min-h-11" in link[1].split()  # 44 px; a smaller size only from 640 px
