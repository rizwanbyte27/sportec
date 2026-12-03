"""
Admin console views (API_SPEC §5).

Views stay thin (ADR 0004): read the request, validate a form, call a service
with actor=request.user, redirect. The services check permissions, so a view
that forgot a check would still be refused; a PermissionDenied raised anywhere
becomes the 403 page.
"""

from collections import defaultdict

from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import render

from apps.accounts.permissions import managed_events
from apps.meet.models import Team


@login_required
def dashboard(request):
    """College Admin: every active event. Sport Admin: only their events (API_SPEC §5.1)."""
    events = list(managed_events(request.user))
    teams = (
        Team.objects.filter(event__in=events)
        .select_related("event", "department")
        .annotate(players=Count("roster"))
    )

    teams_by_event = defaultdict(list)
    incomplete = []
    for team in teams:
        teams_by_event[team.event_id].append(team)
        if team.players < team.event.squad_min:
            incomplete.append(team)

    rows = [
        {
            "event": event,
            "teams": len(teams_by_event[event.pk]),
            "incomplete": sum(t.players < event.squad_min for t in teams_by_event[event.pk]),
        }
        for event in events
    ]
    return render(
        request,
        "console/dashboard.html",
        {
            "rows": rows,
            "team_count": len(teams),
            "incomplete": incomplete,
        },
    )
