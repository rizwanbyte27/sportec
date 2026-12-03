"""Fixtures shared by every app's tests: the two kinds of admin."""

import pytest

from apps.accounts.models import Role, User


@pytest.fixture
def college_admin(db) -> User:
    return User.objects.create_user(
        "college@terna.ac.in", "s3cure-pass!", full_name="College Admin", role=Role.COLLEGE_ADMIN
    )


@pytest.fixture
def sport_admin(db) -> User:
    """A Sport Admin with no events yet; tests assign the ones they need."""
    return User.objects.create_user("sport@terna.ac.in", "s3cure-pass!", full_name="Sport Admin")
