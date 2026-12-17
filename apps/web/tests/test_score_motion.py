"""
P5-17 (FR-49): a changed live score shows. The motion itself runs in the browser
(static/js/score-motion.js, checked there); these tests hold the contract it relies on:
every live number is named in the HTML that replaces itself, public pages load the
script, and the admin console never does.
"""

import pytest
from django.conf import settings
from django.urls import reverse

from apps.competition.tests.test_cricket import opened, started
from apps.web.tests.test_live import goal, live_match

pytestmark = pytest.mark.django_db


def card_of(html, match):
    start = html.index(f'data-match="{match.pk}"')
    return html[html.rindex("<article", 0, start) : html.index("</article>", start)]


def test_a_live_card_names_its_numbers(client, college_admin):
    match = live_match(college_admin)
    goal(college_admin, match)

    card = card_of(client.get(reverse("web:live")).content.decode(), match)

    assert 'data-sport="football"' in card and 'data-scoring="EVENTS"' in card
    assert '<span data-score="home">1</span>' in card
    assert '<span data-score="away">0</span>' in card


def test_the_refreshed_live_section_names_its_numbers_too(client, college_admin):
    """The poll's reply is what gets compared with the page, so it must carry the same names."""
    match = live_match(college_admin)
    goal(college_admin, match)

    html = client.get(reverse("web:live_fragment")).content.decode()

    assert f'data-match="{match.pk}"' in html and '<span data-score="home">1</span>' in html


def test_cricket_wickets_are_named_apart_from_runs(client, college_admin):
    match = started(college_admin)
    opened(college_admin, match)

    card = card_of(client.get(reverse("web:live")).content.decode(), match)

    assert '<span data-score="home-wickets">0</span>' in card
    assert 'data-sport="cricket"' in card


def test_the_match_page_score_is_named(client, college_admin):
    match = live_match(college_admin)
    goal(college_admin, match)

    html = client.get(reverse("web:match", args=[match.pk])).content.decode()

    assert f'aria-label="Score" data-match="{match.pk}"' in html
    assert '<span data-score="home">1</span>' in html


def test_public_pages_load_the_motion_script_and_the_console_does_not(client, college_admin):
    assert "js/score-motion.js" in client.get("/").content.decode()

    client.force_login(college_admin)
    assert "score-motion.js" not in client.get("/console/").content.decode()


def test_the_motion_styles_are_built_with_a_reduce_motion_fallback():
    css = (settings.BASE_DIR / "static" / "css" / "sportec.css").read_text(encoding="utf-8")

    assert ".sm-new{" in css and ".sm-blob{" in css and ".sm-tag{" in css
    # Reduce motion: the pill and label still show, without the morph and slide.
    assert "@media (prefers-reduced-motion:reduce){.sm-new,.sm-old{animation:none}" in css
