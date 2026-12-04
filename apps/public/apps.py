from django.apps import AppConfig


class PublicConfig(AppConfig):
    """Read-only pages for visitors, and the HTMX live fragments (ARCHITECTURE §3)."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.public"
    label = "public"
    verbose_name = "Public site"
