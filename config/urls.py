"""Root URL configuration. Each app's routes are included here as they are built."""

from django.contrib import admin
from django.urls import path

from config.views import health

urlpatterns = [
    path("health/", health, name="health"),
    # Not the default /admin/, so automated scanners probing /admin/ find nothing (API_SPEC §5.6).
    path("django-admin/", admin.site.urls),
]
