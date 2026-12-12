"""Project-level views that don't belong to any one app."""

from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET


@require_GET
@never_cache
def health(request):
    """
    Liveness + database check for deploys and uptime monitoring.

    Returns 200 {"status": "ok", "database": "ok"} when Django can run a query,
    otherwise 503 so monitors see the outage. Reveals nothing about the server
    (no versions, hostnames or error details).
    """
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        return JsonResponse({"status": "error", "database": "unavailable"}, status=503)
    return JsonResponse({"status": "ok", "database": "ok"})


@require_GET
@never_cache
def health_live(request):
    """
    Liveness only, for the uptime monitor (P9-02): answers without touching the
    database. A check every few minutes on /health/ would keep Neon's compute awake
    around the clock (~180 of the free plan's 100 CU-hours a month) and the project
    would be suspended mid-month. Database failures still surface: pages that need it
    fail, and their errors go to Sentry.
    """
    return JsonResponse({"status": "ok"})
