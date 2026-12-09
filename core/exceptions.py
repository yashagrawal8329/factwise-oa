"""Domain exceptions used by the planner service layer.

The three public API documents ask for exceptions on invalid input, so the
services raise these instead of returning error payloads.  The HTTP layer maps
them to sensible status codes in :mod:`api.views`.
"""


class PlannerError(Exception):
    """Base class for all expected planner failures."""

    status_code = 400


class ValidationError(PlannerError, ValueError):
    """The request is malformed or violates a documented constraint."""

    status_code = 400


class NotFoundError(PlannerError, LookupError):
    """A requested user, team, board or task does not exist."""

    status_code = 404


class ConflictError(ValidationError):
    """The request is valid but conflicts with existing data (e.g. a name)."""

    status_code = 409


class StorageError(PlannerError):
    """The on-disk store could not be read or written."""

    status_code = 500
