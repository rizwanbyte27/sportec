"""
Who may change what (PRD FR-11..13, FR-22..28; ADR 0004).

`can_*` functions answer a yes/no question (for templates: show the button or
not). `require_*` functions are the enforcement: services call them first and
they raise PermissionDenied, which Django turns into an HTTP 403.

The checks look at `is_active` themselves rather than trusting the login
system: services are also called from management commands, the shell and
long-lived sessions of an admin who was disabled after logging in.
"""

from typing import TYPE_CHECKING

from django.core.exceptions import PermissionDenied

if TYPE_CHECKING:
    from apps.meet.models import Event


def _is_active_admin(user) -> bool:
    return user is not None and user.is_authenticated and user.is_active


def is_college_admin(user) -> bool:
    return _is_active_admin(user) and user.is_college_admin


def can_manage_event(user, event: Event) -> bool:
    """College Admins manage every event; a Sport Admin only the events assigned to them."""
    if not _is_active_admin(user):
        return False
    if user.is_college_admin:
        return True
    return user.event_assignments.filter(event_id=event.pk).exists()


def managed_events(user):
    """The active events this admin can manage, for menus and the dashboard."""
    from apps.meet.models import Event  # local import: meet.services imports this module

    events = Event.objects.filter(is_active=True).select_related("sport")
    if not _is_active_admin(user):
        return events.none()
    if user.is_college_admin:
        return events
    return events.filter(assignments__user=user)


def require_event_permission(user, event: Event) -> None:
    if not can_manage_event(user, event):
        raise PermissionDenied(f"You don't manage {event}.")


def require_admin(user) -> None:
    """Any active admin, either role (e.g. creating a player, FR-23)."""
    if not _is_active_admin(user):
        raise PermissionDenied("Log in as an admin to do this.")


def require_college_admin(user) -> None:
    if not is_college_admin(user):
        raise PermissionDenied("Only a College Admin can do this.")
