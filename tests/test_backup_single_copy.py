"""OPS-BACKUP-SINGLE-COPY-01 deterministic verification.

Covers owner directive 2026-12-15 §8:
  * code-only vs DDL/irreversible release backup decision and no new full
    copy solely for a proven code-only deploy;
  * one permanent verified current snapshot, atomic replacement, integrity
    failure preserving the old verified copy, interrupted-backup recovery;
  * insufficient free space fail-closed and safe uncompressed fallback;
  * snapshot reuse daily + pre-migration (+ memory-rebuild safety);
  * SQLite Online Backup API + optional zstd roundtrip/restore integrity and
    honest uncompressed fallback when compression is unavailable/ineffective;
  * non-SQLite/PG/config/radio data preservation and working DB/WAL/SHM
    untouched; no duplicate legacy full copies after adoption/cleanup.
"""
import asyncio
import json
import os
import shutil
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import manage
import services.disk_retention as dr
import services.memory_backup as mb
from config.settings import settings
from services.backup_storage import (
    CURRENT_SNAPSHOT_MANIFEST,
    PENDING_MANIFEST_PREFIX,
    SNAPSHOT_TEMP_PREFIX,
)
from services.database import DatabaseService


def _make_db(path: Path, *, rows: int = 20, user_version: int = 64,
             wal: bool = True) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    if wal:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, text TEXT)")
    conn.executemany(
        "INSERT INTO items(text) VALUES (?)",
        [(f"payload-{i}-" + ("abc123 " * 40),) for i in range(rows)])
    conn.execute(f"PRAGMA user_version = {user_version}")
    conn.commit()
    conn.close()
    return path


def _full_copy_names(directory: Path) -> list[str]:
    return sorted(p.name for p in directory.iterdir()
                  if p.is_file() and dr.is_full_db_backup_name(p.name))


def _manifest(directory: Path) -> dict:
    return json.loads(
        (directory / CURRENT_SNAPSHOT_MANIFEST).read_text(encoding="utf-8"))


# ── release classification ──────────────────────────────────────────────────

def test_release_decision_code_only_vs_ddl_vs_irreversible():
    code_only = mb.decide_release_backup(
        release_class="code-only", old_code_schema_compatible=True)
    assert code_only.classification == "code-only"
    assert code_only.requires_fresh_snapshot is False
    assert code_only.may_create_new_snapshot is False
    assert code_only.reuse_existing_only is True
    assert code_only.requires_existing_verified_backup is True

    unproven = mb.decide_release_backup(
        release_class="code-only", old_code_schema_compatible=None)
    assert unproven.classification == "unproven"
    assert unproven.requires_fresh_snapshot is True
    assert unproven.may_create_new_snapshot is True

    incompatible = mb.decide_release_backup(
        release_class="code-only", old_code_schema_compatible=False)
    assert incompatible.classification == "incompatible"
    assert incompatible.requires_fresh_snapshot is True

    ddl = mb.decide_release_backup(has_schema_ddl=True,
                                   old_code_schema_compatible=True)
    assert ddl.classification == "ddl"
    assert ddl.requires_fresh_snapshot is True
    assert ddl.may_create_new_snapshot is True

    irreversible = mb.decide_release_backup(
        irreversible_data_change=True, old_code_schema_compatible=True)
    assert irreversible.classification == "irreversible"
    assert irreversible.requires_fresh_snapshot is True

    # An explicit code-only label cannot hide an actual DDL/data change.
    escalated = mb.decide_release_backup(
        release_class="code-only", has_schema_ddl=True,
        old_code_schema_compatible=True)
    assert escalated.classification == "ddl"
    assert escalated.requires_fresh_snapshot is True


def test_code_only_release_reuses_existing_snapshot_without_new_copy(tmp_path):
    source = _make_db(tmp_path / "live.db")
    backup_dir = tmp_path / "backups"
    created = mb.create_current_snapshot_sync(
        source, backup_dir=backup_dir, purpose="daily",
        compression="none")
    before_bytes = created.path.read_bytes()
    before_manifest = _manifest(backup_dir)
    decision, result = mb.ensure_release_backup(
        source, release_class="code-only",
        old_code_schema_compatible=True, backup_dir=backup_dir,
        purpose="deploy")
    assert decision.classification == "code-only"
    assert result is not None and result.reused and not result.created
    assert result.path == created.path
    assert result.path.read_bytes() == before_bytes
    assert _manifest(backup_dir)["filename"] == before_manifest["filename"]
    assert _full_copy_names(backup_dir) == [created.path.name]


def test_code_only_release_without_existing_backup_refuses_to_create(tmp_path):
    source = _make_db(tmp_path / "live.db")
    backup_dir = tmp_path / "backups"
    with pytest.raises(mb.SnapshotError, match="refusing to create"):
        mb.ensure_release_backup(
            source, release_class="code-only",
            old_code_schema_compatible=True, backup_dir=backup_dir,
            purpose="deploy")
    assert not backup_dir.exists() or _full_copy_names(backup_dir) == []
    assert not (backup_dir / CURRENT_SNAPSHOT_MANIFEST).exists()


def test_ddl_release_creates_snapshot_and_reuses_fresh_then_replaces(tmp_path):
    source = _make_db(tmp_path / "live.db")
    backup_dir = tmp_path / "backups"
    decision, first = mb.ensure_release_backup(
        source, release_class="ddl", backup_dir=backup_dir,
        purpose="deploy", compression="none")
    assert decision.requires_fresh_snapshot
    assert first is not None and first.created
    assert (backup_dir / CURRENT_SNAPSHOT_MANIFEST).is_file()
    assert _full_copy_names(backup_dir) == [first.path.name]

    decision2, second = mb.ensure_release_backup(
        source, release_class="ddl", backup_dir=backup_dir,
        purpose="deploy", compression="none")
    assert second is not None and second.reused and not second.created
    assert second.path == first.path
    assert _full_copy_names(backup_dir) == [first.path.name]
    assert "deploy" in _manifest(backup_dir)["purposes"]

    # Age the snapshot beyond the reuse window: risky release must create a
    # new verified copy and atomically replace the old one, never duplicate.
    man = _manifest(backup_dir)
    man["created_ts"] = time.time() - 7200
    (backup_dir / CURRENT_SNAPSHOT_MANIFEST).write_text(
        json.dumps(man), encoding="utf-8")
    _, third = mb.ensure_release_backup(
        source, release_class="ddl", backup_dir=backup_dir,
        purpose="deploy", compression="none")
    assert third is not None and third.created and not third.reused
    assert _full_copy_names(backup_dir) == [third.path.name]
    assert _manifest(backup_dir)["created_ts"] > time.time() - 60


def test_irreversible_release_requires_snapshot_even_if_code_compatible(
        tmp_path):
    source = _make_db(tmp_path / "live.db")
    backup_dir = tmp_path / "backups"
    decision, result = mb.ensure_release_backup(
        source, irreversible_data_change=True,
        old_code_schema_compatible=True, backup_dir=backup_dir,
        purpose="irreversible")
    assert decision.classification == "irreversible"
    assert decision.requires_fresh_snapshot
    assert result is not None and result.created


# ── atomic replace / integrity / recovery / space ───────────────────────────

def test_integrity_failure_preserves_old_verified_copy_and_manifest(
        tmp_path, monkeypatch):
    source = _make_db(tmp_path / "live.db")
    backup_dir = tmp_path / "backups"
    old = mb.create_current_snapshot_sync(
        source, backup_dir=backup_dir, purpose="daily",
        compression="none")
    old_bytes = old.path.read_bytes()
    old_manifest_text = (backup_dir / CURRENT_SNAPSHOT_MANIFEST).read_text(
        encoding="utf-8")

    def _bad_inspect(path, **kwargs):
        raise mb.SnapshotError("backup: integrity_check != ok")
    monkeypatch.setattr(mb, "_inspect_sqlite", _bad_inspect)
    with pytest.raises(mb.SnapshotError, match="integrity_check"):
        mb.create_current_snapshot_sync(
            source, backup_dir=backup_dir, purpose="daily",
            compression="none", force=True)
    assert old.path.exists()
    assert old.path.read_bytes() == old_bytes
    assert (backup_dir / CURRENT_SNAPSHOT_MANIFEST).read_text(
        encoding="utf-8") == old_manifest_text
    assert _full_copy_names(backup_dir) == [old.path.name]
    assert not list(backup_dir.glob(f"{SNAPSHOT_TEMP_PREFIX}*"))


def test_copy_failure_midway_cleans_temp_and_preserves_old(tmp_path,
                                                           monkeypatch):
    source = _make_db(tmp_path / "live.db")
    backup_dir = tmp_path / "backups"
    old = mb.create_current_snapshot_sync(
        source, backup_dir=backup_dir, purpose="daily",
        compression="none")
    old_bytes = old.path.read_bytes()

    def _partial_fail(db_path, target):
        target.write_bytes(b"partial-not-sqlite")
        raise mb.SnapshotError("backup: simulated interrupted copy")
    monkeypatch.setattr(mb, "_copy_sqlite_file_to_temp", _partial_fail)
    with pytest.raises(mb.SnapshotError, match="interrupted"):
        mb.create_current_snapshot_sync(
            source, backup_dir=backup_dir, purpose="daily",
            compression="none", force=True)
    assert old.path.read_bytes() == old_bytes
    assert _full_copy_names(backup_dir) == [old.path.name]
    assert not list(backup_dir.glob(f"{SNAPSHOT_TEMP_PREFIX}*"))


def test_interrupted_publish_pending_manifest_is_recovered(tmp_path,
                                                            monkeypatch):
    source = _make_db(tmp_path / "live.db")
    backup_dir = tmp_path / "backups"
    first = mb.create_current_snapshot_sync(
        source, backup_dir=backup_dir, purpose="daily",
        compression="none")
    # Simulate crash after snapshot publish but before manifest promotion.
    # Also leave an orphan temp file to verify cleanup.
    orphan = backup_dir / f"{SNAPSHOT_TEMP_PREFIX}deadbeef.db"
    orphan.write_bytes(b"orphan")

    from services.backup_storage import LocalFilesystemBackupStorage
    storage = LocalFilesystemBackupStorage(backup_dir)
    real_promote = storage.promote

    def _crash_manifest_promote(src_name, dst_name):
        if dst_name == CURRENT_SNAPSHOT_MANIFEST:
            raise OSError("simulated crash before manifest rename")
        return real_promote(src_name, dst_name)
    monkeypatch.setattr(storage, "promote", _crash_manifest_promote)

    # Make the source change so the new snapshot has new bytes.
    conn = sqlite3.connect(str(source))
    conn.execute("INSERT INTO items(text) VALUES ('changed-after-first')")
    conn.commit()
    conn.close()
    with pytest.raises(mb.SnapshotError):
        mb.create_current_snapshot_sync(
            source, backup_dir=backup_dir, storage=storage,
            purpose="daily", compression="none", force=True)
    # Crash state: new snapshot file published, pending manifest present;
    # old manifest still on disk.
    assert list(backup_dir.glob(f"{PENDING_MANIFEST_PREFIX}*"))
    assert (backup_dir / CURRENT_SNAPSHOT_MANIFEST).is_file()
    assert len(_full_copy_names(backup_dir)) == 1

    # Restore normal storage and run a normal operation: recovery must promote
    # the pending manifest, remove orphans and keep the new verified snapshot.
    monkeypatch.setattr(storage, "promote", real_promote)
    report = mb.verify_current_snapshot(
        backup_dir=backup_dir, storage=storage, deep=True)
    assert report["ok"] is True
    assert not list(backup_dir.glob(f"{PENDING_MANIFEST_PREFIX}*"))
    assert not list(backup_dir.glob(f"{SNAPSHOT_TEMP_PREFIX}*"))
    assert _full_copy_names(backup_dir) == [_manifest(backup_dir)["filename"]]
    restored = tmp_path / "restored_after_recovery.db"
    mb.restore_current_snapshot(restored, backup_dir=backup_dir,
                                storage=storage)
    conn = sqlite3.connect(str(restored))
    try:
        texts = [r[0] for r in conn.execute("SELECT text FROM items")]
    finally:
        conn.close()
    assert "changed-after-first" in texts


def test_stale_pending_manifest_and_orphan_temp_do_not_break_old_snapshot(
        tmp_path):
    source = _make_db(tmp_path / "live.db")
    backup_dir = tmp_path / "backups"
    old = mb.create_current_snapshot_sync(
        source, backup_dir=backup_dir, purpose="daily",
        compression="none")
    old_manifest_text = (backup_dir / CURRENT_SNAPSHOT_MANIFEST).read_text(
        encoding="utf-8")
    stale_pending = backup_dir / f"{PENDING_MANIFEST_PREFIX}stale.json"
    stale_pending.write_text(json.dumps({
        "schema": 1, "dataset": "sqlite_adminbot", "status": "verified",
        "filename": old.path.name, "format": "sqlite", "compression": "none",
        "size_bytes": 1, "sha256": "0" * 64,
    }), encoding="utf-8")
    orphan = backup_dir / f"{SNAPSHOT_TEMP_PREFIX}orphan.db"
    orphan.write_bytes(b"partial")
    # A normal verify/ensure path recovers stale state and keeps the valid old.
    mb.verify_current_snapshot(backup_dir=backup_dir, deep=True)
    assert old.path.exists()
    assert (backup_dir / CURRENT_SNAPSHOT_MANIFEST).read_text(
        encoding="utf-8") == old_manifest_text
    assert not stale_pending.exists() and not orphan.exists()
    assert _full_copy_names(backup_dir) == [old.path.name]


def test_insufficient_space_defers_and_preserves_old_copy(tmp_path,
                                                          monkeypatch):
    source = _make_db(tmp_path / "live.db", rows=50)
    backup_dir = tmp_path / "backups"
    old = mb.create_current_snapshot_sync(
        source, backup_dir=backup_dir, purpose="daily",
        compression="none")
    old_bytes = old.path.read_bytes()
    old_manifest = (backup_dir / CURRENT_SNAPSHOT_MANIFEST).read_text(
        encoding="utf-8")

    class _Full:
        free = 0
        total = 1
        used = 1
    monkeypatch.setattr(mb.shutil, "disk_usage", lambda p: _Full())
    with pytest.raises(mb.MigrationBackupError, match="insufficient free space"):
        mb.create_current_snapshot_sync(
            source, backup_dir=backup_dir, purpose="daily",
            compression="auto", force=True)
    assert old.path.read_bytes() == old_bytes
    assert (backup_dir / CURRENT_SNAPSHOT_MANIFEST).read_text(
        encoding="utf-8") == old_manifest
    assert _full_copy_names(backup_dir) == [old.path.name]
    assert not list(backup_dir.glob(f"{SNAPSHOT_TEMP_PREFIX}*"))


def test_insufficient_space_for_compression_falls_back_uncompressed(
        tmp_path, monkeypatch):
    source = _make_db(tmp_path / "live.db", rows=80)
    backup_dir = tmp_path / "backups"
    source_bytes = source.stat().st_size
    class _Tight:
        free = int(source_bytes * 1.5)
        total = free * 2
        used = free
    monkeypatch.setattr(mb.shutil, "disk_usage", lambda p: _Tight())
    result = mb.create_current_snapshot_sync(
        source, backup_dir=backup_dir, purpose="daily",
        compression="auto")
    assert result.created
    assert result.compression == "none"
    assert result.reason == "insufficient_space_for_compression"
    assert _manifest(backup_dir)["format"] == "sqlite"
    mb.verify_current_snapshot(backup_dir=backup_dir, deep=True)


# ── reuse across purposes ───────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_daily_and_pre_migration_reuse_one_snapshot(tmp_path,
                                                           monkeypatch):
    live = tmp_path / "app" / "live.db"
    live.parent.mkdir(parents=True)
    backup_dir = tmp_path / "backups"
    db = DatabaseService(str(live))
    await db.initialize()
    try:
        await db.insert_graph_fact(-100, "факт для бэкапа", "search_fact",
                                   None)
        svc = mb.MemoryBackupService(db)
        # Patch the resolver used by the service to the isolated temp dir.
        monkeypatch.setattr(mb, "_resolve_backup_dir",
                            lambda backup_dir=None: backup_dir or tmp_path /
                            "backups")
        await svc.backup_and_export()
        assert _manifest(backup_dir)["purposes"] == ["daily"]
        first_file = _manifest(backup_dir)["filename"]
        before_mtime = (backup_dir / first_file).stat().st_mtime_ns
        target = await mb.migration_backup(
            db, backup_dir=backup_dir,
            target_version=await _user_version(db))
        assert target is not None and target.name == first_file
        man = _manifest(backup_dir)
        assert "daily" in man["purposes"] and "pre_migration" in man["purposes"]
        assert _full_copy_names(backup_dir) == [first_file]
        assert (backup_dir / first_file).stat().st_mtime_ns == before_mtime
        assert not list(live.parent.glob("pre_migration_*.db"))
        # Age the snapshot: migration now creates a fresh verified snapshot,
        # still exactly one full copy.
        man["created_ts"] = time.time() - 7200
        (backup_dir / CURRENT_SNAPSHOT_MANIFEST).write_text(
            json.dumps(man), encoding="utf-8")
        fresh = await mb.migration_backup(
            db, backup_dir=backup_dir,
            target_version=await _user_version(db))
        assert fresh is not None
        assert _manifest(backup_dir)["created_ts"] > time.time() - 60
        assert len(_full_copy_names(backup_dir)) == 1
    finally:
        await db.close()


async def _user_version(db) -> int:
    cur = await db.db.execute("PRAGMA user_version")
    row = await cur.fetchone()
    return int(row[0])


@pytest.mark.asyncio
async def test_memory_rebuild_safety_reuses_daily_snapshot(tmp_path,
                                                           monkeypatch):
    live = _make_db(tmp_path / "live.db")
    backup_dir = tmp_path / "backups"
    created = mb.create_current_snapshot_sync(
        live, backup_dir=backup_dir, purpose="daily", compression="none")
    path = await asyncio.to_thread(
        __import__("services.memory_rebuild", fromlist=["x"]).create_safety_backup,
        str(live), str(backup_dir))
    assert Path(path) == created.path
    assert _full_copy_names(backup_dir) == [created.path.name]
    assert "memory_rebuild_safety" in _manifest(backup_dir)["purposes"]


# ── compression / restore roundtrip ─────────────────────────────────────────

def test_compression_roundtrip_restore_and_corruption_detection(tmp_path):
    source = _make_db(tmp_path / "live.db", rows=200)
    backup_dir = tmp_path / "backups"
    result = mb.create_current_snapshot_sync(
        source, backup_dir=backup_dir, purpose="daily",
        compression="auto")
    assert result.created
    if shutil.which("zstd"):
        assert result.compression == "zstd"
        assert result.format == "sqlite-zstd"
        assert result.manifest["filename"].endswith(".db.zst")
        assert result.size_bytes < result.uncompressed_bytes
    else:
        assert result.compression == "none"
        assert result.format == "sqlite"
    verified = mb.verify_current_snapshot(backup_dir=backup_dir, deep=True)
    assert verified["ok"] and verified["sha256"] == result.manifest["sha256"]
    assert verified["user_version"] == 64

    target = tmp_path / "restored.db"
    restored = mb.restore_current_snapshot(target, backup_dir=backup_dir)
    assert restored["integrity_check"] == "ok"
    assert restored["user_version"] == 64
    conn = sqlite3.connect(str(target))
    try:
        assert conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 200
    finally:
        conn.close()

    # Corrupt stored file: verification and restore must fail without
    # overwriting an existing target.
    stored = backup_dir / result.manifest["filename"]
    original = stored.read_bytes()
    stored.write_bytes(original[:-4] + b"BAD!")
    with pytest.raises(mb.SnapshotError):
        mb.verify_current_snapshot(backup_dir=backup_dir, deep=True)
    with pytest.raises(mb.SnapshotError):
        mb.restore_current_snapshot(target, backup_dir=backup_dir,
                                    force=True)
    # Target remains readable/unchanged after failed forced restore.
    conn = sqlite3.connect(str(target))
    try:
        assert conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 200
    finally:
        conn.close()
    stored.write_bytes(original)


def test_compression_unavailable_falls_back_honestly(tmp_path, monkeypatch):
    source = _make_db(tmp_path / "live.db", rows=30)
    backup_dir = tmp_path / "backups"
    monkeypatch.setattr(mb, "_zstd_binary", lambda: None)
    result = mb.create_current_snapshot_sync(
        source, backup_dir=backup_dir, purpose="daily",
        compression="auto")
    assert result.compression == "none"
    assert result.reason == "compression_unavailable"
    assert result.manifest["filename"] == "local_database_current.db"
    mb.verify_current_snapshot(backup_dir=backup_dir, deep=True)
    target = tmp_path / "restored.db"
    mb.restore_current_snapshot(target, backup_dir=backup_dir)
    conn = sqlite3.connect(str(target))
    try:
        assert conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 30
    finally:
        conn.close()


def test_ineffective_compression_is_not_kept(tmp_path, monkeypatch):
    source = _make_db(tmp_path / "live.db", rows=30)
    backup_dir = tmp_path / "backups"

    refs: dict[Path, Path] = {}

    def _fake_compress(src: Path, dst: Path) -> bool:
        ref = dst.with_suffix(".ref")
        ref.write_bytes(src.read_bytes())
        refs[dst] = ref
        dst.write_bytes(src.read_bytes() + b"X" * 1024)
        return True

    def _fake_roundtrip_hash(dst: Path):
        ref = refs.get(dst)
        if ref is None:
            raise AssertionError("unexpected verification path")
        try:
            return mb._sha256_file(ref), ref.stat().st_size
        finally:
            ref.unlink(missing_ok=True)
    monkeypatch.setattr(mb, "_compress_zstd", _fake_compress)
    monkeypatch.setattr(mb, "_decompress_zstd_hash", _fake_roundtrip_hash)
    result = mb.create_current_snapshot_sync(
        source, backup_dir=backup_dir, purpose="daily",
        compression="zstd")
    assert result.compression == "none"
    assert result.reason == "compression_not_effective"
    assert result.manifest["filename"] == "local_database_current.db"
    assert _full_copy_names(backup_dir) == ["local_database_current.db"]


def test_restore_requires_stopped_target_and_removes_stale_sidecars_on_force(
        tmp_path):
    source = _make_db(tmp_path / "live.db", rows=10)
    backup_dir = tmp_path / "backups"
    mb.create_current_snapshot_sync(
        source, backup_dir=backup_dir, purpose="daily", compression="none")
    target = tmp_path / "target.db"
    target.write_bytes(b"old-not-sqlite")
    wal = tmp_path / "target.db-wal"
    shm = tmp_path / "target.db-shm"
    journal = tmp_path / "target.db-journal"
    wal.write_bytes(b"stale-wal")
    shm.write_bytes(b"stale-shm")
    journal.write_bytes(b"stale-journal")
    with pytest.raises(mb.SnapshotError, match="exists"):
        mb.restore_current_snapshot(target, backup_dir=backup_dir)
    assert target.read_bytes() == b"old-not-sqlite"
    assert wal.exists() and shm.exists() and journal.exists()
    info = mb.restore_current_snapshot(
        target, backup_dir=backup_dir, force=True)
    assert info["integrity_check"] == "ok"
    assert not wal.exists() and not shm.exists() and not journal.exists()
    conn = sqlite3.connect(str(target))
    try:
        assert conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 10
    finally:
        conn.close()


# ── adoption / preservation / non-SQLite datasets ───────────────────────────

def test_adopt_legacy_snapshot_renames_without_new_copy_and_cleanup_spares_others(
        tmp_path):
    # Legacy daily + legacy pre-deploy + working DB/sidecars + non-SQLite sets.
    legacy_daily = _make_db(tmp_path / "local_database_20261215.db",
                            rows=12, user_version=64)
    legacy_old = _make_db(tmp_path / "pre_deploy_2.58.348_20261214.db",
                          rows=2, user_version=63)
    os.utime(legacy_old, (time.time() - 86400, time.time() - 86400))
    legacy_bytes = legacy_daily.read_bytes()
    working = _make_db(tmp_path / "local_database.db", rows=3)
    working_wal = tmp_path / "local_database.db-wal"
    working_shm = tmp_path / "local_database.db-shm"
    working_wal.write_bytes(b"live-wal")
    working_shm.write_bytes(b"live-shm")
    pg_dump = tmp_path / "predeploy-258234-pg.dump"
    pg_dump.write_bytes(b"PGDUMP-PRESERVE")
    config_dir = tmp_path / "config-snapshot-20261116"
    config_dir.mkdir()
    (config_dir / "settings.json").write_text("{}", encoding="utf-8")
    radio = tmp_path / "radio_media"
    radio.mkdir()
    (radio / "track.ogg").write_bytes(b"radio-audio")
    facts_old = tmp_path / "facts_20261214.txt"
    facts_new = tmp_path / "facts_20261215.txt"
    facts_old.write_text("old", encoding="utf-8")
    facts_new.write_text("new", encoding="utf-8")
    os.utime(facts_old, (time.time() - 86400, time.time() - 86400))
    history = tmp_path / "imported_history_2024.jsonl"
    history.write_text('{"chat_id":1}\n', encoding="utf-8")

    result = mb.adopt_legacy_snapshot(
        backup_dir=tmp_path, expected_user_version=64)
    assert result.adopted and result.reason == "legacy_snapshot_adopted"
    canonical = tmp_path / "local_database_current.db"
    assert canonical.is_file()
    assert canonical.read_bytes() == legacy_bytes  # rename, no copy/convert
    assert not legacy_daily.exists()
    man = _manifest(tmp_path)
    assert man["legacy_adopted"] is True
    assert man["status"] == "verified"
    assert man["sqlite"]["user_version"] == 64

    # Single-copy cleanup deletes the remaining legacy full copy, old facts,
    # and keeps current snapshot + current facts + all other datasets.
    plan = dr.plan_cleanup([tmp_path])
    assert {Path(i["path"]).name for i in plan} >= {
        legacy_old.name, facts_old.name}
    res = dr.apply_cleanup(plan, verify=True, dirs=[tmp_path])
    assert res["aborted_reason"] == ""
    assert not legacy_old.exists()
    assert _full_copy_names(tmp_path) == ["local_database_current.db"]
    for p in (canonical, working, working_wal, working_shm, pg_dump,
              facts_new, history):
        assert p.exists(), f"protected file deleted: {p.name}"
    assert config_dir.is_dir() and (config_dir / "settings.json").exists()
    assert (radio / "track.ogg").read_bytes() == b"radio-audio"
    assert pg_dump.read_bytes() == b"PGDUMP-PRESERVE"


def test_cli_backup_status_ensure_verify_restore(tmp_path, capsys):
    source = _make_db(tmp_path / "live.db", rows=15)
    backup_dir = tmp_path / "backups"
    rc = manage.main([
        "backup", "ensure", "--db", str(source), "--dir", str(backup_dir),
        "--purpose", "daily", "--compression", "none", "--json"])
    assert rc == 0, capsys.readouterr().out
    out = json.loads(capsys.readouterr().out)
    assert out["created"] is True and out["format"] == "sqlite"

    rc = manage.main(["backup", "status", "--dir", str(backup_dir),
                      "--verify", "--json"])
    assert rc == 0
    status = json.loads(capsys.readouterr().out)
    assert status["current_verified"] is True
    assert status["legacy_count"] == 0

    rc = manage.main(["backup", "verify", "--dir", str(backup_dir),
                      "--json"])
    assert rc == 0
    verify = json.loads(capsys.readouterr().out)
    assert verify["ok"] is True and verify["user_version"] == 64

    target = tmp_path / "restore_target.db"
    rc = manage.main(["backup", "restore", "--target", str(target),
                      "--dir", str(backup_dir), "--json"])
    assert rc == 0
    restored = json.loads(capsys.readouterr().out)
    assert restored["integrity_check"] == "ok"
    conn = sqlite3.connect(str(target))
    try:
        assert conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 15
    finally:
        conn.close()


# ── reviewer follow-up: fail-closed manifest integrity / sidecars / reuse ─────

def test_corrupted_current_same_size_fail_closed_and_no_destructive_prune(
        tmp_path):
    source = _make_db(tmp_path / "live.db", rows=30)
    backup_dir = tmp_path / "backups"
    created = mb.create_current_snapshot_sync(
        source, backup_dir=backup_dir, purpose="daily", compression="none")
    legacy = _make_db(backup_dir / "pre_deploy_2.58.349_20261214.db",
                      rows=5, user_version=63)
    old_ts = time.time() - 86400
    os.utime(legacy, (old_ts, old_ts))
    current_path = backup_dir / created.manifest["filename"]
    good_bytes = current_path.read_bytes()
    # Same size, one byte changed: exactly the bit-rot/substitution case.
    corrupted = bytes([good_bytes[0] ^ 0xFF]) + good_bytes[1:]
    assert len(corrupted) == len(good_bytes)
    current_path.write_bytes(corrupted)

    assert dr.plan_cleanup([backup_dir]) == []
    stale_plan = [{"path": str(legacy), "category": "deploy_backup",
                   "reason": "stale-plan", "bytes": legacy.stat().st_size}]
    result = dr.apply_cleanup(stale_plan, verify=True, dirs=[backup_dir])
    assert result["aborted_reason"] == "current_backup_unverified"
    assert result["deleted"] == 0
    assert legacy.exists() and current_path.exists()
    # Direct prune must also refuse to delete legacy copies while manifest
    # current is unverified.
    assert dr.prune_db_backups(backup_dir) == []
    assert legacy.exists() and current_path.exists()

    # Restoring the verified bytes makes the same cleanup succeed normally.
    current_path.write_bytes(good_bytes)
    plan = dr.plan_cleanup([backup_dir])
    assert {Path(i["path"]).name for i in plan} == {legacy.name}
    res = dr.apply_cleanup(plan, verify=True, dirs=[backup_dir])
    assert res["aborted_reason"] == ""
    assert res["deleted"] == 1
    assert current_path.exists() and not legacy.exists()


def test_incomplete_or_invalid_manifest_blocks_prune(tmp_path):
    import copy
    source = _make_db(tmp_path / "live.db", rows=10)
    base_dir = tmp_path / "base"
    mb.create_current_snapshot_sync(
        source, backup_dir=base_dir, purpose="daily", compression="none")
    base_manifest = _manifest(base_dir)
    mutations = {
        "missing_sqlite": lambda m: m.pop("sqlite"),
        "bad_status": lambda m: m.update(status="pending"),
        "bad_format": lambda m: m.update(format="tar"),
        "size_mismatch": lambda m: m.update(size_bytes=m["size_bytes"] + 1),
        "bad_sha_hex": lambda m: m.update(sha256="z" * 64),
    }
    for name, mutate in mutations.items():
        d = tmp_path / name
        d.mkdir()
        current = d / base_manifest["filename"]
        current.write_bytes((base_dir / base_manifest["filename"]).read_bytes())
        man = copy.deepcopy(base_manifest)
        mutate(man)
        (d / CURRENT_SNAPSHOT_MANIFEST).write_text(
            json.dumps(man), encoding="utf-8")
        legacy = _make_db(d / "local_database_20260101.db", rows=2)
        old_ts = time.time() - 86400
        os.utime(legacy, (old_ts, old_ts))
        assert dr.plan_cleanup([d]) == [], name
        assert dr.prune_db_backups(d) == [], name
        assert legacy.exists() and current.exists(), name
        res = dr.apply_cleanup(
            [{"path": str(legacy), "category": "db_backup",
              "reason": "stale", "bytes": legacy.stat().st_size}],
            verify=True, dirs=[d])
        assert res["aborted_reason"] == "current_backup_unverified", name
        assert res["deleted"] == 0 and legacy.exists(), name


def test_sidecars_dropped_for_removed_local_database_and_rebuild_copies(
        tmp_path):
    working = tmp_path / "local_database.db"
    working.write_bytes(b"live")
    working_wal = tmp_path / "local_database.db-wal"
    working_shm = tmp_path / "local_database.db-shm"
    working_wal.write_bytes(b"live-wal")
    working_shm.write_bytes(b"live-shm")

    old_db = tmp_path / "local_database_20260101.db"
    old_rebuild = tmp_path / "memory_rebuild_20260101_000000_000000.db"
    old_db.write_bytes(b"old-daily")
    old_rebuild.write_bytes(b"old-rebuild")
    old_ts = time.time() - 5 * 86400
    os.utime(old_db, (old_ts, old_ts))
    os.utime(old_rebuild, (old_ts, old_ts))
    for base in (old_db, old_rebuild):
        Path(str(base) + "-wal").write_bytes(b"old-wal")
        Path(str(base) + "-shm").write_bytes(b"old-shm")
        Path(str(base) + "-journal").write_bytes(b"old-journal")

    kept = tmp_path / "local_database_20261215.db"
    kept.write_bytes(b"kept")
    kept_wal = Path(str(kept) + "-wal")
    kept_shm = Path(str(kept) + "-shm")
    kept_wal.write_bytes(b"kept-wal")
    kept_shm.write_bytes(b"kept-shm")

    plan = dr.plan_cleanup([tmp_path])
    assert {Path(i["path"]).name for i in plan} == {
        old_db.name, old_rebuild.name}
    res = dr.apply_cleanup(plan, verify=True, dirs=[tmp_path])
    assert res["aborted_reason"] == ""
    assert res["deleted"] == 2
    for base in (old_db, old_rebuild):
        for suffix in ("", "-wal", "-shm", "-journal"):
            assert not Path(str(base) + suffix).exists()
    for protected in (working, working_wal, working_shm, kept, kept_wal,
                      kept_shm):
        assert protected.exists(), f"protected sidecar/file deleted: {protected.name}"


def test_direct_prune_drops_sidecars_for_db_backup_family(tmp_path):
    working_wal = tmp_path / "local_database.db-wal"
    working_shm = tmp_path / "local_database.db-shm"
    working_wal.write_bytes(b"live")
    working_shm.write_bytes(b"live")
    old = tmp_path / "memory_rebuild_20260101_000000_000000.db"
    old.write_bytes(b"old")
    Path(str(old) + "-wal").write_bytes(b"old-wal")
    Path(str(old) + "-shm").write_bytes(b"old-shm")
    old_ts = time.time() - 86400
    os.utime(old, (old_ts, old_ts))
    kept = tmp_path / "local_database_20261215.db"
    kept.write_bytes(b"kept")
    kept_wal = Path(str(kept) + "-wal")
    kept_wal.write_bytes(b"kept-wal")
    removed = dr.prune_db_backups(tmp_path)
    assert removed == [str(old)]
    assert not old.exists()
    assert not Path(str(old) + "-wal").exists()
    assert not Path(str(old) + "-shm").exists()
    assert kept.exists() and kept_wal.exists()
    assert working_wal.exists() and working_shm.exists()


def test_stale_code_only_release_refuses_new_snapshot_and_creates_none(
        tmp_path):
    source = _make_db(tmp_path / "live.db", rows=20)
    backup_dir = tmp_path / "backups"
    result = mb.create_current_snapshot_sync(
        source, backup_dir=backup_dir, purpose="daily", compression="none")
    man = _manifest(backup_dir)
    man["created_ts"] = time.time() - 8 * 86400
    (backup_dir / CURRENT_SNAPSHOT_MANIFEST).write_text(
        json.dumps(man), encoding="utf-8")
    before = result.path.read_bytes()
    with pytest.raises(mb.SnapshotError, match="no suitable verified existing"):
        mb.ensure_release_backup(
            source, release_class="code-only",
            old_code_schema_compatible=True, backup_dir=backup_dir,
            purpose="deploy")
    assert result.path.read_bytes() == before
    assert _full_copy_names(backup_dir) == [result.path.name]
    assert _manifest(backup_dir)["created_ts"] == man["created_ts"]


def test_reuse_window_env_and_cli_override(tmp_path, monkeypatch, capsys):
    source = _make_db(tmp_path / "live.db", rows=10)
    backup_dir = tmp_path / "backups"
    first = mb.create_current_snapshot_sync(
        source, backup_dir=backup_dir, purpose="daily", compression="none")
    second = mb.create_current_snapshot_sync(
        source, backup_dir=backup_dir, purpose="daily", compression="none")
    assert second.reused and not second.created
    assert second.path == first.path

    monkeypatch.setenv("ADMINBOT_BACKUP_REUSE_SECONDS", "0")
    third = mb.create_current_snapshot_sync(
        source, backup_dir=backup_dir, purpose="daily", compression="none")
    assert third.created and not third.reused
    assert _full_copy_names(backup_dir) == [third.path.name]

    # CLI --reuse-seconds override: 3600 reuses a fresh snapshot; 0 forces a
    # fresh verified replacement without creating a duplicate file.
    cli_dir = tmp_path / "cli-backups"
    monkeypatch.setenv("ADMINBOT_BACKUP_REUSE_SECONDS", "3600")
    rc = manage.main([
        "backup", "ensure", "--db", str(source), "--dir", str(cli_dir),
        "--purpose", "daily", "--compression", "none", "--json"])
    assert rc == 0, capsys.readouterr().out
    created = json.loads(capsys.readouterr().out)
    assert created["created"] is True
    rc = manage.main([
        "backup", "ensure", "--db", str(source), "--dir", str(cli_dir),
        "--purpose", "daily", "--compression", "none",
        "--reuse-seconds", "3600", "--json"])
    assert rc == 0
    reused = json.loads(capsys.readouterr().out)
    assert reused["reused"] is True and reused["created"] is False
    rc = manage.main([
        "backup", "ensure", "--db", str(source), "--dir", str(cli_dir),
        "--purpose", "daily", "--compression", "none",
        "--reuse-seconds", "0", "--json"])
    assert rc == 0
    recreated = json.loads(capsys.readouterr().out)
    assert recreated["created"] is True and recreated["reused"] is False
    assert len(_full_copy_names(cli_dir)) == 1
