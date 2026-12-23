"""LP-COMBINED-INTEGRATION-01 — combined schema migration and parity.

Production 2.58.351 is global ``PRAGMA user_version=64`` with additive shop
schema 56.  The combined candidate adds the approved additive watchdog
migration v65 (``mca_incidents.job_evidence_json``) and must keep shop schema
56/data intact.  Old 2.58.351 code never reads the nullable new column, so a
code-only rollback stays schema-safe.
"""
import sqlite3

import pytest

import services.database as dbmod
from services.database import (
    DatabaseService,
    _SCHEMA_VERSION_INCIDENT_JOB_EVIDENCE,
)
from services.shop_catalog import ProductKey
from services.shop_panel_store import SQLitePanelDraftStore
from services.shop_store import SHOP_SCHEMA_VERSION, SQLiteShopStore


def test_combined_schema_constants():
    assert _SCHEMA_VERSION_INCIDENT_JOB_EVIDENCE == 65
    assert SHOP_SCHEMA_VERSION == 56


@pytest.mark.asyncio
async def test_v64_shop56_database_upgrades_to_v65_preserving_shop_data(
        tmp_path):
    path = str(tmp_path / "prod-2.58.351.db")

    # Fresh combined DB, then rewind its schema state to production 2.58.351:
    # no job_evidence_json column, book max = 64, PRAGMA user_version = 64.
    service = DatabaseService(path)
    await service.initialize()
    await service.db.execute(
        "ALTER TABLE mca_incidents DROP COLUMN job_evidence_json")
    await service.db.execute(
        "DELETE FROM schema_migrations WHERE version >= 65")
    await service.db.execute("PRAGMA user_version = 64")
    now = 1700000000
    await service.db.execute(
        "INSERT INTO mca_incidents (incident_id, fingerprint, process_id, "
        "pipeline_type, stage, severity, title, first_ts, last_ts, "
        "repeat_count, jobs_json, chats_json, fallback_used, created_at, "
        "updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("inc_prod", "fp", "watchdog.jobs", "qnd.test", "takeover",
         "ERROR", "prod incident", now, now, 1, "[]", "[]", 0, now, now))
    await service.db.commit()
    await service.close()

    # Production 2.58.351 already owns additive shop schema 56 + data.
    shop = SQLiteShopStore(path)
    panel = SQLitePanelDraftStore(path)
    try:
        from datetime import datetime, timezone
        from services.shop_orders import FinancialState, Order, OrderStatus
        moment = datetime.fromtimestamp(now, tz=timezone.utc)
        order = shop.create(Order(
            order_id="ord-prod-shop56",
            product_key=ProductKey.PERSONALITY,
            buyer_user_id=11, chat_id=-1001, origin_chat_id=-1001,
            status=OrderStatus.DRAFT, quote=None, draft_revision=0,
            created_at=moment, updated_at=moment, version=0,
            financial_state=FinancialState.NONE,
        ))
        assert order.order_id == "ord-prod-shop56"
        draft = panel.create(
            chat_id=-1001, user_id=11,
            product_key=ProductKey.PERSONALITY,
            duration_seconds=3600, stage="preview",
            panel_message_id=501)
        assert draft.token
        assert shop.get("ord-prod-shop56") is not None
        assert panel.by_token_any(draft.token) is not None
        conn = sqlite3.connect(path)
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 64
        assert conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' "
            "AND name='shop_runtime_cursors'").fetchone() is not None
        assert conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='index' "
            "AND name='idx_shop_orders_status_order'").fetchone() is not None
        conn.close()
    finally:
        shop.close()
        panel.close()

    # Combined initialize runs only the additive v65 step.
    upgraded = DatabaseService(path)
    await upgraded.initialize()
    try:
        cur = await upgraded.db.execute("PRAGMA user_version")
        assert (await cur.fetchone())[0] == 68
        cur = await upgraded.db.execute(
            "SELECT version, name FROM schema_migrations WHERE version >= 65 "
            "ORDER BY version")
        rows = [tuple(r) for r in await cur.fetchall()]
        assert rows == [
            (65, "incident_job_evidence_v65"),
            (66, "shop_window_deliveries_v66"),
            (67, "ibm_bit_pool_v67"),
            (68, "random_funnel_v68")]
        cur = await upgraded.db.execute(
            "PRAGMA table_info(mca_incidents)")
        cols = {str(r["name"]): dict(r) for r in await cur.fetchall()}
        assert "job_evidence_json" in cols
        assert cols["job_evidence_json"]["notnull"] == 0
        assert cols["job_evidence_json"]["dflt_value"] is None
        cur = await upgraded.db.execute(
            "SELECT title, job_evidence_json FROM mca_incidents "
            "WHERE incident_id='inc_prod'")
        row = await cur.fetchone()
        assert row["title"] == "prod incident"
        assert row["job_evidence_json"] is None
    finally:
        await upgraded.close()

    # Shop schema 56 rows survive the global migration; code remains 56.
    shop2 = SQLiteShopStore(path)
    panel2 = SQLitePanelDraftStore(path)
    try:
        assert shop2.get("ord-prod-shop56") is not None
        assert panel2.by_token_any(draft.token) is not None
        assert SHOP_SCHEMA_VERSION == 56
    finally:
        shop2.close()
        panel2.close()

    # Second initialize is idempotent (no duplicate book row / no rewrite).
    again = DatabaseService(path)
    await again.initialize()
    try:
        cur = await again.db.execute("PRAGMA user_version")
        assert (await cur.fetchone())[0] == 68
        cur = await again.db.execute(
            "SELECT COUNT(*) AS c FROM schema_migrations WHERE version = 65")
        assert (await cur.fetchone())["c"] == 1
        cur = await again.db.execute(
            "SELECT COUNT(*) AS c FROM schema_migrations WHERE version = 66")
        assert (await cur.fetchone())["c"] == 1
        cur = await again.db.execute(
            "SELECT COUNT(*) AS c FROM schema_migrations WHERE version = 67")
        assert (await cur.fetchone())["c"] == 1
        cur = await again.db.execute(
            "SELECT COUNT(*) AS c FROM schema_migrations WHERE version = 68")
        assert (await cur.fetchone())["c"] == 1
    finally:
        await again.close()
