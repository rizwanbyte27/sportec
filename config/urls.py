"""Root URL configuration. Each app's routes are included here as they are built."""

from django.contrib import admin
from django.urls import include, path
from django.views.generic import TemplateView

from config.views import health

urlpatterns = [
    # Temporary until the public app's home page lands in Sprint 3.
    path("", TemplateView.as_view(template_name="home_placeholder.html"), name="home"),
    path("health/", health, name="health"),
    path("accounts/", include("apps.accounts.urls")),
    path("console/", include("apps.console.urls")),
    path("", include("apps.public.urls")),
    # Not the default /admin/, so automated scanners probing /admin/ find nothing (API_SPEC §5.6).
    path("django-admin/", admin.site.urls),
]
