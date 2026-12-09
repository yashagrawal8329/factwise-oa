"""Concrete implementation of the user APIs.

The class extends the provided :class:`user_base.UserBase` interface and
stores data through :class:`core.storage.JsonStore`.  Every method accepts a
JSON string exactly as described by the base class docstrings and returns a
JSON string.
"""

from __future__ import annotations

import json
from typing import Any

from core import (
    JsonStore,
    NotFoundError,
    ValidationError,
    ensure_unique_name,
    name_key,
    new_id,
    parse_request,
    require_id,
    require_string,
    timestamp_key,
    to_iso,
)
from user_base import UserBase

MAX_NAME = 64
MAX_DISPLAY_NAME = 64
# The update_user docstring allows a longer display name than create_user;
# each method enforces its own documented limit.
MAX_UPDATED_DISPLAY_NAME = 128


def _public_user(user: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": user.get("id"),
        "name": user.get("name"),
        "display_name": user.get("display_name"),
        "creation_time": user.get("creation_time"),
    }


class User(UserBase):
    """API implementation for creating and managing users."""

    def __init__(self, store: JsonStore | None = None) -> None:
        self.store = store or JsonStore()

    def create_user(self, request: str) -> str:
        payload = parse_request(request)
        name = require_string(payload, "name", max_length=MAX_NAME)
        display_name = require_string(
            payload, "display_name", max_length=MAX_DISPLAY_NAME
        )

        with self.store.transaction("users") as data:
            users = data["users"]
            ensure_unique_name(
                users.values(),
                name,
                message=f"user name '{name}' is already taken",
            )

            user_id = new_id("usr")
            users[user_id] = {
                "id": user_id,
                "name": name,
                "display_name": display_name,
                "creation_time": to_iso(),
            }

        return json.dumps({"id": user_id})

    def list_users(self) -> str:
        records = list(self.store.read("users").values())
        records.sort(key=lambda user: timestamp_key(user.get("creation_time")))
        return json.dumps([_public_user(user) for user in records])

    def describe_user(self, request: str) -> str:
        payload = parse_request(request)
        user_id = require_id(payload)

        users = self.store.read("users")
        user = users.get(user_id)
        if user is None:
            raise NotFoundError(f"user '{user_id}' was not found")

        result = _public_user(user)
        # The base docstring asks for a "description" field, but users only
        # have a display name.  Surface it under both names for compatibility.
        result["description"] = user.get("display_name")
        return json.dumps(result)

    def update_user(self, request: str) -> str:
        payload = parse_request(request)
        user_id = require_id(payload)
        update = payload.get("user")
        if not isinstance(update, dict):
            raise ValidationError("'user' must be a JSON object")

        with self.store.transaction("users") as data:
            users = data["users"]
            user = users.get(user_id)
            if user is None:
                raise NotFoundError(f"user '{user_id}' was not found")

            if update.get("name") is not None:
                new_name = require_string(update, "name", max_length=MAX_NAME)
                if name_key(new_name) != name_key(str(user.get("name", ""))):
                    raise ValidationError("user name cannot be updated")

            if update.get("display_name") is not None:
                user["display_name"] = require_string(
                    update,
                    "display_name",
                    max_length=MAX_UPDATED_DISPLAY_NAME,
                )

            result = _public_user(user)

        return json.dumps(result)

    def get_user_teams(self, request: str) -> str:
        payload = parse_request(request)
        user_id = require_id(payload)

        data = self.store.read_all("users", "teams")
        if user_id not in data["users"]:
            raise NotFoundError(f"user '{user_id}' was not found")

        teams = [
            {
                "id": team.get("id"),
                "name": team.get("name"),
                "description": team.get("description"),
                "creation_time": team.get("creation_time"),
                "admin": team.get("admin"),
            }
            for team in data["teams"].values()
            if user_id in (team.get("members") or []) or team.get("admin") == user_id
        ]
        teams.sort(key=lambda team: timestamp_key(team["creation_time"]))
        return json.dumps(teams)


# Friendly aliases for integrators that prefer an explicit service name.
UserService = User
