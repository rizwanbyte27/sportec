"""
P5-29 (BR-45, PRD v1.15): a dot ball is a Runs ball worth 0, so the over's balls can
be counted. Data only: cricket's Runs stat type now allows 0 to 6. No column changes,
so the running site keeps working before and after this migration.
"""

from django.db import migrations


def allow_dot_ball(apps, schema_editor):
    StatType = apps.get_model("meet", "StatType")
    StatType.objects.filter(sport__code="cricket", code="BAT").update(value_min=0)


def back_to_one(apps, schema_editor):
    StatType = apps.get_model("meet", "StatType")
    PlayerEvent = apps.get_model("competition", "PlayerEvent")
    dots = PlayerEvent.objects.filter(stat_type__sport__code="cricket", stat_type__code="BAT", value=0)
    if dots.exists():
        # Never lose recorded balls silently.
        raise RuntimeError(f"{dots.count()} dot balls exist. Undo them first, then reverse.")
    StatType.objects.filter(sport__code="cricket", code="BAT").update(value_min=1)


class Migration(migrations.Migration):
    dependencies = [
        ("competition", "0012_extra_time"),
    ]

    operations = [
        migrations.RunPython(allow_dot_ball, back_to_one),
    ]
