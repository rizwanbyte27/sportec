"""P5-26: the most overs one bowler may bowl in an innings (BR-45, copied at Start: BR-34)."""

import pytest
from django.core.exceptions import ValidationError

from apps.competition import cricket, results
from apps.competition.models import Match
from apps.competition.tests.helpers import pick_squads
from apps.competition.tests.test_cricket import ball, now, opened, scheduled
from apps.meet.models import Event
from apps.meet.tests.factories import event

pytestmark = pytest.mark.django_db


def started(admin, limit):
    """Women's cricket: 7 starters, 5 overs, the event's limit set before Start."""
    match = pick_squads(admin, scheduled(admin))
    Event.objects.filter(pk=match.event_id).update(max_overs_per_bowler=limit)
    match.event.refresh_from_db()
    return results.start_match(actor=admin, match=match)


def end(admin, match, bowler):
    ball(admin, match, "BAT", 2)
    return cricket.end_over(actor=admin, match=match, next_bowler=bowler)


# ── End over (BR-45) ──────────────────────────────────


def test_a_bowler_at_the_limit_is_refused(college_admin):
    match = started(college_admin, limit=2)
    _, bowl = opened(college_admin, match)  # bowl[0] bowls over 1
    end(college_admin, match, bowl[1])
    end(college_admin, match, bowl[0])  # bowl[0]'s 2nd over: allowed

    ball(college_admin, match, "BAT", 2)
    end(college_admin, match, bowl[1])  # bowl[1]'s 2nd: allowed
    ball(college_admin, match, "BAT", 2)
    with pytest.raises(ValidationError, match="has bowled their 2 overs"):
        cricket.end_over(actor=college_admin, match=match, next_bowler=bowl[0])

    st = now(match)
    assert st.current_over.number == 4 and st.current_over.ended_at is None  # nothing changed
    end_ok = cricket.end_over(actor=college_admin, match=match, next_bowler=bowl[2])
    assert end_ok.number == 4


def test_a_limit_of_one_says_over(college_admin):
    match = started(college_admin, limit=1)
    _, bowl = opened(college_admin, match)
    ball(college_admin, match, "BAT", 2)

    with pytest.raises(ValidationError, match="has bowled their 1 over: pick"):
        cricket.end_over(actor=college_admin, match=match, next_bowler=bowl[0])


def test_no_limit_lets_anyone_bowl(college_admin):
    match = started(college_admin, limit=None)
    _, bowl = opened(college_admin, match)

    for _ in range(4):  # the same bowler every over (consecutive overs aren't checked)
        end(college_admin, match, bowl[0])

    assert cricket.overs_by(now(match).innings) == {bowl[0].pk: 5}


def test_undoing_an_end_over_frees_the_bowler(college_admin):
    match = started(college_admin, limit=1)
    _, bowl = opened(college_admin, match)
    end(college_admin, match, bowl[1])

    cricket.undo_last(actor=college_admin, match=match)  # removes the End over: bowl[1] off

    assert cricket.overs_by(now(match).innings) == {bowl[0].pk: 1}
    cricket.end_over(actor=college_admin, match=match, next_bowler=bowl[1])


def test_the_second_innings_counts_from_zero(college_admin):
    match = started(college_admin, limit=1)
    bat, bowl = opened(college_admin, match)
    for n in range(1, 5):
        end(college_admin, match, bowl[n])
    end(college_admin, match, None)  # the 5th over ends the innings: no next bowler
    assert now(match).is_over

    cricket.open_innings(
        actor=college_admin, match=match, striker=bowl[0], non_striker=bowl[1], bowler=bat[0]
    )
    end(college_admin, match, bat[1])  # bat[0] bowled 1 here; bat[1] none yet
    assert cricket.overs_by(now(match).innings) == {bat[0].pk: 1, bat[1].pk: 1}


# ── Copied at Start (BR-34) ───────────────────────────


def test_the_limit_is_copied_at_start_and_a_later_change_is_ignored(college_admin):
    match = started(college_admin, limit=2)
    _, bowl = opened(college_admin, match)
    Event.objects.filter(pk=match.event_id).update(max_overs_per_bowler=1)

    end(college_admin, match, bowl[1])
    end(college_admin, match, bowl[0])  # still 2 for this match

    assert Match.objects.get(pk=match.pk).max_overs_per_bowler == 2


def test_undo_start_clears_the_copied_limit(college_admin):
    match = started(college_admin, limit=2)

    match = results.undo_start(actor=college_admin, match=match)

    assert match.max_overs_per_bowler is None


# ── The admin setting ─────────────────────────────────


@pytest.mark.parametrize(
    ("sport", "overs", "limit", "message"),
    [
        ("football", None, 2, "has no overs"),
        ("cricket", 5, 6, "More than the 5 overs"),
        ("cricket", 10, 1, "can't bowl 10 overs"),  # 7 players × 1 < 10
    ],
)
def test_the_admin_refuses_a_limit_that_cant_work(sport, overs, limit, message):
    ev = event(sport, gender="F" if sport == "cricket" else "M")
    ev.overs_per_innings, ev.max_overs_per_bowler = overs, limit
    if sport == "cricket":
        ev.squad_min = 7

    with pytest.raises(ValidationError, match=message):
        ev.full_clean()


def test_the_admin_accepts_a_workable_limit(college_admin):
    ev = event("cricket", gender="F")
    ev.overs_per_innings, ev.max_overs_per_bowler, ev.squad_min = 10, 2, 7

    ev.full_clean()
