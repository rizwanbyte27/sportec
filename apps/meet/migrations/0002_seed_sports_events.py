"""
Seed data (DATABASE.md §8, migration 3): the 9 sports with their points rules
(PRD BR-08), every sport's stat types (BR-18), the 16 events (sport x gender:
football is men only, throwball women only), the 8 departments and the single
MeetInfo row. Source: the meet organiser's list, 2026-12-03.

Data migrations use apps.get_model(), never a direct import of apps.meet.models:
the historical model matches the schema *at this point in the migration
history*, so this file keeps working after the real models change.

update_or_create makes the migration safe to re-run against a database that
already has some of these rows.
"""

from django.db import migrations

# code, name, score_label, allows_draw, win, draw, loss, uses_wickets, penalties
SPORTS = [
    ("football", "Football", "Goals", True, 3, 1, 0, False, True),
    ("cricket", "Cricket", "Runs", True, 2, 1, 0, True, False),
    ("kabaddi", "Kabaddi", "Points", True, 2, 1, 0, False, False),
    ("volleyball", "Volleyball", "Sets", False, 2, 0, 0, False, False),
    ("throwball", "Throwball", "Points", False, 2, 0, 0, False, False),
    ("tug-of-war", "Tug of War", "Pulls", True, 2, 1, 0, False, False),
    ("chess", "Chess", "Points", True, 2, 1, 0, False, False),
    ("carrom", "Carrom", "Points", True, 2, 1, 0, False, False),
    ("table-tennis", "Table Tennis", "Games", False, 2, 0, 0, False, False),
]

# Which genders play each sport. "Both" means separate men's and women's
# events, never mixed teams.
GENDERS = {
    "football": ["M"],
    "throwball": ["F"],
}
BOTH = ["M", "F"]

# name, short code
DEPARTMENTS = [
    ("Computer Engineering", "COMP"),
    ("Artificial Intelligence & Data Science", "AIDS"),
    ("Electronics & Telecommunication Engineering", "EXTC"),
    ("Electronics Engineering", "ELEC"),
    ("Mechanical Engineering", "MECH"),
    ("Mechatronics Engineering", "MCT"),
    ("Information Technology", "IT"),
    ("Civil Engineering", "CIVIL"),
]

# Per sport: (code, label, effect_field, effect_amount, effect_side, player_rule, value_min, value_max)
# Mirrors the seed table in DATABASE.md §3 (meet_stattype).
STAT_TYPES = {
    "football": [
        ("GOAL", "Goal", "SCORE", 1, "OWN", "OPTIONAL", 1, 1),
        ("OWN_GOAL", "Own goal", "SCORE", 1, "OPPONENT", "OPTIONAL", 1, 1),
        ("ASSIST", "Assist", "NONE", 0, "OWN", "REQUIRED", 1, 1),
        ("SAVE", "Save", "NONE", 0, "OWN", "REQUIRED", 1, 1),
        ("TACKLE", "Tackle", "NONE", 0, "OWN", "REQUIRED", 1, 1),
    ],
    "cricket": [
        ("FOUR", "Four", "SCORE", 4, "OWN", "OPTIONAL", 1, 1),
        ("SIX", "Six", "SCORE", 6, "OWN", "OPTIONAL", 1, 1),
        ("WICKET", "Wicket", "WICKETS", 1, "OPPONENT", "OPTIONAL", 1, 1),
        ("TEAM_RUNS", "Team runs", "SCORE", 1, "OWN", "NONE", 1, 3),
        ("EXTRA", "Extra", "SCORE", 1, "OWN", "NONE", 1, 1),
        ("RUNS", "Batter's runs", "NONE", 0, "OWN", "REQUIRED", 0, 999),
    ],
    "kabaddi": [
        ("RAID_POINT", "Raid point", "SCORE", 1, "OWN", "OPTIONAL", 1, 4),
        ("BONUS_POINT", "Bonus point", "SCORE", 1, "OWN", "OPTIONAL", 1, 4),
        ("TACKLE_POINT", "Tackle point", "SCORE", 1, "OWN", "OPTIONAL", 1, 4),
    ],
    "volleyball": [
        ("SPIKE", "Spike", "NONE", 0, "OWN", "REQUIRED", 1, 1),
        ("ACE", "Ace", "NONE", 0, "OWN", "REQUIRED", 1, 1),
        ("BLOCK", "Block", "NONE", 0, "OWN", "REQUIRED", 1, 1),
    ],
    "throwball": [
        ("POINT", "Point", "NONE", 0, "OWN", "REQUIRED", 1, 1),
    ],
    # Tug of War, Chess, Carrom and Table Tennis record the result only: no stat types.
}


def seed(apps, schema_editor):
    Sport = apps.get_model("meet", "Sport")
    StatType = apps.get_model("meet", "StatType")
    Event = apps.get_model("meet", "Event")
    MeetInfo = apps.get_model("meet", "MeetInfo")

    for order, (code, name, label, draws, win, draw, loss, wickets, pens) in enumerate(SPORTS):
        sport, _ = Sport.objects.update_or_create(
            code=code,
            defaults={
                "name": name,
                "score_label": label,
                "allows_draw": draws,
                "win_points": win,
                "draw_points": draw,
                "loss_points": loss,
                "uses_wickets": wickets,
                "has_penalty_shootout": pens,
                "display_order": order,
            },
        )
        for st_order, (st_code, st_label, field, amount, side, rule, vmin, vmax) in enumerate(
            STAT_TYPES.get(code, [])
        ):
            StatType.objects.update_or_create(
                sport=sport,
                code=st_code,
                defaults={
                    "label": st_label,
                    "effect_field": field,
                    "effect_amount": amount,
                    "effect_side": side,
                    "player_rule": rule,
                    "value_min": vmin,
                    "value_max": vmax,
                    "display_order": st_order,
                },
            )
        for gender in GENDERS.get(code, BOTH):
            Event.objects.get_or_create(sport=sport, gender=gender)

    Department = apps.get_model("meet", "Department")
    for name, short_code in DEPARTMENTS:
        Department.objects.update_or_create(short_code=short_code, defaults={"name": name})

    MeetInfo.objects.get_or_create(pk=1)


def unseed(apps, schema_editor):
    """Reverse: remove the seeded rows (only possible while nothing references them)."""
    apps.get_model("meet", "Department").objects.all().delete()
    apps.get_model("meet", "Event").objects.all().delete()
    apps.get_model("meet", "StatType").objects.all().delete()
    apps.get_model("meet", "Sport").objects.all().delete()
    apps.get_model("meet", "MeetInfo").objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [("meet", "0001_initial")]

    operations = [migrations.RunPython(seed, unseed)]
