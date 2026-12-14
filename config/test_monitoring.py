"""
P9-02: error tracking (Sentry) and the uptime check.

Sentry must be off without a DSN, and when on it must send the error and its stack
trace but no personal data: the site holds student names and roll numbers.
"""

import json
from pathlib import Path

import pytest
import sentry_sdk
from django.core.handlers.wsgi import WSGIHandler
from django.core.signals import got_request_exception, request_finished, request_started
from django.db import close_old_connections
from django.test import Client, RequestFactory
from sentry_sdk.transport import Transport

from apps.accounts.models import Role, User
from config import monitoring

FAKE_DSN = "https://public@o0.ingest.sentry.io/0"


class Captured(Transport):
    """Keeps events in memory instead of sending them."""

    events: list = []

    def capture_envelope(self, envelope):
        for item in envelope.items:
            if item.type == "event":
                Captured.events.append(json.loads(item.payload.get_bytes()))


@pytest.fixture
def sentry_on():
    Captured.events = []
    options = monitoring.sentry_options({"SENTRY_DSN": FAKE_DSN, "VERCEL_ENV": "preview"})
    sentry_sdk.init(**options, transport=Captured)
    got_request_exception.connect(
        monitoring._flush, dispatch_uid="sportec-sentry-flush", weak=False
    )
    yield Captured.events
    sentry_sdk.get_global_scope().set_client(None)  # off again (a no-op client) for other tests
    got_request_exception.disconnect(dispatch_uid="sportec-sentry-flush")


@pytest.fixture
def college_admin(db):
    return User.objects.create_user(
        "college@terna.ac.in", "s3cure-pass!", full_name="College Admin", role=Role.COLLEGE_ADMIN
    )


# ── Off unless configured ───────────────────────────────


def test_sentry_is_off_without_a_dsn():
    assert monitoring.sentry_options({}) is None
    assert monitoring.sentry_options({"SENTRY_DSN": "  "}) is None
    assert monitoring.init_sentry({}) is False
    assert not sentry_sdk.get_client().is_active()  # nothing in tests or local runs


def test_the_environment_and_commit_label_each_error():
    options = monitoring.sentry_options(
        {"SENTRY_DSN": FAKE_DSN, "VERCEL_ENV": "production", "VERCEL_GIT_COMMIT_SHA": "abc123"}
    )

    assert options["environment"] == "production" and options["release"] == "abc123"
    assert options["traces_sample_rate"] is None  # errors only


def test_every_personal_data_category_is_switched_off():
    dc = monitoring.sentry_options({"SENTRY_DSN": FAKE_DSN})["data_collection"]

    assert dc["user_info"] is False and dc["stack_frame_variables"] is False
    assert dc["database_query_data"] is False and dc["http_bodies"] == []
    assert dc["cookies"] == {"mode": "off"} and dc["url_query_params"] == {"mode": "off"}


# ── A real error, end to end ────────────────────────────


def through_wsgi(client, method, path, data=None, **headers):
    """
    Send a request the way Vercel does: through Django's WSGI entry point, which is
    where Sentry attaches the page's details (the test client skips it). The session
    cookie comes from a signed-in test client.
    """
    factory = RequestFactory()
    request = getattr(factory, method)(path, data or {}, **headers)
    environ = dict(request.environ)
    environ["HTTP_COOKIE"] = "; ".join(f"{k}={v.value}" for k, v in client.cookies.items())
    status = []
    # As Django's test client does: keep the test's database connection open.
    request_started.disconnect(close_old_connections)
    request_finished.disconnect(close_old_connections)
    try:
        body = b"".join(WSGIHandler()(environ, lambda s, h, *a: status.append(s)))
    finally:
        request_started.connect(close_old_connections)
        request_finished.connect(close_old_connections)
    return status[0], body


@pytest.mark.django_db
def test_the_test_error_reaches_sentry_without_personal_data(sentry_on, college_admin):
    client = Client()
    client.force_login(college_admin)
    client.get("/console/")  # a page with forms sets the CSRF cookie, to prove it isn't sent

    status, _ = through_wsgi(
        client,
        "get",
        "/console/system/test-error/?roll=ROLL99X",
        HTTP_USER_AGENT="Phone/1.0",
        HTTP_X_VERCEL_FORWARDED_FOR="203.0.113.9",
        REMOTE_ADDR="198.51.100.4",
    )

    assert status.startswith("500")
    [event] = sentry_on
    text = json.dumps(event)
    # What helps: the error, the page and where it came from.
    assert event["exception"]["values"][-1]["type"] == "MonitoringTestError"
    assert event["environment"] == "preview"
    assert event["request"]["url"].endswith("/console/system/test-error/")
    assert event["transaction"] == "/console/system/test-error/"
    # What must not travel: the user, email, IP, cookies, query string, local variables.
    assert not event.get("user")
    assert college_admin.email not in text
    assert "203.0.113.9" not in text and "198.51.100.4" not in text
    assert "ROLL99X" not in text
    assert client.cookies["sessionid"].value not in text
    assert client.cookies["csrftoken"].value not in text
    frames = [f for v in event["exception"]["values"] for f in v["stacktrace"]["frames"]]
    assert frames and all("vars" not in f for f in frames)
    # Only the browser's name keeps its value; any other header is at most "[Filtered]".
    headers = event["request"]["headers"]
    assert headers.pop("User-Agent") == "Phone/1.0"
    assert set(headers.values()) <= {"[Filtered]"}


@pytest.mark.django_db
def test_a_form_submission_body_is_never_sent(sentry_on, college_admin):
    client = Client()
    client.force_login(college_admin)

    client.get("/console/")  # CSRF cookie, sent back as the header a browser form would

    # An error while a form is posted: its fields must not travel with the error.
    status, _ = through_wsgi(
        client,
        "post",
        "/console/system/test-error/",
        {"full_name": "Secret Student", "roll_number": "ROLL99X"},
        HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
    )

    assert status.startswith("500")  # the view ran (CSRF passed) and failed

    [event] = sentry_on
    assert "Secret Student" not in json.dumps(event) and "ROLL99X" not in json.dumps(event)


# ── The test-error page and the uptime check ────────────


@pytest.mark.django_db
def test_only_a_college_admin_can_open_the_test_error(client):
    sport_admin = User.objects.create_user(
        "sport@terna.ac.in", "s3cure-pass!", full_name="Sport Admin"
    )
    assert client.get("/console/system/test-error/").status_code == 302  # signed out → login
    client.force_login(sport_admin)
    assert client.get("/console/system/test-error/").status_code == 403


@pytest.mark.django_db
def test_the_uptime_check_answers_without_the_database(client, django_assert_num_queries):
    with django_assert_num_queries(0):
        response = client.get("/health/live/")

    assert response.status_code == 200 and response.json() == {"status": "ok"}
    assert "no-cache" in response["Cache-Control"]  # never served stale from Vercel's edge
    assert client.post("/health/live/").status_code == 405


def test_the_settings_start_sentry_from_the_environment():
    """Production gets its DSN from Vercel's environment, read when settings load."""
    base = (Path(__file__).resolve().parent / "settings/base.py").read_text("utf-8")
    assert "init_sentry(os.environ)" in base


def test_errors_are_sent_before_vercel_freezes_the_function(monkeypatch):
    """init_sentry hooks a flush onto every request error (serverless; see _flush)."""
    monkeypatch.setattr(sentry_sdk, "init", lambda **options: None)  # no real client
    try:
        assert monitoring.init_sentry({"SENTRY_DSN": FAKE_DSN}) is True
        uids = [entry[0][0] for entry in got_request_exception.receivers]
        assert "sportec-sentry-flush" in uids
    finally:
        got_request_exception.disconnect(dispatch_uid="sportec-sentry-flush")


def test_a_database_error_is_sent_without_the_values_that_caused_it(sentry_on):
    """P7-03: PostgreSQL names the clashing value, e.g. a student's roll number."""
    try:
        raise ValueError(
            'duplicate key value violates unique constraint "meet_player_roll_unique"\n'
            "DETAIL:  Key (roll_number)=(ROLL99X) already exists."
        )
    except ValueError as exc:
        sentry_sdk.capture_exception(exc)

    [event] = sentry_on
    assert "ROLL99X" not in json.dumps(event["exception"]["values"][-1]["value"])
    assert "meet_player_roll_unique" in event["exception"]["values"][-1]["value"]
