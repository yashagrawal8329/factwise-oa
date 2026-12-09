"""JSON HTTP views for the planner.

The views are intentionally thin: they translate JSON bodies/URL parameters
into calls on the concrete service classes (which extend the provided base
interfaces) and map domain exceptions to HTTP status codes.
"""

from __future__ import annotations

import json
import logging
from functools import lru_cache, wraps
from typing import Any, Callable

from django.conf import settings
from django.http import HttpRequest, JsonResponse
from django.views.decorators.http import require_http_methods

from core import (
    ConflictError,
    JsonStore,
    NotFoundError,
    PlannerError,
    StorageError,
    ValidationError,
)
from project_board import ProjectBoard
from team import Team
from user import User

logger = logging.getLogger(__name__)


@lru_cache(maxsize=16)
def _cached_store(db_dir: str, out_dir: str) -> JsonStore:
    return JsonStore(db_dir=db_dir, out_dir=out_dir)


def _store() -> JsonStore:
    return _cached_store(
        str(settings.PLANNER_DB_DIR),
        str(settings.PLANNER_OUT_DIR),
    )


def _payload(request: HttpRequest, **overrides: Any) -> str:
    """Decode a JSON object body and inject ids taken from the URL."""

    raw = request.body
    if raw:
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValidationError("request body must be valid JSON") from exc
        if not isinstance(body, dict):
            raise ValidationError("request body must be a JSON object")
    else:
        body = {}

    body.update(overrides)
    return json.dumps(body)


def _result(raw: str | None) -> Any:
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:  # pragma: no cover - programming error
        raise StorageError("service returned a malformed JSON response") from exc


def _error(exc: PlannerError, status: int) -> JsonResponse:
    return JsonResponse(
        {"error": str(exc), "type": exc.__class__.__name__},
        status=status,
    )


def api_endpoint(*methods: str) -> Callable:
    """Wrap a view with method checking, JSON encoding and error mapping."""

    def decorator(view: Callable) -> Callable:
        @require_http_methods(list(methods))
        @wraps(view)
        def wrapped(request: HttpRequest, *args: Any, **kwargs: Any) -> JsonResponse:
            try:
                return JsonResponse(
                    view(request, *args, **kwargs),
                    safe=False,
                    json_dumps_params={"ensure_ascii": False},
                )
            except ConflictError as exc:
                return _error(exc, 409)
            except NotFoundError as exc:
                return _error(exc, 404)
            except ValidationError as exc:
                return _error(exc, 400)
            except StorageError as exc:
                logger.exception("storage failure")
                return _error(exc, 500)
            except PlannerError as exc:
                return _error(exc, exc.status_code)
            except Exception:  # pragma: no cover - defensive
                logger.exception("unhandled planner error")
                return JsonResponse(
                    {"error": "internal server error", "type": "InternalError"},
                    status=500,
                )

        return wrapped

    return decorator


def index(request: HttpRequest) -> JsonResponse:
    """Small self-documenting landing page."""

    return JsonResponse(
        {
            "application": "Team Project Planner",
            "version": "1.0",
            "description": (
                "Django JSON API backed by local JSON files in the db/ folder."
            ),
            "endpoints": {
                "users": {
                    "list": "GET /api/users",
                    "create": "POST /api/users",
                    "describe": "GET /api/users/<id>",
                    "update": "PATCH /api/users/<id>",
                    "teams": "GET /api/users/<id>/teams",
                },
                "teams": {
                    "list": "GET /api/teams",
                    "create": "POST /api/teams",
                    "describe": "GET /api/teams/<id>",
                    "update": "PATCH /api/teams/<id>",
                    "list_users": "GET /api/teams/<id>/users",
                    "add_users": "POST /api/teams/<id>/users",
                    "remove_users": "DELETE /api/teams/<id>/users",
                },
                "boards": {
                    "list_open": "GET /api/boards?team_id=<id>",
                    "create": "POST /api/boards",
                    "describe": "GET /api/boards/<id>",
                    "close": "POST /api/boards/<id>/close",
                    "add_task": "POST /api/boards/<id>/tasks",
                    "list_tasks": "GET /api/boards/<id>/tasks",
                    "export": "GET /api/boards/<id>/export",
                },
                "tasks": {
                    "update_status": "PATCH /api/tasks/<id>/status",
                },
            },
        }
    )


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
@api_endpoint("GET", "POST")
def users(request: HttpRequest) -> Any:
    service = User(_store())
    if request.method == "POST":
        return _result(service.create_user(_payload(request)))
    return _result(service.list_users())


@api_endpoint("GET", "PATCH", "PUT")
def user_detail(request: HttpRequest, user_id: str) -> Any:
    service = User(_store())
    if request.method == "GET":
        return _result(service.describe_user(json.dumps({"id": user_id})))
    return _result(service.update_user(_payload(request, id=user_id)))


@api_endpoint("GET")
def user_teams(request: HttpRequest, user_id: str) -> Any:
    service = User(_store())
    return _result(service.get_user_teams(json.dumps({"id": user_id})))


# ---------------------------------------------------------------------------
# Teams
# ---------------------------------------------------------------------------
@api_endpoint("GET", "POST")
def teams(request: HttpRequest) -> Any:
    service = Team(_store())
    if request.method == "POST":
        return _result(service.create_team(_payload(request)))
    return _result(service.list_teams())


@api_endpoint("GET", "PATCH", "PUT")
def team_detail(request: HttpRequest, team_id: str) -> Any:
    service = Team(_store())
    if request.method == "GET":
        return _result(service.describe_team(json.dumps({"id": team_id})))
    return _result(service.update_team(_payload(request, id=team_id)))


@api_endpoint("GET", "POST", "DELETE")
def team_users(request: HttpRequest, team_id: str) -> Any:
    service = Team(_store())
    if request.method == "GET":
        return _result(service.list_team_users(json.dumps({"id": team_id})))
    if request.method == "POST":
        return _result(service.add_users_to_team(_payload(request, id=team_id)))
    return _result(service.remove_users_from_team(_payload(request, id=team_id)))


@api_endpoint("POST")
def team_users_remove(request: HttpRequest, team_id: str) -> Any:
    """Alternative to DELETE for clients that cannot send a DELETE body."""

    service = Team(_store())
    return _result(service.remove_users_from_team(_payload(request, id=team_id)))


# ---------------------------------------------------------------------------
# Boards and tasks
# ---------------------------------------------------------------------------
@api_endpoint("GET", "POST")
def boards(request: HttpRequest) -> Any:
    service = ProjectBoard(_store())
    if request.method == "POST":
        return _result(service.create_board(_payload(request)))

    team_id = request.GET.get("team_id") or request.GET.get("id")
    if not team_id:
        raise ValidationError("query parameter 'team_id' is required")
    return _result(service.list_boards(json.dumps({"id": team_id})))


@api_endpoint("GET")
def board_detail(request: HttpRequest, board_id: str) -> Any:
    service = ProjectBoard(_store())
    return _result(service.describe_board(json.dumps({"id": board_id})))


@api_endpoint("POST")
def board_close(request: HttpRequest, board_id: str) -> Any:
    service = ProjectBoard(_store())
    return _result(service.close_board(json.dumps({"id": board_id})))


@api_endpoint("GET", "POST")
def board_tasks(request: HttpRequest, board_id: str) -> Any:
    service = ProjectBoard(_store())
    if request.method == "GET":
        return _result(service.list_tasks(json.dumps({"board_id": board_id})))
    return _result(service.add_task(_payload(request, board_id=board_id)))


@api_endpoint("GET", "POST")
def board_export(request: HttpRequest, board_id: str) -> Any:
    service = ProjectBoard(_store())
    return _result(service.export_board(json.dumps({"id": board_id})))


@api_endpoint("PATCH", "PUT", "POST")
def task_status(request: HttpRequest, task_id: str) -> Any:
    service = ProjectBoard(_store())
    return _result(service.update_task_status(_payload(request, id=task_id)))
