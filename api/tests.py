"""HTTP-level tests for the Django API."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from django.test import SimpleTestCase, override_settings


class ApiTests(SimpleTestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.db_dir = root / "db"
        self.out_dir = root / "out"
        self._override = override_settings(
            PLANNER_DB_DIR=str(self.db_dir),
            PLANNER_OUT_DIR=str(self.out_dir),
        )
        self._override.enable()
        self.addCleanup(self.temp_dir.cleanup)
        self.addCleanup(self._override.disable)

    # Helpers ---------------------------------------------------------
    def post_json(self, path: str, payload: dict | None = None):
        return self.client.post(
            path,
            data=json.dumps(payload or {}),
            content_type="application/json",
        )

    def patch_json(self, path: str, payload: dict | None = None):
        return self.client.patch(
            path,
            data=json.dumps(payload or {}),
            content_type="application/json",
        )

    def delete_json(self, path: str, payload: dict | None = None):
        return self.client.delete(
            path,
            data=json.dumps(payload or {}),
            content_type="application/json",
        )

    def create_user(self, name: str, display_name: str = "Display") -> str:
        response = self.post_json(
            "/api/users", {"name": name, "display_name": display_name}
        )
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["id"]

    # Tests -----------------------------------------------------------
    def test_end_to_end_flow(self) -> None:
        index = self.client.get("/")
        self.assertEqual(index.status_code, 200)
        self.assertIn("endpoints", index.json())

        alice = self.create_user("Alice")
        bob = self.create_user("Bob", "Bobby")

        response = self.post_json(
            "/api/teams",
            {"name": "Falcon", "description": "Delivery", "admin": alice},
        )
        self.assertEqual(response.status_code, 200, response.content)
        team_id = response.json()["id"]

        response = self.post_json(
            f"/api/teams/{team_id}/users", {"users": [alice, bob]}
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(len(response.json()["users"]), 2)

        users = self.client.get(f"/api/teams/{team_id}/users").json()
        self.assertEqual({user["id"] for user in users}, {alice, bob})

        response = self.post_json(
            "/api/boards",
            {
                "name": "Apollo",
                "description": "Launch",
                "team_id": team_id,
                "creation_time": "2024-05-01 09:30:00",
            },
        )
        self.assertEqual(response.status_code, 200, response.content)
        board_id = response.json()["id"]

        response = self.post_json(
            f"/api/boards/{board_id}/tasks",
            {
                "title": "Write spec",
                "description": "The first task",
                "user_id": alice,
                "creation_time": "2024-05-02 10:00:00",
            },
        )
        self.assertEqual(response.status_code, 200, response.content)
        task_id = response.json()["id"]

        response = self.patch_json(
            f"/api/tasks/{task_id}/status", {"status": "COMPLETE"}
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["status"], "COMPLETE")

        board = self.client.get(f"/api/boards/{board_id}").json()
        self.assertEqual(board["progress"], {"total": 1, "complete": 1})

        response = self.post_json(f"/api/boards/{board_id}/close")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["status"], "CLOSED")

        boards = self.client.get(f"/api/boards?team_id={team_id}").json()
        self.assertEqual(boards, [])

        response = self.client.get(f"/api/boards/{board_id}/export")
        self.assertEqual(response.status_code, 200, response.content)
        out_file = self.out_dir / response.json()["out_file"]
        self.assertTrue(out_file.exists())
        content = out_file.read_text(encoding="utf-8")
        self.assertIn("Apollo", content)
        self.assertIn("Write spec", content)

        # Update endpoints
        response = self.patch_json(
            f"/api/users/{alice}", {"user": {"display_name": "Ally"}}
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["display_name"], "Ally")

        response = self.patch_json(
            f"/api/teams/{team_id}",
            {"team": {"description": "Updated description"}},
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["description"], "Updated description")

        # Remove one member using DELETE with a JSON body.
        response = self.delete_json(f"/api/teams/{team_id}/users", {"users": [bob]})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["users"], [alice])

    def test_error_mapping(self) -> None:
        alice = self.create_user("Alice")

        duplicate = self.post_json(
            "/api/users", {"name": "alice", "display_name": "Again"}
        )
        self.assertEqual(duplicate.status_code, 409)

        missing = self.client.get("/api/users/does-not-exist")
        self.assertEqual(missing.status_code, 404)

        invalid = self.post_json(
            "/api/teams", {"name": "Falcon", "description": "", "admin": "nope"}
        )
        self.assertEqual(invalid.status_code, 400)

        bad_json = self.client.post(
            "/api/users", data="{not json", content_type="application/json"
        )
        self.assertEqual(bad_json.status_code, 400)

        missing_query = self.client.get("/api/boards")
        self.assertEqual(missing_query.status_code, 400)

        method_not_allowed = self.client.put("/api/users")
        self.assertEqual(method_not_allowed.status_code, 405)

        response = self.post_json(
            "/api/teams",
            {"name": "Falcon", "description": "Delivery", "admin": alice},
        )
        team_id = response.json()["id"]
        board_response = self.post_json(
            "/api/boards", {"name": "Board", "description": "", "team_id": team_id}
        )
        board_id = board_response.json()["id"]
        task_response = self.post_json(
            f"/api/boards/{board_id}/tasks",
            {"title": "Task", "description": "", "user_id": alice},
        )
        task_id = task_response.json()["id"]

        not_complete = self.post_json(f"/api/boards/{board_id}/close")
        self.assertEqual(not_complete.status_code, 400)

        bad_status = self.patch_json(f"/api/tasks/{task_id}/status", {"status": "DONE"})
        self.assertEqual(bad_status.status_code, 400)

    def test_data_persists_in_db_folder(self) -> None:
        alice = self.create_user("Alice")
        self.assertTrue((self.db_dir / "users.json").exists())

        # A second request uses the same on-disk store and sees the record.
        described = self.client.get(f"/api/users/{alice}")
        self.assertEqual(described.status_code, 200)
        self.assertEqual(described.json()["name"], "Alice")

        # The export is confined to the configured out folder.
        response = self.post_json(
            "/api/teams", {"name": "Team", "description": "", "admin": alice}
        )
        team_id = response.json()["id"]
        board = self.post_json(
            "/api/boards", {"name": "Board", "description": "", "team_id": team_id}
        )
        board_id = board.json()["id"]
        export = self.client.get(f"/api/boards/{board_id}/export")
        self.assertEqual(export.status_code, 200)
        exported_path = Path(self.out_dir) / export.json()["out_file"]
        self.assertTrue(str(exported_path).startswith(str(self.out_dir)))
        self.assertTrue(exported_path.exists())
