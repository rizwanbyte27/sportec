"""
Milestone A of P5-05: login, logout, password change and the console dashboard
(API_SPEC §4, §5.1).
"""

import pytest
from django.core.exceptions import PermissionDenied
from django.test import RequestFactory
from django.urls import reverse
from django.views import defaults

from apps.accounts.models import EventAssignment
from apps.console import urls as console_urls
from apps.meet import services
from apps.meet.models import Event
from apps.meet.tests.factories import PlayerFactory, department, event

pytestmark = pytest.mark.django_db

PASSWORD = "s3cure-pass!"  # the conftest fixtures' test password


def console_url_names():
    """Every console route, with 1 for any id, so new routes are covered automatically."""
    for pattern in console_urls.urlpatterns:
        kwargs = {name: 1 for name in pattern.pattern.converters}
        yield reverse(f"console:{pattern.name}", kwargs=kwargs)


# ── Login protection ───────────────────────────────────


@pytest.mark.parametrize("url", list(console_url_names()))
def test_every_console_page_needs_login(client, url):
    response = client.get(url)

    assert response.status_code == 302
    assert response["Location"] == f"/accounts/login/?next={url}"


def test_admin_disabled_after_login_is_logged_out(client, college_admin):
    client.force_login(college_admin)
    college_admin.is_active = False
    college_admin.save()

    response = client.get("/console/")

    assert response.status_code == 302
    assert response["Location"].startswith("/accounts/login/")


# ── Login / logout ─────────────────────────────────────


def test_login_page_renders(client):
    response = client.get("/accounts/login/")

    assert response.status_code == 200
    assert "Log in" in response.content.decode()


def test_login_goes_to_the_console(client, sport_admin):
    response = client.post(
        "/accounts/login/", {"username": "SPORT@terna.ac.in", "password": PASSWORD}
    )

    assert response.status_code == 302
    assert response["Location"] == "/console/"


def test_login_follows_next(client, sport_admin):
    response = client.post(
        "/accounts/login/?next=/console/",
        {"username": "sport@terna.ac.in", "password": PASSWORD, "next": "/console/"},
    )

    assert response["Location"] == "/console/"


def test_login_refuses_an_outside_next_url(client, sport_admin):
    """Open-redirect protection: ?next= may only point at this site."""
    response = client.post(
        "/accounts/login/",
        {"username": "sport@terna.ac.in", "password": PASSWORD, "next": "https://evil.example/"},
    )

    assert response["Location"] == "/console/"


def test_wrong_password_shows_an_error(client, sport_admin):
    response = client.post("/accounts/login/", {"username": "sport@terna.ac.in", "password": "x"})

    assert response.status_code == 200
    assert "enter a correct email address and password" in response.content.decode()
    assert "_auth_user_id" not in client.session


def test_disabled_admin_cannot_log_in(client, sport_admin):
    sport_admin.is_active = False
    sport_admin.save()

    response = client.post(
        "/accounts/login/", {"username": "sport@terna.ac.in", "password": PASSWORD}
    )

    assert response.status_code == 200
    assert "_auth_user_id" not in client.session


def test_logged_in_admin_skips_the_login_page(client, sport_admin):
    client.force_login(sport_admin)

    assert client.get("/accounts/login/")["Location"] == "/console/"


def test_logout_is_post_only(client, sport_admin):
    client.force_login(sport_admin)

    assert client.get("/accounts/logout/").status_code == 405
    response = client.post("/accounts/logout/")

    assert response["Location"] == "/"
    assert "_auth_user_id" not in client.session


def test_password_change(client, sport_admin):
    client.force_login(sport_admin)

    response = client.post(
        "/accounts/password/change/",
        {
            "old_password": PASSWORD,
            "new_password1": "a-much-longer-pass-2027",
            "new_password2": "a-much-longer-pass-2027",
        },
    )

    assert response["Location"] == "/accounts/password/change/done/"
    sport_admin.refresh_from_db()
    assert sport_admin.check_password("a-much-longer-pass-2027")
    assert client.get("/console/").status_code == 200  # this session stays logged in


# ── Dashboard ──────────────────────────────────────────


def test_college_admin_sees_every_active_event(client, college_admin):
    Event.objects.filter(sport__code="chess").update(is_active=False)
    client.force_login(college_admin)

    response = client.get("/console/")

    assert response.status_code == 200
    rows = response.context["rows"]
    assert len(rows) == Event.objects.filter(is_active=True).count()
    assert all(row["event"].sport.code != "chess" for row in rows)


def test_sport_admin_sees_only_assigned_events(client, sport_admin):
    football = event("football")
    EventAssignment.objects.create(user=sport_admin, event=football)
    client.force_login(sport_admin)

    response = client.get("/console/")

    assert [row["event"] for row in response.context["rows"]] == [football]
    html = response.content.decode()
    assert "you manage 1 event" in html
    assert "Cricket (Men)" not in html  # not in the table nor the sidebar


def test_sport_admin_without_events_sees_an_explanation(client, sport_admin):
    client.force_login(sport_admin)

    html = client.get("/console/").content.decode()

    assert "No events assigned yet" in html
    assert "Django admin" not in html  # settings link is College Admin only


def test_dashboard_lists_rosters_below_the_minimum(client, college_admin):
    football = event("football")  # squad minimum 9
    team = services.create_team(actor=college_admin, event=football, department=department("COMP"))
    services.add_player(actor=college_admin, team=team, player=PlayerFactory())
    client.force_login(college_admin)

    response = client.get("/console/")

    assert response.context["team_count"] == 1
    assert response.context["incomplete"] == [team]
    assert "1 player · needs at least 9" in response.content.decode()


# ── 403 page ───────────────────────────────────────────


def test_403_page_shows_the_reason_and_links_to_the_console(sport_admin):
    request = RequestFactory().get("/console/")
    request.user = sport_admin

    response = defaults.permission_denied(
        request, PermissionDenied("You don't manage Chess (Men).")
    )

    html = response.content.decode()
    assert response.status_code == 403
    assert "You don&#x27;t manage Chess (Men)." in html
    assert 'href="/console/"' in html


def test_phone_menu_holds_the_navigation(client, college_admin):
    """Phones get a slim top bar; the nav sits in its Menu, not above the page content."""
    client.force_login(college_admin)

    html = client.get("/console/").content.decode()

    menu = html.index("<details")
    assert html.index('aria-label="Console"', menu) < html.index("</details>", menu)
    assert html.count('aria-label="Console"') == 2  # phone menu + desktop sidebar
    assert html.index("</details>") < html.index('id="main"')
