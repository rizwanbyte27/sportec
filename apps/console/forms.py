"""Console forms: they validate input and render fields; services enforce rules and permissions."""

from django import forms

from apps.meet.models import Department, Player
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
