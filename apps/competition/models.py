"""
How the meet is played: groups, the entries in each group, and matches.

Design: docs/DATABASE.md §3 (competition_*). One-row rules are database CHECKs
so they hold even if a service has a bug; rules that need other rows (both
teams in this event and group, draws allowed by the sport) live in
apps.competition.services. Tables, placements, the championship and medals are
computed from these facts when read, never stored (ADR 0005).

This app depends on `meet`; `meet` never imports `competition`.
"""

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.meet.models import BEST_OF_CHOICES, Event, Player, RosterEntry, StatType, Team


class Group(models.Model):
    """A pool in an event's group stage, e.g. Group A of Football (Men)."""

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="groups")
    name = models.CharField(max_length=10, help_text="Short label, e.g. A or B.")

    class Meta:
        ordering = ["event", "name"]
        constraints = [
            models.UniqueConstraint(fields=["event", "name"], name="competition_group_unique_name")
        ]

    def __str__(self) -> str:
        return f"Group {self.name} – {self.event}"


class GroupEntry(models.Model):
    """An entry placed in a group. A team is in at most one group (one-to-one)."""

    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name="entries")
    team = models.OneToOneField(Team, on_delete=models.CASCADE, related_name="group_entry")

    class Meta:
        verbose_name_plural = "group entries"

    def __str__(self) -> str:
        return f"{self.team.label} in Group {self.group.name}"


# Choices at module level so Meta.constraints can use them (see apps/meet/models.py).
class Stage(models.TextChoices):
    GROUP = "GROUP", "Group stage"
    LEAGUE = "LEAGUE", "League"
    R16 = "R16", "Round of 16"
    QF = "QF", "Quarter-final"
    SF = "SF", "Semi-final"
    FINAL = "FINAL", "Final"


DRAWABLE_STAGES = [Stage.GROUP, Stage.LEAGUE]  # a table decides; knockouts need a winner (BR-07)


class Status(models.TextChoices):
    SCHEDULED = "SCHEDULED", "Scheduled"
    LIVE = "LIVE", "Live"
    COMPLETED = "COMPLETED", "Completed"


class ResultType(models.TextChoices):
    """BR-27: a walkover or disqualification records the winner without a score."""

    PLAYED = "PLAYED", "Played"
    WALKOVER = "WALKOVER", "Walkover"
    DISQUALIFIED = "DISQUALIFIED", "Disqualification"


class DecidedBy(models.TextChoices):
    """
    BR-29: how a level match that needs a winner produced one. Penalties and
    five raids have their own score (home/away_tiebreak); the others record
    only the winner. Which sport uses which: competition.results.DECIDERS.
    """

    NONE = "", "Normal time"
    PENALTIES = "PENALTIES", "Penalty shoot-out"
    FIVE_RAIDS = "FIVE_RAIDS", "Five raids each"
    SUPER_OVER = "SUPER_OVER", "Super over"
    ARMAGEDDON = "ARMAGEDDON", "Armageddon game"


class ClockPeriod(models.TextChoices):
    """P5-22 (BR-36): where a timed match's clock is. Extra time is used from P5-24."""

    NOT_STARTED = "", "Not started"
    FIRST_HALF = "FIRST_HALF", "First half"
    BREAK = "BREAK", "Break"
    SECOND_HALF = "SECOND_HALF", "Second half"
    FULL_TIME = "FULL_TIME", "Full time"
    ET_FIRST = "ET_FIRST", "Extra time, first half"
    ET_BREAK = "ET_BREAK", "Extra time break"
    ET_SECOND = "ET_SECOND", "Extra time, second half"
    ET_END = "ET_END", "End of extra time"  # P5-24


PLAYING_PERIODS = [
    ClockPeriod.FIRST_HALF,
    ClockPeriod.SECOND_HALF,
    ClockPeriod.ET_FIRST,
    ClockPeriod.ET_SECOND,
]


class TossChoice(models.TextChoices):
    BAT = "BAT", "Bat first"
    BOWL = "BOWL", "Bowl first"


class Match(models.Model):
    """
    A fixture between two entries of one event, with its live and final score.

    `home_score`/`away_score` mean what the sport's `score_label` says (goals,
    sets, runs…). In Football, Kabaddi and Cricket they are a cached sum of the
    match's player events (BR-20, Sprint 3b).
    """

    Stage = Stage
    Status = Status
    ClockPeriod = ClockPeriod
    ResultType = ResultType
    DecidedBy = DecidedBy

    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="matches")
    stage = models.CharField(max_length=6, choices=Stage.choices)
    group = models.ForeignKey(
        Group, on_delete=models.PROTECT, null=True, blank=True, related_name="matches"
    )
    home_team = models.ForeignKey(Team, on_delete=models.PROTECT, related_name="home_matches")
    away_team = models.ForeignKey(Team, on_delete=models.PROTECT, related_name="away_matches")
    scheduled_at = models.DateTimeField(null=True, blank=True)
    venue = models.CharField(max_length=80, blank=True)

    status = models.CharField(max_length=9, choices=Status.choices, default=Status.SCHEDULED)
    result_type = models.CharField(
        max_length=12, choices=ResultType.choices, default=ResultType.PLAYED
    )
    decided_by = models.CharField(
        max_length=10, choices=DecidedBy.choices, blank=True, default=DecidedBy.NONE
    )
    home_score = models.PositiveSmallIntegerField(default=0)
    away_score = models.PositiveSmallIntegerField(default=0)
    home_wickets = models.PositiveSmallIntegerField(null=True, blank=True)  # cricket only
    away_wickets = models.PositiveSmallIntegerField(null=True, blank=True)
    # The decider's own score: a penalty shoot-out or kabaddi's five raids each.
    home_tiebreak = models.PositiveSmallIntegerField(null=True, blank=True)
    away_tiebreak = models.PositiveSmallIntegerField(null=True, blank=True)
    winner = models.ForeignKey(
        Team, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    # P5-19, BR-34: the event's best_of, copied when a set match starts.
    best_of = models.PositiveSmallIntegerField(null=True, blank=True, editable=False)
    # P5-21 cricket: the toss (BR-43) and the overs, copied at Start (BR-34).
    toss_winner = models.ForeignKey(
        Team, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    toss_choice = models.CharField(max_length=4, choices=TossChoice.choices, blank=True)
    overs_per_innings = models.PositiveSmallIntegerField(null=True, blank=True, editable=False)
    max_overs_per_bowler = models.PositiveSmallIntegerField(  # P5-26, copied at Start
        null=True, blank=True, editable=False
    )
    # P5-22 (BR-36, F3): the clock as facts, never a running timer. Time played in the
    # current half = banked + (now - running_since); running_since is empty when paused.
    clock_period = models.CharField(
        max_length=11, choices=ClockPeriod.choices, blank=True, default=ClockPeriod.NOT_STARTED
    )
    clock_running_since = models.DateTimeField(null=True, blank=True)
    clock_banked_seconds = models.PositiveIntegerField(default=0)
    clock_first_half_seconds = models.PositiveIntegerField(null=True, blank=True)
    # P5-24 (BR-40): saved when extra time starts and when its second half starts, so
    # minutes run on (91', 92' ...) and "Back to" can restore the time played.
    clock_normal_seconds = models.PositiveIntegerField(null=True, blank=True)
    clock_et_first_seconds = models.PositiveIntegerField(null=True, blank=True)
    half_minutes = models.PositiveSmallIntegerField(null=True, blank=True, editable=False)

    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)  # also the live poll's "changed since"
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "matches"
        ordering = [F("scheduled_at").asc(nulls_last=True), "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(stage__in=Stage.values), name="competition_match_stage"
            ),
            models.CheckConstraint(
                condition=Q(status__in=Status.values), name="competition_match_status"
            ),
            models.CheckConstraint(
                condition=Q(result_type__in=ResultType.values), name="competition_match_result_type"
            ),
            models.CheckConstraint(
                condition=Q(decided_by__in=DecidedBy.values), name="competition_match_decided_by"
            ),
            # BR-06: two different entries.
            models.CheckConstraint(
                condition=~Q(home_team=F("away_team")), name="competition_match_two_teams"
            ),
            # Group-stage matches belong to a group; no other stage does.
            models.CheckConstraint(
                condition=(Q(stage=Stage.GROUP) & Q(group__isnull=False))
                | (~Q(stage=Stage.GROUP) & Q(group__isnull=True)),
                name="competition_match_group_stage",
            ),
            # BR-07: a completed knockout match has a winner.
            models.CheckConstraint(
                condition=~Q(status=Status.COMPLETED)
                | Q(stage__in=DRAWABLE_STAGES)
                | Q(winner__isnull=False),
                name="competition_match_knockout_winner",
            ),
            # A winner only once the match is completed, and only one of its two entries.
            models.CheckConstraint(
                condition=Q(winner__isnull=True)
                | (
                    Q(status=Status.COMPLETED)
                    & (Q(winner=F("home_team")) | Q(winner=F("away_team")))
                ),
                name="competition_match_winner_plays",
            ),
            # BR-27: a walkover or disqualification is a completed match with a winner.
            models.CheckConstraint(
                condition=Q(result_type=ResultType.PLAYED)
                | (Q(status=Status.COMPLETED) & Q(winner__isnull=False)),
                name="competition_match_walkover_winner",
            ),
            models.CheckConstraint(
                condition=(Q(home_wickets__isnull=True) | Q(home_wickets__lte=10))
                & (Q(away_wickets__isnull=True) | Q(away_wickets__lte=10)),
                name="competition_match_wickets_range",
            ),
            models.CheckConstraint(
                condition=Q(best_of__isnull=True) | Q(best_of__in=BEST_OF_CHOICES),
                name="competition_match_best_of",
            ),
            # BR-43: the toss is a winner and a choice, or nothing yet.
            models.CheckConstraint(
                condition=Q(toss_winner__isnull=True, toss_choice="")
                | (Q(toss_winner__isnull=False) & Q(toss_choice__in=TossChoice.values)),
                name="competition_match_toss",
            ),
            models.CheckConstraint(
                condition=Q(toss_winner__isnull=True)
                | Q(toss_winner=F("home_team"))
                | Q(toss_winner=F("away_team")),
                name="competition_match_toss_winner_plays",
            ),
            models.CheckConstraint(
                condition=Q(overs_per_innings__isnull=True)
                | Q(overs_per_innings__gte=1, overs_per_innings__lte=50),
                name="competition_match_overs",
            ),
            models.CheckConstraint(
                condition=Q(max_overs_per_bowler__isnull=True)
                | Q(max_overs_per_bowler__gte=1, max_overs_per_bowler__lte=50),
                name="competition_match_max_overs_per_bowler",
            ),
            models.CheckConstraint(
                condition=Q(clock_period__in=ClockPeriod.values), name="competition_match_clock"
            ),
            # The clock runs only in a half (never on a break, before or after).
            models.CheckConstraint(
                condition=Q(clock_running_since__isnull=True) | Q(clock_period__in=PLAYING_PERIODS),
                name="competition_match_clock_runs_in_a_half",
            ),
            models.CheckConstraint(
                condition=Q(half_minutes__isnull=True)
                | Q(half_minutes__gte=1, half_minutes__lte=60),
                name="competition_match_half_minutes",
            ),
            # A decider score is recorded for both sides or neither.
            models.CheckConstraint(
                condition=Q(home_tiebreak__isnull=True, away_tiebreak__isnull=True)
                | Q(home_tiebreak__isnull=False, away_tiebreak__isnull=False),
                name="competition_match_tiebreak_pair",
            ),
        ]
        indexes = [
            # DATABASE.md §6, each tied to a real query.
            models.Index(fields=["status", "updated_at"], name="competition_match_live_poll"),
            models.Index(fields=["event", "stage"], name="competition_match_event_stage"),
            models.Index(fields=["scheduled_at"], name="competition_match_upcoming"),
        ]

    def __str__(self) -> str:
        return f"{self.home_team.label} v {self.away_team.label} – {self.event}"

    @property
    def is_knockout(self) -> bool:
        return self.stage not in DRAWABLE_STAGES


class TableDecider(models.Model):
    """
    BR-28: the result of a decider between entries level on points and score
    difference, e.g. a 5-penalty shoot-out. Rank 1 places highest among them.

    It only matters while those entries are still level: if a corrected result
    separates them, the table ignores it (apps.competition.standings).
    """

    team = models.OneToOneField(Team, on_delete=models.CASCADE, related_name="table_decider")
    rank_in_tie = models.PositiveSmallIntegerField()
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(rank_in_tie__gte=1), name="competition_tabledecider_rank"
            )
        ]

    def __str__(self) -> str:
        return f"{self.team.label}: {self.rank_in_tie} in a tie – {self.team.event}"


class OutEnd(models.TextChoices):
    STRIKER = "STRIKER", "Striker"
    NON_STRIKER = "NON_STRIKER", "Non-striker"


MAX_ADDED = 60  # added minutes; past it, the half was forgotten rather than still played


def minute_text(minute: int, added: int = 0) -> str:
    """BR-58: "15'", or "15+2'" in the added time after minute 15."""
    return f"{minute}+{added}'" if added else f"{minute}'"


class PlayerEvent(models.Model):
    """
    What one player did in one match, e.g. a goal, a six or a raid ×3 (BR-18).

    In Football, Kabaddi and Cricket the match score is the sum of these events'
    effects (BR-20): apps.competition.events records and deletes them and moves
    the cached score in the same transaction. A team-only event (team runs,
    extras) has no player; a scoring event may leave it blank ("not recorded").
    """

    match = models.ForeignKey(Match, on_delete=models.CASCADE, related_name="events")
    stat_type = models.ForeignKey(StatType, on_delete=models.PROTECT, related_name="+")
    team = models.ForeignKey(Team, on_delete=models.PROTECT, related_name="+")
    player = models.ForeignKey(
        Player, on_delete=models.PROTECT, null=True, blank=True, related_name="match_events"
    )
    value = models.PositiveSmallIntegerField(default=1)
    minute = models.PositiveSmallIntegerField(null=True, blank=True)
    # P5-43, BR-58: the 2 of 15+2. db_default: code from before the column can still insert.
    added_minute = models.PositiveSmallIntegerField(default=0, db_default=0)
    over_number = models.PositiveSmallIntegerField(null=True, blank=True)
    # P5-21 cricket: the over the ball was in (so its bowler is known), and on a
    # wicket, which end was out and who came in. BR-23's one-runs-total rule is gone
    # (BR-49: a batter's runs are the sum of their Runs entries).
    # RESTRICT, not PROTECT: an over with balls can't go alone, but goes with its match (P7-05).
    over = models.ForeignKey(
        "Over", on_delete=models.RESTRICT, null=True, blank=True, related_name="balls"
    )
    out_end = models.CharField(max_length=11, choices=OutEnd.choices, blank=True)
    # P5-22: an event saved together with this one by the same Update score (kabaddi's
    # All out with its raid; football's assist with its goal in P5-23). Deleting the
    # main event deletes it too (its score effect is reversed by events.delete_event).
    linked_to = models.ForeignKey(
        "self", on_delete=models.CASCADE, null=True, blank=True, related_name="linked"
    )
    incoming_batter = models.ForeignKey(
        RosterEntry, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    # One key per rendered form: a double tap or resubmit sends the same key, and
    # the service records it once (P5-11b review). NULL for events made in code.
    request_key = models.UUIDField(null=True, blank=True, unique=True, editable=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["match", "created_at", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(value__lte=999), name="competition_playerevent_value_range"
            ),
            models.CheckConstraint(
                condition=Q(minute__isnull=True) | Q(minute__lte=200),
                name="competition_playerevent_minute_range",
            ),
            models.CheckConstraint(
                condition=Q(added_minute=0) | Q(added_minute__lte=MAX_ADDED, minute__isnull=False),
                name="competition_playerevent_added_range",
            ),
            models.CheckConstraint(
                condition=Q(over_number__isnull=True) | Q(over_number__lte=50),
                name="competition_playerevent_over_range",
            ),
        ]

    def __str__(self) -> str:
        who = self.player.full_name if self.player else "not recorded"
        return f"{self.stat_type.label} – {who} ({self.team.label})"

    @property
    def when(self) -> str:
        return "" if self.minute is None else minute_text(self.minute, self.added_minute)


class MatchSet(models.Model):
    """
    One set (a game, a board, a pull) of a set sport's match (P5-19, BR-50/51).
    `winner` is empty while it is being played. The match's home/away score is
    the number of sets each side has won, moved in the same transaction as End set.
    """

    match = models.ForeignKey(Match, on_delete=models.CASCADE, related_name="sets")
    number = models.PositiveSmallIntegerField()
    winner = models.ForeignKey(
        Team, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    ended_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["match", "number"]
        constraints = [
            models.UniqueConstraint(fields=["match", "number"], name="competition_set_number"),
            models.CheckConstraint(
                condition=Q(number__gte=1, number__lte=7), name="competition_set_number_range"
            ),
            # Only one set is being played at a time (review: the row lock already
            # ensures it; the database guards it too).
            models.UniqueConstraint(
                fields=["match"],
                condition=Q(winner__isnull=True),
                name="competition_set_one_open",
            ),
            # A set has a winner exactly when it has ended.
            models.CheckConstraint(
                condition=Q(winner__isnull=True, ended_at__isnull=True)
                | Q(winner__isnull=False, ended_at__isnull=False),
                name="competition_set_winner_when_ended",
            ),
        ]

    def __str__(self) -> str:
        return f"Set {self.number} – {self.match}"


class SetPoint(models.Model):
    """
    One rally point in a set (P5-19, BR-50). The set's score is a count of these,
    so Undo deletes the newest. `request_key` makes a double tap count once.
    """

    match_set = models.ForeignKey(MatchSet, on_delete=models.CASCADE, related_name="points")
    team = models.ForeignKey(Team, on_delete=models.PROTECT, related_name="+")
    request_key = models.UUIDField(null=True, blank=True, unique=True, editable=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["match_set", "created_at", "pk"]
        indexes = [models.Index(fields=["match_set", "team"], name="competition_setpoint_count")]

    def __str__(self) -> str:
        return f"Point to {self.team.label} – set {self.match_set.number}"


class SquadMember(models.Model):
    """
    A roster player picked for one match (P5-20, BR-32): a starter or on the bench.
    Pointing at the roster entry, not the player, means the database itself knows
    the player is on that team, and PROTECT stops a roster removal while the player
    is in a squad (BR-35). The team is `roster_entry.team`.
    """

    match = models.ForeignKey(Match, on_delete=models.CASCADE, related_name="squad")
    roster_entry = models.ForeignKey(
        RosterEntry, on_delete=models.PROTECT, related_name="squad_places"
    )
    is_starter = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["match", "roster_entry"], name="competition_squad_once_per_match"
            )
        ]

    def __str__(self) -> str:
        return f"{self.roster_entry.player.full_name} in the squad for {self.match}"


class Innings(models.Model):
    """
    One side's innings in a cricket match (P5-21, BR-44). Who is on strike, the
    runs and whether it is over are worked out from its overs and balls, never
    stored (cricket.state).
    """

    match = models.ForeignKey(Match, on_delete=models.CASCADE, related_name="innings")
    number = models.PositiveSmallIntegerField()
    batting_team = models.ForeignKey(Team, on_delete=models.PROTECT, related_name="+")
    opener_striker = models.ForeignKey(RosterEntry, on_delete=models.PROTECT, related_name="+")
    opener_non_striker = models.ForeignKey(RosterEntry, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["match", "number"]
        constraints = [
            models.UniqueConstraint(fields=["match", "number"], name="competition_innings_number"),
            models.CheckConstraint(
                condition=Q(number__in=[1, 2]), name="competition_innings_number_range"
            ),
            models.CheckConstraint(
                condition=~Q(opener_striker=F("opener_non_striker")),
                name="competition_innings_two_openers",
            ),
        ]

    def __str__(self) -> str:
        return f"Innings {self.number} ({self.batting_team.label}) – {self.match}"


class Over(models.Model):
    """One over of an innings and its bowler (BR-45). Open until End over."""

    innings = models.ForeignKey(Innings, on_delete=models.CASCADE, related_name="overs")
    number = models.PositiveSmallIntegerField()
    bowler = models.ForeignKey(RosterEntry, on_delete=models.PROTECT, related_name="+")
    ended_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["innings", "number"]
        constraints = [
            models.UniqueConstraint(fields=["innings", "number"], name="competition_over_number"),
            models.CheckConstraint(
                condition=Q(number__gte=1, number__lte=50), name="competition_over_number_range"
            ),
            # One over is bowled at a time.
            models.UniqueConstraint(
                fields=["innings"],
                condition=Q(ended_at__isnull=True),
                name="competition_over_one_open",
            ),
        ]

    def __str__(self) -> str:
        return f"Over {self.number} – {self.innings}"


class Substitution(models.Model):
    """
    One player off and one on, for football and kabaddi (P5-25, BR-38, BR-41).
    Who is on the field is replayed from the starters, these, and sendings-off
    (competition.subs.on_field), never stored. Re-entry is unlimited.
    """

    match = models.ForeignKey(Match, on_delete=models.CASCADE, related_name="substitutions")
    team = models.ForeignKey(Team, on_delete=models.PROTECT, related_name="+")
    player_off = models.ForeignKey(RosterEntry, on_delete=models.PROTECT, related_name="+")
    player_on = models.ForeignKey(RosterEntry, on_delete=models.PROTECT, related_name="+")
    # Required: "who was on the field at 30'?" needs it (filled in from the clock).
    minute = models.PositiveSmallIntegerField()
    added_minute = models.PositiveSmallIntegerField(default=0, db_default=0)  # P5-43, BR-58
    request_key = models.UUIDField(null=True, blank=True, unique=True, editable=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["match", "minute", "added_minute", "created_at", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(player_off=F("player_on")), name="competition_sub_two_players"
            ),
            models.CheckConstraint(
                condition=Q(minute__lte=200), name="competition_sub_minute_range"
            ),
            models.CheckConstraint(
                condition=Q(added_minute__lte=MAX_ADDED), name="competition_sub_added_range"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.player_on} on, {self.player_off} off – {self.match}"

    @property
    def when(self) -> str:
        return minute_text(self.minute, self.added_minute)
