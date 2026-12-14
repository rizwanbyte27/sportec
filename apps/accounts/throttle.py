"""
Login rate limit (P7-01, open issue #3).

Too many wrong passwords for one email, or too many failures from one IP, within
WINDOW, and further attempts are refused before the password is checked: even the
right one, so a guesser can't tell when the lock lifts by trying. The per-IP limit is
higher than the per-email one because everyone on the college Wi-Fi shares one
public IP; a few typos must not lock every admin on campus out.

An attempt is saved before its password is checked and counted with the rest (P7-03), so
guesses sent at the same moment can't all slip in before the first failure is saved.
"""

import unicodedata
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import LoginFailure

EMAIL_LIMIT = 5  # wrong passwords per email in WINDOW; the next attempt is refused
IP_LIMIT = 20  # failures per IP in WINDOW
WINDOW = timedelta(minutes=15)
EMAIL_MAX = LoginFailure._meta.get_field("email").max_length
KEEP = timedelta(days=1)  # older failures are deleted as new ones arrive
LOCKED_MESSAGE = "Too many sign-in attempts. Try again in a few minutes."


def normalise_email(raw: str | None) -> str:
    """
    One spelling per account, whatever was typed (P7-03). The login form turns look-alike
    characters into plain ones (NFKC) and the lookup ignores case, so this must do the
    same, or each spelling would get its own five guesses. "" for text that can't be an
    email here (too long, or with a NUL, which PostgreSQL refuses): the form rejects it.
    """
    email = unicodedata.normalize("NFKC", raw or "").strip()
    if len(email) > EMAIL_MAX or "\x00" in email:
        return ""
    return email.upper().lower()[:EMAIL_MAX]  # the lookup compares in capitals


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


def allow_attempt(email: str, ip: str) -> bool:
    """
    Save this attempt and say whether its password may be checked.

    Saved first, counted second: of any number arriving together, each sees at least the
    ones saved before it, so no more than the limit can pass. A refused attempt is taken
    back, so trying while locked doesn't extend the lock; `clear` removes a success.
    """
    now = timezone.now()
    LoginFailure.objects.filter(created_at__lt=now - KEEP).delete()
    attempt = LoginFailure.objects.create(email=email, ip=ip)
    recent = LoginFailure.objects.filter(created_at__gte=now - WINDOW)
    allowed = recent.filter(ip=ip).count() <= IP_LIMIT and (
        not email or recent.filter(email=email).count() <= EMAIL_LIMIT
    )
    if not allowed:
        attempt.delete()
    return allowed


def clear(email: str) -> None:
    """A successful login forgets that email's earlier typos (not the IP's)."""
    LoginFailure.objects.filter(email=email).delete()
