"""
P7-02: the Django admin can't change results behind the console's rules.

Matches: view, and delete one at a time (never while live, never in bulk); no add or
edit. Groups: view only. Found 2026-12-03, when a bulk delete removed live matches.
"""

import re

import pytest
from django.contrib.admin.models import DELETION, LogEntry
from django.contrib.staticfiles import finders
from django.db.models import RestrictedError
from django.urls import reverse

from apps.accounts.models import User
from apps.competition import results
from apps.competition.models import (
    Group,
    GroupEntry,
    Innings,
    Match,
    Over,
    PlayerEvent,
    Stage,
    Status,
)
from apps.competition.tests.test_cricket import ball, opened, started
from apps.competition.tests.test_results import new_match
from apps.web.tests.test_live import goal

pytestmark = pytest.mark.django_db


@pytest.fixture
def boss(client):
    """A College Admin with Django-admin access (production's owner account)."""
    user = User.objects.create_superuser("head@terna.ac.in", "s3cure-pass!", full_name="Head")
    client.force_login(user)
    return user


def admin_url(name, *args):
    return reverse(f"admin:competition_{name}", args=args)


def finished(admin):
    match = results.start_match(actor=admin, match=new_match(admin, "football"))
    goal(admin, match)
    return results.finish_match(actor=admin, match=match)


# ── Matches: view ───────────────────────────────────────


def test_the_match_list_and_page_open_read_only(client, boss):
    match = finished(boss)

    listing = client.get(admin_url("match_changelist"))
    page = client.get(admin_url("match_change", match.pk))

    assert listing.status_code == page.status_code == 200
    html = page.content.decode()
    assert 'name="_save"' not in html and 'name="_continue"' not in html
    assert 'name="home_score"' not in html  # shown, not editable


def test_each_match_links_to_its_console_page(client, boss):
    match = finished(boss)
    console = reverse("console:match_score", args=[match.pk])

    assert console in client.get(admin_url("match_change", match.pk)).content.decode()
    assert console in client.get(admin_url("match_changelist")).content.decode()


def test_the_match_list_starts_with_what_an_admin_needs(client, boss):
    finished(boss)

    html = client.get(admin_url("match_changelist")).content.decode()

    row = html[html.index("<tbody>", html.index('id="result_list"')) :]
    row = row[: row.index("</tr>")]
    columns = re.findall(r'class="field-(\w+)', row)
    assert columns[:4] == ["__str__", "status", "console_link", "score"]
    assert "home_score" not in columns and "away_score" not in columns
    assert '<td class="field-score">1–0</td>' in row


def test_the_match_list_keeps_the_match_in_view_on_a_phone(client, boss):
    finished(boss)

    html = client.get(admin_url("match_changelist")).content.decode()

    assert "css/admin-matches.css" in html
    with open(finders.find("css/admin-matches.css"), encoding="utf-8") as file:
        css = file.read()
    assert "position: sticky" in css
    assert "var(--body-bg)" in css and "#fff" not in css  # the admin's colours, light and dark


# ── Matches: no add, no edit ────────────────────────────


def test_a_match_cannot_be_added_in_the_admin(client, boss):
    assert client.get(admin_url("match_add")).status_code == 403
    assert client.post(admin_url("match_add"), {}).status_code == 403


def test_a_hand_made_save_is_refused(client, boss):
    match = finished(boss)

    response = client.post(admin_url("match_change", match.pk), {"home_score": 9, "away_score": 0})

    assert response.status_code == 403
    match.refresh_from_db()
    assert (match.home_score, match.away_score) == (1, 0)


# ── Matches: delete one, never live, never in bulk ──────


def test_a_finished_match_can_be_deleted_from_its_page(client, boss):
    match = finished(boss)

    confirm = client.get(admin_url("match_delete", match.pk))
    done = client.post(admin_url("match_delete", match.pk), {"post": "yes"})

    assert confirm.status_code == 200 and "Goal" in confirm.content.decode()  # lists what goes
    assert done.status_code == 302
    assert not Match.objects.filter(pk=match.pk).exists()
    assert not PlayerEvent.objects.filter(match_id=match.pk).exists()


def scored_cricket(admin):
    """A finished cricket match with balls in an over (how it finished doesn't matter here)."""
    match = started(admin)
    opened(admin, match)
    ball(admin, match, "BAT", 4)
    ball(admin, match, "BAT", 1)
    Match.objects.filter(pk=match.pk).update(status=Status.COMPLETED)
    return match


def test_a_scored_cricket_match_can_be_deleted_with_its_overs(client, boss):
    """P7-05: its balls point at its overs, which used to block deleting the match."""
    match = scored_cricket(boss)

    confirm = client.get(admin_url("match_delete", match.pk))
    client.post(admin_url("match_delete", match.pk), {"post": "yes"})

    assert "would require deleting the following protected" not in confirm.content.decode()
    assert not Match.objects.filter(pk=match.pk).exists()
    assert not Innings.objects.exists() and not Over.objects.exists()
    assert not PlayerEvent.objects.exists()


def test_an_over_with_balls_cannot_be_deleted_alone(boss):
    scored_cricket(boss)

    with pytest.raises(RestrictedError):
        Over.objects.get().delete()
    assert PlayerEvent.objects.filter(over__isnull=False).count() == 2


def test_a_deletion_is_recorded_with_who_did_it(client, boss):
    match = finished(boss)
    label = str(match)

    client.post(admin_url("match_delete", match.pk), {"post": "yes"})

    entry = LogEntry.objects.get(action_flag=DELETION)
    assert entry.user == boss and entry.object_repr == label


def test_a_live_match_cannot_be_deleted(client, boss):
    match = results.start_match(actor=boss, match=new_match(boss, "football"))

    page = client.get(admin_url("match_change", match.pk)).content.decode()
    refused = client.post(admin_url("match_delete", match.pk), {"post": "yes"}, follow=True)

    assert admin_url("match_delete", match.pk) not in page  # no Delete link
    assert Match.objects.filter(pk=match.pk).exists()
    assert "is live" in refused.content.decode() and "Undo start" in refused.content.decode()


def test_a_scheduled_match_can_still_be_deleted(client, boss):
    match = new_match(boss, "football")

    client.post(admin_url("match_delete", match.pk), {"post": "yes"})

    assert not Match.objects.filter(pk=match.pk).exists()


def test_there_is_no_bulk_delete(client, boss):
    one, two = finished(boss), new_match(boss, "volleyball")

    listing = client.get(admin_url("match_changelist")).content.decode()
    forced = client.post(
        admin_url("match_changelist"),
        {"action": "delete_selected", "_selected_action": [one.pk, two.pk], "post": "yes"},
    )

    assert "delete_selected" not in listing
    assert forced.status_code in (200, 302)
    assert Match.objects.filter(pk__in=[one.pk, two.pk]).count() == 2


# ── Groups: view only ───────────────────────────────────


def test_groups_are_view_only(client, boss):
    match = new_match(boss, "football", Stage.GROUP)
    group = match.group
    entries = GroupEntry.objects.filter(group=group).count()

    page = client.get(admin_url("group_change", group.pk))
    saved = client.post(admin_url("group_change", group.pk), {"name": "Z"})
    deleted = client.post(admin_url("group_delete", group.pk), {"post": "yes"})

    assert page.status_code == 200 and 'name="_save"' not in page.content.decode()
    assert saved.status_code == deleted.status_code == 403
    assert client.get(admin_url("group_add")).status_code == 403
    group.refresh_from_db()
    assert group.name == "A" and GroupEntry.objects.filter(group=group).count() == entries
    assert Group.objects.filter(pk=group.pk).exists()
