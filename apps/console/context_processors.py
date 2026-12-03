"""Data the console sidebar needs on every console page."""

from django.utils.functional import SimpleLazyObject

from apps.accounts.permissions import managed_events


def console_nav(request):
    """
    The events in the sidebar. SimpleLazyObject delays the query until a
    template actually reads `nav_events`, so public pages (which never do)
    pay nothing for this context processor.
    """
    return {"nav_events": SimpleLazyObject(lambda: list(managed_events(request.user)))}
