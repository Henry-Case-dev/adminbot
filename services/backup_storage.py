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

# Canonical manifest schema/format constants shared by backup lifecycle and
# retention validation (authoritative boundary for "verified current snapshot").
MANIFEST_SCHEMA = 1
DATASET_SQLITE = "sqlite_adminbot"
SNAPSHOT_KIND = "full_snapshot"
FORMAT_SQLITE = "sqlite"
FORMAT_SQLITE_ZSTD = "sqlite-zstd"
COMPRESSION_NONE = "none"
COMPRESSION_ZSTD = "zstd"
_CANONICAL_FORMAT_FILENAMES = {
    FORMAT_SQLITE: f"{CURRENT_SNAPSHOT_STEM}.db",
    FORMAT_SQLITE_ZSTD: f"{CURRENT_SNAPSHOT_STEM}.db.zst",
}


def _is_hex64(value) -> bool:
    return (isinstance(value, str) and len(value) == 64
            and all(ch in "0123456789abcdef" for ch in value))


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_snapshot_manifest(data: dict | None) -> dict | None:
    """Fail-closed validation of the full current-snapshot manifest.

    Validates every field required for trustworthy retention/restore:
    schema/dataset/kind/status, canonical filename for format/compression,
    positive sizes, 64-hex SHA-256 digests, SQLite integrity/version metadata,
    timestamps, purposes, verification and source fields.
    """
    if not isinstance(data, dict):
        return None
    if data.get("schema") != MANIFEST_SCHEMA:
        return None
    if data.get("dataset") != DATASET_SQLITE:
        return None
    if data.get("kind") != SNAPSHOT_KIND:
        return None
    if data.get("status") != "verified":
        return None
    filename = data.get("filename")
    if not isinstance(filename, str) or not filename:
        return None
    if "/" in filename or "\\" in filename or filename in (".", ".."):
        return None
    fmt = data.get("format")
    compression = data.get("compression")
    if fmt not in _CANONICAL_FORMAT_FILENAMES:
        return None
    if fmt == FORMAT_SQLITE_ZSTD:
        if compression != COMPRESSION_ZSTD:
            return None
        if filename != _CANONICAL_FORMAT_FILENAMES[fmt]:
            return None
    else:
        if compression != COMPRESSION_NONE:
            return None
        if filename != _CANONICAL_FORMAT_FILENAMES[fmt]:
            return None
    if not _is_int(data.get("size_bytes")) or data["size_bytes"] <= 0:
        return None
    if not _is_int(data.get("uncompressed_bytes")) or data["uncompressed_bytes"] <= 0:
        return None
    sha = data.get("sha256")
    uncompressed_sha = data.get("uncompressed_sha256")
    if not _is_hex64(sha) or not _is_hex64(uncompressed_sha):
        return None
    if fmt == FORMAT_SQLITE and sha != uncompressed_sha:
        return None
    sqlite_meta = data.get("sqlite")
    if not isinstance(sqlite_meta, dict):
        return None
    if sqlite_meta.get("integrity_check") != "ok":
        return None
    if not _is_int(sqlite_meta.get("user_version")) or sqlite_meta["user_version"] < 0:
        return None
    if not _is_int(sqlite_meta.get("page_count")) or sqlite_meta["page_count"] < 0:
        return None
    if not _is_int(sqlite_meta.get("schema_objects")) or sqlite_meta["schema_objects"] < 0:
        return None
    for key in ("created_at", "verified_at"):
        if not isinstance(data.get(key), str) or not data[key]:
            return None
    if not isinstance(data.get("created_ts"), (int, float)) or isinstance(data.get("created_ts"), bool):
        return None
    purposes = data.get("purposes")
    if (not isinstance(purposes, list) or not purposes
            or any(not isinstance(p, str) or not p for p in purposes)):
        return None
    verification = data.get("verification")
    if not isinstance(verification, dict):
        return None
    if verification.get("integrity_check") != "ok":
        return None
    if not isinstance(verification.get("roundtrip"), str) or not verification["roundtrip"]:
        return None
    if not isinstance(verification.get("reason"), str):
        return None
    source = data.get("source")
    if not isinstance(source, dict):
        return None
    if not isinstance(source.get("method"), str) or not source["method"]:
        return None
    for key in ("db_bytes", "wal_bytes", "user_version"):
        if not _is_int(source.get(key)) or source[key] < 0:
            return None
    if not isinstance(data.get("legacy_adopted"), bool):
        return None
    return data


def sha256_file(path: str | os.PathLike) -> str:
    """Streaming SHA-256 of a local file (authoritative verification helper)."""
    import hashlib
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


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
