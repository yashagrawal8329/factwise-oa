"""JSON request parsing and field-level validation helpers."""

from __future__ import annotations

import json
from typing import Any, Iterable, Sequence

from .exceptions import ConflictError, ValidationError


def parse_request(request: str) -> dict[str, Any]:
    """Decode an API request and assert that it is a JSON object."""

    if isinstance(request, bytes):
        try:
            request = request.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValidationError("request must be valid UTF-8") from exc

    if not isinstance(request, str):
        raise ValidationError("request must be a JSON string")

    try:
        payload = json.loads(request)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"request is not valid JSON: {exc.msg}") from exc

    if not isinstance(payload, dict):
        raise ValidationError("request must be a JSON object")
    return payload


def require_string(
    data: dict[str, Any],
    field: str,
    *,
    max_length: int | None = None,
    allow_empty: bool = False,
) -> str:
    """Read a required string field, trimming surrounding whitespace."""

    if field not in data or data[field] is None:
        raise ValidationError(f"'{field}' is required")

    value = data[field]
    if not isinstance(value, str):
        raise ValidationError(f"'{field}' must be a string")

    value = value.strip()
    if not value and not allow_empty:
        raise ValidationError(f"'{field}' cannot be empty")
    if max_length is not None and len(value) > max_length:
        raise ValidationError(f"'{field}' can be at most {max_length} characters")
    return value


def optional_string(
    data: dict[str, Any],
    field: str,
    *,
    max_length: int | None = None,
    default: str = "",
) -> str:
    """Read an optional string field, rejecting non-string values."""

    if field not in data or data[field] is None:
        return default

    value = data[field]
    if not isinstance(value, str):
        raise ValidationError(f"'{field}' must be a string")

    value = value.strip()
    if max_length is not None and len(value) > max_length:
        raise ValidationError(f"'{field}' can be at most {max_length} characters")
    return value


def require_id(data: dict[str, Any], field: str = "id") -> str:
    """Read an identifier (always a non-empty string)."""

    return require_string(data, field, max_length=128)


def require_list_of_strings(
    data: dict[str, Any], field: str, *, max_length: int = 128
) -> list[str]:
    """Read a list of identifiers, de-duplicating while preserving order."""

    if field not in data or data[field] is None:
        raise ValidationError(f"'{field}' is required")

    value = data[field]
    if not isinstance(value, list):
        raise ValidationError(f"'{field}' must be a list of strings")

    result: list[str] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str):
            raise ValidationError(f"'{field}' must contain only strings")
        item = item.strip()
        if not item:
            raise ValidationError(f"'{field}' cannot contain empty values")
        if len(item) > max_length:
            raise ValidationError(
                f"'{field}' values can be at most {max_length} characters"
            )
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def require_object(data: dict[str, Any], field: str) -> dict[str, Any]:
    """Read a nested JSON object field."""

    if field not in data or data[field] is None:
        raise ValidationError(f"'{field}' is required")
    value = data[field]
    if not isinstance(value, dict):
        raise ValidationError(f"'{field}' must be a JSON object")
    return value


def require_choice(data: dict[str, Any], field: str, choices: Sequence[str]) -> str:
    """Read a string and normalize it to one of ``choices``."""

    value = require_string(data, field).upper()
    allowed = {choice.upper() for choice in choices}
    if value not in allowed:
        raise ValidationError(f"'{field}' must be one of: {', '.join(sorted(allowed))}")
    return value


def name_key(value: str) -> str:
    """Normalization used for uniqueness checks (case-insensitive)."""

    return " ".join(value.split()).casefold()


def ensure_unique_name(
    records: Iterable[dict[str, Any]],
    name: str,
    *,
    field: str = "name",
    ignore_id: str | None = None,
    message: str = "name must be unique",
) -> None:
    """Raise :class:`ConflictError` if ``name`` is already used."""

    key = name_key(name)
    for record in records:
        if ignore_id is not None and record.get("id") == ignore_id:
            continue
        if name_key(str(record.get(field, ""))) == key:
            raise ConflictError(message)
