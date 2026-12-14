"""
Settings shared by every environment (dev, CI, production).

Environment-specific files (dev.py, prod.py) import everything from here and
override only what differs. Secrets and per-environment values come from
environment variables, never from this file.
"""

import os
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

# C:\dev\sportec — settings live in config/settings/, so go up three levels.
BASE_DIR = Path(__file__).resolve().parent.parent.parent


def env_required(name: str) -> str:
    """Return an environment variable, or stop startup with a clear message."""
    value = os.environ.get(name)
    if not value:
        raise ImproperlyConfigured(
            f"Environment variable {name} is not set. "
            "Copy .env.example to .env and fill it in (local), "
            "or set it in the Vercel project settings (production)."
        )
    return value


# ── Security ───────────────────────────────────────────
SECRET_KEY = env_required("DJANGO_SECRET_KEY")
DEBUG = False  # dev.py turns it on; production never does.
ALLOWED_HOSTS: list[str] = []

# ── Applications ───────────────────────────────────────
DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]
LOCAL_APPS = [
    "apps.accounts",
    "apps.meet",
    "apps.competition",
    "apps.console",
    "apps.web",  # public pages; not named "public": Vercel drops folders called that
]
INSTALLED_APPS = DJANGO_APPS + LOCAL_APPS

MIDDLEWARE = [
    "config.middleware.ResponseHeadersMiddleware",  # first, so it sees every response
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],  # project-wide: base.html, error pages
        "APP_DIRS": True,  # plus each app's own templates/ folder
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.console.context_processors.console_nav",
                "apps.web.context_processors.public_nav",
            ],
        },
    },
]

# ── Database ───────────────────────────────────────────
# One URL holds engine, user, password, host, port and name, e.g.
#   postgres://sportec:<password>@localhost:5432/sportec
# Production uses Neon's *pooled* URL. CONN_MAX_AGE=0 closes the connection
# after each request, which suits serverless (ADR 0008).
DATABASES = {
    "default": dj_database_url.parse(env_required("DATABASE_URL"), conn_max_age=0),
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ── Authentication ─────────────────────────────────────
# Our own User model (email login, roles). Set before the first `migrate`;
# changing it afterwards is very painful (ADR 0004).
AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "/accounts/login/"
LOGIN_REDIRECT_URL = "/console/"
# P7-01: the request header that names the visitor's IP, when a trusted proxy sets it.
# None here: a client-sent header could be faked, so only the connection address counts.
LOGIN_CLIENT_IP_HEADER = None
LOGOUT_REDIRECT_URL = "/"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ── Internationalisation ───────────────────────────────
LANGUAGE_CODE = "en-in"
TIME_ZONE = "Asia/Kolkata"  # how times are shown; the database stores UTC
USE_I18N = True
USE_TZ = True

# ── Static files (CSS, JS) ─────────────────────────────
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]  # our sources (compiled Tailwind lands in static/dist)
STATIC_ROOT = BASE_DIR / "staticfiles"  # `collectstatic` output; Vercel serves it from its CDN

# ── Logging (P9-02) ────────────────────────────────────
# Warnings and errors go to stderr, which Vercel keeps in its runtime logs (e.g. the
# login rate limit's refusals). Errors also reach Sentry when it is on (below).
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
}

# ── Error tracking (P9-02) ─────────────────────────────
# On only where SENTRY_DSN is set (Vercel); see config/monitoring.py for what is sent.
from config.monitoring import init_sentry  # noqa: E402

init_sentry(os.environ)
