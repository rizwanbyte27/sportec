"""Console routes (API_SPEC §5). Every view requires login; writes are POST only."""

from django.urls import path

from . import views

app_name = "console"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("departments/", views.departments, name="departments"),
    path("departments/<int:pk>/edit/", views.department_edit, name="department_edit"),
    path("departments/<int:pk>/delete/", views.department_delete, name="department_delete"),
    path("players/", views.players, name="players"),
    path("players/new/", views.player_new, name="player_new"),
    path("players/<int:pk>/edit/", views.player_edit, name="player_edit"),
    path("players/<int:pk>/delete/", views.player_delete, name="player_delete"),
    path("players/<int:pk>/confirm/", views.player_confirm, name="player_confirm"),
    path("events/<int:pk>/", views.event_workspace, name="event_workspace"),
    path("events/<int:pk>/teams/new/", views.team_add, name="team_add"),
    path("teams/<int:pk>/delete/", views.team_delete, name="team_delete"),
    path("teams/<int:pk>/roster/", views.roster, name="roster"),
    path("teams/<int:pk>/roster/add/", views.roster_add, name="roster_add"),
    path("roster/<int:pk>/remove/", views.roster_remove, name="roster_remove"),
]
