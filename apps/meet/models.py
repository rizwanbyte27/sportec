"""
The "who and what" of the meet: sports and their rules, the kinds of player
events each sport records, the 16 events (sport x gender), departments and
the single row of public meet information.

Design: docs/DATABASE.md §3. Rules that fit in one row are enforced by the
database (CHECK / UNIQUE) as well as by forms and services, so they hold even
if application code has a bug.
"""

from django.core.validators import RegexValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower


class Gender(models.TextChoices):
    MEN = "M", "Men"
    WOMEN = "F", "Women"


class Sport(models.Model):
    """One of the 8 sports, with its group-stage points rules (PRD BR-08)."""

    code = models.SlugField(max_length=20, unique=True, help_text="URL name, e.g. 'tug-of-war'.")
    name = models.CharField(max_length=40, unique=True)
    score_label = models.CharField(max_length=20, help_text="What the score counts: Goals, Runs…")
    allows_draw = models.BooleanField(default=False)
    win_points = models.PositiveSmallIntegerField(default=2)
    draw_points = models.PositiveSmallIntegerField(default=0)
    loss_points = models.PositiveSmallIntegerField(default=0)
    uses_wickets = models.BooleanField(default=False)
    has_penalty_shootout = models.BooleanField(default=False)
    display_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["display_order", "name"]
        constraints = [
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
        ]

    def __str__(self) -> str:
        return self.name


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


class Event(models.Model):
    """A competition: one sport for one gender, e.g. Cricket (Women). Up to 16."""

    sport = models.ForeignKey(Sport, on_delete=models.PROTECT, related_name="events")
    gender = models.CharField(max_length=1, choices=Gender.choices)
    is_active = models.BooleanField(
        default=True, help_text="Untick if this event is not being held this year."
    )
    qualifiers_per_group = models.PositiveSmallIntegerField(
        default=2, help_text="Teams per group that reach the knockouts (PRD BR-11)."
    )

    class Meta:
        ordering = ["sport__display_order", "-gender"]  # "M" before "F": Men, then Women
        constraints = [
            models.UniqueConstraint(fields=["sport", "gender"], name="meet_event_one_per_gender"),
            models.CheckConstraint(condition=Q(gender__in=Gender.values), name="meet_event_gender"),
            models.CheckConstraint(
                condition=Q(qualifiers_per_group__in=[1, 2]), name="meet_event_qualifiers"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.sport.name} ({self.get_gender_display()})"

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
    The single row of public meet details and championship placement points
    (PRD FR-29, FR-31, BR-09). CHECK (id = 1) makes a second row impossible.
    """

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    name = models.CharField(max_length=80, default="Sportec 2027")
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    venue = models.CharField(max_length=120, blank=True)
    rules = models.TextField(blank=True)
    prizes = models.TextField(blank=True)
    contacts = models.TextField(blank=True)
    points_first = models.PositiveSmallIntegerField(default=10)
    points_second = models.PositiveSmallIntegerField(default=7)
    points_third = models.PositiveSmallIntegerField(default=5)
    points_fourth = models.PositiveSmallIntegerField(default=3)

    class Meta:
        verbose_name = "meet info"
        verbose_name_plural = "meet info"
        constraints = [
            models.CheckConstraint(condition=Q(id=1), name="meet_meetinfo_single_row"),
            models.CheckConstraint(
                condition=Q(
                    points_first__gte=F("points_second"),
                    points_second__gte=F("points_third"),
                    points_third__gte=F("points_fourth"),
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
