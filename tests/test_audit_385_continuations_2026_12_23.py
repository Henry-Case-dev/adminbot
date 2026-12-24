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
import datetime
import json
import subprocess
import sys
from pathlib import Path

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


async def _seed_confirmation(db, order_id, *, revision=1, action="mute"):
    """Durable confirmed-order evidence the continuation verifies against."""
    from services.shop_store import SHOP_ORDERS_DDL
    await db.db.execute(SHOP_ORDERS_DDL)
    quote = json.dumps({
        "terms": {
            "checkout_confirmation": {
                "revision": int(revision),
                "action": str(action),
            },
        },
    })
    stamp = "2026-12-23T00:00:00+00:00"
    await db.db.execute(
        "INSERT OR REPLACE INTO shop_orders (order_id, product_key, "
        "buyer_user_id, chat_id, origin_chat_id, status, financial_state, "
        "draft_revision, version, quote_json, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (str(order_id), "moderation", BUYER, CHAT, CHAT, "completed",
         "zero_price", 0, 1, quote, stamp, stamp))
    await db.db.commit()


def _latest_callback_data(bot, prefix: str) -> str:
    for entries in (getattr(bot, "edited", None) or (),
                    getattr(bot, "sent", None) or ()):
        for entry in reversed(entries):
            markup = entry.get("reply_markup") if isinstance(entry, dict) \
                else None
            rows = getattr(markup, "inline_keyboard", None) or ()
            for row in rows:
                for button in row:
                    data = getattr(button, "callback_data", None)
                    if data and str(data).startswith(prefix):
                        return str(data)
    raise AssertionError(f"no {prefix} callback on the card")


class _CardGateCache:
    def get(self, key, default=None):
        return default

    async def get_chat_params(self, chat_id):
        return {}


class _CardMtproto:
    available = True

    def resolve_username(self, username):
        async def _go():
            if str(username or "").lstrip("@").casefold() == "u6003":
                return {"kind": "user", "user_id": 6003,
                        "username": "u6003", "first_name": "Сергей",
                        "last_name": "", "is_bot": False,
                        "access_hash": 1}
            return {"kind": "none", "username": ""}
        return _go()


@pytest_asyncio.fixture()
async def moderation_card_env(tmp_path, monkeypatch):
    """Real moderation preview card + continuation via the shop tool path."""
    from handlers import shop as shop_handler
    from handlers import shop_panel as panel_handler
    from handlers import shop_votes as shop_votes_handler
    from services import participant_directory as pdir
    from services import shop_panel as panel
    from services.tool_router import ToolContext, ToolDeps, ToolRouter
    from tests.test_shop_moderation_intake import (
        BUYER as SHOP_BUYER, CHAT as SHOP_CHAT, FakeParticipantsDb,
        _close, _stack,
    )

    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    previous_shop = shop_handler.get_shop_service()
    shop_handler.setup_shop(None)
    pdir.set_runtime(None)
    participants_db = FakeParticipantsDb([])
    stack = _stack(tmp_path, price=0, db=participants_db)
    db = DatabaseService(stack.path)
    await db.initialize()
    try:
        stack.bot.sent = []
        stack.bot.edited = []

        async def _send_message(**kwargs):
            stack.bot.sent.append(dict(kwargs))
            return SimpleNamespace(message_id=3000 + len(stack.bot.sent))

        async def _edit_message_text(**kwargs):
            stack.bot.edited.append(dict(kwargs))
            return True

        stack.bot.send_message = _send_message
        stack.bot.edit_message_text = _edit_message_text
        panel_handler.setup_shop_panel(stack.service)
        shop_votes_handler.setup_shop_votes(intake=stack.intake,
                                            lifecycle=None)
        pdir.set_runtime(pdir.ParticipantDirectory(
            participants_db, bot=stack.bot, mtproto=_CardMtproto()))
        monkeypatch.setattr(hot, "_cache", _CardGateCache())
        router = ToolRouter(ToolDeps(search=MagicMock(), memory=MagicMock(),
                                     db=db))
        ctx = ToolContext(
            SHOP_CHAT, "Бот, замуть @u6003 на час", bot=stack.bot,
            user_id=SHOP_BUYER)
        ctx.remaining_plan_steps = [
            {"step_id": "after", "tool": "send_message",
             "arguments": {"text": "после карточки"}}]
        out = json.loads(await router.dispatch(
            "shop_service_request",
            {"service_id": "moderation", "action": "mute",
             "duration_seconds": 3600, "target_username": "u6003"}, ctx))
        assert out["status"] == "handled", out
        assert out["continuation_id"]
        session = panel_handler._sessions.get(SHOP_CHAT, SHOP_BUYER)
        assert session is not None and session.stage == "intake_preview"
        assert session.intake_session_id
        cursor = await db.db.execute(
            "SELECT checkout_revision, checkout_action "
            "FROM action_goal_continuations WHERE continuation_id=?",
            (out["continuation_id"],))
        row = await cursor.fetchone()
        assert row is not None and int(row[0]) >= 1
        assert str(row[1]) == "mute"
        yield SimpleNamespace(stack=stack, db=db, session=session,
                              continuation_id=out["continuation_id"],
                              chat_id=SHOP_CHAT, user_id=SHOP_BUYER,
                              panel_handler=panel_handler)
    finally:
        pdir.set_runtime(None)
        shop_handler.setup_shop(previous_shop)
        panel_handler._panel_service = None
        panel_handler._sessions = panel.SessionStore()
        panel_handler.reset_shop_panel_state()
        shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
        await db.close()
        _close(stack)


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
    await _seed_confirmation(db, "order-A", revision=1, action="mute")
    await _seed_confirmation(db, "order-B", revision=1, action="mute")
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
    for _order in ("order-J", "order-S", "order-N", "order-O"):
        await _seed_confirmation(db, _order, revision=1, action="mute")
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
    await _seed_confirmation(db, "order-C", revision=1, action="mute")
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
        checkout_chat_id=CHAT, checkout_revision=1,
        checkout_action="mute",
        remaining_steps=[
            {"step_id": "first", "tool": "send_message",
             "arguments": {"text": "первый"}},
            {"step_id": "second", "tool": "send_message",
             "arguments": {"text": "второй"}, "depends_on": ["first"]},
        ], now=120)
    await _seed_confirmation(db, "order-R", revision=1, action="mute")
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
        checkout_chat_id=CHAT, checkout_revision=1,
        checkout_action="mute",
        remaining_steps=[
            {"step_id": "free", "tool": "send_message",
             "arguments": {"text": "независимый"}},
            {"step_id": "dep", "tool": "send_message",
             "arguments": {"text": "зависимый"}, "depends_on": ["action"]},
        ], now=100)
    await _seed_confirmation(db, "order-F", revision=1, action="mute")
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
        checkout_chat_id=CHAT, checkout_revision=1,
        checkout_action="mute",
        remaining_steps=[{
            "step_id": "publish", "tool": "send_message",
            "arguments": {"text": "черновик"},
            "bind": {"text": {"from_step": "action", "output": "text"}},
        }], now=100)
    await _seed_confirmation(db, "order-P", revision=1, action="mute")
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
        source_chat_id=source, checkout_revision=1,
        checkout_action="mute", remaining_steps=[
            {"step_id": "after", "tool": "send_message",
             "arguments": {"text": "в источник"}}], now=100)
    await _seed_confirmation(db, "order-X", revision=1, action="mute")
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
    # Production DatabaseService and SQLiteShopStore share settings.DB_PATH;
    # the continuation verifies against the durable confirmed order quote.
    db = DatabaseService(stack.path)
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
        # Confirm the real preview card: the order carries durable confirmed
        # card revision/action metadata.
        stored = stack.vote_store.session(session.intake_session_id)
        confirmed = await stack.intake.confirm(
            user_id=SHOP_BUYER, chat_id=SHOP_CHAT,
            session_id=session.intake_session_id,
            expected_fingerprint=str(
                (stored.preview or {}).get("fingerprint") or ""))
        assert confirmed.order_id == expected_order_id, confirmed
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
            checkout_chat_id=MOD_CHAT, checkout_revision=1,
            checkout_action="mute",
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


@pytest.mark.asyncio
async def test_resume_rejects_changed_checkout_action_without_dispatch(
        moderation_card_env):
    from tests.test_shop_panel import FakeCallback

    env = moderation_card_env
    panel_handler = env.panel_handler
    token = env.session.token
    edit_action = FakeCallback(
        f"sp:ifa:{token}:ban", bot=env.stack.bot, user_id=env.user_id,
        chat_id=env.chat_id)
    await panel_handler.shop_panel_callback(edit_action)
    assert env.session.stage == "intake_preview"
    confirm_data = _latest_callback_data(env.stack.bot, "sp:ic:")
    await panel_handler.shop_panel_callback(FakeCallback(
        confirm_data, bot=env.stack.bot, user_id=env.user_id,
        chat_id=env.chat_id))
    orders = env.stack.orders.store.list_by_user(env.user_id)
    assert len(orders) == 1
    order = orders[0]
    confirmation = order.quote.terms["checkout_confirmation"]
    assert confirmation["action"] == "ban"
    recorder = RecordingRouter()
    outcomes = await ac.resume_for_target(
        env.db, chat_id=env.chat_id, user_id=env.user_id, router=recorder,
        order_id=order.order_id, order_checkout_id=env.session.intake_session_id,
        action_result={"status": "success", "order_id": order.order_id,
                       "ref": "confirmed"}, now=200)
    assert outcomes and outcomes[0]["state"] == "failed"
    assert outcomes[0]["reason"] == "checkout_changed"
    assert recorder.calls == []
    cursor = await env.db.db.execute(
        "SELECT state, last_error, remaining_json "
        "FROM action_goal_continuations WHERE continuation_id=?",
        (env.continuation_id,))
    row = await cursor.fetchone()
    assert row[0] == "failed" and row[1] == "checkout_changed"
    remaining = json.loads(row[2])
    assert [step["step_id"] for step in remaining] == ["after"]


@pytest.mark.asyncio
async def test_resume_rejects_changed_checkout_term_without_dispatch(
        moderation_card_env):
    from tests.test_shop_panel import FakeCallback

    env = moderation_card_env
    panel_handler = env.panel_handler
    token = env.session.token
    edit_term = FakeCallback(
        f"sp:ifd:{token}:7200", bot=env.stack.bot, user_id=env.user_id,
        chat_id=env.chat_id)
    await panel_handler.shop_panel_callback(edit_term)
    assert env.session.stage == "intake_preview"
    confirm_data = _latest_callback_data(env.stack.bot, "sp:ic:")
    await panel_handler.shop_panel_callback(FakeCallback(
        confirm_data, bot=env.stack.bot, user_id=env.user_id,
        chat_id=env.chat_id))
    orders = env.stack.orders.store.list_by_user(env.user_id)
    assert len(orders) == 1
    order = orders[0]
    confirmation = order.quote.terms["checkout_confirmation"]
    assert confirmation["action"] == "mute"
    assert int(confirmation["revision"]) >= 1
    recorder = RecordingRouter()
    outcomes = await ac.resume_for_target(
        env.db, chat_id=env.chat_id, user_id=env.user_id, router=recorder,
        order_id=order.order_id, order_checkout_id=env.session.intake_session_id,
        action_result={"status": "success", "order_id": order.order_id,
                       "ref": "confirmed"}, now=200)
    assert outcomes and outcomes[0]["state"] == "failed"
    assert outcomes[0]["reason"] == "revision_mismatch"
    assert recorder.calls == []
    cursor = await env.db.db.execute(
        "SELECT state, last_error, remaining_json "
        "FROM action_goal_continuations WHERE continuation_id=?",
        (env.continuation_id,))
    row = await cursor.fetchone()
    assert row[0] == "failed" and row[1] == "revision_mismatch"
    assert [step["step_id"] for step in json.loads(row[2])] == ["after"]


class _LinkBot:
    id = 42

    def __init__(self):
        self.sent = []

    async def get_chat_member(self, chat_id, user_id):
        return SimpleNamespace(status="administrator", is_member=True)

    async def send_message(self, chat_id, text, **kwargs):
        self.sent.append({"chat_id": int(chat_id), "text": text, **kwargs})
        return SimpleNamespace(message_id=500 + len(self.sent))


async def _cross_chat_link_env(db, *, expires_at=None):
    from services import chat_links
    source, target = -1001, -1002
    bot = _LinkBot()
    link, reason = await chat_links.create_link(
        db, actor_user_id=9, source_chat_id=source, target_chat_id=target,
        permissions={"transfer": True, "moderate": True},
        topics=[5], initiators=[7], data_classes=["text"],
        actions=["transfer", "moderate"], expires_at=expires_at, bot=bot,
        now=100)
    assert link is not None, reason
    cid = await ac.register_continuation(
        db, chat_id=source, user_id=7, goal_text="перешли результат",
        checkout_kind="intake",
        checkout_id="sess-link", order_intent_id="order-link",
        checkout_chat_id=target, checkout_revision=1,
        checkout_action="mute", link_id=link["link_id"],
        link_action="moderate", source_chat_id=source,
        target_chat_id=target, data_class="text", link_topic_id=5,
        remaining_steps=[
            {"step_id": "to_target", "tool": "send_message",
             "arguments": {"text": "в цель", "target_chat_id": target}},
            {"step_id": "to_source", "tool": "send_message",
             "arguments": {"text": "в источник"}},
        ], now=101)
    assert cid
    await _seed_confirmation(db, "order-link", revision=1, action="mute")
    return SimpleNamespace(bot=bot, link=link, cid=cid, source=source,
                           target=target)


@pytest.mark.asyncio
async def test_resumed_cross_chat_step_restores_saved_link_target_and_topic(
        cont_db):
    from services import chat_links
    from services.tool_router import ToolDeps, ToolRouter

    env = await _cross_chat_link_env(cont_db)
    assert await chat_links.get_link(cont_db, env.link["link_id"]) is not None
    router = ToolRouter(ToolDeps(search=MagicMock(), memory=MagicMock(),
                                 db=cont_db))
    outcomes = await ac.resume_for_target(
        cont_db, chat_id=env.target, user_id=7, router=router, bot=env.bot,
        order_id="order-link",
        action_result={"status": "success", "order_id": "order-link"},
        now=110)
    assert outcomes and outcomes[0]["state"] == "done"
    assert len(env.bot.sent) == 2
    first, second = env.bot.sent
    assert first["chat_id"] == env.target
    assert int(first["message_thread_id"]) == 5
    assert first["text"] == "в цель"
    assert second["chat_id"] == env.source
    assert second.get("message_thread_id") is None
    assert second["text"] == "в источник"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["revoked", "expired"])
async def test_revoked_or_expired_link_cancels_resumed_steps_without_dispatch(
        cont_db, mode):
    from services import chat_links

    expires_at = 105 if mode == "expired" else None
    env = await _cross_chat_link_env(cont_db, expires_at=expires_at)
    if mode == "revoked":
        assert await chat_links.revoke_link(
            cont_db, env.link["link_id"], actor_user_id=9, reason="stop",
            now=103)
    recorder = RecordingRouter()
    outcomes = await ac.resume_for_target(
        cont_db, chat_id=env.target, user_id=7, router=recorder, bot=env.bot,
        order_id="order-link",
        action_result={"status": "success", "order_id": "order-link"},
        now=120)
    assert outcomes and outcomes[0]["state"] == "cancelled"
    assert recorder.calls == []
    if mode == "expired":
        assert outcomes[0]["reason"] == "link_expired"
    cursor = await cont_db.db.execute(
        "SELECT state, last_error FROM action_goal_continuations "
        "WHERE continuation_id=?", (env.cid,))
    row = await cursor.fetchone()
    assert row[0] == "cancelled"
    assert "link" in str(row[1])


def test_step_idempotency_fresh_process_fail_closed():
    script = (
        "import json\n"
        "from services import action_continuations as ac\n"
        "names = ('send_message', 'send_media', 'shop_service_request',\n"
        "         'render_chart', 'unknown_tool_xyz')\n"
        "print(json.dumps({n: ac._step_idempotent(n) for n in names}))\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(Path(__file__).resolve().parents[1]),
        capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr[-2000:]
    data = json.loads(proc.stdout.strip().splitlines()[-1])
    assert data["send_message"] is False
    assert data["send_media"] is False
    assert data["shop_service_request"] is False
    assert data["unknown_tool_xyz"] is False
    assert data["render_chart"] is True


def test_step_idempotency_declaration_error_and_unknown_fail_closed(monkeypatch):
    from services import capability_catalog as cc
    from services import tool_result as tr

    def broken(_name):
        raise RuntimeError("declaration store unavailable")

    monkeypatch.setattr(cc, "declaration_for_tool", broken)
    assert ac._step_idempotent("render_chart") is False
    monkeypatch.setattr(cc, "declaration_for_tool", lambda _name: None)
    assert ac._step_idempotent("totally_unknown_tool") is False
    # An explicit capability declaration is authoritative over generic
    # tool-result categories.
    monkeypatch.setattr(
        cc, "declaration_for_tool",
        lambda _name: SimpleNamespace(idempotent=False))
    monkeypatch.setattr(tr, "TOOL_CATEGORIES", {"render_chart": "read"})
    monkeypatch.setattr(tr, "IDEMPOTENT_CATEGORIES", {"read"})
    assert ac._step_idempotent("render_chart") is False


@pytest_asyncio.fixture()
async def deferred_moderation_env(tmp_path, monkeypatch):
    """Real moderation lifecycle on one SQLite store with controllable absence."""
    from aiogram.types import ChatMemberLeft, User
    from handlers import direct_chat as direct_chat_handler
    from handlers import moderation_join
    from handlers import shop_votes as shop_votes_handler
    from services import shop_grants
    from services.shop_store import SQLiteShopStore
    from services.shop_vote_lifecycle import (
        ActionGrantsVotePort, ShopVoteLifecycle,
    )
    from services.shop_votes import ShopVoteStore
    from tests.test_moderation_production_fix import (
        BUYER as MOD_BUYER, CHAT as MOD_CHAT, NOW as MOD_NOW,
        OrdersAdapter, StatefulBot, TARGET,
    )

    path = str(tmp_path / "deferred-continuations.db")
    db = DatabaseService(path)
    await db.initialize()
    shop_grants.install_shop_capabilities()
    store = SQLiteShopStore(path)
    vote_store = ShopVoteStore(path)
    bot = StatefulBot()
    absent: set[int] = set()
    overrides: dict[int, object] = {}
    original_get_chat_member = bot.get_chat_member

    async def _get_chat_member(chat_id, user_id):
        uid = int(user_id)
        if uid in overrides:
            return overrides[uid]
        if uid in absent and uid != int(bot.id):
            return ChatMemberLeft(user=User(
                id=uid, is_bot=False, first_name=f"U{uid}",
                username=f"u{uid}"))
        return await original_get_chat_member(
            chat_id=chat_id, user_id=user_id)

    bot.get_chat_member = _get_chat_member
    now_box = {"now": int(MOD_NOW)}
    lifecycle = ShopVoteLifecycle(
        store=vote_store, orders=OrdersAdapter(store), bot=bot,
        grants=ActionGrantsVotePort(db), db=db,
        now_fn=lambda: now_box["now"])
    stack = SimpleNamespace(db=db, store=store, vote_store=vote_store,
                            bot=bot, lifecycle=lifecycle)
    router = RecordingRouter(outputs={
        "after": json.dumps({"status": "success",
                             "message_id": 777,
                             "chat_id": MOD_CHAT})})
    previous_service = getattr(direct_chat_handler, "_service", None)
    monkeypatch.setattr(
        direct_chat_handler, "_service",
        SimpleNamespace(tool_router=router), raising=False)
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=lifecycle)
    moderation_join.setup_moderation_join(db=db, bot=bot)
    env = SimpleNamespace(
        db=db, path=path, bot=bot, absent=absent, overrides=overrides,
        now_box=now_box, stack=stack, chat=int(MOD_CHAT),
        user=int(MOD_BUYER), target=int(TARGET), router=router,
        store=store, vote_store=vote_store, lifecycle=lifecycle)
    try:
        yield env
    finally:
        monkeypatch.setattr(
            direct_chat_handler, "_service", previous_service,
            raising=False)
        shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
        moderation_join.setup_moderation_join(db=None, bot=None)
        try:
            env.vote_store.close()
        except Exception:
            pass
        try:
            env.store.close()
        except Exception:
            pass
        await db.close()


async def _restart_deferred_env(env):
    """Simulate a process restart: same SQLite file and external Telegram."""
    from handlers import moderation_join
    from handlers import shop_votes as shop_votes_handler
    from services.shop_store import SQLiteShopStore
    from services.shop_vote_lifecycle import (
        ActionGrantsVotePort, ShopVoteLifecycle,
    )
    from services.shop_votes import ShopVoteStore
    from tests.test_moderation_production_fix import OrdersAdapter

    old_store, old_votes = env.store, env.vote_store
    new_store = SQLiteShopStore(env.path)
    new_votes = ShopVoteStore(env.path)
    lifecycle = ShopVoteLifecycle(
        store=new_votes, orders=OrdersAdapter(new_store), bot=env.bot,
        grants=ActionGrantsVotePort(env.db), db=env.db,
        now_fn=lambda: env.now_box["now"])
    env.store, env.vote_store, env.lifecycle = new_store, new_votes, lifecycle
    env.stack.store = new_store
    env.stack.vote_store = new_votes
    env.stack.lifecycle = lifecycle
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=lifecycle)
    moderation_join.setup_moderation_join(db=env.db, bot=env.bot)
    for old in (old_votes, old_store):
        try:
            old.close()
        except Exception:
            pass
    return lifecycle


async def _bind_deferred_continuation(env, order, steps):
    terms = order.quote.terms
    params = terms.get("params") or {}
    confirmation = terms.get("checkout_confirmation") or {}
    return await ac.register_continuation(
        env.db, chat_id=env.chat, user_id=env.user,
        checkout_kind="intake",
        checkout_id=str(params.get("proposal_ref") or ""),
        order_intent_id=str(order.order_id),
        checkout_chat_id=env.chat,
        checkout_revision=int(confirmation.get("revision", 0) or 0),
        checkout_action=str(confirmation.get("action") or ""),
        remaining_steps=list(steps), now=env.now_box["now"])


def _deferred_join_event(env, *, at: int | None = None):
    from aiogram.types import (
        Chat, ChatMemberLeft, ChatMemberMember, ChatMemberUpdated, User,
    )
    stamp = int(at if at is not None else env.now_box["now"])
    user = User(id=env.target, is_bot=False, first_name=f"U{env.target}",
                username=f"u{env.target}")
    return ChatMemberUpdated(
        chat=Chat(id=env.chat, type="supergroup", title="Тестовая"),
        from_user=user,
        date=datetime.datetime.fromtimestamp(stamp, datetime.timezone.utc),
        old_chat_member=ChatMemberLeft(user=user),
        new_chat_member=ChatMemberMember(user=user))


async def _continuation_row(env, continuation_id: str):
    cursor = await env.db.db.execute(
        "SELECT state, last_error, order_id, remaining_json, executed_json "
        "FROM action_goal_continuations WHERE continuation_id=?",
        (continuation_id,))
    row = await cursor.fetchone()
    assert row is not None
    return SimpleNamespace(state=row[0], last_error=row[1], order_id=row[2],
                           remaining=json.loads(row[3] or "[]"),
                           executed=json.loads(row[4] or "[]"))


@pytest.mark.asyncio
async def test_deferred_moderation_application_resumes_continuation_once(
        deferred_moderation_env):
    from handlers import moderation_join
    from services import managed_directives as md
    from services import shop_moderation_intent as moderation
    from tests.test_moderation_production_fix import _make_vote

    env = deferred_moderation_env
    env.absent.add(env.target)
    order, vote = await _make_vote(
        env.stack, vote_id="defer-mute-cont", capability="mute",
        duration=3600)
    cid = await _bind_deferred_continuation(env, order, [{
        "step_id": "after", "tool": "send_message",
        "arguments": {"text": "после отложенного мута"},
    }])
    assert await env.lifecycle._apply_moderation(
        vote, {}, env.now_box["now"]) is True
    fresh = env.vote_store.get(vote.vote_id)
    assert fresh.result.get("effect_state") == "deferred"
    directive_id = str(fresh.result.get("deferred_directive_id") or "")
    assert directive_id
    directive = await md.get_directive(env.db, directive_id)
    assert directive is not None and directive.state == md.STATE_ACTIVE
    assert env.router.calls == []
    # The participant returns: the existing join handler applies the deferred
    # restriction and then resumes the continuation through its real contract.
    env.absent.discard(env.target)
    env.now_box["now"] += 10
    await moderation_join.on_chat_member(_deferred_join_event(env))
    assert [c["arguments"]["text"] for c in env.router.calls] == [
        "после отложенного мута"]
    fresh = env.vote_store.get(vote.vote_id)
    assert fresh.result.get("effect_state") == "applied"
    assert fresh.result.get("deferred_applied_at")
    row = await _continuation_row(env, cid)
    assert row.state == "done" and row.order_id == order.order_id
    # A repeated join and a process restart use the durable terminal fact and
    # never repeat the already-completed continuation step.
    env.now_box["now"] += 5
    await moderation_join.on_chat_member(_deferred_join_event(env))
    await _restart_deferred_env(env)
    await env.lifecycle.recover_stale(limit=10)
    await env.lifecycle.resume_deferred_continuations(
        vote_id=vote.vote_id)
    assert len(env.router.calls) == 1
    row = await _continuation_row(env, cid)
    assert row.state == "done"
    # Sanity: the real vote never lost its moderation intent.
    assert moderation.validate_frozen_intent(dict(vote.intent))


@pytest.mark.asyncio
async def test_deferred_moderation_cancellation_cancels_continuation(
        deferred_moderation_env):
    from services import managed_directives as md
    from services import obligations_admin
    from tests.test_moderation_production_fix import _make_vote

    env = deferred_moderation_env
    env.absent.add(env.target)
    order, vote = await _make_vote(
        env.stack, vote_id="defer-cancel-cont", capability="mute",
        duration=3600)
    cid = await _bind_deferred_continuation(env, order, [{
        "step_id": "after", "tool": "send_message",
        "arguments": {"text": "не должно после отмены"},
    }])
    assert await env.lifecycle._apply_moderation(
        vote, {}, env.now_box["now"]) is True
    fresh = env.vote_store.get(vote.vote_id)
    directive_id = str(fresh.result.get("deferred_directive_id") or "")
    result = await obligations_admin.cancel_obligation(
        env.db, directive_id=directive_id,
        actor_user_id=env.user, actor_source="client",
        owner_user_id=env.user, chat_id=env.chat,
        now=env.now_box["now"] + 5)
    assert result.ok is True
    directive = await md.get_directive(env.db, directive_id)
    assert directive.state == md.STATE_CANCELLED
    assert env.router.calls == []
    row = await _continuation_row(env, cid)
    assert row.state == "cancelled"
    assert row.last_error == "deferred_cancelled"
    # Even after the target returns and the process restarts, the cancelled
    # continuation never dispatches its follow-up step.
    env.absent.discard(env.target)
    env.now_box["now"] += 10
    from handlers import moderation_join
    await moderation_join.on_chat_member(_deferred_join_event(env))
    await _restart_deferred_env(env)
    await env.lifecycle.recover_stale(limit=10)
    assert env.router.calls == []
    assert (await _continuation_row(env, cid)).state == "cancelled"


@pytest.mark.asyncio
async def test_deferred_moderation_expiry_blocks_dependent_step(
        deferred_moderation_env):
    from services import managed_directives as md
    from tests.test_moderation_production_fix import _make_vote

    env = deferred_moderation_env
    env.absent.add(env.target)
    order, vote = await _make_vote(
        env.stack, vote_id="defer-expire-cont", capability="mute",
        duration=60)
    cid = await _bind_deferred_continuation(env, order, [
        {"step_id": "free", "tool": "send_message",
         "arguments": {"text": "независимый"}},
        {"step_id": "dep", "tool": "send_message",
         "arguments": {"text": "зависимый"}, "depends_on": ["action"]},
    ])
    assert await env.lifecycle._apply_moderation(
        vote, {}, env.now_box["now"]) is True
    fresh = env.vote_store.get(vote.vote_id)
    directive_id = str(fresh.result.get("deferred_directive_id") or "")
    env.now_box["now"] += 120
    await env.lifecycle.recover_stale(limit=10)
    directive = await md.get_directive(env.db, directive_id)
    assert directive.state == md.STATE_EXPIRED
    assert [c["arguments"]["text"] for c in env.router.calls] == [
        "независимый"]
    row = await _continuation_row(env, cid)
    assert row.state == "failed"
    assert row.last_error == "deferred_expired"
    executed = {entry.get("step"): entry for entry in row.executed}
    assert executed["free"]["ok"] is True
    assert executed["dep"]["ok"] is False
    # A restart and another recovery tick do not redeliver the free step.
    await _restart_deferred_env(env)
    await env.lifecycle.recover_stale(limit=10)
    assert len(env.router.calls) == 1


@pytest.mark.asyncio
async def test_deferred_moderation_failure_blocks_dependent_step(
        deferred_moderation_env):
    from aiogram.types import User
    from handlers import moderation_join
    from services import managed_directives as md
    from tests.test_moderation_production_fix import _make_vote

    env = deferred_moderation_env
    env.absent.add(env.target)
    order, vote = await _make_vote(
        env.stack, vote_id="defer-fail-cont", capability="mute",
        duration=3600)
    cid = await _bind_deferred_continuation(env, order, [
        {"step_id": "free", "tool": "send_message",
         "arguments": {"text": "независимый"}},
        {"step_id": "dep", "tool": "send_message",
         "arguments": {"text": "зависимый"}, "depends_on": ["action"]},
    ])
    assert await env.lifecycle._apply_moderation(
        vote, {}, env.now_box["now"]) is True
    fresh = env.vote_store.get(vote.vote_id)
    directive_id = str(fresh.result.get("deferred_directive_id") or "")
    # On return the target has become a protected administrator: the
    # authorized effect permanently refuses instead of pretending success.
    env.absent.discard(env.target)
    env.overrides[env.target] = SimpleNamespace(
        status="administrator", is_member=True, can_be_edited=False,
        user=User(id=env.target, is_bot=False,
                  first_name=f"U{env.target}",
                  username=f"u{env.target}"))
    env.now_box["now"] += 10
    await moderation_join.on_chat_member(_deferred_join_event(env))
    directive = await md.get_directive(env.db, directive_id)
    assert directive.state == md.STATE_FAILED
    assert [c["arguments"]["text"] for c in env.router.calls] == [
        "независимый"]
    row = await _continuation_row(env, cid)
    assert row.state == "failed"
    assert row.last_error == "deferred_failed"
    executed = {entry.get("step"): entry for entry in row.executed}
    assert executed["free"]["ok"] is True
    assert executed["dep"]["ok"] is False


@pytest.mark.asyncio
async def test_deferred_after_mute_reason_resumes_after_restart(
        deferred_moderation_env):
    from services import managed_directives as md
    from services import shop_moderation_intent as moderation
    from tests.test_moderation_production_fix import _make_vote

    env = deferred_moderation_env
    env.bot.seed_member()
    order, vote = await _make_vote(
        env.stack, vote_id="defer-after-mute-cont",
        capability="media_restrict", duration=3600)
    cid = await _bind_deferred_continuation(env, order, [{
        "step_id": "after", "tool": "send_message",
        "arguments": {"text": "после запрета медиа"},
    }])
    intent = moderation.validate_frozen_intent(dict(vote.intent))
    exec_intent = dict(vote.intent)
    exec_intent["indefinite"] = False
    exec_intent["preserved_permissions"] = {}
    exec_intent["restricted_fields"] = list(
        moderation._intent_media_scope_fields(exec_intent))
    authority = await env.lifecycle._moderation_authority(vote, order)
    assert authority is not None
    assert await env.lifecycle._finish_moderation_deferred(
        vote, {}, intent=intent, execution_intent=exec_intent,
        until_ts=env.now_box["now"] + 3600,
        send_now=env.now_box["now"], authority=authority,
        reason="deferred_after_mute") is True
    fresh = env.vote_store.get(vote.vote_id)
    assert fresh.result.get("effect_state") == "deferred"
    assert fresh.result.get("deferred_reason") == "deferred_after_mute"
    directive_id = str(fresh.result.get("deferred_directive_id") or "")
    directive = await md.get_directive(env.db, directive_id)
    assert directive is not None
    assert (directive.targets or {}).get("deferred_reason") \
        == "deferred_after_mute"
    assert env.router.calls == []
    # Restart before the trigger: recovery reconciles the durable directive,
    # applies the deferred media restriction and resumes the continuation.
    await _restart_deferred_env(env)
    env.now_box["now"] += 5
    await env.lifecycle.recover_stale(limit=10)
    fresh = env.vote_store.get(vote.vote_id)
    assert fresh.result.get("effect_state") == "applied"
    assert [c["arguments"]["text"] for c in env.router.calls] == [
        "после запрета медиа"]
    row = await _continuation_row(env, cid)
    assert row.state == "done"
    await _restart_deferred_env(env)
    await env.lifecycle.recover_stale(limit=10)
    await env.lifecycle.resume_deferred_continuations(
        vote_id=vote.vote_id)
    assert len(env.router.calls) == 1


async def _restore_deferred_vote_result(env, vote_id: str, result):
    payload = json.dumps(dict(result), ensure_ascii=False)

    async def op(conn):
        await conn.execute(
            "UPDATE shop_votes SET result_json=?, updated_at=? "
            "WHERE vote_id=?",
            (payload, int(env.now_box["now"]), str(vote_id)))

    await env.db.write_transaction(op, op_name="test_restore_deferred")


@pytest.mark.asyncio
async def test_applied_proof_beats_terminal_directive_for_continuation(
        deferred_moderation_env):
    from handlers import moderation_join
    from services import managed_directives as md
    from tests.test_moderation_production_fix import _make_vote

    env = deferred_moderation_env
    env.absent.add(env.target)
    started = env.now_box["now"]
    order, vote = await _make_vote(
        env.stack, vote_id="defer-applied-expired-proof",
        capability="mute", duration=3600)
    assert await env.lifecycle._apply_moderation(
        vote, {}, started) is True
    deferred_result = dict(env.vote_store.get(vote.vote_id).result)
    assert deferred_result.get("effect_state") == "deferred"
    directive_id = str(deferred_result.get("deferred_directive_id") or "")
    assert directive_id
    # The target returns and the real directive applies the restriction while
    # no continuation is bound yet.
    env.absent.discard(env.target)
    env.now_box["now"] = started + 10
    await moderation_join.on_chat_member(_deferred_join_event(env))
    applied = env.vote_store.get(vote.vote_id)
    assert applied.result.get("effect_state") == "applied"
    assert env.router.calls == []
    cid = await _bind_deferred_continuation(env, order, [{
        "step_id": "dep", "tool": "send_message",
        "arguments": {"text": "после применённого ограничения"},
        "depends_on": ["action"],
    }])
    # Simulate the lost vote-result write after the real applied proof was
    # already durable, then expire the directive to a terminal state.
    await _restore_deferred_vote_result(env, vote.vote_id, deferred_result)
    env.now_box["now"] = started + 3600 + 60
    await env.lifecycle.recover_stale(limit=10)
    directive = await md.get_directive(env.db, directive_id)
    assert directive is not None and directive.state == md.STATE_EXPIRED
    fresh = env.vote_store.get(vote.vote_id)
    assert fresh.result.get("effect_state") == "applied"
    assert fresh.result.get("deferred_applied_at")
    assert [c["arguments"]["text"] for c in env.router.calls] == [
        "после применённого ограничения"]
    row = await _continuation_row(env, cid)
    assert row.state == "done"
    # Repeated triggers and a restart use the durable terminal fact exactly
    # once and never repeat the already-completed continuation.
    await _restart_deferred_env(env)
    env.now_box["now"] += 5
    await env.lifecycle.recover_stale(limit=10)
    await env.lifecycle.resume_deferred_continuations(
        vote_id=vote.vote_id)
    assert len(env.router.calls) == 1
    assert (await _continuation_row(env, cid)).state == "done"


@pytest.mark.asyncio
async def test_deferred_replay_branch_fixes_vote_result_after_restart(
        deferred_moderation_env):
    from handlers import moderation_join
    from services import action_grants as grants
    from services import managed_directives as md
    from tests.test_moderation_production_fix import _make_vote

    env = deferred_moderation_env
    env.absent.add(env.target)
    order, vote = await _make_vote(
        env.stack, vote_id="defer-replay-fix", capability="mute",
        duration=3600)
    cid = await _bind_deferred_continuation(env, order, [{
        "step_id": "after", "tool": "send_message",
        "arguments": {"text": "после replay"},
    }])
    assert await env.lifecycle._apply_moderation(
        vote, {}, env.now_box["now"]) is True
    fresh = env.vote_store.get(vote.vote_id)
    deferred_result = dict(fresh.result)
    directive_id = str(deferred_result.get("deferred_directive_id") or "")
    assert directive_id
    directive = await md.get_directive(env.db, directive_id)
    assert directive is not None
    operation_key = f"deferred:{directive_id}:0"

    async def _single_use(conn):
        await conn.execute(
            "UPDATE action_grants SET max_uses=("
            " SELECT COUNT(*)+1 FROM action_grant_usages WHERE grant_id=?"
            ") WHERE grant_id=?",
            (str(directive.grant_id), str(directive.grant_id)))

    await env.db.write_transaction(_single_use, op_name="test_single_use_grant")
    consumed = await grants.consume_for_action(
        env.db, directive.grant_id, operation_key,
        now=env.now_box["now"])
    assert consumed is not None and consumed.already_consumed is False
    assert consumed.ok is True
    # Process restart between the consumed authority and the deferred retry.
    await _restart_deferred_env(env)
    env.absent.discard(env.target)
    env.bot.seed_member(env.target)
    env.now_box["now"] += 10
    directive = await md.get_directive(env.db, directive_id)
    assert directive is not None and directive.state == md.STATE_ACTIVE
    restrict_before = len([
        call for call in env.bot.calls
        if call[0] == "restrict"
        and int(call[1].get("user_id") or 0) == env.target])
    ctx = md.DirectiveStepContext(
        directive_id=directive.directive_id,
        revision=directive.revision,
        occurrence=0,
        step_index=0,
        scope_key=directive.scope_key,
        chat_id=directive.chat_id,
        owner_user_id=directive.owner_user_id,
        grant_id=directive.grant_id,
        action_key=f"md1:{directive.directive_id}:0:0:0",
        targets=dict(directive.targets),
        source_text="",
        order_id=str(directive.order_id or ""),
        obligation_id=str(directive.obligation_id or ""),
        directive_chat_id=directive.chat_id,
        expires_at=directive.expires_at,
        grant_generation=directive.grant_generation,
        directive_generation=directive.generation,
        directive_revision=directive.revision,
        now=int(env.now_box["now"]))
    from services import moderation_deferred
    result = await moderation_deferred.execute_deferred_step(
        None, ctx, db=env.db, bot=env.bot,
        now_fn=lambda: env.now_box["now"])
    assert result.get("ok") is True and result["result"].get("applied") is True
    # The replay path must fix the vote result instead of leaving it pending.
    fresh = env.vote_store.get(vote.vote_id)
    assert fresh.result.get("effect_state") == "applied"
    assert fresh.result.get("deferred_applied_at")
    await env.lifecycle.resume_deferred_continuations(vote_id=vote.vote_id)
    assert [c["arguments"]["text"] for c in env.router.calls] == [
        "после replay"]
    row = await _continuation_row(env, cid)
    assert row.state == "done"
    # A repeated call after completion is idempotent and never duplicates the
    # continuation or applies the native restriction.
    again = await moderation_deferred.execute_deferred_step(
        None, ctx, db=env.db, bot=env.bot,
        now_fn=lambda: env.now_box["now"])
    assert again.get("ok") is True
    await env.lifecycle.resume_deferred_continuations(vote_id=vote.vote_id)
    assert len(env.router.calls) == 1
    assert (await _continuation_row(env, cid)).state == "done"
    # No new native restrict call was made: this really exercised the
    # idempotent replay branch, not a fresh application.
    restrict_after = len([
        call for call in env.bot.calls
        if call[0] == "restrict"
        and int(call[1].get("user_id") or 0) == env.target])
    assert restrict_after == restrict_before


@pytest.mark.asyncio
async def test_indefinite_applied_proof_resumes_continuation_not_hang(
        deferred_moderation_env):
    from handlers import moderation_join
    from services import managed_directives as md
    from tests.test_moderation_production_fix import _make_vote

    env = deferred_moderation_env
    env.absent.add(env.target)
    started = env.now_box["now"]
    order, vote = await _make_vote(
        env.stack, vote_id="defer-indefinite-proof",
        capability="mute", indefinite=True)
    assert await env.lifecycle._apply_moderation(
        vote, {}, started) is True
    deferred_result = dict(env.vote_store.get(vote.vote_id).result)
    assert deferred_result.get("effect_state") == "deferred"
    directive_id = str(deferred_result.get("deferred_directive_id") or "")
    assert directive_id
    env.absent.discard(env.target)
    env.now_box["now"] = started + 10
    await moderation_join.on_chat_member(_deferred_join_event(env))
    assert env.vote_store.get(
        vote.vote_id).result.get("effect_state") == "applied"
    cid = await _bind_deferred_continuation(env, order, [{
        "step_id": "after", "tool": "send_message",
        "arguments": {"text": "после бессрочного"},
    }])
    await _restore_deferred_vote_result(env, vote.vote_id, deferred_result)
    env.now_box["now"] += 5
    resumed = await env.lifecycle.resume_deferred_continuations(
        vote_id=vote.vote_id)
    assert resumed
    fresh = env.vote_store.get(vote.vote_id)
    assert fresh.result.get("effect_state") == "applied"
    assert fresh.result.get("deferred_applied_at")
    directive = await md.get_directive(env.db, directive_id)
    assert directive is not None and directive.state == md.STATE_ACTIVE
    assert [c["arguments"]["text"] for c in env.router.calls] == [
        "после бессрочного"]
    row = await _continuation_row(env, cid)
    assert row.state == "done"
    await _restart_deferred_env(env)
    env.now_box["now"] += 5
    await env.lifecycle.recover_stale(limit=10)
    await env.lifecycle.resume_deferred_continuations(
        vote_id=vote.vote_id)
    assert len(env.router.calls) == 1
    assert (await _continuation_row(env, cid)).state == "done"
