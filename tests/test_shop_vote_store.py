"""EPIC-LIVING-PERSONALITY §7/§8.1 — schema v55 + durable vote store.

Проверяем реальный путь миграции на SQLite-копии: v53-БД применяет v55 один
раз, повторный старт — no-op, существующие данные не теряются.
"""
from __future__ import annotations

import sqlite3
import time

import pytest

from services import shop_votes
from services.database import DatabaseService

CHAT = -1005778012842

def _tables(path: str) -> set[str]:
    conn = sqlite3.connect(path)
    try:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    finally:
        conn.close()
    return {row[0] for row in rows}


def _version(path: str) -> int:
    conn = sqlite3.connect(path)
    try:
        return int(conn.execute("PRAGMA user_version").fetchone()[0])
    finally:
        conn.close()


def _migration_rows(path: str, version: int) -> int:
    conn = sqlite3.connect(path)
    try:
        row = conn.execute(
            "SELECT COUNT(*) FROM schema_migrations WHERE version=?",
            (int(version),)).fetchone()
        return int(row[0])
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_v53_database_applies_v55_once_and_restart_is_noop(tmp_path):
    path = str(tmp_path / "v55.db")
    head = max(step.version for step in DatabaseService.migration_steps())
    assert head >= shop_votes.SHOP_VOTES_SCHEMA_VERSION
    db = DatabaseService(path)
    await db.initialize()
    assert _version(path) == head
    assert _migration_rows(path, 55) == 1
    # Реальная строка магазина, которая обязана пережить повторное применение.
    await db.db.execute(
        "INSERT OR REPLACE INTO shop_orders (order_id, product_key, "
        "buyer_user_id, chat_id, origin_chat_id, status, financial_state, "
        "draft_revision, version, created_at, updated_at) VALUES "
        "(?,?,?,?,?,?,?,?,?,?,?)",
        ("order-v53", "moderation", 7001, CHAT, CHAT, "paid", "stars_paid",
         0, 1, "2026-12-04T00:00:00Z", "2026-12-04T00:00:00Z"))
    await db.db.commit()
    await db.close()

    # Откатываем маркер до v53 и убираем только v55-таблицы — состояние,
    # в котором находился production-кандидат до этого среза.
    conn = sqlite3.connect(path)
    for table in (shop_votes.SHOP_CHECKOUT_SESSIONS_TABLE,
                  shop_votes.SHOP_MODERATION_RULES_TABLE,
                  shop_votes.SHOP_VOTE_EVENTS_TABLE,
                  shop_votes.SHOP_VOTE_BALLOTS_TABLE,
                  shop_votes.SHOP_VOTES_TABLE):
        conn.execute(f"DROP TABLE IF EXISTS {table}")
    conn.execute("DELETE FROM schema_migrations WHERE version=55")
    conn.execute("PRAGMA user_version = 53")
    conn.commit()
    conn.close()
    assert _version(path) == 53
    assert shop_votes.SHOP_VOTES_TABLE not in _tables(path)

    db = DatabaseService(path)
    await db.initialize()
    try:
        assert _version(path) == head
        assert _migration_rows(path, 55) == 1
        names = _tables(path)
        for table in (shop_votes.SHOP_VOTES_TABLE,
                      shop_votes.SHOP_VOTE_BALLOTS_TABLE,
                      shop_votes.SHOP_VOTE_EVENTS_TABLE,
                      shop_votes.SHOP_MODERATION_RULES_TABLE,
                      shop_votes.SHOP_CHECKOUT_SESSIONS_TABLE):
            assert table in names
        cursor = await db.db.execute(
            "SELECT order_id, status FROM shop_orders WHERE order_id=?",
            ("order-v53",))
        row = await cursor.fetchone()
        assert row is not None and row["status"] == "paid"
    finally:
        await db.close()

    # Повторный старт: ни второго применения, ни потери данных.
    db = DatabaseService(path)
    await db.initialize()
    try:
        assert _version(path) == head
        assert _migration_rows(path, 55) == 1
        cursor = await db.db.execute(
            "SELECT COUNT(*) AS c FROM shop_orders WHERE order_id=?",
            ("order-v53",))
        assert int((await cursor.fetchone())["c"]) == 1
    finally:
        await db.close()


def test_v55_indexes_exist(tmp_path):
    path = str(tmp_path / "v55-index.db")
    conn = sqlite3.connect(path)
    shop_votes.ensure_schema(conn)
    shop_votes.ensure_schema(conn)      # идемпотентно
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='index' "
        "AND name LIKE 'idx_shop_%'").fetchall()
    conn.close()
    names = {row[0] for row in rows}
    for expected in ("idx_shop_votes_order_revision", "idx_shop_votes_poll",
                     "idx_shop_votes_due", "idx_shop_vote_events_vote",
                     "idx_shop_moderation_rules_chat",
                     "idx_shop_checkout_sessions_user"):
        assert expected in names


def test_store_roundtrip_and_cas_transitions(tmp_path):
    path = str(tmp_path / "store.db")
    conn = sqlite3.connect(path)
    shop_votes.ensure_schema(conn)
    conn.close()
    store = shop_votes.ShopVoteStore(path)
    try:
        now = int(time.time())
        vote = shop_votes.VoteRecord(
            vote_id="v1", kind=shop_votes.KIND_MODERATION, order_id="o1",
            grant_id="g1", chat_id=CHAT, scope_key=f"chat:{CHAT}",
            buyer_user_id=7001, revision=1, state=shop_votes.VOTE_PUBLISHING,
            intent={"capability": "mute", "target_user_id": 5},
            question="Ограничить @x на 1 ч?", closes_at=0,
            created_at=now, updated_at=now)
        assert store.create(vote) is True
        # Второй poll для той же ревизии/заказа не создаётся.
        assert store.create(vote) is False
        assert store.find_by_order("o1", 1, shop_votes.KIND_MODERATION)
        assert store.mark_published(
            "v1", poll_id="p1", message_id=10, closes_at=now + 600)
        assert store.mark_published(
            "v1", poll_id="p2", message_id=11, closes_at=now + 600) is False
        fresh = store.get("v1")
        assert fresh.state == shop_votes.VOTE_OPEN
        assert fresh.poll_id == "p1"
        assert store.find_by_poll("p1").vote_id == "v1"

        assert store.record_ballot("v1", 5, [0], update_order=100)
        assert store.record_ballot("v1", 6, [1], update_order=100)
        # Поздний (меньший update_order) голос не перетирает свежий.
        assert store.record_ballot("v1", 5, [1], update_order=50) is False
        ballots = {b.user_id: b for b in store.ballots("v1")}
        assert ballots[5].choice == shop_votes.OPTION_YES
        assert ballots[6].choice == shop_votes.OPTION_NO

        # CAS: только один переход из open.
        assert store.transition("v1", expected=(shop_votes.VOTE_OPEN,),
                                state=shop_votes.VOTE_FINALIZING)
        assert store.transition("v1", expected=(shop_votes.VOTE_OPEN,),
                                state=shop_votes.VOTE_FINALIZING) is False
        assert store.due(now + 601) == []
        assert store.open_for_scope_all(limit=5)[0].vote_id == "v1"

        store.record_event("v1", "published", actor="system", detail="p1")
        assert store.events("v1")[0]["action"] == "published"
    finally:
        store.close()


def test_checkout_session_is_bound_to_user_and_chat(tmp_path):
    path = str(tmp_path / "sessions.db")
    conn = sqlite3.connect(path)
    shop_votes.ensure_schema(conn)
    conn.close()
    store = shop_votes.ShopVoteStore(path)
    try:
        now = int(time.time())
        session = shop_votes.CheckoutSession(
            session_id="s1", user_id=7001, chat_id=CHAT,
            product_key="moderation", state=shop_votes.SESSION_PREVIEW,
            proposal_text="заткнуть Лёху", expires_at=now + 900,
            created_at=now, updated_at=now)
        assert store.create_session(session) is True
        assert store.active_session(7001, CHAT, "moderation").session_id == "s1"
        assert store.active_session(7002, CHAT, "moderation") is None
        assert store.update_session(
            "s1", state=shop_votes.SESSION_COLLECTING,
            prompt_message_id=55, expected_state=shop_votes.SESSION_PREVIEW)
        assert store.session_by_prompt(CHAT, 55).session_id == "s1"
        assert store.session_by_prompt(CHAT + 1, 55) is None
        assert store.update_session(
            "s1", state=shop_votes.SESSION_CANCELLED,
            expected_state=shop_votes.SESSION_PREVIEW) is False
    finally:
        store.close()


@pytest.mark.asyncio
async def test_v55_without_v54_directives_fails_closed(tmp_path):
    """Сборка, применившая v55 без v54, не должна молча пропустить v54.

    Assembly 2.58.297: the guard reads the real owner constant
    (``ACTION_DIRECTIVES_TABLE``), so the database is built to the real bad
    state — v55 marker without the v54 directives table.
    """
    path = str(tmp_path / "v55-no-v54.db")
    db = DatabaseService(path)
    await db.initialize()
    await db.close()

    raw = sqlite3.connect(path)
    try:
        raw.execute("DROP TABLE IF EXISTS action_directive_audit")
        raw.execute("DROP TABLE IF EXISTS action_directive_events")
        raw.execute("DROP TABLE IF EXISTS action_directive_steps")
        raw.execute("DROP TABLE IF EXISTS action_directives")
        raw.execute("PRAGMA user_version = 55")
        raw.commit()
    finally:
        raw.close()

    reopened = DatabaseService(path)
    try:
        with pytest.raises(RuntimeError, match="v54"):
            await reopened.initialize()
    finally:
        await reopened.close()

    # Когда таблица v54 существует, старт проходит (guard не мешает).
    raw = sqlite3.connect(path)
    try:
        raw.execute("CREATE TABLE IF NOT EXISTS action_directives (id TEXT)")
        raw.commit()
    finally:
        raw.close()
    ok = DatabaseService(path)
    try:
        await ok.initialize()
        assert _version(path) == max(
            step.version for step in DatabaseService.migration_steps())
    finally:
        await ok.close()

def test_moderation_rule_cadence_at_sqlite_limit_roundtrips(tmp_path):
    # SQLite INTEGER is signed 64-bit; the accepted maximum must persist and
    # read back exactly, so the pre-payment bound matches the storage reality.
    path = str(tmp_path / "rules.db")
    conn = sqlite3.connect(path)
    shop_votes.ensure_schema(conn)
    conn.close()
    store = shop_votes.ShopVoteStore(path)
    try:
        limit = 2 ** 63 - 1
        rule = shop_votes.ModerationRule(
            rule_id="r-max", vote_id="v-max", order_id="o-max",
            grant_id="g-max", chat_id=CHAT, target_user_id=5005,
            cadence=limit, state=shop_votes.RULE_ACTIVE,
            activated_at=1, expires_at=2)
        assert store.create_rule(rule) is True
        assert store.rule("r-max").cadence == limit
    finally:
        store.close()

def test_match_media_additive_migration_is_idempotent_and_preserves_rows(
        tmp_path):
    """§9: one additive column, old rows stay readable as "any message"."""
    import sqlite3
    path = str(tmp_path / "old-rules.db")
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE shop_moderation_rules ("
            "rule_id TEXT PRIMARY KEY, vote_id TEXT NOT NULL UNIQUE, "
            "order_id TEXT NOT NULL, grant_id TEXT NOT NULL, "
            "chat_id INTEGER NOT NULL, target_user_id INTEGER NOT NULL, "
            "cadence INTEGER NOT NULL, state TEXT NOT NULL, "
            "activated_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, "
            "seen_count INTEGER NOT NULL DEFAULT 0, "
            "matched_count INTEGER NOT NULL DEFAULT 0, "
            "last_message_id INTEGER, failure_reason TEXT NOT NULL DEFAULT '')")
        conn.execute(
            "INSERT INTO shop_moderation_rules "
            "(rule_id,vote_id,order_id,grant_id,chat_id,target_user_id,"
            "cadence,state,activated_at,expires_at) "
            "VALUES ('old','v','o','g',-100,7,1,'active',1,2)")
    store = shop_votes.ShopVoteStore(path)
    try:
        columns = {row[1] for row in store._conn.execute(
            "PRAGMA table_info(shop_moderation_rules)").fetchall()}
        assert "match_media" in columns
        old = store.rule("old")
        assert old is not None and old.match_media == ""
    finally:
        store.close()
    # Re-opening runs the same additive seam; no duplicate/rebuild.
    store = shop_votes.ShopVoteStore(path)
    try:
        columns2 = {row[1] for row in store._conn.execute(
            "PRAGMA table_info(shop_moderation_rules)").fetchall()}
        assert columns2 == columns
        assert store.rule("old").match_media == ""
    finally:
        store.close()
