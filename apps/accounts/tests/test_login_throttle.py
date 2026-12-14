"""
P7-01 (open issue #3): the login rate limit.

5 wrong passwords for one email, or 20 failures from one IP, within 15 minutes, and
the next attempt is refused with 429 before the password is even checked. Counts
live in the database, so they hold across Vercel's serverless instances.
"""

from datetime import timedelta
from pathlib import Path

import pytest
from django.contrib.auth.backends import ModelBackend
from django.test import Client, override_settings
from django.utils import timezone

from apps.accounts import throttle
from apps.accounts.models import LoginFailure, User

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def fast_hashing(settings):
    """These tests make ~150 login attempts; the real (deliberately slow) hasher isn't
    what they test."""
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


LOGIN = "/accounts/login/"
PASSWORD = "s3cure-pass!"
LOCKED = "Too many sign-in attempts"


def attempt(client, email, password="wrong-password", **extra):
    return client.post(LOGIN, {"username": email, "password": password}, **extra)


def fail(client, email, times, **extra):
    for _ in range(times):
        response = attempt(client, email, **extra)
        assert response.status_code == 200 and LOCKED not in response.content.decode()


# ── Per email ─────────────────────────────────────────


def test_the_sixth_wrong_password_for_one_email_is_refused(client, college_admin):
    fail(client, college_admin.email, throttle.EMAIL_LIMIT)

    response = attempt(client, college_admin.email)

    assert response.status_code == 429
    assert LOCKED in response.content.decode()


def test_while_locked_even_the_right_password_is_refused(client, college_admin):
    fail(client, college_admin.email, throttle.EMAIL_LIMIT)

    response = attempt(client, college_admin.email, PASSWORD)

    assert response.status_code == 429
    assert "_auth_user_id" not in client.session


def test_the_email_is_matched_ignoring_case_and_spaces(client, college_admin):
    fail(client, college_admin.email.upper(), throttle.EMAIL_LIMIT)

    assert attempt(client, f"  {college_admin.email}  ").status_code == 429


def test_the_lock_lifts_after_the_window(client, college_admin):
    fail(client, college_admin.email, throttle.EMAIL_LIMIT)
    LoginFailure.objects.update(created_at=timezone.now() - throttle.WINDOW - timedelta(seconds=1))

    response = attempt(client, college_admin.email, PASSWORD)

    assert response.status_code == 302 and "_auth_user_id" in client.session


def test_a_successful_login_clears_that_emails_failures(client, college_admin, sport_admin):
    fail(client, college_admin.email, throttle.EMAIL_LIMIT - 1)
    fail(client, sport_admin.email, 1)

    assert attempt(client, college_admin.email, PASSWORD).status_code == 302

    assert not LoginFailure.objects.filter(email=college_admin.email).exists()
    assert LoginFailure.objects.filter(email=sport_admin.email).count() == 1  # others kept


def test_another_email_is_not_locked_by_one_emails_failures(client, college_admin, sport_admin):
    fail(client, college_admin.email, throttle.EMAIL_LIMIT)

    assert attempt(client, sport_admin.email, PASSWORD).status_code == 302


# ── Per IP ─────────────────────────────────────────────


def test_twenty_failures_from_one_ip_lock_that_ip(client):
    for n in range(throttle.IP_LIMIT):  # a different email each time: no email lock
        assert attempt(client, f"guess{n}@terna.ac.in").status_code == 200

    assert attempt(client, "someone-new@terna.ac.in").status_code == 429


def test_another_ip_is_not_locked(client, college_admin):
    for n in range(throttle.IP_LIMIT):
        attempt(client, f"guess{n}@terna.ac.in", REMOTE_ADDR="203.0.113.7")

    assert (
        attempt(client, college_admin.email, PASSWORD, REMOTE_ADDR="198.51.100.9").status_code
        == 302
    )


def test_a_forwarded_ip_header_is_ignored_unless_configured(client):
    for n in range(throttle.IP_LIMIT):
        attempt(client, f"guess{n}@terna.ac.in", HTTP_X_VERCEL_FORWARDED_FOR=f"10.0.0.{n}")

    # Each request claimed a new IP, but locally only REMOTE_ADDR counts: locked.
    assert (
        attempt(client, "x@terna.ac.in", HTTP_X_VERCEL_FORWARDED_FOR="10.9.9.9").status_code == 429
    )


@override_settings(LOGIN_CLIENT_IP_HEADER="HTTP_X_VERCEL_FORWARDED_FOR")
def test_in_production_vercels_header_names_the_client(client, college_admin):
    for n in range(throttle.IP_LIMIT):
        attempt(client, f"guess{n}@terna.ac.in", HTTP_X_VERCEL_FORWARDED_FOR="203.0.113.7")

    assert (
        attempt(client, "x@terna.ac.in", HTTP_X_VERCEL_FORWARDED_FOR="203.0.113.7").status_code
        == 429
    )
    other = attempt(
        client, college_admin.email, PASSWORD, HTTP_X_VERCEL_FORWARDED_FOR="198.51.100.9"
    )
    assert other.status_code == 302


# ── What counts, and what is said ──────────────────────


def test_unknown_email_and_wrong_password_read_the_same(client, college_admin):
    unknown = attempt(client, "nobody@terna.ac.in").content.decode()
    wrong = attempt(client, college_admin.email).content.decode()

    assert _errors(unknown) == _errors(wrong)


def test_a_locked_unknown_email_reads_like_a_locked_real_one(client, college_admin):
    fail(client, college_admin.email, throttle.EMAIL_LIMIT)
    fail(client, "nobody@terna.ac.in", throttle.EMAIL_LIMIT)

    real = attempt(client, college_admin.email)
    unknown = attempt(client, "nobody@terna.ac.in")

    assert real.status_code == unknown.status_code == 429
    assert _errors(real.content.decode()) == _errors(unknown.content.decode())


def test_an_empty_form_is_not_counted(client):
    for _ in range(throttle.EMAIL_LIMIT + 1):
        client.post(LOGIN, {"username": "", "password": ""})

    assert not LoginFailure.objects.exists()


def test_failures_older_than_a_day_are_deleted(client):
    old = LoginFailure.objects.create(email="old@terna.ac.in", ip="203.0.113.1")
    LoginFailure.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=2))

    attempt(client, "new@terna.ac.in")

    assert list(LoginFailure.objects.values_list("email", flat=True)) == ["new@terna.ac.in"]


def test_the_django_admin_login_sends_you_to_the_rate_limited_one(client):
    response = client.get("/django-admin/login/?next=/django-admin/meet/event/")

    assert response.status_code == 302
    assert response["Location"] == "/accounts/login/?next=/django-admin/meet/event/"

    posted = client.post("/django-admin/login/", {"username": "x", "password": "y"})
    assert posted.status_code == 302 and posted["Location"].startswith("/accounts/login/")


def _errors(html: str) -> str:
    """The form's error box, which is all that differs between refusals."""
    start = html.index('role="alert"')
    return html[start : html.index("</div>", start)]


def test_production_reads_vercels_client_ip_header():
    """Without it, every visitor would share Vercel's internal address and one IP lock
    would lock everyone out."""
    prod = (Path(__file__).resolve().parents[3] / "config/settings/prod.py").read_text("utf-8")
    assert 'LOGIN_CLIENT_IP_HEADER = "HTTP_X_VERCEL_FORWARDED_FOR"' in prod


# ── The security review's findings (P7-03) ─────────────


@pytest.mark.parametrize(
    "spelling",
    [
        "\uff43ollege@terna.ac.in",  # a full-width c
        "college\uff20terna.ac.in",  # a full-width @
        "\u00a0college@terna.ac.in",  # a no-break space in front
        "COLLEGE@TERNA.AC.\uff29N",
    ],
)
def test_a_look_alike_spelling_shares_the_emails_count(client, college_admin, spelling):
    fail(client, college_admin.email, throttle.EMAIL_LIMIT)

    assert attempt(client, spelling, PASSWORD).status_code == 429


def test_guesses_arriving_together_cannot_pass_the_limit(client, college_admin, monkeypatch):
    """Each password check is slow. Here the next guess arrives while the one before is
    still being checked, which is what sending them all at once does."""
    checked = []

    def slow_check(self, request, username=None, password=None, **kwargs):
        checked.append(username)
        if len(checked) < 30:
            attempt(Client(), college_admin.email)
        return None

    monkeypatch.setattr(ModelBackend, "authenticate", slow_check)

    attempt(client, college_admin.email)

    assert len(checked) == throttle.EMAIL_LIMIT


def test_trying_while_locked_does_not_extend_the_lock(client, college_admin):
    fail(client, college_admin.email, throttle.EMAIL_LIMIT)

    for _ in range(3):
        assert attempt(client, college_admin.email).status_code == 429

    assert LoginFailure.objects.count() == throttle.EMAIL_LIMIT


@pytest.mark.parametrize("email", ["a\x00b@terna.ac.in", "a" * 300 + "@terna.ac.in"])
def test_an_impossible_email_is_a_refused_login_not_an_error(client, email):
    assert attempt(client, email).status_code == 200
    assert LoginFailure.objects.get().email == ""  # still counted for the address


def test_a_college_admin_can_unlock_an_email(client, college_admin, sport_admin):
    User.objects.filter(pk=college_admin.pk).update(is_staff=True, is_superuser=True)
    admin = Client()
    admin.force_login(User.objects.get(pk=college_admin.pk))
    fail(client, sport_admin.email, throttle.EMAIL_LIMIT)
    listed = "/django-admin/accounts/loginfailure/"
    assert sport_admin.email in admin.get(listed, {"q": sport_admin.email}).content.decode()

    admin.post(
        listed,
        {
            "action": "delete_selected",
            "_selected_action": list(LoginFailure.objects.values_list("pk", flat=True)),
            "post": "yes",
        },
    )

    assert attempt(client, sport_admin.email, PASSWORD).status_code == 302
    assert admin.get(f"{listed}add/").status_code == 403


def test_a_sport_admin_at_the_django_admin_is_refused_not_sent_in_circles(client, sport_admin):
    client.force_login(sport_admin)

    response = client.get("/django-admin/", follow=True)

    assert response.status_code == 403
    assert "College Admins with staff access" in response.content.decode()


def test_users_cannot_be_deleted_so_history_keeps_its_author(client, college_admin, sport_admin):
    User.objects.filter(pk=college_admin.pk).update(is_staff=True, is_superuser=True)
    client.force_login(User.objects.get(pk=college_admin.pk))
    users = "/django-admin/accounts/user/"

    client.post(
        users, {"action": "delete_selected", "_selected_action": sport_admin.pk, "post": "yes"}
    )

    assert client.post(f"{users}{sport_admin.pk}/delete/", {"post": "yes"}).status_code == 403
    assert User.objects.filter(pk=sport_admin.pk).exists()
