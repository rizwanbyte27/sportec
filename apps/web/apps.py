from django.apps import AppConfig


class WebConfig(AppConfig):
    """
    Read-only pages for visitors, and the HTMX live fragments (ARCHITECTURE §3).

    Named `web`, not `public`: Vercel's Python bundler leaves folders called
    `public` out of the server function (it serves them as static files), so
    `apps.public` crashed every request in production (2026-12-04).
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.web"
    label = "web"
    verbose_name = "Public site"
