"""Who runs which event (FR-13, FR-48). Only a College Admin changes it (BR-54)."""

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.meet.models import Event

from .models import EventAssignment, Role, User
from .permissions import require_college_admin


def assignable_admins():
    """The people an event can be given to. College Admins already manage every event."""
    return User.objects.filter(role=Role.SPORT_ADMIN, is_active=True)


@transaction.atomic
def set_event_admins(*, actor, event: Event, users) -> None:
    """
    Make `users` exactly the event's Sport Admins; effective from their next request. A
    disabled account's assignments are left alone: it can't sign in, and gets its events
    back if it is enabled again.
    """
    require_college_admin(actor)
    Event.objects.select_for_update().get(pk=event.pk)  # two College Admins saving at once
    allowed = assignable_admins()
    wanted = {user.pk for user in users}
    if allowed.filter(pk__in=wanted).count() != len(wanted):
        raise ValidationError("Pick only active Sport Admins.")
    EventAssignment.objects.filter(event=event, user__in=allowed).exclude(user__in=wanted).delete()
    for pk in wanted:
        EventAssignment.objects.get_or_create(event=event, user_id=pk)
