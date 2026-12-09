"""Concrete implementation of the team APIs."""

from __future__ import annotations

import json
from typing import Any

from core import (
    ConflictError,
    JsonStore,
    NotFoundError,
    ValidationError,
    ensure_unique_name,
    name_key,
    new_id,
    optional_string,
    parse_request,
    require_id,
    require_list_of_strings,
    require_string,
    timestamp_key,
    to_iso,
)
from team_base import TeamBase

MAX_NAME = 64
MAX_DESCRIPTION = 128
MAX_MEMBERS = 50


def _public_team(team: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": team.get("id"),
        "name": team.get("name"),
        "description": team.get("description"),
        "creation_time": team.get("creation_time"),
        "admin": team.get("admin"),
    }


class Team(TeamBase):
    """API implementation for creating and managing teams."""

    def __init__(self, store: JsonStore | None = None) -> None:
        self.store = store or JsonStore()

    def create_team(self, request: str) -> str:
        payload = parse_request(request)
        name = require_string(payload, "name", max_length=MAX_NAME)
        description = optional_string(
            payload, "description", max_length=MAX_DESCRIPTION
        )
        admin = require_id(payload, "admin")

        with self.store.transaction("users", "teams") as data:
            if admin not in data["users"]:
                raise ValidationError(f"admin user '{admin}' does not exist")

            teams = data["teams"]
            ensure_unique_name(
                teams.values(),
                name,
                message=f"team name '{name}' is already taken",
            )

            team_id = new_id("team")
            teams[team_id] = {
                "id": team_id,
                "name": name,
                "description": description,
                "admin": admin,
                "creation_time": to_iso(),
                "members": [],
            }

        return json.dumps({"id": team_id})

    def list_teams(self) -> str:
        records = list(self.store.read("teams").values())
        records.sort(key=lambda team: timestamp_key(team.get("creation_time")))
        return json.dumps([_public_team(team) for team in records])

    def describe_team(self, request: str) -> str:
        payload = parse_request(request)
        team_id = require_id(payload)

        teams = self.store.read("teams")
        team = teams.get(team_id)
        if team is None:
            raise NotFoundError(f"team '{team_id}' was not found")
        return json.dumps(_public_team(team))

    def update_team(self, request: str) -> str:
        payload = parse_request(request)
        team_id = require_id(payload)
        update = payload.get("team")
        if not isinstance(update, dict):
            raise ValidationError("'team' must be a JSON object")

        with self.store.transaction("users", "teams") as data:
            teams = data["teams"]
            team = teams.get(team_id)
            if team is None:
                raise NotFoundError(f"team '{team_id}' was not found")

            if update.get("name") is not None:
                new_name = require_string(update, "name", max_length=MAX_NAME)
                ensure_unique_name(
                    teams.values(),
                    new_name,
                    ignore_id=team_id,
                    message=f"team name '{new_name}' is already taken",
                )
                team["name"] = new_name

            if update.get("description") is not None:
                team["description"] = optional_string(
                    update, "description", max_length=MAX_DESCRIPTION
                )

            if update.get("admin") is not None:
                admin = require_id(update, "admin")
                if admin not in data["users"]:
                    raise ValidationError(f"admin user '{admin}' does not exist")
                team["admin"] = admin

            result = _public_team(team)

        return json.dumps(result)

    def add_users_to_team(self, request: str) -> str:
        payload = parse_request(request)
        team_id = require_id(payload)
        user_ids = require_list_of_strings(payload, "users")

        with self.store.transaction("users", "teams") as data:
            teams = data["teams"]
            team = teams.get(team_id)
            if team is None:
                raise NotFoundError(f"team '{team_id}' was not found")

            missing = [user_id for user_id in user_ids if user_id not in data["users"]]
            if missing:
                raise ValidationError(
                    "unknown user id(s): " + ", ".join(sorted(missing))
                )

            members = team.setdefault("members", [])
            additions = [user_id for user_id in user_ids if user_id not in members]
            if len(members) + len(additions) > MAX_MEMBERS:
                raise ConflictError(f"a team can have at most {MAX_MEMBERS} users")

            members.extend(additions)
            result = {"id": team_id, "users": list(members)}

        return json.dumps(result)

    def remove_users_from_team(self, request: str) -> str:
        payload = parse_request(request)
        team_id = require_id(payload)
        user_ids = require_list_of_strings(payload, "users")

        with self.store.transaction("users", "teams") as data:
            teams = data["teams"]
            team = teams.get(team_id)
            if team is None:
                raise NotFoundError(f"team '{team_id}' was not found")

            missing = [user_id for user_id in user_ids if user_id not in data["users"]]
            if missing:
                raise ValidationError(
                    "unknown user id(s): " + ", ".join(sorted(missing))
                )

            removed = set(user_ids)
            team["members"] = [
                user_id
                for user_id in (team.get("members") or [])
                if user_id not in removed
            ]
            result = {"id": team_id, "users": list(team["members"])}

        return json.dumps(result)

    def list_team_users(self, request: str) -> str:
        payload = parse_request(request)
        team_id = require_id(payload)

        data = self.store.read_all("teams", "users")
        team = data["teams"].get(team_id)
        if team is None:
            raise NotFoundError(f"team '{team_id}' was not found")

        users = data["users"]
        rows = []
        for user_id in team.get("members") or []:
            user = users.get(user_id)
            if user is None:
                continue
            rows.append(
                {
                    "id": user.get("id"),
                    "name": user.get("name"),
                    "display_name": user.get("display_name"),
                }
            )

        rows.sort(key=lambda row: name_key(str(row["name"] or "")))
        return json.dumps(rows)


TeamService = Team
