"""Opaque identifier generation."""

import uuid


def new_id(prefix: str) -> str:
    """Return a short, readable, collision-resistant identifier.

    A full UUID4 hex string is used so that ids remain unique even if the
    application is restarted or the data files are copied between machines.
    The prefix makes raw storage files easier to inspect.
    """

    return f"{prefix}_{uuid.uuid4().hex}"
