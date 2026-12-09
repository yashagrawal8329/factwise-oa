"""Creative plain-text rendering for :meth:`ProjectBoard.export_board`.

The output is intentionally dependency-free (standard library only) and uses
box drawing, grouped task sections and a progress bar to make the export easy
to read in a terminal or a text editor.
"""

from __future__ import annotations

import textwrap
from typing import Any, Iterable

from .timeutils import to_iso

WIDTH = 80
STATUS_ORDER = ("OPEN", "IN_PROGRESS", "COMPLETE")
STATUS_LABELS = {
    "OPEN": "○ OPEN",
    "IN_PROGRESS": "◐ IN PROGRESS",
    "COMPLETE": "● COMPLETE",
}


def _clean(value: Any) -> str:
    """Collapse whitespace so a value always fits on one rendered line."""

    return " ".join(str(value).split())


def _wrap(value: Any, width: int) -> list[str]:
    text = _clean(value)
    if not text:
        return []
    return textwrap.wrap(
        text, width=max(10, width), break_long_words=True, break_on_hyphens=False
    )


def _rule(char: str = "─") -> str:
    return char * WIDTH


def _progress_bar(done: int, total: int) -> str:
    ratio = (done / total) if total else 0.0
    filled = round(ratio * 24)
    bar = "█" * filled + "░" * (24 - filled)
    percent = round(ratio * 100)
    return f"[{bar}] {done}/{total} complete ({percent}%)"


def _task_lines(
    task: dict[str, Any],
    users: dict[str, dict[str, Any]],
) -> list[str]:
    status = task.get("status", "OPEN")
    mark = "[x]" if status == "COMPLETE" else "[ ]"
    title = _clean(task.get("title", "(untitled task)"))
    lines = [f"  {mark} {title}"]

    user = users.get(str(task.get("user_id", "")))
    if user:
        assignee = f"{_clean(user.get('name', 'unknown'))} <{user.get('id', task.get('user_id'))}>"
    else:
        assignee = f"unknown <{task.get('user_id', 'n/a')}>"
    lines.append(f"      id       : {task.get('id', 'n/a')}")
    lines.append(f"      assignee : {assignee}")
    lines.append(f"      created  : {task.get('creation_time', 'n/a')}")

    description = _wrap(task.get("description", ""), WIDTH - 17)
    if description:
        lines.append("      details  :")
        lines.extend(f"        {line}" for line in description)
    return lines


def render_board(
    board: dict[str, Any],
    team: dict[str, Any] | None,
    tasks: Iterable[dict[str, Any]],
    users: dict[str, dict[str, Any]],
    *,
    exported_at: str | None = None,
) -> str:
    """Render a board, its metadata and its tasks as a presentable text file."""

    task_list = list(tasks)
    done = sum(1 for task in task_list if task.get("status") == "COMPLETE")
    now = exported_at or to_iso()

    lines: list[str] = []
    lines.append("╔" + "═" * (WIDTH - 2) + "╗")
    lines.append("║" + " PROJECT BOARD ".center(WIDTH - 2) + "║")
    lines.append("╠" + "═" * (WIDTH - 2) + "╣")
    for title_line in _wrap(board.get("name", "(untitled board)"), WIDTH - 4):
        lines.append("║ " + title_line.ljust(WIDTH - 3) + "║")
    lines.append("╚" + "═" * (WIDTH - 2) + "╝")
    lines.append("")

    team_name = _clean(team.get("name", "(deleted team)")) if team else "(deleted team)"
    lines.append(f"  Team        : {team_name}")
    lines.append(f"  Board ID    : {board.get('id', 'n/a')}")
    lines.append(f"  Status      : {_clean(board.get('status', 'OPEN'))}")
    lines.append(f"  Created     : {board.get('creation_time', 'n/a')}")
    if board.get("end_time"):
        lines.append(f"  Closed      : {board.get('end_time')}")
    if team:
        lines.append(f"  Team admin  : {team.get('admin', 'n/a')}")

    description = _wrap(board.get("description", ""), WIDTH - 17)
    if description:
        lines.append("  Description :")
        lines.extend(f"    {line}" for line in description)

    lines.append("")
    lines.append(f"  Progress    : {_progress_bar(done, len(task_list))}")
    lines.append("")

    grouped: dict[str, list[dict[str, Any]]] = {status: [] for status in STATUS_ORDER}
    for task in task_list:
        grouped.setdefault(str(task.get("status", "OPEN")), []).append(task)

    if not task_list:
        lines.append(_rule())
        lines.append("  No tasks on this board yet.")
    else:
        for status in STATUS_ORDER:
            group = grouped.get(status, [])
            if not group:
                continue
            lines.append(_rule())
            lines.append(f"  {STATUS_LABELS.get(status, status)}  ({len(group)})")
            lines.append(_rule("╌"))
            for index, task in enumerate(group):
                lines.extend(_task_lines(task, users))
                if index != len(group) - 1:
                    lines.append("")

        for status, group in grouped.items():
            if status in STATUS_ORDER or not group:
                continue
            lines.append(_rule())
            lines.append(f"  {status}  ({len(group)})")
            lines.append(_rule("╌"))
            for task in group:
                lines.extend(_task_lines(task, users))

    lines.append("")
    lines.append(_rule("═"))
    lines.append(f"  Exported {now}")
    lines.append("  Generated by the FactWise Team Project Planner")
    return "\n".join(lines) + "\n"
