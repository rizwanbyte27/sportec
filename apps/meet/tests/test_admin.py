"""The Django admin for seeded meet data (College Admin only)."""

import pytest

from apps.accounts.models import User
from apps.meet.models import Gender
from apps.meet.tests.factories import event

pytestmark = pytest.mark.django_db


@pytest.fixture
def head(db):
    """A Django admin user: superusers are College Admins (DB constraint)."""
    return User.objects.create_superuser("head@terna.ac.in", "s3cure-pass!", full_name="Head")


def test_an_events_identity_cannot_be_edited(client, head):
    # P5-13b review: a discipline like "Mixed Doubles" isn't a URL slug, so the public
    # event link would fail to build and every page linking the event would be a 500.
    doubles = event("carrom", Gender.MEN, "Doubles")
    client.force_login(head)
    url = f"/django-admin/meet/event/{doubles.pk}/change/"

    form = client.get(url).context["adminform"].form

    assert not {"sport", "gender", "discipline", "entry_kind"} & set(form.fields)
    assert "is_active" in form.fields  # the settings an admin does change stay editable

    # An empty field is posted as "", as a browser does (P5-19 added nullable settings).
    data = {
        name: "" if form.initial.get(name) is None else form.initial[name] for name in form.fields
    }
    client.post(url, {**data, "discipline": "Mixed Doubles", "is_active": "on"})
    doubles.refresh_from_db()
    assert doubles.discipline == "Doubles"
    assert doubles.get_absolute_url() == "/events/carrom/men/doubles/"
