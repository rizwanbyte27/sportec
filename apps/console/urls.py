"""Console routes (API_SPEC §5). Every view requires login; writes are POST only."""

from django.urls import path

from . import views, views_competition, views_duty

app_name = "console"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("duty/", views_duty.duty, name="duty"),  # P5-28b
    path("events/<int:pk>/admins/", views_duty.event_admins, name="event_admins"),
    path("system/test-error/", views.test_error, name="test_error"),  # P9-02
    path("departments/", views.departments, name="departments"),
    path("departments/<int:pk>/edit/", views.department_edit, name="department_edit"),
    path("departments/<int:pk>/delete/", views.department_delete, name="department_delete"),
    path("players/", views.players, name="players"),
    path("players/new/", views.player_new, name="player_new"),
    path("players/import/", views.player_import, name="player_import"),
    path("players/scan/", views.player_scan, name="player_scan"),
    path("players/scan/check/", views.player_scan_check, name="player_scan_check"),
    path("players/<int:pk>/edit/", views.player_edit, name="player_edit"),
    path("players/<int:pk>/delete/", views.player_delete, name="player_delete"),
    path("players/<int:pk>/confirm/", views.player_confirm, name="player_confirm"),
    path("events/<int:pk>/", views.event_workspace, name="event_workspace"),
    path("events/<int:pk>/teams/new/", views.team_add, name="team_add"),
    path("teams/<int:pk>/delete/", views.team_delete, name="team_delete"),
    path("teams/<int:pk>/roster/", views.roster, name="roster"),
    path("teams/<int:pk>/roster/add/", views.roster_add, name="roster_add"),
    path("roster/<int:pk>/edit/", views.roster_edit, name="roster_edit"),
    path("roster/<int:pk>/remove/", views.roster_remove, name="roster_remove"),
    # Groups and fixtures (P5-07)
    path("events/<int:pk>/groups/", views_competition.event_groups, name="event_groups"),
    path("events/<int:pk>/groups/new/", views_competition.group_add, name="group_add"),
    path("groups/<int:pk>/teams/", views_competition.group_entries, name="group_entries"),
    path("groups/<int:pk>/delete/", views_competition.group_delete, name="group_delete"),
    path("events/<int:pk>/decider/", views_competition.table_decider, name="table_decider"),
    path("events/<int:pk>/fixtures/", views_competition.event_fixtures, name="event_fixtures"),
    path("events/<int:pk>/matches/new/", views_competition.match_add, name="match_add"),
    path("matches/<int:pk>/edit/", views_competition.match_edit, name="match_edit"),
    path("matches/<int:pk>/delete/", views_competition.match_delete, name="match_delete"),
    # Results (P5-08)
    path("matches/<int:pk>/score/", views_competition.match_score, name="match_score"),
    path("matches/<int:pk>/start/", views_competition.match_start, name="match_start"),
    path("matches/<int:pk>/unstart/", views_competition.match_undo_start, name="match_undo_start"),
    path("matches/<int:pk>/adjust/", views_competition.match_adjust, name="match_adjust"),
    path("matches/<int:pk>/finish/", views_competition.match_finish, name="match_finish"),
    path("matches/<int:pk>/walkover/", views_competition.match_walkover, name="match_walkover"),
    path("matches/<int:pk>/result/", views_competition.match_result, name="match_result"),
    path("matches/<int:pk>/squad/", views_competition.squad_save, name="squad_save"),  # P5-20
    path("matches/<int:pk>/clock/", views_competition.clock_act, name="clock_act"),  # P5-22
    path("matches/<int:pk>/substitutions/", views_competition.sub_record, name="sub_record"),
    path("substitutions/<int:pk>/delete/", views_competition.sub_delete, name="sub_delete"),
    # Cricket (P5-21b)
    path("matches/<int:pk>/cricket/toss/", views_competition.cricket_toss, name="cricket_toss"),
    path(
        "matches/<int:pk>/cricket/innings/",
        views_competition.cricket_innings,
        name="cricket_innings",
    ),
    path("matches/<int:pk>/cricket/ball/", views_competition.cricket_ball, name="cricket_ball"),
    path(
        "matches/<int:pk>/cricket/end-over/",
        views_competition.cricket_end_over,
        name="cricket_end_over",
    ),
    path("matches/<int:pk>/cricket/undo/", views_competition.cricket_undo, name="cricket_undo"),
    # Set sports (P5-19)
    path("matches/<int:pk>/sets/point/", views_competition.set_point, name="set_point"),
    path("matches/<int:pk>/sets/end/", views_competition.set_end, name="set_end"),
    path("matches/<int:pk>/sets/undo/", views_competition.set_undo, name="set_undo"),
    path("matches/<int:pk>/reopen/", views_competition.match_reopen, name="match_reopen"),
    path("matches/<int:pk>/events/", views_competition.event_record, name="event_record"),
    path("player-events/<int:pk>/undo/", views_competition.event_undo, name="event_undo"),
]
