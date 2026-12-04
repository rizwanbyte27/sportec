"""Public routes (API_SPEC §3). Read-only; no login."""

from django.urls import path

from . import views

app_name = "web"

urlpatterns = [
    path("", views.home, name="home"),
    path("matches/<int:pk>/", views.match_detail, name="match"),
    path("matches/<int:pk>/fragment/", views.match_fragment, name="match_fragment"),
    path("live/", views.live, name="live"),
    path("live/fragment/", views.live_fragment, name="live_fragment"),
]
