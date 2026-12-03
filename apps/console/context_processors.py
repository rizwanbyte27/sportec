"""Data the console sidebar needs on every console page."""

from django.utils.functional import SimpleLazyObject

from apps.accounts.permissions import managed_events
from apps.meet.models import Gender

# Up to this many events, every nav section starts open: hiding two events
# behind a click helps nobody. A College Admin's 20 start closed.
NAV_OPEN_LIMIT = 6


def _nav_sections(user):
    events = list(managed_events(user))
    all_open = len(events) <= NAV_OPEN_LIMIT
    sections = []
    for code, label in Gender.choices:
        items = [e for e in events if e.gender == code]
        if items:
            sections.append({"label": label, "events": items, "open": all_open})
    return sections


def console_nav(request):
    """
    The sidebar's events, in Men and Women sections. SimpleLazyObject delays
    the query until a template reads `nav_sections`, so public pages (which
    never do) pay nothing for this context processor.
    """
    return {"nav_sections": SimpleLazyObject(lambda: _nav_sections(request.user))}
