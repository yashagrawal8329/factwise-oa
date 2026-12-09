"""URL routes for the planner API.

Trailing slashes are optional (``APPEND_SLASH`` is disabled) so the API works
with both ``/api/users`` and ``/api/users/``.
"""

from django.urls import re_path

from . import views

app_name = "api"

urlpatterns = [
    # Users
    re_path(r"^users/?$", views.users, name="users"),
    re_path(r"^users/(?P<user_id>[^/]+)/?$", views.user_detail, name="user-detail"),
    re_path(
        r"^users/(?P<user_id>[^/]+)/teams/?$",
        views.user_teams,
        name="user-teams",
    ),
    # Teams
    re_path(r"^teams/?$", views.teams, name="teams"),
    re_path(r"^teams/(?P<team_id>[^/]+)/?$", views.team_detail, name="team-detail"),
    re_path(
        r"^teams/(?P<team_id>[^/]+)/users/remove/?$",
        views.team_users_remove,
        name="team-users-remove",
    ),
    re_path(
        r"^teams/(?P<team_id>[^/]+)/users/?$",
        views.team_users,
        name="team-users",
    ),
    # Boards
    re_path(r"^boards/?$", views.boards, name="boards"),
    re_path(
        r"^boards/(?P<board_id>[^/]+)/close/?$",
        views.board_close,
        name="board-close",
    ),
    re_path(
        r"^boards/(?P<board_id>[^/]+)/tasks/?$",
        views.board_tasks,
        name="board-tasks",
    ),
    re_path(
        r"^boards/(?P<board_id>[^/]+)/export/?$",
        views.board_export,
        name="board-export",
    ),
    re_path(
        r"^boards/(?P<board_id>[^/]+)/?$",
        views.board_detail,
        name="board-detail",
    ),
    # Tasks
    re_path(
        r"^tasks/(?P<task_id>[^/]+)/status/?$",
        views.task_status,
        name="task-status",
    ),
]
