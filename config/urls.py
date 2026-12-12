"""Root URL configuration. Each app's routes are included here as they are built."""

from django.contrib import admin
from django.urls import include, path

from apps.accounts.views import admin_login
from config.views import health, health_live

urlpatterns = [
    path("health/", health, name="health"),
    path("health/live/", health_live, name="health_live"),  # P9-02: for the uptime monitor
    path("accounts/", include("apps.accounts.urls")),
    path("console/", include("apps.console.urls")),
    path("", include("apps.web.urls")),
    # Not the default /admin/, so automated scanners probing /admin/ find nothing (API_SPEC §5.6).
    # Before admin.site.urls: its own login would skip the rate limit (P7-01).
    path("django-admin/login/", admin_login),
    path("django-admin/", admin.site.urls),
]
