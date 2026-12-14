"""P7-03: headers every response carries (config/middleware.py)."""

import pytest

from apps.accounts.models import Role, User


@pytest.fixture
def signed_in(client, db):
    client.force_login(
        User.objects.create_user("c@terna.ac.in", "x", full_name="C", role=Role.COLLEGE_ADMIN)
    )
    return client


@pytest.mark.parametrize("path", ["/console/", "/console/players/", "/accounts/password/change/"])
def test_private_pages_are_never_stored(signed_in, path):
    response = signed_in.get(path)

    assert response.status_code == 200
    assert "private" in response["Cache-Control"] and "no-store" in response["Cache-Control"]


@pytest.mark.django_db
def test_public_pages_keep_their_shared_cache(client):
    assert client.get("/")["Cache-Control"] == "public, s-maxage=30"
    assert client.get("/live/")["Cache-Control"] == "public, s-maxage=5"


@pytest.mark.django_db
@pytest.mark.parametrize("path", ["/", "/accounts/login/", "/console/", "/django-admin/", "/nope/"])
def test_every_response_has_the_content_security_policy(client, path):
    policy = client.get(path)["Content-Security-Policy"]

    for rule in ("base-uri 'none'", "object-src 'none'", "form-action 'self'"):
        assert rule in policy
    assert "frame-ancestors 'none'" in policy
