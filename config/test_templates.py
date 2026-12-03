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
