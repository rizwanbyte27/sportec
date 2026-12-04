"""
PRD v1.10 (BR-18): football gets a "Penalty goal" event type, a goal from a
penalty kick during the match. It scores like a goal (+1, own side, scorer
optional) and counts towards the top scorer. Shoot-out kicks are not events:
they stay in the match's tiebreak score.

A new migration, not an edit to 0002: 0002 has already run in production.
Football's display order becomes Goal, Penalty goal, Own goal, Assist, Save,
Tackle, so the score buttons read in that order.
"""

from django.db import migrations

ORDER = ["GOAL", "PENALTY_GOAL", "OWN_GOAL", "ASSIST", "SAVE", "TACKLE"]
ORDER_BEFORE = ["GOAL", "OWN_GOAL", "ASSIST", "SAVE", "TACKLE"]


def _renumber(StatType, football, codes):
    for position, code in enumerate(codes):
        StatType.objects.filter(sport=football, code=code).update(display_order=position)


def add_penalty_goal(apps, schema_editor):
    Sport = apps.get_model("meet", "Sport")
    StatType = apps.get_model("meet", "StatType")
    football = Sport.objects.get(code="football")
    StatType.objects.update_or_create(
        sport=football,
        code="PENALTY_GOAL",
        defaults={
            "label": "Penalty goal",
            "effect_field": "SCORE",
            "effect_amount": 1,
            "effect_side": "OWN",
            "player_rule": "OPTIONAL",
            "value_min": 1,
            "value_max": 1,
        },
    )
    _renumber(StatType, football, ORDER)


def remove_penalty_goal(apps, schema_editor):
    """Reverse: only possible while no player event uses it (PROTECT)."""
    Sport = apps.get_model("meet", "Sport")
    StatType = apps.get_model("meet", "StatType")
    football = Sport.objects.get(code="football")
    StatType.objects.filter(sport=football, code="PENALTY_GOAL").delete()
    _renumber(StatType, football, ORDER_BEFORE)


class Migration(migrations.Migration):
    dependencies = [("meet", "0005_roster_override")]

    operations = [migrations.RunPython(add_penalty_goal, remove_penalty_goal)]
