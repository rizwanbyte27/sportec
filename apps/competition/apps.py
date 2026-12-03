from django.apps import AppConfig


class CompetitionConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.competition"
    label = "competition"
    verbose_name = "Competition"

    def ready(self):
        # BR-16: tell `meet` when an event is completed, so its rosters lock
        # (meet can't import competition; see apps.meet.rules).
        from apps.meet.rules import register_completion_check

        from .standings import event_is_completed

        register_completion_check(event_is_completed)
