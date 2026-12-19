"""
Cricket (P5-21, PRD v1.12 BR-43–BR-49): the toss, one innings at a time, balls
by the striker, extras, wickets, End over and the next bowler.

Over-by-over scoring (option b): only scoring balls and wickets are entered,
plus End over. Facts are rows (innings, overs, balls) and everything else is
replayed from them when asked (`state`): who is on strike, the runs and wickets,
the overs done, and whether the innings is over. Undo deletes the newest row.

Strike (BR-46) swaps on an odd number of runs run (runs off the bat, byes and
leg-byes; for a wide or no-ball, its value minus the 1 penalty), at the end of
every over, and on Swap strike. After a wicket the incoming batter takes the
out batter's end.

An innings is over (BR-47) at all out (the batting side's starters minus one
wickets), when its last over has ended, or when the chasing side passes the
target. The score and wickets stay the match's cached totals (BR-20).
"""

from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.meet.models import RosterEntry, StatType, Team

from . import events
from .models import Innings, Match, OutEnd, Over, PlayerEvent, SquadMember, Status, TossChoice
from .results import _locked
from .together import refuse_if_someone_else_recorded

BAT, WIDE, NO_BALL, BYE, LEG_BYE, WICKET, SWAP = (
    "BAT",
    "WIDE",
    "NO_BALL",
    "BYE",
    "LEG_BYE",
    "WICKET",
    "SWAP",
)
EXTRAS = (WIDE, NO_BALL, BYE, LEG_BYE)
# P5-29 (BR-45): the balls that count towards an over's six. A wide or a no-ball is
# bowled again; a strike swap is a correction, not a ball.
LEGAL = (BAT, BYE, LEG_BYE, WICKET)
BALLS_PER_OVER = 6
PENALTY = {WIDE: 1, NO_BALL: 1}  # the run a wide or no-ball gives before any running


def runs_run(code: str, value: int) -> int:
    """Runs the batters actually ran (BR-46): what decides a strike swap."""
    if code in (BAT, BYE, LEG_BYE):
        return value
    if code in PENALTY:
        return value - PENALTY[code]
    return 0


def is_cricket(match: Match) -> bool:
    return match.event.sport.uses_wickets


def other(match: Match, team: Team) -> Team:
    return match.away_team if team.pk == match.home_team_id else match.home_team


def batting_first(match: Match) -> Team | None:
    """BR-43: the toss decides who bats first."""
    if match.toss_winner_id is None:
        return None
    winner = match.toss_winner
    return winner if match.toss_choice == TossChoice.BAT else other(match, winner)


# ── The toss ──────────────────────────────────────────────────────────────


@transaction.atomic
def record_toss(*, actor, match: Match, winner: Team, choice: str) -> Match:
    match = _locked(match, actor)
    if not is_cricket(match):
        raise ValidationError(f"{match.event.sport} has no toss.")
    if match.status != Status.SCHEDULED:
        raise ValidationError("The toss is recorded before the match starts.")
    if winner.pk not in (match.home_team_id, match.away_team_id):
        raise ValidationError({"winner": f"{winner.label} is not playing in {match}."})
    if choice not in TossChoice.values:
        raise ValidationError({"choice": "Pick bat or bowl."})
    match.toss_winner, match.toss_choice = winner, choice
    match.updated_by = actor
    match.save()
    return match


# ── Replaying an innings ──────────────────────────────────────────────────


@dataclass
class InningsState:
    innings: Innings
    runs: int = 0
    wickets: int = 0
    overs_done: int = 0
    current_over: Over | None = None
    balls: int = 0  # P5-29: legal balls so far in the over being bowled
    striker: RosterEntry | None = None
    non_striker: RosterEntry | None = None
    batted: set = field(default_factory=set)  # roster entry ids who have come in
    out: set = field(default_factory=set)
    target: int | None = None  # the chasing side's target (innings 2)
    is_over: bool = False
    reason: str = ""  # "all out", "overs", "target"

    @property
    def batting_team(self) -> Team:
        return self.innings.batting_team

    @property
    def over_full(self) -> bool:
        """P5-29: six legal balls bowled, so the scorer should End over."""
        return self.balls >= BALLS_PER_OVER

    @property
    def next_ball(self) -> int:
        return self.balls + 1

    @property
    def dots(self) -> list[bool]:
        """Six marks for the over: True for each ball already bowled."""
        return [n < self.balls for n in range(BALLS_PER_OVER)]

    @property
    def overs_text(self) -> str:
        """Overs as cricket writes them (P5-29): "2", "2.3", and "3.0" after six balls."""
        if self.over_full:
            return f"{self.overs_done + 1}.0"
        if self.balls:
            return f"{self.overs_done}.{self.balls}"
        return str(self.overs_done)


def starters(match: Match, team: Team) -> list[RosterEntry]:
    """The team's starters in this match's squad: who may bat or bowl (BR-44)."""
    return [
        place.roster_entry
        for place in SquadMember.objects.filter(
            match=match, roster_entry__team=team, is_starter=True
        )
        .select_related("roster_entry__player")
        # Shirt number, then name: the order the admin picks from (demo, 2026-12-08).
        .order_by("roster_entry__jersey_number", "roster_entry__player__full_name")
    ]


def state(innings: Innings) -> InningsState:
    """Replay the innings from its openers, overs and balls (a few queries)."""
    match = innings.match
    entries = {e.pk: e for e in RosterEntry.objects.filter(team=innings.batting_team)}
    by_player = {e.player_id: e for e in entries.values()}
    st = InningsState(innings=innings)
    st.striker = entries[innings.opener_striker_id]
    st.non_striker = entries[innings.opener_non_striker_id]
    st.batted = {st.striker.pk, st.non_striker.pk}

    overs = list(innings.overs.select_related("bowler__player").order_by("number"))
    balls = (
        PlayerEvent.objects.filter(over__innings=innings)
        .select_related("stat_type")
        .order_by("created_at", "pk")
    )
    by_over: dict[int, list[PlayerEvent]] = {}
    for ball in balls:
        by_over.setdefault(ball.over_id, []).append(ball)

    def swap():
        st.striker, st.non_striker = st.non_striker, st.striker

    for over in overs:
        legal = 0
        for ball in by_over.get(over.pk, []):
            code = ball.stat_type.code
            if code in LEGAL:
                legal += 1
            if ball.stat_type.effect_field == StatType.EffectField.SCORE:
                st.runs += ball.stat_type.effect_amount * ball.value
            if code == SWAP or runs_run(code, ball.value) % 2:
                swap()
            elif code == WICKET:
                st.wickets += 1
                out = by_player.get(ball.player_id)
                if out is not None:
                    st.out.add(out.pk)
                incoming = entries.get(ball.incoming_batter_id)
                if incoming is not None:
                    st.batted.add(incoming.pk)
                if ball.out_end == OutEnd.NON_STRIKER:
                    st.non_striker = incoming
                else:
                    st.striker = incoming
        if over.ended_at is not None:
            st.overs_done += 1
            swap()
        else:
            st.current_over, st.balls = over, legal

    if innings.number == 2:
        first = match.innings.filter(number=1).first()
        if first is not None:
            st.target = state(first).runs + 1
    all_out_at = max(len(starters(match, innings.batting_team)), match.event.squad_min) - 1
    if st.wickets >= all_out_at:
        st.is_over, st.reason = True, "all out"
    elif st.target is not None and st.runs >= st.target:
        st.is_over, st.reason = True, "target"
    elif match.overs_per_innings and st.overs_done >= match.overs_per_innings:
        st.is_over, st.reason = True, "overs"
    return st


def current(match: Match) -> InningsState | None:
    innings = match.innings.select_related("batting_team", "match__event").order_by("number").last()
    return state(innings) if innings is not None else None


# ── Opening an innings ────────────────────────────────────────────────────


def _starter_of(match: Match, team: Team, entry: RosterEntry, role: str) -> None:
    if (
        entry is None
        or entry.team_id != team.pk
        or entry.pk not in {e.pk for e in starters(match, team)}
    ):
        raise ValidationError({role: f"Pick a {team.label} starter."})


@transaction.atomic
def open_innings(
    *, actor, match: Match, striker: RosterEntry, non_striker: RosterEntry, bowler: RosterEntry
) -> Innings:
    """BR-44: start innings 1 (after Start) or innings 2 (after innings 1 is over)."""
    match = _locked(match, actor)
    if not is_cricket(match) or match.status != Status.LIVE:
        raise ValidationError("An innings starts in a live cricket match.")
    done = match.innings.count()
    if done >= 2:
        raise ValidationError("Both innings have been played.")
    if done == 1:
        first = current(match)
        if not first.is_over:
            raise ValidationError(f"{first.batting_team.label}'s innings isn't over yet.")
        batting = other(match, first.batting_team)
    else:
        batting = batting_first(match)
        if batting is None:
            raise ValidationError("Record the toss first.")
    fielding = other(match, batting)
    if striker == non_striker:
        raise ValidationError({"non_striker": "Pick two different openers."})
    _starter_of(match, batting, striker, "striker")
    _starter_of(match, batting, non_striker, "non_striker")
    _starter_of(match, fielding, bowler, "bowler")
    innings = Innings.objects.create(
        match=match,
        number=done + 1,
        batting_team=batting,
        opener_striker=striker,
        opener_non_striker=non_striker,
    )
    Over.objects.create(innings=innings, number=1, bowler=bowler)
    match.updated_by = actor
    match.save(update_fields=["updated_by", "updated_at"])
    return innings


# ── Balls ─────────────────────────────────────────────────────────────────


def _live_innings(match: Match) -> InningsState:
    st = current(match)
    if st is None:
        raise ValidationError("Start the innings first: openers and the first bowler.")
    if st.is_over:
        raise ValidationError(f"{st.batting_team.label}'s innings is over ({st.reason}).")
    if st.current_over is None:
        raise ValidationError("Pick the next bowler to start the over.")
    return st


@transaction.atomic
def record_ball(
    *,
    actor,
    match: Match,
    code: str,
    value: int = 1,
    out_end: str = OutEnd.STRIKER,
    incoming: RosterEntry | None = None,
    request_key=None,
    seen: str | None = None,
) -> PlayerEvent:
    """
    One ball that counts (BR-45): runs to the striker, an extra, a wicket, or a
    strike swap. Always for the batting side, in the over being bowled.
    """
    match = _locked(match, actor)
    if request_key is not None:
        existing = PlayerEvent.objects.filter(request_key=request_key).first()
        if existing is not None:
            existing.already_recorded = True
            return existing
    refuse_if_someone_else_recorded(match, actor, seen)  # P5-28a, BR-55
    if not is_cricket(match):
        raise ValidationError(f"{match.event.sport} has no balls.")
    if match.status != Status.LIVE:
        raise ValidationError("Balls are recorded while the match is live.")
    st = _live_innings(match)
    stat_type = StatType.objects.get(sport=match.event.sport, code=code)
    batting = st.batting_team
    player, outgoing_end, coming_in = None, "", None

    if code == BAT:
        player = st.striker.player  # BR-46: runs off the bat go to the striker
    elif code == WICKET:
        if out_end not in OutEnd.values:
            raise ValidationError({"out_end": "Who is out: the striker or the non-striker?"})
        out = st.striker if out_end == OutEnd.STRIKER else st.non_striker
        player, outgoing_end = out.player, out_end
        last_wicket = (
            st.wickets + 1 >= max(len(starters(match, batting)), match.event.squad_min) - 1
        )
        if not last_wicket:
            waiting = {e.pk for e in starters(match, batting)} - st.batted
            if incoming is None or incoming.pk not in waiting:
                raise ValidationError(
                    {"incoming": f"Pick who comes in: a {batting.label} starter yet to bat."}
                )
            coming_in = incoming
    elif code not in EXTRAS + (SWAP,):
        raise ValidationError("Unknown ball.")

    return events.record_event(
        actor=actor,
        match=match,
        stat_type=stat_type,
        team=batting,
        player=player,
        value=value,
        request_key=request_key,
        over=st.current_over,
        out_end=outgoing_end,
        incoming_batter=coming_in,
    )


# ── Overs ─────────────────────────────────────────────────────────────────


def overs_by(innings: Innings) -> dict[int, int]:
    """P5-26: overs started by each bowler in this innings, by roster entry id."""
    counts: dict[int, int] = {}
    for bowler_id in innings.overs.values_list("bowler_id", flat=True):
        counts[bowler_id] = counts.get(bowler_id, 0) + 1
    return counts


@transaction.atomic
def end_over(
    *, actor, match: Match, next_bowler: RosterEntry | None = None, expected_over: int | None = None
) -> Over:
    """
    BR-45: close the over being bowled; start the next with `next_bowler` (a
    fielding starter) unless that over finished the innings. `expected_over` is
    the over the form was showing: a repeated request (a double tap) finds it
    already ended and changes nothing (P5-21b review).
    """
    match = _locked(match, actor)
    if match.status != Status.LIVE:
        raise ValidationError("Overs end while the match is live.")
    st = current(match)
    if st is None or st.current_over is None:
        if expected_over is not None:
            raise ValidationError(f"Over {expected_over} has already ended.")
        raise ValidationError("No over is being bowled.")
    over = st.current_over
    if expected_over is not None and over.number != expected_over:
        raise ValidationError(f"Over {expected_over} has already ended.")
    over.ended_at = timezone.now()
    over.save(update_fields=["ended_at"])
    if not state(st.innings).is_over:
        fielding = other(match, st.batting_team)
        _starter_of(match, fielding, next_bowler, "next_bowler")
        limit = match.max_overs_per_bowler  # P5-26, BR-45
        if limit is not None and overs_by(st.innings).get(next_bowler.pk, 0) >= limit:
            raise ValidationError(
                {
                    "next_bowler": f"{next_bowler.player.full_name} has bowled their {limit} "
                    f"over{'s' if limit != 1 else ''}: pick another bowler."
                }
            )
        Over.objects.create(innings=st.innings, number=over.number + 1, bowler=next_bowler)
    match.updated_by = actor
    match.save(update_fields=["updated_by", "updated_at"])
    return over


# ── Undo (BR-31) ──────────────────────────────────────────────────────────


def _newest(match: Match):
    """
    The newest action Undo would remove: ("ball", PlayerEvent), ("end", Over) for an
    End over, ("innings", Innings) for opening one; None when there is nothing.
    """
    innings = match.innings.order_by("number").last()
    if innings is None:
        return None
    last_ball = (
        PlayerEvent.objects.filter(over__innings__match=match)
        .select_related("stat_type", "player", "team__department", "team__event")
        .order_by("created_at", "pk")
        .last()
    )
    last_end = Over.objects.filter(innings__match=match).aggregate(t=Max("ended_at"))["t"]
    candidates = [(innings.created_at, "innings", innings)]
    if last_ball is not None:
        candidates.append((last_ball.created_at, "ball", last_ball))
    if last_end is not None:
        candidates.append(
            (last_end, "end", Over.objects.get(innings__match=match, ended_at=last_end))
        )
    _, kind, obj = max(candidates, key=lambda c: c[0])
    return kind, obj


def undo_token(match: Match) -> str:
    """Names the newest action, so a repeated Undo can tell it already went."""
    newest = _newest(match)
    return f"{newest[0]}:{newest[1].pk}" if newest else ""


def describe_last(match: Match) -> str:
    """What Undo would remove, for its button; "" when there is nothing."""
    newest = _newest(match)
    if newest is None:
        return ""
    kind, obj = newest
    if kind == "ball":
        return events.describe(obj)
    if kind == "end":
        return f"End of over {obj.number}"
    return f"Start of innings {obj.number}"


@transaction.atomic
def undo_last(*, actor, match: Match, expected: str | None = None) -> str:
    """
    Remove the newest action: a ball, an End over (the next over, still empty,
    goes with it), or opening an innings (with its empty first over). `expected`
    (undo_token) is what the button showed: if something else is newest now, a
    repeated tap already removed it, and nothing more goes (P5-21b review).
    """
    match = _locked(match, actor)
    if match.status != Status.LIVE:
        raise ValidationError("Undo works while the match is live.")
    if expected is not None and undo_token(match) != expected:
        raise ValidationError("Already undone: an earlier tap removed it.")
    newest = _newest(match)
    if newest is None:
        raise ValidationError("Nothing to undo yet.")
    kind, obj = newest
    text = describe_last(match)
    if kind == "ball":
        events.delete_event(actor=actor, event=obj)
        return text
    if kind == "end":
        later = Over.objects.filter(innings=obj.innings, number=obj.number + 1).first()
        if later is not None:
            if later.balls.exists():
                raise ValidationError("The next over already has balls: undo those first.")
            later.delete()
        obj.ended_at = None
        obj.save(update_fields=["ended_at"])
        _touch(match, actor)
        return text
    if PlayerEvent.objects.filter(over__innings=obj).exists():
        raise ValidationError("This innings already has balls: undo those first.")
    obj.overs.all().delete()
    obj.delete()
    _touch(match, actor)
    return text


def _touch(match: Match, actor) -> None:
    match.updated_by = actor
    match.save(update_fields=["updated_by", "updated_at"])


# ── Scorecards ────────────────────────────────────────────────────────────


def cards(match: Match) -> list[dict]:
    """
    Each innings' state and scorecard, for the match pages (P5-21b), and who is
    at the crease and bowling while it is being played (`now`).
    """
    out = []
    for innings in match.innings.select_related(
        "batting_team__department", "batting_team__event", "match__event"
    ):
        batting, bowling = scorecard(innings)
        card = {"state": state(innings), "batting": batting, "bowling": bowling}
        card["now"] = now(card)
        out.append(card)
    return out


@dataclass
class Now:
    """The innings being played, for the public pages: who faces, who bowls."""

    striker: BatterLine | None
    non_striker: BatterLine | None
    bowler: BowlerLine | None  # None between overs, before the next bowler is picked
    overs_text: str
    balls: int  # legal balls bowled in the current over


def now(card: dict) -> Now | None:
    """From one innings' card; None unless the match is live and this innings goes on."""
    st = card["state"]
    if st.is_over or st.innings.match.status != Match.Status.LIVE:
        return None
    batting = {line.entry.pk: line for line in card["batting"]}
    bowling = {line.entry.pk: line for line in card["bowling"]}

    def at_crease(entry):
        return batting.get(entry.pk) if entry is not None else None

    bowler = bowling.get(st.current_over.bowler_id) if st.current_over is not None else None
    return Now(at_crease(st.striker), at_crease(st.non_striker), bowler, st.overs_text, st.balls)


def live_now(match: Match) -> Now | None:
    """The Live page's line for one live cricket match: its newest innings only."""
    st = current(match)
    if st is None:
        return None
    batting, bowling = scorecard(st.innings)
    return now({"state": st, "batting": batting, "bowling": bowling})


@dataclass
class BatterLine:
    entry: RosterEntry
    runs: int = 0
    out: bool = False


@dataclass
class BowlerLine:
    entry: RosterEntry
    overs: int = 0
    runs: int = 0
    wickets: int = 0


def scorecard(innings: Innings) -> tuple[list[BatterLine], list[BowlerLine]]:
    """
    Batting: everyone who came in, in order, with their runs (BR-49) and whether
    they are out. Bowling: overs completed, runs conceded (off the bat, wides and
    no-balls; byes and leg-byes are not the bowler's) and wickets (every wicket
    counts for the bowler of its over: BR-48).
    """
    entries = {
        e.pk: e
        for e in RosterEntry.objects.filter(team=innings.batting_team).select_related("player")
    }
    by_player = {e.player_id: e for e in entries.values()}
    order = [innings.opener_striker_id, innings.opener_non_striker_id]
    batters: dict[int, BatterLine] = {pk: BatterLine(entries[pk]) for pk in order}
    bowlers: dict[int, BowlerLine] = {}
    overs = innings.overs.select_related("bowler__player").order_by("number")
    for over in overs:
        line = bowlers.setdefault(over.bowler_id, BowlerLine(over.bowler))
        if over.ended_at is not None:
            line.overs += 1
    balls = (
        PlayerEvent.objects.filter(over__innings=innings)
        .select_related("stat_type", "over")
        .order_by("created_at", "pk")
    )
    for ball in balls:
        code = ball.stat_type.code
        bowler = bowlers[ball.over.bowler_id]
        if code == BAT:
            batter = by_player[ball.player_id]
            batters.setdefault(batter.pk, BatterLine(batter)).runs += ball.value
            bowler.runs += ball.value
        elif code in PENALTY:
            bowler.runs += ball.value
        elif code == WICKET:
            bowler.wickets += 1
            out = by_player.get(ball.player_id)
            if out is not None:
                batters.setdefault(out.pk, BatterLine(out)).out = True
            if ball.incoming_batter_id in entries:
                batters.setdefault(
                    ball.incoming_batter_id, BatterLine(entries[ball.incoming_batter_id])
                )
    return list(batters.values()), list(bowlers.values())
