"""
Login rate limit (P7-01, open issue #3).

Too many wrong passwords for one email, or too many failures from one IP, within
WINDOW, and further attempts are refused before the password is checked: even the
right one, so a guesser can't tell when the lock lifts by trying. The per-IP limit is
higher than the per-email one because everyone on the college Wi-Fi shares one
public IP; a few typos must not lock every admin on campus out.
"""

from datetime import timedelta

from django.conf import settings
from django.db.models import Count, Q
from django.utils import timezone

from .models import LoginFailure

EMAIL_LIMIT = 5  # wrong passwords per email in WINDOW; the next attempt is refused
IP_LIMIT = 20  # failures per IP in WINDOW
WINDOW = timedelta(minutes=15)
KEEP = timedelta(days=1)  # older failures are deleted as new ones arrive
LOCKED_MESSAGE = "Too many sign-in attempts. Try again in a few minutes."


def normalise_email(raw: str | None) -> str:
    """Emails are stored lower-case (UserManager), so count them that way too."""
    return (raw or "").strip().lower()


def client_ip(request) -> str:
    """
    The visitor's IP. In production LOGIN_CLIENT_IP_HEADER names Vercel's header,
    which Vercel overwrites so a client can't fake it; anywhere else a client-sent
    header is ignored and the connection's own address counts.
    """
    header = getattr(settings, "LOGIN_CLIENT_IP_HEADER", None)
    if header:
        forwarded = request.META.get(header, "").split(",")[0].strip()
        if forwarded:
            return forwarded[:64]
    return request.META.get("REMOTE_ADDR") or "unknown"


def is_locked(email: str, ip: str) -> bool:
    counts = LoginFailure.objects.filter(created_at__gte=timezone.now() - WINDOW).aggregate(
        by_email=Count("pk", filter=Q(email=email)) if email else Count("pk", filter=Q(pk=None)),
        by_ip=Count("pk", filter=Q(ip=ip)),
    )
    return counts["by_email"] >= EMAIL_LIMIT or counts["by_ip"] >= IP_LIMIT


def record_failure(email: str, ip: str) -> None:
    LoginFailure.objects.filter(created_at__lt=timezone.now() - KEEP).delete()
    LoginFailure.objects.create(email=email, ip=ip)


def clear(email: str) -> None:
    """A successful login forgets that email's earlier typos (not the IP's)."""
    LoginFailure.objects.filter(email=email).delete()
