"""P5-25: who is on the field, and substitutions in football and kabaddi (BR-38, BR-41)."""

import uuid

import pytest
from django.core.exceptions import ValidationError

from apps.competition import events, results, squads, subs
from apps.competition.models import Substitution
from apps.competition.tests.helpers import pick_squads
from apps.competition.tests.test_squads import entries, fixture, save
from apps.meet.models import StatType

pytestmark = pytest.mark.django_db


def football(admin):
    """COMP v MECH, 11 players each: shirts 1–9 start, 10 and 11 on the bench."""
    match = fixture(admin)
    save(admin, match, match.home_team, starters=9, bench=2)
    save(admin, match, match.away_team, starters=9, bench=2)
    return results.start_match(actor=admin, match=match)


def sub(admin, match, off, on, minute, **kwargs):
    return subs.record(
        actor=admin, match=match, team=off.team, off=off, on=on, minute=minute, **kwargs
    )


def goal(admin, match, entry, minute=None, **kwargs):
    return events.record_event(
        actor=admin,
        match=match,
        stat_type=StatType.objects.get(sport__code="football", code=kwargs.pop("code", "GOAL")),
        team=entry.team,
        player=entry.player,
        minute=minute,
        **kwargs,
    )


def shirts(match, team, minute=None):
    return [e.jersey_number for e in subs.on_field(match, team, minute)]


# ── On the field ──────────────────────────────────────


def test_the_starters_are_on_the_field(college_admin):
    match = football(college_admin)

    assert shirts(match, match.home_team) == list(range(1, 10))


def test_a_substitution_swaps_one_for_one_and_re_entry_works(college_admin):
    match = football(college_admin)
    p = entries(match.home_team)

    sub(college_admin, match, p[0], p[9], 30)  # 1 off, 10 on
    sub(college_admin, match, p[9], p[0], 60)  # and back again

    assert shirts(match, match.home_team, 45) == [*range(2, 10), 10]
    assert shirts(match, match.home_team) == list(range(1, 10))
    assert len(subs.on_field(match, match.home_team)) == 9


def test_the_bench_scores_only_once_on(college_admin):
    match = football(college_admin)
    p = entries(match.home_team)

    with pytest.raises(ValidationError, match="is not on the field at 20'"):
        goal(college_admin, match, p[9], 20)
    sub(college_admin, match, p[0], p[9], 30)

    goal(college_admin, match, p[9], 35)
    with pytest.raises(ValidationError, match="is not on the field at 40'"):
        goal(college_admin, match, p[0], 40)  # went off at 30'


def test_an_earlier_goal_entered_late_is_kept_for_a_player_since_subbed_off(college_admin):
    match = football(college_admin)
    p = entries(match.home_team)
    sub(college_admin, match, p[0], p[9], 60)

    goal(college_admin, match, p[0], 25)  # he was on at 25'

    assert match.events.count() == 1


def test_cards_and_assists_need_the_field_too(college_admin):
    match = football(college_admin)
    p = entries(match.home_team)

    with pytest.raises(ValidationError, match="is not on the field"):
        goal(college_admin, match, p[9], 10, code="YELLOW_CARD")
    with pytest.raises(ValidationError, match="is not on the field"):
        goal(college_admin, match, p[0], 10, assist=p[9].player)


# ── Substitution rules ────────────────────────────────


def test_substitution_rules(college_admin):
    match = football(college_admin)
    p, other = entries(match.home_team), entries(match.away_team)

    cases = [
        (p[9], p[10], 10, "on the field at 10'"),  # off must be playing
        (p[0], p[1], 10, "is already on the field"),
        (p[0], other[9], 10, "Pick a COMP squad player"),
        (p[0], p[9], None, "Give the minute"),
    ]
    for off, on, minute, message in cases:
        with pytest.raises(ValidationError, match=message):
            subs.record(
                actor=college_admin,
                match=match,
                team=match.home_team,
                off=off,
                on=on,
                minute=minute,
            )
    assert not Substitution.objects.exists()


def test_a_player_sent_off_cant_come_back_on(college_admin):
    match = football(college_admin)
    p = entries(match.home_team)
    goal(college_admin, match, p[0], 20, code="RED_CARD")

    assert shirts(match, match.home_team, 25) == list(range(2, 10))  # the team plays short
    with pytest.raises(ValidationError, match="was sent off and can't come back on"):
        sub(college_admin, match, p[1], p[0], 30)
    assert p[0] not in subs.off_field(match, match.home_team)  # not offered to come on


def test_a_minute_that_would_rewrite_history_is_refused(college_admin):
    match = football(college_admin)
    p = entries(match.home_team)
    goal(college_admin, match, p[0], 50)

    with pytest.raises(ValidationError, match="has later events or substitutions"):
        sub(college_admin, match, p[0], p[9], 30)  # but he scored at 50'


def test_a_double_tap_makes_one_substitution(college_admin):
    match = football(college_admin)
    p = entries(match.home_team)
    key = uuid.uuid4()

    sub(college_admin, match, p[0], p[9], 30, request_key=key)
    again = sub(college_admin, match, p[0], p[9], 30, request_key=key)

    assert again.already_recorded and Substitution.objects.count() == 1


# ── Undo and delete (BR-41) ───────────────────────────


def test_the_newest_substitution_can_be_undone(college_admin):
    match = football(college_admin)
    p = entries(match.home_team)
    made = sub(college_admin, match, p[0], p[9], 30)

    subs.delete(actor=college_admin, sub=made)

    assert shirts(match, match.home_team) == list(range(1, 10))


def test_an_older_substitution_with_later_history_stays(college_admin):
    match = football(college_admin)
    p = entries(match.home_team)
    made = sub(college_admin, match, p[0], p[9], 30)
    goal(college_admin, match, p[9], 40)

    with pytest.raises(ValidationError, match="undo those first"):
        subs.delete(actor=college_admin, sub=made)


# ── Starters, kabaddi, other sports ───────────────────


def test_the_starters_are_fixed_after_the_first_substitution(college_admin):
    match = football(college_admin)
    p = entries(match.home_team)
    sub(college_admin, match, p[0], p[9], 30)

    with pytest.raises(ValidationError, match="fixed after the first substitution"):
        squads.save_squad(
            actor=college_admin,
            match=match,
            team=match.home_team,
            starters=[e.pk for e in p[1:10]],
            bench=[p[0].pk, p[10].pk],
        )
    # A late arrival can still join the bench (the starters stay as they were).
    squads.save_squad(
        actor=college_admin,
        match=match,
        team=match.home_team,
        starters=[e.pk for e in p[:9]],
        bench=[e.pk for e in p[9:]],
    )


def test_kabaddi_raids_need_a_player_on_the_court(college_admin):
    match = fixture(college_admin, sport="kabaddi", players=9)
    match = results.start_match(actor=college_admin, match=pick_squads(college_admin, match))
    p = entries(match.home_team)  # 7 start, 2 on the bench
    raid = StatType.objects.get(sport__code="kabaddi", code="RAID_POINT")

    with pytest.raises(ValidationError, match="is not on the field"):
        events.record_event(
            actor=college_admin,
            match=match,
            stat_type=raid,
            team=match.home_team,
            player=p[7].player,
        )
    sub(college_admin, match, p[0], p[7], 5)
    events.record_event(
        actor=college_admin, match=match, stat_type=raid, team=match.home_team, player=p[7].player
    )


def test_other_sports_have_no_substitutions(college_admin):
    match = fixture(college_admin, sport="volleyball", players=8)
    match = results.start_match(actor=college_admin, match=pick_squads(college_admin, match))
    p = entries(match.home_team)

    with pytest.raises(ValidationError, match="have no substitutions"):
        sub(college_admin, match, p[0], p[7], 5)


def test_a_player_who_came_on_stays_in_the_squad(college_admin):
    match = football(college_admin)
    p = entries(match.home_team)
    sub(college_admin, match, p[0], p[9], 30)

    with pytest.raises(ValidationError, match="already has events in this match"):
        squads.save_squad(
            actor=college_admin,
            match=match,
            team=match.home_team,
            starters=[e.pk for e in p[:9]],
            bench=[p[10].pk],  # drops shirt 10, who is on the field
        )


# ── Review fixes ──────────────────────────────────────


def test_a_forgotten_substitution_can_be_added_after_the_finish(college_admin):
    """A correction, like events (FR-33): the sub's goal can then be added too."""
    match = football(college_admin)
    p = entries(match.home_team)
    goal(college_admin, match, p[3], 10)
    match = results.finish_match(actor=college_admin, match=match)

    sub(college_admin, match, p[0], p[9], 50)
    goal(college_admin, match, p[9], 60)

    match.refresh_from_db()
    assert match.home_score == 2


def test_undo_start_is_refused_once_a_substitution_is_made(college_admin):
    match = football(college_admin)
    p = entries(match.home_team)
    sub(college_admin, match, p[0], p[9], 5)

    with pytest.raises(ValidationError, match="already has substitutions"):
        results.undo_start(actor=college_admin, match=match)


def test_a_walkover_clears_the_substitutions(college_admin):
    match = football(college_admin)
    p = entries(match.home_team)
    sub(college_admin, match, p[0], p[9], 5)

    results.record_walkover(
        actor=college_admin, match=match, winner=match.home_team, result_type="WALKOVER"
    )

    assert not Substitution.objects.exists()
    with pytest.raises(ValidationError, match="has no substitutions"):
        sub(college_admin, match, p[1], p[10], 6)
