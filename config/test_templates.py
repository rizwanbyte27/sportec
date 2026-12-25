"""Tests for the base layout, theme toggle and error pages (Sprint 2 frontend foundation)."""

import pytest
from django.core.exceptions import PermissionDenied
from django.template.loader import render_to_string
from django.test import RequestFactory
from django.views import defaults


@pytest.mark.django_db
def test_home_uses_base_layout(client):
    response = client.get("/")

    assert response.status_code == 200
    html = response.content.decode()
    assert 'href="#main"' in html  # skip link for keyboard users
    assert 'id="main"' in html
    assert "data-theme-toggle" in html
    assert "css/sportec.css" in html
    assert 'lang="en-IN"' in html


@pytest.mark.django_db
def test_theme_is_applied_before_first_paint(client):
    html = client.get("/").content.decode()

    # The theme script must come before the stylesheet, or dark-mode users see a white flash.
    assert html.index("sportec-theme") < html.index("css/sportec.css")


@pytest.mark.django_db
def test_unknown_url_renders_custom_404(client):
    response = client.get("/this-page-does-not-exist/")

    assert response.status_code == 404
    assert "We couldn't find that page" in response.content.decode()


def test_403_page_explains_the_permission_model():
    request = RequestFactory().get("/console/")
    response = defaults.permission_denied(request, PermissionDenied())

    assert response.status_code == 403
    assert "only manage the events assigned to them" in response.content.decode()


def test_500_page_renders_without_any_context():
    # Django renders 500 with no context, so the template must not depend on it.
    html = render_to_string("500.html")

    assert "Something went wrong" in html
    assert "Back to the home page" in html


@pytest.mark.django_db
def test_public_footer_credits_the_developer(client):
    # PRD v1.10: "Built by Rizwan Khan" with LinkedIn, on public pages. The GitHub
    # link was removed on 2026-12-09 at the developer's request (public and login pages).
    for url in ("/", "/accounts/login/"):
        html = client.get(url).content.decode()

        assert "Built by <strong" in html and "Rizwan Khan</strong>" in html
        assert 'href="https://www.linkedin.com/in/rizwan-khan-00570824a/"' in html
        assert "github.com" not in html
        assert "mailto:" not in html  # no email on the public site (spam)


@pytest.mark.django_db
def test_console_has_no_public_footer(client):
    from apps.accounts.models import Role, User

    admin = User.objects.create_user(
        "college@terna.ac.in", "s3cure-pass!", full_name="College Admin", role=Role.COLLEGE_ADMIN
    )
    client.force_login(admin)

    html = client.get("/console/").content.decode()

    assert "Built by" not in html


@pytest.mark.django_db
def test_main_menu_scrolls_without_drawing_a_scrollbar(client):
    """A narrow menu row scrolls sideways; desktop browsers drew its scrollbar over the links."""
    from django.conf import settings

    html = client.get("/").content.decode()
    menu = html[html.index('aria-label="Main"') :]
    menu = menu[menu.index("<ul") : menu.index(">", menu.index("<ul"))]
    assert "scroll-row" in menu

    css = (settings.BASE_DIR / "static" / "css" / "sportec.css").read_text(encoding="utf-8")
    assert ".scroll-row{scrollbar-width:none" in css
    assert ".scroll-row::-webkit-scrollbar{display:none}" in css


@pytest.mark.django_db
@pytest.mark.parametrize(
    "path", ["/", "/live/", "/today/", "/fixtures/", "/championship/", "/awards/"]
)
def test_only_the_current_menu_link_carries_the_sliding_pill(client, path):
    """The pill's transition name must be on one element only, or the browser skips the slide."""
    html = client.get(path).content.decode()
    start = html.index('aria-label="Main"')
    menu = html[start : html.index("</ul>", start)]

    assert menu.count('class="nav-pill"') == 1
    current = menu[menu.index('aria-current="page"') :]
    assert current.index('class="nav-pill"') < current.index("</a>")  # inside the current link


@pytest.mark.django_db
@pytest.mark.parametrize(
    "path", ["/", "/live/", "/today/", "/fixtures/", "/championship/", "/awards/"]
)
def test_no_template_comment_leaks_onto_the_page(client, path):
    """Django's {# #} comments are one line only; one split over two lines showed its text."""
    html = client.get(path).content.decode()

    assert "{#" not in html and "#}" not in html


@pytest.mark.django_db
def test_public_pages_load_the_menu_pill_script(client):
    """Tap or drag moves the pill (static/js/menu-pill.js); without it the menu is plain links."""
    html = client.get("/").content.decode()

    assert "js/menu-pill.js" in html and "<ul data-menu " in html


@pytest.mark.django_db
def test_console_pages_do_not_load_the_menu_pill_script(client):
    from apps.accounts.models import Role, User

    admin = User.objects.create_user(
        "college@terna.ac.in", "s3cure-pass!", full_name="College Admin", role=Role.COLLEGE_ADMIN
    )
    client.force_login(admin)
    html = client.get("/console/").content.decode()

    assert "menu-pill.js" not in html


def test_the_moving_pill_has_its_style():
    """The script makes the moving pill, so its rule can't come from a template class."""
    from django.conf import settings

    css = (settings.BASE_DIR / "static" / "css" / "sportec.css").read_text(encoding="utf-8")
    assert ".nav-glider{pointer-events:none" in css
    assert "[data-menu].is-moving .site-link[data-active]{color:var(--c-on-sec)}" in css
    for pill in (".nav-pill", ".nav-glider"):  # no orange outline on the header menu
        assert f"{pill}:where(.dark,.dark *){{--tw-inset-ring-color" not in css, pill
    assert ".site-link:active{scale:.97}" in css  # a tap shows before the pill moves


OPT_IN = "@view-transition { navigation: auto; }"
NO_MOTION = "@media (prefers-reduced-motion: reduce) { @view-transition { navigation: none; } }"


@pytest.mark.django_db
def test_public_pages_slide_unless_reduced_motion(client):
    html = client.get("/").content.decode()
    head = html[: html.index("</head>")]

    assert OPT_IN in head and NO_MOTION in head
    assert 'event.viewTransition.types.add(back ? "backwards" : "forwards")' in head
    assert "[view-transition-name:site-header]" in html  # the header stands still


@pytest.mark.django_db
def test_console_pages_slide_to_public_pages_but_not_to_each_other(client):
    """Public <-> console slides; console -> console (a score saved, a page reloaded) doesn't."""
    from apps.accounts.models import Role, User

    admin = User.objects.create_user(
        "college@terna.ac.in", "s3cure-pass!", full_name="College Admin", role=Role.COLLEGE_ADMIN
    )
    client.force_login(admin)
    html = client.get("/console/").content.decode()

    head = html[: html.index("</head>")]
    assert OPT_IN in head
    assert (
        'fromPath.indexOf("/console/") === 0 && location.pathname.indexOf("/console/") === 0'
        in head
    )
    assert "event.viewTransition.skipTransition()" in head
    # A skipped slide rejects these promises; caught, so the browser logs no error.
    assert "event.viewTransition.ready.catch(" in head
    assert "event.viewTransition.finished.catch(" in head


def test_the_page_slide_is_in_the_stylesheet():
    from django.conf import settings

    css = (settings.BASE_DIR / "static" / "css" / "sportec.css").read_text(encoding="utf-8")
    assert ":active-view-transition-type(forwards)::view-transition-new(root)" in css
    assert ":active-view-transition-type(backwards)::view-transition-new(root)" in css


@pytest.mark.django_db
def test_every_page_carries_a_share_card(client):
    """WhatsApp, Instagram and search show this card for a shared link."""
    html = client.get("/", secure=True).content.decode()
    head = html[: html.index("</head>")]

    assert (
        '<meta property="og:image" content="https://testserver/static/img/share-card.jpg">' in head
    )
    assert '<meta property="og:url" content="https://testserver/">' in head
    assert '<meta name="twitter:card" content="summary_large_image">' in head
    assert 'property="og:image:alt"' in head


def test_the_share_image_is_1200_by_630():
    """The size every share preview expects; a JPEG's size is in its frame header."""
    from django.conf import settings

    data = (settings.BASE_DIR / "static" / "img" / "share-card.jpg").read_bytes()
    i = 2
    while data[i] == 0xFF and data[i + 1] not in (0xC0, 0xC2):
        i += 2 + int.from_bytes(data[i + 2 : i + 4], "big")
    height = int.from_bytes(data[i + 5 : i + 7], "big")
    width = int.from_bytes(data[i + 7 : i + 9], "big")
    assert (width, height) == (1200, 630)
