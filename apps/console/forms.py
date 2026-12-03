"""Console forms: they validate input and render fields; services enforce rules and permissions."""

from django import forms
from django.db.models import Q

from apps.competition.models import Group, Stage
from apps.competition.services import stages_for
from apps.meet.models import Department, Format, Player, Team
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
    jersey_number = forms.IntegerField(required=False, min_value=0, max_value=999, label="Jersey")
    is_captain = forms.BooleanField(required=False, label="Captain")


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
