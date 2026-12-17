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


class _Crash(BaseException):
    """Simulated process death after a durable checkpoint write."""


async def _prime_media_attempt(db, directive, grant, *, crash_point, now):
    """Create a real interrupted media-delivery attempt for recovery tests."""
    from services import action_grants as grants
    claims = await md.claim_due(db, now=now, worker_id="dead", limit=1)
    assert claims and claims[0]["directive_id"] == directive.directive_id
    directive = await md.get_directive(db, directive.directive_id)
    occurrence = directive.run_count
    action_key = "md1:%s:%s:%s:%s" % (
        directive.directive_id, directive.revision, occurrence, 0)
    action_ref = "md1-%s-%s-%s" % (directive.directive_id, occurrence, 0)
    await grants.register_managed_action(
        db, action_ref=action_ref, grant_id=grant.grant_id,
        scope_key=directive.scope_key,
        generation=directive.grant_generation, now=now)
    await grants.mark_managed_action_running(db, action_ref, now=now)
    consumed = await grants.consume_for_action(
        db, grant.grant_id, action_key, now=now)
    assert consumed.ok and not consumed.already_consumed
    claimed, reason, _ = await md.claim_step(
        db, directive_id=directive.directive_id,
        expected_generation=directive.generation,
        expected_revision=directive.revision, occurrence=occurrence,
        step_index=0, action_key=action_key, worker_id="dead",
        lease_seconds=30, now=now)
    assert claimed, reason
    marked, mark_reason = await md.mark_step_attempt_result(
        db, directive_id=directive.directive_id,
        expected_revision=directive.revision, occurrence=occurrence,
        step_index=0, action_key=action_key, worker_id="dead", now=now)
    assert marked, mark_reason

    async def checkpoint(payload):
        ok = await md._write_step_progress(
            db, directive_id=directive.directive_id,
            expected_generation=directive.generation,
            expected_revision=directive.revision, occurrence=occurrence,
            step_index=0, worker_id="dead", lease_seconds=30,
            payload=payload, now=now)
        progress = payload.get("delivery") or {}
        if ok and crash_point == "confirmed" \
                and progress.get("cursor") == 1 \
                and progress.get("in_flight") is None:
            raise _Crash()
        if ok and crash_point == "inflight" \
                and progress.get("cursor") == 0 \
                and progress.get("in_flight") is not None:
            raise _Crash()
        return ok

    ctx = md.DirectiveStepContext(
        directive_id=directive.directive_id, revision=directive.revision,
        occurrence=occurrence, step_index=0, scope_key=directive.scope_key,
        chat_id=directive.chat_id, owner_user_id=directive.owner_user_id,
        grant_id=directive.grant_id, action_key=action_key,
        action_ref=action_ref, targets=dict(directive.targets),
        source_text=directive.source_text, now=now,
        grant_generation=directive.grant_generation,
        directive_generation=directive.generation,
        directive_revision=directive.revision,
        expires_at=directive.expires_at,
        expires_grace_seconds=md._interval_expiry_grace(directive),
        checkpoint=checkpoint)
    bot, session = _virtual_bot()
    executor = md.build_tool_executor(None, bot, db=db, now_fn=lambda: now)
    with pytest.raises(_Crash):
        await executor(directive.steps[0], ctx)
    return directive, session


async def _create_media_scope_directive(db, grant, artifact, order_id):
    created = await md.create_directive(
        db, owner_user_id=BUYER, chat_id=CHAT,
        steps=[{"action": "deliver", "text": "фото",
                "media": {"asset_id": artifact.asset_id}}],
        trigger={"kind": "interval", "every": 60},
        limits={"max_runs": 2},
        grant_id=grant.grant_id, grant_generation=grant.generation,
        source_text="пришли фото", source_kind=md.SOURCE_SHOP_ORDER,
        order_id=order_id,
        targets={"kind": "shop_task"}, expires_at=NOW + 300, now=NOW)
    assert created.ok, created.reason_code
    return created.directive


@pytest.mark.asyncio
async def test_confirmed_media_progress_resumes_done_after_scope_revocation(
        scope_env, tmp_path):  # noqa: F811
    db, grant = await _directive_setup(tmp_path)
    try:
        scope_env.cache.values[KEY] = {}
        scope_env.cp.set_policy(CHAT, {"tools": {"send_message": "allow"}})
        artifact = await ma.store_telegram_bytes_async(
            CHAT, PNG, kind="photo", mime="image/png",
            filename="confirmed.png", db=db)
        directive = await _create_media_scope_directive(
            db, grant, artifact, "order-confirmed-revoked")
        directive, first_session = await _prime_media_attempt(
            db, directive, grant, crash_point="confirmed", now=NOW + 60)
        assert len(first_session.media_sent) == 1

        # The send was already durably confirmed; revoke before recovery.
        scope_env.cp.set_policy(CHAT, {"tools": {"send_message": "deny"}})
        bot, resumed_session = _virtual_bot()
        executor = md.build_tool_executor(
            None, bot, db=db, now_fn=lambda: NOW + 95)
        resumed = await md.DirectiveRunner(
            db, executor=executor, worker_id="resume-done").run_once(
                now=NOW + 95)
        assert resumed.ok, resumed
        assert resumed_session.media_sent == [], (
            "confirmed media must not be resolved/sent again")
        final = await md.get_directive(db, directive.directive_id)
        step = await md.get_step(
            db, directive.directive_id, revision=final.revision,
            occurrence=0, step_index=0)
        assert step["state"] == md.STEP_DONE, step
        assert step["result"].get("delivered") is True
        assert step["result"].get("ok") is True
        assert step["result"].get("media_asset_id") == artifact.asset_id
        assert step["result"].get("message_id") is not None
        assert final.run_count == 1
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_ambiguous_media_progress_resumes_unknown_after_scope_revocation(
        scope_env, tmp_path):  # noqa: F811
    db, grant = await _directive_setup(tmp_path)
    try:
        scope_env.cache.values[KEY] = {}
        scope_env.cp.set_policy(CHAT, {"tools": {"send_message": "allow"}})
        artifact = await ma.store_telegram_bytes_async(
            CHAT, PNG, kind="photo", mime="image/png",
            filename="ambiguous.png", db=db)
        directive = await _create_media_scope_directive(
            db, grant, artifact, "order-ambiguous-revoked")
        directive, first_session = await _prime_media_attempt(
            db, directive, grant, crash_point="inflight", now=NOW + 60)
        assert first_session.media_sent == []

        scope_env.cp.set_policy(CHAT, {"tools": {"send_message": "deny"}})
        bot, resumed_session = _virtual_bot()
        executor = md.build_tool_executor(
            None, bot, db=db, now_fn=lambda: NOW + 95)
        resumed = await md.DirectiveRunner(
            db, executor=executor, worker_id="resume-unknown").run_once(
                now=NOW + 95)
        assert resumed.ok, resumed
        assert resumed_session.media_sent == [], (
            "ambiguous delivery must not be re-sent")
        final = await md.get_directive(db, directive.directive_id)
        step = await md.get_step(
            db, directive.directive_id, revision=final.revision,
            occurrence=0, step_index=0)
        assert step["state"] == md.STEP_UNKNOWN, step
        assert md.outcome_unknown(final) is True
    finally:
        await db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("progress_case", ["in_flight", "signature_mismatch"])
async def test_media_progress_unknown_precedes_revoked_scope_gate(
        scope_env, tmp_path, progress_case):  # noqa: F811
    """Ambiguous stored progress is returned as unknown even when scope is
    revoked; it must not be downgraded to a clean task_scope_denied failure."""
    db, grant = await _directive_setup(tmp_path)
    try:
        scope_env.cache.values[KEY] = {}
        scope_env.cp.set_policy(CHAT, {"tools": {"send_message": "deny"}})
        artifact = await ma.store_telegram_bytes_async(
            CHAT, PNG, kind="photo", mime="image/png",
            filename="progress-unknown.png", db=db)
        signature = md._delivery_signature(
            ["media", artifact.asset_id, "фото", ""])
        if progress_case == "in_flight":
            progress = {
                "signature": signature, "total": 1, "cursor": 0,
                "sent_count": 0, "in_flight": 0, "message_ids": [],
                "artifact_id": artifact.asset_id,
                "media_asset_id": artifact.asset_id,
                "parts": [{"index": 0, "message_ids": [], "sent": 0}]}
            resume = {"delivery": progress}
        else:
            progress = {
                "signature": "deadbeef", "total": 1, "cursor": 1,
                "sent_count": 1, "in_flight": None, "message_ids": [123],
                "artifact_id": artifact.asset_id,
                "media_asset_id": artifact.asset_id,
                "parts": [{"index": 0, "message_ids": [123], "sent": 1}]}
            resume = {
                "delivery": progress,
                "media_result": {
                    "delivered": True, "ok": True, "message_id": 123,
                    "message_ids": [123], "artifact_id": artifact.asset_id,
                    "media_asset_id": artifact.asset_id}}
        bot, session = _virtual_bot()
        executor = md.build_tool_executor(
            None, bot, db=db, now_fn=lambda: NOW)
        ctx = SimpleNamespace(
            directive_id="md_progress", occurrence=0, step_index=0,
            revision=1, chat_id=CHAT, owner_user_id=BUYER,
            grant_id=grant.grant_id, targets={"kind": "shop_task"},
            source_text="фото", now=NOW, resume_result=resume)
        out = await executor(
            {"action": "deliver", "text": "фото",
             "media": {"asset_id": artifact.asset_id}}, ctx)
        assert out["ok"] is False, out
        assert out["reason"] == "delivery_unknown", out
        assert out.get("outcome_unknown") is True
        assert out.get("result", {}).get("delivered") is False
        assert session.media_sent == []
    finally:
        await db.close()
