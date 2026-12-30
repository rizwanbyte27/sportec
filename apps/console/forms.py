"""Console forms: they validate input and render fields; services enforce rules and permissions."""

import json

from django import forms
from django.db.models import Q

from apps.accounts.models import User
from apps.accounts.services import assignable_admins
from apps.competition import results
from apps.competition.models import Group, Match, Stage
from apps.competition.services import ordinal, stages_for
from apps.meet.models import Department, Format, Gender, Player, Team
from apps.meet.services import PLAYER_FIELDS


class DepartmentForm(forms.ModelForm):
    class Meta:
        model = Department
        fields = ("name", "short_code")
        help_texts = {"short_code": "2–8 capital letters or digits, e.g. COMP."}

    def clean_short_code(self):
        return self.cleaned_data["short_code"].strip().upper()


class PlayerForm(forms.ModelForm):
    class Meta:
        model = Player
        fields = PLAYER_FIELDS

    def clean_roll_number(self):
        # Upper-case before the model's capitals-only validator runs (BR-13).
        return self.cleaned_data["roll_number"].strip().upper()


class PlayerImportForm(forms.Form):
    """FR-50: rows copied from a spreadsheet (P5-33)."""

    rows = forms.CharField(
        label="Rows from your spreadsheet",
        max_length=100_000,
        strip=False,
        widget=forms.Textarea(
            attrs={"rows": 10, "spellcheck": "false", "autocomplete": "off", "class": "font-mono"}
        ),
        help_text=(
            "Columns in this order: <b>Name, Roll number, Department, Gender, Year</b>. "
            "Gender M or F; Year FE, SE, TE or BE. A header row is fine."
        ),
    )


def _short_text(value, longest: int) -> bool:
    return isinstance(value, str) and len(value) <= longest


class PlayerScanForm(forms.Form):
    """FR-51 (P5-34): the cards a phone has read so far, as text (never a photo)."""

    gender = forms.ChoiceField(
        choices=Gender.choices,
        widget=forms.RadioSelect(attrs={"class": "sr-only"}),
        label="These cards are for",
    )
    cards = forms.CharField(widget=forms.HiddenInput, max_length=150_000)

    def clean_cards(self) -> list[dict]:
        try:
            cards = json.loads(self.cleaned_data["cards"])
        except ValueError:
            raise forms.ValidationError(
                "The scanned cards couldn't be read. Start again."
            ) from None
        if not isinstance(cards, list) or not all(
            isinstance(card, dict)
            and isinstance(card.get("text"), str)
            and isinstance(card.get("barcode"), str)
            and len(card["text"]) <= 2000  # several reads of the four lines
            and len(card["barcode"]) <= 40
            and _short_text(card.get("name", ""), 120)
            and _short_text(card.get("department", ""), 10)
            for card in cards
        ):
            raise forms.ValidationError("The scanned cards couldn't be read. Start again.")
        return cards


class PlayerSearchForm(forms.Form):
    q = forms.CharField(
        required=False,
        label="Name or roll number",
        widget=forms.TextInput(attrs={"type": "search"}),
    )
    department = forms.ModelChoiceField(
        Department.objects.all(), required=False, empty_label="All departments"
    )


class AddTeamForm(forms.Form):
    department = forms.ModelChoiceField(Department.objects.all(), empty_label="Pick a department")


class AddToRosterForm(forms.Form):
    """One row of the roster editor's search results (BR-05 jersey, one captain per entry)."""

    player = forms.ModelChoiceField(Player.objects.all(), widget=forms.HiddenInput)
    jersey_number = forms.IntegerField(
        required=False,
        min_value=0,
        max_value=999,
        label="Jersey",
        widget=forms.NumberInput(
            attrs={"placeholder": "Jersey"}
        ),  # its label is for screen readers
    )
    is_captain = forms.BooleanField(required=False, label="Captain")
    reason = forms.CharField(
        required=False,
        max_length=200,
        label="Reason for the change",
        help_text="The event is completed: this change is recorded with your name.",
    )


class EditRosterEntryForm(forms.Form):
    """P5-42: the jersey and captain of a player already on the roster."""

    jersey_number = forms.IntegerField(required=False, min_value=0, max_value=999, label="Jersey")
    is_captain = forms.BooleanField(required=False, label="Captain")


class EventAdminsForm(forms.Form):
    """FR-48: the Sport Admins of one event."""

    admins = forms.ModelMultipleChoiceField(
        User.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label="Sport Admins",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["admins"].queryset = assignable_admins()
        self.fields["admins"].label_from_instance = lambda user: user.full_name


# ── Competition (P5-07) ──────────────────────────────────────────────────────

DATETIME_LOCAL = "%Y-%m-%dT%H:%M"  # what <input type="datetime-local"> sends


def _datetime_field(**kwargs):
    return forms.DateTimeField(
        required=False,
        input_formats=[DATETIME_LOCAL],
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format=DATETIME_LOCAL),
        help_text="Indian time. Leave empty if not fixed yet.",
        **kwargs,
    )


class GroupForm(forms.Form):
    name = forms.CharField(max_length=10, label="Group name", help_text="e.g. A")


class GroupEntriesForm(forms.Form):
    teams = forms.ModelMultipleChoiceField(
        Team.objects.none(), required=False, widget=forms.CheckboxSelectMultiple, label="Entries"
    )

    def __init__(self, *args, group, **kwargs):
        super().__init__(*args, **kwargs)
        # This group's entries plus those in no group yet.
        self.fields["teams"].queryset = (
            group.event.teams.select_related("department")
            .filter(Q(group_entry__isnull=True) | Q(group_entry__group=group))
            .order_by("department__short_code", "entry_number")
        )
        self.fields["teams"].label_from_instance = lambda team: team.label
        if not self.is_bound:
            self.initial["teams"] = [e.team_id for e in group.entries.all()]


class DeciderForm(forms.Form):
    """BR-28: the place each level entry took in the decider (1st, 2nd…)."""

    def __init__(self, *args, rows, **kwargs):
        super().__init__(*args, **kwargs)
        self.teams = [row.team for row in rows]
        places = [("", "Pick"), *((n, ordinal(n)) for n in range(1, len(rows) + 1))]
        settled = all(row.decider_rank for row in rows)
        for position, row in enumerate(rows, start=1):
            self.fields[f"rank_{row.team.pk}"] = forms.TypedChoiceField(
                choices=places,
                coerce=int,
                label=row.team.label,
                initial=position if settled else None,  # rows are already in decider order
            )

    def clean(self):
        ranks = [self.cleaned_data.get(f"rank_{team.pk}") for team in self.teams]
        if None not in ranks and len(set(ranks)) != len(ranks):
            raise forms.ValidationError("Give each entry a different place.")
        return self.cleaned_data

    def ordered_teams(self) -> list[Team]:
        return sorted(self.teams, key=lambda team: self.cleaned_data[f"rank_{team.pk}"])


class MatchForm(forms.Form):
    stage = forms.ChoiceField()
    group = forms.ModelChoiceField(
        Group.objects.none(), required=False, empty_label="—", help_text="Group stage only."
    )
    home_team = forms.ModelChoiceField(Team.objects.none(), label="Home", empty_label="Pick")
    away_team = forms.ModelChoiceField(Team.objects.none(), label="Away", empty_label="Pick")
    scheduled_at = _datetime_field(label="Date and time")
    venue = forms.CharField(max_length=80, required=False)

    def __init__(self, *args, event, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["stage"].choices = [(s, Stage(s).label) for s in stages_for(event)]
        teams = event.teams.select_related("department").order_by(
            "department__short_code", "entry_number"
        )
        for name in ("home_team", "away_team"):
            self.fields[name].queryset = teams
            self.fields[name].label_from_instance = lambda team: team.label
        if event.format == Format.GROUPS_KNOCKOUT:
            self.fields["group"].queryset = event.groups.all()
            self.fields["group"].label_from_instance = lambda group: f"Group {group.name}"
        else:
            del self.fields["group"]


class RescheduleForm(forms.Form):
    scheduled_at = _datetime_field(label="Date and time")
    venue = forms.CharField(max_length=80, required=False)


class ResultForm(forms.Form):
    """
    FR-28: correct a completed, played match. Which fields appear follows the
    sport: event-scored sports show their score read-only (BR-20), a scored
    decider adds its two scores, a picked decider adds the winner choice.
    """

    MAX_SCORE = 999  # far above any real score; the column stops at 32767

    home_score = forms.IntegerField(min_value=0, max_value=MAX_SCORE)
    away_score = forms.IntegerField(min_value=0, max_value=MAX_SCORE)

    def __init__(self, *args, match, **kwargs):
        super().__init__(*args, **kwargs)
        home, away = match.home_team.label, match.away_team.label
        label = match.event.sport.score_label
        self.fields["home_score"].label = f"{home} {label.lower()}"
        self.fields["away_score"].label = f"{away} {label.lower()}"
        self.initial.update(home_score=match.home_score, away_score=match.away_score)
        if results.scores_by_events(match.event.sport):
            for name in ("home_score", "away_score"):
                self.fields[name].disabled = True  # bound data ignored: the stored score stays
                self.fields[name].help_text = "Changed through the player events."

        decider = results.decider_for(match)
        if decider in results.SCORED_DECIDERS:
            what = Match.DecidedBy(decider).label
            for side, team in (("home", home), ("away", away)):
                self.fields[f"{side}_tiebreak"] = forms.IntegerField(
                    min_value=0,
                    max_value=self.MAX_SCORE,
                    required=False,
                    label=f"{team} ({what.lower()})",
                )
                self.initial[f"{side}_tiebreak"] = getattr(match, f"{side}_tiebreak")
        elif decider:
            what = Match.DecidedBy(decider).label.lower()
            self.fields["winner"] = forms.TypedChoiceField(
                choices=[(match.home_team.pk, home), (match.away_team.pk, away)],
                coerce=int,
                required=False,
                widget=forms.RadioSelect,
                label=f"Winner of the {what}",
                help_text="Only when the score is level.",
            )
            self.initial["winner"] = match.winner_id if match.decided_by == decider else None
