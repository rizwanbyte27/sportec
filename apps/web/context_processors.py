"""Template context for public pages. Lazy: costs nothing on pages that don't use it."""

from django.utils.functional import SimpleLazyObject

from apps.competition.models import Match


def _live_count() -> int:
    return Match.objects.filter(status=Match.Status.LIVE, event__is_active=True).count()


def public_nav(request):
    """`live_count` for the site header's "Live (n)" link: one query, only if shown."""
    return {"live_count": SimpleLazyObject(_live_count)}
