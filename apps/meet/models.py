"""
The "who and what" of the meet: sports and their rules, the kinds of player
events each sport records, the events (sport x gender x discipline, e.g.
Carrom Doubles (Women)), departments and the single row of public meet
information. Rules follow the Sportec 2026 rulebook (PRD v1.5).

Design: docs/DATABASE.md §3. Rules that fit in one row are enforced by the
database (CHECK / UNIQUE) as well as by forms and services, so they hold even
if application code has a bug.
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.urls import reverse


class Gender(models.TextChoices):
    MEN = "M", "Men"
    WOMEN = "F", "Women"


class Category(models.TextChoices):
    """Decides championship points (rulebook: outdoor 5/3, indoor 3/1)."""

    OUTDOOR = "OUTDOOR", "Outdoor"
    INDOOR = "INDOOR", "Indoor"


class Scoring(models.TextChoices):
    """How a sport's live score is kept (P5-19): decides which match screen it gets."""

    EVENTS = "EVENTS", "Player events (goals, points, runs)"
    SET_POINTS = "SET_POINTS", "Sets, won on points"
    SETS = "SETS", "Sets, each won outright (no points)"
    RESULT = "RESULT", "Result only"


SET_SCORING = (Scoring.SET_POINTS, Scoring.SETS)


class Clock(models.TextChoices):
    """P5-22: whether a sport's match page has a clock, and which way it runs."""

    NONE = "NONE", "No clock"
    UP = "UP", "Counts up (the referee ends a half)"
    DOWN = "DOWN", "Counts down from the half length"


BEST_OF_CHOICES = (1, 3, 5, 7)  # odd, so a match can never end level (BR-51)


class Sport(models.Model):
    """One of the 9 sports, with its group/league points rules (PRD BR-08)."""

    Scoring = Scoring
    Clock = Clock

    code = models.SlugField(max_length=20, unique=True, help_text="URL name, e.g. 'tug-of-war'.")
    name = models.CharField(max_length=40, unique=True)
    category = models.CharField(max_length=7, choices=Category.choices, default=Category.OUTDOOR)
    score_label = models.CharField(max_length=20, help_text="What the score counts: Goals, Runs…")
    allows_draw = models.BooleanField(default=False)
    win_points = models.PositiveSmallIntegerField(default=2)
    draw_points = models.PositiveSmallIntegerField(default=0)
    loss_points = models.PositiveSmallIntegerField(default=0)
    uses_wickets = models.BooleanField(default=False)
    scoring = models.CharField(
        max_length=10,
        choices=Scoring.choices,
        default=Scoring.RESULT,
        help_text="Seeded and read-only: the live scoring screens depend on it.",
    )
    clock = models.CharField(
        max_length=4,
        choices=Clock.choices,
        default=Clock.NONE,
        help_text="Seeded and read-only: the match clock depends on it.",
    )
    display_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["display_order", "name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(category__in=Category.values), name="meet_sport_category_valid"
            ),
            # A sport without draws can't award points for one.
            models.CheckConstraint(
                condition=Q(allows_draw=True) | Q(draw_points=0),
                name="meet_sport_draw_points_need_draws",
            ),
            # A win is never worth less than a draw, nor a draw less than a loss.
            models.CheckConstraint(
                condition=Q(win_points__gte=F("draw_points"), draw_points__gte=F("loss_points")),
                name="meet_sport_points_ordered",
            ),
            models.CheckConstraint(
                condition=Q(scoring__in=Scoring.values), name="meet_sport_scoring_valid"
            ),
            models.CheckConstraint(
                condition=Q(clock__in=Clock.values), name="meet_sport_clock_valid"
            ),
        ]

    def __str__(self) -> str:
        return self.name

    def get_absolute_url(self) -> str:
        return reverse("web:sport", args=[self.code])

    @property
    def uses_sets(self) -> bool:
        return self.scoring in SET_SCORING


# Choices live at module level: a model's inner `class Meta` can't see classes
# nested beside it (class bodies are not enclosing scopes), and Meta's
# constraints need them.
class EffectField(models.TextChoices):
    NONE = "NONE", "No effect (stat only)"
    SCORE = "SCORE", "Score"
    WICKETS = "WICKETS", "Wickets"


class EffectSide(models.TextChoices):
    OWN = "OWN", "Own team"
    OPPONENT = "OPPONENT", "Opponent"


class PlayerRule(models.TextChoices):
    REQUIRED = "REQUIRED", "Player required"
    OPTIONAL = "OPTIONAL", "Player optional"
    NONE = "NONE", "No player (team event)"


class StatType(models.Model):
    """
    A kind of player event in one sport, e.g. Football "Goal" or Cricket "Six"
    (PRD BR-18). It declares its own effect on the score, so the scoring code
    has no per-sport if/else: change = effect_amount x event value, applied to
    effect_field on the player's own team or the opponent (DATABASE.md §1).
    """

    EffectField = EffectField  # aliases, so callers can write StatType.EffectField.SCORE
    EffectSide = EffectSide
    PlayerRule = PlayerRule

    sport = models.ForeignKey(Sport, on_delete=models.PROTECT, related_name="stat_types")
    code = models.CharField(max_length=20)
    label = models.CharField(max_length=40)
    effect_field = models.CharField(
        max_length=10, choices=EffectField.choices, default=EffectField.NONE
    )
    effect_amount = models.PositiveSmallIntegerField(default=0)
    effect_side = models.CharField(
        max_length=10, choices=EffectSide.choices, default=EffectSide.OWN
    )
    player_rule = models.CharField(
        max_length=10, choices=PlayerRule.choices, default=PlayerRule.REQUIRED
    )
    value_min = models.PositiveSmallIntegerField(default=1)
    value_max = models.PositiveSmallIntegerField(default=1)
    display_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sport", "display_order"]
        constraints = [
            models.UniqueConstraint(fields=["sport", "code"], name="meet_stattype_unique_code"),
            models.CheckConstraint(
                condition=Q(effect_field__in=EffectField.values), name="meet_stattype_field_valid"
            ),
            models.CheckConstraint(
                condition=Q(effect_side__in=EffectSide.values), name="meet_stattype_side_valid"
            ),
            models.CheckConstraint(
                condition=Q(player_rule__in=PlayerRule.values), name="meet_stattype_rule_valid"
            ),
            # No effect <=> amount 0; an effect moves the score by 1-6 (a six is the most).
            models.CheckConstraint(
                condition=(Q(effect_field="NONE") & Q(effect_amount=0))
                | (~Q(effect_field="NONE") & Q(effect_amount__gte=1, effect_amount__lte=6)),
                name="meet_stattype_effect_amount",
            ),
            models.CheckConstraint(
                condition=Q(value_min__lte=F("value_max"), value_max__lte=999),
                name="meet_stattype_value_range",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.sport.name}: {self.label}"

    @property
    def changes_score(self) -> bool:
        return self.effect_field != self.EffectField.NONE


class EntryKind(models.TextChoices):
    """What one entry in the event is (PRD BR-24)."""

    TEAM = "TEAM", "Team"
    SINGLES = "SINGLES", "Singles (one player)"
    DOUBLES = "DOUBLES", "Doubles (a pair)"


class Format(models.TextChoices):
    """How the event is decided (PRD BR-26)."""

    GROUPS_KNOCKOUT = "GROUPS_KNOCKOUT", "Groups, then knockouts"
    LEAGUE = "LEAGUE", "League (everyone plays everyone; table decides)"
    KNOCKOUT = "KNOCKOUT", "Knockout only"


class Event(models.Model):
    """
    A competition: one sport, one gender, optionally one discipline,
    e.g. "Cricket (Women)" or "Carrom Doubles (Men)". 18 are seeded.
    """

    sport = models.ForeignKey(Sport, on_delete=models.PROTECT, related_name="events")
    gender = models.CharField(max_length=1, choices=Gender.choices)
    discipline = models.CharField(
        max_length=20, blank=True, help_text="Only when a sport has several, e.g. 'Doubles'."
    )
    entry_kind = models.CharField(max_length=7, choices=EntryKind.choices, default=EntryKind.TEAM)
    format = models.CharField(max_length=15, choices=Format.choices, default=Format.GROUPS_KNOCKOUT)
    squad_min = models.PositiveSmallIntegerField(
        default=1, help_text="Fewest players an entry needs to play (e.g. 9 in football)."
    )
    squad_max = models.PositiveSmallIntegerField(
        default=1, help_text="Most players on an entry's roster, subs included (e.g. 9 + 4 = 13)."
    )
    max_entries_per_department = models.PositiveSmallIntegerField(
        default=1, help_text="1 for team events; more for singles/doubles (PRD BR-01)."
    )
    is_active = models.BooleanField(
        default=True, help_text="Untick if this event is not being held this year."
    )
    qualifiers_per_group = models.PositiveSmallIntegerField(
        default=2, help_text="Entries per group that reach the knockouts (PRD BR-11)."
    )
    # P5-19, BR-34: copied into a match when it starts, so a change here only
    # affects matches that haven't started.
    best_of = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Set sports only: the match is best of this many sets (1, 3, 5 or 7).",
    )
    set_target = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Optional hint shown while a set is played, e.g. 15 (not enforced).",
    )
    # P5-22: minutes per half for sports with a clock. Kabaddi can't start without it
    # (never guessed); in football it only numbers the second half's minutes.
    half_minutes = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="Football and kabaddi: minutes per half (1–60)."
    )
    # P5-21: cricket only; a match can't start until it is set (never guessed).
    overs_per_innings = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="Cricket only: overs per innings (1–50)."
    )
    # P5-26 (BR-45): empty = no limit; copied at Start (BR-34).
    max_overs_per_bowler = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Cricket only: most overs one bowler may bowl in an innings; empty = no "
        "limit. The usual rule is overs ÷ 5, rounded up (5 overs → 1, 10 overs → 2).",
    )

    class Meta:
        ordering = ["sport__display_order", "discipline", "-gender"]  # Men before Women
        constraints = [
            models.UniqueConstraint(
                fields=["sport", "gender", "discipline"], name="meet_event_unique"
            ),
            models.CheckConstraint(condition=Q(gender__in=Gender.values), name="meet_event_gender"),
            models.CheckConstraint(
                condition=Q(entry_kind__in=EntryKind.values), name="meet_event_entry_kind"
            ),
            models.CheckConstraint(condition=Q(format__in=Format.values), name="meet_event_format"),
            models.CheckConstraint(
                condition=Q(qualifiers_per_group__in=[1, 2]), name="meet_event_qualifiers"
            ),
            # BR-51: an odd number of sets, so a match can never end level.
            models.CheckConstraint(
                condition=Q(best_of__isnull=True) | Q(best_of__in=BEST_OF_CHOICES),
                name="meet_event_best_of",
            ),
            models.CheckConstraint(
                condition=Q(set_target__isnull=True) | Q(set_target__gte=1, set_target__lte=99),
                name="meet_event_set_target",
            ),
            models.CheckConstraint(
                condition=Q(overs_per_innings__isnull=True)
                | Q(overs_per_innings__gte=1, overs_per_innings__lte=50),
                name="meet_event_overs_per_innings",
            ),
            models.CheckConstraint(
                condition=Q(max_overs_per_bowler__isnull=True)
                | Q(max_overs_per_bowler__gte=1, max_overs_per_bowler__lte=50),
                name="meet_event_max_overs_per_bowler",
            ),
            models.CheckConstraint(
                condition=Q(half_minutes__isnull=True)
                | Q(half_minutes__gte=1, half_minutes__lte=60),
                name="meet_event_half_minutes",
            ),
            # Squad size must match what an entry is: 1 player, 2 players, or a team.
            models.CheckConstraint(
                condition=(Q(entry_kind="SINGLES") & Q(squad_min=1, squad_max=1))
                | (Q(entry_kind="DOUBLES") & Q(squad_min=2, squad_max=2))
                | (Q(entry_kind="TEAM") & Q(squad_min__gte=2, squad_max__gte=F("squad_min"))),
                name="meet_event_squad_size",
            ),
            # A department fields one team; several entries only in singles/doubles.
            models.CheckConstraint(
                condition=Q(max_entries_per_department__gte=1)
                & (~Q(entry_kind="TEAM") | Q(max_entries_per_department=1)),
                name="meet_event_entries_per_department",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.short_name} ({self.get_gender_display()})"

    def get_absolute_url(self) -> str:
        """The public event page. Only sports with several events per gender (carrom)
        need the discipline in the URL to tell them apart (API_SPEC §3)."""
        parts = [self.sport.code, self.gender_slug]
        if self.discipline:
            return reverse("web:event_discipline", args=[*parts, self.discipline.lower()])
        return reverse("web:event", args=parts)

    def clean(self):
        """
        Which sport a setting belongs to needs the Sport row, which a CHECK can't
        read; the Django admin runs this for every save (P7-02 gap).
        """
        super().clean()
        if self.sport_id is None:
            return
        errors = {}
        if self.sport.uses_sets and self.best_of is None:
            errors["best_of"] = f"{self.sport} needs the number of sets (1, 3, 5 or 7)."
        if not self.sport.uses_sets and self.best_of is not None:
            errors["best_of"] = f"{self.sport} is not played in sets: leave this empty."
        if self.set_target is not None and self.sport.scoring != Scoring.SET_POINTS:
            errors["set_target"] = f"{self.sport} has no points within a set: leave this empty."
        if self.half_minutes is not None and self.sport.clock == Clock.NONE:
            errors["half_minutes"] = f"{self.sport} has no match clock: leave this empty."
        if self.overs_per_innings is not None and not self.sport.uses_wickets:
            errors["overs_per_innings"] = f"{self.sport} has no overs: leave this empty."
        limit = self.max_overs_per_bowler
        if limit is not None and not self.sport.uses_wickets:
            errors["max_overs_per_bowler"] = f"{self.sport} has no overs: leave this empty."
        elif limit is not None and self.overs_per_innings is not None:
            # P5-26: the limit must let an innings be bowled out by the players on the field.
            if limit > self.overs_per_innings:
                errors["max_overs_per_bowler"] = (
                    f"More than the {self.overs_per_innings} overs in an innings."
                )
            elif self.squad_min and limit * self.squad_min < self.overs_per_innings:
                errors["max_overs_per_bowler"] = (
                    f"Too low: {self.squad_min} players × {limit} can't bowl "
                    f"{self.overs_per_innings} overs."
                )
        if errors:
            raise ValidationError(errors)

    @property
    def short_name(self) -> str:
        """'Carrom Doubles': the event without its category, for lists already split by it."""
        return f"{self.sport.name} {self.discipline}".strip()

    @property
    def gender_slug(self) -> str:
        """URL part used by /events/<sport>/<men|women>/ (API_SPEC §3)."""
        return "men" if self.gender == Gender.MEN else "women"


short_code_validator = RegexValidator(
    r"^[A-Z0-9]{2,8}$", "Use 2–8 capital letters or digits, e.g. COMP or EXTC."
)


class Department(models.Model):
    """A college department that fields teams, e.g. Computer (COMP)."""

    name = models.CharField(max_length=80)
    short_code = models.CharField(max_length=8, validators=[short_code_validator])

    class Meta:
        ordering = ["name"]
        constraints = [
            # "Computer" and "computer" are the same department.
            models.UniqueConstraint(Lower("name"), name="meet_department_name_ci_unique"),
            models.UniqueConstraint(fields=["short_code"], name="meet_department_code_unique"),
            models.CheckConstraint(
                condition=Q(short_code__regex=r"^[A-Z0-9]{2,8}$"),
                name="meet_department_code_format",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.short_code})"


class MeetInfo(models.Model):
    """
    The single row of public meet details and championship points (PRD FR-29,
    FR-31, BR-09). Rulebook: winner/runner-up only, by sport category; there is
    no 3rd-place match. CHECK (id = 1) makes a second row impossible.
    """

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    name = models.CharField(max_length=80, default="Sportec 2027")
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    venue = models.CharField(max_length=120, blank=True)
    rules = models.TextField(blank=True)
    prizes = models.TextField(blank=True)
    contacts = models.TextField(blank=True)
    outdoor_winner_points = models.PositiveSmallIntegerField(default=5)
    outdoor_runner_up_points = models.PositiveSmallIntegerField(default=3)
    indoor_winner_points = models.PositiveSmallIntegerField(default=3)
    indoor_runner_up_points = models.PositiveSmallIntegerField(default=1)

    class Meta:
        verbose_name = "meet info"
        verbose_name_plural = "meet info"
        constraints = [
            models.CheckConstraint(condition=Q(id=1), name="meet_meetinfo_single_row"),
            # Winning is never worth less than finishing runner-up.
            models.CheckConstraint(
                condition=Q(
                    outdoor_winner_points__gte=F("outdoor_runner_up_points"),
                    indoor_winner_points__gte=F("indoor_runner_up_points"),
                ),
                name="meet_meetinfo_points_ordered",
            ),
            models.CheckConstraint(
                condition=Q(end_date__isnull=True)
                | Q(start_date__isnull=True)
                | Q(end_date__gte=F("start_date")),
                name="meet_meetinfo_dates_ordered",
            ),
        ]

    def __str__(self) -> str:
        return self.name

    @classmethod
    def load(cls) -> MeetInfo:
        """Return the single row (the seed migration creates it)."""
        return cls.objects.get(pk=1)

    def points_for(self, category: str) -> tuple[int, int]:
        """(winner, runner-up) championship points for a sport category."""
        if category == Category.INDOOR:
            return self.indoor_winner_points, self.indoor_runner_up_points
        return self.outdoor_winner_points, self.outdoor_runner_up_points


# ── Entries, players and rosters (P5-03) ─────────────────────────────────────


class Team(models.Model):
    """
    One entry in an event: a department's squad, pair or single player
    (PRD §6 "Team (entry)"). Team events allow one per department; singles and
    doubles allow up to event.max_entries_per_department, numbered 1, 2, 3…
    (BR-01). Group membership is added by the competition app in Sprint 3.
    """

    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="teams")
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="teams")
    entry_number = models.PositiveSmallIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["event", "department__short_code", "entry_number"]
        verbose_name = "team (entry)"
        verbose_name_plural = "teams (entries)"
        constraints = [
            # BR-01 backstop: the same department can't hold the same entry number
            # twice in one event, even if two admins click "add" at once.
            models.UniqueConstraint(
                fields=["event", "department", "entry_number"], name="meet_team_unique_entry"
            ),
            models.CheckConstraint(condition=Q(entry_number__gte=1), name="meet_team_entry_number"),
        ]

    def __str__(self) -> str:
        return f"{self.label} – {self.event}"

    def get_absolute_url(self) -> str:
        return reverse("web:team", args=[self.pk])

    def clean(self):
        from apps.meet.rules import check_team  # local import: rules imports models

        check_team(self)

    @property
    def label(self) -> str:
        """'COMP' in team events; 'COMP 2' when a department has several entries."""
        if self.event.max_entries_per_department > 1:
            return f"{self.department.short_code} {self.entry_number}"
        return self.department.short_code


class Year(models.TextChoices):
    FE = "FE", "First year"
    SE = "SE", "Second year"
    TE = "TE", "Third year"
    BE = "BE", "Final year"


roll_number_validator = RegexValidator(
    r"^[A-Z0-9/-]{3,20}$", "Use 3–20 capital letters, digits, '/' or '-'."
)


class Player(models.Model):
    """
    A student, created once and reused across events (BR-17). The roll number
    is unique across the college (BR-13). Rulebook eligibility (active ERP, no
    year-drop; carry-on students show a fee receipt) is confirmed by an admin
    before the player can join any roster (BR-25).
    """

    full_name = models.CharField(max_length=120)
    roll_number = models.CharField(max_length=20, validators=[roll_number_validator])
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="players")
    gender = models.CharField(max_length=1, choices=Gender.choices)
    year = models.CharField(max_length=2, choices=Year.choices)
    eligibility_confirmed = models.BooleanField(
        default=False, help_text="Active ERP checked and not a year-drop student (rulebook)."
    )
    eligibility_confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    eligibility_confirmed_at = models.DateTimeField(null=True, blank=True)
    # BR-56 (P5-34): how a scanned ID card left the player, e.g. "Confirmed by ID scan"
    # or "Card is for 2025-2026", so a College Admin sees why one still needs checking.
    eligibility_note = models.CharField(max_length=160, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["full_name"]
        constraints = [
            models.UniqueConstraint(fields=["roll_number"], name="meet_player_roll_unique"),
            # Stored in capitals, so "21ce1015" and "21CE1015" can't both exist.
            models.CheckConstraint(
                condition=Q(roll_number__regex=r"^[A-Z0-9/-]{3,20}$"),
                name="meet_player_roll_format",
            ),
            models.CheckConstraint(
                condition=Q(gender__in=Gender.values), name="meet_player_gender"
            ),
            models.CheckConstraint(condition=Q(year__in=Year.values), name="meet_player_year"),
            # A confirmed player always records when it was confirmed.
            models.CheckConstraint(
                condition=Q(eligibility_confirmed=False)
                | Q(eligibility_confirmed_at__isnull=False),
                name="meet_player_eligibility_dated",
            ),
        ]
        indexes = [
            # Admin search by name prefix (DATABASE.md §6).
            models.Index(
                fields=["full_name"],
                name="meet_player_name_prefix",
                opclasses=["varchar_pattern_ops"],
            ),
        ]

    def __str__(self) -> str:
        return f"{self.full_name} ({self.roll_number})"

    def save(self, *args, **kwargs):
        self.roll_number = self.roll_number.strip().upper()
        super().save(*args, **kwargs)

    def clean(self):
        if self.pk is not None:
            from apps.meet.rules import check_player_change  # local import: rules imports models

            check_player_change(self)


class RosterEntry(models.Model):
    """
    "This player plays for this entry." Business rules BR-02..05 and BR-24..25
    live in apps.meet.rules.check_roster_entry(), called by clean() (admin,
    forms) and by the services, so every path checks the same rules. The
    constraints below are the database's backstop (DATABASE.md §3).
    """

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="roster")
    player = models.ForeignKey(Player, on_delete=models.PROTECT, related_name="roster_entries")
    # Deliberate copy of team.event: lets PostgreSQL enforce BR-04 with a plain
    # UNIQUE (event, player). Always set from the team in save(), never by users.
    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="+", editable=False)
    jersey_number = models.PositiveSmallIntegerField(null=True, blank=True)
    is_captain = models.BooleanField(default=False)
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["team", "jersey_number", "player__full_name"]
        verbose_name_plural = "roster entries"
        constraints = [
            # BR-04: one entry per player per event.
            models.UniqueConstraint(
                fields=["event", "player"], name="meet_roster_one_entry_per_event"
            ),
            # BR-05: unique jersey within an entry (NULLs may repeat).
            models.UniqueConstraint(
                fields=["team", "jersey_number"], name="meet_roster_jersey_unique"
            ),
            # One captain per entry.
            models.UniqueConstraint(
                fields=["team"], condition=Q(is_captain=True), name="meet_roster_one_captain"
            ),
            models.CheckConstraint(
                condition=Q(jersey_number__isnull=True) | Q(jersey_number__lte=999),
                name="meet_roster_jersey_range",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.player.full_name} – {self.team}"

    def save(self, *args, **kwargs):
        self.event_id = self.team.event_id  # keep the BR-04 copy correct on every save
        super().save(*args, **kwargs)

    def clean(self):
        from apps.meet.rules import check_roster_entry  # local import: rules imports models

        check_roster_entry(self)


class RosterChange(models.TextChoices):
    ADDED = "ADDED", "Added"
    REMOVED = "REMOVED", "Removed"


class RosterOverride(models.Model):
    """
    BR-16: a College Admin's change to the roster of a completed event, kept
    for good. Rosters decide medals (BR-14), so a late change is worth a
    permanent who, when and why; a removal leaves no roster row behind.
    """

    Action = RosterChange

    team = models.ForeignKey(Team, on_delete=models.PROTECT, related_name="roster_overrides")
    player = models.ForeignKey(Player, on_delete=models.PROTECT, related_name="roster_overrides")
    action = models.CharField(max_length=7, choices=RosterChange.choices)
    reason = models.CharField(max_length=200)
    made_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    made_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-made_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(action__in=RosterChange.values), name="meet_rosteroverride_action"
            ),
            models.CheckConstraint(condition=~Q(reason=""), name="meet_rosteroverride_reason"),
        ]

    def __str__(self) -> str:
        return f"{self.get_action_display()} {self.player.full_name} – {self.team}"
