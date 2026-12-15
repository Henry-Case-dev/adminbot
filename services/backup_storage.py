"""Storage boundary for Adminbot full database snapshots.

The backup lifecycle (`services.memory_backup`) works against this small
interface instead of assuming a local directory.  The current implementation
is a purely local filesystem store (the only supported production mode right
now).  A future secure remote store (for example a separate VPS) can implement
the same protocol without rewriting snapshot creation, verification,
retention, restore policy or retention integration.

Only the standard library is used here.  Credentials and remote transports
must never be hardcoded in this layer; a future remote implementation will
receive its configuration from the existing environment/secret mechanism.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import shutil
import uuid
from pathlib import Path
from typing import BinaryIO, Iterator

# Canonical single-copy layout.  Names are intentionally recognisable by the
# retention/audit tooling: the current snapshot stem still matches the historic
# `local_database_*` family, while the manifest distinguishes the one protected
# current copy from stale legacy copies.
CURRENT_SNAPSHOT_STEM = "local_database_current"
CURRENT_SNAPSHOT_MANIFEST = f"{CURRENT_SNAPSHOT_STEM}.manifest.json"
SNAPSHOT_TEMP_PREFIX = f".{CURRENT_SNAPSHOT_STEM}.snapshot.tmp-"
PENDING_MANIFEST_PREFIX = f".{CURRENT_SNAPSHOT_STEM}.manifest.tmp-"
STORAGE_LOCK_NAME = ".backup.lock"
MAX_JSON_BYTES = 1024 * 1024


class BackupStorageError(RuntimeError):
    """A storage operation failed without a safe fallback."""


class BackupStorage:
    """Minimal durable-storage contract used by the backup lifecycle.

    * ``temp_path`` returns a writable local staging path on the same
      filesystem as the store (so local publication is an atomic rename).
      A future remote store may stage locally and upload in ``publish_file``.
    * ``publish_file`` makes an atomically visible final object.
    * ``promote`` atomically replaces one stored object with another stored
      object (used for pointer/manifest swap after the snapshot is published).
    * ``open_binary``/``copy_to_local`` are read paths used for verification
      and restore without exposing storage-specific details to callers.
    """

    def __init__(self, root: str | os.PathLike | None = None) -> None:
        self._root = Path(root or "backups")

    @property
    def root(self) -> Path:
        return self._root

    def ensure_ready(self) -> None:
        self._root.mkdir(parents=True, exist_ok=True)

    def lock(self):
        raise NotImplementedError

    def free_bytes(self) -> int:
        raise NotImplementedError

    def temp_path(self, prefix: str, suffix: str = "") -> Path:
        raise NotImplementedError

    def exists(self, name: str) -> bool:
        raise NotImplementedError

    def size(self, name: str) -> int:
        raise NotImplementedError

    def mtime(self, name: str) -> float:
        raise NotImplementedError

    def local_path(self, name: str) -> Path:
        raise NotImplementedError

    def publish_file(self, name: str, temp_path: str | os.PathLike) -> None:
        raise NotImplementedError

    def promote(self, source_name: str, target_name: str) -> None:
        raise NotImplementedError

    def remove(self, name: str) -> None:
        raise NotImplementedError

    def list_names(self, prefix: str = "") -> list[str]:
        raise NotImplementedError

    def read_json(self, name: str) -> dict | None:
        raise NotImplementedError

    def write_json_atomic(self, name: str, data: dict) -> None:
        raise NotImplementedError

    def open_binary(self, name: str):
        raise NotImplementedError

    def copy_to_local(self, name: str, destination: str | os.PathLike) -> None:
        raise NotImplementedError


def _fsync_file(path: Path) -> None:
    try:
        with open(path, "rb") as fh:
            os.fsync(fh.fileno())
    except OSError as exc:
        raise BackupStorageError("cannot fsync file") from exc


def _fsync_dir(path: Path) -> None:
    try:
        fd = os.open(str(path), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


class LocalFilesystemBackupStorage(BackupStorage):
    """Local durable store with atomic rename/fsync and an exclusive lock."""

    def __init__(self, root: str | os.PathLike) -> None:
        super().__init__(root)
        self._root = Path(root)

    def ensure_ready(self) -> None:
        self._root.mkdir(parents=True, exist_ok=True)

    @contextlib.contextmanager
    def lock(self) -> Iterator[None]:
        self.ensure_ready()
        lock_path = self._root / STORAGE_LOCK_NAME
        fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)

    def free_bytes(self) -> int:
        self.ensure_ready()
        return int(shutil.disk_usage(str(self._root)).free)

    def temp_path(self, prefix: str, suffix: str = "") -> Path:
        self.ensure_ready()
        return self._root / f"{prefix}{uuid.uuid4().hex}{suffix}"

    def _path(self, name: str) -> Path:
        # Names are always generated internally; reject separators defensively.
        if not name or "/" in name or "\\" in name or name in (".", ".."):
            raise BackupStorageError("invalid storage object name")
        return self._root / name

    def exists(self, name: str) -> bool:
        try:
            return self._path(name).is_file()
        except BackupStorageError:
            return False

    def size(self, name: str) -> int:
        try:
            return int(self._path(name).stat().st_size)
        except OSError:
            return 0

    def mtime(self, name: str) -> float:
        try:
            return float(self._path(name).stat().st_mtime)
        except OSError:
            return 0.0

    def local_path(self, name: str) -> Path:
        return self._path(name)

    def publish_file(self, name: str, temp_path: str | os.PathLike) -> None:
        self.ensure_ready()
        source = Path(temp_path)
        target = self._path(name)
        if source.resolve() != target.resolve():
            _fsync_file(source)
            os.replace(str(source), str(target))
        _fsync_dir(self._root)

    def promote(self, source_name: str, target_name: str) -> None:
        source = self._path(source_name)
        target = self._path(target_name)
        if not source.is_file():
            raise BackupStorageError("cannot promote missing storage object")
        _fsync_file(source)
        os.replace(str(source), str(target))
        _fsync_dir(self._root)

    def remove(self, name: str) -> None:
        path = self._path(name)
        try:
            path.unlink()
        except FileNotFoundError:
            return
        _fsync_dir(self._root)

    def list_names(self, prefix: str = "") -> list[str]:
        if not self._root.is_dir():
            return []
        names: list[str] = []
        for entry in self._root.iterdir():
            if entry.is_file() and entry.name.startswith(prefix):
                names.append(entry.name)
        return sorted(names)

    def read_json(self, name: str) -> dict | None:
        path = self._path(name)
        try:
            if path.stat().st_size > MAX_JSON_BYTES:
                return None
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeError):
            return None
        return data if isinstance(data, dict) else None

    def write_json_atomic(self, name: str, data: dict) -> None:
        self.ensure_ready()
        tmp = self.temp_path(SNAPSHOT_TEMP_PREFIX, ".json")
        try:
            payload = json.dumps(data, ensure_ascii=False, sort_keys=True,
                                 indent=2).encode("utf-8")
            with open(tmp, "wb") as fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            self.publish_file(name, tmp)
        finally:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass

    @contextlib.contextmanager
    def open_binary(self, name: str):
        path = self._path(name)
        try:
            with open(path, "rb") as fh:
                yield fh
        except OSError as exc:
            raise BackupStorageError("cannot read storage object") from exc

    def copy_to_local(self, name: str, destination: str | os.PathLike) -> None:
        dest = Path(destination)
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            with self.open_binary(name) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out, length=1024 * 1024)
                out.flush()
                os.fsync(out.fileno())
        except OSError as exc:
            raise BackupStorageError("cannot copy storage object locally") from exc


def storage_for_directory(backup_dir: str | os.PathLike | None = None) -> LocalFilesystemBackupStorage:
    return LocalFilesystemBackupStorage(Path(backup_dir or "backups"))
