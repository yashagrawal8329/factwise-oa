"""Unit tests for the concrete service layer (no Django required)."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path

from core import ConflictError, JsonStore, NotFoundError, ValidationError
from project_board import ProjectBoard
from team import Team
from user import User


class ServiceTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.db_dir = root / "db"
        self.out_dir = root / "out"
        self.store = JsonStore(self.db_dir, self.out_dir)
        self.users = User(self.store)
        self.teams = Team(self.store)
        self.boards = ProjectBoard(self.store)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    # Helpers ---------------------------------------------------------
    def create_user(self, name: str = "Alice", display_name: str = "Alice A") -> str:
        response = self.users.create_user(
            json.dumps({"name": name, "display_name": display_name})
        )
        return json.loads(response)["id"]

    def create_team(self, admin: str, name: str = "Falcon") -> str:
        response = self.teams.create_team(
            json.dumps(
                {
                    "name": name,
                    "description": "A delivery team",
                    "admin": admin,
                }
            )
        )
        return json.loads(response)["id"]

    def create_board(self, team_id: str, name: str = "Apollo") -> str:
        response = self.boards.create_board(
            json.dumps(
                {
                    "name": name,
                    "description": "Launch the thing",
                    "team_id": team_id,
                    "creation_time": "2024-05-01 09:30:00",
                }
            )
        )
        return json.loads(response)["id"]

    def add_task(self, board_id: str, user_id: str, title: str = "Write spec") -> str:
        response = self.boards.add_task(
            json.dumps(
                {
                    "board_id": board_id,
                    "title": title,
                    "description": "A useful task",
                    "user_id": user_id,
                    "creation_time": "2024-05-02 10:00:00",
                }
            )
        )
        return json.loads(response)["id"]


class UserServiceTests(ServiceTestCase):
    def test_create_list_describe_and_update(self) -> None:
        alice = self.create_user("Alice", "Ali")
        bob = self.create_user("Bob", "Bobby")

        listed = json.loads(self.users.list_users())
        self.assertEqual({row["id"] for row in listed}, {alice, bob})
        self.assertEqual([row["name"] for row in listed], ["Alice", "Bob"])
        self.assertTrue(all("creation_time" in row for row in listed))

        described = json.loads(self.users.describe_user(json.dumps({"id": alice})))
        self.assertEqual(described["name"], "Alice")
        self.assertEqual(described["display_name"], "Ali")
        self.assertEqual(described["description"], "Ali")

        long_display_name = "x" * 100
        updated = json.loads(
            self.users.update_user(
                json.dumps({"id": alice, "user": {"display_name": long_display_name}})
            )
        )
        self.assertEqual(updated["display_name"], long_display_name)

        # Supplying the existing name is a no-op; changing it is forbidden.
        self.users.update_user(
            json.dumps({"id": alice, "user": {"name": "Alice", "display_name": "Ali"}})
        )
        with self.assertRaises(ValidationError):
            self.users.update_user(
                json.dumps({"id": alice, "user": {"name": "Alicia"}})
            )

    def test_constraints(self) -> None:
        self.create_user("Alice")
        with self.assertRaises(ConflictError):
            self.create_user("alice")
        with self.assertRaises(ValidationError):
            self.create_user("y" * 65)
        with self.assertRaises(ValidationError):
            self.users.create_user(
                json.dumps({"name": "Valid", "display_name": "z" * 65})
            )
        with self.assertRaises(ValidationError):
            self.users.create_user("not json")
        with self.assertRaises(ValidationError):
            self.users.create_user(json.dumps(["not", "an", "object"]))
        with self.assertRaises(NotFoundError):
            self.users.describe_user(json.dumps({"id": "missing"}))

    def test_get_user_teams(self) -> None:
        alice = self.create_user("Alice")
        bob = self.create_user("Bob")
        admin_team = self.create_team(alice, "Admins")
        member_team = self.create_team(bob, "Members")
        self.teams.add_users_to_team(json.dumps({"id": member_team, "users": [alice]}))

        teams = json.loads(self.users.get_user_teams(json.dumps({"id": alice})))
        self.assertEqual({team["id"] for team in teams}, {admin_team, member_team})

        self.teams.remove_users_from_team(
            json.dumps({"id": member_team, "users": [alice]})
        )
        teams = json.loads(self.users.get_user_teams(json.dumps({"id": alice})))
        self.assertEqual([team["id"] for team in teams], [admin_team])


class TeamServiceTests(ServiceTestCase):
    def test_team_lifecycle(self) -> None:
        admin = self.create_user("Admin")
        other = self.create_user("Other")
        team_id = self.create_team(admin)

        described = json.loads(self.teams.describe_team(json.dumps({"id": team_id})))
        self.assertEqual(described["name"], "Falcon")
        self.assertEqual(described["admin"], admin)

        updated = json.loads(
            self.teams.update_team(
                json.dumps(
                    {
                        "id": team_id,
                        "team": {
                            "name": "Falcon Prime",
                            "description": "Updated",
                            "admin": other,
                        },
                    }
                )
            )
        )
        self.assertEqual(updated["name"], "Falcon Prime")
        self.assertEqual(updated["admin"], other)

        listed = json.loads(self.teams.list_teams())
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["id"], team_id)

    def test_team_constraints(self) -> None:
        admin = self.create_user("Admin")
        self.create_team(admin, "Falcon")
        with self.assertRaises(ConflictError):
            self.create_team(admin, "falcon")
        with self.assertRaises(ValidationError):
            self.create_team(admin, "x" * 65)
        with self.assertRaises(ValidationError):
            self.teams.create_team(
                json.dumps({"name": "Ghost", "description": "", "admin": "missing"})
            )
        with self.assertRaises(ValidationError):
            self.teams.create_team(
                json.dumps({"name": "Ghost", "description": "d" * 129, "admin": admin})
            )
        with self.assertRaises(NotFoundError):
            self.teams.describe_team(json.dumps({"id": "missing"}))

    def test_members_and_cap(self) -> None:
        admin = self.create_user("Admin")
        team_id = self.create_team(admin)
        users = [self.create_user(f"User {index}") for index in range(51)]

        self.teams.add_users_to_team(json.dumps({"id": team_id, "users": users[:50]}))
        members = json.loads(self.teams.list_team_users(json.dumps({"id": team_id})))
        self.assertEqual(len(members), 50)

        with self.assertRaises(ConflictError):
            self.teams.add_users_to_team(
                json.dumps({"id": team_id, "users": users[50:]})
            )

        # Adding an existing member is idempotent and does not trip the cap.
        self.teams.add_users_to_team(json.dumps({"id": team_id, "users": users[:5]}))
        self.teams.remove_users_from_team(
            json.dumps({"id": team_id, "users": users[:10]})
        )
        members = json.loads(self.teams.list_team_users(json.dumps({"id": team_id})))
        self.assertEqual(len(members), 40)

        with self.assertRaises(ValidationError):
            self.teams.add_users_to_team(
                json.dumps({"id": team_id, "users": ["missing"]})
            )


class BoardServiceTests(ServiceTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.alice = self.create_user("Alice")
        self.bob = self.create_user("Bob")
        self.team_id = self.create_team(self.alice)

    def test_board_creation_and_listing(self) -> None:
        board_id = self.create_board(self.team_id)
        described = json.loads(self.boards.describe_board(json.dumps({"id": board_id})))
        self.assertEqual(described["name"], "Apollo")
        self.assertEqual(described["creation_time"], "2024-05-01 09:30:00")
        self.assertEqual(described["status"], "OPEN")

        with self.assertRaises(ConflictError):
            self.create_board(self.team_id, "apollo")

        other_team = self.create_team(self.bob, "Other Team")
        self.create_board(other_team, "Apollo")  # unique only within a team

        boards = json.loads(self.boards.list_boards(json.dumps({"id": self.team_id})))
        self.assertEqual([board["id"] for board in boards], [board_id])

    def test_task_lifecycle_close_and_export(self) -> None:
        board_id = self.create_board(self.team_id)
        task_id = self.add_task(board_id, self.alice)

        tasks = json.loads(self.boards.list_tasks(json.dumps({"board_id": board_id})))
        self.assertEqual(tasks[0]["status"], "OPEN")
        self.assertEqual(tasks[0]["assignee"]["name"], "Alice")

        with self.assertRaises(ConflictError):
            self.add_task(board_id, self.alice, "Write spec")
        with self.assertRaises(ValidationError):
            self.add_task(board_id, "missing", "Other task")

        with self.assertRaises(ValidationError):
            self.boards.close_board(json.dumps({"id": board_id}))

        self.boards.update_task_status(
            json.dumps({"id": task_id, "status": "in_progress"})
        )
        self.boards.update_task_status(
            json.dumps({"id": task_id, "status": "COMPLETE"})
        )

        closed = json.loads(self.boards.close_board(json.dumps({"id": board_id})))
        self.assertEqual(closed["status"], "CLOSED")
        self.assertTrue(closed["end_time"])

        boards = json.loads(self.boards.list_boards(json.dumps({"id": self.team_id})))
        self.assertEqual(boards, [])

        with self.assertRaises(ConflictError):
            self.add_task(board_id, self.alice, "Too late")
        with self.assertRaises(ConflictError):
            self.boards.update_task_status(
                json.dumps({"id": task_id, "status": "OPEN"})
            )
        with self.assertRaises(ConflictError):
            self.boards.close_board(json.dumps({"id": board_id}))

        exported = json.loads(self.boards.export_board(json.dumps({"id": board_id})))
        out_file = self.out_dir / exported["out_file"]
        self.assertTrue(out_file.exists())
        content = out_file.read_text(encoding="utf-8")
        self.assertIn("Apollo", content)
        self.assertIn("Write spec", content)
        self.assertIn("Alice", content)
        self.assertIn("CLOSED", content)
        self.assertIn("1/1 complete", content)

    def test_status_validation_and_board_isolation(self) -> None:
        board_id = self.create_board(self.team_id)
        task_id = self.add_task(board_id, self.alice)
        with self.assertRaises(ValidationError):
            self.boards.update_task_status(
                json.dumps({"id": task_id, "status": "DONE"})
            )
        with self.assertRaises(NotFoundError):
            self.boards.update_task_status(
                json.dumps({"id": "missing", "status": "OPEN"})
            )
        with self.assertRaises(NotFoundError):
            self.boards.create_board(
                json.dumps({"name": "Orphan", "description": "", "team_id": "missing"})
            )


class PersistenceAndConcurrencyTests(ServiceTestCase):
    def test_records_survive_new_service_instances(self) -> None:
        user_id = self.create_user("Persisted")
        new_store = JsonStore(self.db_dir, self.out_dir)
        described = json.loads(
            User(new_store).describe_user(json.dumps({"id": user_id}))
        )
        self.assertEqual(described["name"], "Persisted")
        self.assertTrue((self.db_dir / "users.json").exists())

    def test_concurrent_creates_are_not_lost(self) -> None:
        created: list[str] = []
        errors: list[Exception] = []

        def worker(index: int) -> None:
            try:
                created.append(self.create_user(f"User {index}"))
            except Exception as exc:  # pragma: no cover - failure path
                errors.append(exc)

        threads = [
            threading.Thread(target=worker, args=(index,)) for index in range(12)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(errors, [])
        self.assertEqual(len(created), 12)
        self.assertEqual(len(json.loads(self.users.list_users())), 12)


if __name__ == "__main__":
    unittest.main()
