"""Full-sequence managed delivery: no arbitrary cap, no silent truncation.

Contract under test (owner directive §4, 2026-12-04):

* a user-specified finite sequence is accepted and delivered in full, whatever
  its length (the old ``MAX_DELIVER_MESSAGES=20`` is gone);
* the durable position is a per-part cursor in the existing step row: a
  restart resumes after the last confirmed part and never repeats it;
* a part that dies mid-send resolves as an honest unknown (no duplicate, no
  automatic refund of a partially delivered order);
* cancellation and emergency stop are honoured between parts; a failed part
  stops the sequence and leaves the order's existing refund path;
* the Telegram per-message ceiling is handled by splitting, not dropping.
"""
from __future__ import annotations

import pytest
import pytest_asyncio

from services import action_grants as grants
from services import direct_chat_service as dcs
from services import managed_directives as md
from services import shop_task_plan as planner
from services.database import DatabaseService
from services.shop_catalog import ProductKey
from services.shop_orders import FinancialState, OrderStatus
from services.shop_task_effect import TaskEffect
from tests.test_shop_agentic_execution import (
    CHAT,
    NOW as AGENT_NOW,
    FakeRouter,
    FakeSender,
    USER,
    _create,
    _issue,
)
from tests.test_shop_personality_task_effects import (
    NOW as SHOP_NOW,
    Stack,
    settings_values,
)

NOW = AGENT_NOW
NOW_TS = int(SHOP_NOW.timestamp())


@pytest_asyncio.fixture()
async def db(tmp_path):
    service = DatabaseService(str(tmp_path / "full_sequence.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


def _parts(count, prefix="p"):
    return [f"{prefix}{index}" for index in range(count)]


async def _step_state(db, directive, index=0, occurrence=None):
    row = await md.get_step(
        db, directive.directive_id,
        revision=directive.revision,
        occurrence=(directive.run_count if occurrence is None
                    else occurrence),
        step_index=index)
    return None if row is None else row["state"]


def _executor(db, sender, *, now=NOW):
    return md.build_tool_executor(
        FakeRouter(), None, sender=sender, db=db,
        now_fn=lambda: now)


class _Crash(BaseException):
    """Simulated process death that must escape the executor."""


# ---------------------------------------------------------------------------
# no arbitrary count cap / no silent truncation
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("count", [21, 50, 200])
async def test_plan_above_old_cap_is_accepted_verbatim(db, count):
    grant = await _issue(db)
    parts = _parts(count)
    created = await _create(
        db, grant, steps=[{"action": "deliver", "text": parts}])
    assert created.ok, created.reason_code
    assert created.directive.steps[0]["text"] == parts


@pytest.mark.asyncio
@pytest.mark.parametrize("count", [50, 200])
async def test_sequence_delivers_every_part_in_order(db, count):
    grant = await _issue(db)
    parts = _parts(count)
    created = await _create(
        db, grant, steps=[{"action": "deliver", "text": parts}])
    assert created.ok, created.reason_code
    sender = FakeSender()
    result = await md.DirectiveRunner(
        db, executor=_executor(db, sender), worker_id="full").run_once(
            now=NOW)
    assert result.ok, result.reason_code
    assert [text for _chat, text, _reply in sender.sent] == parts
    final = await md.get_directive(db, created.directive.directive_id)
    assert final.state == md.STATE_COMPLETED
    row = await md.get_step(
        db, final.directive_id, revision=final.revision, occurrence=0,
        step_index=0)
    assert row["state"] == md.STEP_DONE
    assert len(row["result"]["message_ids"]) == count
    assert [part["index"] for part in row["result"]["parts"]] == list(
        range(count))
    assert all(part["sent"] == 1 for part in row["result"]["parts"])


@pytest.mark.asyncio
async def test_source_text_is_not_truncated(db):
    grant = await _issue(db)
    text = "и" * 9000
    result = await md.create_directive(
        db, owner_user_id=USER, chat_id=CHAT,
        steps=[{"action": "deliver", "text": "ok"}],
        trigger={"kind": "at", "at": NOW - 10},
        grant_id=grant.grant_id, grant_generation=grant.generation,
        source_text=text, now=NOW)
    assert result.ok, result.reason_code
    assert result.directive.source_text == text


@pytest.mark.asyncio
async def test_overlong_part_is_split_and_sequence_continues(db):
    grant = await _issue(db)
    long_text = " ".join(f"word{index}" for index in range(1500))
    assert len(long_text) > md.TELEGRAM_MESSAGE_LIMIT
    created = await _create(
        db, grant,
        steps=[{"action": "deliver", "text": [long_text, "tail"]}])
    assert created.ok, created.reason_code
    # The plan keeps the full text (no 4000-char write-time truncation).
    assert created.directive.steps[0]["text"][0] == long_text
    sender = FakeSender()
    result = await md.DirectiveRunner(
        db, executor=_executor(db, sender), worker_id="split").run_once(
            now=NOW)
    assert result.ok, result.reason_code
    sent = [text for _chat, text, _reply in sender.sent]
    assert sent[-1] == "tail"
    assert len(sent) > 2
    assert all(len(text) <= md.TELEGRAM_MESSAGE_LIMIT for text in sent)
    # Splitting preserves content; only boundary whitespace is normalised.
    joined = " ".join(sent[:-1]).split()
    assert joined == long_text.split()


@pytest.mark.asyncio
async def test_direct_answer_separate_parts_are_not_capped():
    answer = "\n".join(f"line {index}" for index in range(50))
    parts = dcs._separate_answer_parts(answer)
    assert len(parts) == 50


# ---------------------------------------------------------------------------
# restart mid-sequence: durable per-part position, no duplicate
# ---------------------------------------------------------------------------

async def _prime_partial_attempt(db, directive, grant, stop_after,
                                 crash_point="confirmed"):
    """Run the real executor directly until ``stop_after`` sends.

    The planner/runner pre-step durable state is created exactly as the
    runner does it, then the executor is driven with a checkpoint wrapper that
    raises ``_Crash`` at the requested durable point, leaving the step
    ``running`` with a real cursor:
    * ``confirmed`` — after the confirmed write (safe resume point);
    * ``inflight`` — after the pre-send intent (the send may or may not have
      happened; must never be repeated).
    """
    claims = await md.claim_due(db, now=NOW, worker_id="dead", limit=1)
    assert claims and claims[0]["directive_id"] == directive.directive_id
    directive = await md.get_directive(db, directive.directive_id)
    occurrence = directive.run_count
    action_key = "md1:%s:%s:%s:%s" % (
        directive.directive_id, directive.revision, occurrence, 0)
    action_ref = "md1-%s-%s-%s" % (directive.directive_id, occurrence, 0)
    await grants.register_managed_action(
        db, action_ref=action_ref, grant_id=grant.grant_id,
        scope_key=directive.scope_key,
        generation=directive.grant_generation, now=NOW)
    await grants.mark_managed_action_running(db, action_ref, now=NOW)
    consumed = await grants.consume_for_action(
        db, grant.grant_id, action_key, now=NOW)
    assert consumed.ok and not consumed.already_consumed
    claimed, reason, _ = await md.claim_step(
        db, directive_id=directive.directive_id,
        expected_generation=directive.generation,
        expected_revision=directive.revision, occurrence=occurrence,
        step_index=0, action_key=action_key, worker_id="dead",
        lease_seconds=30, now=NOW)
    assert claimed, reason

    async def checkpoint(payload):
        ok = await md._write_step_progress(
            db, directive_id=directive.directive_id,
            expected_generation=directive.generation,
            expected_revision=directive.revision,
            occurrence=occurrence, step_index=0, worker_id="dead",
            lease_seconds=30, payload=payload, now=NOW)
        progress = payload.get("delivery") or {}
        if ok and crash_point == "confirmed" \
                and progress.get("cursor") == stop_after \
                and progress.get("in_flight") is None:
            raise _Crash()
        if ok and crash_point == "inflight" \
                and progress.get("cursor") == stop_after \
                and progress.get("in_flight") == stop_after:
            raise _Crash()
        return ok

    ctx = md.DirectiveStepContext(
        directive_id=directive.directive_id, revision=directive.revision,
        occurrence=occurrence, step_index=0, scope_key=directive.scope_key,
        chat_id=directive.chat_id, owner_user_id=directive.owner_user_id,
        grant_id=directive.grant_id, action_key=action_key,
        action_ref=action_ref, targets=dict(directive.targets),
        source_text=directive.source_text, now=NOW,
        grant_generation=directive.grant_generation,
        directive_generation=directive.generation,
        directive_revision=directive.revision,
        expires_at=directive.expires_at,
        expires_grace_seconds=md._interval_expiry_grace(directive),
        checkpoint=checkpoint)
    sender = FakeSender()
    with pytest.raises(_Crash):
        await _executor(db, sender)(directive.steps[0], ctx)
    assert len(sender.sent) == stop_after
    return directive, sender


@pytest.mark.asyncio
async def test_restart_mid_sequence_resumes_without_duplicate(db):
    grant = await _issue(db)
    parts = _parts(10)
    created = await _create(
        db, grant, steps=[{"action": "deliver", "text": parts}])
    assert created.ok, created.reason_code
    directive, first_sender = await _prime_partial_attempt(
        db, created.directive, grant, stop_after=4)
    assert [text for _c, text, _r in first_sender.sent] == parts[:4]

    resumed_sender = FakeSender()
    result = await md.DirectiveRunner(
        db, executor=_executor(db, resumed_sender, now=NOW + 31),
        worker_id="resume").run_once(now=NOW + 31)
    assert result.ok, result.reason_code
    assert [text for _c, text, _r in resumed_sender.sent] == parts[4:]
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_COMPLETED
    row = await md.get_step(
        db, final.directive_id, revision=final.revision, occurrence=0,
        step_index=0)
    assert row["state"] == md.STEP_DONE
    assert len(row["result"]["message_ids"]) == len(parts)
    # No part was sent twice across the "process restart".
    assert [text for _c, text, _r in first_sender.sent] + [
        text for _c, text, _r in resumed_sender.sent] == parts


@pytest.mark.asyncio
async def test_restart_after_unconfirmed_send_is_unknown_not_duplicated(db):
    grant = await _issue(db)
    parts = _parts(10)
    created = await _create(
        db, grant, steps=[{"action": "deliver", "text": parts}])
    assert created.ok, created.reason_code
    directive, first_sender = await _prime_partial_attempt(
        db, created.directive, grant, stop_after=4, crash_point="inflight")
    assert [text for _c, text, _r in first_sender.sent] == parts[:4]

    resumed_sender = FakeSender()
    result = await md.DirectiveRunner(
        db, executor=_executor(db, resumed_sender, now=NOW + 31),
        worker_id="resume-unknown").run_once(now=NOW + 31)
    # The send at the crash point is ambiguous: it is never re-sent. The step
    # resolves as an honest unknown, so the order keeps its refund-attention
    # path rather than looking cleanly failed.
    assert resumed_sender.sent == []
    assert result.state == md.STATE_FAILED
    final = await md.get_directive(db, directive.directive_id)
    assert final.state == md.STATE_FAILED
    assert md.outcome_unknown(final) is True
    assert await _step_state(db, final) == md.STEP_UNKNOWN
    assert [text for _c, text, _r in first_sender.sent] == parts[:4]


# ---------------------------------------------------------------------------
# cancellation / emergency stop / failure
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_cancel_between_parts_stops_cleanly(db):
    grant = await _issue(db)
    parts = _parts(50)
    created = await _create(
        db, grant, steps=[{"action": "deliver", "text": parts}])
    sender = FakeSender()
    sent: list[str] = []

    class CancellingSender:
        async def __call__(self, chat_id, text, reply_to):
            sent.append(text)
            if len(sent) == 2:
                await md.cancel_directive(
                    db, created.directive.directive_id,
                    actor_source="test", reason="owner_cancel", now=NOW)
            return 10000 + len(sent)

    result = await md.DirectiveRunner(
        db, executor=_executor(db, CancellingSender()), worker_id="cancel"
    ).run_once(now=NOW)
    assert sent == parts[:2]
    assert result.state == md.STATE_CANCELLED
    final = await md.get_directive(db, created.directive.directive_id)
    assert final.state == md.STATE_CANCELLED
    assert await _step_state(db, final) == md.STEP_SKIPPED
    # Nothing else is claimable/executable after the cancel.
    idle = await md.DirectiveRunner(
        db, executor=_executor(db, sender), worker_id="idle").run_once(
            now=NOW + 1)
    assert idle.reason_code == md.REASON_DIRECTIVE_NO_DUE
    assert sender.sent == []


@pytest.mark.asyncio
async def test_emergency_stop_before_run_blocks_delivery(db):
    grant = await _issue(db)
    created = await _create(
        db, grant, steps=[{"action": "deliver", "text": _parts(50)}])
    stop = await grants.engage_emergency_stop(
        db, scope_key=grants.scope_key_for(CHAT), admin_verified=True,
        reason="test-stop", now=NOW)
    assert stop.stopped
    sender = FakeSender()
    result = await md.DirectiveRunner(
        db, executor=_executor(db, sender), worker_id="stopped").run_once(
            now=NOW)
    assert result.blocked
    assert sender.sent == []
    final = await md.get_directive(db, created.directive.directive_id)
    assert final.state == md.STATE_STOPPED


@pytest.mark.asyncio
async def test_failed_part_is_honest_unknown_with_refund_path(tmp_path):
    stack = await Stack(tmp_path, values=settings_values(task=100)).init()
    parts = _parts(10)
    plan = {"steps": [{"action": "deliver", "text": parts}],
            "trigger": {"kind": "at", "at": NOW_TS + 60},
            "limits": {"max_runs": 1}}
    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "partial", "plan": plan},
        duration=3600)
    from services.shop_execution import (
        ShopEffectRegistry, ShopOrderExecuteWorker)
    from services.shop_runtime import TaskJobExecutionQueue

    queue = TaskJobExecutionQueue(stack.db, stack.grants)
    effects = ShopEffectRegistry()
    effects.register(ProductKey.TASK,
                     TaskEffect(db=stack.db, now_fn=lambda: SHOP_NOW).handler)
    worker = ShopOrderExecuteWorker(
        store=stack.store, orders=stack.orders, grants=stack.grants,
        effects=effects, db=stack.db, now_fn=lambda: SHOP_NOW)
    sent: list[str] = []

    class FailThird:
        async def __call__(self, chat_id, text, reply_to):
            sent.append(text)
            if len(sent) == 3:
                return None
            return 9000 + len(sent)

    executor = md.build_tool_executor(
        FakeRouter(), None, sender=FailThird(), db=stack.db,
        now_fn=lambda: NOW_TS)
    runner = md.DirectiveRunner(
        stack.db, executor=executor, worker_id="partial",
        settlement=worker.settle_directive)
    try:
        await queue.enqueue(stack.store.get(order.order_id), grant)
        await worker.tick()
        await runner.run_due(now=NOW_TS + 61)
        assert sent == parts[:3]
        (directive,) = await md.list_by_order(stack.db, order.order_id)
        assert md.outcome_unknown(directive) is True
        failed = stack.store.get(order.order_id)
        assert failed.status is OrderStatus.FAILED
        assert failed.financial_state is FinancialState.REFUND_ATTENTION
        assert failed.refund is not None
        assert failed.refund.status == "attention"
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


# ---------------------------------------------------------------------------
# permission/volume path is the existing grant + plan, not a silent cap
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_mass_plan_requires_the_existing_grant_authority(db):
    parts = _parts(200)
    result = await md.create_directive(
        db, owner_user_id=USER, chat_id=CHAT,
        steps=[{"action": "deliver", "text": parts}],
        trigger={"kind": "at", "at": NOW - 10},
        grant_id="missing-grant", now=NOW)
    assert not result.ok
    assert result.reason_code == md.REASON_DIRECTIVE_GRANT_INVALID


@pytest.mark.asyncio
async def test_shop_preview_discloses_planned_message_volume(tmp_path):
    from services.shop_task_effect import preview as task_preview

    stack = await Stack(tmp_path, values=settings_values(task=100)).init()
    parts = _parts(50)
    plan = {"steps": [{"action": "deliver", "text": parts}],
            "trigger": {"kind": "at", "at": NOW_TS + 60},
            "limits": {"max_runs": 1}}
    try:
        order, _grant = await stack.order(
            ProductKey.TASK, target={"text": "volume", "plan": plan},
            duration=3600)
        view = task_preview(order, plan)
        assert view["message_count"] == 50
        single = dict(plan, steps=[{"action": "deliver", "text": "one"}])
        assert "message_count" not in task_preview(order, single)
    finally:
        await stack.db.close()
        stack.store.close()


def test_compiler_keeps_a_large_deliver_list():
    parts = _parts(200)
    plan = planner.parse_plan(
        {"steps": [{"action": "deliver", "text": parts}],
         "trigger": {"kind": "at", "at": NOW_TS + 60},
         "limits": {"max_runs": 1}},
        allowed_tools=set(), now=NOW_TS)
    assert plan is not None
    assert plan["steps"][0]["text"] == parts


# ---------------------------------------------------------------------------
# merge follow-ups (review-delivery-full-sequence F-1 / F-3)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_partial_delivery_result_never_claims_full_delivery(db):
    """A partial batch stores delivered/ok False (F-1), not a tautology."""
    grant = await _issue(db)
    parts = _parts(3)
    created = await _create(
        db, grant, steps=[{"action": "deliver", "text": parts}])
    sent: list[str] = []

    class FailSecond:
        async def __call__(self, chat_id, text, reply_to):
            sent.append(text)
            if len(sent) == 2:
                return None
            return 20000 + len(sent)

    result = await md.DirectiveRunner(
        db, executor=_executor(db, FailSecond()),
        worker_id="partial-result").run_once(now=NOW)
    assert result.state == md.STATE_FAILED
    directive = await md.get_directive(db, created.directive.directive_id)
    assert md.outcome_unknown(directive) is True
    row = await md.get_step(
        db, directive.directive_id, revision=directive.revision,
        occurrence=0, step_index=0)
    stored = row["result"]
    assert stored["delivered"] is False
    assert stored["ok"] is False
    assert stored["delivered_count"] == 1
    assert stored["count"] == 3
    assert [part["sent"] for part in stored["parts"]] == [1, 0, 0]


@pytest.mark.asyncio
async def test_step_live_gate_is_handed_to_the_platform_sender(db):
    """Every unit is sent through the gate-aware sender (F-3 plumbing)."""
    grant = await _issue(db)
    parts = _parts(2)
    created = await _create(
        db, grant, steps=[{"action": "deliver", "text": parts}])
    seen: list[tuple[str, object]] = []

    class GatedSender:
        def with_live_gate(self, gate):
            async def _send(chat_id, text, reply_to):
                seen.append((text, gate))
                return 30000 + len(seen)

            return _send

        async def __call__(self, chat_id, text, reply_to):
            seen.append((text, None))
            return 29999

    result = await md.DirectiveRunner(
        db, executor=_executor(db, GatedSender()),
        worker_id="gated").run_once(now=NOW)
    assert result.ok, result.reason_code
    assert [text for text, _gate in seen] == parts
    assert all(gate is not None for _text, gate in seen)
    final = await md.get_directive(db, created.directive.directive_id)
    assert final.state == md.STATE_COMPLETED
