"""P5-43, BR-58: football's added time counts by itself (15+1, 15+2) until End half."""

import re

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse

from apps.competition import clock, events, subs
from apps.competition.models import PlayerEvent
from apps.competition.tests.test_clock import act, fresh, run_for, started
from apps.competition.tests.test_squads import entries
from apps.competition.tests.test_subs import football, goal, shirts, sub
from apps.meet.models import Event
from apps.web import pages

pytestmark = pytest.mark.django_db

MIN = 60


def halves_of(minutes):
    Event.objects.filter(sport__code="football").update(half_minutes=minutes)


def first_half(admin, seconds, half=15):
    halves_of(half)
    match = football(admin)
    act(admin, match, "start")
    return run_for(match, seconds)


def second_half(admin, first, seconds):
    match = first_half(admin, first)
    act(admin, match, "end_half")
    act(admin, match, "second_half")
    return run_for(match, seconds)


# ── The clock ─────────────────────────────────────────


@pytest.mark.parametrize(
    ("seconds", "moment", "text"),
    [
        (14 * MIN + 59, (15, 0), "14:59"),
        (15 * MIN, (15, 1), "15:00 +0:00"),
        (15 * MIN + 59, (15, 1), "15:00 +0:59"),
        (16 * MIN, (15, 2), "15:00 +1:00"),
        (19 * MIN + 5, (15, 5), "15:00 +4:05"),
    ],
)
def test_added_time_starts_by_itself_at_the_half_length(college_admin, seconds, moment, text):
    match = first_half(college_admin, seconds)

    assert clock.moment(match) == moment
    assert clock.face(match).text == text


def test_the_second_half_starts_from_the_half_length_however_late_the_first_ended(college_admin):
    match = second_half(college_admin, first=25 * MIN, seconds=MIN + 30)
    assert clock.moment(match) == (17, 0)

    match = run_for(match, 15 * MIN)

    assert clock.moment(match) == (30, 2)
    assert clock.face(match).text == "30:00 +1:30"


def test_any_half_length_works(college_admin):
    assert clock.moment(first_half(college_admin, 21 * MIN, half=20)) == (20, 2)


def test_without_a_half_length_minutes_just_carry_on(college_admin):
    match = started(college_admin)
    act(college_admin, match, "start")

    assert clock.moment(run_for(match, 16 * MIN)) == (17, 0)


def test_kabaddi_still_stops_at_zero(college_admin):
    match = started(college_admin, "kabaddi")
    act(college_admin, match, "start")
    match = run_for(match, 25 * MIN)

    assert clock.face(match).text == "Time up"
    assert clock.moment(match)[1] == 0


def test_a_half_nobody_ended_fills_in_nothing(college_admin):
    match = first_half(college_admin, 75 * MIN - 1)
    assert clock.moment(match) == (15, 60)

    assert clock.moment(run_for(match, 1)) == (None, 0)


# ── What may be recorded ──────────────────────────────


def test_a_goal_keeps_its_added_minute_and_so_does_its_assist(college_admin):
    match = first_half(college_admin, 16 * MIN)
    p = entries(match.home_team)

    event = goal(college_admin, match, p[0], 15, added=2, assist=p[1].player)

    assert events.describe(event).startswith("15+2' · Goal")
    assert set(PlayerEvent.objects.values_list("minute", "added_minute")) == {(15, 2)}
    assert fresh(match).home_score == 1


@pytest.mark.parametrize(
    ("minute", "added", "why"),
    [
        (None, 2, "Give the minute"),
        (12, 2, "comes after minute 15 or 30"),
        (15, 61, "between 0 and 60"),
    ],
)
def test_added_time_that_makes_no_sense_is_refused(college_admin, minute, added, why):
    match = first_half(college_admin, 16 * MIN)
    p = entries(match.home_team)

    with pytest.raises(ValidationError, match=why):
        goal(college_admin, match, p[0], minute, added=added)
    assert fresh(match).home_score == 0


def test_kabaddi_has_no_added_time(college_admin):
    match = started(college_admin, "kabaddi")

    assert "no added time" in clock.check_added(match, 20, 1)


def test_the_database_refuses_added_minutes_without_a_minute(college_admin):
    match = first_half(college_admin, 16 * MIN)
    event = goal(college_admin, match, entries(match.home_team)[0], 15, added=1)

    with pytest.raises(IntegrityError), transaction.atomic():
        PlayerEvent.objects.filter(pk=event.pk).update(minute=None)


# ── Who was on the field ──────────────────────────────


def test_added_time_counts_between_the_halves(college_admin):
    match = first_half(college_admin, 18 * MIN)
    p = entries(match.home_team)

    sub(college_admin, match, p[0], p[9], 15, added=2)

    assert 10 not in shirts(match, match.home_team, 15)
    assert not subs.is_on_field(match, p[9].team, p[9].player, 15, 1)
    assert subs.is_on_field(match, p[9].team, p[9].player, 15, 2)
    assert 10 in shirts(match, match.home_team, 16)
    with pytest.raises(ValidationError, match=r"not on the field at 15\+1'"):
        goal(college_admin, match, p[9], 15, added=1)
    goal(college_admin, match, p[9], 15, added=3)


def test_a_substitution_cannot_slip_in_before_a_later_added_minute(college_admin):
    match = first_half(college_admin, 19 * MIN)
    p = entries(match.home_team)
    goal(college_admin, match, p[0], 15, added=4)

    with pytest.raises(ValidationError, match="later events"):
        sub(college_admin, match, p[0], p[9], 15, added=2)
    sub(college_admin, match, p[0], p[9], 15, added=4)


def test_a_red_card_in_added_time_counts_from_then(college_admin):
    match = first_half(college_admin, 19 * MIN)
    p = entries(match.home_team)
    goal(college_admin, match, p[0], 15, added=2, code="RED_CARD")

    goal(college_admin, match, p[0], 15, added=1)  # earlier, entered late
    with pytest.raises(ValidationError, match="sent off"):
        goal(college_admin, match, p[0], 15, added=3)


# ── The pages ─────────────────────────────────────────


def test_the_forms_fill_in_and_send_the_added_minute(client, college_admin):
    match = first_half(college_admin, 16 * MIN + 10)
    client.force_login(college_admin)
    html = client.get(reverse("console:match_score", args=[match.pk])).content.decode()

    filled = re.findall(r'name="added_minute"[^>]*value="(\d+)"', html)
    assert filled and set(filled) == {"2"}
    assert set(re.findall(r'name="minute"[^>]*value="(\d+)"', html)) == {"15"}

    p = entries(match.home_team)
    client.post(
        reverse("console:sub_record", args=[match.pk]),
        {
            "team": match.home_team_id,
            "off": p[0].pk,
            "on": p[9].pk,
            "minute": "15",
            "added_minute": "2",
            "seen": re.search(r'name="seen" value="([^"]*)"', html)[1],
        },
    )
    assert match.substitutions.get().when == "15+2'"


def test_visitors_see_added_time_in_playing_order(client, college_admin):
    match = first_half(college_admin, 20 * MIN)
    p = entries(match.home_team)
    goal(college_admin, match, p[2], 17)  # recorded first, played last
    goal(college_admin, match, p[1], 15, added=2)
    goal(college_admin, match, p[0], 15)

    timeline = pages.match_context(fresh(match))["timeline"]
    assert [line.split(" · ")[0] for line in timeline] == ["15'", "15+2'", "17'"]
    html = client.get(f"/matches/{match.pk}/").content.decode()
    assert "15+2&#x27;" in html or "15+2'" in html
    assert "15:00 +5:00" in html


def test_a_football_match_without_a_half_length_says_so_before_start(client, college_admin):
    from apps.competition.tests.test_results import new_match

    match = new_match(college_admin, "football")
    client.force_login(college_admin)
    url = reverse("console:match_score", args=[match.pk])
    assert "No half length is set" in client.get(url).content.decode()

    halves_of(15)

    assert "No half length is set" not in client.get(url).content.decode()
