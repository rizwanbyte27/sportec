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
# Neon's pooled URL goes through PgBouncer in *transaction* mode, where a
# server-side cursor can't survive between transactions (Neon Django guide).
DATABASES["default"]["DISABLE_SERVER_SIDE_CURSORS"] = True  # noqa: F405

# ── HTTPS hardening ────────────────────────────────────
# Vercel terminates HTTPS and forwards the original scheme in this header.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
# P7-01: Vercel overwrites this header with the client's IP, so it can't be faked
# (vercel.com/docs/headers/request-headers, checked 2026-12-10).
LOGIN_CLIENT_IP_HEADER = "HTTP_X_VERCEL_FORWARDED_FOR"
SESSION_COOKIE_SECURE = True  # login cookie only sent over HTTPS
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30  # 30 days; browsers refuse plain HTTP afterwards
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

# Deliberately not enabled: HSTS includeSubdomains / preload only make sense for a
# domain we own. On *.vercel.app we don't; revisit if a custom domain is added.
SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W021"]
