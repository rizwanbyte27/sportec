"""Reading whole numbers out of requests."""

MAX_DIGITS = 18  # any id fits; a 19-digit number may not fit a PostgreSQL bigint


def whole_number(raw: str | None) -> int | None:
    """
    The whole number in `raw`, or None. Plain isdigit() isn't enough (P7-03): it accepts
    characters int() refuses ("²") and any length, and either one ended in a 500.
    """
    raw = (raw or "").strip()
    if raw.isascii() and raw.isdigit() and len(raw) <= MAX_DIGITS:
        return int(raw)
    return None
