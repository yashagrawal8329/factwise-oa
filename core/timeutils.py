"""Date/time helpers.

The base API docs accept free-form ``<date:time>`` strings.  We accept any
string that :meth:`datetime.fromisoformat` understands (which includes
``2024-05-01 10:30:00`` and ``2024-05-01T10:30:00Z``), store the caller's
string unchanged, and use a parsed UTC value only for validation and sorting.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .exceptions import ValidationError


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def to_iso(value: datetime | None = None) -> str:
    """Serialize a datetime as an ISO-8601 UTC string."""

    moment = value or utc_now()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def parse_datetime(value: str, field: str = "creation_time") -> datetime:
    """Parse a date/time string and return an aware UTC datetime."""

    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"'{field}' must be a non-empty date/time string")

    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"

    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValidationError(
            f"'{field}' must be a valid ISO-8601 date/time value"
        ) from exc

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def normalize_creation_time(
    data: dict[str, Any], field: str = "creation_time"
) -> tuple[str, datetime]:
    """Return the stored creation-time string and its parsed equivalent.

    ``None``/missing means "use the current UTC time", which keeps the API
    friendly while still recording a timestamp for every record.
    """

    raw = data.get(field)
    if raw is None:
        moment = utc_now()
        return to_iso(moment), moment

    if not isinstance(raw, str):
        raise ValidationError(f"'{field}' must be a string")

    trimmed = raw.strip()
    parsed = parse_datetime(trimmed, field)
    return trimmed, parsed


def timestamp_key(value: Any) -> float:
    """Best-effort numeric timestamp for sorting; corrupt values sort first."""

    if not isinstance(value, str):
        return 0.0
    try:
        return parse_datetime(value).timestamp()
    except ValidationError:
        return 0.0
