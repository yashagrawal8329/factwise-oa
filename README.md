# Team Project Planner

A Django JSON API for managing **users**, **teams**, **project boards** and **tasks**, with
local file persistence under `db/` and human-readable board exports under `out/`.

The concrete service classes extend the provided base interfaces:

| Base interface | Concrete class | Module |
| --- | --- | --- |
| `UserBase` | `User` | `user.py` |
| `TeamBase` | `Team` | `team.py` |
| `ProjectBoardBase` | `ProjectBoard` | `project_board.py` |

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python manage.py test              # run the full test suite
python manage.py runserver         # API at http://127.0.0.1:8000/
```

Open `http://127.0.0.1:8000/` for a JSON index of every endpoint.
Set `PLANNER_DB_DIR` or `PLANNER_OUT_DIR` to override the storage/export folders.

## What was built

* **Django** serves the HTTP API (plain `JsonResponse` views — no DRF dependency).
* **A service layer** contains all business rules in `user.py`, `team.py` and
  `project_board.py`. Each class extends its provided base class and accepts/returns
  JSON strings exactly like the base interface.
* **JSON file persistence** in `db/`. One file per collection (`users.json`,
  `teams.json`, `boards.json`, `tasks.json`), keyed by id for O(1) lookups.
* **Safe writes**: a per-directory thread lock plus an OS `flock`, followed by
  `os.fsync` and `os.replace`, so concurrent requests never see a half-written file.
* **A creative export**: `export_board` writes a bordered, grouped, progress-bar
  text report to `out/`.
* **Validation exceptions** (`ValidationError`, `ConflictError`, `NotFoundError`)
  are raised by the services and mapped to `400`, `409` and `404` by the HTTP layer.
* **Tests** cover the constraints, the full API flow, persistence and concurrent writes.

## Project layout

```text
.
├── manage.py
├── planner/                 # Django project (settings, URLs, WSGI/ASGI)
├── api/                     # Django app: views, routes, HTTP tests
├── core/                    # storage, validation, ids, time helpers, exporter
├── user.py                  # concrete User service
├── team.py                  # concrete Team service
├── project_board.py         # concrete ProjectBoard service
├── user_base.py             # provided interfaces (unchanged)
├── team_base.py
├── project_board_base.py
├── tests/                   # service-layer tests
├── db/                      # generated JSON data (not committed / zipped)
├── out/                     # generated board exports
├── requirements.txt
└── README.md
```

## HTTP API

All request and response bodies are JSON. Successful calls return `200`; errors return
`{"error": "...", "type": "..."}` with an appropriate status code.

### Users

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/users` | List users |
| `POST` | `/api/users` | Create a user |
| `GET` | `/api/users/<id>` | Describe a user |
| `PATCH`/`PUT` | `/api/users/<id>` | Update a user's display name |
| `GET` | `/api/users/<id>/teams` | Teams the user belongs to or administers |

### Teams

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/teams` | List teams |
| `POST` | `/api/teams` | Create a team |
| `GET` | `/api/teams/<id>` | Describe a team |
| `PATCH`/`PUT` | `/api/teams/<id>` | Update name/description/admin |
| `GET` | `/api/teams/<id>/users` | List team members |
| `POST` | `/api/teams/<id>/users` | Add users (max 50 members) |
| `DELETE` | `/api/teams/<id>/users` | Remove users (JSON body: `{"users": [...]}`) |
| `POST` | `/api/teams/<id>/users/remove` | Same as above for clients that cannot send a DELETE body |

### Boards and tasks

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/boards?team_id=<id>` | List a team's **open** boards |
| `POST` | `/api/boards` | Create a board |
| `GET` | `/api/boards/<id>` | Board detail with tasks and progress |
| `POST` | `/api/boards/<id>/close` | Close a board (all tasks must be `COMPLETE`) |
| `GET` | `/api/boards/<id>/tasks` | List tasks |
| `POST` | `/api/boards/<id>/tasks` | Add a task (max 64-char title, 128-char description) |
| `GET`/`POST` | `/api/boards/<id>/export` | Write and return a text export |
| `PATCH`/`PUT`/`POST` | `/api/tasks/<id>/status` | Set `OPEN`, `IN_PROGRESS` or `COMPLETE` |

### Example flow

```bash
# Create two users
curl -s -X POST localhost:8000/api/users \
  -H 'Content-Type: application/json' \
  -d '{"name": "Alice", "display_name": "Ali"}'
# -> {"id": "usr_..."}

curl -s -X POST localhost:8000/api/users \
  -H 'Content-Type: application/json' \
  -d '{"name": "Bob", "display_name": "Bobby"}'

# Create a team (use the user id returned above)
curl -s -X POST localhost:8000/api/teams \
  -H 'Content-Type: application/json' \
  -d '{"name": "Falcon", "description": "Delivery team", "admin": "usr_..."}'

# Add members
curl -s -X POST localhost:8000/api/teams/team_.../users \
  -H 'Content-Type: application/json' \
  -d '{"users": ["usr_...", "usr_..."]}'

# Create a board, add a task and move it to COMPLETE
curl -s -X POST localhost:8000/api/boards \
  -H 'Content-Type: application/json' \
  -d '{"name": "Apollo", "description": "Launch", "team_id": "team_..."}'

curl -s -X POST localhost:8000/api/boards/brd_.../tasks \
  -H 'Content-Type: application/json' \
  -d '{"title": "Write spec", "description": "Draft requirements", "user_id": "usr_..."}'

curl -s -X PATCH localhost:8000/api/tasks/tsk_.../status \
  -H 'Content-Type: application/json' -d '{"status": "COMPLETE"}'

# Close and export
curl -s -X POST localhost:8000/api/boards/brd_.../close
curl -s localhost:8000/api/boards/brd_.../export
# -> {"out_file": "board_apollo_....txt"}   (written to out/)
```

The same functionality is available directly from Python:

```python
from user import User
from team import Team
from project_board import ProjectBoard

users = User()
print(users.create_user('{"name": "Alice", "display_name": "Ali"}'))

teams = Team()
print(teams.list_teams())

boards = ProjectBoard()
print(boards.list_boards('{"id": "team_..."}'))
```

## Storage format

Each file is a JSON object mapping id to a record:

```json
{
  "usr_...": {
    "id": "usr_...",
    "name": "Alice",
    "display_name": "Ali",
    "creation_time": "2024-05-01T09:30:00+00:00"
  }
}
```

Boards keep an ordered `task_ids` list, so rendering a board reads only its own tasks.
No storage detail leaks into the API.

## Design decisions and assumptions

**Django with plain views.** Django is required by the brief; plain `JsonResponse`
views keep the dependency surface small and make the service layer usable without HTTP.

**Service layer mirrors the base classes.** The classes are not Django models because the
brief explicitly requires local file storage. Keeping the base classes untouched lets the
same code be used directly in tests or from a script.

**Local JSON files.** JSON is transparent, requires no server and is easy to inspect.
UUID-based ids avoid collisions after restarts. Writes use atomic replacement and file
locking for concurrent workers.

**Validation.** All constraints from the docstrings are enforced: uniqueness, 64/128
character limits, the 50-member team cap, board/task status transitions, and closing a
board only when every task is `COMPLETE`. Invalid input raises a domain exception rather
than returning a success-shaped error object.

**Case-insensitive uniqueness.** User names, team names and per-team board names (and
per-board task titles) are compared case-insensitively after trimming. This is stricter
than an exact string comparison and avoids confusing duplicates.

**Docstring inconsistencies.** The base docs have a few gaps; these choices keep the API
usable without changing the provided interfaces:

* `add_task` does not mention a board id. The API requires `board_id` (also accepts
  `board` or `id` as aliases), because a task cannot be attached to a board otherwise.
* `describe_user` asks for a `description` field although users have only a display name.
  The response includes both `display_name` and `description` (same value).
* `create_user` limits display names to 64 characters, while `update_user` says 128.
  Each endpoint enforces its own documented limit.
* `description` is optional for teams, boards and tasks and defaults to an empty string.
* A team admin is a management role, not an implicit member; add the admin explicitly if
  they should appear in `list_team_users`. `get_user_teams` does include teams a user
  administers.
* Any existing user can be assigned a task; team membership is not required.
* A board with zero tasks can be closed (the "all tasks complete" condition is vacuously
  true). Closed boards are immutable: no new tasks and no status updates.
* `creation_time` accepts any ISO-8601 value (for example `2024-05-01 09:30:00` or
  `2024-05-01T09:30:00Z`) and is stored as supplied; missing values default to UTC now.
* List responses include an `id` field even where the base docs omit it, so resources can
  be addressed in subsequent calls.
* Authentication/authorization and delete endpoints are outside the brief.

## Tests

```bash
python manage.py test -v 2
```

The suite covers CRUD for all three domains, every documented constraint, case-insensitive
duplicates, board export contents, persistence across service instances, and concurrent
user creation through the shared JSON store.
