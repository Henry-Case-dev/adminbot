"""P0 corrective 2.58.385: continuations are bound to one checkout/order.

Reproduces the owner-audit defects and verifies the general contracts:
concrete order/session binding (never chat+buyer), orphan isolation, atomic
claim, duplicate-confirmation idempotency, restart safety, cancellation,
cross-chat isolation, standard tool-result parsing, delivery confirmation,
waiting for a dependent fact, required-step failure and independent free
steps.  The last two tests walk the real user paths: the shop service tool
creating the checkout and the moderation lifecycle completing an order.
"""
from __future__ import annotations

import asyncio
import json

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import pytest_asyncio

from services import action_continuations as ac
from services import hot_config as hot
from services import shop_checkout_claim as checkout_claim
from services.database import DatabaseService


CHAT = -1005778012842
OTHER_CHAT = -1009999999999
BUYER = 7001


class RecordingRouter:
    def __init__(self, outputs=None, hooks=None):
        self.calls: list = []
        self.outputs = dict(outputs or {})
        self.hooks = hooks or {}

    async def dispatch(self, name, arguments, context):
        step = str(getattr(context, "current_plan_step", "") or "")
        self.calls.append({"tool": name, "arguments": dict(arguments),
                           "chat_id": context.chat_id,
                           "user_id": context.user_id, "step": step})
        hook = self.hooks.get(step)
        if hook is not None:
            await hook(name, arguments, context, self)
        if step in self.outputs:
            output = self.outputs[step]
            return output(name, arguments, context, self) \
                if callable(output) else output
        return json.dumps({"status": "success", "message_id": 500 + len(self.calls),
                           "chat_id": context.chat_id})


def _bound(cid, *, order_intent="order-A", checkout_id="checkout-A",
           text="после A", **kwargs):
    return {
        "chat_id": CHAT, "user_id": BUYER,
        "checkout_kind": "intake", "checkout_id": checkout_id,
        "order_intent_id": order_intent, "checkout_chat_id": CHAT,
        "checkout_revision": 1, "checkout_action": "mute",
        "remaining_steps": [{"step_id": "after", "tool": "send_message",
                             "arguments": {"text": text}}],
        **kwargs,
    }


@pytest_asyncio.fixture()
async def cont_db(tmp_path):
    db = DatabaseService(str(tmp_path / "continuations.sqlite"))
    await db.initialize()
    try:
        yield db
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_two_orders_same_buyer_never_mix_and_orphans_never_adopt(
        cont_db):
    db = cont_db
    a = await ac.register_continuation(
        db, **_bound("a", order_intent="order-A", checkout_id="sess-A",
                     text="после A"), now=100)
    b = await ac.register_continuation(
        db, **_bound("b", order_intent="order-B", checkout_id="sess-B",
                     text="после B"), now=101)
    orphan = await ac.register_continuation(
        db, chat_id=CHAT, user_id=BUYER,
        remaining_steps=[{"step_id": "after", "tool": "send_message",
                          "arguments": {"text": "orphan"}}], now=102)
    assert a and b and orphan
    router = RecordingRouter()
    outcomes = await ac.resume_for_target(
        db, chat_id=CHAT, user_id=BUYER, router=router,
        order_id="order-A",
        action_result={"status": "success", "order_id": "order-A",
                       "ref": "vote:A"}, now=110)
    assert [c["arguments"]["text"] for c in router.calls] == ["после A"]
    states = {o["continuation_id"]: o["state"] for o in outcomes}
    assert states[a] == "done"
    assert b not in states
    assert await ac.list_waiting(db, chat_id=CHAT, user_id=BUYER,
                                 order_id="order-B")
    # The old orphan row is never adopted by the nearest concrete order.
    assert orphan not in states
    rows = await db.db.execute(
        "SELECT continuation_id, state FROM action_goal_continuations")
    row_states = {str(r[0]): str(r[1]) for r in await rows.fetchall()}
    assert row_states[orphan] == "waiting"
    # Duplicate confirmation is idempotent: no second dispatch.
    again = await ac.resume_for_target(
        db, chat_id=CHAT, user_id=BUYER, router=router,
        order_id="order-A",
        action_result={"status": "success", "order_id": "order-A",
                       "ref": "vote:A"}, now=111)
    assert len(router.calls) == 1
    assert again and again[0]["state"] == "done" and again[0]["duplicate"]
    # Order B still runs its own text.
    outcomes_b = await ac.resume_for_target(
        db, chat_id=CHAT, user_id=BUYER, router=router,
        order_id="order-B",
        action_result={"status": "success", "order_id": "order-B",
                       "ref": "vote:B"}, now=112)
    assert [c["arguments"]["text"] for c in router.calls] == [
        "после A", "после B"]
    assert {o["continuation_id"]: o["state"] for o in outcomes_b}[b] == "done"


@pytest.mark.asyncio
async def test_step_result_parsing_and_delivery_confirmation_not_done(
        cont_db):
    db = cont_db
    json_err = await ac.register_continuation(
        db, **_bound("je", order_intent="order-J", checkout_id="sess-J",
                     text="после J"), now=100)
    str_err = await ac.register_continuation(
        db, **_bound("se", order_intent="order-S", checkout_id="sess-S",
                     text="после S"), now=101)
    no_delivery = await ac.register_continuation(
        db, **_bound("nd", order_intent="order-N", checkout_id="sess-N",
                     text="после N"), now=102)
    ok_delivery = await ac.register_continuation(
        db, **_bound("ok", order_intent="order-O", checkout_id="sess-O",
                     text="после O"), now=103)
    r_json = RecordingRouter(outputs={
        "after": json.dumps({"status": "error",
                             "reason": "delivery_failed"})})
    o1 = await ac.resume_for_target(
        db, chat_id=CHAT, user_id=BUYER, router=r_json, order_id="order-J",
        action_result={"status": "success", "order_id": "order-J"},
        now=110)
    assert o1[0]["continuation_id"] == json_err
    assert o1[0]["state"] == "failed"
    assert o1[0]["executed"][0]["ok"] is False
    r_str = RecordingRouter(outputs={
        "after": "ОШИБКА send_message: boom"})
    o2 = await ac.resume_for_target(
        db, chat_id=CHAT, user_id=BUYER, router=r_str, order_id="order-S",
        action_result={"status": "success", "order_id": "order-S"},
        now=111)
    assert o2[0]["continuation_id"] == str_err
    assert o2[0]["state"] == "failed"
    assert o2[0]["executed"][0]["ok"] is False
    r_unconfirmed = RecordingRouter(outputs={
        "after": json.dumps({"status": "success", "message_id": None})})
    o3 = await ac.resume_for_target(
        db, chat_id=CHAT, user_id=BUYER, router=r_unconfirmed,
        order_id="order-N",
        action_result={"status": "success", "order_id": "order-N"},
        now=112)
    assert o3[0]["continuation_id"] == no_delivery
    assert o3[0]["state"] == "failed"
    assert o3[0]["executed"][0]["reason"] == "delivery_unconfirmed"
    r_ok = RecordingRouter(outputs={
        "after": json.dumps({"status": "success", "message_id": 900})})
    o4 = await ac.resume_for_target(
        db, chat_id=CHAT, user_id=BUYER, router=r_ok, order_id="order-O",
        action_result={"status": "success", "order_id": "order-O"},
        now=113)
    assert o4[0]["continuation_id"] == ok_delivery
    assert o4[0]["state"] == "done"


@pytest.mark.asyncio
async def test_atomic_claim_and_restart_after_first_external_action(cont_db):
    db = cont_db
    cid = await ac.register_continuation(
        db, **_bound("claim", order_intent="order-C", checkout_id="sess-C",
                     text="после C"), now=100)
    started = asyncio.Event()
    release = asyncio.Event()

    async def gate(name, arguments, context, router):
        started.set()
        await release.wait()

    router1 = RecordingRouter(hooks={"after": gate})
    task1 = asyncio.create_task(ac.resume_for_target(
        db, chat_id=CHAT, user_id=BUYER, router=router1,
        order_id="order-C",
        action_result={"status": "success", "order_id": "order-C"},
        now=110))
    await asyncio.wait_for(started.wait(), timeout=2)
    # A concurrent confirmation for the same order sees the live claim and
    # does not dispatch the step a second time.
    second = await ac.resume_for_target(
        db, chat_id=CHAT, user_id=BUYER, router=router1,
        order_id="order-C",
        action_result={"status": "success", "order_id": "order-C"},
        now=111)
    assert second == []
    release.set()
    outcomes = await task1
    assert len(router1.calls) == 1
    assert outcomes[0]["continuation_id"] == cid
    assert outcomes[0]["state"] == "done"

    # Restart after the first external action: the completed first step is
    # durable progress and must never be repeated.
    restart_cid = await ac.register_continuation(
        db, chat_id=CHAT, user_id=BUYER, checkout_kind="intake",
        checkout_id="sess-R", order_intent_id="order-R",
        checkout_chat_id=CHAT,
        remaining_steps=[
            {"step_id": "first", "tool": "send_message",
             "arguments": {"text": "первый"}},
            {"step_id": "second", "tool": "send_message",
             "arguments": {"text": "второй"}, "depends_on": ["first"]},
        ], now=120)
    calls = []

    async def crash_on_second(name, arguments, context, router):
        if str(getattr(context, "current_plan_step", "")) == "second":
            raise asyncio.CancelledError()

    router2 = RecordingRouter(hooks={"second": crash_on_second})
    with pytest.raises(asyncio.CancelledError):
        await ac.resume_for_target(
            db, chat_id=CHAT, user_id=BUYER, router=router2,
            order_id="order-R",
            action_result={"status": "success", "order_id": "order-R"},
            now=121)
    # The first step persisted before the interruption: only the second one
    # remains; its external outcome is unknown, so recovery fails closed
    # instead of blindly resending it.
    cursor = await db.db.execute(
        "SELECT state, remaining_json, executed_json FROM "
        "action_goal_continuations WHERE continuation_id=?", (restart_cid,))
    row = await cursor.fetchone()
    assert json.loads(row[1]) == [{"step_id": "second", "tool": "send_message",
                                   "arguments": {"text": "второй"},
                                   "depends_on": ["first"]}]
    assert [e["step"] for e in json.loads(row[2])] == ["first"]
    assert [c["step"] for c in router2.calls] == ["first", "second"]
    router3 = RecordingRouter()
    recovered = await ac.resume_for_target(
        db, chat_id=CHAT, user_id=BUYER, router=router3,
        order_id="order-R",
        action_result={"status": "success", "order_id": "order-R"},
        now=122)
    assert recovered[0]["state"] == "failed"
    assert recovered[0]["reason"] == "interrupted_after_effect"
    assert router3.calls == []
    # First action was executed exactly once across the restart.
    assert [c["step"] for c in router2.calls].count("first") == 1


@pytest.mark.asyncio
async def test_action_failure_blocks_dependent_and_preserves_independent(
        cont_db):
    db = cont_db
    cid = await ac.register_continuation(
        db, chat_id=CHAT, user_id=BUYER, checkout_kind="intake",
        checkout_id="sess-F", order_intent_id="order-F",
        checkout_chat_id=CHAT,
        remaining_steps=[
            {"step_id": "free", "tool": "send_message",
             "arguments": {"text": "независимый"}},
            {"step_id": "dep", "tool": "send_message",
             "arguments": {"text": "зависимый"}, "depends_on": ["action"]},
        ], now=100)
    router = RecordingRouter()
    outcomes = await ac.resume_for_target(
        db, chat_id=CHAT, user_id=BUYER, router=router, order_id="order-F",
        action_result={"status": "error", "reason": "delivery_failed"},
        now=110)
    assert [c["arguments"]["text"] for c in router.calls] == [
        "независимый"]
    by_id = {o["continuation_id"]: o for o in outcomes}
    assert by_id[cid]["state"] == "failed"
    executed = {e["step"]: e for e in by_id[cid]["executed"]}
    assert executed["free"]["ok"] is True
    assert executed["dep"]["ok"] is False


@pytest.mark.asyncio
async def test_dependent_publication_waits_for_required_fact(cont_db):
    db = cont_db
    cid = await ac.register_continuation(
        db, chat_id=CHAT, user_id=BUYER, checkout_kind="intake",
        checkout_id="sess-P", order_intent_id="order-P",
        checkout_chat_id=CHAT,
        remaining_steps=[{
            "step_id": "publish", "tool": "send_message",
            "arguments": {"text": "черновик"},
            "bind": {"text": {"from_step": "action", "output": "text"}},
        }], now=100)
    router = RecordingRouter()
    outcomes = await ac.resume_for_target(
        db, chat_id=CHAT, user_id=BUYER, router=router, order_id="order-P",
        action_result={"status": "success"},
        now=110)
    assert outcomes[0]["continuation_id"] == cid
    assert outcomes[0]["state"] == "waiting"
    assert router.calls == []
    outcomes2 = await ac.resume_for_target(
        db, chat_id=CHAT, user_id=BUYER, router=router, order_id="order-P",
        action_result={"status": "success", "text": "итог голосования"},
        now=111)
    assert outcomes2[0]["state"] == "done"
    assert [c["arguments"]["text"] for c in router.calls] == [
        "итог голосования"]


@pytest.mark.asyncio
async def test_cross_chat_resume_isolated_and_cancellation_stops_dispatch(
        cont_db):
    db = cont_db
    source, target = -1001, -1002
    cid = await ac.register_continuation(
        db, chat_id=source, user_id=7, checkout_kind="intake",
        checkout_id="sess-X", order_intent_id="order-X",
        checkout_chat_id=target, target_chat_id=target,
        source_chat_id=source, remaining_steps=[
            {"step_id": "after", "tool": "send_message",
             "arguments": {"text": "в источник"}}], now=100)
    router = RecordingRouter()
    # Wrong chat (source or unrelated) cannot resume this order's continuation.
    assert await ac.resume_for_target(
        db, chat_id=source, user_id=7, router=router, order_id="order-X",
        action_result={"status": "success", "order_id": "order-X"},
        now=110) == []
    assert await ac.resume_for_target(
        db, chat_id=-9999, user_id=7, router=router, order_id="order-X",
        action_result={"status": "success", "order_id": "order-X"},
        now=111) == []
    assert router.calls == []
    # Completion in the order/checkout chat resumes the source-chat context.
    outcomes = await ac.resume_for_target(
        db, chat_id=target, user_id=7, router=router, order_id="order-X",
        action_result={"status": "success", "order_id": "order-X"},
        now=112)
    assert outcomes[0]["continuation_id"] == cid
    assert outcomes[0]["state"] == "done"
    assert router.calls and router.calls[0]["chat_id"] == source
    # A checkout cancellation cancels the waiting continuation explicitly.
    other = await ac.register_continuation(
        db, chat_id=source, user_id=7, checkout_kind="intake",
        checkout_id="sess-Y", order_intent_id="order-Y",
        checkout_chat_id=target, remaining_steps=[
            {"step_id": "after", "tool": "send_message",
             "arguments": {"text": "не должно"}}], now=120)
    cancelled = await ac.cancel_for_checkout(
        db, checkout_id="sess-Y", reason="checkout_cancelled", now=121)
    assert cancelled == 1
    router2 = RecordingRouter()
    result = await ac.resume_for_target(
        db, chat_id=target, user_id=7, router=router2, order_id="order-Y",
        action_result={"status": "success", "order_id": "order-Y"},
        now=122)
    assert result and result[0]["continuation_id"] == other
    assert result[0]["state"] == "cancelled"
    assert router2.calls == []


@pytest.mark.asyncio
async def test_action_cancellation_and_refusal_do_not_dispatch(cont_db):
    db = cont_db
    c1 = await ac.register_continuation(
        db, **_bound("c1", order_intent="order-C1", checkout_id="sess-C1",
                     text="после C1"), now=100)
    c2 = await ac.register_continuation(
        db, **_bound("c2", order_intent="order-C2", checkout_id="sess-C2",
                     text="после C2"), now=101)
    router = RecordingRouter()
    out1 = await ac.resume_for_target(
        db, chat_id=CHAT, user_id=BUYER, router=router, order_id="order-C1",
        action_result={"status": "cancelled", "reason": "user_cancelled"},
        now=110)
    out2 = await ac.resume_for_target(
        db, chat_id=CHAT, user_id=BUYER, router=router, order_id="order-C2",
        action_result={"status": "refused", "reason": "checkout_refused"},
        now=111)
    assert out1[0]["continuation_id"] == c1
    assert out1[0]["state"] == "cancelled"
    assert out2[0]["continuation_id"] == c2
    assert out2[0]["state"] == "cancelled"
    assert router.calls == []


@pytest.mark.asyncio
async def test_real_shop_request_binds_checkout_and_resumes_only_its_order(
        tmp_path, monkeypatch):
    from handlers import shop_panel as panel_handler
    from handlers import shop_votes as shop_votes_handler
    from services import shop_panel as panel
    from services.tool_router import ToolContext, ToolDeps, ToolRouter
    from tests.test_shop_moderation_intake import (
        CHAT as SHOP_CHAT, BUYER as SHOP_BUYER, _close, _stack,
    )

    class _GateCache:
        def get(self, key, default=None):
            return default

        async def get_chat_params(self, chat_id):
            return {}

    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    stack = _stack(tmp_path, price=0)
    db = DatabaseService(str(tmp_path / "continuations-real.sqlite"))
    await db.initialize()
    try:
        sent, edited = [], []

        async def _send_message(**kwargs):
            sent.append(dict(kwargs))
            return SimpleNamespace(message_id=3000 + len(sent))

        async def _edit_message_text(**kwargs):
            edited.append(dict(kwargs))
            return True

        stack.bot.send_message = _send_message
        stack.bot.edit_message_text = _edit_message_text
        panel_handler.setup_shop_panel(stack.service)
        shop_votes_handler.setup_shop_votes(intake=stack.intake,
                                            lifecycle=None)
        monkeypatch.setattr(hot, "_cache", _GateCache())
        router = ToolRouter(ToolDeps(search=MagicMock(), memory=MagicMock(),
                                     db=db))
        ctx = ToolContext(
            SHOP_CHAT,
            "Бот, предложи сделать тебя добрее и ироничнее на голосование",
            bot=stack.bot, user_id=SHOP_BUYER)
        ctx.remaining_plan_steps = [
            {"step_id": "after", "tool": "send_message",
             "arguments": {"text": "после подтверждения"}}]
        out = json.loads(await router.dispatch(
            "shop_service_request",
            {"service_id": "personality_vote",
             "description": "добрее и ироничнее"}, ctx))
        assert out["status"] == "handled", out
        assert out["continuation_id"]
        session = panel_handler._sessions.get(SHOP_CHAT, SHOP_BUYER)
        assert session is not None and session.intake_session_id
        expected_order_id = checkout_claim.order_id_intake(
            session.intake_session_id)
        cursor = await db.db.execute(
            "SELECT checkout_id, order_intent_id, checkout_chat_id, "
            "order_id, checkout_kind, state FROM action_goal_continuations "
            "WHERE continuation_id=?", (out["continuation_id"],))
        row = await cursor.fetchone()
        assert row[0] == session.intake_session_id
        assert row[1] == expected_order_id
        assert int(row[2]) == SHOP_CHAT
        assert row[3] == ""
        assert row[4] == "intake"
        assert row[5] == "waiting"
        # An unrelated order id cannot adopt this continuation.
        recorder = RecordingRouter()
        assert await ac.resume_for_target(
            db, chat_id=SHOP_CHAT, user_id=SHOP_BUYER, router=recorder,
            order_id="some-other-order",
            action_result={"status": "success", "order_id": "some-other-order"},
            now=200) == []
        assert recorder.calls == []
        # The concrete order/intent resumes it and binds the actual order id.
        outcomes = await ac.resume_for_target(
            db, chat_id=SHOP_CHAT, user_id=SHOP_BUYER, router=recorder,
            order_id=expected_order_id,
            order_checkout_id=session.intake_session_id,
            action_result={"status": "success",
                           "order_id": expected_order_id,
                           "ref": "vote:1"}, now=201)
        assert outcomes and outcomes[0]["state"] == "done"
        assert [c["arguments"]["text"] for c in recorder.calls] == [
            "после подтверждения"]
        cursor = await db.db.execute(
            "SELECT order_id, state FROM action_goal_continuations "
            "WHERE continuation_id=?", (out["continuation_id"],))
        bound = await cursor.fetchone()
        assert bound[0] == expected_order_id and bound[1] == "done"
    finally:
        await db.close()
        panel_handler._panel_service = None
        panel_handler._sessions = panel.SessionStore()
        panel_handler.reset_shop_panel_state()
        shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
        _close(stack)


@pytest.mark.asyncio
async def test_real_moderation_completion_binds_order_and_dispatches_once(
        tmp_path, monkeypatch):
    from handlers import direct_chat as direct_chat_handler
    from services import shop_grants
    from services.shop_vote_lifecycle import (
        ActionGrantsVotePort, ShopVoteLifecycle,
    )
    from tests.test_moderation_production_fix import (
        BUYER as MOD_BUYER, CHAT as MOD_CHAT, NOW as MOD_NOW,
        OrdersAdapter, StatefulBot, _make_vote,
    )
    from services.shop_store import SQLiteShopStore
    from services.shop_votes import ShopVoteStore

    path = str(tmp_path / "moderation-continuation.db")
    db = DatabaseService(path)
    await db.initialize()
    shop_grants.install_shop_capabilities()
    store = SQLiteShopStore(path)
    vote_store = ShopVoteStore(path)
    bot = StatefulBot()
    lifecycle = ShopVoteLifecycle(
        store=vote_store, orders=OrdersAdapter(store), bot=bot,
        grants=ActionGrantsVotePort(db), db=db,
        now_fn=lambda: MOD_NOW)
    recorder = RecordingRouter(outputs={
        "after": json.dumps({"status": "success",
                             "message_id": 777,
                             "chat_id": MOD_CHAT})})
    previous_service = getattr(direct_chat_handler, "_service", None)
    try:
        bot.seed_member()
        order, vote = await _make_vote(
            SimpleNamespace(db=db, store=store, vote_store=vote_store,
                            bot=bot, lifecycle=lifecycle),
            vote_id="cont-life", capability="mute", duration=3600)
        proposal_ref = str(order.quote.terms["params"]["proposal_ref"])
        cid = await ac.register_continuation(
            db, chat_id=MOD_CHAT, user_id=MOD_BUYER,
            checkout_kind="intake", checkout_id=proposal_ref,
            order_intent_id="other-generation-intent",
            checkout_chat_id=MOD_CHAT,
            remaining_steps=[{
                "step_id": "after", "tool": "send_message",
                "arguments": {"text": "итог модерации"},
            }], now=MOD_NOW)
        assert cid
        monkeypatch.setattr(
            direct_chat_handler, "_service",
            SimpleNamespace(tool_router=recorder), raising=False)
        applied = await lifecycle._apply_moderation(vote, {}, MOD_NOW)
        assert applied is True
        assert [c["arguments"]["text"] for c in recorder.calls] == [
            "итог модерации"]
        cursor = await db.db.execute(
            "SELECT state, order_id FROM action_goal_continuations "
            "WHERE continuation_id=?", (cid,))
        row = await cursor.fetchone()
        assert row[0] == "done"
        # The actual order id is bound after order creation/completion.
        assert row[1] == order.order_id
        # Duplicate completion confirmation is idempotent.
        await lifecycle._resume_goal_continuations(vote, outcome_ref="ref")
        assert len(recorder.calls) == 1
    finally:
        monkeypatch.setattr(direct_chat_handler, "_service", previous_service,
                            raising=False)
        vote_store.close()
        store.close()
        await db.close()
