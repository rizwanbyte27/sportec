"""
Test matches for a load test on the Preview site (never production): up to three men's
football group matches (each pair in a group of its own, LT1 to LT3), live, and a
"scorer" that records a goal every few seconds while the load test runs, so cached
pages keep changing as on a real match day.

Runs with the project's local settings against whichever database DATABASE_URL names
(the Neon `preview` branch, set the same way as in docs/runbooks/production-migration.md),
and asks you to confirm that host first. Afterwards, reset the `preview` branch from its
parent in Neon: that removes everything this made.

    python scripts/loadtest_matches.py start          # teams, players, squads, 3 live matches
    python scripts/loadtest_matches.py score 8        # a goal every ~8 s for 8 minutes
"""

import os
import random
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

MATCHES = 3  # at most: departments that already have a team in the event are left out
ROLL = "LT27"  # every load-test player's roll number starts with this


def confirm_host():
    host = urlsplit(os.environ.get("DATABASE_URL", "")).hostname
    if not host:
        sys.exit(
            "DATABASE_URL is not set: set it to the Neon preview branch first. Nothing changed."
        )
    print(f"Database: {host}")
    if input('Type "preview" to use this database: ').strip() != "preview":
        sys.exit("Stopped: nothing changed.")


def setup():
    import django

    django.setup()
    from apps.accounts.models import Role, User

    actor = User.objects.filter(role=Role.COLLEGE_ADMIN, is_active=True).order_by("pk").first()
    if actor is None:
        sys.exit("No College Admin in this database.")
    return actor


def start(actor):
    from django.db import transaction

    from apps.competition import results, services, squads
    from apps.competition.models import Match
    from apps.meet import services as meet
    from apps.meet.models import Department, Event, Gender, Player, Year

    event = Event.objects.get(sport__code="football", gender=Gender.MEN, discipline="")
    if Player.objects.filter(roll_number__startswith=ROLL).exists():
        sys.exit("Load-test players already exist here. Reset the preview branch first.")
    # Only departments with no team in the event yet (the Preview copy may hold real teams).
    taken = set(event.teams.values_list("department_id", flat=True))
    free = list(Department.objects.exclude(pk__in=taken).order_by("short_code"))
    pairs = [(free[i], free[i + 1]) for i in range(0, min(len(free) - 1, MATCHES * 2), 2)]
    if not pairs:
        sys.exit(f"Every department already has a team in {event}: nothing to set up.")
    print(
        f"{len(pairs)} match(es): "
        + ", ".join(f"{a.short_code} v {b.short_code}" for a, b in pairs)
    )
    n = 0
    lt_groups = []
    with transaction.atomic():
        for home, away in pairs:
            teams = []
            for department in (home, away):
                team = meet.create_team(actor=actor, event=event, department=department)
                for _ in range(event.squad_min):
                    n += 1
                    player = meet.create_player(
                        actor=actor,
                        data={
                            "full_name": f"Load Test {n}",
                            "roll_number": f"{ROLL}{n:04d}",
                            "department": team.department,
                            "gender": Gender.MEN,
                            "year": Year.SE,
                        },
                    )
                    meet.confirm_eligibility(actor=actor, player=player)
                    meet.add_player(actor=actor, team=team, player=player)
                teams.append(team)
            # A group of its own (LT1, LT2...): a team in no group can't play a knockout,
            # and the real event may already have groups (BR-06).
            group = services.create_group(actor=actor, event=event, name=f"LT{len(lt_groups) + 1}")
            services.set_group_entries(actor=actor, group=group, teams=teams)
            lt_groups.append(group)
            match = services.create_match(
                actor=actor,
                event=event,
                stage=Match.Stage.GROUP,
                group=group,
                home_team=teams[0],
                away_team=teams[1],
            )
            for team in teams:
                entries = [e.pk for e in team.roster.order_by("pk")]
                squads.save_squad(actor=actor, match=match, team=team, starters=entries, bench=[])
            results.start_match(actor=actor, match=match)
            print(f"Live: {match}")


def score(actor, minutes):
    from apps.competition import events
    from apps.competition.models import Match
    from apps.meet.models import StatType

    goal = StatType.objects.get(sport__code="football", code="GOAL")
    live = list(
        Match.objects.filter(
            status=Match.Status.LIVE, home_team__roster__player__roll_number__startswith=ROLL
        )
        .distinct()
        .select_related("home_team", "away_team", "event")
    )
    if not live:
        sys.exit("No live load-test matches: run start first.")
    end = time.monotonic() + minutes * 60
    minute = 1
    while time.monotonic() < end:
        match = random.choice(live)
        team = random.choice([match.home_team, match.away_team])
        scorer = random.choice(list(team.roster.select_related("player")))
        events.record_event(
            actor=actor, match=match, stat_type=goal, team=team, player=scorer.player, minute=minute
        )
        match.refresh_from_db()
        print(f"{time.strftime('%H:%M:%S')}  {match}  {match.home_score}-{match.away_score}")
        minute = min(minute + 1, 90)
        time.sleep(random.uniform(6, 10))


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("start", "score"):
        sys.exit(__doc__)
    confirm_host()
    actor = setup()
    if sys.argv[1] == "start":
        start(actor)
    else:
        score(actor, float(sys.argv[2]) if len(sys.argv) > 2 else 8)


if __name__ == "__main__":
    main()
