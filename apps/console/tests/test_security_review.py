"""Regression tests for the security review's console findings (P7-03)."""

import pytest

from apps.accounts.models import User
from apps.competition import results
from apps.competition import services as competition
from apps.competition.models import Match, PlayerEvent, Substitution
from apps.competition.tests.helpers import pick_squads
from apps.meet import services as meet
from apps.meet.models import Department, Player
from apps.meet.tests.factories import PlayerFactory, department, event

pytestmark = pytest.mark.django_db


def live_match(admin, sport):
    this = event(sport)
    home, away = (
        meet.create_team(actor=admin, event=this, department=department(code))
        for code in ("COMP", "MECH")
    )
    match = competition.create_match(
        actor=admin, event=this, stage="FINAL", home_team=home, away_team=away
    )
    pick_squads(admin, match)
    return results.start_match(actor=admin, match=Match.objects.get(pk=match.pk))


# ── Odd numbers and characters are refused, never a 500 ──

ODD = ["\u00b2", "9" * 5000, "99999999999999999999", "-1", "x"]


@pytest.mark.parametrize("odd", ODD, ids=["superscript", "5000 digits", "20 digits", "-1", "x"])
def test_odd_numbers_never_cause_an_error(client, college_admin, odd):
    football, cricket = (live_match(college_admin, s) for s in ("football", "cricket"))
    goal = football.event.sport.stat_types.get(code="GOAL").pk
    team = football.home_team_id
    player = football.home_team.roster.first().player_id
    f, c = f"/console/matches/{football.pk}/", f"/console/matches/{cricket.pk}/"
    record = {"team": team, "stat_type": goal, "player": player}
    sub = {"team": team, "off": "1", "on": "2", "minute": "5"}
    client.force_login(college_admin)

    for url, data in [
        (f"{f}events/", record | {"stat_type": odd}),
        (f"{f}events/", record | {"player": odd}),
        (f"{f}events/", record | {"value": odd}),
        (f"{f}events/", record | {"assist": odd}),
        (f"{f}events/", record | {"over_number": odd, "value": "0"}),
        (f"{f}substitutions/", sub | {"off": odd}),
        (f"{f}substitutions/", sub | {"minute": odd}),
        (f"{f}squad/", {"team": team, f"pick-{odd}": "start"}),
        (f"{f}sets/end/", {"set": odd}),
        (f"{c}cricket/innings/", {"striker": odd}),
        (f"{c}cricket/ball/", {"code": "BAT", "value": odd}),
        (f"{c}cricket/end-over/", {"over": odd, "next_bowler": odd}),
        (f"/console/events/{football.event_id}/decider/", {"group": odd}),
        ("/console/player-events/999999/undo/", {"match": odd}),
        ("/console/substitutions/999999/delete/", {"match": odd}),
    ]:
        # 400: Django itself refuses a field name thousands of characters long.
        assert client.post(url, data).status_code in (302, 400, 404), (url, data)

    # Only the goal was valid: an assist that can't be read means "no assist", as before.
    assert [e.stat_type.code for e in PlayerEvent.objects.all()] == ["GOAL"]
    assert not Substitution.objects.exists()


def test_a_nul_character_in_the_roster_search_is_ignored(client, college_admin):
    team = meet.create_team(
        actor=college_admin, event=event("chess"), department=department("COMP")
    )
    PlayerFactory(full_name="Asha Rao")
    client.force_login(college_admin)

    response = client.get(f"/console/teams/{team.pk}/roster/", {"q": "Asha\x00"})

    assert response.status_code == 200 and "Asha Rao" in response.content.decode()


def test_an_impossible_corrected_score_is_refused(client, college_admin):
    match = live_match(college_admin, "chess")
    results.adjust_score(actor=college_admin, match=match, side="home", field="score", delta=1)
    results.finish_match(actor=college_admin, match=match)
    client.force_login(college_admin)

    response = client.post(
        f"/console/matches/{match.pk}/result/", {"home_score": 99999, "away_score": 0}
    )

    assert response.status_code == 200
    assert "less than or equal to 999" in response.content.decode()
    match.refresh_from_db()
    assert match.home_score == 1


# ── The same thing added twice at the same moment ────────


def test_a_clash_the_checks_missed_is_a_message_not_an_error(client, college_admin, monkeypatch):
    """Two admins at once: both pass the checks, then the database refuses the second.
    Switching the checks off puts this request where the second admin's would be."""
    PlayerFactory(roll_number="21CE9999")
    client.force_login(college_admin)
    for model in (Player, Department):
        monkeypatch.setattr(model, "full_clean", lambda self, *a, **k: None)
        monkeypatch.setattr(model, "validate_unique", lambda self, *a, **k: None)
        monkeypatch.setattr(model, "validate_constraints", lambda self, *a, **k: None)

    player = client.post(
        "/console/players/new/",
        {
            "full_name": "Asha Rao",
            "roll_number": "21CE9999",
            "department": department("COMP").pk,
            "gender": "F",
            "year": "TE",
        },
    )
    dept = client.post("/console/departments/", {"name": "Another", "short_code": "COMP"})

    assert player.status_code == dept.status_code == 200
    assert "was just added" in player.content.decode()
    assert "was just added" in dept.content.decode()


# ── The Django admin keeps the roster rules ──────────────


def test_the_django_admin_cannot_move_a_rostered_player(client, college_admin):
    User.objects.filter(pk=college_admin.pk).update(is_staff=True, is_superuser=True)
    client.force_login(User.objects.get(pk=college_admin.pk))
    team = meet.create_team(
        actor=college_admin, event=event("chess"), department=department("COMP")
    )
    player = PlayerFactory()
    entry = meet.add_player(actor=college_admin, team=team, player=player)
    url = f"/django-admin/meet/player/{player.pk}/change/"
    data = {
        "full_name": "New Name",
        "roll_number": player.roll_number,
        "department": department("MECH").pk,
        "gender": "F",
        "year": "BE",
    }

    refused = client.post(url, data)

    assert refused.status_code == 200  # the form again, with the reason on both fields
    assert refused.content.decode().count("is on a roster, so their") == 2
    player.refresh_from_db()
    assert player.department.short_code == "COMP" and player.gender == "M"
    same_place = data | {"department": player.department_id, "gender": "M"}
    assert client.post(url, same_place).status_code == 302  # the rest can change
    entry.delete()
    assert client.post(url, data).status_code == 302  # off the roster: free again


# ── A double tap on a manual score ───────────────────────


def test_a_double_tap_on_update_score_counts_once(client, college_admin):
    match = live_match(college_admin, "chess")
    client.force_login(college_admin)
    page = client.get(f"/console/matches/{match.pk}/score/").content.decode()
    assert '<input type="hidden" name="shown" value="0-0">' in page
    tap = {"field": "score", "change": "home:1", "shown": "0-0"}

    for _ in range(2):
        response = client.post(f"/console/matches/{match.pk}/adjust/", tap, follow=True)

    match.refresh_from_db()
    assert match.home_score == 1
    assert "already changed" in response.content.decode()
    client.post(f"/console/matches/{match.pk}/adjust/", tap | {"shown": "1-0"})
    match.refresh_from_db()
    assert match.home_score == 2


def test_a_double_tap_on_the_first_penalty_counts_once(client, college_admin):
    match = live_match(college_admin, "football")
    client.force_login(college_admin)
    page = client.get(f"/console/matches/{match.pk}/score/").content.decode()
    assert '<input type="hidden" name="shown" value="None-None">' in page

    for _ in range(2):
        client.post(
            f"/console/matches/{match.pk}/adjust/",
            {"field": "tiebreak", "change": "away:1", "shown": "None-None"},
        )

    match.refresh_from_db()
    assert (match.home_tiebreak, match.away_tiebreak) == (0, 1)
