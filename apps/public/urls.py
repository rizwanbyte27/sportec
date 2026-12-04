"""Public routes (API_SPEC §3). Read-only; no login."""

from django.urls import path

from . import views

app_name = "public"

urlpatterns = [
    path("live/", views.live, name="live"),
    path("live/fragment/", views.live_fragment, name="live_fragment"),
]
