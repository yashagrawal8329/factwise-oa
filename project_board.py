"""Concrete implementation of the project board and task APIs."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from core import (
    ConflictError,
    JsonStore,
    NotFoundError,
    ValidationError,
    name_key,
    new_id,
    normalize_creation_time,
    optional_string,
    parse_request,
    require_choice,
    require_id,
    require_string,
    timestamp_key,
    to_iso,
    write_text_atomic,
)
from core.render import render_board
from project_board_base import ProjectBoardBase

MAX_NAME = 64
MAX_DESCRIPTION = 128
TASK_STATUSES = ("OPEN", "IN_PROGRESS", "COMPLETE")


def _read_board_id(payload: dict[str, Any]) -> str:
    """The base docstring omits board_id on add_task; accept common aliases."""

    for field in ("board_id", "board", "id"):
        if payload.get(field) is not None:
            return require_string(payload, field, max_length=128)
    raise ValidationError("'board_id' is required")


def _board_sort_key(board: dict[str, Any]) -> float:
    return timestamp_key(board.get("creation_time"))


def _task_sort_key(task: dict[str, Any]) -> float:
    return timestamp_key(task.get("creation_time"))


def _public_task(
    task: dict[str, Any], users: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    user = users.get(str(task.get("user_id", "")))
    assignee = None
    if user is not None:
        assignee = {
            "id": user.get("id"),
            "name": user.get("name"),
            "display_name": user.get("display_name"),
        }

    result = {
        "id": task.get("id"),
        "title": task.get("title"),
        "description": task.get("description"),
        "status": task.get("status"),
        "user_id": task.get("user_id"),
        "creation_time": task.get("creation_time"),
        "assignee": assignee,
    }
    if task.get("updated_time"):
        result["updated_time"] = task["updated_time"]
    return result


class ProjectBoard(ProjectBoardBase):
    """API implementation for boards, tasks and board exports."""

    def __init__(
        self,
        store: JsonStore | None = None,
        out_dir: str | None = None,
    ) -> None:
        self.store = store or JsonStore(out_dir=out_dir)
        self.out_dir = (
            Path(out_dir).expanduser().resolve() if out_dir else self.store.out_dir
        )

    def create_board(self, request: str) -> str:
        payload = parse_request(request)
        name = require_string(payload, "name", max_length=MAX_NAME)
        description = optional_string(
            payload, "description", max_length=MAX_DESCRIPTION
        )
        team_id = require_id(payload, "team_id")
        creation_time, _ = normalize_creation_time(payload)

        with self.store.transaction("teams", "boards") as data:
            if team_id not in data["teams"]:
                raise NotFoundError(f"team '{team_id}' was not found")

            boards = data["boards"]
            key = name_key(name)
            if any(
                board.get("team_id") == team_id
                and name_key(str(board.get("name", ""))) == key
                for board in boards.values()
            ):
                raise ConflictError(f"board name '{name}' is already used by this team")

            board_id = new_id("brd")
            boards[board_id] = {
                "id": board_id,
                "name": name,
                "description": description,
                "team_id": team_id,
                "creation_time": creation_time,
                "status": "OPEN",
                "end_time": None,
                "task_ids": [],
            }

        return json.dumps({"id": board_id})

    def close_board(self, request: str) -> str:
        payload = parse_request(request)
        board_id = require_id(payload)

        with self.store.transaction("boards", "tasks") as data:
            board = data["boards"].get(board_id)
            if board is None:
                raise NotFoundError(f"board '{board_id}' was not found")
            if board.get("status") == "CLOSED":
                raise ConflictError(f"board '{board_id}' is already closed")

            tasks = data["tasks"]
            incomplete = []
            for task_id in board.get("task_ids") or []:
                task = tasks.get(task_id)
                if task is None or task.get("status") != "COMPLETE":
                    incomplete.append(task_id)

            if incomplete:
                raise ValidationError(
                    "board cannot be closed: "
                    f"{len(incomplete)} task(s) are not COMPLETE"
                )

            end_time = to_iso()
            board["status"] = "CLOSED"
            board["end_time"] = end_time

        return json.dumps({"id": board_id, "status": "CLOSED", "end_time": end_time})

    def add_task(self, request: str) -> str:
        payload = parse_request(request)
        board_id = _read_board_id(payload)
        title = require_string(payload, "title", max_length=MAX_NAME)
        description = optional_string(
            payload, "description", max_length=MAX_DESCRIPTION
        )
        user_id = require_id(payload, "user_id")
        creation_time, _ = normalize_creation_time(payload)

        with self.store.transaction("boards", "tasks", "users") as data:
            board = data["boards"].get(board_id)
            if board is None:
                raise NotFoundError(f"board '{board_id}' was not found")
            if board.get("status") != "OPEN":
                raise ConflictError("tasks can only be added to an OPEN board")
            if user_id not in data["users"]:
                raise ValidationError(f"user '{user_id}' does not exist")

            tasks = data["tasks"]
            key = name_key(title)
            if any(
                name_key(str(tasks[task_id].get("title", ""))) == key
                for task_id in board.get("task_ids") or []
                if task_id in tasks
            ):
                raise ConflictError(
                    f"task title '{title}' is already used on this board"
                )

            task_id = new_id("tsk")
            tasks[task_id] = {
                "id": task_id,
                "board_id": board_id,
                "title": title,
                "description": description,
                "user_id": user_id,
                "creation_time": creation_time,
                "status": "OPEN",
            }
            board.setdefault("task_ids", []).append(task_id)

        return json.dumps({"id": task_id})

    def update_task_status(self, request: str) -> str:
        payload = parse_request(request)
        task_id = require_id(payload)
        status = require_choice(payload, "status", TASK_STATUSES)

        with self.store.transaction("boards", "tasks") as data:
            task = data["tasks"].get(task_id)
            if task is None:
                raise NotFoundError(f"task '{task_id}' was not found")

            board = data["boards"].get(task.get("board_id"))
            if board is None:
                raise NotFoundError(
                    f"board '{task.get('board_id')}' for task '{task_id}' was not found"
                )
            if board.get("status") != "OPEN":
                raise ConflictError("tasks on a closed board cannot be updated")

            task["status"] = status
            task["updated_time"] = to_iso()

        return json.dumps({"id": task_id, "status": status})

    def list_boards(self, request: str) -> str:
        payload = parse_request(request)
        team_id = require_id(payload)

        data = self.store.read_all("teams", "boards")
        if team_id not in data["teams"]:
            raise NotFoundError(f"team '{team_id}' was not found")

        boards = [
            board
            for board in data["boards"].values()
            if board.get("team_id") == team_id and board.get("status") == "OPEN"
        ]
        boards.sort(key=_board_sort_key)
        return json.dumps(
            [{"id": board.get("id"), "name": board.get("name")} for board in boards]
        )

    def export_board(self, request: str) -> str:
        payload = parse_request(request)
        board_id = require_id(payload)

        data = self.store.read_all("boards", "teams", "tasks", "users")
        board = data["boards"].get(board_id)
        if board is None:
            raise NotFoundError(f"board '{board_id}' was not found")

        team = data["teams"].get(board.get("team_id"))
        tasks = [
            data["tasks"][task_id]
            for task_id in board.get("task_ids") or []
            if task_id in data["tasks"]
        ]
        tasks.sort(key=_task_sort_key)

        content = render_board(board, team, tasks, data["users"])

        slug = re.sub(r"[^A-Za-z0-9._-]+", "-", str(board.get("name", "")))
        slug = slug.strip("-._").lower()[:48] or "board"
        short_id = str(board_id).split("_")[-1][:10]
        filename = f"board_{slug}_{short_id}.txt"

        write_text_atomic(self.out_dir / filename, content)
        return json.dumps({"out_file": filename})

    # ------------------------------------------------------------------
    # Extensions beyond the base interface, exposed by the HTTP API.
    # ------------------------------------------------------------------
    def describe_board(self, request: str) -> str:
        payload = parse_request(request)
        board_id = require_id(payload)

        data = self.store.read_all("boards", "teams", "tasks", "users")
        board = data["boards"].get(board_id)
        if board is None:
            raise NotFoundError(f"board '{board_id}' was not found")

        team = data["teams"].get(board.get("team_id"))
        tasks = [
            data["tasks"][task_id]
            for task_id in board.get("task_ids") or []
            if task_id in data["tasks"]
        ]
        tasks.sort(key=_task_sort_key)

        return json.dumps(
            {
                "id": board.get("id"),
                "name": board.get("name"),
                "description": board.get("description"),
                "team_id": board.get("team_id"),
                "team": (
                    {"id": team.get("id"), "name": team.get("name")} if team else None
                ),
                "status": board.get("status"),
                "creation_time": board.get("creation_time"),
                "end_time": board.get("end_time"),
                "progress": {
                    "total": len(tasks),
                    "complete": sum(
                        1 for task in tasks if task.get("status") == "COMPLETE"
                    ),
                },
                "tasks": [_public_task(task, data["users"]) for task in tasks],
            }
        )

    def list_tasks(self, request: str) -> str:
        payload = parse_request(request)
        board_id = _read_board_id(payload)

        data = self.store.read_all("boards", "tasks", "users")
        board = data["boards"].get(board_id)
        if board is None:
            raise NotFoundError(f"board '{board_id}' was not found")

        tasks = [
            data["tasks"][task_id]
            for task_id in board.get("task_ids") or []
            if task_id in data["tasks"]
        ]
        tasks.sort(key=_task_sort_key)
        return json.dumps([_public_task(task, data["users"]) for task in tasks])


ProjectBoardService = ProjectBoard
Board = ProjectBoard
