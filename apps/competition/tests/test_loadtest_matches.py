"""scripts/loadtest_matches.py, run against an empty test database: it must set up three
live football matches through the real services and score them, before anyone points it
at the Preview database."""

import importlib.util

import pytest
from django.conf import settings

from apps.competition.models import Match
from apps.meet.models import Player

pytestmark = pytest.mark.django_db


def load():
    path = settings.BASE_DIR / "scripts" / "loadtest_matches.py"
    spec = importlib.util.spec_from_file_location("loadtest_matches", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_start_makes_three_live_matches_and_score_records_goals(college_admin, monkeypatch):
    script = load()

    script.start(college_admin)

    live = Match.objects.filter(status=Match.Status.LIVE)
    assert live.count() == 3
    assert (
        Player.objects.filter(roll_number__startswith="LT27", eligibility_confirmed=True).count()
        == 54
    )

    ticks = iter([0, 0, 1, 10**6])  # two goals, then time is up
    monkeypatch.setattr(script.time, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(script.time, "sleep", lambda _s: None)
    script.score(college_admin, minutes=1)

    assert sum(m.home_score + m.away_score for m in live) == 2


def test_start_refuses_to_run_twice(college_admin):
    script = load()
    script.start(college_admin)

    with pytest.raises(SystemExit, match="already exist"):
        script.start(college_admin)


def test_departments_that_already_have_a_team_are_left_out(college_admin):
    from apps.meet import services as meet
    from apps.meet.tests.factories import department, event

    for code in ("COMP", "MECH", "IT"):  # as on a Preview copy of production with real teams
        meet.create_team(actor=college_admin, event=event("football"), department=department(code))

    load().start(college_admin)

    live = Match.objects.filter(status=Match.Status.LIVE).select_related("home_team__department")
    assert live.count() == 2  # 5 departments left: two matches
    used = {m.home_team.department.short_code for m in live} | {
        m.away_team.department.short_code for m in live
    }
    assert not used & {"COMP", "MECH", "IT"}


def test_it_works_when_the_real_event_already_has_groups(college_admin):
    from apps.competition import services
    from apps.meet import services as meet
    from apps.meet.tests.factories import department, event

    football = event("football")
    real = [
        meet.create_team(actor=college_admin, event=football, department=department(c))
        for c in ("COMP", "MECH")
    ]
    group = services.create_group(actor=college_admin, event=football, name="A")
    services.set_group_entries(actor=college_admin, group=group, teams=real)

    load().start(college_admin)

    assert Match.objects.filter(status=Match.Status.LIVE, group__name__startswith="LT").count() == 3
