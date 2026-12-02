"""
Production settings (Vercel). Every value comes from environment variables set
in the Vercel project; there is no .env file in production.
"""

from .base import *  # noqa: F403
from .base import env_required

DEBUG = False

# Comma-separated, e.g. "sportec.vercel.app,.vercel.app"
ALLOWED_HOSTS = [h.strip() for h in env_required("DJANGO_ALLOWED_HOSTS").split(",") if h.strip()]
# Origins allowed to POST forms (CSRF). Must include the scheme, e.g. https://sportec.vercel.app
CSRF_TRUSTED_ORIGINS = [
    o.strip() for o in env_required("DJANGO_CSRF_TRUSTED_ORIGINS").split(",") if o.strip()
]

# Neon requires TLS for every connection.
DATABASES["default"].setdefault("OPTIONS", {})["sslmode"] = "require"  # noqa: F405

# ── HTTPS hardening ────────────────────────────────────
# Vercel terminates HTTPS and forwards the original scheme in this header.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True  # login cookie only sent over HTTPS
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30  # 30 days; browsers refuse plain HTTP afterwards
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
