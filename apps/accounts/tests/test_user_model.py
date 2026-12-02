"""Tests for the custom User model and its manager (ADR 0004)."""

import pytest
from django.contrib.auth import authenticate
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from apps.accounts.models import Role, User

pytestmark = pytest.mark.django_db  # every test here may use the (temporary) test database


# ── create_user ────────────────────────────────────────


def test_create_user_defaults_to_sport_admin_without_staff_access():
    user = User.objects.create_user("ravi@terna.ac.in", "s3cure-pass!", full_name="Ravi Patil")

    assert user.role == Role.SPORT_ADMIN
    assert not user.is_college_admin
    assert not user.is_staff
    assert not user.is_superuser
    assert user.is_active


def test_create_user_stores_a_hash_not_the_password():
    user = User.objects.create_user("ravi@terna.ac.in", "s3cure-pass!", full_name="Ravi Patil")

    assert user.password != "s3cure-pass!"
    assert user.check_password("s3cure-pass!")


def test_create_user_lowercases_the_email():
    user = User.objects.create_user("Ravi.Patil@Terna.AC.IN", "s3cure-pass!", full_name="Ravi")

    assert user.email == "ravi.patil@terna.ac.in"


def test_create_user_requires_an_email():
    with pytest.raises(ValueError, match="email"):
        User.objects.create_user("", "s3cure-pass!", full_name="No Email")


def test_create_user_rejects_an_invalid_email():
    with pytest.raises(ValidationError):
        User.objects.create_user("not-an-email", "s3cure-pass!", full_name="Bad Email")


# ── create_superuser ───────────────────────────────────


def test_create_superuser_is_a_college_admin_with_full_access():
    admin = User.objects.create_superuser("head@terna.ac.in", "s3cure-pass!", full_name="Head")

    assert admin.role == Role.COLLEGE_ADMIN
    assert admin.is_college_admin
    assert admin.is_staff
    assert admin.is_superuser


def test_create_superuser_cannot_be_a_sport_admin():
    with pytest.raises(ValueError, match="College Admin"):
        User.objects.create_superuser(
            "head@terna.ac.in", "s3cure-pass!", full_name="Head", role=Role.SPORT_ADMIN
        )


# ── uniqueness and database constraints ────────────────


def test_email_is_unique_ignoring_case_via_manager():
    User.objects.create_user("ravi@terna.ac.in", "s3cure-pass!", full_name="Ravi")

    with pytest.raises(ValidationError):
        User.objects.create_user("RAVI@terna.ac.in", "s3cure-pass!", full_name="Ravi Again")


def test_database_rejects_case_insensitive_duplicate_even_if_code_skips_validation():
    User.objects.create_user("ravi@terna.ac.in", "s3cure-pass!", full_name="Ravi")

    # Bypass the manager (no lower-casing, no full_clean) to prove the DB constraint itself works.
    with pytest.raises(IntegrityError):
        User(email="RAVI@terna.ac.in", full_name="Ravi Again").save()


def test_database_rejects_an_unknown_role():
    with pytest.raises(IntegrityError):
        User(email="x@terna.ac.in", full_name="X", role="SUPER_HERO").save()


# ── login ──────────────────────────────────────────────


def test_login_matches_email_case_insensitively():
    User.objects.create_user("ravi@terna.ac.in", "s3cure-pass!", full_name="Ravi")

    assert authenticate(username="Ravi@Terna.ac.in", password="s3cure-pass!") is not None


def test_login_fails_with_wrong_password():
    User.objects.create_user("ravi@terna.ac.in", "s3cure-pass!", full_name="Ravi")

    assert authenticate(username="ravi@terna.ac.in", password="wrong") is None


def test_inactive_user_cannot_log_in():
    user = User.objects.create_user("ravi@terna.ac.in", "s3cure-pass!", full_name="Ravi")
    user.is_active = False
    user.save()

    assert authenticate(username="ravi@terna.ac.in", password="s3cure-pass!") is None
