"""
Error tracking with Sentry (P9-02; runbook: docs/runbooks/monitoring.md).

On only when SENTRY_DSN is set, which happens in Vercel alone: local runs and tests
send nothing. The site holds student names and roll numbers, and Sentry SDK 3.x
collects a lot by default (form bodies, the signed-in user, cookies, the values of
local variables in each stack frame, SQL parameters), so every category is switched
off here and only the error itself, its stack trace and the page's path are sent.
"""

import re
from collections.abc import Mapping

import sentry_sdk
from django.core.signals import got_request_exception

# What Sentry may collect with an error. Anything not listed falls back to the SDK's
# defaults, which collect personal data, so every category is named explicitly.
PRIVATE_DATA_COLLECTION = {
    "user_info": False,  # no signed-in user, email or IP
    "cookies": {"mode": "off"},  # session and CSRF cookies
    "http_headers": {"request": {"mode": "allowlist", "terms": ["user-agent"]}},  # no IP headers
    "http_bodies": [],  # no form contents (names, roll numbers, passwords)
    "url_query_params": {"mode": "off"},
    "database_query_data": False,  # no SQL parameters (they hold player data)
    "stack_frame_variables": False,  # no local variables (a Player, a form...)
    "frame_context_lines": 5,  # source lines around each frame: our code, not data
    "queues": False,
}


# PostgreSQL's error text ends with the row that clashed: "DETAIL: Key (roll_number)=(...)".
DATABASE_DETAIL = re.compile(r"\s*DETAIL:.*", re.DOTALL)


def _without_row_data(event, hint):
    """P7-03: keep which database rule failed, drop the values that broke it."""
    for error in (event.get("exception") or {}).get("values") or []:
        if error.get("value"):
            error["value"] = DATABASE_DETAIL.sub("", error["value"])
    return event


def sentry_options(env: Mapping[str, str]) -> dict | None:
    """Sentry's settings for this environment, or None to keep it off."""
    dsn = env.get("SENTRY_DSN", "").strip()
    if not dsn:
        return None
    return {
        "dsn": dsn,
        "environment": env.get("VERCEL_ENV", "local"),  # production / preview
        "release": env.get("VERCEL_GIT_COMMIT_SHA") or None,  # which commit broke
        "max_request_body_size": "never",
        "data_collection": PRIVATE_DATA_COLLECTION,
        "before_send": _without_row_data,
        "traces_sample_rate": None,  # errors only: no performance tracing, no quota spent
    }


def _flush(**kwargs) -> None:
    # A Vercel function may be frozen as soon as the response is sent, before Sentry's
    # background thread has posted the error. Send it now (at most 2 s).
    sentry_sdk.flush(timeout=2)


def init_sentry(env: Mapping[str, str]) -> bool:
    """Start Sentry if this environment has a DSN; True when it did."""
    options = sentry_options(env)
    if options is None:
        return False
    sentry_sdk.init(**options)
    # Connected after Sentry's own receiver, so the error is captured before the flush.
    got_request_exception.connect(_flush, dispatch_uid="sportec-sentry-flush", weak=False)
    return True
