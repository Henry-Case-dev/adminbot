"""Release 2.58.297 assembly contracts.

Covers the seams that only exist after combining the approved shop candidates:

* the additive migration chain v54 -> v55 -> v56 -> v57 applies exactly once,
  in order, on a fresh DB, on a production-like v54 copy and on a v52 copy;
* v54/v55/v56 objects and pre-existing data survive the later steps;
* the commercial ``quote.terms["payload"]`` passthrough feeds the avatar and
  personality/task executors on the real (not test-double) catalog.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

import pytest

from services import image_credits, shop_avatar, shop_votes
from services.database import DatabaseService
from services.shop_avatar_effect import _target_map
from services.shop_catalog import (
    AuthorizationSource,
    MappingSettings,
    OfferContext,
    ProductKey,
    ShopCatalog,
    ViewerContext,
)

NOW = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)
CHAT = -1005778012842
BUYER = 9001


def _ddl_names(statements, keyword: str) -> list[str]:
    names = []
    for statement in statements:
        normalized = " ".join(statement.split()).upper()
        if keyword == "TABLE":
            if not normalized.startswith("CREATE TABLE"):
                continue
        elif "INDEX" not in normalized.split("ON")[0]:
            continue
        words = statement.strip().split()
        if "IF" in words:
            index = words.index("EXISTS") + 1
        else:
            index = words.index(keyword) + 1
        names.append(words[index])
    return names


VOTES_TABLES = _ddl_names(shop_votes.SHOP_VOTES_DDL_ALL, "TABLE")
VOTES_INDEXES = _ddl_names(shop_votes.SHOP_VOTES_DDL_ALL, "INDEX")
CREDITS_TABLES = _ddl_names(image_credits.IMAGE_CREDITS_DDL, "TABLE")
CREDITS_INDEXES = _ddl_names(image_credits.IMAGE_CREDITS_DDL, "INDEX")
AVATAR_TABLES = _ddl_names(shop_avatar.SHOP_AVATAR_DDL, "TABLE")
AVATAR_INDEXES = _ddl_names(shop_avatar.SHOP_AVATAR_DDL, "INDEX")


def _objects(db_path: str) -> tuple[set[str], set[str]]:
    with sqlite3.connect(db_path) as conn:
        tables = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        indexes = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' "
            "AND name NOT LIKE 'sqlite_%'")}
    return tables, indexes


def _steps(db_path: str) -> list[tuple[int, str]]:
    with sqlite3.connect(db_path) as conn:
        return [(int(row[0]), row[1]) for row in conn.execute(
            "SELECT version, name FROM schema_migrations ORDER BY version")]


def _downgrade(db_path: str, *, keep_version: int,
               drop_tables: list[str]) -> None:
    with sqlite3.connect(db_path) as conn:
        for table in drop_tables:
            conn.execute(f"DROP TABLE IF EXISTS {table}")
        conn.execute(
            "DELETE FROM schema_migrations WHERE version > ?", (keep_version,))
        conn.execute(f"PRAGMA user_version = {int(keep_version)}")
        conn.commit()


@pytest.mark.asyncio
async def test_fresh_database_applies_54_55_56_57_in_order_once(tmp_path):
    path = str(tmp_path / "fresh.db")
    db = DatabaseService(path)
    await db.initialize()
    try:
        with sqlite3.connect(path) as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
        # Later additive migrations may follow v57; the 54->57 chain below
        # still has to apply exactly once.
        assert version >= 57
        versions = [v for v, _ in _steps(path)]
        assert [v for v in versions if v in (54, 55, 56, 57)] == \
            [54, 55, 56, 57]
        assert len(versions) == len(set(versions)), "unique migration steps"
        names = {v: n for v, n in _steps(path)}
        assert names[54] == "managed_directives_v54"
        assert names[55] == "shop_votes_v55"
        assert names[56] == "image_credits_v56"
        assert names[57] == "shop_avatar_v57"
        tables, indexes = _objects(path)
        assert set(VOTES_TABLES) <= tables
        assert set(CREDITS_TABLES) <= tables
        assert set(AVATAR_TABLES) <= tables
        # 2026-12-09: the mass-mention notification outbox
        # (``shop_vote_notifications`` + its index) is retired; the native pin
        # is the only vote notification, so a fresh DB has 5 vote tables and
        # 10 vote indexes.  Legacy DBs may still carry the unread table.
        assert len(VOTES_TABLES) == 5 and len(VOTES_INDEXES) == 10
        assert len(CREDITS_TABLES) == 3 and len(CREDITS_INDEXES) == 2
        assert len(AVATAR_TABLES) == 2 and len(AVATAR_INDEXES) == 3
        assert set(VOTES_INDEXES) <= indexes
        assert set(CREDITS_INDEXES) <= indexes
        assert set(AVATAR_INDEXES) <= indexes

        # Second initialize on the assembled head is a no-op.
        await db.initialize()
        assert [v for v, _ in _steps(path)] == versions
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_production_like_v54_copy_upgrades_to_57_once_and_preserves(tmp_path):
    path = str(tmp_path / "v54-copy.db")
    seed = DatabaseService(path)
    await seed.initialize()
    await seed.close()

    _downgrade(path, keep_version=54,
               drop_tables=VOTES_TABLES + CREDITS_TABLES + AVATAR_TABLES)
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE release_marker (value TEXT)")
        conn.execute("INSERT INTO release_marker VALUES ('keep-me')")
        conn.commit()
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 54

    upgraded = DatabaseService(path)
    await upgraded.initialize()
    try:
        with sqlite3.connect(path) as conn:
            assert conn.execute("PRAGMA user_version").fetchone()[0] >= 57
            assert conn.execute(
                "SELECT value FROM release_marker").fetchone()[0] == "keep-me"
        tables, _ = _objects(path)
        assert "action_directives" in tables  # v54 intact
        assert set(VOTES_TABLES + CREDITS_TABLES + AVATAR_TABLES) <= tables
        rows = _steps(path)
        for version in (55, 56, 57):
            assert [v for v, _ in rows].count(version) == 1
        before = rows
        await upgraded.initialize()
        assert _steps(path) == before
    finally:
        await upgraded.close()


@pytest.mark.asyncio
async def test_v52_copy_upgrades_through_53_54_55_56_57(tmp_path):
    path = str(tmp_path / "v52-copy.db")
    seed = DatabaseService(path)
    await seed.initialize()
    await seed.close()

    shop_tables = [
        "shop_orders", "shop_order_events", "shop_ledger",
        "shop_idempotency",
    ]
    directives = [
        "action_directives", "action_directive_steps",
        "action_directive_events", "action_directive_audit",
    ]
    _downgrade(path, keep_version=52,
               drop_tables=(VOTES_TABLES + CREDITS_TABLES + AVATAR_TABLES
                            + shop_tables + directives))
    upgraded = DatabaseService(path)
    await upgraded.initialize()
    try:
        with sqlite3.connect(path) as conn:
            assert conn.execute("PRAGMA user_version").fetchone()[0] >= 57
        versions = [v for v, _ in _steps(path)]
        for version in (53, 54, 55, 56, 57):
            assert versions.count(version) == 1
        tables, _ = _objects(path)
        assert set(shop_tables + directives + VOTES_TABLES
                   + CREDITS_TABLES + AVATAR_TABLES) <= tables
    finally:
        await upgraded.close()


def _catalog(**values) -> ShopCatalog:
    defaults = {
        "shop.products.avatar.price_xtr": 5,
        "shop.products.personality.price_xtr": 10,
    }
    defaults.update(values)
    return ShopCatalog(settings=MappingSettings(defaults))


def _context(target) -> OfferContext:
    return OfferContext(
        chat_id=CHAT,
        viewer=ViewerContext(user_id=BUYER),
        target=target,
        target_available=True,
        slot_available=True,
        vote_available=True,
        executor_available=True,
    )


@pytest.mark.parametrize("target", [
    {"file_id": "photo-file-1", "origin": "reply", "message_id": 77},
    {"asset_id": "asset-1", "mime_type": "image/png"},
    {"media_ref": {"ref_id": "asset-2", "chat_scope": CHAT,
                   "origin": "context", "producer": "context",
                   "sha256": "0" * 64}},
])
def test_real_catalog_avatar_payload_reaches_executor(target):
    catalog = _catalog()
    quote = catalog.build_quote(ProductKey.AVATAR, _context(target),
                                buyer_user_id=BUYER, duration_seconds=3600,
                                now=NOW)
    payload = quote.terms["payload"]
    assert quote.authorization_source is AuthorizationSource.STARS
    assert set(target) <= set(payload)
    assert _target_map(quote) == payload


def test_real_catalog_personality_keeps_payload_and_executor_target():
    catalog = _catalog()
    plan = {"steps": [{"tool": "send_message"}],
            "trigger": {"kind": "at", "at": 1_800_000_000},
            "limits": {"max_runs": 1}}
    quote = catalog.build_quote(
        ProductKey.PERSONALITY,
        _context({"text": "Будь дерзким", "rules": []}),
        buyer_user_id=BUYER, duration_seconds=3600, now=NOW)
    assert quote.terms["payload"]["text"] == "Будь дерзким"
    assert quote.terms["target"] == quote.terms["payload"]

    task = catalog.build_quote(
        ProductKey.TASK, _context({"text": "Напомни", "plan": plan}),
        buyer_user_id=BUYER, duration_seconds=3600, now=NOW)
    assert task.terms["target"]["plan"] == plan
    assert task.terms["payload"]["plan"] == plan


def test_real_catalog_null_price_image_package_is_free_without_prompt():
    catalog = _catalog()
    quote = catalog.build_quote(ProductKey.IMAGE_GENERATION, _context(None),
                                buyer_user_id=BUYER, now=NOW)
    assert quote.authorization_source is AuthorizationSource.ZERO_PRICE
    assert quote.actual_price_xtr == 0
    assert quote.terms["pack_size"] >= 1
    assert quote.terms["unit"] == "generation"
