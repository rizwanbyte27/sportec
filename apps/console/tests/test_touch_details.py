"""
P5-35 (FR-52): touch details from a video of micro-interactions. Hold to confirm on
the hard-to-undo console actions, swipe a player to confirm or edit, the setup
stepper, live password rules and a cross-fading theme switch. The scripts themselves
run in a browser; these tests check each page carries what they need.
"""

import re
from pathlib import Path

import pytest
from django.conf import settings
from django.urls import reverse

from apps.competition import results
from apps.competition.tests.helpers import pick_squads
from apps.competition.tests.test_squads import fixture, save
from apps.meet.tests.factories import PlayerFactory

pytestmark = pytest.mark.django_db

BASE = Path(settings.BASE_DIR)


def html(client, url):
    return client.get(url).content.decode()


# ── Hold to confirm ──────────────────────────────────────


def test_no_console_page_uses_a_tap_through_confirm_popup_any_more():
    for template in (BASE / "apps" / "console" / "templates").rglob("*.html"):
        assert "return confirm(" not in template.read_text(encoding="utf-8"), template.name


def test_finish_match_needs_a_hold_and_loads_the_script(client, college_admin):
    client.force_login(college_admin)
    match = results.start_match(
        actor=college_admin, match=pick_squads(college_admin, fixture(college_admin))
    )

    page = html(client, reverse("console:match_score", args=[match.pk]))

    assert re.search(r'action="/console/matches/\d+/finish/"[^>]*data-hold-confirm="Finish ', page)
    assert "js/hold-confirm.js" in page


def test_deleting_a_player_needs_a_hold(client, college_admin):
    client.force_login(college_admin)
    player = PlayerFactory(full_name="Asha Patil")

    page = html(client, reverse("console:player_edit", args=[player.pk]))

    assert 'data-hold-confirm="Delete Asha Patil? This can\'t be undone."' in page


def test_public_pages_do_not_load_the_hold_script(client):
    assert "hold-confirm.js" not in html(client, "/")


# ── Swipe a player ───────────────────────────────────────


def test_a_college_admin_can_swipe_an_unconfirmed_player_to_its_confirm_form(client, college_admin):
    client.force_login(college_admin)
    waiting = PlayerFactory(eligibility_confirmed=False, eligibility_confirmed_at=None)
    done = PlayerFactory()

    page = html(client, reverse("console:players"))

    assert "js/swipe-rows.js" in page and "swipe a player right" in page
    assert f'data-swipe-confirm="confirm-{waiting.pk}"' in page
    assert f'id="confirm-{waiting.pk}"' in page  # the form the swipe sends
    assert f'data-swipe-edit="/console/players/{done.pk}/edit/"' in page
    assert f'data-swipe-confirm="confirm-{done.pk}"' not in page  # nothing left to confirm


def test_the_cells_not_the_row_take_touch_action():
    # touch-action is ignored on table rows: on a real phone the swipe was cancelled.
    css = (BASE / "static" / "css" / "sportec.css").read_text(encoding="utf-8")

    assert re.search(r"tr\[data-swipe-edit\]>\*\{[^}]*touch-action:pan-y", css)
    assert not re.search(r"tr\[data-swipe-edit\]\{[^}]*touch-action", css)


def test_a_sport_admin_gets_no_swipes(client, sport_admin):
    client.force_login(sport_admin)
    PlayerFactory(eligibility_confirmed=False, eligibility_confirmed_at=None)

    page = html(client, reverse("console:players"))

    assert "swipe-rows.js" not in page and "data-swipe" not in page


# ── The setup stepper ────────────────────────────────────


def test_the_setup_stepper_ticks_a_done_step(client, college_admin):
    client.force_login(college_admin)
    match = fixture(college_admin)
    save(college_admin, match, match.home_team)
    save(college_admin, match, match.away_team)

    page = html(client, reverse("console:match_score", args=[match.pk]))
    nav = page[
        page.index('aria-label="Match setup"') : page.index(
            "</nav>", page.index('aria-label="Match setup"')
        )
    ]

    assert "Step 2 of 2: Start" in nav
    assert "size-8" in nav and "&#10003;" in nav  # a tick in the done step's circle
    assert "after:bg-success" in nav  # and its line to the next step filled in


# ── Live password rules ──────────────────────────────────


def test_the_change_password_page_lists_its_rules_live(client, sport_admin):
    client.force_login(sport_admin)

    page = html(client, "/accounts/password/change/")

    assert 'id="pw-rules"' in page and "js/password-rules.js" in page
    for rule in ("At least 8 characters", "Not only numbers", "Both new passwords match"):
        assert rule in page


# ── Styles and the theme switch ──────────────────────────


def test_the_styles_for_all_of_it_are_built():
    css = (BASE / "static" / "css" / "sportec.css").read_text(encoding="utf-8")

    for rule in (
        ".hold-fill{",
        "tr.swipe-right>:first-child:before{",
        "#pw-rules.is-live li.is-met",
        "active-view-transition-type(theme)",
    ):
        assert rule in css, rule


def test_the_theme_switch_cross_fades_unless_motion_is_reduced():
    script = (BASE / "static" / "js" / "theme.js").read_text(encoding="utf-8")

    assert 'types: ["theme"]' in script and "prefers-reduced-motion: reduce" in script


# ── Toasts instead of the green banner ───────────────────


def test_good_news_is_a_toast_with_a_burst(client, college_admin):
    client.force_login(college_admin)
    player = PlayerFactory(full_name="Asha Patil")

    page = client.post(
        reverse("console:player_edit", args=[player.pk]),
        {
            "full_name": "Asha Patel",
            "roll_number": player.roll_number,
            "department": player.department_id,
            "gender": player.gender,
            "year": player.year,
        },
        follow=True,
    ).content.decode()

    toast = page[page.index('class="toast-stack"') :]
    assert "Saved Asha Patel" in toast and "data-toast" in toast
    assert toast.count('<i style="--a:') == 8  # the sparks of the burst
    assert "Saved Asha Patel" not in page.split('class="toast-stack"')[0]  # not in the page too
    assert "js/toast.js" in page


def test_errors_render_in_the_page_alert_box(rf, college_admin):
    from django.contrib.messages import constants
    from django.contrib.messages.storage.fallback import FallbackStorage
    from django.template.loader import render_to_string

    request = rf.get("/console/")
    request.user = college_admin
    request.session = {}
    store = FallbackStorage(request)
    request._messages = store
    store.add(constants.ERROR, "Something went wrong.")
    store.add(constants.SUCCESS, "Saved it.")

    html = render_to_string("console/_layout.html", {"messages": store}, request=request)

    in_page, toasts = html.split('class="toast-stack"')
    assert "Something went wrong." in in_page and "Something went wrong." not in toasts
    assert "Saved it." in toasts and "Saved it." not in in_page


def test_toasts_fade_without_javascript_and_respect_reduce_motion():
    css = (BASE / "static" / "css" / "sportec.css").read_text(encoding="utf-8")

    assert "toast-out" in css and "5s forwards" in css
    assert ".toast-mark i{display:none}" in css  # no burst under reduce motion


# ── The circular theme switch ──────────────────────────


def test_the_theme_switch_spreads_in_a_circle_from_its_button():
    script = (BASE / "static" / "js" / "theme.js").read_text(encoding="utf-8")
    css = (BASE / "static" / "css" / "sportec.css").read_text(encoding="utf-8")

    assert "circle(0px at" in script and 'pseudoElement: "::view-transition-new(root)"' in script
    assert "html.theme-switching header{view-transition-name:none!important}" in css
