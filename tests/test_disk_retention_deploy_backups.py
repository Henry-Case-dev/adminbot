"""Single-copy backup retention + legacy deploy/migration/rebuild families.

Owner directive 2026-12-15 §8: on production VPS there is at most ONE
permanent current verified full SQLite backup; daily, pre-deploy,
pre-migration, rollback and memory-rebuild safety copies share that single
pool. Legacy filenames (`pre_deploy_*`, `predeploy-*`, `pre_t*`,
`pre_migration_*`, `memory_rebuild_*`, dated `local_database_*`) are all
recognised and removed once a protected current snapshot exists (or all but
the newest if no manifest exists yet).

Covered:
  (a) legacy deploy families classify as `deploy_backup` and are rotated by
      the unified single-copy pool (manifest current protected; otherwise
      one newest kept);
  (b) daily/migration/rebuild/history/facts/working DB/WAL/SHM protections;
  (c) sidecars of removed copies are dropped only with that copy;
  (d) plan_cleanup/CLI dry-run/apply/fail-closed verify and partial plans;
  (e) production-shaped 17-copy fixture collapses to one copy;
  (f) daily job `_rotate` enforces the same unified lifecycle.
"""
import os
import time
from pathlib import Path

import pytest

import manage
import services.disk_retention as dr
from config.settings import Settings
from services.memory_backup import MemoryBackupService


def _mk(path: Path, days_ago: float) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x")
    ts = time.time() - days_ago * 86400.0
    os.utime(path, (ts, ts))
    return path


def _sidecars(path: Path) -> list[Path]:
    return [Path(str(path) + suffix) for suffix in ("-wal", "-shm")]


def _mk_with_sidecars(path: Path, days_ago: float) -> list[Path]:
    base = _mk(path, days_ago)
    out = [base]
    for sidecar in _sidecars(path):
        out.append(_mk(sidecar, days_ago))
    return out


def _deploy_family(tmp_path: Path) -> list[Path]:
    return [
        _mk(tmp_path / "pre_deploy_258199_20261001_120000.db", days_ago=4),
        _mk(tmp_path / "predeploy-258196-20261002_120000.db", days_ago=3),
        _mk(tmp_path / "pre_deploy_258204_20261003_120000.db", days_ago=2),
        _mk(tmp_path / "pre_t258205_20261004_120000.db", days_ago=1),
    ]


def _fresh_daily(tmp_path: Path) -> Path:
    return _mk(tmp_path / "local_database_20261004.db", days_ago=0.5)


def _write_current_manifest(directory: Path, filename: str,
                            payload: bytes = b"x") -> Path:
    import hashlib
    import json
    target = directory / filename
    target.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    compressed = filename.endswith(".db.zst")
    manifest = {
        "schema": 1,
        "dataset": "sqlite_adminbot",
        "kind": "full_snapshot",
        "status": "verified",
        "filename": filename,
        "format": "sqlite-zstd" if compressed else "sqlite",
        "compression": "zstd" if compressed else "none",
        "compression_level": "3" if compressed else None,
        "size_bytes": len(payload),
        "uncompressed_bytes": len(payload) if not compressed else max(len(payload), 1),
        "sha256": digest,
        "uncompressed_sha256": digest if not compressed else "0" * 64,
        "sqlite": {
            "integrity_check": "ok",
            "user_version": 64,
            "page_count": 1,
            "schema_objects": 1,
        },
        "source": {
            "method": "test_fixture",
            "db_bytes": len(payload),
            "wal_bytes": 0,
            "user_version": 64,
        },
        "created_at": "2026-12-15T00:00:00Z",
        "created_ts": time.time(),
        "verified_at": "2026-12-15T00:00:00Z",
        "verification": {
            "integrity_check": "ok",
            "roundtrip": "sha256_matched" if compressed else "sha256_recorded",
            "reason": "test_fixture",
        },
        "purposes": ["daily"],
        "legacy_adopted": False,
    }
    (directory / "local_database_current.manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8")
    return target


# ── (a) паттерны, классификация, единый пул ──────────────────────────────────

@pytest.mark.parametrize("name", [
    "pre_deploy_258205_20261115T094514Z.db",
    "predeploy-258175.db",
    "predeploy-258198-final-20261112T212408Z.db",
    "pre_t5216_20261006_232333.db",
    "pre_migration_20261214_181920.db",
])
def test_classify_recognises_legacy_full_copy_names(name, tmp_path):
    path = _mk(tmp_path / name, days_ago=1)
    assert dr.is_full_db_backup_name(name)
    assert dr.classify(path) in ("deploy_backup", "db_backup")


def test_current_compressed_snapshot_is_classified_and_protected(tmp_path):
    current = _write_current_manifest(
        tmp_path, "local_database_current.db.zst", b"zst")
    assert dr.classify(current) == "db_backup"
    assert str(current) in dr._protected_current_paths([tmp_path])


def test_prune_full_pool_keeps_one_newest_across_all_families(tmp_path):
    a, b, c, d = _deploy_family(tmp_path)
    removed = dr.prune_deploy_backups(tmp_path)
    assert set(removed) == {str(a), str(b), str(c)}
    assert d.exists()
    assert len([p for p in tmp_path.iterdir()
                if dr.is_full_db_backup_name(p.name)]) == 1


def test_manifest_current_survives_even_if_older_than_legacy(tmp_path):
    current = _write_current_manifest(tmp_path, "local_database_current.db")
    old_time = time.time() - 10 * 86400
    os.utime(current, (old_time, old_time))
    newer_legacy = _mk(tmp_path / "pre_deploy_2.58.348_20261214.db",
                       days_ago=0.1)
    removed = dr.prune_deploy_backups(tmp_path)
    assert removed == [str(newer_legacy)]
    assert current.exists() and not newer_legacy.exists()


def test_prune_rotates_all_legacy_schemes_to_one(tmp_path):
    daily = _mk(tmp_path / "local_database_20261116.db", days_ago=1)
    old_t = _mk(tmp_path / "pre_t5216_20261006_232333.db", days_ago=4)
    old_deploy = _mk(tmp_path / "pre_deploy_258199_20261113T083507Z.db",
                     days_ago=3)
    old_predeploy = _mk(tmp_path / "predeploy-258187-20261111T082439Z.db",
                        days_ago=2)
    new_deploy = _mk(tmp_path / "pre_deploy_258205_20261115T094514Z.db",
                     days_ago=1)
    new_predeploy = _mk(tmp_path / "predeploy-258198-final-20261112T212408Z.db",
                        days_ago=0)
    removed = dr.prune_deploy_backups(tmp_path)

    # без manifest защищён ровно один новейший файл (new_predeploy)
    assert set(removed) == {str(daily), str(old_t), str(old_deploy),
                            str(old_predeploy), str(new_deploy)}
    assert new_predeploy.exists()
    assert sum(1 for p in tmp_path.iterdir()
               if dr.is_full_db_backup_name(p.name)) == 1


def test_classify_marks_legacy_deploy_copies_and_audit_counts_them(tmp_path):
    a, b, c, d = _deploy_family(tmp_path)
    for path in (a, b, c, d):
        assert dr.classify(path) == "deploy_backup"
    report = dr.audit([tmp_path])
    assert report["categories"]["deploy_backup"]["count"] == 4


def test_prune_deploy_backups_legacy_pre_t_still_works(tmp_path):
    a = _mk(tmp_path / "pre_t5216_20261006_232333.db", days_ago=4)
    b = _mk(tmp_path / "pre_t5273_20261007_045424.db", days_ago=3)
    c = _mk(tmp_path / "pre_t5274_20261007_055326.db", days_ago=2)
    d = _mk(tmp_path / "pre_t5999_20261008_000000.db", days_ago=1)
    removed = dr.prune_deploy_backups(tmp_path)
    assert set(removed) == {str(a), str(b), str(c)}
    assert d.exists()


# ── (b) не-full-DB файлы неприкосновенны ────────────────────────────────────

def test_prune_spares_non_full_copy_files(tmp_path):
    oldest = _mk(tmp_path / "pre_deploy_1000_20260101_000000.db", days_ago=30)
    _mk(tmp_path / "pre_deploy_2000_20260201_000000.db", days_ago=20)
    _mk(tmp_path / "predeploy-3000-20260301-000000.db", days_ago=10)
    daily = _mk(tmp_path / "local_database_20260101.db", days_ago=1)
    rebuild = _mk(tmp_path / "memory_rebuild_20260201_000000_000000.db",
                  days_ago=1)
    history = _mk(tmp_path / "imported_history_2026.jsonl", days_ago=1)
    facts = _mk(tmp_path / "facts_20260101.txt", days_ago=1)
    pg_dump = _mk(tmp_path / "predeploy-pg.dump", days_ago=1)
    config = _mk(tmp_path / "config-tables.json.gz", days_ago=1)
    radio = _mk(tmp_path / "radio_playlist.m3u", days_ago=1)
    removed = dr.prune_db_backups(tmp_path)
    # newest full copy kept; older full copies removed; non-SQLite untouched
    removed_names = {Path(r).name for r in removed}
    assert oldest.name in removed_names  # older than newest daily/rebuild
    assert len([p for p in tmp_path.iterdir()
                if dr.is_full_db_backup_name(p.name)]) == 1
    for p in (history, facts, pg_dump, config, radio):
        assert p.exists(), f"защищённый набор данных удалён: {p.name}"


def test_pre_migration_legacy_copy_joins_unified_pool(tmp_path):
    daily = _mk(tmp_path / "local_database_20261116.db", days_ago=1)
    old_deploy = _mk(tmp_path / "pre_deploy_2.58.346_20261213T024223Z.db",
                     days_ago=3)
    prev_deploy = _mk(tmp_path / "pre_deploy_2.58.348_20261214T180545Z.db",
                      days_ago=2)
    premig = _mk(tmp_path / "pre_migration_20261214_181920.db", days_ago=1)
    assert dr.classify(premig) == "deploy_backup"

    plan = dr.plan_cleanup([tmp_path])
    planned = {i["path"] for i in plan}
    # One newest full copy is protected; all older copies are candidates.
    assert str(old_deploy) in planned and str(prev_deploy) in planned
    assert len(planned) >= 2
    dr.prune_db_backups(tmp_path)
    assert sum(1 for p in tmp_path.iterdir()
               if dr.is_full_db_backup_name(p.name)) == 1
    assert dr.plan_cleanup([tmp_path]) == []


def test_pre_migration_sidecars_dropped_with_its_copy(tmp_path):
    old = _mk_with_sidecars(
        tmp_path / "pre_migration_20261006_121956.db", days_ago=3)
    _mk(tmp_path / "pre_deploy_a_20261007_000000.db", days_ago=2)
    new = _mk(tmp_path / "pre_deploy_b_20261008_000000.db", days_ago=1)
    removed = dr.prune_deploy_backups(tmp_path)
    assert set(removed) == {str(old[0]),
                            str(tmp_path / "pre_deploy_a_20261007_000000.db")}
    for path in old:
        assert not path.exists()
    assert new.exists()


# ── (c) keep ≥ 1, идемпотентность, kill-switch ──────────────────────────────

@pytest.mark.parametrize("keep", [1, 0, -5, 2, 5])
def test_keep_is_hard_clamped_to_single_copy(keep, tmp_path):
    old = _mk(tmp_path / "pre_deploy_a_20261110T000000Z.db", days_ago=3)
    mid = _mk(tmp_path / "pre_deploy_b_20261111T000000Z.db", days_ago=2)
    new = _mk(tmp_path / "pre_deploy_c_20261112T000000Z.db", days_ago=1)
    removed = dr.prune_deploy_backups(tmp_path, keep=keep)
    assert set(removed) == {str(old), str(mid)}
    assert new.exists(), "single-copy policy: ровно один актуальный backup"


def test_prune_is_idempotent(tmp_path):
    _mk(tmp_path / "pre_deploy_a_20261110T000000Z.db", days_ago=3)
    _mk(tmp_path / "pre_deploy_b_20261111T000000Z.db", days_ago=2)
    k1 = _mk(tmp_path / "pre_deploy_c_20261112T000000Z.db", days_ago=1)
    k2 = _mk(tmp_path / "predeploy-258198-final-20261112T212408Z.db", days_ago=0)
    assert len(dr.prune_deploy_backups(tmp_path)) == 3
    assert dr.prune_deploy_backups(tmp_path) == []
    assert sorted(p.name for p in tmp_path.glob("*.db")) == [k2.name]
    assert not k1.exists()


def test_kill_switch_spares_full_copies(tmp_path, monkeypatch):
    monkeypatch.setattr(Settings, "DISK_RETENTION_ENABLED", False)
    a = _mk(tmp_path / "pre_deploy_a_20261110T000000Z.db", days_ago=3)
    _mk(tmp_path / "pre_deploy_b_20261111T000000Z.db", days_ago=2)
    _mk(tmp_path / "pre_deploy_c_20261112T000000Z.db", days_ago=1)
    assert dr.prune_deploy_backups(tmp_path) == []
    assert a.exists()


# ── (d) sidecar-файлы удалённых копий ───────────────────────────────────────

def test_prune_removes_wal_shm_of_deleted_backup_only(tmp_path):
    stale = _mk_with_sidecars(
        tmp_path / "pre_deploy_258199_20261113T083507Z.db", days_ago=3)
    _mk(tmp_path / "pre_deploy_258204_20261115T025835Z.db", days_ago=2)
    kept = _mk_with_sidecars(
        tmp_path / "pre_deploy_258205_20261115T094514Z.db", days_ago=1)
    dr.prune_deploy_backups(tmp_path)
    for path in stale:
        assert not path.exists(), f"сирота {path.name}"
    for path in kept:
        assert path.exists(), f"потерян {path.name}"


def test_cli_apply_drops_sidecars_of_removed_copy_only(tmp_path, capsys):
    live = _mk(tmp_path / "local_database.db", days_ago=0)
    live_wal = _mk(tmp_path / "local_database.db-wal", days_ago=0)
    live_shm = _mk(tmp_path / "local_database.db-shm", days_ago=0)
    daily = _mk(tmp_path / "local_database_20261116.db", days_ago=0.1)
    stale = _mk_with_sidecars(
        tmp_path / "pre_deploy_258199_20261113T083507Z.db", days_ago=3)
    keep1 = _mk_with_sidecars(
        tmp_path / "pre_deploy_258204_20261115T025835Z.db", days_ago=2)
    keep2 = _mk_with_sidecars(
        tmp_path / "pre_deploy_258205_20261115T094514Z.db", days_ago=1)

    rc = manage.main(["disk", "cleanup", "--apply", "--dir", str(tmp_path)])
    assert rc == 0, capsys.readouterr().out

    for path in stale + keep1 + keep2:
        assert not path.exists(), f"лишняя копия не удалена: {path.name}"
    for path in (live, live_wal, live_shm, daily):
        assert path.exists(), f"удалён защищённый {path.name}"


# ── (e) план, verify и CLI ──────────────────────────────────────────────────

def test_plan_cleanup_marks_all_but_protected_current(tmp_path):
    current = _write_current_manifest(tmp_path, "local_database_current.db")
    old = _mk(tmp_path / "pre_deploy_258199_20261113T083507Z.db", days_ago=3)
    keep1 = _mk(tmp_path / "pre_deploy_258204_20261115T025835Z.db", days_ago=2)
    _mk(tmp_path / "pre_deploy_258205_20261115T094514Z.db", days_ago=1)
    live = _mk(tmp_path / "local_database.db", days_ago=0)
    live_wal = _mk(tmp_path / "local_database.db-wal", days_ago=0)

    plan = dr.plan_cleanup([tmp_path])
    by_path = {item["path"]: item for item in plan}
    for stale in (old, keep1,
                  tmp_path / "pre_deploy_258205_20261115T094514Z.db"):
        assert by_path[str(stale)]["reason"] == "single_current_backup_policy"
    assert str(current) not in by_path
    assert str(live) not in by_path and str(live_wal) not in by_path
    result = dr.apply_cleanup(plan, verify=True, dirs=[tmp_path])
    assert result["aborted_reason"] == ""
    assert current.exists()
    assert len([p for p in tmp_path.iterdir()
                if dr.is_full_db_backup_name(p.name)]) == 1


def test_deploy_only_plan_keeps_single_newest_and_is_safe(tmp_path):
    a, b, c, d = _deploy_family(tmp_path)
    plan = dr.plan_cleanup([tmp_path])
    assert {i["category"] for i in plan} == {"deploy_backup"}
    result = dr.apply_cleanup(plan, verify=True, dirs=[tmp_path])
    assert result["aborted_reason"] == ""
    assert result["deleted"] == 3
    assert d.exists()
    assert not any(p.exists() for p in (a, b, c))


def test_empty_plan_response_contains_deploy_pruned():
    result = dr.apply_cleanup([])
    assert result["deploy_pruned"] == 0
    assert result["deleted"] == 0 and result["aborted_reason"] == ""


def test_apply_aborts_before_rotation_without_any_valid_backup(tmp_path):
    """Fail-closed: if the only fresh full copy is zero-size, nothing is
    deleted (including legacy copies)."""
    live = _mk(tmp_path / "local_database.db", days_ago=0)
    bad = _mk(tmp_path / "pre_deploy_c_20261112T000000Z.db", days_ago=0)
    bad.write_bytes(b"")
    old = _mk(tmp_path / "pre_deploy_a_20261110T000000Z.db", days_ago=3)
    plan = dr.plan_cleanup([tmp_path])
    result = dr.apply_cleanup(plan, verify=True, dirs=[tmp_path])
    assert result["aborted_reason"] == "no_valid_backup"
    assert result["deleted"] == 0
    assert old.exists() and live.exists()


def test_second_apply_is_idempotent(tmp_path):
    a, b, c, d = _deploy_family(tmp_path)
    _fresh_daily(tmp_path)
    plan = dr.plan_cleanup([tmp_path])
    first = dr.apply_cleanup(plan, verify=True, dirs=[tmp_path])
    second = dr.apply_cleanup(plan, verify=True, dirs=[tmp_path])
    assert first["deleted"] == 4
    assert second["deleted"] == 0
    assert second["skipped"] == 4
    assert len([p for p in tmp_path.iterdir()
                if dr.is_full_db_backup_name(p.name)]) == 1
    assert dr.plan_cleanup([tmp_path]) == []


def test_apply_cleanup_enforces_single_pool_on_partial_plan(tmp_path):
    daily = _mk(tmp_path / "local_database_20261116.db", days_ago=1)
    stale = _mk(tmp_path / "pre_deploy_a_20261110T000000Z.db", days_ago=3)
    mid = _mk(tmp_path / "pre_deploy_b_20261111T000000Z.db", days_ago=2)
    new = _mk(tmp_path / "pre_deploy_c_20261112T000000Z.db", days_ago=1)
    plan = [{"path": str(tmp_path / "gone.db"), "category": "deploy_backup",
             "reason": "stale-plan", "bytes": 1}]

    result = dr.apply_cleanup(plan, verify=True, dirs=[tmp_path])
    assert result["aborted_reason"] == ""
    assert result["deploy_pruned"] == 3
    assert not stale.exists() and not mid.exists()
    assert len([p for p in tmp_path.iterdir()
                if dr.is_full_db_backup_name(p.name)]) == 1
    assert daily.exists() or new.exists()


def test_cli_plan_and_apply_enforce_single_pool(tmp_path, capsys):
    a, b, c, d = _deploy_family(tmp_path)
    _fresh_daily(tmp_path)

    rc = manage.main(["disk", "cleanup", "--dir", str(tmp_path)])
    out = capsys.readouterr().out
    assert rc == 0 and "DRY-RUN candidates=4" in out
    assert "single_current_backup_policy" in out
    assert a.exists() and b.exists()      # dry-run ничего не удалил

    rc2 = manage.main(["disk", "cleanup", "--apply", "--dir", str(tmp_path)])
    out2 = capsys.readouterr().out
    assert rc2 == 0 and "APPLY deleted=4" in out2
    assert not a.exists() and not b.exists()
    assert len([p for p in tmp_path.iterdir()
                if dr.is_full_db_backup_name(p.name)]) == 1


def test_cli_audit_reports_legacy_deploy_backup_category(tmp_path, capsys):
    _mk(tmp_path / "local_database_20261116.db", days_ago=1)
    _mk(tmp_path / "pre_deploy_258205_20261115T094514Z.db", days_ago=1)
    _mk(tmp_path / "predeploy-258175.db", days_ago=1)
    rc = manage.main(["disk", "audit", "--dir", str(tmp_path)])
    out = capsys.readouterr().out
    assert rc == 0
    assert "deploy_backup: count=2" in out


def test_cli_cleanup_apply_rotates_full_pool_and_spares_live_db(
        tmp_path, capsys):
    live = _mk(tmp_path / "local_database.db", days_ago=0)
    live_wal = _mk(tmp_path / "local_database.db-wal", days_ago=0)
    live_shm = _mk(tmp_path / "local_database.db-shm", days_ago=0)
    daily = _mk(tmp_path / "local_database_20261116.db", days_ago=0)
    old = _mk_with_sidecars(
        tmp_path / "pre_deploy_258199_20261113T083507Z.db", days_ago=3)
    keep1 = _mk_with_sidecars(
        tmp_path / "pre_deploy_258204_20261115T025835Z.db", days_ago=2)
    keep2 = _mk_with_sidecars(
        tmp_path / "pre_deploy_258205_20261115T094514Z.db", days_ago=1)

    rc = manage.main(["disk", "cleanup", "--apply", "--dir", str(tmp_path)])
    out = capsys.readouterr().out
    assert rc == 0, out
    for path in (live, live_wal, live_shm):
        assert path.exists(), f"cleanup удалил защищённый {path.name}"
    for path in old + keep1 + keep2:
        assert not path.exists()
    assert daily.exists()
    assert len([p for p in tmp_path.iterdir()
                if dr.is_full_db_backup_name(p.name)]) == 1

    rc2 = manage.main(["disk", "cleanup", "--apply", "--dir", str(tmp_path)])
    assert rc2 == 0
    assert "deleted=0" in capsys.readouterr().out


def test_live_database_wal_shm_never_touched(tmp_path):
    live = _mk(tmp_path / "local_database.db", days_ago=30)
    wal = _mk(tmp_path / "local_database.db-wal", days_ago=30)
    shm = _mk(tmp_path / "local_database.db-shm", days_ago=30)
    _fresh_daily(tmp_path)
    a, b, c, d = _deploy_family(tmp_path)

    plan = dr.plan_cleanup([tmp_path])
    planned = {i["path"] for i in plan}
    for path in (live, wal, shm):
        assert str(path) not in planned
        assert dr.classify(path) == "other"

    result = dr.apply_cleanup(plan, verify=True, dirs=[tmp_path])
    assert result["aborted_reason"] == ""
    for path in (live, wal, shm):
        assert path.exists()
    assert len([p for p in tmp_path.iterdir()
                if dr.is_full_db_backup_name(p.name)]) == 1


# ── (f) регрессия прод-инцидента 16.11.2026 ─────────────────────────────────

PROD_BACKUPS_2026_11_16 = [
    ("pre_deploy_258205_20261115T094514Z.db", 2),
    ("pre_deploy_258204_20261115T025835Z.db", 3),
    ("pre_deploy_258203_20261114T185501Z.db", 4),
    ("pre_deploy_258202_20261114T151257Z.db", 5),
    ("pre_deploy_258201_20261114T133538Z.db", 6),
    ("pre_deploy_258200_20261114T051849Z.db", 7),
    ("pre_deploy_258199_20261113T083507Z.db", 8),
    ("predeploy-258198-final-20261112T212408Z.db", 9),
    ("predeploy-258197-20261112T094016Z.db", 10),
    ("predeploy-258196-20261112T085424Z.db", 11),
    ("predeploy-258190-20261111T145101Z.db", 12),
    ("predeploy-258187-20261111T082439Z.db", 13),
    ("predeploy-258183.db", 14),
    ("predeploy-258178.db", 15),
    ("predeploy-258177.db", 16),
    ("predeploy-258176.db", 17),
    ("predeploy-258175.db", 18),
]


def test_prod_shaped_fixture_rotates_17_copies_to_one(tmp_path, capsys):
    live = _mk(tmp_path / "local_database.db", days_ago=0)
    live_wal = _mk(tmp_path / "local_database.db-wal", days_ago=0)
    live_shm = _mk(tmp_path / "local_database.db-shm", days_ago=0)
    daily = _mk(tmp_path / "local_database_20261116.db", days_ago=0)
    facts = _mk(tmp_path / "facts_20261116.txt", days_ago=0)
    for name, hours_ago in PROD_BACKUPS_2026_11_16:
        _mk(tmp_path / name, days_ago=hours_ago / 24.0)

    assert dr.audit([tmp_path])["categories"]["deploy_backup"]["count"] == 17

    rc = manage.main(["disk", "cleanup", "--apply", "--dir", str(tmp_path)])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "deleted=17" in out

    remaining = [p.name for p in tmp_path.glob("*.db")
                 if dr.is_full_db_backup_name(p.name)]
    assert remaining == [daily.name]
    for protected in (live, live_wal, live_shm, daily, facts):
        assert protected.exists(), f"удалён защищённый {protected.name}"

    rc_audit = manage.main(["disk", "audit", "--dir", str(tmp_path)])
    assert rc_audit == 0
    assert "deploy_backup:" not in capsys.readouterr().out


# ── (g) ежедневный джоб исполняет lifecycle ─────────────────────────────────

def test_daily_rotate_prunes_full_pool_to_one(tmp_path):
    a, b, c, d = _deploy_family(tmp_path)
    daily = _fresh_daily(tmp_path)
    facts = _mk(tmp_path / "facts_20261004.txt", days_ago=0.5)

    service = MemoryBackupService.__new__(MemoryBackupService)
    service._rotate(tmp_path)

    assert len([p for p in tmp_path.iterdir()
                if dr.is_full_db_backup_name(p.name)]) == 1
    assert daily.exists() or d.exists()
    assert facts.exists()
