"""P5-15: today's schedule (FR-44), my department (FR-43) and add to calendar (FR-45)."""

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from django.contrib.staticfiles import finders
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.competition.models import Match
from apps.meet.models import Department, Event
from apps.web import ics
from apps.web.tests.test_fixtures_and_awards import FIXTURES, fixture, group_of, listed

pytestmark = pytest.mark.django_db

TODAY = reverse("web:today")
# 23:30 on 26 January in India: 18:00 UTC. The Indian day ends half an hour later.
NOW = datetime(2027, 1, 26, 18, 0, tzinfo=UTC)
INDIAN_MIDNIGHT = datetime(2027, 1, 26, 18, 30, tzinfo=UTC)


@pytest.fixture
def three(college_admin):
    """Three unplayed football matches between COMP, MECH and IT."""
    group, t = group_of(college_admin, "football")
    pairs = (("COMP", "MECH"), ("MECH", "IT"), ("COMP", "IT"))
    return [fixture(college_admin, group, t[a], t[b]) for a, b in pairs]


def at(match, when, **fields):
    Match.objects.filter(pk=match.pk).update(scheduled_at=when, **fields)
    match.refresh_from_db()
    return match


def today_page(client):
    with patch("django.utils.timezone.now", return_value=NOW):
        return client.get(TODAY)


def pks(response):
    return [m.pk for m in response.context["matches"]]


# ── Today (FR-44) ─────────────────────────────────────────────────────────


def test_today_starts_and_ends_at_indian_midnight(client, three):
    last, tomorrow, yesterday = three
    at(last, INDIAN_MIDNIGHT - timedelta(minutes=1))
    at(tomorrow, INDIAN_MIDNIGHT)
    at(yesterday, INDIAN_MIDNIGHT - timedelta(days=1, minutes=1))

    response = today_page(client)

    assert pks(response) == [last.pk]
    assert "Tuesday 26 January" in response.content.decode()


def test_today_is_in_time_order_and_keeps_finished_matches(client, three):
    late, early, middle = three
    at(late, NOW)
    at(early, NOW - timedelta(hours=9), status=Match.Status.COMPLETED)
    at(middle, NOW - timedelta(hours=4))

    assert pks(today_page(client)) == [early.pk, middle.pk, late.pk]


def test_a_live_match_is_listed_whatever_its_planned_time(client, three):
    untimed, overdue, planned = three
    at(untimed, None, status=Match.Status.LIVE)
    at(overdue, NOW - timedelta(days=2), status=Match.Status.LIVE)
    at(planned, NOW)

    response = today_page(client)

    assert pks(response) == [untimed.pk, overdue.pk, planned.pk]
    assert response.content.decode().count("</span> Live</span>") == 2


def test_a_day_without_matches_shows_the_next_match_day(client, three):
    first, same_day, later = three
    at(first, NOW + timedelta(days=2))
    at(same_day, NOW + timedelta(days=2, minutes=5))
    at(later, NOW + timedelta(days=3))

    response = today_page(client)

    assert pks(response) == [first.pk, same_day.pk]
    assert "No matches today. The next ones are on Thursday 28 January." in (
        response.content.decode()
    )


def test_today_with_nothing_ahead_says_so(client, three):
    at(three[0], NOW - timedelta(days=5))

    response = today_page(client)

    assert pks(response) == []
    assert "No matches today, and none after it have a time yet." in response.content.decode()


def test_today_leaves_out_inactive_events(client, three):
    at(three[0], NOW)
    Event.objects.filter(pk=three[0].event_id).update(is_active=False)

    assert pks(today_page(client)) == []


def test_today_costs_the_same_queries_however_many_matches(client, three):
    at(three[0], NOW)
    today_page(client)
    with CaptureQueriesContext(
        connection,
    ) as one:
        today_page(client)
    at(three[1], NOW)
    at(three[2], NOW)
    with CaptureQueriesContext(connection) as many:
        today_page(client)

    assert len(many) == len(one)


# ── My department (FR-43) ─────────────────────────────────────────────────


def test_the_department_filter_finds_both_sides(client, three):
    comp_mech, mech_it, comp_it = three

    response = client.get(FIXTURES, {"dept": "MECH"})

    assert set(listed(response)) == {comp_mech.pk, mech_it.pk}
    assert '<option value="MECH" selected>' in response.content.decode()
    assert set(listed(client.get(FIXTURES, {"dept": "comp"}))) == {comp_mech.pk, comp_it.pk}


def test_the_department_filter_reaches_past_the_first_page(client, three, monkeypatch):
    monkeypatch.setattr("apps.web.pages.FIXTURES_PER_PAGE", 1)
    at(three[0], NOW)
    at(three[1], NOW + timedelta(hours=1))

    page = client.get(FIXTURES, {"dept": "IT"})
    assert listed(page) == [three[1].pk]  # COMP v MECH fills page 1 of the full list
    assert "dept=IT" in page.content.decode()  # the Next link keeps the filter


@pytest.mark.parametrize("junk", ["NOPE", "<script>", "", "MECH' OR 1=1"])
def test_an_unknown_department_is_ignored(client, three, junk):
    response = client.get(FIXTURES, {"dept": junk})

    assert response.status_code == 200
    assert len(listed(response)) == 3
    assert "<script>'" not in response.content.decode()


def test_rows_carry_department_codes_for_the_script_to_label(client, three):
    html = client.get(FIXTURES).content.decode()

    assert 'data-depts="COMP MECH"' in html
    assert html.count("<span data-mine hidden") == 3
    assert "js/my-department.js" in html and "<div data-my-department hidden" in html
    for code in Department.objects.values_list("short_code", flat=True):
        assert f'<option value="{code}">{code} · ' in html


def test_the_choice_stays_in_the_browser():
    """FR-43: the script never sends the choice anywhere, and never sets a cookie."""
    with open(finders.find("js/my-department.js"), encoding="utf-8") as file:
        script = file.read()

    assert "localStorage" in script
    for sender in ("fetch(", "XMLHttpRequest", "sendBeacon", "document.cookie", "htmx"):
        assert sender not in script, sender


# ── Add to calendar (FR-45) ───────────────────────────────────────────────


def calendar(match):
    return reverse("web:match_calendar", args=[match.pk])


def test_the_calendar_file_has_the_match_in_utc(client, three):
    # 16:30 in India is 11:00 UTC.
    match = at(three[0], datetime(2027, 1, 27, 11, 0, tzinfo=UTC), venue="Main ground, Nerul")

    response = client.get(calendar(match))
    body = response.content.decode()
    lines = body.replace("\r\n ", "").split("\r\n")

    assert response["Content-Type"] == "text/calendar; charset=utf-8"
    assert "DTSTART:20270127T110000Z" in lines and "DTEND:20270127T120000Z" in lines
    assert any(line.startswith("SUMMARY:COMP v MECH: Football") for line in lines)
    assert "LOCATION:Main ground\\, Nerul" in lines
    assert f"URL:http://testserver{reverse('web:match', args=[match.pk])}" in lines
    assert lines[0] == "BEGIN:VCALENDAR" and body.endswith("END:VCALENDAR\r\n")
    assert "\n" not in body.replace("\r\n", "")
    assert not any(line.startswith("METHOD") for line in lines)  # RFC 5546: needs an ORGANIZER


def test_no_calendar_file_without_a_time_or_a_public_match(client, three):
    assert client.get(calendar(three[0])).status_code == 404
    at(three[0], NOW)
    Event.objects.filter(pk=three[0].event_id).update(is_active=False)
    assert client.get(calendar(three[0])).status_code == 404
    assert client.get(reverse("web:match_calendar", args=[999999])).status_code == 404


def test_a_venue_cannot_add_lines_to_the_calendar_file(client, three):
    match = at(three[0], NOW, venue="Hall\r\nATTENDEE:x;y\\")

    lines = client.get(calendar(match)).content.decode().split("\r\n")

    assert "LOCATION:Hall\\nATTENDEE:x\\;y\\\\" in lines
    assert not any(line.startswith("ATTENDEE") for line in lines)


def test_long_lines_are_folded_by_bytes_and_unfold_unchanged():
    line = "LOCATION:" + "मैदान " * 30

    folded = ics._fold(line)

    assert all(len(piece.encode()) <= 75 for piece in folded.split("\r\n"))
    assert folded.replace("\r\n ", "") == line


def test_only_an_upcoming_timed_match_offers_the_calendar(client, three):
    match = three[0]
    page = reverse("web:match", args=[match.pk])

    assert "Add to calendar" not in client.get(page).content.decode()
    at(match, timezone.now() + timedelta(days=1))
    assert f'href="{calendar(match)}"' in client.get(page).content.decode()
    at(match, match.scheduled_at, status=Match.Status.LIVE)
    assert "Add to calendar" not in client.get(page).content.decode()


# ── Shared rules ──────────────────────────────────────────────────────────


def test_the_new_pages_are_the_same_for_everyone(client, college_admin, three):
    at(three[0], NOW)
    urls = (TODAY, f"{FIXTURES}?dept=MECH", calendar(three[0]))
    with patch("django.utils.timezone.now", return_value=NOW):
        before = [client.get(url) for url in urls]
        client.force_login(college_admin)
        after = [client.get(url) for url in urls]

    for one, two in zip(before, after, strict=True):
        assert one.content == two.content
        assert "s-maxage=30" in two["Cache-Control"] and "public" in two["Cache-Control"]
        assert "Cookie" not in two.get("Vary", "")
        assert not two.cookies


def test_today_is_in_the_menu_and_on_home(client):
    assert f'href="{TODAY}" class="site-link whitespace-nowrap" aria-current="page"' in (
        client.get(TODAY).content.decode()
    )
    assert client.get(reverse("web:home")).content.decode().count(f'href="{TODAY}"') == 2
