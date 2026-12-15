"""Unified backup lifecycle for the Adminbot SQLite database.

Policy (owner directive 2026-12-15 §8):

* On the production VPS there is at most **one** permanent current verified
  full snapshot of the Adminbot SQLite dataset.  Daily, pre-deploy,
  pre-migration, rollback and memory-rebuild safety copies all share this one
  snapshot instead of creating independent full-copy pools.
* The working database (and its WAL/SHM) is not a backup.  Separate data sets
  such as PostgreSQL dumps and configuration snapshots keep their own
  restorability and are not touched by the SQLite retention policy.
* A new snapshot is created in a temporary file on the same store, integrity
  checked, optionally compressed and only then published atomically; the
  previous verified copy and manifest stay intact on any failure.  The previous
  copy is removed only after the new one is verified and its manifest is
  published.
* SQLite's Online Backup API is the primary copy mechanism (non-blocking
  separate read-only connection, WAL-consistent snapshot); VACUUM INTO and the
  sqlite3 CLI remain safe fallbacks.  Optional zstandard compression is used
  only when the `zstd` binary is available, free space is sufficient and the
  result is actually smaller.  If compression is unavailable or not useful the
  snapshot is stored as an ordinary SQLite file (honest fallback).
* Snapshots are reusable across purposes: a fresh verified snapshot can serve
  both the daily job and a pre-migration/pre-deploy guard without copying the
  11 GiB database again.  A genuinely risky/DDL/irreversible operation requires
  a current verified snapshot; an ordinary code-only release with proven old
  code/schema compatibility reuses the existing verified snapshot and does not
  create a new full copy solely for deployment.
* The storage boundary lives in `services.backup_storage` so a future secure
  remote store can be added without rewriting the backup lifecycle.  A remote
  store is not required now; the local store works standalone.
"""
from __future__ import annotations

import asyncio
import contextlib
import datetime
import hashlib
import logging
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from apscheduler.schedulers import SchedulerNotRunningError
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from config.settings import settings
from services import hot_config as hot
from services.backup_storage import (
    CURRENT_SNAPSHOT_MANIFEST,
    CURRENT_SNAPSHOT_STEM,
    PENDING_MANIFEST_PREFIX,
    SNAPSHOT_TEMP_PREFIX,
    BackupStorage,
    BackupStorageError,
    LocalFilesystemBackupStorage,
)

logger = logging.getLogger(__name__)

_BACKUP_PREFIX = "local_database_"
_EXPORT_PREFIX = "facts_"

#: Legacy migration-backup prefix kept only for legacy-candidate recognition
#: and compatibility with old tooling/tests.  New snapshots use the single
#: canonical `local_database_current.*` file.
_MIGRATION_BACKUP_PREFIX = "pre_migration_"

_SNAPSHOT_MANIFEST_SCHEMA = 1
_DATASET_SQLITE = "sqlite_adminbot"
_FORMAT_SQLITE = "sqlite"
_FORMAT_SQLITE_ZSTD = "sqlite-zstd"
_COMPRESSION_NONE = "none"
_COMPRESSION_ZSTD = "zstd"
_ZSTD_LEVEL = "3"

#: Freshness window for reusing an existing verified snapshot instead of
#: creating a near-identical full copy (daily job, pre-migration/pre-deploy
#: sequence, memory-rebuild safety).  Overridable by the environment for
#: operational tuning; the default covers a normal deploy/migration sequence
#: without recreating the full database twice.
_SNAPSHOT_REUSE_WINDOW_SECONDS = 3600.0
_SNAPSHOT_REUSE_ENV = "ADMINBOT_BACKUP_REUSE_SECONDS"

#: Compression is retained only when the stored file is at most 95 % of the
#: uncompressed snapshot.  Otherwise the uncompressed SQLite copy is kept:
#: compression must not add CPU/I/O cost for no practical benefit.
_COMPRESSION_MAX_RATIO = 0.95

#: Space policy.  Uncompressed creation needs one staging copy; optional
#: compression temporarily needs a second (compressed) staging copy.  Both are
#: checked before any work; insufficient space falls back to uncompressed when
#: safe, otherwise the operation is deferred and the last verified copy stays.
_FREE_SPACE_SAFETY = 1.25
_COMPRESSION_FREE_FACTOR = 2.10

#: Pre-migration backup guard compatibility constant (no longer used to create
#: separate copies; kept for callers importing it).
_MIGRATION_BACKUP_KEEP = 1

#: A code-only release may only reuse an existing verified snapshot that is
#: still considered fresh by retention policy; the daily job normally keeps it
#: current.  Older snapshots require maintenance attention, not a silent new
#: full copy during a code-only deploy.
_FRESH_BACKUP_DAYS_FALLBACK = 7


def _emit_backup(outcome: str, *, level: str = "INFO",
                 exc: BaseException | None = None, **fields):
    """MCA-17 (`backup.memory`): терминал ежедневного job (REUSE mca-13,
    fail-open, прецедент graphrag_rebuild._emit). R17: только счётчики/
    коды — имена копий/пути не переносятся в событие."""
    try:
        from services.mca_events import build_error_metadata, emit_mca_event
        if exc is not None:
            fields["error_json"] = build_error_metadata(exc)
        emit_mca_event("memory_backup", outcome=outcome, level=level,
                       component="memory_backup", **fields)
    except Exception:      # контракт не рвёт бэкап
        pass


class SnapshotError(RuntimeError):
    """Snapshot creation/verification/restore failed safely."""


class MigrationBackupError(SnapshotError):
    """Провал backup/проверок перед миграцией (явный отказ применять шаг)."""


@dataclass(frozen=True)
class SnapshotResult:
    """Result of one unified snapshot ensure/create/reuse operation."""
    path: Path
    manifest: dict
    created: bool
    reused: bool
    format: str
    compression: str
    size_bytes: int
    uncompressed_bytes: int
    reason: str = ""
    adopted: bool = False


@dataclass(frozen=True)
class ReleaseBackupDecision:
    """Deterministic policy decision for a release/data operation."""
    classification: str
    requires_existing_verified_backup: bool
    requires_fresh_snapshot: bool
    may_create_new_snapshot: bool
    reuse_existing_only: bool
    reason: str


def _resolve_backup_dir(backup_dir=None) -> Path:
    if backup_dir is not None:
        return Path(backup_dir)
    return Path(hot.get("reactions.memory_backup_dir",
                        settings.MEMORY_BACKUP_DIR))


def _resolve_storage(backup_dir=None, storage: BackupStorage | None = None
                     ) -> BackupStorage:
    if storage is not None:
        return storage
    return LocalFilesystemBackupStorage(_resolve_backup_dir(backup_dir))


def _default_migration_backup_dir(db_path: Path) -> Path:
    """Канонический `backups/` для live-БД, рядом с файлом — для прочих.

    Backup-guard прода обязан писать в канонический backup-каталог
    (`resolve_backup_dir`), где живёт единый current snapshot. Для
    изолированной/тестовой БД (не совпадает с `settings.DB_PATH`) сохраняем
    прежний контракт — рядом с этой БД."""
    try:
        if db_path.resolve() == Path(str(getattr(
                settings, "DB_PATH", "local_database.db"))).resolve():
            from services.disk_retention import resolve_backup_dir
            return resolve_backup_dir()
    except Exception:
        pass
    return db_path.parent


# ── helpers ────────────────────────────────────────────────────────────────

def _iso_utc(ts: float | None = None) -> str:
    value = (datetime.datetime.fromtimestamp(
        ts if ts is not None else time.time(), tz=datetime.timezone.utc))
    return value.isoformat().replace("+00:00", "Z")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_storage_object(storage: BackupStorage, name: str) -> str:
    digest = hashlib.sha256()
    try:
        with storage.open_binary(name) as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                digest.update(chunk)
    except BackupStorageError as exc:
        raise SnapshotError("backup: cannot hash stored snapshot") from exc
    return digest.hexdigest()


def _sqlite_ro_uri(path: Path) -> str:
    from urllib.parse import quote
    return "file:" + quote(str(Path(path).resolve()), safe="/:") + "?mode=ro"


def _read_live_user_version(db_path: Path) -> int | None:
    try:
        if not db_path.exists():
            return None
        conn = sqlite3.connect(_sqlite_ro_uri(db_path), uri=True, timeout=30)
        try:
            row = conn.execute("PRAGMA user_version").fetchone()
            return int(row[0]) if row is not None else None
        finally:
            conn.close()
    except sqlite3.Error:
        return None


def _sqlite_header_user_version(path: Path) -> int | None:
    """Cheap user_version read from SQLite header (no full open/check)."""
    try:
        with open(path, "rb") as fh:
            header = fh.read(100)
        if len(header) < 64 or not header.startswith(b"SQLite format 3\x00"):
            return None
        return int.from_bytes(header[60:64], "big")
    except OSError:
        return None


def _inspect_sqlite(path: Path, *,
                    expected_user_version: int | None = None) -> dict:
    conn = None
    try:
        conn = sqlite3.connect(_sqlite_ro_uri(path), uri=True, timeout=30)
        row = conn.execute("PRAGMA integrity_check").fetchone()
        if not row or str(row[0]).lower() != "ok":
            raise SnapshotError("backup: integrity_check != ok")
        ver_row = conn.execute("PRAGMA user_version").fetchone()
        user_version = int(ver_row[0]) if ver_row is not None else 0
        if (expected_user_version is not None
                and user_version != int(expected_user_version)):
            raise SnapshotError("backup: user_version mismatch in copy")
        page_row = conn.execute("PRAGMA page_count").fetchone()
        page_count = int(page_row[0]) if page_row is not None else 0
        schema_row = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master "
            "WHERE type IN ('table','index','view','trigger')").fetchone()
        schema_objects = int(schema_row[0]) if schema_row is not None else 0
        return {
            "integrity_check": "ok",
            "user_version": user_version,
            "page_count": page_count,
            "schema_objects": schema_objects,
        }
    except SnapshotError:
        raise
    except sqlite3.Error as exc:
        raise SnapshotError("backup: copy is not readable") from exc
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _unlink_sqlite_temp(path: Path) -> None:
    for suffix in ("", "-wal", "-shm", "-journal"):
        try:
            Path(str(path) + suffix).unlink(missing_ok=True)
        except OSError:
            pass


def _db_source_bytes(db_path: Path) -> int:
    try:
        size = db_path.stat().st_size if db_path.exists() else 0
    except OSError:
        size = 0
    try:
        wal = db_path.with_name(db_path.name + "-wal")
        if wal.exists():
            size += int(wal.stat().st_size)
    except OSError:
        pass
    return max(1, int(size))


def _free_space_check(db_path: Path, target_dir: Path, factor: float) -> None:
    """Свободное место на целевом диске ≥ размер БД × factor.

    Недостаток → `MigrationBackupError` (R17-safe: без путей)."""
    try:
        db_size = _db_source_bytes(db_path) if db_path.exists() else 1
    except OSError:
        db_size = 1
    try:
        usage = shutil.disk_usage(str(target_dir))
    except OSError as exc:
        raise MigrationBackupError(
            "backup: cannot read free space") from exc
    needed = max(1, int(db_size * factor))
    if usage.free < needed:
        raise MigrationBackupError(
            "backup: insufficient free space for snapshot copy")


def _reuse_window_seconds(value: float | None = None) -> float:
    if value is not None:
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            pass
    raw = os.environ.get(_SNAPSHOT_REUSE_ENV)
    if raw:
        try:
            return max(0.0, float(raw))
        except ValueError:
            pass
    return float(_SNAPSHOT_REUSE_WINDOW_SECONDS)


def _zstd_binary() -> str | None:
    try:
        return shutil.which("zstd")
    except Exception:
        return None


def _compress_zstd(source: Path, target: Path) -> bool:
    binary = _zstd_binary()
    if not binary:
        return False
    try:
        proc = subprocess.run(
            [binary, "-q", "-f", f"-{_ZSTD_LEVEL}", "--check", "-T1",
             "-o", str(target), str(source)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=None,
        )
        return proc.returncode == 0 and target.is_file()
    except (OSError, subprocess.SubprocessError):
        return False


def _decompress_zstd_hash(source: Path) -> tuple[str, int]:
    binary = _zstd_binary()
    if not binary:
        raise SnapshotError("backup: zstd is unavailable for verification")
    digest = hashlib.sha256()
    total = 0
    try:
        proc = subprocess.Popen(
            [binary, "-q", "-d", "-c", "--", str(source)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        raise SnapshotError("backup: cannot start zstd verification") from exc
    try:
        assert proc.stdout is not None
        while True:
            chunk = proc.stdout.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
            total += len(chunk)
        rc = proc.wait()
    finally:
        try:
            proc.stdout.close()  # type: ignore[union-attr]
        except Exception:
            pass
    if rc != 0:
        raise SnapshotError("backup: compressed snapshot is not readable")
    return digest.hexdigest(), total


def _decompress_zstd_file(source: Path, destination: Path) -> tuple[str, int]:
    binary = _zstd_binary()
    if not binary:
        raise SnapshotError("backup: zstd is unavailable for restore")
    digest = hashlib.sha256()
    total = 0
    try:
        proc = subprocess.Popen(
            [binary, "-q", "-d", "-c", "--", str(source)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        raise SnapshotError("backup: cannot start zstd decompression") from exc
    try:
        assert proc.stdout is not None
        with open(destination, "wb") as out:
            while True:
                chunk = proc.stdout.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                digest.update(chunk)
                total += len(chunk)
            out.flush()
            os.fsync(out.fileno())
        rc = proc.wait()
    finally:
        try:
            proc.stdout.close()  # type: ignore[union-attr]
        except Exception:
            pass
    if rc != 0:
        raise SnapshotError("backup: compressed snapshot is not readable")
    return digest.hexdigest(), total


def _copy_sqlite_file_to_temp(db_path: Path, target: Path) -> str:
    """Copy a live SQLite file into `target` using a separate read-only
    connection (Online Backup API), with VACUUM INTO / sqlite3 CLI fallbacks."""
    target.parent.mkdir(parents=True, exist_ok=True)
    _unlink_sqlite_temp(target)
    try:
        source = sqlite3.connect(_sqlite_ro_uri(db_path), uri=True, timeout=30)
        try:
            source.execute("PRAGMA query_only = ON")
            source.execute("BEGIN")
            # Start an actual read transaction to pin the WAL snapshot;
            # without a read, SQLite backup may restart when writers commit.
            source.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
            dest = sqlite3.connect(str(target), timeout=30)
            try:
                source.backup(dest, pages=4096, sleep=0.005)
                dest.commit()
            finally:
                dest.close()
        finally:
            source.close()
        if target.is_file() and target.stat().st_size > 0:
            return "sqlite_online_backup"
    except Exception as exc:
        logger.warning(
            "memory_backup: online backup API failed (%s) — VACUUM INTO "
            "fallback", type(exc).__name__)
        _unlink_sqlite_temp(target)
    try:
        conn = sqlite3.connect(str(db_path), timeout=30)
        try:
            escaped = str(target).replace("'", "''")
            conn.execute(f"VACUUM INTO '{escaped}'")
        finally:
            conn.close()
        if target.is_file() and target.stat().st_size > 0:
            return "vacuum_into_fallback"
    except Exception as exc:
        logger.warning(
            "memory_backup: VACUUM INTO fallback failed (%s) — sqlite3 CLI "
            "fallback", type(exc).__name__)
        _unlink_sqlite_temp(target)
    # Last-resort fallback for old SQLite builds with the CLI available.
    try:
        proc = subprocess.run(
            ["sqlite3", str(db_path), f".backup '{target}'"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if proc.returncode == 0 and target.is_file() and target.stat().st_size > 0:
            return "sqlite3_cli_backup"
    except OSError:
        logger.warning("memory_backup: sqlite3 CLI not found — backup failed")
    except Exception:
        logger.warning("memory_backup: subprocess backup failed", exc_info=True)
    _unlink_sqlite_temp(target)
    raise SnapshotError("backup: could not create SQLite snapshot")


# ── manifest / recovery ────────────────────────────────────────────────────

def _validate_manifest(data: dict | None) -> dict | None:
    if not isinstance(data, dict):
        return None
    if data.get("schema") != _SNAPSHOT_MANIFEST_SCHEMA:
        return None
    if data.get("dataset") != _DATASET_SQLITE:
        return None
    if data.get("status") != "verified":
        return None
    filename = data.get("filename")
    if not isinstance(filename, str) or not filename:
        return None
    if data.get("format") not in (_FORMAT_SQLITE, _FORMAT_SQLITE_ZSTD):
        return None
    try:
        int(data.get("size_bytes"))
    except (TypeError, ValueError):
        return None
    if not isinstance(data.get("sha256"), str) or not data["sha256"]:
        return None
    return data


def _load_current_manifest(storage: BackupStorage) -> dict | None:
    return _validate_manifest(storage.read_json(CURRENT_SNAPSHOT_MANIFEST))


def _build_manifest(*, filename: str, format_name: str, compression: str,
                    size_bytes: int, uncompressed_bytes: int,
                    sha256: str, uncompressed_sha256: str,
                    sqlite_meta: dict, source_method: str,
                    source_db_bytes: int, source_wal_bytes: int,
                    purpose: str, created_ts: float,
                    legacy_adopted: bool = False,
                    reason: str = "") -> dict:
    now = time.time()
    return {
        "schema": _SNAPSHOT_MANIFEST_SCHEMA,
        "dataset": _DATASET_SQLITE,
        "kind": "full_snapshot",
        "status": "verified",
        "filename": filename,
        "format": format_name,
        "compression": compression,
        "compression_level": _ZSTD_LEVEL if compression == _COMPRESSION_ZSTD else None,
        "size_bytes": int(size_bytes),
        "uncompressed_bytes": int(uncompressed_bytes),
        "sha256": sha256,
        "uncompressed_sha256": uncompressed_sha256,
        "sqlite": {
            "integrity_check": "ok",
            "user_version": int(sqlite_meta.get("user_version", 0)),
            "page_count": int(sqlite_meta.get("page_count", 0)),
            "schema_objects": int(sqlite_meta.get("schema_objects", 0)),
        },
        "source": {
            "method": source_method,
            "db_bytes": int(source_db_bytes),
            "wal_bytes": int(source_wal_bytes),
            "user_version": int(sqlite_meta.get("user_version", 0)),
        },
        "created_at": _iso_utc(created_ts),
        "created_ts": float(created_ts),
        "verified_at": _iso_utc(now),
        "verification": {
            "integrity_check": "ok",
            "roundtrip": "sha256_matched" if compression == _COMPRESSION_ZSTD
                         else "sha256_recorded",
            "reason": reason,
        },
        "purposes": [purpose],
        "legacy_adopted": bool(legacy_adopted),
    }


def _materialize_storage_object(storage: BackupStorage, name: str):
    """Yield a local Path for a stored object (direct for local storage)."""
    @contextlib.contextmanager
    def _ctx():
        direct = None
        try:
            candidate = storage.local_path(name)
            if Path(candidate).is_file():
                direct = Path(candidate)
        except Exception:
            direct = None
        if direct is not None:
            yield direct
            return
        fd, raw = tempfile.mkstemp(prefix="adminbot-backup-", suffix=".tmp")
        os.close(fd)
        tmp = Path(raw)
        try:
            storage.copy_to_local(name, tmp)
            yield tmp
        finally:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
    return _ctx()


def _verify_manifest_storage(storage: BackupStorage, manifest: dict, *,
                             deep: bool = False,
                             expected_user_version: int | None = None
                             ) -> dict:
    manifest = _validate_manifest(manifest)
    if not manifest:
        raise SnapshotError("backup: manifest is invalid")
    filename = manifest["filename"]
    if not storage.exists(filename):
        raise SnapshotError("backup: snapshot file is missing")
    if storage.size(filename) != int(manifest["size_bytes"]):
        raise SnapshotError("backup: snapshot size mismatch")
    stored_sha = _sha256_storage_object(storage, filename)
    if stored_sha != manifest["sha256"]:
        raise SnapshotError("backup: snapshot checksum mismatch")
    compression = manifest.get("compression")
    if compression == _COMPRESSION_ZSTD:
        with _materialize_storage_object(storage, filename) as local_file:
            if deep:
                fd, raw = tempfile.mkstemp(
                    prefix="adminbot-backup-verify-", suffix=".db")
                os.close(fd)
                tmp_db = Path(raw)
                try:
                    digest, total = _decompress_zstd_file(local_file, tmp_db)
                    if digest != manifest.get("uncompressed_sha256"):
                        raise SnapshotError(
                            "backup: decompressed checksum mismatch")
                    if total != int(manifest.get("uncompressed_bytes", -1)):
                        raise SnapshotError(
                            "backup: decompressed size mismatch")
                    meta = _inspect_sqlite(
                        tmp_db, expected_user_version=expected_user_version)
                    if (manifest.get("sqlite", {}).get("user_version")
                            is not None
                            and meta["user_version"] != int(
                                manifest["sqlite"]["user_version"])):
                        raise SnapshotError(
                            "backup: manifest user_version mismatch")
                finally:
                    _unlink_sqlite_temp(tmp_db)
            else:
                digest, total = _decompress_zstd_hash(local_file)
                if digest != manifest.get("uncompressed_sha256"):
                    raise SnapshotError(
                        "backup: decompressed checksum mismatch")
                if total != int(manifest.get("uncompressed_bytes", -1)):
                    raise SnapshotError("backup: decompressed size mismatch")
    else:
        if stored_sha != manifest.get("uncompressed_sha256") and manifest.get(
                "uncompressed_sha256"):
            raise SnapshotError("backup: checksum metadata mismatch")
        if deep:
            with _materialize_storage_object(storage, filename) as local_file:
                meta = _inspect_sqlite(
                    local_file, expected_user_version=expected_user_version)
                if (manifest.get("sqlite", {}).get("user_version")
                        is not None
                        and meta["user_version"] != int(
                            manifest["sqlite"]["user_version"])):
                    raise SnapshotError(
                        "backup: manifest user_version mismatch")
    if expected_user_version is not None:
        recorded = manifest.get("sqlite", {}).get("user_version")
        if recorded is not None and int(recorded) != int(expected_user_version):
            raise SnapshotError("backup: user_version mismatch in manifest")
    return {
        "ok": True,
        "filename": filename,
        "format": manifest.get("format"),
        "compression": compression,
        "size_bytes": int(manifest["size_bytes"]),
        "uncompressed_bytes": int(manifest.get("uncompressed_bytes", 0)),
        "user_version": manifest.get("sqlite", {}).get("user_version"),
        "sha256": manifest["sha256"],
        "deep": bool(deep),
    }


def _record_manifest_reuse(storage: BackupStorage, manifest: dict,
                           purpose: str) -> dict:
    purposes = list(manifest.get("purposes") or [])
    if purpose and purpose not in purposes:
        purposes.append(purpose)
    manifest = dict(manifest)
    manifest["purposes"] = purposes
    manifest["last_reused_at"] = _iso_utc()
    try:
        storage.write_json_atomic(CURRENT_SNAPSHOT_MANIFEST, manifest)
    except Exception:
        logger.debug("memory_backup: manifest reuse marker failed",
                     exc_info=True)
    return manifest


def _find_reusable_snapshot(storage: BackupStorage, *,
                            expected_version: int | None,
                            max_age_seconds: float | None,
                            verify_checksum: bool = True) -> dict | None:
    manifest = _load_current_manifest(storage)
    if not manifest:
        return None
    try:
        recorded_ver = int(manifest.get("sqlite", {}).get("user_version"))
    except (TypeError, ValueError):
        return None
    if expected_version is not None and recorded_ver != int(expected_version):
        return None
    if max_age_seconds is not None:
        created = manifest.get("created_ts")
        try:
            created_ts = float(created)
        except (TypeError, ValueError):
            created_ts = storage.mtime(manifest["filename"])
        if created_ts and (time.time() - created_ts) > max_age_seconds:
            return None
    try:
        if verify_checksum:
            _verify_manifest_storage(
                storage, manifest, deep=False,
                expected_user_version=expected_version)
        else:
            if not storage.exists(manifest["filename"]):
                return None
            if storage.size(manifest["filename"]) != int(
                    manifest["size_bytes"]):
                return None
    except SnapshotError as exc:
        logger.warning("memory_backup: existing snapshot not reusable | "
                       "reason=%s", str(exc))
        return None
    return manifest


def _is_full_backup_name(name: str) -> bool:
    from services.disk_retention import is_full_db_backup_name
    return is_full_db_backup_name(name)


def _prune_other_full_backups(storage: BackupStorage, *, keep_name: str) -> list[str]:
    removed: list[str] = []
    for name in storage.list_names():
        if name == keep_name or name.startswith("."):
            continue
        if name == CURRENT_SNAPSHOT_MANIFEST:
            continue
        if not _is_full_backup_name(name):
            continue
        try:
            storage.remove(name)
            removed.append(name)
            for suffix in ("-wal", "-shm", "-journal"):
                try:
                    if storage.exists(name + suffix):
                        storage.remove(name + suffix)
                except Exception:
                    pass
            logger.info("[backup] stale full copy removed | name=%s", name)
        except Exception:
            logger.warning("[backup] stale full copy removal failed | name=%s",
                           name)
    return removed


def _recover_incomplete_locked(storage: BackupStorage) -> dict | None:
    """Recover after a crash between snapshot publish and manifest swap.

    * orphan snapshot temp files are removed (they were never published);
    * a pending manifest whose published snapshot matches size+sha256 is
      promoted atomically; stale pending manifests are discarded;
    * the previous manifest/snapshot stays valid if the new snapshot was not
      published yet.
    """
    storage.ensure_ready()
    for name in storage.list_names():
        if name.startswith(SNAPSHOT_TEMP_PREFIX):
            try:
                storage.remove(name)
            except Exception:
                pass
    pending = sorted(
        (n for n in storage.list_names()
         if n.startswith(PENDING_MANIFEST_PREFIX)),
        key=lambda n: (storage.mtime(n), n))
    current = _load_current_manifest(storage)
    for pname in pending:
        pending_data = _validate_manifest(storage.read_json(pname))
        if not pending_data:
            try:
                storage.remove(pname)
            except Exception:
                pass
            continue
        filename = pending_data["filename"]
        if not storage.exists(filename):
            try:
                storage.remove(pname)
            except Exception:
                pass
            continue
        if storage.size(filename) != int(pending_data["size_bytes"]):
            try:
                storage.remove(pname)
            except Exception:
                pass
            continue
        try:
            actual_sha = _sha256_storage_object(storage, filename)
        except SnapshotError:
            actual_sha = ""
        if actual_sha != pending_data["sha256"]:
            try:
                storage.remove(pname)
            except Exception:
                pass
            continue
        old_filename = current.get("filename") if current else None
        storage.promote(pname, CURRENT_SNAPSHOT_MANIFEST)
        current = pending_data
        if old_filename and old_filename != filename:
            try:
                if storage.exists(old_filename):
                    storage.remove(old_filename)
            except Exception:
                pass
        _prune_other_full_backups(storage, keep_name=filename)
        logger.info("memory_backup: recovered pending snapshot manifest")
        break
    return current


def _finalize_snapshot_locked(storage: BackupStorage, temp_sqlite: Path, *,
                              purpose: str, target_version: int | None,
                              try_compression: bool,
                              source_method: str,
                              source_db_bytes: int,
                              source_wal_bytes: int,
                              compression_reason: str = "") -> SnapshotResult:
    """Verify temp SQLite copy, optionally compress, publish atomically."""
    pending_name = None
    compressed_temp = None
    leave_pending = False
    try:
        meta = _inspect_sqlite(temp_sqlite, expected_user_version=target_version)
        uncompressed_size = int(temp_sqlite.stat().st_size)
        if uncompressed_size <= 0:
            raise SnapshotError("backup: empty snapshot copy")
        uncompressed_sha = _sha256_file(temp_sqlite)
        chosen_temp = temp_sqlite
        chosen_format = _FORMAT_SQLITE
        chosen_compression = _COMPRESSION_NONE
        chosen_size = uncompressed_size
        chosen_sha = uncompressed_sha
        reason = compression_reason or "uncompressed"
        if try_compression:
            compressed_temp = storage.temp_path(SNAPSHOT_TEMP_PREFIX, ".zst")
            try:
                if _compress_zstd(temp_sqlite, compressed_temp):
                    digest, total = _decompress_zstd_hash(compressed_temp)
                    comp_size = int(compressed_temp.stat().st_size)
                    if (digest == uncompressed_sha
                            and total == uncompressed_size
                            and 0 < comp_size <= int(
                                uncompressed_size * _COMPRESSION_MAX_RATIO)):
                        chosen_temp = compressed_temp
                        chosen_format = _FORMAT_SQLITE_ZSTD
                        chosen_compression = _COMPRESSION_ZSTD
                        chosen_size = comp_size
                        chosen_sha = _sha256_file(compressed_temp)
                        reason = "zstd_effective"
                    else:
                        reason = ("compression_not_effective"
                                  if digest == uncompressed_sha
                                  else "compression_roundtrip_mismatch")
                        try:
                            compressed_temp.unlink(missing_ok=True)
                        except OSError:
                            pass
                        compressed_temp = None
                else:
                    reason = "compression_failed_fallback"
                    try:
                        compressed_temp.unlink(missing_ok=True)
                    except OSError:
                        pass
                    compressed_temp = None
            except Exception as exc:
                logger.warning("memory_backup: compression fallback | "
                               "reason=%s", type(exc).__name__)
                reason = "compression_failed_fallback"
                if compressed_temp is not None:
                    try:
                        compressed_temp.unlink(missing_ok=True)
                    except OSError:
                        pass
                    compressed_temp = None
        filename = (f"{CURRENT_SNAPSHOT_STEM}.db.zst"
                    if chosen_compression == _COMPRESSION_ZSTD
                    else f"{CURRENT_SNAPSHOT_STEM}.db")
        old_manifest = _load_current_manifest(storage)
        old_filename = old_manifest.get("filename") if old_manifest else None
        manifest = _build_manifest(
            filename=filename, format_name=chosen_format,
            compression=chosen_compression, size_bytes=chosen_size,
            uncompressed_bytes=uncompressed_size, sha256=chosen_sha,
            uncompressed_sha256=uncompressed_sha, sqlite_meta=meta,
            source_method=source_method, source_db_bytes=source_db_bytes,
            source_wal_bytes=source_wal_bytes, purpose=purpose,
            created_ts=time.time(), reason=reason)
        pending_name = storage.temp_path(PENDING_MANIFEST_PREFIX, ".json")
        # Write pending manifest into the store under a predictable prefix so
        # crash recovery can promote it even if the process dies right after
        # publishing the snapshot.
        pending_name = f"{PENDING_MANIFEST_PREFIX}{uuid.uuid4().hex}.json"
        storage.write_json_atomic(pending_name, manifest)
        published = False
        try:
            storage.publish_file(filename, chosen_temp)
            published = True
        except Exception:
            try:
                storage.remove(pending_name)
            except Exception:
                pass
            pending_name = None
            raise
        try:
            storage.promote(pending_name, CURRENT_SNAPSHOT_MANIFEST)
            pending_name = None
        except Exception:
            # Keep pending manifest on disk: recovery will verify the
            # published file and promote it on the next run.  The previous
            # manifest/file (if different) is still present.
            leave_pending = True
            raise
        if old_filename and old_filename != filename:
            try:
                if storage.exists(old_filename):
                    storage.remove(old_filename)
            except Exception:
                logger.warning("memory_backup: old snapshot removal failed | "
                               "name=%s", old_filename)
        if old_filename and old_filename != filename:
            for suffix in ("-wal", "-shm", "-journal"):
                try:
                    if storage.exists(old_filename + suffix):
                        storage.remove(old_filename + suffix)
                except Exception:
                    pass
        _prune_other_full_backups(storage, keep_name=filename)
        try:
            path = Path(storage.local_path(filename))
        except Exception:
            path = Path(filename)
        return SnapshotResult(
            path=path, manifest=manifest, created=True, reused=False,
            format=chosen_format, compression=chosen_compression,
            size_bytes=chosen_size, uncompressed_bytes=uncompressed_size,
            reason=reason)
    finally:
        if pending_name and not leave_pending:
            try:
                storage.remove(pending_name)
            except Exception:
                pass
        if compressed_temp is not None:
            try:
                compressed_temp.unlink(missing_ok=True)
            except OSError:
                pass
        try:
            if temp_sqlite.exists():
                temp_sqlite.unlink()
            for suffix in ("-wal", "-shm", "-journal"):
                side = Path(str(temp_sqlite) + suffix)
                if side.exists():
                    side.unlink()
        except OSError:
            pass


def _ensure_ready_and_recover(storage: BackupStorage) -> None:
    storage.ensure_ready()
    _recover_incomplete_locked(storage)


def _result_from_reused_manifest(storage: BackupStorage, manifest: dict,
                                 purpose: str, reason: str) -> SnapshotResult:
    manifest = _record_manifest_reuse(storage, manifest, purpose)
    try:
        path = Path(storage.local_path(manifest["filename"]))
    except Exception:
        path = Path(manifest["filename"])
    return SnapshotResult(
        path=path, manifest=manifest, created=False, reused=True,
        format=manifest.get("format", _FORMAT_SQLITE),
        compression=manifest.get("compression", _COMPRESSION_NONE),
        size_bytes=int(manifest.get("size_bytes", 0)),
        uncompressed_bytes=int(manifest.get("uncompressed_bytes", 0)),
        reason=reason)


# ── public snapshot API ────────────────────────────────────────────────────

def create_current_snapshot_sync(
        db_path: str | os.PathLike, *,
        backup_dir: str | os.PathLike | None = None,
        storage: BackupStorage | None = None,
        purpose: str = "manual",
        target_version: int | None = None,
        compression: str = "auto",
        force: bool = False,
        reuse_if_fresh: bool = True,
        reuse_window_seconds: float | None = None) -> SnapshotResult:
    """Create/replace the single current verified SQLite snapshot (sync)."""
    path = Path(db_path)
    if not path.exists():
        raise SnapshotError("backup: source database not found")
    store = _resolve_storage(backup_dir, storage)
    window = _reuse_window_seconds(reuse_window_seconds)
    with store.lock():
        _ensure_ready_and_recover(store)
        live_version = (target_version if target_version is not None
                        else _read_live_user_version(path))
        if not force and reuse_if_fresh:
            existing = _find_reusable_snapshot(
                store, expected_version=live_version,
                max_age_seconds=window, verify_checksum=True)
            if existing is not None:
                logger.info("memory_backup: verified fresh snapshot reused | "
                            "purpose=%s", purpose)
                return _result_from_reused_manifest(
                    store, existing, purpose, "fresh_verified_snapshot_reused")
        est = _db_source_bytes(path)
        free = store.free_bytes()
        min_needed = max(1, int(est * _FREE_SPACE_SAFETY))
        if free < min_needed:
            raise MigrationBackupError(
                "backup: insufficient free space for snapshot copy")
        comp_mode = str(compression or "auto").strip().lower()
        reason = "compression_disabled"
        want_compression = comp_mode in ("auto", _COMPRESSION_ZSTD)
        if want_compression and not _zstd_binary():
            want_compression = False
            reason = "compression_unavailable"
        if want_compression and free < max(
                1, int(est * _COMPRESSION_FREE_FACTOR)):
            want_compression = False
            reason = "insufficient_space_for_compression"
        temp_sqlite = store.temp_path(SNAPSHOT_TEMP_PREFIX, ".db")
        try:
            method = _copy_sqlite_file_to_temp(path, temp_sqlite)
            db_bytes = int(path.stat().st_size) if path.exists() else 0
            wal = path.with_name(path.name + "-wal")
            wal_bytes = int(wal.stat().st_size) if wal.exists() else 0
            return _finalize_snapshot_locked(
                store, temp_sqlite, purpose=purpose,
                target_version=target_version,
                try_compression=want_compression,
                source_method=method, source_db_bytes=db_bytes,
                source_wal_bytes=wal_bytes, compression_reason=reason)
        except SnapshotError:
            raise
        except Exception as exc:
            raise SnapshotError("backup: snapshot creation failed") from exc
        finally:
            try:
                if temp_sqlite.exists():
                    temp_sqlite.unlink()
            except OSError:
                pass


async def ensure_current_snapshot(
        db, *,
        backup_dir: str | os.PathLike | None = None,
        purpose: str = "daily",
        target_version: int | None = None,
        compression: str = "auto",
        force: bool = False,
        reuse_if_fresh: bool = True,
        reuse_window_seconds: float | None = None) -> SnapshotResult:
    """Async entrypoint used by the daily job and migration backup guard."""
    raw = str(getattr(db, "db_path", "") or "")
    if raw and raw != ":memory:":
        return await asyncio.to_thread(
            create_current_snapshot_sync,
            Path(raw), backup_dir=backup_dir, purpose=purpose,
            target_version=target_version, compression=compression,
            force=force, reuse_if_fresh=reuse_if_fresh,
            reuse_window_seconds=reuse_window_seconds)
    # In-memory database (tests/CLI): use the existing connection for a
    # WAL-consistent VACUUM INTO into a staging file, then the same atomic
    # verification/publication path.
    store = _resolve_storage(backup_dir)
    window = _reuse_window_seconds(reuse_window_seconds)
    with store.lock():
        _ensure_ready_and_recover(store)
        cursor = await db.db.execute("PRAGMA user_version")
        row = await cursor.fetchone()
        live_version = (target_version if target_version is not None
                        else int(row[0]) if row is not None else None)
        if not force and reuse_if_fresh:
            existing = _find_reusable_snapshot(
                store, expected_version=live_version,
                max_age_seconds=window, verify_checksum=True)
            if existing is not None:
                return _result_from_reused_manifest(
                    store, existing, purpose, "fresh_verified_snapshot_reused")
        if store.free_bytes() < max(1, int(_FREE_SPACE_SAFETY)):
            raise MigrationBackupError(
                "backup: insufficient free space for snapshot copy")
        comp_mode = str(compression or "auto").strip().lower()
        want_compression = (comp_mode in ("auto", _COMPRESSION_ZSTD)
                            and bool(_zstd_binary()))
        reason = ("compression_disabled" if comp_mode == _COMPRESSION_NONE
                  else ("compression_unavailable"
                        if not _zstd_binary() else "uncompressed"))
        temp_sqlite = store.temp_path(SNAPSHOT_TEMP_PREFIX, ".db")
        try:
            escaped = str(temp_sqlite).replace("'", "''")
            await db.db.execute(f"VACUUM INTO '{escaped}'")
            return _finalize_snapshot_locked(
                store, temp_sqlite, purpose=purpose,
                target_version=target_version,
                try_compression=want_compression,
                source_method="vacuum_into_memory_source",
                source_db_bytes=0, source_wal_bytes=0,
                compression_reason=reason)
        except SnapshotError:
            raise
        except Exception as exc:
            raise SnapshotError("backup: snapshot creation failed") from exc
        finally:
            try:
                if temp_sqlite.exists():
                    temp_sqlite.unlink()
            except OSError:
                pass


def snapshot_status(*, backup_dir: str | os.PathLike | None = None,
                    storage: BackupStorage | None = None,
                    verify_checksum: bool = False) -> dict:
    store = _resolve_storage(backup_dir, storage)
    manifest = _load_current_manifest(store)
    verified = None
    verify_error = ""
    if manifest:
        try:
            _verify_manifest_storage(
                store, manifest, deep=False,
                expected_user_version=None) if verify_checksum else None
            if verify_checksum:
                verified = True
            else:
                verified = (store.exists(manifest["filename"])
                            and store.size(manifest["filename"])
                            == int(manifest["size_bytes"]))
        except SnapshotError as exc:
            verified = False
            verify_error = str(exc)
    legacy: list[dict] = []
    for name in store.list_names():
        if name.startswith(".") or name == CURRENT_SNAPSHOT_MANIFEST:
            continue
        if _is_full_backup_name(name) and not (
                manifest and manifest.get("filename") == name):
            legacy.append({"name": name, "size_bytes": store.size(name),
                           "mtime": store.mtime(name)})
    return {
        "dir": str(store.root),
        "free_bytes": store.free_bytes(),
        "manifest": manifest,
        "current_filename": manifest.get("filename") if manifest else None,
        "current_verified": verified,
        "verify_error": verify_error,
        "legacy_full_copies": sorted(legacy, key=lambda x: x["name"]),
        "legacy_count": len(legacy),
    }


def verify_current_snapshot(*, backup_dir: str | os.PathLike | None = None,
                            storage: BackupStorage | None = None,
                            deep: bool = True,
                            expected_user_version: int | None = None) -> dict:
    store = _resolve_storage(backup_dir, storage)
    with store.lock():
        _recover_incomplete_locked(store)
        manifest = _load_current_manifest(store)
        if not manifest:
            raise SnapshotError("backup: no current snapshot manifest")
        return _verify_manifest_storage(
            store, manifest, deep=deep,
            expected_user_version=expected_user_version)


def restore_current_snapshot(
        target_path: str | os.PathLike, *,
        backup_dir: str | os.PathLike | None = None,
        storage: BackupStorage | None = None,
        force: bool = False) -> dict:
    """Restore the single current snapshot into `target_path` safely.

    Service must be stopped by the operator (documented runbook); this routine
    verifies the stored checksum and SQLite integrity before replacing the
    target atomically, and removes stale target `-wal`/`-shm` sidecars only
    after a verified replace.
    """
    store = _resolve_storage(backup_dir, storage)
    target = Path(target_path)
    if target.exists() and not force:
        raise SnapshotError("backup: restore target exists (use --force)")
    target.parent.mkdir(parents=True, exist_ok=True)
    with store.lock():
        _recover_incomplete_locked(store)
        manifest = _load_current_manifest(store)
        if not manifest:
            raise SnapshotError("backup: no current snapshot manifest")
        verify = _verify_manifest_storage(
            store, manifest, deep=False, expected_user_version=None)
        expected_version = int(
            manifest.get("sqlite", {}).get("user_version", 0))
        fd, raw = tempfile.mkstemp(
            prefix=f".{target.name}.restore-", suffix=".tmp",
            dir=str(target.parent))
        os.close(fd)
        tmp = Path(raw)
        try:
            if manifest.get("compression") == _COMPRESSION_ZSTD:
                with _materialize_storage_object(
                        store, manifest["filename"]) as local_file:
                    digest, total = _decompress_zstd_file(local_file, tmp)
                if digest != manifest.get("uncompressed_sha256"):
                    raise SnapshotError(
                        "backup: decompressed checksum mismatch")
                if total != int(manifest.get("uncompressed_bytes", -1)):
                    raise SnapshotError("backup: decompressed size mismatch")
            else:
                store.copy_to_local(manifest["filename"], tmp)
                if _sha256_file(tmp) != manifest.get("uncompressed_sha256"):
                    raise SnapshotError("backup: checksum mismatch on restore")
            meta = _inspect_sqlite(
                tmp, expected_user_version=expected_version)
            with open(tmp, "rb") as fh:
                os.fsync(fh.fileno())
            if target.exists() and force:
                os.replace(str(tmp), str(target))
                for suffix in ("-wal", "-shm"):
                    try:
                        Path(str(target) + suffix).unlink(missing_ok=True)
                    except OSError:
                        pass
            elif target.exists():
                raise SnapshotError(
                    "backup: restore target exists (use --force)")
            else:
                os.replace(str(tmp), str(target))
            fsync_fd = os.open(str(target.parent), os.O_RDONLY)
            try:
                os.fsync(fsync_fd)
            except OSError:
                pass
            finally:
                os.close(fsync_fd)
            return {
                "restored_path": str(target),
                "filename": manifest["filename"],
                "format": manifest.get("format"),
                "compression": manifest.get("compression"),
                "size_bytes": target.stat().st_size,
                "sha256": verify["sha256"],
                "uncompressed_sha256": manifest.get("uncompressed_sha256"),
                "integrity_check": meta["integrity_check"],
                "user_version": meta["user_version"],
                "schema_objects": meta["schema_objects"],
            }
        finally:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass


def _adopt_legacy_locked(storage: BackupStorage, *,
                         source_name: str | None = None,
                         expected_user_version: int | None = None,
                         purpose: str = "legacy_adopt") -> SnapshotResult:
    existing = _load_current_manifest(storage)
    if existing:
        return _result_from_reused_manifest(
            storage, existing, purpose, "current_snapshot_already_present")
    candidates: list[str] = []
    for name in storage.list_names():
        if name.startswith(".") or name == CURRENT_SNAPSHOT_MANIFEST:
            continue
        if not _is_full_backup_name(name):
            continue
        if source_name is not None and name != source_name:
            continue
        if not name.endswith(".db"):
            continue
        candidates.append(name)
    if not candidates:
        raise SnapshotError("backup: no legacy SQLite snapshot to adopt")
    matching: list[str] = []
    for name in candidates:
        try:
            header_ver = _sqlite_header_user_version(
                Path(storage.local_path(name)))
        except Exception:
            header_ver = None
        if (expected_user_version is not None
                and header_ver is not None
                and int(header_ver) != int(expected_user_version)):
            continue
        matching.append(name)
    if expected_user_version is not None and not matching and source_name is None:
        # Some legacy copy may be a valid SQLite file without header parity;
        # fail closed rather than adopt a snapshot incompatible with live schema.
        raise SnapshotError(
            "backup: no legacy snapshot matches current user_version")
    pool = matching or candidates
    pool.sort(key=lambda n: (storage.mtime(n), n), reverse=True)
    chosen = pool[0]
    local = Path(storage.local_path(chosen))
    meta = _inspect_sqlite(local, expected_user_version=expected_user_version)
    uncompr_size = int(local.stat().st_size)
    uncompr_sha = _sha256_file(local)
    target_name = f"{CURRENT_SNAPSHOT_STEM}.db"
    if chosen != target_name:
        if storage.exists(target_name):
            # Canonical path without a manifest is an unverified orphan; keep
            # it untouched and refuse rather than silently overwrite it.
            raise SnapshotError(
                "backup: canonical snapshot path exists without manifest")
        storage.promote(chosen, target_name)
    manifest = _build_manifest(
        filename=target_name, format_name=_FORMAT_SQLITE,
        compression=_COMPRESSION_NONE, size_bytes=uncompr_size,
        uncompressed_bytes=uncompr_size, sha256=uncompr_sha,
        uncompressed_sha256=uncompr_sha, sqlite_meta=meta,
        source_method="legacy_adopted", source_db_bytes=uncompr_size,
        source_wal_bytes=0, purpose=purpose,
        created_ts=storage.mtime(target_name),
        legacy_adopted=True, reason="legacy_snapshot_adopted")
    pending_name = f"{PENDING_MANIFEST_PREFIX}{uuid.uuid4().hex}.json"
    try:
        storage.write_json_atomic(pending_name, manifest)
        storage.promote(pending_name, CURRENT_SNAPSHOT_MANIFEST)
        pending_name = None
    finally:
        if pending_name:
            try:
                storage.remove(pending_name)
            except Exception:
                pass
    return SnapshotResult(
        path=Path(storage.local_path(target_name)), manifest=manifest,
        created=False, reused=True, format=_FORMAT_SQLITE,
        compression=_COMPRESSION_NONE, size_bytes=uncompr_size,
        uncompressed_bytes=uncompr_size, reason="legacy_snapshot_adopted",
        adopted=True)


def adopt_legacy_snapshot(*, backup_dir: str | os.PathLike | None = None,
                          storage: BackupStorage | None = None,
                          source_name: str | None = None,
                          expected_user_version: int | None = None,
                          purpose: str = "legacy_adopt") -> SnapshotResult:
    store = _resolve_storage(backup_dir, storage)
    with store.lock():
        _ensure_ready_and_recover(store)
        return _adopt_legacy_locked(
            store, source_name=source_name,
            expected_user_version=expected_user_version, purpose=purpose)


# ── release classification / unified lifecycle decisions ────────────────────

def decide_release_backup(
        *,
        release_class: str | None = None,
        has_schema_ddl: bool = False,
        irreversible_data_change: bool = False,
        old_code_schema_compatible: bool | None = None
) -> ReleaseBackupDecision:
    """Deterministic policy decision for a release/data operation.

    `old_code_schema_compatible` is a proof status (`True` means the previous
    code was explicitly verified to read/write the current schema and data
    contract safely). `None` means not proven and must not be treated as safe
    merely because no new DDL was added.
    """
    cls = str(release_class or "").strip().lower().replace("_", "-")
    if cls in ("schema", "schema-change", "ddl"):
        cls = "ddl"
    elif cls in ("data", "irreversible-data", "data-op", "migration"):
        cls = "irreversible"
    elif cls not in ("code-only", "unproven", "incompatible", ""):
        cls = "unproven"

    def _risky(classification: str, reason: str) -> ReleaseBackupDecision:
        return ReleaseBackupDecision(
            classification=classification,
            requires_existing_verified_backup=True,
            requires_fresh_snapshot=True,
            may_create_new_snapshot=True,
            reuse_existing_only=False,
            reason=reason)

    if irreversible_data_change or cls == "irreversible":
        return _risky(
            "irreversible",
            "irreversible_data_change_requires_current_verified_snapshot")
    if has_schema_ddl or cls == "ddl":
        return _risky(
            "ddl", "schema_ddl_requires_current_verified_snapshot")
    if cls == "code-only":
        if old_code_schema_compatible is True:
            return ReleaseBackupDecision(
                classification="code-only",
                requires_existing_verified_backup=True,
                requires_fresh_snapshot=False,
                may_create_new_snapshot=False,
                reuse_existing_only=True,
                reason=("code_only_with_proven_schema_compatibility_"
                        "reuse_existing_no_new_backup"))
        if old_code_schema_compatible is False:
            return _risky(
                "incompatible",
                "old_code_schema_incompatible_requires_snapshot")
        return _risky(
            "unproven",
            "old_code_schema_compatibility_not_proven_requires_snapshot")
    if old_code_schema_compatible is True:
        return ReleaseBackupDecision(
            classification="code-only",
            requires_existing_verified_backup=True,
            requires_fresh_snapshot=False,
            may_create_new_snapshot=False,
            reuse_existing_only=True,
            reason=("code_only_with_proven_schema_compatibility_"
                    "reuse_existing_no_new_backup"))
    if old_code_schema_compatible is False:
        return _risky(
            "incompatible",
            "old_code_schema_incompatible_requires_snapshot")
    return _risky(
        "unproven",
        "release_compatibility_not_proven_requires_snapshot")


def ensure_release_backup(
        db_path: str | os.PathLike, *,
        release_class: str | None = None,
        has_schema_ddl: bool = False,
        irreversible_data_change: bool = False,
        old_code_schema_compatible: bool | None = None,
        backup_dir: str | os.PathLike | None = None,
        storage: BackupStorage | None = None,
        purpose: str = "deploy",
        compression: str = "auto",
        reuse_window_seconds: float | None = None,
        force: bool = False
) -> tuple[ReleaseBackupDecision, SnapshotResult | None]:
    """Enforce release policy: reuse for proven code-only, fresh snapshot for
    DDL/irreversible/risky operations."""
    decision = decide_release_backup(
        release_class=release_class, has_schema_ddl=has_schema_ddl,
        irreversible_data_change=irreversible_data_change,
        old_code_schema_compatible=old_code_schema_compatible)
    path = Path(db_path)
    if not path.exists():
        raise SnapshotError("backup: source database not found")
    store = _resolve_storage(backup_dir, storage)
    live_version = _read_live_user_version(path)
    if decision.reuse_existing_only:
        if force:
            raise SnapshotError(
                "backup: --force cannot create a new full copy solely for a "
                "proven code-only release")
        with store.lock():
            _ensure_ready_and_recover(store)
            manifest = _load_current_manifest(store)
            if not manifest:
                try:
                    adapted = _adopt_legacy_locked(
                        store, expected_user_version=live_version,
                        purpose=purpose)
                    return decision, adapted
                except SnapshotError as exc:
                    raise SnapshotError(
                        "backup: no suitable verified existing snapshot for "
                        "code-only release; refusing to create a new full "
                        "copy solely for deploy") from exc
            existing = _find_reusable_snapshot(
                store, expected_version=live_version,
                max_age_seconds=_FRESH_BACKUP_DAYS_FALLBACK * 86400.0,
                verify_checksum=True)
            if existing is None:
                raise SnapshotError(
                    "backup: no suitable verified existing snapshot for "
                    "code-only release; refusing to create a new full copy "
                    "solely for deploy")
            result = _result_from_reused_manifest(
                store, existing, purpose,
                "code_only_release_reused_verified_snapshot")
            return decision, result
    result = create_current_snapshot_sync(
        path, backup_dir=backup_dir, storage=store, purpose=purpose,
        compression=compression, force=bool(force), reuse_if_fresh=not bool(force),
        reuse_window_seconds=reuse_window_seconds)
    return decision, result


# ── daily job service ──────────────────────────────────────────────────────

class MemoryBackupService:
    """Daily unified snapshot + text export of memory facts."""

    JOB_ID = "memory_backup_job"
    #: Явный grace (P0 scheduler, LVS-SCH-01/03): daily cron, 3600 s < суток.
    _MISFIRE_GRACE_SECONDS = 3600

    def __init__(self, db) -> None:
        self._db = db
        self._scheduler = AsyncIOScheduler(timezone=hot.get("limits.summary_timezone", settings.SUMMARY_TIMEZONE))

    @staticmethod
    def _parse_hour(value: str) -> tuple[int, int]:
        try:
            hour, minute = str(value).split(":")
            return int(hour), int(minute)
        except (ValueError, AttributeError):
            logger.warning(
                "MEMORY_BACKUP_HOUR=%r invalid — default 05:00 (64.3)", value)
            return 5, 0

    def start(self) -> None:
        hour, minute = self._parse_hour(hot.get("limits.memory_backup_hour", settings.MEMORY_BACKUP_HOUR))
        self._scheduler.add_job(
            self._tick,
            CronTrigger(hour=hour, minute=minute,
                        timezone=hot.get("limits.summary_timezone", settings.SUMMARY_TIMEZONE)),
            id=self.JOB_ID,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            # P0 scheduler (LVS-SCH-01/03): daily backup — 3600 s < суток;
            # поздний запуск лучше пропуска, grace не маскирует сбой backup.
            misfire_grace_time=self._MISFIRE_GRACE_SECONDS,
        )
        self._scheduler.start()
        logger.info(
            "MemoryBackup scheduler started (daily %s %s)",
            hot.get("limits.memory_backup_hour", settings.MEMORY_BACKUP_HOUR), hot.get("limits.summary_timezone", settings.SUMMARY_TIMEZONE),
        )

    async def shutdown(self) -> None:
        try:
            if self._scheduler.running:
                self._scheduler.shutdown(wait=False)
                await asyncio.sleep(0)
            logger.info("MemoryBackup scheduler stopped")
        except SchedulerNotRunningError:
            logger.info("MemoryBackup scheduler was not running — nothing to stop")

    async def _tick(self) -> None:
        try:
            await self.backup_and_export()
        except Exception as exc:
            logger.warning("memory_backup: daily job failed", exc_info=True)
            # MCA-17 (`backup.memory`): терминал прерванного job.
            _emit_backup("failed", level="WARN", exc=exc)

    async def backup_and_export(self) -> None:
        """Daily unified snapshot + facts export; lazy skip on empty memory;
        one verified current snapshot shared by all purposes. MCA-17: one
        terminal emit per run."""
        cursor = await self._db.db.execute(
            "SELECT (SELECT COUNT(*) FROM graph_facts) + "
            "(SELECT COUNT(*) FROM smart_archive_facts)")
        row = await cursor.fetchone()
        if not row or not row[0]:
            logger.info("memory_backup: memory empty — backup/export skipped")
            _emit_backup("skipped")
            return
        directory = _resolve_backup_dir()
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            logger.warning("memory_backup: cannot create backup directory (%s) — skipped",
                           type(exc).__name__)
            _emit_backup("failed", level="WARN", exc=exc)
            return
        stamp = datetime.datetime.now().strftime("%Y%m%d")
        await self._backup_db(directory, stamp)
        await self._export_facts(directory, stamp)
        self._rotate(directory)
        _emit_backup("success")

    async def _backup_db(self, directory: Path, stamp: str) -> None:
        """Unified snapshot creation/reuse (kept as a testable method)."""
        result = await ensure_current_snapshot(
            self._db, backup_dir=directory, purpose="daily",
            reuse_if_fresh=True, compression="auto")
        logger.info(
            "memory_backup: snapshot ready | created=%s reused=%s format=%s",
            result.created, result.reused, result.format)

    async def _backup_subprocess(self, target: Path) -> None:
        """Legacy fallback helper retained for compatibility with old tests;
        primary snapshots use the Online Backup API path above."""
        raw = str(getattr(self._db, "db_path", "") or "")
        if raw in ("", ":memory:"):
            logger.warning("memory_backup: sqlite3 CLI fallback unavailable "
                           "for in-memory DB — backup skipped")
            return
        try:
            process = await asyncio.create_subprocess_exec(
                "sqlite3", raw, f".backup '{target}'",
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await process.communicate()
            if process.returncode == 0:
                logger.info("memory_backup: sqlite3 .backup -> %s", target)
            else:
                logger.warning(
                    "memory_backup: sqlite3 .backup failed rc=%d",
                    process.returncode)
        except FileNotFoundError:
            logger.warning("memory_backup: sqlite3 CLI not found — backup skipped")
        except Exception:
            logger.warning("memory_backup: subprocess backup failed", exc_info=True)

    async def _export_facts(self, directory: Path, stamp: str) -> None:
        """facts_*.txt — построчный дамп ЧИТАЕМЫЙ глазами (UTF-8, без JSON/
        экранирований): graph_facts (сортировка по created_at) +
        smart_archive_facts (сортировка по timestamp)."""
        try:
            cursor = await self._db.db.execute(
                "SELECT chat_id, fact, origin, status, weight, created_at "
                "FROM graph_facts ORDER BY created_at")
            graph_rows = await cursor.fetchall()
            cursor = await self._db.db.execute(
                "SELECT chat_id, fact FROM smart_archive_facts ORDER BY timestamp")
            archive_rows = await cursor.fetchall()
            lines = []
            for row in graph_rows:
                created = datetime.datetime.fromtimestamp(
                    row["created_at"]).strftime("%Y-%m-%d")
                lines.append(
                    f"[{row['chat_id']}] {row['origin']} {row['status']} "
                    f"weight={row['weight']:g} created={created} {row['fact']}")
            for row in archive_rows:
                lines.append(f"[archive] [{row['chat_id']}] {row['fact']}")
            target = directory / f"{_EXPORT_PREFIX}{stamp}.txt"
            tmp = directory / f".{_EXPORT_PREFIX}{stamp}.{uuid.uuid4().hex}.tmp"
            try:
                tmp.write_text("\n".join(lines) + ("\n" if lines else ""),
                               encoding="utf-8")
                with open(tmp, "rb") as fh:
                    os.fsync(fh.fileno())
                os.replace(str(tmp), str(target))
            finally:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
            logger.info("memory_backup: exported %d lines -> %s",
                        len(lines), target)
        except Exception:
            logger.warning("memory_backup: facts export failed", exc_info=True)

    def _rotate(self, directory: Path) -> None:
        """Enforce the single-current full-copy policy and facts retention.

        All full SQLite copies (daily/current, legacy deploy, migration,
        memory-rebuild) are one unified set: the manifest-referenced current
        snapshot is protected, or the newest copy if no manifest exists yet.
        `facts_*.txt` keeps exactly one paired export. Non-SQLite datasets
        (PostgreSQL dumps, config directories, radio data, working DB/WAL/SHM)
        are never matching patterns and stay untouched.
        """
        try:
            from services.disk_retention import (
                prune_db_backups, prune_facts_exports)
            prune_db_backups(directory, keep=1)
            prune_facts_exports(directory, keep=1)
        except Exception:
            logger.warning("memory_backup: rotation failed", exc_info=True)


# ── migration backup guard ─────────────────────────────────────────────────

async def migration_backup(db, *, backup_dir: str | Path | None = None,
                           target_version: int | None = None) -> Path | None:
    """Pre-migration guard: ensure the single current verified snapshot.

    Returns the canonical snapshot path, or `None` when backup is not
    applicable (in-memory/nonexistent DB). Reuses a fresh verified snapshot
    (daily/pre-deploy) instead of creating a duplicate; on failure raises
    MigrationBackupError and leaves the previous verified copy untouched.
    """
    raw = str(getattr(db, "db_path", "") or "")
    if raw in (":memory:", ""):
        return None
    db_path = Path(raw)
    if not db_path.exists():
        return None
    directory = (Path(backup_dir) if backup_dir
                 else _default_migration_backup_dir(db_path))
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise MigrationBackupError("backup: cannot create target dir") from exc
    try:
        result = await ensure_current_snapshot(
            db, backup_dir=directory, purpose="pre_migration",
            target_version=target_version, reuse_if_fresh=True)
    except MigrationBackupError:
        raise
    except SnapshotError as exc:
        raise MigrationBackupError(str(exc)) from exc
    logger.info(
        "memory_backup: pre-migration snapshot ready | created=%s reused=%s "
        "target_version=%s", result.created, result.reused, target_version)
    return result.path
