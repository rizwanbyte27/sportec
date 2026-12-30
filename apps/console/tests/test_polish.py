"""
Polish from a review against seventeen design tips (2026-12-16): clock buttons never
break onto two lines, and roll numbers use a slashed zero so 0 and O can't be mixed up.
The share card is tested with the base layout (config/test_templates.py).
"""

import re

import pytest

from apps.competition.models import Match
from apps.competition.tests.test_clock import started
from apps.competition.tests.test_squads import fixture
from apps.console.tests.test_clock_screens import clock_card, page, url

pytestmark = pytest.mark.django_db
P = Match.ClockPeriod


@pytest.fixture
def admin_client(client, college_admin):
    client.force_login(college_admin)
    return client


def grid(card):
    return card[
        card.index('<div class="mt-3 grid') : card.index(">", card.index('<div class="mt-3 grid'))
    ]


def test_short_clock_labels_sit_side_by_side_on_one_line(admin_client, college_admin):
    match = started(college_admin)
    admin_client.post(url(match, "clock_act"), {"action": "start", "expected": ""})

    card = clock_card(page(admin_client, match))  # Pause | End half

    assert "grid-cols-2" in grid(card)
    assert card.count("whitespace-nowrap") == 2


@pytest.mark.parametrize(
    ("period", "label"),
    [
        (P.BREAK, "Start second half"),
        (P.ET_BREAK, "Start 2nd half of extra time"),
        (P.ET_END, "Back to 2nd half of extra time"),
    ],
)
def test_long_clock_labels_get_a_full_width_button_each(admin_client, college_admin, period, label):
    """Side by side, "Start second half" broke onto three lines on a 320 px phone."""
    match = started(college_admin)
    Match.objects.filter(pk=match.pk).update(clock_period=period)

    card = clock_card(page(admin_client, match))

    assert label in card
    assert "grid-cols-1" in grid(card) and "col-span-2" not in card


def test_roll_numbers_use_a_slashed_zero(admin_client, college_admin):
    from django.urls import reverse

    match = fixture(college_admin)
    roster = admin_client.get(reverse("console:roster", args=[match.home_team.pk])).content
    players = admin_client.get(reverse("console:players")).content

    roll = match.home_team.roster.first().player.roll_number
    # Its own column from 640 px, and under the name on a phone: both with the slashed zero.
    shown = re.findall(rf'<(td|span) class="num slashed-zero [^"]*">{roll}</', roster.decode())
    assert sorted(shown) == ["span", "td"]
    assert f'<span class="num slashed-zero">{roll}</span>' in players.decode()
