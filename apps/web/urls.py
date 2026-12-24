"""Public routes (API_SPEC §3). Read-only; no login."""

from django.urls import path

from . import views

app_name = "web"

urlpatterns = [
    path("", views.home, name="home"),
    path("matches/<int:pk>/", views.match_detail, name="match"),
    path("matches/<int:pk>/fragment/", views.match_fragment, name="match_fragment"),
    path("matches/<int:pk>/calendar.ics", views.match_calendar, name="match_calendar"),
    path("live/", views.live, name="live"),
    path("live/fragment/", views.live_fragment, name="live_fragment"),
    path("sports/<slug:code>/", views.sport_detail, name="sport"),
    path("events/<slug:sport>/<slug:gender>/", views.event_detail, name="event"),
    # Only carrom has several events per gender (Singles, Doubles): API_SPEC §3.
    path(
        "events/<slug:sport>/<slug:gender>/<slug:discipline>/",
        views.event_detail,
        name="event_discipline",
    ),
    path("teams/<int:pk>/", views.team_detail, name="team"),
    path("today/", views.today, name="today"),
    path("fixtures/", views.fixtures, name="fixtures"),
    path("championship/", views.championship, name="championship"),
    path("awards/", views.awards, name="awards"),
]
