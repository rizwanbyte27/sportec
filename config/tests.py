"""Tests for project-level views."""

from unittest import mock

import pytest
from django.db import OperationalError


@pytest.mark.django_db
def test_health_reports_ok_when_database_answers(client):
    response = client.get("/health/")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}
    assert "no-cache" in response["Cache-Control"]


@pytest.mark.django_db
def test_health_returns_503_without_leaking_details_when_database_fails(client):
    with mock.patch("config.views.connection.cursor", side_effect=OperationalError("boom")):
        response = client.get("/health/")

    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "unavailable"}
    assert b"boom" not in response.content


def test_health_rejects_post(client):
    assert client.post("/health/").status_code == 405
