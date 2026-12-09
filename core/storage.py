"""Small, dependency-free JSON persistence layer.

Data is stored as one JSON object per collection (``users.json``,
``teams.json``, ``boards.json`` and ``tasks.json``) inside the project's
``db`` folder.  Each record is keyed by id, giving O(1) lookups.

Writes are guarded by a per-directory thread lock plus an OS file lock (POSIX
``flock``) and are published with ``os.replace`` so a reader never observes a
half-written file.  This keeps the API safe when several threads or worker
processes use the same ``db`` folder.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

try:  # POSIX only; the thread lock still protects Windows users.
    import fcntl
except ImportError:  # pragma: no cover - exercised only on non-POSIX systems
    fcntl = None  # type: ignore[assignment]

from .exceptions import StorageError

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_DIR = PROJECT_ROOT / "db"
DEFAULT_OUT_DIR = PROJECT_ROOT / "out"

_LOCK_REGISTRY: dict[str, threading.RLock] = {}
_REGISTRY_GUARD = threading.Lock()


def _thread_lock(key: str) -> threading.RLock:
    with _REGISTRY_GUARD:
        lock = _LOCK_REGISTRY.get(key)
        if lock is None:
            lock = threading.RLock()
            _LOCK_REGISTRY[key] = lock
        return lock


class JsonStore:
    """File-backed collection store used by all services."""

    COLLECTIONS = ("users", "teams", "boards", "tasks")

    def __init__(
        self,
        db_dir: str | os.PathLike[str] | None = None,
        out_dir: str | os.PathLike[str] | None = None,
    ) -> None:
        env_db = os.environ.get("PLANNER_DB_DIR")
        env_out = os.environ.get("PLANNER_OUT_DIR")

        self.db_dir = Path(db_dir or env_db or DEFAULT_DB_DIR).expanduser().resolve()
        self.out_dir = (
            Path(out_dir or env_out or DEFAULT_OUT_DIR).expanduser().resolve()
        )

        self.db_dir.mkdir(parents=True, exist_ok=True)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self._lock_path = self.db_dir / ".planner.lock"
        self._thread_lock = _thread_lock(str(self.db_dir))

    # ------------------------------------------------------------------
    # Locking / file plumbing
    # ------------------------------------------------------------------
    def _path(self, collection: str) -> Path:
        if collection not in self.COLLECTIONS:
            raise ValueError(f"unknown collection: {collection}")
        return self.db_dir / f"{collection}.json"

    @contextmanager
    def _file_lock(self, *, exclusive: bool) -> Iterator[None]:
        with self._thread_lock:
            with open(self._lock_path, "a+", encoding="utf-8") as handle:
                if fcntl is not None:
                    mode = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
                    fcntl.flock(handle.fileno(), mode)
                try:
                    yield
                finally:
                    if fcntl is not None:
                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    def _load(self, collection: str) -> dict[str, Any]:
        path = self._path(collection)
        if not path.exists():
            return {}

        try:
            with path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except json.JSONDecodeError as exc:
            raise StorageError(
                f"storage file '{path.name}' does not contain valid JSON"
            ) from exc
        except OSError as exc:
            raise StorageError(f"could not read '{path.name}': {exc}") from exc

        if not isinstance(payload, dict):
            raise StorageError(f"storage file '{path.name}' must contain a JSON object")
        for key, record in payload.items():
            if not isinstance(key, str) or not isinstance(record, dict):
                raise StorageError(
                    f"storage file '{path.name}' must map ids to JSON objects"
                )
        return payload

    def _save(self, collection: str, data: dict[str, Any]) -> None:
        if not isinstance(data, dict):
            raise StorageError("collection data must be a JSON object")

        path = self._path(collection)
        descriptor: int | None = None
        temp_name: str | None = None
        try:
            descriptor, temp_name = tempfile.mkstemp(
                dir=self.db_dir, prefix=f".{collection}.", suffix=".tmp"
            )
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                descriptor = None
                json.dump(data, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, path)
            temp_name = None
        except OSError as exc:
            raise StorageError(f"could not write '{path.name}': {exc}") from exc
        finally:
            if descriptor is not None:
                os.close(descriptor)
            if temp_name is not None:
                try:
                    os.unlink(temp_name)
                except FileNotFoundError:
                    pass

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def read(self, collection: str) -> dict[str, Any]:
        """Return a fresh copy of one collection."""

        with self._file_lock(exclusive=False):
            return self._load(collection)

    def read_all(self, *collections: str) -> dict[str, dict[str, Any]]:
        """Read several collections under one shared lock."""

        unique = tuple(dict.fromkeys(collections))
        with self._file_lock(exclusive=False):
            return {collection: self._load(collection) for collection in unique}

    @contextmanager
    def transaction(self, *collections: str) -> Iterator[dict[str, dict[str, Any]]]:
        """Read-modify-write several collections atomically.

        Usage::

            with store.transaction("users") as data:
                data["users"][id] = record

        Every collection named in the call is written back when the block
        exits normally; an exception aborts the write.  Do not call
        ``read()`` from inside an open transaction on the same store.
        """

        unique = tuple(dict.fromkeys(collections))
        for collection in unique:
            self._path(collection)  # validate early

        with self._file_lock(exclusive=True):
            data = {collection: self._load(collection) for collection in unique}
            yield data
            for collection in unique:
                self._save(collection, data[collection])


def write_text_atomic(path: str | os.PathLike[str], content: str) -> None:
    """Write a UTF-8 text file without exposing partial contents."""

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor: int | None = None
    temp_name: str | None = None
    try:
        descriptor, temp_name = tempfile.mkstemp(
            dir=destination.parent, prefix=f".{destination.name}.", suffix=".tmp"
        )
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            descriptor = None
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, destination)
        temp_name = None
    except OSError as exc:
        raise StorageError(f"could not write '{destination.name}': {exc}") from exc
    finally:
        if descriptor is not None:
            os.close(descriptor)
        if temp_name is not None:
            try:
                os.unlink(temp_name)
            except FileNotFoundError:
                pass
