"""
UX fixes from a review against ten usability tips (2026-12-16): match setup shows
which step it is on, a picked tap tile shows a check mark (not colour alone), the
roster search has a visible label, and a bowler at the limit says why.
"""

import pytest
from django.conf import settings
from django.urls import reverse

from apps.competition.models import Match
from apps.competition.tests.helpers import pick_squads
from apps.competition.tests.test_cricket import scheduled
from apps.competition.tests.test_squads import fixture, save

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin_client(client, college_admin):
    client.force_login(college_admin)
    return client


def setup_of(client, match):
    html = client.get(reverse("console:match_score", args=[match.pk])).content.decode()
    if 'aria-label="Match setup"' not in html:
        return None
    start = html.index('aria-label="Match setup"')
    return html[start : html.index("</nav>", start)]


# ── Tip 5: progress in a multi-step flow ──────────────


def test_a_scheduled_team_match_says_which_setup_step_it_is_on(admin_client, college_admin):
    match = fixture(college_admin)

    nav = setup_of(admin_client, match)
    assert "Step 1 of 2: Squads" in nav and 'aria-current="step"' in nav

    save(college_admin, match, match.home_team)
    assert "Step 1 of 2: Squads" in setup_of(admin_client, match)  # both squads are needed

    save(college_admin, match, match.away_team)
    nav = setup_of(admin_client, match)
    assert "Step 2 of 2: Start" in nav and "(done)" in nav


def test_cricket_setup_has_the_toss_as_its_own_step(admin_client, college_admin):
    match = scheduled(college_admin)
    assert "Step 1 of 3: Squads" in setup_of(admin_client, match)

    pick_squads(college_admin, match)  # squads, and the toss: home wins and bats
    assert "Step 3 of 3: Start" in setup_of(admin_client, match)

    Match.objects.filter(pk=match.pk).update(toss_winner=None, toss_choice="")
    assert "Step 2 of 3: Toss" in setup_of(admin_client, match)


def test_no_setup_steps_once_the_match_has_started(admin_client, college_admin):
    from apps.competition import results

    match = pick_squads(college_admin, fixture(college_admin))
    results.start_match(actor=college_admin, match=match)

    assert setup_of(admin_client, match) is None


# ── Tip 6: a selected state is not colour alone ───────


def test_a_picked_tap_tile_gets_a_check_mark():
    css = (settings.BASE_DIR / "static" / "css" / "sportec.css").read_text(encoding="utf-8")
    assert 'label:has(>input[type=radio].sr-only:checked):before{content:"✓" / ""' in css


# ── Tip 2: labels above inputs ────────────────────────


def test_the_roster_search_has_a_visible_label(admin_client, college_admin):
    match = fixture(college_admin)

    html = admin_client.get(reverse("console:roster", args=[match.home_team.pk])).content.decode()

    label = html[
        html.index('<label for="roster-q"') : html.index("</label>", html.index('for="roster-q"'))
    ]
    assert "sr-only" not in label and "Search players by name or roll number" in label
    field = html[html.index('id="roster-q"') : html.index(">", html.index('id="roster-q"'))]
    assert "placeholder" not in field  # the label says it; nothing vanishes on typing
