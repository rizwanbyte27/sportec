"""P5-28a, BR-55: two admins recording the same match must not count one thing twice."""

import re
from datetime import timedelta

import pytest
from django.test import Client
from django.utils import timezone

from apps.accounts.models import EventAssignment, User
from apps.competition import clock, cricket, events, results, together
from apps.competition import services as competition
from apps.competition.models import Match, PlayerEvent, SetPoint, Substitution
from apps.competition.tests.helpers import pick_squads
from apps.meet import services as meet
from apps.meet.models import Event, Format
from apps.meet.tests.factories import PlayerFactory, department, event

pytestmark = pytest.mark.django_db


@pytest.fixture
def priya(sport_admin):
    User.objects.filter(pk=sport_admin.pk).update(full_name="Priya Rao")
    sport_admin.refresh_from_db()
    return sport_admin


@pytest.fixture
def rahul(db):
    return User.objects.create_user("rahul@terna.ac.in", "x", full_name="Rahul Shah")


def start(admin, sport, *scorers) -> Match:
    """A live match of `sport`, with `scorers` assigned to its event."""
    this = event(sport)
    if this.sport.uses_sets and this.best_of is None:
        Event.objects.filter(pk=this.pk).update(best_of=3)
        this.refresh_from_db()
    home, away = (
        meet.create_team(actor=admin, event=this, department=department(code))
        for code in ("COMP", "MECH")
    )
    stage = "LEAGUE" if this.format == Format.LEAGUE else "FINAL"
    match = competition.create_match(
        actor=admin, event=this, stage=stage, home_team=home, away_team=away
    )
    pick_squads(admin, match)
    match = results.start_match(actor=admin, match=Match.objects.get(pk=match.pk))
    if this.sport.uses_wickets:
        bat, bowl = cricket.starters(match, home), cricket.starters(match, away)
        cricket.open_innings(
            actor=admin, match=match, striker=bat[0], non_striker=bat[1], bowler=bowl[0]
        )
    for user in scorers:
        EventAssignment.objects.create(user=user, event=this)
    return match


class Screen:
    """One admin's phone: the score page as it was when they opened it."""

    def __init__(self, user, match):
        self.client, self.match = Client(), match
        self.client.force_login(user)
        self.open()

    def open(self):
        page = self.client.get(f"/console/matches/{self.match.pk}/score/")
        self.html = page.content.decode()

    def send(self, action, marker, **picked):
        """Fill in the form posting to `action` whose HTML contains `marker`, and send it."""
        for form in re.findall(r"<form.*?</form>", self.html, re.DOTALL):
            if f"/{action}/" in form and marker in form:
                hidden = dict(re.findall(r'type="hidden" name="(\w+)" value="([^"]*)"', form))
                break
        else:
            raise AssertionError(f"no {action} form with {marker}")
        assert hidden["seen"] == re.search(r'name="seen" value="([^"]*)"', self.html)[1]
        hidden.pop("csrfmiddlewaretoken")
        url = f"/console/matches/{self.match.pk}/{action}/"
        return self.client.post(url, hidden | picked, follow=True).content.decode()


def stat(match, code):
    return f'name="stat_type" value="{match.event.sport.stat_types.get(code=code).pk}"'


def recording(sport, match):
    """(form action, marker, what the admin picks, the rows it makes) for each kind."""
    player = match.home_team.roster.order_by("pk").first()
    if sport == "football":
        return "events", stat(match, "GOAL"), {"player": player.player_id}, PlayerEvent
    if sport == "kabaddi":
        picked = {"player": player.player_id, "value": "2"}
        return "events", stat(match, "RAID_POINT"), picked, PlayerEvent
    if sport == "cricket":
        return "cricket/ball", 'name="code" value="BAT"', {"value": "4"}, PlayerEvent
    return "sets/point", f'name="team" value="{match.home_team_id}"', {}, SetPoint


@pytest.mark.parametrize("sport", ["football", "kabaddi", "cricket", "volleyball"])
def test_the_same_thing_recorded_by_two_admins_counts_once(sport, college_admin, priya, rahul):
    match = start(college_admin, sport, priya, rahul)
    action, marker, picked, rows = recording(sport, match)
    first, second = Screen(priya, match), Screen(rahul, match)  # both opened before either saves

    first.send(action, marker, **picked)
    refused = second.send(action, marker, **picked)

    assert rows.objects.count() == 1
    assert "Not saved: Priya Rao recorded" in refused
    assert "Record yours again only if it is a different one." in refused

    second.open()  # up to date now: a different goal, point or run is saved
    assert "Not saved" not in second.send(action, marker, **picked)
    assert rows.objects.count() == 2


def test_the_same_substitution_by_two_admins_counts_once(college_admin, priya, rahul):
    match = start(college_admin, "football", priya, rahul)
    team = match.home_team
    extra = meet.add_player(
        actor=college_admin,
        team=team,
        player=PlayerFactory(department=team.department),
    )
    match.squad.create(roster_entry=extra, is_starter=False)
    off = match.squad.filter(roster_entry__team=team, is_starter=True).first().roster_entry_id
    picked = {"off": off, "on": extra.pk, "minute": "30"}
    marker = f'name="team" value="{team.pk}"'
    first, second = Screen(priya, match), Screen(rahul, match)

    first.send("substitutions", marker, **picked)
    refused = second.send("substitutions", marker, **picked)

    assert Substitution.objects.count() == 1
    assert "Not saved: Priya Rao recorded" in refused and "Substitution" in refused


def test_the_refusal_says_what_the_other_admin_recorded(college_admin, priya, rahul):
    match = start(college_admin, "football", priya, rahul)
    action, marker, picked, _ = recording("football", match)
    first, second = Screen(priya, match), Screen(rahul, match)
    name = match.home_team.roster.order_by("pk").first().player.full_name

    first.send(action, marker, **picked, minute="23")
    refused = second.send(action, marker, **picked, minute="23")

    assert f"Priya Rao recorded 23&#x27; · Goal · {name} (COMP), " in refused
    assert "(COMP), just now." in refused


def test_the_refusal_says_how_long_ago():
    def ago(**before):
        return together.ago(timezone.now() - timedelta(**before))

    assert ago(seconds=3) == "just now"
    assert ago(seconds=20) == "20 seconds ago"
    assert ago(seconds=70) == "1 minute ago" and ago(minutes=12) == "12 minutes ago"
    assert re.fullmatch(r"on \d{1,2} \w{3}, \d\d:\d\d", ago(days=3))  # Indian time


def test_one_admin_alone_is_never_stopped(college_admin, priya):
    """Two tabs, or Back after a save: their own earlier saves don't count as a clash."""
    match = start(college_admin, "football", priya)
    action, marker, picked, _ = recording("football", match)
    one, two = Screen(priya, match), Screen(priya, match)

    one.send(action, marker, **picked)
    assert "Not saved" not in two.send(action, marker, **picked)

    assert PlayerEvent.objects.count() == 2


def test_someone_else_working_the_clock_is_not_a_clash(college_admin, priya, rahul):
    match = start(college_admin, "football", priya, rahul)
    action, marker, picked, _ = recording("football", match)
    scorer = Screen(priya, match)

    clock.act(actor=rahul, match=match, action="start", expected="")
    scorer.send(action, marker, **picked)

    assert PlayerEvent.objects.count() == 1


def test_a_goal_the_other_admin_undid_is_not_a_clash(college_admin, priya, rahul):
    match = start(college_admin, "football", priya, rahul)
    action, marker, picked, _ = recording("football", match)
    first, second = Screen(priya, match), Screen(rahul, match)

    first.send(action, marker, **picked)
    events.delete_event(actor=priya, event=PlayerEvent.objects.get())
    second.send(action, marker, **picked)

    assert PlayerEvent.objects.get().created_by == rahul


def test_a_double_tap_still_reads_as_already_recorded(college_admin, priya, rahul):
    match = start(college_admin, "football", priya, rahul)
    action, marker, picked, _ = recording("football", match)
    first, second = Screen(priya, match), Screen(rahul, match)

    first.send(action, marker, **picked)
    second.open()
    second.send(action, marker, **picked)
    again = first.send(action, marker, **picked)  # the first form once more

    assert "Already recorded" in again and "Not saved" not in again
    assert PlayerEvent.objects.count() == 2


@pytest.mark.parametrize("seen", [None, "", "x", "1-2", "²-0-0", "1-2-3-4"])
def test_a_page_without_a_readable_mark_still_saves(college_admin, priya, seen):
    match = start(college_admin, "football", priya)
    goal = match.event.sport.stat_types.get(code="GOAL")

    events.record_event(actor=priya, match=match, stat_type=goal, team=match.home_team, seen=seen)

    assert PlayerEvent.objects.count() == 1


def test_another_matchs_records_do_not_count(college_admin, priya, rahul):
    match = start(college_admin, "football", priya, rahul)
    other = start(college_admin, "volleyball", priya)
    scorer = Screen(rahul, match)
    action, marker, picked, _ = recording("football", match)
    _, point, _, _ = recording("volleyball", other)

    Screen(priya, other).send("sets/point", point)
    scorer.send(action, marker, **picked)

    assert PlayerEvent.objects.count() == 1
    assert together.seen_token(other).startswith("0-")
