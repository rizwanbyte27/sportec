"""Scoring duty (P5-28b): who scores what, and assigning it (FR-47, FR-48, BR-54)."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounts import services
from apps.accounts.permissions import require_admin, require_college_admin
from apps.competition import duty as duties
from apps.competition.models import Match
from apps.meet.models import Event

from .forms import EventAdminsForm
from .views import _run


@login_required
def duty(request):
    """Any admin may look; a link to score appears only on events they manage."""
    require_admin(request.user)
    return render(request, "console/duty.html", {"duties": duties.board(request.user)})


@login_required
def event_admins(request, pk):
    require_college_admin(request.user)
    event = get_object_or_404(Event.objects.select_related("sport"), pk=pk, is_active=True)
    now = list(services.assignable_admins().filter(event_assignments__event=event))
    form = EventAdminsForm(initial={"admins": now})
    leaving, live = [], False
    if request.method == "POST":
        form = EventAdminsForm(request.POST)  # nobody ticked is an empty POST, still a save
        if form.is_valid():
            users = list(form.cleaned_data["admins"])
            leaving = [user.full_name for user in now if user not in users]
            live = Match.objects.filter(event=event, status=Match.Status.LIVE).exists()
            # BR-54: taking someone off an event being played asks first.
            if not (leaving and live) or request.POST.get("confirm") == "1":
                saved = _run(
                    form,
                    lambda: (
                        services.set_event_admins(actor=request.user, event=event, users=users)
                        or True
                    ),
                )
                if saved:
                    who = ", ".join(user.full_name for user in users) or "nobody"
                    messages.success(request, f"{event} is now scored by {who}.")
                    return redirect("console:duty")
    return render(
        request,
        "console/event_admins.html",
        {"event": event, "form": form, "confirm": ", ".join(leaving) if live else ""},
    )
