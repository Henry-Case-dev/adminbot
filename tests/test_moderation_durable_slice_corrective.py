"""MODERATION-DURABLE-SLICE-01 r1 corrective — F1..F6 regression probes.

Every test drives the real durable entry points (claim/complete/update/cancel,
the real v61->v62 migration and the real quote->intent path). Each one fails on
the reviewed candidate ``f181f24a5`` and passes with the root-cause fixes.
"""
from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
import pytest_asyncio

from services import action_grants as grants
from services import managed_directives as md
from services import obligation_effects as effects
from services import obligation_model as model
from services import shop_moderation_intent as moderation
from services import shop_vote_effects as vote_effects
from services.database import DatabaseService
from services.shop_catalog import (
    MappingSettings,
    OfferContext,
    ProductKey,
    ShopCatalog,
)

NOW = 1_700_000_000
CHAT = -1001234567890
USER = 501
TARGET = 555


@pytest_asyncio.fixture()
async def db(tmp_path):
    service = DatabaseService(str(tmp_path / "corrective.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


async def _issue_grant(db, *, chat=CHAT, owner=USER, order=None, now=NOW):
    result = await grants.issue_grant(
        db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=owner,
        chat_id=chat,
        capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
        scope={"params": {"directive": True}},
        source_kind=grants.SOURCE_MANUAL_ADMIN,
        order_id=order or ("order-" + uuid.uuid4().hex),
        ttl_seconds=3600, now=now)
    assert result.issued and result.grant is not None
    return result.grant


async def _create(db, grant, **overrides):
    params = dict(
        owner_user_id=USER, chat_id=CHAT,
        steps=[{"action": "noop"}],
        trigger={"kind": "at", "at": NOW - 10},
        grant_id=grant.grant_id, grant_generation=grant.generation,
        expires_at=NOW + 3600, now=NOW)
    params.update(overrides)
    result = await md.create_directive(db, **params)
    assert result.ok, result.reason_code
    assert result.directive is not None
    return result.directive


def _run_key(directive, occurrence=0) -> str:
    return model.logical_run_key(
        obligation_id=directive.obligation_id,
        plan_version=(directive.terms_version or directive.revision),
        slot_or_event_key=occurrence)


def _effect_key(directive, step_index=0, occurrence=0) -> str:
    return model.effect_key(_run_key(directive, occurrence), step_index, -1)


async def _expire_step_lease(db, directive, *, occurrence=0, step_index=0):
    await db.db.execute(
        "UPDATE action_directive_steps SET lease_until=? WHERE "
        "directive_id=? AND revision=? AND occurrence=? AND step_index=?",
        (NOW - 5, directive.directive_id, directive.revision, occurrence,
         step_index))
    await db.db.commit()


# ---------------------------------------------------------------------------
# F1 — fail-closed effect journal
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_claim_fails_closed_when_pending_marker_cannot_be_written(
        db, monkeypatch):
    grant = await _issue_grant(db)
    directive = await _create(db, grant)

    async def _boom(*args, **kwargs):
        raise RuntimeError("journal write failed")

    monkeypatch.setattr(effects, "record_pending", _boom)

    ok, reason, _ = await md.claim_step(
        db, directive_id=directive.directive_id,
        expected_generation=directive.generation,
        expected_revision=directive.revision, occurrence=0, step_index=0,
        action_key="act-f1", worker_id="w1", now=NOW)

    assert not ok
    assert reason == md.REASON_DIRECTIVE_EFFECT_JOURNAL_UNAVAILABLE
    # The claim transaction rolled back: no running step and no journal row.
    step = await md.get_step(db, directive.directive_id,
                             revision=directive.revision, occurrence=0,
                             step_index=0)
    assert step is None or step.get("state") != md.STEP_RUNNING
    row = await effects.get_effect(db.db, _effect_key(directive))
    assert row is None


@pytest.mark.asyncio
async def test_settle_fails_closed_and_never_marks_success(db, monkeypatch):
    grant = await _issue_grant(db)
    directive = await _create(db, grant)
    ok, reason, _ = await md.claim_step(
        db, directive_id=directive.directive_id,
        expected_generation=directive.generation,
        expected_revision=directive.revision, occurrence=0, step_index=0,
        action_key="act-f1b", worker_id="w1", now=NOW)
    assert ok, reason

    async def _boom(*args, **kwargs):
        raise RuntimeError("journal settle failed")

    monkeypatch.setattr(effects, "transition", _boom)

    completed = await md.complete_step(
        db, directive_id=directive.directive_id,
        expected_generation=directive.generation,
        expected_revision=directive.revision, occurrence=0, step_index=0,
        step_state=md.STEP_DONE, result={"ok": True}, now=NOW + 1)

    assert not completed.ok
    assert completed.reason_code == \
        md.REASON_DIRECTIVE_EFFECT_JOURNAL_UNAVAILABLE
    # The step transition rolled back; its observed external state was never
    # silently recorded as success.
    step = await md.get_step(db, directive.directive_id,
                             revision=directive.revision, occurrence=0,
                             step_index=0)
    assert step["state"] == md.STEP_RUNNING
    row = await effects.get_effect(db.db, _effect_key(directive))
    assert row["state"] == model.EFFECT_PENDING


# ---------------------------------------------------------------------------
# F2 — replan bumps the immutable plan version
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_replan_bumps_plan_version_and_supersedes_the_old_effect(db):
    grant = await _issue_grant(db)
    directive = await _create(
        db, grant, trigger={"kind": "interval", "every": 60},
        limits={"max_runs": 3})
    old_plan_hash = directive.plan_hash
    old_effect = _effect_key(directive)

    ok, reason, _ = await md.claim_step(
        db, directive_id=directive.directive_id,
        expected_generation=directive.generation,
        expected_revision=directive.revision, occurrence=0, step_index=0,
        action_key="act-f2", worker_id="w1", now=NOW)
    assert ok, reason
    done = await md.complete_step(
        db, directive_id=directive.directive_id,
        expected_generation=directive.generation,
        expected_revision=directive.revision, occurrence=0, step_index=0,
        step_state=md.STEP_DONE, result={"ok": True}, now=NOW + 1)
    assert done.ok
    assert (await effects.get_effect(db.db, old_effect))["state"] == \
        model.EFFECT_APPLIED

    current = await md.get_directive(db, directive.directive_id)
    updated = await md.update_directive(
        db, directive.directive_id, expected_revision=current.revision,
        expected_generation=current.generation,
        targets={"note": "replanned"}, now=NOW + 2)
    assert updated.ok, updated.reason_code
    replanned = updated.directive
    assert replanned.revision == directive.revision + 1
    assert replanned.terms_version > directive.terms_version
    assert replanned.plan_hash != old_plan_hash
    assert replanned.obligation_id == directive.obligation_id

    old_row = await effects.get_effect(db.db, old_effect)
    assert old_row["state"] == model.EFFECT_SUPERSEDED

    ok2, reason2, _ = await md.claim_step(
        db, directive_id=replanned.directive_id,
        expected_generation=replanned.generation,
        expected_revision=replanned.revision, occurrence=0, step_index=0,
        action_key="act-f2-v2", worker_id="w2", now=NOW + 3)
    assert ok2, reason2
    new_effect = _effect_key(replanned)
    assert new_effect != old_effect
    new_row = await effects.get_effect(db.db, new_effect)
    assert new_row["state"] == model.EFFECT_PENDING
    cursor = await db.db.execute(
        "SELECT effect_state, logical_run_key FROM action_directive_steps "
        "WHERE directive_id=? AND revision=? AND occurrence=0 AND step_index=0",
        (replanned.directive_id, replanned.revision))
    step = await cursor.fetchone()
    assert step["effect_state"] == model.EFFECT_PENDING
    assert step["logical_run_key"] == _run_key(replanned)


# ---------------------------------------------------------------------------
# F3 — a real v61 -> v62 backfill uses the directive namespace for no-order rows
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_v62_backfill_uses_directive_namespace_for_orderless_rows(
        tmp_path, monkeypatch):
    all_steps = DatabaseService.migration_steps()
    v61_steps = [step for step in all_steps if step.version <= 61]
    monkeypatch.setattr(
        DatabaseService, "migration_steps", staticmethod(lambda: v61_steps))
    service = DatabaseService(str(tmp_path / "v61.db"))
    await service.initialize()
    try:
        cursor = await service.db.execute("PRAGMA user_version")
        assert int((await cursor.fetchone())[0]) == 61

        # Orderless first: the fallback must not leak into the next row.
        for directive_id, order_id in (("md1_free", None),
                                       ("md1_order", "order-f3")):
            await service.db.execute(
                "INSERT INTO action_directives (directive_id, owner_user_id, "
                "chat_id, scope_key, source_text, source_kind, order_id, "
                "revision, generation, state, trigger_json, steps_json, "
                "limits_json, targets_json, grant_id, grant_generation, "
                "run_count, completed_steps, event_counter, event_pending, "
                "last_event_key, next_due_at, created_at, updated_at, "
                "idempotency_key) VALUES "
                "(?,?,'chat',?, '',?,?, 1,1,'active','{}','[]','{}','{}','',"
                "0,0,0,0,0,'',?,?,?,?)",
                (directive_id, USER, f"chat:{CHAT}",
                 "shop_order" if order_id else "owner", order_id,
                 NOW, NOW, NOW, f"idem-{directive_id}"))
        await service.db.commit()

        await service._migrate_obligations_v62()

        cursor = await service.db.execute(
            "SELECT directive_id, obligation_id FROM action_directives "
            "ORDER BY directive_id")
        rows = {row["directive_id"]: row["obligation_id"]
                for row in await cursor.fetchall()}
        assert rows["md1_order"] == \
            model.legacy_obligation_id_for_order("order-f3")
        assert rows["md1_free"] == \
            model.legacy_obligation_id_for_directive("md1_free")

        # The lazy reader agrees with the migration (one namespace).
        lazy = await md.get_directive(service, "md1_free")
        assert lazy.obligation_id == rows["md1_free"]
    finally:
        await service.close()


# ---------------------------------------------------------------------------
# F4 — explicit indefinite stays editable
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_indefinite_directive_can_be_updated_without_identity_change(db):
    grant = await _issue_grant(db)
    directive = await _create(
        db, grant, trigger={"kind": "interval", "every": 60},
        expires_at=None, indefinite=True)
    assert directive.indefinite and directive.expires_at is None

    updated = await md.update_directive(
        db, directive.directive_id, expected_revision=directive.revision,
        expected_generation=directive.generation,
        targets={"note": "edited"}, now=NOW + 1)

    assert updated.ok, updated.reason_code
    edited = updated.directive
    assert edited.indefinite
    assert edited.expires_at is None
    assert edited.obligation_id == directive.obligation_id
    assert edited.revision == directive.revision + 1
    assert edited.terms_version > directive.terms_version

    # An indefinite row still refuses a contradictory bound.
    rejected = await md.update_directive(
        db, edited.directive_id, expected_revision=edited.revision,
        expected_generation=edited.generation, expires_at=NOW + 5000,
        now=NOW + 2)
    assert not rejected.ok
    assert rejected.reason_code == md.REASON_DIRECTIVE_INVALID


# ---------------------------------------------------------------------------
# F5 — the catalog logical term reaches the frozen intent/execution path
# ---------------------------------------------------------------------------


def _catalog() -> ShopCatalog:
    return ShopCatalog(settings=MappingSettings({
        "shop.products.moderation.price_xtr": 75,
    }))


@pytest.mark.asyncio
async def test_quote_logical_term_flows_through_intent_and_execution(
        monkeypatch):
    catalog = _catalog()
    spec = catalog.get_spec(ProductKey.MODERATION)
    logical_max = int(spec.max_term_seconds)
    duration = 400 * 86400
    quote = catalog.build_quote(
        ProductKey.MODERATION,
        OfferContext(chat_id=CHAT,
                     target={"action": "mute", "user_id": TARGET}),
        buyer_user_id=USER, duration_seconds=duration,
        now=datetime(2026, 12, 5, tzinfo=timezone.utc))
    assert quote.duration_seconds == duration
    assert quote.terms["logical_term_seconds"] == duration
    assert quote.terms["sub_interval_max_seconds"] == 366 * 86400

    reply = moderation.ReplyTarget(user_id=TARGET, name="target")
    intent, reason, _ = moderation.build_intent(
        moderation.ParsedIntent(capability=moderation.CAP_MUTE,
                                duration_seconds=quote.duration_seconds),
        reply=reply, buyer_user_id=USER, fallback_seconds=None,
        max_seconds=logical_max, proposal_text="мут на 400 дней")
    assert reason == ""
    assert intent.duration_seconds == duration
    frozen = moderation.validate_frozen_intent(intent.as_params())
    assert frozen.duration_seconds == duration

    # The real order->effect intent builder uses the same logical ceiling.
    async def _fake_parse(llm, text, **kwargs):
        return moderation.ParsedIntent(capability=moderation.CAP_MUTE)

    monkeypatch.setattr(moderation, "parse_intent", _fake_parse)
    order_quote = SimpleNamespace(
        duration_seconds=duration,
        terms={"params": {"proposal": "мут на 400 дней",
                          "target_user_id": TARGET}})
    order = SimpleNamespace(buyer_user_id=USER, quote=order_quote)
    execution_intent = await vote_effects._intent_for_order(
        order, store=None, llm=None, bot=None)
    assert execution_intent.duration_seconds == duration

    # The executable/sellable minimum is 60 s (30 s platform floor + 30 s
    # margin), so both new and frozen 30-59 s terms are rejected before any
    # purchase/effect; only 60 s+ is executable.
    at_floor, floor_reason, _ = moderation.build_intent(
        moderation.ParsedIntent(capability=moderation.CAP_MUTE,
                                duration_seconds=60),
        reply=reply, buyer_user_id=USER, fallback_seconds=None,
        max_seconds=logical_max, proposal_text="мут на 60 секунд")
    assert floor_reason == "" and at_floor.duration_seconds == 60
    for too_short_value in (59, 30, 29):
        short, short_reason, _ = moderation.build_intent(
            moderation.ParsedIntent(capability=moderation.CAP_MUTE,
                                    duration_seconds=too_short_value),
            reply=reply, buyer_user_id=USER, fallback_seconds=None,
            max_seconds=logical_max,
            proposal_text=f"мут на {too_short_value} секунд")
        assert short is None and short_reason == "duration_too_short"
    with pytest.raises(moderation.IntentError) as short_err:
        moderation.validate_frozen_intent(
            {"capability": moderation.CAP_MUTE, "target_user_id": TARGET,
             "duration_seconds": 59})
    assert short_err.value.reason_code == "duration_too_short"
    with pytest.raises(moderation.IntentError) as short_err2:
        moderation.validate_frozen_intent(
            {"capability": moderation.CAP_MUTE, "target_user_id": TARGET,
             "duration_seconds": 30})
    assert short_err2.value.reason_code == "duration_too_short"
    with pytest.raises(moderation.IntentError):
        moderation.validate_frozen_intent(
            {"capability": moderation.CAP_MUTE, "target_user_id": TARGET,
             "duration_seconds": logical_max + 1})


@pytest.mark.asyncio
async def test_executor_never_sends_a_telegram_term_above_the_window():
    class _Bot:
        def __init__(self):
            self.until_date = None
            self.permissions = {}

        async def restrict_chat_member(self, **kwargs):
            self.until_date = int(kwargs["until_date"])
            raw = kwargs.get("permissions")
            self.permissions = {
                name: getattr(raw, name)
                for name in ("can_send_messages", "can_send_audios",
                             "can_send_documents", "can_send_photos",
                             "can_send_videos", "can_send_video_notes",
                             "can_send_voice_notes", "can_send_polls",
                             "can_send_other_messages",
                             "can_add_web_page_previews")
                if getattr(raw, name, None) is not None}

        async def get_chat_member(self, chat_id, user_id):
            return SimpleNamespace(
                status="restricted", is_member=True,
                until_date=self.until_date, **self.permissions)

    now = int(time.time())
    bot = _Bot()
    outcome = await moderation.execute_capability(
        bot, chat_id=CHAT,
        intent={"capability": moderation.CAP_MUTE, "target_user_id": TARGET},
        until_ts=now + 400 * 86400)
    assert outcome.ok
    # One native call stays inside Telegram's non-permanent window even when
    # the frozen logical term is longer (the order keeps the logical term).
    assert bot.until_date <= now + 366 * 86400
    assert bot.until_date >= now + 366 * 86400 - 5


# ---------------------------------------------------------------------------
# F6 — recovery/reconcile is wired into the real runner
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_runner_never_reexecutes_an_applied_occurrence_after_restart(db):
    grant = await _issue_grant(db)
    directive = await _create(db, grant)
    ok, reason, _ = await md.claim_step(
        db, directive_id=directive.directive_id,
        expected_generation=directive.generation,
        expected_revision=directive.revision, occurrence=0, step_index=0,
        action_key="md1:%s:%s:0:0" % (
            directive.directive_id, directive.revision),
        worker_id="crashed", now=NOW)
    assert ok, reason
    # The external effect happened; the worker then died before recording
    # the step outcome.
    effect_key = _effect_key(directive)
    assert await effects.mark_applied(db.db, effect_key, now=NOW + 1)
    await _expire_step_lease(db, directive)

    calls: list = []

    async def _executor(step, ctx):
        calls.append((step, ctx))
        return {"ok": True}

    runner = md.DirectiveRunner(db, executor=_executor, worker_id="restart")
    result = await runner.run_claim(
        {"directive_id": directive.directive_id,
         "generation": directive.generation,
         "revision": directive.revision}, now=NOW + 2)

    assert result.ok
    assert calls == []                     # the external effect was not repeated
    assert (await effects.get_effect(db.db, effect_key))["state"] == \
        model.EFFECT_APPLIED
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_COMPLETED
    step = await md.get_step(db, directive.directive_id,
                             revision=directive.revision, occurrence=0,
                             step_index=0)
    assert step["state"] == md.STEP_DONE


@pytest.mark.asyncio
async def test_runner_turns_a_stale_pending_marker_into_unknown(db):
    grant = await _issue_grant(db)
    directive = await _create(db, grant)
    ok, reason, _ = await md.claim_step(
        db, directive_id=directive.directive_id,
        expected_generation=directive.generation,
        expected_revision=directive.revision, occurrence=0, step_index=0,
        action_key="md1:%s:%s:0:0" % (
            directive.directive_id, directive.revision),
        worker_id="crashed", now=NOW)
    assert ok, reason
    effect_key = _effect_key(directive)
    # The crashed worker crossed the durable attempt marker before executing.
    attempted, attempt_reason = await md.mark_step_attempt_result(
        db, directive_id=directive.directive_id,
        expected_revision=directive.revision, occurrence=0, step_index=0,
        action_key="md1:%s:%s:0:0" % (
            directive.directive_id, directive.revision),
        worker_id="crashed", now=NOW)
    assert attempted, attempt_reason
    await _expire_step_lease(db, directive)

    calls: list = []

    async def _executor(step, ctx):
        calls.append((step, ctx))
        return {"ok": True}

    runner = md.DirectiveRunner(db, executor=_executor, worker_id="restart")
    result = await runner.run_claim(
        {"directive_id": directive.directive_id,
         "generation": directive.generation,
         "revision": directive.revision}, now=NOW + 2)

    assert result.ok
    assert calls == []                     # ambiguous outcome is never re-run
    assert (await effects.get_effect(db.db, effect_key))["state"] == \
        model.EFFECT_UNKNOWN
    step = await md.get_step(db, directive.directive_id,
                             revision=directive.revision, occurrence=0,
                             step_index=0)
    assert step["state"] == md.STEP_UNKNOWN


@pytest.mark.asyncio
async def test_cancellation_reverts_applied_and_supersedes_pending_effects(db):
    grant = await _issue_grant(db)
    applied_directive = await _create(
        db, grant, trigger={"kind": "interval", "every": 60},
        limits={"max_runs": 3})
    ok, reason, _ = await md.claim_step(
        db, directive_id=applied_directive.directive_id,
        expected_generation=applied_directive.generation,
        expected_revision=applied_directive.revision, occurrence=0,
        step_index=0, action_key="act-f6c", worker_id="w1", now=NOW)
    assert ok, reason
    done = await md.complete_step(
        db, directive_id=applied_directive.directive_id,
        expected_generation=applied_directive.generation,
        expected_revision=applied_directive.revision, occurrence=0,
        step_index=0, step_state=md.STEP_DONE, result={"ok": True},
        now=NOW + 1)
    assert done.ok
    applied_key = _effect_key(applied_directive)
    cancelled = await md.cancel_directive(
        db, applied_directive.directive_id, now=NOW + 2)
    assert cancelled.ok
    assert (await effects.get_effect(db.db, applied_key))["state"] == \
        model.EFFECT_REVERTED

    grant2 = await _issue_grant(db)
    pending_directive = await _create(
        db, grant2, trigger={"kind": "interval", "every": 60},
        limits={"max_runs": 3})
    ok, reason, _ = await md.claim_step(
        db, directive_id=pending_directive.directive_id,
        expected_generation=pending_directive.generation,
        expected_revision=pending_directive.revision, occurrence=0,
        step_index=0, action_key="act-f6d", worker_id="w2", now=NOW)
    assert ok, reason
    pending_key = _effect_key(pending_directive)
    cancelled = await md.cancel_directive(
        db, pending_directive.directive_id, now=NOW + 3)
    assert cancelled.ok
    assert (await effects.get_effect(db.db, pending_key))["state"] == \
        model.EFFECT_SUPERSEDED
