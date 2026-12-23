#!/usr/bin/env python3
"""Release 2.58.385 migration probe: v66 -> v67 additive, idempotent, data preserved.
Uses real DatabaseService/RandomSourceService/mca_random_source on temp SQLite; no network."""
from __future__ import annotations
import asyncio, json, shutil, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from services.database import DatabaseService
from services import mca_random_source as mrs

async def rows(db, table):
    cur = await db.db.execute(f"SELECT * FROM {table}")
    return [dict(r) for r in await cur.fetchall()]

async def main():
    tmp = tempfile.mkdtemp(prefix="mig-v66-v67-", dir="/tmp/opencode")
    path = str(Path(tmp) / "probe.db")
    payload = {"ok": False}
    dbs = []
    try:
        db = DatabaseService(path); dbs.append(db)
        await db.initialize()
        v_initial = int((await (await db.db.execute("PRAGMA user_version")).fetchone())[0])
        svc = mrs.RandomSourceService(db, auto_refill=False)
        batch = mrs.AnuBatch(values=[1, 2, 3, 4], data_type="uint16", length=4,
                             provider=mrs.PROVIDER_ID_ANU)
        batch_id = await svc._store.insert_batch(batch)
        reserved = await svc._store.reserve_draw(
            n=2, meta={"chat_id": 777, "purpose": "release_probe",
                       "policy_version": "mca10a-v1", "config_version": "probe"})
        legacy_batches_before = await rows(db, "mca_random_batches")
        legacy_draws_before = await rows(db, "mca_random_draws")
        await db.db.execute("DROP TABLE IF EXISTS mca_ibm_bit_claims")
        await db.db.execute("DROP TABLE IF EXISTS mca_ibm_bit_pool")
        await db.db.execute("DELETE FROM schema_migrations WHERE version=67")
        await db.db.execute("PRAGMA user_version = 66")
        await db.db.commit()
        await db.close()

        db2 = DatabaseService(path); dbs.append(db2)
        await db2.initialize()
        v_after = int((await (await db2.db.execute("PRAGMA user_version")).fetchone())[0])
        tables = {r[0] for r in await (await db2.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")).fetchall()}
        migs = [tuple(r) for r in await (await db2.db.execute(
            "SELECT version, name FROM schema_migrations WHERE version=67")).fetchall()]
        batches_after = await rows(db2, "mca_random_batches")
        draws_after = await rows(db2, "mca_random_draws")
        svc2 = mrs.RandomSourceService(db2, auto_refill=False)
        reserve = await svc2._store.provider_reserve()
        last_batch = await svc2._store.last_batch_info()
        await db2.close()

        db3 = DatabaseService(path); dbs.append(db3)
        await db3.initialize()
        migs2 = [tuple(r) for r in await (await db3.db.execute(
            "SELECT version, name FROM schema_migrations WHERE version=67")).fetchall()]
        v_second = int((await (await db3.db.execute("PRAGMA user_version")).fetchone())[0])
        tables2 = {r[0] for r in await (await db3.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")).fetchall()}
        await db3.close()

        payload = {
            "ok": (v_initial == 67 and v_after == 67 and v_second == 67
                   and "mca_ibm_bit_pool" in tables and "mca_ibm_bit_claims" in tables
                   and migs == [(67, "ibm_bit_pool_v67")] and migs2 == migs
                   and legacy_batches_before == batches_after
                   and legacy_draws_before == draws_after
                   and "mca_ibm_bit_pool" in tables2 and "mca_ibm_bit_claims" in tables2
                   and reserve is not None and reserved is not None),
            "user_version_initial": v_initial,
            "user_version_after_upgrade": v_after,
            "user_version_second_init": v_second,
            "tables_created": sorted(t for t in tables if t in ("mca_ibm_bit_pool", "mca_ibm_bit_claims")),
            "migration_rows": migs,
            "migration_rows_second_init": migs2,
            "legacy_batches_preserved": legacy_batches_before == batches_after,
            "legacy_draws_preserved": legacy_draws_before == draws_after,
            "legacy_batch_rows": len(batches_after),
            "legacy_draw_rows": len(draws_after),
            "legacy_batch_reserved_upto": batches_after[0]["reserved_upto"] if batches_after else None,
            "old_reader_provider_reserve": reserve,
            "old_reader_last_batch_info_ok": last_batch is not None,
            "batch_id": batch_id,
            "network_used": False,
            "real_credentials_used": False,
        }
    finally:
        for d in dbs:
            try:
                await d.close()
            except Exception:
                pass
        shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    return 0 if payload["ok"] else 1

if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
