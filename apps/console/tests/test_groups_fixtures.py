"""
P5-07: the Groups and Fixtures screens of an event (API_SPEC §5.4).
The rules themselves are tested in apps/competition/tests; these check the
screens wire them up: permission, PRG, errors next to the right field.
"""

import pytest

from apps.accounts.models import EventAssignment
from apps.competition import services as competition
from apps.competition.models import Group, GroupEntry, Match
from apps.meet import services as meet
from apps.meet.models import Team
from apps.meet.tests.factories import department, event

pytestmark = pytest.mark.django_db
Stage = Match.Stage


@pytest.fixture
def football():
    return event("football")  # groups, then knockouts


@pytest.fixture
def teams(college_admin, football):
    return [
        meet.create_team(actor=college_admin, event=football, department=department(code))
        for code in ("COMP", "MECH", "CIVIL")
    ]


@pytest.fixture
def group_a(college_admin, football, teams):
    group = competition.create_group(actor=college_admin, event=football, name="A")
    competition.set_group_entries(actor=college_admin, group=group, teams=teams[:2])
    return group


@pytest.fixture
def final(college_admin, football, teams):
    return competition.create_match(
        actor=college_admin,
        event=football,
        stage=Stage.FINAL,
        home_team=teams[0],
        away_team=teams[1],
    )


@pytest.fixture
def admin_client(client, college_admin):
    client.force_login(college_admin)
    return client


def messages_of(response) -> list[str]:
    return [str(m) for m in response.context["messages"]]


# ── Permissions ────────────────────────────────────────


def test_sport_admin_gets_403_in_another_event(client, sport_admin, college_admin, group_a, teams):
    # A group fixture: BR-11 (P5-09) keeps a final out until Group A is played out.
    fixture = competition.create_match(
        actor=college_admin,
        event=group_a.event,
        stage=Stage.GROUP,
        group=group_a,
        home_team=teams[0],
        away_team=teams[1],
    )
    EventAssignment.objects.create(user=sport_admin, event=event("cricket"))
    client.force_login(sport_admin)
    ev = group_a.event_id

    responses = [
        client.get(f"/console/events/{ev}/groups/"),
        client.post(f"/console/events/{ev}/groups/new/", {"name": "B"}),
        client.post(f"/console/groups/{group_a.pk}/teams/", {"teams": []}),
        client.post(f"/console/groups/{group_a.pk}/delete/"),
        client.get(f"/console/events/{ev}/fixtures/"),
        client.post(f"/console/events/{ev}/matches/new/", {"stage": Stage.SF}),
        client.get(f"/console/matches/{fixture.pk}/edit/"),
        client.post(f"/console/matches/{fixture.pk}/delete/"),
    ]

    assert [r.status_code for r in responses] == [403] * 8
    assert Group.objects.count() == 1
    assert Match.objects.count() == 1


@pytest.mark.parametrize(
    "url",
    [
        "/console/events/1/groups/new/",
        "/console/groups/1/teams/",
        "/console/groups/1/delete/",
        "/console/events/1/matches/new/",
        "/console/matches/1/delete/",
    ],
)
def test_writes_are_post_only(admin_client, url):
    assert admin_client.get(url).status_code == 405


# ── Groups ─────────────────────────────────────────────


def test_add_group_then_pick_its_entries(admin_client, football, teams):
    response = admin_client.post(f"/console/events/{football.pk}/groups/new/", {"name": "b"})
    group = Group.objects.get(event=football)
    assert response.status_code == 302
    assert group.name == "B"

    response = admin_client.post(
        f"/console/groups/{group.pk}/teams/", {"teams": [teams[0].pk, teams[2].pk]}, follow=True
    )

    assert messages_of(response)[-1] == "Saved Group B: 2 entries."
    assert {e.team.label for e in group.entries.all()} == {"COMP", "CIVIL"}
    assert '<li class="dept">MECH</li>' in response.content.decode()  # not in a group


def test_duplicate_group_name_is_shown_on_the_form(admin_client, football, group_a):
    response = admin_client.post(f"/console/events/{football.pk}/groups/new/", {"name": "A"})

    assert response.status_code == 200
    assert response.context["add_form"].errors
    assert Group.objects.count() == 1


def test_groups_tab_only_for_group_events(admin_client):
    chess = event("chess")  # knockout only

    page = admin_client.get(f"/console/events/{chess.pk}/").content.decode()

    assert f"/console/events/{chess.pk}/fixtures/" in page
    assert f"/console/events/{chess.pk}/groups/" not in page


def test_entries_of_another_group_are_not_offered(admin_client, college_admin, football, group_a):
    group_b = competition.create_group(actor=college_admin, event=football, name="B")

    response = admin_client.get(f"/console/events/{football.pk}/groups/")

    card_b = next(c for c in response.context["cards"] if c["group"] == group_b)
    assert [t.label for t in card_b["form"].fields["teams"].queryset] == ["CIVIL"]


def test_group_with_fixtures_cannot_be_deleted(admin_client, college_admin, football, group_a):
    competition.create_match(
        actor=college_admin,
        event=football,
        stage=Stage.GROUP,
        group=group_a,
        home_team=group_a.entries.first().team,
        away_team=group_a.entries.last().team,
    )

    response = admin_client.post(f"/console/groups/{group_a.pk}/delete/", follow=True)

    assert messages_of(response) == ["Group A has fixtures. Delete its fixtures first."]
    assert GroupEntry.objects.filter(group=group_a).count() == 2


# ── Fixtures ───────────────────────────────────────────


def test_add_a_group_fixture(admin_client, football, group_a, teams):
    response = admin_client.post(
        f"/console/events/{football.pk}/matches/new/",
        {
            "stage": Stage.GROUP,
            "group": group_a.pk,
            "home_team": teams[0].pk,
            "away_team": teams[1].pk,
            "scheduled_at": "2027-01-15T16:30",
            "venue": "Main ground",
        },
        follow=True,
    )

    match = Match.objects.get()
    assert messages_of(response) == ["Added COMP v MECH."]
    assert (match.group, match.venue) == (group_a, "Main ground")
    assert match.scheduled_at.isoformat() == "2027-01-15T11:00:00+00:00"  # 16:30 Indian time
    assert "Fri 15 Jan, 16:30" in response.content.decode()


def test_service_error_lands_on_its_field(admin_client, football, group_a, teams):
    response = admin_client.post(
        f"/console/events/{football.pk}/matches/new/",
        {
            "stage": Stage.GROUP,
            "group": group_a.pk,
            "home_team": teams[0].pk,
            "away_team": teams[2].pk,  # CIVIL is in no group
        },
    )

    assert response.status_code == 200
    assert response.context["form"].errors == {"group": ["CIVIL not in Group A."]}
    assert not Match.objects.exists()


def test_stage_choices_follow_the_format(admin_client):
    chess = event("chess")

    form = admin_client.get(f"/console/events/{chess.pk}/fixtures/").context["form"]

    assert Stage.GROUP not in dict(form.fields["stage"].choices)
    assert "group" not in form.fields


def test_reschedule_a_fixture(admin_client, final):
    response = admin_client.post(
        f"/console/matches/{final.pk}/edit/",
        {"scheduled_at": "", "venue": "Court 2"},
    )

    final.refresh_from_db()
    assert response.status_code == 302
    assert (final.scheduled_at, final.venue) == (None, "Court 2")


def test_live_fixture_cannot_be_deleted(admin_client, final):
    Match.objects.filter(pk=final.pk).update(status=Match.Status.LIVE)

    response = admin_client.post(f"/console/matches/{final.pk}/delete/", follow=True)

    assert "is live, so it can't be deleted" in messages_of(response)[0]
    assert Match.objects.exists()


# ── Removing an entry (open issue #2) ──────────────────


def test_entry_with_fixtures_cannot_be_removed(admin_client, final, teams):
    response = admin_client.post(f"/console/teams/{teams[0].pk}/delete/", follow=True)

    assert messages_of(response) == [
        "COMP has fixtures in Football (Men). Delete its fixtures first."
    ]
    assert Team.objects.filter(pk=teams[0].pk).exists()


def test_entry_only_in_a_group_can_be_removed(admin_client, group_a, teams):
    admin_client.post(f"/console/teams/{teams[0].pk}/delete/")

    assert not Team.objects.filter(pk=teams[0].pk).exists()
    assert [e.team.label for e in group_a.entries.all()] == ["MECH"]
