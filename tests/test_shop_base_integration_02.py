"""SHOP-UNIVERSAL-BASE-INTEGRATION-02 — combined slice integration checks.

Verifies that the approved task-scope slice and the approved media/events
slice remain active on the same integrated base:

* a media delivery step re-checks the fresh task scope before resolving or
  sending media (a later revocation stops it);
* tool dispatch still carries both the trusted task-scope marker and the
  media reference context produced by the media/events slice.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services import managed_directives as md
from services import media_artifacts as ma
from services import task_scope
from tests.test_shop_universal_media_events_01 import PNG, _virtual_bot
from tests.test_shop_universal_scope_01 import (
    BUYER,
    CHAT,
    KEY,
    NOW,
    _directive_setup,
    scope_env,  # noqa: F401 — pytest fixture
)


@pytest.mark.asyncio
async def test_deferred_media_delivery_rechecks_revoked_send_scope(
        scope_env, tmp_path):  # noqa: F811
    db, grant = await _directive_setup(tmp_path)
    try:
        scope_env.cache.values[KEY] = {}
        scope_env.cp.set_policy(CHAT, {"tools": {"send_message": "allow"}})
        artifact = await ma.store_telegram_bytes_async(
            CHAT, PNG, kind="photo", mime="image/png",
            filename="scope.png", db=db)
        created = await md.create_directive(
            db, owner_user_id=BUYER, chat_id=CHAT,
            steps=[{"action": "deliver", "text": "фото",
                    "media": {"asset_id": artifact.asset_id}}],
            trigger={"kind": "interval", "every": 60},
            limits={"max_runs": 2},
            grant_id=grant.grant_id, grant_generation=grant.generation,
            source_text="пришли фото", source_kind=md.SOURCE_SHOP_ORDER,
            order_id="order-scope-deferred",
            targets={"kind": "shop_task"}, expires_at=NOW + 200, now=NOW)
        assert created.ok, created.reason_code
        directive = created.directive
        bot, session = _virtual_bot()
        executor = md.build_tool_executor(None, bot, db=db,
                                          now_fn=lambda: NOW + 60)
        runner = md.DirectiveRunner(db, executor=executor, worker_id="r1")
        first = await runner.run_once(now=NOW + 60)
        assert first.steps_run == 1, first
        assert len(session.media_sent) == 1

        # Admin revokes send permission after materialization; the second
        # occurrence must not resolve/send the stored photo.
        scope_env.cp.set_policy(CHAT, {"tools": {"send_message": "deny"}})
        second = await runner.run_once(now=NOW + 120)
        assert second.ok
        assert len(session.media_sent) == 1, (
            "revoked media delivery must not send")
        final = await md.get_directive(db, directive.directive_id)
        step = await md.get_step(
            db, directive.directive_id, revision=final.revision,
            occurrence=1, step_index=0)
        assert step["state"] == md.STEP_FAILED
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_task_tool_dispatch_keeps_scope_and_media_context(scope_env):
    captured = {}

    class _Router:
        async def dispatch(self, tool, arguments, ctx):
            captured["scope"] = task_scope.context_of(ctx)
            captured["refs"] = list(
                getattr(ctx, "available_media_refs", None) or [])
            captured["media_target"] = getattr(
                ctx, "media_target_message_id", None)
            captured["native_media"] = getattr(ctx, "native_media", None)
            return "ok"

    ctx = SimpleNamespace(
        directive_id="md_integration", order_id="order-integration",
        owner_user_id=BUYER, chat_id=CHAT, grant_id="grant-integration",
        grant_generation=1, free_task=False, targets={"kind": "shop_task"},
        source_text="используй фото", step_index=0, revision=1,
        event={"message_id": 77,
               "media": {"file_id": "fid-integration",
                         "file_unique_id": "uniq-integration",
                         "kind": "photo", "message_id": 77}})
    executor = md.build_tool_executor(_Router(), None, db=None)
    out = await executor(
        {"action": "tool", "tool": "get_parameters",
         "arguments": {"keys": ["flags.summary_enabled"]}}, ctx)
    assert out["ok"] is True
    assert captured["scope"] is not None
    assert captured["scope"]["owner_user_id"] == BUYER
    assert captured["scope"]["chat_id"] == CHAT
    assert captured["scope"]["grant_id"] == "grant-integration"
    assert captured["media_target"] == 77
    assert captured["refs"], "event media reference must reach the tool ctx"
    assert captured["native_media"] is not None
