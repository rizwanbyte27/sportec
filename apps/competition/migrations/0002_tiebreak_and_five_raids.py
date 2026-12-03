"""
P5-08: the penalty columns become a generic decider score, shared by football's
penalty shoot-out and kabaddi's five raids each. "Extra time" leaves the
deciders (no sport in the rulebook uses it) and "Five raids each" joins them.
The columns are empty everywhere (no match has finished yet), so the rename
and the narrower choices lose nothing.
"""

from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [
        ("competition", "0001_initial"),
    ]

    operations = [
        migrations.RemoveConstraint(model_name="match", name="competition_match_penalties_pair"),
        migrations.RenameField("match", "home_penalties", "home_tiebreak"),
        migrations.RenameField("match", "away_penalties", "away_tiebreak"),
        migrations.AddConstraint(
            model_name="match",
            constraint=models.CheckConstraint(
                condition=Q(home_tiebreak__isnull=True, away_tiebreak__isnull=True)
                | Q(home_tiebreak__isnull=False, away_tiebreak__isnull=False),
                name="competition_match_tiebreak_pair",
            ),
        ),
        migrations.RemoveConstraint(model_name="match", name="competition_match_decided_by"),
        migrations.AlterField(
            model_name="match",
            name="decided_by",
            field=models.CharField(
                blank=True,
                choices=[
                    ("", "Normal time"),
                    ("PENALTIES", "Penalty shoot-out"),
                    ("FIVE_RAIDS", "Five raids each"),
                    ("SUPER_OVER", "Super over"),
                    ("ARMAGEDDON", "Armageddon game"),
                ],
                default="",
                max_length=10,
            ),
        ),
        migrations.AddConstraint(
            model_name="match",
            constraint=models.CheckConstraint(
                condition=Q(decided_by__in=["", "PENALTIES", "FIVE_RAIDS", "SUPER_OVER", "ARMAGEDDON"]),
                name="competition_match_decided_by",
            ),
        ),
    ]
