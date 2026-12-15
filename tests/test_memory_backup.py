"""Epic 60 + OPS-BACKUP-SINGLE-COPY-01: MemoryBackupService — единый
проверенный current snapshot + текстовый экспорт фактов + ленивый скип."""
import asyncio
import logging
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

import services.memory_backup as mb
from services.database import DatabaseService
from services.memory_backup import MemoryBackupService


@pytest.fixture
def db():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    d = DatabaseService(":memory:")
    loop.run_until_complete(d.initialize())
    yield d
    loop.run_until_complete(d.close())
    loop.close()


def _patch_settings(monkeypatch, **kwargs):
    mod = replace(mb.settings, **kwargs)
    monkeypatch.setattr(mb, "settings", mod)
    return mod


def _backup_files(tmp_path):
    """Canonical current snapshot files (`.db` or compressed `.db.zst`)."""
    return sorted(tmp_path.glob("local_database_current.db*"))


def _export_files(tmp_path):
    return sorted(tmp_path.glob("facts_*.txt"))


class TestBackupAndExport:
    @pytest.mark.asyncio
    async def test_creates_backup_and_readable_export(self, db, tmp_path,
                                                      monkeypatch):
        _patch_settings(monkeypatch, MEMORY_BACKUP_DIR=str(tmp_path))
        await db.insert_graph_fact(-100, "озон доставляет быстрее чем wildberries",
                                   "search_fact", None)
        await db.save_archive_fact(-200, "сжатый архивный факт", 1)
        service = MemoryBackupService(db)
        await service.backup_and_export()

        backups = _backup_files(tmp_path)
        exports = _export_files(tmp_path)
        assert len(backups) == 1
        assert backups[0].name.startswith("local_database_current.db")
        assert backups[0].stat().st_size > 0
        manifest = tmp_path / "local_database_current.manifest.json"
        assert manifest.is_file()
        import json as _json
        meta = _json.loads(manifest.read_text(encoding="utf-8"))
        assert meta["status"] == "verified" and meta["filename"] == backups[0].name
        assert meta["sqlite"]["integrity_check"] == "ok"

        assert len(exports) == 1
        text = exports[0].read_text(encoding="utf-8")
        # читаемый глазами: построчно, UTF-8, без JSON/экранирований
        assert "[archive] [-200] сжатый архивный факт" in text
        graph_line = next(
            line for line in text.splitlines() if not line.startswith("[archive]"))
        assert graph_line.startswith("[-100] search_fact confirmed")
        assert "weight=0.5" in graph_line
        assert "created=" in graph_line
        assert "озон доставляет быстрее чем wildberries" in graph_line

    @pytest.mark.asyncio
    async def test_empty_memory_skips_lazily(self, db, tmp_path, monkeypatch,
                                             caplog):
        _patch_settings(monkeypatch, MEMORY_BACKUP_DIR=str(tmp_path))
        service = MemoryBackupService(db)
        with caplog.at_level(logging.INFO):
            await service.backup_and_export()
        assert _backup_files(tmp_path) == []
        assert _export_files(tmp_path) == []
        assert any("memory empty — backup/export skipped" in r.message
                   for r in caplog.records)

    @pytest.mark.asyncio
    async def test_rotation_keeps_exactly_one(self, db, tmp_path, monkeypatch):
        """F9 round 10.24 (ADR-1024-2, UPD3 №5): политика владельца —
        строго 1 бэкап БД независимо от legacy-ключа MEMORY_BACKUP_KEEP."""
        _patch_settings(monkeypatch, MEMORY_BACKUP_DIR=str(tmp_path),
                        MEMORY_BACKUP_KEEP=3)
        # 5 старых бэкапов + 5 старых экспортов
        for i in range(5):
            (tmp_path / f"local_database_20260{i}01.db").write_bytes(b"x")
            (tmp_path / f"facts_20260{i}01.txt").write_text("x", encoding="utf-8")
        await db.insert_graph_fact(-100, "факт", "search_fact", None)
        service = MemoryBackupService(db)
        await service.backup_and_export()

        backups = _backup_files(tmp_path)
        exports = _export_files(tmp_path)
        assert len(backups) == 1        # строго 1 current snapshot
        assert len(exports) == 1
        assert backups[0].name.startswith("local_database_current.db")
        assert not list(tmp_path.glob("local_database_20260*.db"))

    @pytest.mark.asyncio
    async def test_rotation_hot_key_override_ignored(self, db, tmp_path,
                                                     monkeypatch):
        """F9 (ADR-1024-2 D1): hot-config limits.memory_backup_keep больше НЕ
        расширяет окно БД — единый prune_db_backups держит ровно 1."""
        _patch_settings(monkeypatch, MEMORY_BACKUP_DIR=str(tmp_path),
                        MEMORY_BACKUP_KEEP=1)
        monkeypatch.setattr(
            "services.hot_config.get",
            lambda key, default=None: 5
            if key == "limits.memory_backup_keep" else default)
        for i in range(5):
            (tmp_path / f"local_database_20260{i}01.db").write_bytes(b"x")
            (tmp_path / f"facts_20260{i}01.txt").write_text("x", encoding="utf-8")
        await db.insert_graph_fact(-100, "факт", "search_fact", None)
        service = MemoryBackupService(db)
        await service.backup_and_export()
        assert len(_backup_files(tmp_path)) == 1
        assert len(_export_files(tmp_path)) == 1

    @pytest.mark.asyncio
    async def test_in_memory_snapshot_failure_preserves_old_copy(
            self, db, tmp_path, monkeypatch):
        """Failed new snapshot creation never removes/overwrites the previous
        verified copy; error propagates (no silent fictitious success)."""
        _patch_settings(monkeypatch, MEMORY_BACKUP_DIR=str(tmp_path))
        await db.insert_graph_fact(-100, "факт", "search_fact", None)
        service = MemoryBackupService(db)
        await service.backup_and_export()
        old_manifest = (tmp_path / "local_database_current.manifest.json").read_text(encoding="utf-8")
        old_files = [p.name for p in _backup_files(tmp_path)]

        async def _boom(*args, **kwargs):
            raise RuntimeError("vacuum failed")
        import services.memory_backup as _mb
        monkeypatch.setattr(_mb, "ensure_current_snapshot", _boom)
        with pytest.raises(RuntimeError, match="vacuum failed"):
            await service.backup_and_export()
        assert (tmp_path / "local_database_current.manifest.json").read_text(encoding="utf-8") == old_manifest
        assert [p.name for p in _backup_files(tmp_path)] == old_files

    @pytest.mark.asyncio
    async def test_subprocess_missing_sqlite_quiet_warning(self, db, tmp_path,
                                                           monkeypatch, caplog):
        _patch_settings(monkeypatch, MEMORY_BACKUP_DIR=str(tmp_path))
        await db.insert_graph_fact(-100, "факт", "search_fact", None)
        service = MemoryBackupService(db)
        with caplog.at_level(logging.WARNING):
            await service._backup_subprocess(tmp_path / "x.db")
        assert any(("sqlite3 CLI not found" in r.message or
                    "subprocess backup failed" in r.message or
                    "backup skipped" in r.message)
                   for r in caplog.records)

    def test_parse_hour_invalid_falls_back(self, caplog):
        with caplog.at_level(logging.WARNING):
            assert MemoryBackupService._parse_hour("не час") == (5, 0)
        with caplog.at_level(logging.WARNING):
            assert MemoryBackupService._parse_hour("23:45") == (23, 45)


class TestMigrationBackupLocationAndPool:
    @pytest.mark.asyncio
    async def test_live_db_migration_backup_goes_to_canonical_backup_dir(
            self, tmp_path, monkeypatch):
        """P0-PROD-DISK-20261214: backup-guard live-БД пишет pre_migration в
        канонический backups/ (как daily/deploy), а не в корень checkout."""
        live = tmp_path / "app" / "local_database.db"
        live.parent.mkdir()
        backup_dir = tmp_path / "app" / "backups"
        _patch_settings(monkeypatch, DB_PATH=str(live))
        monkeypatch.setattr(
            "services.hot_config.get",
            lambda key, default=None: str(backup_dir)
            if key == "reactions.memory_backup_dir" else default)
        d = DatabaseService(str(live))
        await d.initialize()
        try:
            target = await mb.migration_backup(d)
        finally:
            await d.close()
        assert target is not None and target.parent == backup_dir
        assert target.name.startswith("local_database_current.db")
        assert not list(live.parent.glob("pre_migration_*.db"))
        assert (backup_dir / "local_database_current.manifest.json").is_file()

    @pytest.mark.asyncio
    async def test_migration_backup_enforces_single_current_snapshot(
            self, tmp_path, monkeypatch):
        """A new migration snapshot atomically replaces legacy daily/deploy
        copies; after verification only one current full copy remains."""
        import os
        import time
        live = tmp_path / "app" / "local_database.db"
        live.parent.mkdir()
        backup_dir = live.parent / "backups"
        backup_dir.mkdir()
        _patch_settings(monkeypatch, DB_PATH=str(live))
        monkeypatch.setattr(
            "services.hot_config.get",
            lambda key, default=None: str(backup_dir)
            if key == "reactions.memory_backup_dir" else default)
        old = backup_dir / "pre_deploy_2.58.346_20261213T024223Z.db"
        mid = backup_dir / "pre_deploy_2.58.348_20261214T180545Z.db"
        daily = backup_dir / "local_database_20261214.db"
        for path, days in ((old, 3), (mid, 2), (daily, 1)):
            path.write_bytes(b"x" * 64)
            ts = time.time() - days * 86400.0
            os.utime(path, (ts, ts))
        d = DatabaseService(str(live))
        await d.initialize()
        try:
            target = await mb.migration_backup(d)
        finally:
            await d.close()
        assert target is not None and target.exists()
        assert target.name.startswith("local_database_current.db")
        assert not old.exists() and not mid.exists() and not daily.exists()
        full = [p for p in backup_dir.iterdir()
                if mb._is_full_backup_name(p.name)]
        assert len(full) == 1 and full[0] == target
        manifest = backup_dir / "local_database_current.manifest.json"
        assert manifest.is_file()
