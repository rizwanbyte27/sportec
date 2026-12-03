"""
BR-20 safety net: in Football, Kabaddi and Cricket the stored score must equal
the sum of the match's player events. Lists every match where it doesn't and
exits with an error, changing nothing:

    python manage.py check_scores
"""

from django.core.management.base import BaseCommand, CommandError

from apps.competition.events import recount
from apps.competition.models import Match, ResultType, Status
from apps.meet.models import StatType


class Command(BaseCommand):
    help = "Check every event-scored match's stored score against a recount of its events."

    def handle(self, *args, **options):
        sports = (
            StatType.objects.exclude(effect_field=StatType.EffectField.NONE)
            .values_list("sport_id", flat=True)
            .distinct()
        )
        matches = (
            Match.objects.filter(event__sport_id__in=sports, result_type=ResultType.PLAYED)
            .exclude(status=Status.SCHEDULED)
            .select_related("event__sport", "home_team__department", "away_team__department")
        )
        wrong = []
        for match in matches:
            for column, expected in recount(match).items():
                stored = getattr(match, column)
                if stored != expected:
                    wrong.append(
                        f"match {match.pk} {match}: {column} is {stored}, events say {expected}"
                    )

        if wrong:
            for line in wrong:
                self.stderr.write(line)
            raise CommandError(f"{len(wrong)} score column(s) out of step with their events.")
        self.stdout.write(f"All {len(matches)} event-scored matches match their events.")
