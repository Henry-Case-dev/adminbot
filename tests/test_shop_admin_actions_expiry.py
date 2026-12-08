"""LP-VOTING-ENGINE-01 P2 — active grant list must exclude effective expiry.

The defect was presentation/query only: ``web/api/shop.py`` filtered persisted
``state='active'`` but returned rows whose ``expires_at`` had already elapsed,
so expired rows could occupy the page and inflate the active count.  Effect
authority already denied them; this test pins the list/query truth.

Real store schema + real ``_admin_actions`` producer, controlled time values.
"""
from __future__ import annotations

import time

import pytest

from services import action_grants as grants
from services.database import DatabaseService
from services.shop_catalog import ProductKey  # noqa: F401  (documented type)


CHAT_ID = -1005778012842
OTHER_CHAT = -1001234567890


async def _insert_grant(conn, grant_id: str, *, state: str = "active",
                        expires_at: int | None = None,
                        scope_key: str = "global",
                        kind: str = "moderation") -> None:
    now = int(time.time())
    await conn.execute(
        "INSERT INTO action_grants (grant_id, kind, owner_user_id, chat_id, "
        "scope_key, capabilities, scope_json, source_kind, order_id, "
        "session_id, intent_id, revision, issued_at, expires_at, generation, "
        "state, reason, idempotency_key, authorization_source, created_by, "
        "max_uses) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (grant_id, kind, 7001,
         (int(scope_key.split(":", 1)[1])
          if scope_key.startswith("chat:") else None),
         scope_key, '["moderation.mute"]', "{}", "moderation", "o-1",
         None, None, 1, now, expires_at, 1, state, "",
         f"idem-{grant_id}", "buyer", 7001, None))
    await conn.commit()


@pytest.mark.asyncio
async def test_active_actions_exclude_expired_before_order_and_limit(
        monkeypatch, tmp_path):
    db = DatabaseService(str(tmp_path / "actions.db"))
    await db.initialize()
    await grants.init_schema(db)
    conn = db.db
    now = int(time.time())
    try:
        await _insert_grant(conn, "expired-global", expires_at=now - 3600,
                            scope_key="global")
        await _insert_grant(conn, "boundary-global", expires_at=now,
                            scope_key="global")
        await _insert_grant(conn, "future-global", expires_at=now + 3600,
                            scope_key="global")
        await _insert_grant(conn, "indefinite-global", expires_at=None,
                            scope_key="global")
        await _insert_grant(conn, "revoked-global", state="revoked",
                            expires_at=now + 3600, scope_key="global")
        await _insert_grant(conn, "expired-chat", expires_at=now - 1,
                            scope_key=grants.scope_key_for(CHAT_ID))
        await _insert_grant(conn, "future-chat", expires_at=now + 3600,
                            scope_key=grants.scope_key_for(CHAT_ID))
        await _insert_grant(conn, "future-other-chat", expires_at=now + 3600,
                            scope_key=grants.scope_key_for(OTHER_CHAT))

        from web.api import shop as shop_api
        monkeypatch.setattr(shop_api.grants, "get_control_db", lambda: db)

        global_actions, _ = await shop_api._admin_actions(None)
        global_ids = {row["id"] for row in global_actions
                      if row["kind"] == "grant"}
        assert "expired-global" not in global_ids
        assert "boundary-global" not in global_ids
        assert {"future-global", "indefinite-global"} <= global_ids
        assert "revoked-global" not in global_ids

        chat_all, _ = await shop_api._admin_actions(
            CHAT_ID, include_global=True)
        ids_all = {row["id"] for row in chat_all if row["kind"] == "grant"}
        assert "expired-chat" not in ids_all
        assert {"future-chat", "future-global", "indefinite-global"} <= ids_all
        assert "future-other-chat" not in ids_all

        chat_only, _ = await shop_api._admin_actions(
            CHAT_ID, include_global=False)
        ids_chat = {row["id"] for row in chat_only if row["kind"] == "grant"}
        assert ids_chat == {"future-chat"}

        # The KPI count is the same logical list, so it cannot disagree.
        assert len([r for r in chat_all if r["kind"] == "grant"]) == 3
    finally:
        await db.close()
