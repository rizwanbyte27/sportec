"""P5-26: the next-bowler picker shows each bowler's overs and greys out those at the limit."""

import pytest

from apps.competition.tests.test_bowler_limit import end, started
from apps.competition.tests.test_cricket import ball, opened
from apps.console.tests.test_cricket_screens import page, panel_of, url

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin_client(client, college_admin):
    client.force_login(college_admin)
    return client


def tile(html, entry):
    """The next-bowler tile of one roster entry."""
    start = html.index(f'name="next_bowler" value="{entry.pk}"')
    return html[html.rindex("<label", 0, start) : html.index("</label>", start)]


def test_the_picker_shows_overs_and_greys_out_the_bowler_at_the_limit(admin_client, college_admin):
    match = started(college_admin, limit=1)
    _, bowl = opened(college_admin, match)  # bowl[0] has started over 1

    html = panel_of(page(admin_client, match).content.decode(), "ck-end")

    assert "disabled" in tile(html, bowl[0]) and "· 1/1" in tile(html, bowl[0])
    assert "· limit reached" in tile(html, bowl[0])
    assert '<span class="sr-only">, limit reached' not in tile(html, bowl[0])  # tip 9: visible
    assert "disabled" not in tile(html, bowl[1]) and "· 0/1" in tile(html, bowl[1])


def test_without_a_limit_nobody_is_greyed_out(admin_client, college_admin):
    match = started(college_admin, limit=None)
    _, bowl = opened(college_admin, match)

    html = panel_of(page(admin_client, match).content.decode(), "ck-end")

    assert "disabled" not in html
    assert "· 1 ov" in tile(html, bowl[0]) and " ov" not in tile(html, bowl[1])


def test_a_refused_bowler_reopens_the_panel_with_the_reason(admin_client, college_admin):
    """An old page (or two scorers) can still send a bowler at the limit: the server says no."""
    match = started(college_admin, limit=1)
    _, bowl = opened(college_admin, match)
    end(college_admin, match, bowl[1])
    ball(college_admin, match, "BAT", 2)

    response = admin_client.post(
        url(match, "cricket_end_over"), {"next_bowler": bowl[0].pk, "over": 2}, follow=True
    )

    assert "has bowled their 1 over: pick another bowler." in panel_of(
        response.content.decode(), "ck-end"
    )
