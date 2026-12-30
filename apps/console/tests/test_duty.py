"""P5-28b: the Scoring duty page and assigning (FR-47, FR-48, BR-54)."""

import re
from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.accounts import services
from apps.accounts.models import EventAssignment, Role, User
from apps.competition import events
from apps.competition import services as competition
from apps.competition.models import Match, PlayerEvent
from apps.competition.tests.helpers import pick_squads
from apps.console.tests.test_two_scorers import start
from apps.meet import services as meet
from apps.meet.models import Event
from apps.meet.tests.factories import department, event

pytestmark = pytest.mark.django_db
DUTY = "/console/duty/"


def admins_url(this):
    return f"/console/events/{this.pk}/admins/"


@pytest.fixture
def priya(db):
    return User.objects.create_user("priya@terna.ac.in", "x", full_name="Priya Rao")


@pytest.fixture
def rahul(db):
    return User.objects.create_user("rahul@terna.ac.in", "x", full_name="Rahul Shah")


def as_(user) -> Client:
    client = Client()
    client.force_login(user)
    return client


def card(user, this) -> str:
    """One event's card on the page, as `user` sees it."""
    html = as_(user).get(DUTY).content.decode()
    sections = re.findall(r'<section class="card.*?</section>', html, re.DOTALL)
    [found] = [s for s in sections if f'aria-label="{this}"' in s]
    return found


def scheduled(admin, sport, **kwargs) -> Match:
    this = event(sport)
    teams = [
        this.teams.filter(department=department(code)).first()
        or meet.create_team(actor=admin, event=this, department=department(code))
        for code in ("COMP", "MECH")
    ]
    return competition.create_match(
        actor=admin, event=this, home_team=teams[0], away_team=teams[1], **kwargs
    )


# ── Who may open it ─────────────────────────────────────


def test_only_signed_in_admins_see_the_page(client, college_admin, priya):
    assert client.get(DUTY)["Location"].startswith("/accounts/login/")
    assert as_(priya).get(DUTY).status_code == 200
    assert as_(college_admin).get(DUTY).status_code == 200


def test_the_names_are_on_no_public_page(client, college_admin, priya):
    match = start(college_admin, "football", priya)
    events.record_event(
        actor=priya,
        match=match,
        stat_type=match.event.sport.stat_types.get(code="GOAL"),
        team=match.home_team,
    )
    assert "Priya Rao" in card(college_admin, match.event)

    for url in (
        "/",
        "/live/",
        "/live/fragment/",
        "/fixtures/",
        f"/matches/{match.pk}/",
        f"/matches/{match.pk}/fragment/",
        match.event.get_absolute_url(),
        match.home_team.get_absolute_url(),
    ):
        assert "Priya" not in client.get(url).content.decode(), url


# ── What it shows ───────────────────────────────────────


def test_every_event_shows_who_is_on_duty(college_admin, priya, rahul):
    football, chess = event("football"), event("chess")
    for user in (priya, rahul):
        EventAssignment.objects.create(user=user, event=football)

    assert "Priya Rao" in card(rahul, football) and "Rahul Shah (you)" in card(rahul, football)
    assert "Nobody assigned" in card(rahul, chess)


def test_a_disabled_admin_is_not_on_duty(college_admin, priya):
    EventAssignment.objects.create(user=priya, event=event("football"))
    User.objects.filter(pk=priya.pk).update(is_active=False)

    assert "Nobody assigned" in card(college_admin, event("football"))


def test_your_own_events_come_first(priya):
    chess = event("chess")
    EventAssignment.objects.create(user=priya, event=chess)

    html = as_(priya).get(DUTY).content.decode()

    assert re.search(r'<section class="card[^"]*" aria-label="([^"]*)"', html)[1] == str(chess)


def test_a_live_match_shows_its_score_and_who_changed_it_last(college_admin, priya):
    match = start(college_admin, "football", priya)
    events.record_event(
        actor=priya,
        match=match,
        stat_type=match.event.sport.stat_types.get(code="GOAL"),
        team=match.home_team,
    )

    found = card(college_admin, match.event)

    assert "COMP" in found and "1–0" in found
    assert "Last: Priya Rao, just now" in found
    assert "More than one person" not in found


def test_two_people_recording_one_match_are_highlighted(college_admin, priya, rahul):
    match = start(college_admin, "football", priya, rahul)
    goal = match.event.sport.stat_types.get(code="GOAL")
    for user in (rahul, priya):
        events.record_event(actor=user, match=match, stat_type=goal, team=match.home_team)

    assert "More than one person is recording this match: Priya Rao, Rahul Shah." in card(
        college_admin, match.event
    )

    PlayerEvent.objects.filter(created_by=rahul).update(
        created_at=timezone.now() - timedelta(minutes=6)
    )
    assert "More than one person" not in card(college_admin, match.event)


def test_the_page_costs_the_same_however_many_matches_are_live(college_admin, priya):
    viewer = as_(college_admin)
    start(college_admin, "football", priya)
    with CaptureQueriesContext(connection) as one:
        viewer.get(DUTY)
    start(college_admin, "chess", priya)
    start(college_admin, "volleyball", priya)

    with CaptureQueriesContext(connection) as three:
        viewer.get(DUTY)

    assert len(three) == len(one)


# ── Pressing your event ─────────────────────────────────


def test_pressing_your_event_opens_its_live_match(college_admin, priya):
    match = start(college_admin, "football", priya)

    found = card(priya, match.event)

    url = f"/console/matches/{match.pk}/score/"
    assert f'<a href="{url}"' in found
    assert as_(priya).get(url).status_code == 200


def test_several_live_matches_each_get_their_own_button(college_admin, priya):
    first = start(college_admin, "chess", priya)
    second = scheduled(college_admin, "chess", stage="SF")
    pick_squads(college_admin, second)
    Match.objects.filter(pk=second.pk).update(status=Match.Status.LIVE)

    found = card(priya, first.event)

    assert set(re.findall(r'href="(/console/matches/\d+/score/)"', found)) == {
        f"/console/matches/{first.pk}/score/",
        f"/console/matches/{second.pk}/score/",
    }
    fixtures = f'href="/console/events/{first.event_id}/fixtures/"'
    assert found.count(fixtures) == 1  # the card's own link, beside the matches'
    assert found.index(fixtures) < found.index("/score/")
    assert not re.search(r"<a [^>]*>(?:(?!</a>).)*<a ", found, re.DOTALL)  # never nested


def test_someone_elses_live_matches_carry_no_fixtures_link(college_admin, priya, rahul):
    first = start(college_admin, "chess", priya)
    second = scheduled(college_admin, "chess", stage="SF")
    Match.objects.filter(pk=second.pk).update(status=Match.Status.LIVE)

    assert "href" not in card(rahul, first.event)


def test_with_nothing_live_it_opens_the_next_match_then_the_fixtures(college_admin, priya):
    chess = event("chess")
    EventAssignment.objects.create(user=priya, event=chess)
    assert f'<a href="/console/events/{chess.pk}/fixtures/"' in card(priya, chess)

    later = timezone.now() + timedelta(days=2)
    scheduled(college_admin, "chess", stage="FINAL")  # no time yet: after the timed one
    sooner = scheduled(college_admin, "chess", stage="SF", scheduled_at=later)

    assert f'<a href="/console/matches/{sooner.pk}/score/"' in card(priya, chess)


def test_someone_elses_event_cannot_be_pressed_or_scored(college_admin, priya, rahul):
    match = start(college_admin, "football", priya)

    assert "href" not in card(rahul, match.event)
    assert as_(rahul).get(f"/console/matches/{match.pk}/score/").status_code == 403


# ── Assigning ───────────────────────────────────────────


def test_a_college_admin_assigns_and_removes_at_once(college_admin, priya, rahul):
    chess = event("chess")
    EventAssignment.objects.create(user=priya, event=chess)
    college, score = as_(college_admin), f"/console/events/{chess.pk}/"

    page = college.get(admins_url(chess)).content.decode()
    ticked = re.findall(r'<input[^>]*value="(\d+)"[^>]*checked', page)
    assert ticked == [str(priya.pk)]
    response = college.post(admins_url(chess), {"admins": [rahul.pk]}, follow=True)

    assert "Chess (Men) is now scored by Rahul Shah." in response.content.decode()
    assert as_(rahul).get(score).status_code == 200
    assert as_(priya).get(score).status_code == 403

    college.post(admins_url(chess), {})  # nobody ticked
    assert not EventAssignment.objects.exists()


def test_other_events_are_left_alone(college_admin, priya):
    chess, football = event("chess"), event("football")
    for this in (chess, football):
        EventAssignment.objects.create(user=priya, event=this)

    as_(college_admin).post(admins_url(chess), {})

    assert EventAssignment.objects.get().event == football


@pytest.mark.parametrize("method", ["get", "post"])
def test_a_sport_admin_cannot_assign(priya, method):
    chess = event("chess")
    EventAssignment.objects.create(user=priya, event=chess)

    response = getattr(as_(priya), method)(admins_url(chess), {"admins": [priya.pk]})

    assert response.status_code == 403
    assert EventAssignment.objects.get().user == priya
    assert "Change" not in card(priya, chess)


def test_the_service_itself_refuses_everyone_but_a_college_admin(college_admin, priya):
    for actor in (priya, None):
        with pytest.raises(PermissionDenied):
            services.set_event_admins(actor=actor, event=event("chess"), users=[priya])
    with pytest.raises(ValidationError):  # College Admins manage everything already
        services.set_event_admins(actor=college_admin, event=event("chess"), users=[college_admin])
    assert not EventAssignment.objects.exists()


def test_removing_someone_during_a_live_match_asks_first(college_admin, priya, rahul):
    match = start(college_admin, "football", priya)
    college, url = as_(college_admin), admins_url(match.event)

    asked = college.post(url, {"admins": [rahul.pk]}).content.decode()

    assert "A match is live. Priya Rao will not be able to score it any more." in asked
    assert EventAssignment.objects.get().user == priya  # nothing changed yet
    assert 'name="confirm" value="1"' in asked

    college.post(url, {"admins": [rahul.pk], "confirm": "1"})
    assert EventAssignment.objects.get().user == rahul
    assert as_(priya).get(f"/console/matches/{match.pk}/score/").status_code == 403


def test_adding_someone_during_a_live_match_needs_no_confirming(college_admin, priya, rahul):
    match = start(college_admin, "football", priya)

    as_(college_admin).post(admins_url(match.event), {"admins": [priya.pk, rahul.pk]})

    assert EventAssignment.objects.count() == 2


def test_a_disabled_admin_gets_their_events_back_when_enabled(college_admin, priya, rahul):
    chess = event("chess")
    EventAssignment.objects.create(user=priya, event=chess)
    User.objects.filter(pk=priya.pk).update(is_active=False)

    as_(college_admin).post(admins_url(chess), {"admins": [rahul.pk]})

    assert EventAssignment.objects.filter(event=chess).count() == 2


def test_an_event_not_held_this_year_is_not_listed(college_admin):
    Event.objects.filter(pk=event("chess").pk).update(is_active=False)

    html = as_(college_admin).get(DUTY).content.decode()

    assert "Chess (Men)" not in html and "Chess (Women)" in html
    assert as_(college_admin).get(admins_url(event("chess"))).status_code == 404


def test_a_name_with_markup_stays_text(college_admin):
    User.objects.create_user(
        "x@terna.ac.in", "x", full_name="<script>alert(1)</script>", role=Role.SPORT_ADMIN
    )
    services.set_event_admins(
        actor=college_admin, event=event("chess"), users=User.objects.filter(email="x@terna.ac.in")
    )

    for url in (DUTY, admins_url(event("chess"))):
        html = as_(college_admin).get(url).content.decode()
        assert "&lt;script&gt;alert(1)" in html and "<script>alert" not in html
