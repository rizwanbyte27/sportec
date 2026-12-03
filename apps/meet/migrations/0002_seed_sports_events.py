"""
Seed data (DATABASE.md §8, migration 3), following the Sportec 2026 rulebook
and the organiser's list (2026-12-03):

- 9 sports with points rules (PRD BR-08) and category (indoor/outdoor decides
  championship points, BR-09)
- every sport's stat types (BR-18)
- 18 events: Football men only, Throwball women only, Carrom singles AND
  doubles, the rest men's and women's; each with its entry kind, format,
  squad size and entries allowed per department (BR-01, BR-24..BR-26)
- the 8 departments and the single MeetInfo row

Data migrations use apps.get_model(), never a direct import of apps.meet.models:
the historical model matches the schema *at this point in the migration
history*, so this file keeps working after the real models change.

update_or_create makes the migration safe to re-run.
"""

from django.db import migrations

# code, name, category, score_label, allows_draw, win, draw, loss, uses_wickets, penalties
SPORTS = [
    ("football", "Football", "OUTDOOR", "Goals", True, 3, 1, 0, False, True),
    ("cricket", "Cricket", "OUTDOOR", "Runs", True, 2, 1, 0, True, False),
    ("kabaddi", "Kabaddi", "OUTDOOR", "Points", True, 2, 1, 0, False, False),
    ("volleyball", "Volleyball", "OUTDOOR", "Sets", False, 2, 0, 0, False, False),
    ("throwball", "Throwball", "OUTDOOR", "Sets", False, 2, 0, 0, False, False),
    ("tug-of-war", "Tug of War", "OUTDOOR", "Pulls", False, 2, 0, 0, False, False),
    ("chess", "Chess", "INDOOR", "Points", False, 2, 0, 0, False, False),
    ("carrom", "Carrom", "INDOOR", "Boards", False, 2, 0, 0, False, False),
    ("table-tennis", "Table Tennis", "INDOOR", "Games", False, 2, 0, 0, False, False),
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

# Rulebook squad sizes are "players + subs": squad_min = players on the field,
# squad_max = players + subs. Formats marked (assumed) are not stated in the
# rulebook; the College Admin can change any of these in the admin.
G, L, K = "GROUPS_KNOCKOUT", "LEAGUE", "KNOCKOUT"
PER_DEPT_INDIVIDUAL = 4  # (confirmed) entries a department may send in singles/doubles

# sport, gender, discipline, entry_kind, format, squad_min, squad_max, max_entries_per_department
EVENTS = [
    ("football", "M", "", "TEAM", G, 9, 13, 1),  # 9 + 4; top 2 per group qualify
    ("cricket", "M", "", "TEAM", G, 11, 16, 1),  # boys overarm: 11 + 5; league stage + knockouts
    ("cricket", "F", "", "TEAM", L, 7, 10, 1),  # girls box cricket: 7 + 3; league format
    ("kabaddi", "M", "", "TEAM", G, 7, 12, 1),  # 7 + 5; groups then knockouts
    ("kabaddi", "F", "", "TEAM", G, 7, 12, 1),
    ("volleyball", "M", "", "TEAM", G, 6, 10, 1),  # 6 + 4; groups then knockouts
    ("volleyball", "F", "", "TEAM", G, 6, 10, 1),
    ("throwball", "F", "", "TEAM", K, 7, 11, 1),  # 7 + 4; knockouts
    ("tug-of-war", "M", "", "TEAM", G, 8, 11, 1),  # 8 + 3, 600 kg; league then knockout
    ("tug-of-war", "F", "", "TEAM", G, 8, 11, 1),  # 8 + 3, 480 kg
    ("chess", "M", "", "SINGLES", K, 1, 1, PER_DEPT_INDIVIDUAL),  # all knockout
    ("chess", "F", "", "SINGLES", K, 1, 1, PER_DEPT_INDIVIDUAL),
    ("carrom", "M", "Singles", "SINGLES", K, 1, 1, PER_DEPT_INDIVIDUAL),  # all knockout
    ("carrom", "F", "Singles", "SINGLES", K, 1, 1, PER_DEPT_INDIVIDUAL),
    ("carrom", "M", "Doubles", "DOUBLES", K, 2, 2, PER_DEPT_INDIVIDUAL),
    ("carrom", "F", "Doubles", "DOUBLES", K, 2, 2, PER_DEPT_INDIVIDUAL),
    ("table-tennis", "M", "", "SINGLES", K, 1, 1, PER_DEPT_INDIVIDUAL),  # all knockout
    ("table-tennis", "F", "", "SINGLES", K, 1, 1, PER_DEPT_INDIVIDUAL),
]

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


def seed(apps, schema_editor):
    Sport = apps.get_model("meet", "Sport")
    StatType = apps.get_model("meet", "StatType")
    Event = apps.get_model("meet", "Event")
    Department = apps.get_model("meet", "Department")
    MeetInfo = apps.get_model("meet", "MeetInfo")

    sports = {}
    for order, (code, name, cat, label, draws, win, draw, loss, wickets, pens) in enumerate(SPORTS):
        sports[code], _ = Sport.objects.update_or_create(
            code=code,
            defaults={
                "name": name,
                "category": cat,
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
                sport=sports[code],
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

    for sport, gender, discipline, kind, fmt, smin, smax, per_dept in EVENTS:
        Event.objects.update_or_create(
            sport=sports[sport],
            gender=gender,
            discipline=discipline,
            defaults={
                "entry_kind": kind,
                "format": fmt,
                "squad_min": smin,
                "squad_max": smax,
                "max_entries_per_department": per_dept,
            },
        )

    for name, short_code in DEPARTMENTS:
        Department.objects.update_or_create(short_code=short_code, defaults={"name": name})

    MeetInfo.objects.get_or_create(pk=1)


def unseed(apps, schema_editor):
    """Reverse: remove the seeded rows (only possible while nothing references them)."""
    for model in ("Department", "Event", "StatType", "Sport", "MeetInfo"):
        apps.get_model("meet", model).objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [("meet", "0001_initial")]

    operations = [migrations.RunPython(seed, unseed)]
