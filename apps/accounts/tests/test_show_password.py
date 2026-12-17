"""The "Show password" button on the login and password pages (a phone keyboard can swap
a typed symbol for a look-alike, which a row of dots hides)."""

import pytest
from django.conf import settings

pytestmark = pytest.mark.django_db

SCRIPT = "js/show-password.js"


def test_the_login_page_loads_the_show_password_button(client):
    assert SCRIPT in client.get("/accounts/login/").content.decode()


def test_the_change_password_page_loads_it_too(client, sport_admin):
    client.force_login(sport_admin)

    assert SCRIPT in client.get("/accounts/password/change/").content.decode()


def test_public_pages_do_not_load_it(client):
    assert SCRIPT not in client.get("/").content.decode()


def test_the_script_hides_the_password_again_before_the_form_is_sent():
    script = (settings.BASE_DIR / "static" / "js" / "show-password.js").read_text(encoding="utf-8")

    assert 'addEventListener("submit"' in script and "show(false)" in script
    assert 'setAttribute("autocorrect", "off")' in script  # no correcting while shown as text


def test_its_styles_are_built():
    css = (settings.BASE_DIR / "static" / "css" / "sportec.css").read_text(encoding="utf-8")

    assert ".pw-toggle{" in css and ".pw-box{" in css
