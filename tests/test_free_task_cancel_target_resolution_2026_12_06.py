"""FREE-TASK-INTERVAL-DEDUPE-05 (reopened, cancel part) — targeted cancel.

Owner corrective 2026-12-06 (shop-cleanup/cancel, §3–§7): the cancel target must
come from the model's structured intent / the active-obligation context, not
from the newest live row. The exact target must be resolvable even when a long
chat history pushes it beyond an oldest-first page; an explicit id of another
source must never be cancelled; and a historical cancellation of some *other*
id must not become the answer for the current request.

All tests drive the real durable directive store (`managed_directives`) and the
real free-task adapter. Only the external Telegram sender is a double and time
is the injectable clock. The shop-order case reuses the real durable order /
grant / effect stack.
"""
from __future__ import annotations

import pytest
import pytest_asyncio

from handlers import shop_panel as panel_handler
from services import free_tasks
from services import managed_directives as md
from services.database import DatabaseService
from services.direct_l1 import normalize_l1_plan

NOW = 1_700_000_000
CHAT = -1001234567890
OTHER_CHAT = -1009999999999
USER = 501


class Message:
    def __init__(self, text: str = "отмени", *, message_id: int = 900,
                 user_id: int = USER):
        self.text = text
        self.caption = None
        self.message_id = message_id
        self.from_user = type("User", (), {"id": user_id})()
        self.answers: list[str] = []

    async def answer(self, text: str):
        self.answers.append(str(text))


class Sender:
    def __init__(self):
        self.sent = []

    async def __call__(self, chat_id, text, reply_to=None):
        self.sent.append((int(chat_id), str(text), reply_to))
        return 1000 + len(self.sent)


def _setup(db, sender):
    executor = md.build_tool_executor(None, bot=None, sender=sender, db=db)
    free_tasks.setup(db, executor=executor, sender=sender,
                     active_tools=lambda chat_id: (), clock=lambda: NOW)
    return executor


def _cancel_plan(target=None):
    data = {
        "action": "reply", "request_kind": "ordinary", "source": "llm",
        "service_action": "cancel"}
    if target is not None:
        data["cancel_target"] = target
    plan = normalize_l1_plan(data)
    assert plan is not None
    assert plan.wants_free_task_cancel() is True
    return plan


async def _free(db, *, text="x", now=NOW, owner=USER, chat=CHAT,
                key=None):
    created = await md.create_free_directive(
        db, owner_user_id=owner, chat_id=chat,
        steps=[{"action": "deliver", "text": text}],
        trigger={"kind": "at", "at": int(now) + 3600},
        source_text=text, idempotency_key=key, now=int(now))
    assert created.ok and created.directive is not None, created.reason_code
    return created.directive


async def _state(db, directive):
    current = await md.get_directive(db, directive.directive_id)
    assert current is not None
    return current.state


@pytest_asyncio.fixture()
async def db(tmp_path):
    service = DatabaseService(str(tmp_path / "cancel_target.db"))
    await service.initialize()
    free_tasks.reset()
    try:
        yield service
    finally:
        free_tasks.reset()
        await service.close()


@pytest.mark.asyncio
async def test_explicit_target_beyond_a_long_history_is_cancelled_exactly(db):
    """A target past an oldest-first 200-row page is still resolved by id.

    The bounded page cannot contain the newest target, which is exactly the
    blind spot the store-level targeted read removes.
    """
    for index in range(240):
        await _free(db, text=f"history-{index}", now=NOW + index,
                    key=f"history-{index}")
    target = await _free(db, text="final-target", now=NOW + 1000,
                         key="final-target")
    predecessor = await _free(db, text="predecessor", now=NOW + 999,
                              key="predecessor")

    page = await md.list_directives(
        db, scope_key=md._normalize_scope_key(CHAT), owner_user_id=USER,
        limit=200)
    assert target.directive_id not in {row.directive_id for row in page}

    sender = Sender()
    _setup(db, sender)
    message = Message("отмени финальное поручение", message_id=950)
    result = await free_tasks.submit_plan(
        _cancel_plan({"kind": "free_task",
                      "obligation_id": target.directive_id}),
        message, chat_id=CHAT, now=NOW + 1001)

    assert result[free_tasks.REASON] == "cancelled"
    assert result[free_tasks.DIRECTIVE_ID] == target.directive_id
    assert await _state(db, target) == md.STATE_CANCELLED
    # The neighbour on the page boundary is untouched.
    assert await _state(db, predecessor) == md.STATE_ACTIVE
    assert free_tasks.CANCEL_ALREADY_TEXT not in message.answers


@pytest.mark.asyncio
async def test_explicit_target_cancels_without_the_live_scan(db, monkeypatch):
    """The exact target is resolved by id; an unavailable live scan is not it.

    RED on the bounded-page implementation: it loaded the live page first and
    returned ``cancel_lookup_failed`` even though the model had already named an
    exact, live target.
    """
    target = await _free(db, text="named", now=NOW - 5, key="named")

    async def _unavailable(*_args, **_kwargs):
        raise RuntimeError("live scan unavailable")

    monkeypatch.setattr(md, "list_live_obligations", _unavailable)
    sender = Sender()
    _setup(db, sender)
    message = Message("отмени названное", message_id=958)
    result = await free_tasks.submit_plan(
        _cancel_plan({"kind": "free_task",
                      "obligation_id": target.directive_id}),
        message, chat_id=CHAT, now=NOW + 1)

    assert result[free_tasks.REASON] == "cancelled"
    assert await _state(db, target) == md.STATE_CANCELLED


@pytest.mark.asyncio
async def test_explicit_shop_target_beyond_a_free_source_window(tmp_path):
    """A shop target past a page of older free rows is found by its own id.

    The old path paged directives oldest-first and then kept only ``free``
    rows, so a newer shop order outside that page (or any non-free source) was
    invisible. A targeted read is independent of both the window and the
    source post-filter.
    """
    from services.shop_orders import OrderStatus
    from tests.test_shop_panel import BUYER as SHOP_BUYER
    from tests.test_shop_panel import CHAT as SHOP_CHAT

    stack, order, directive = await _shop_stack(tmp_path)
    panel_handler.setup_shop_panel(stack.service)
    try:
        for index in range(240):
            await _free(stack.db, text=f"older-free-{index}",
                        owner=SHOP_BUYER, chat=SHOP_CHAT,
                        now=NOW - 500 + index,
                        key=f"older-free-{index}")
        page = await md.list_directives(
            stack.db, scope_key=md._normalize_scope_key(SHOP_CHAT),
            owner_user_id=SHOP_BUYER, limit=200)
        assert directive.directive_id not in {
            row.directive_id for row in page}

        sender = Sender()
        executor = md.build_tool_executor(
            None, bot=None, sender=sender, db=stack.db)
        free_tasks.setup(stack.db, executor=executor, sender=sender,
                         active_tools=lambda chat_id: (), clock=lambda: NOW)
        message = Message("отмени заказ", message_id=959,
                          user_id=SHOP_BUYER)
        result = await free_tasks.submit_plan(
            _cancel_plan({"obligation_id": directive.directive_id}),
            message, chat_id=SHOP_CHAT, now=NOW + 1)

        assert result[free_tasks.REASON] == "cancelled"
        assert result[free_tasks.DIRECTIVE_ID] == directive.directive_id
        assert await _state(stack.db, directive) == md.STATE_CANCELLED
        assert stack.store.get(order.order_id).status \
            is OrderStatus.CANCELLED
    finally:
        free_tasks.reset()
        panel_handler._panel_service = None
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_explicit_older_target_wins_over_a_newer_live_task(db):
    """The model's exact older target is cancelled, not the newest live row."""
    older = await _free(db, text="старое", now=NOW - 20, key="older")
    newer = await _free(db, text="новое", now=NOW - 5, key="newer")

    sender = Sender()
    _setup(db, sender)
    message = Message("отмени старое", message_id=951)
    result = await free_tasks.submit_plan(
        _cancel_plan({"kind": "free_task",
                      "obligation_id": older.directive_id}),
        message, chat_id=CHAT, now=NOW + 1)

    assert result[free_tasks.REASON] == "cancelled"
    assert result[free_tasks.DIRECTIVE_ID] == older.directive_id
    assert await _state(db, older) == md.STATE_CANCELLED
    assert await _state(db, newer) == md.STATE_ACTIVE


@pytest.mark.asyncio
async def test_identical_text_distinct_ids_resolve_the_referenced_one(db):
    """Identical descriptions are not a way to cancel the wrong obligation."""
    first = await _free(db, text="одинаковый текст", now=NOW - 20,
                        key="identical-a")
    second = await _free(db, text="одинаковый текст", now=NOW - 5,
                         key="identical-b")

    sender = Sender()
    _setup(db, sender)
    message = Message("отмени первое", message_id=952)
    result = await free_tasks.submit_plan(
        _cancel_plan({"kind": "free_task",
                      "obligation_id": first.directive_id}),
        message, chat_id=CHAT, now=NOW + 1)

    assert result[free_tasks.REASON] == "cancelled"
    assert await _state(db, first) == md.STATE_CANCELLED
    assert await _state(db, second) == md.STATE_ACTIVE


@pytest.mark.asyncio
async def test_historical_cancel_of_another_id_does_not_block_the_live_target(
        db):
    """A past cancellation of A is not idempotency for the live target B."""
    old = await _free(db, text="A", now=NOW - 30, key="A")
    cancelled = await md.cancel_directive(
        db, old.directive_id, expected_generation=old.generation,
        actor_user_id=USER, actor_source="direct_chat",
        reason="user_cancelled", now=NOW - 29)
    assert cancelled.ok
    live = await _free(db, text="B", now=NOW - 5, key="B")

    sender = Sender()
    _setup(db, sender)
    message = Message("отмени B", message_id=953)
    result = await free_tasks.submit_plan(
        _cancel_plan({"kind": "free_task",
                      "obligation_id": live.directive_id}),
        message, chat_id=CHAT, now=NOW + 1)

    assert result[free_tasks.REASON] == "cancelled"
    assert result[free_tasks.DIRECTIVE_ID] == live.directive_id
    assert await _state(db, live) == md.STATE_CANCELLED
    assert await _state(db, old) == md.STATE_CANCELLED
    assert free_tasks.CANCEL_ALREADY_TEXT not in message.answers


@pytest.mark.asyncio
async def test_bare_cancel_with_two_identical_live_tasks_asks_and_picks_none(
        db):
    """Ambiguity is structural: identical text still means "ask", not "newest"."""
    first = await _free(db, text="одно и то же", now=NOW - 20, key="amb-a")
    second = await _free(db, text="одно и то же", now=NOW - 5, key="amb-b")

    sender = Sender()
    _setup(db, sender)
    message = Message("отмени поручение", message_id=954)
    result = await free_tasks.submit_plan(
        _cancel_plan(), message, chat_id=CHAT, now=NOW + 1)

    assert result[free_tasks.REASON] == "needs_clarification"
    assert result[free_tasks.SUPPRESS_WRITER] is True
    assert message.answers
    assert free_tasks.CANCEL_DONE_TEXT not in message.answers
    assert await _state(db, first) == md.STATE_ACTIVE
    assert await _state(db, second) == md.STATE_ACTIVE


# ── mixed sources: the free seam owns free + shop_order only ───────────────


async def _shop_stack(tmp_path):
    """Real durable order/grant/directive stack for one live shop task."""
    from tests.test_shop_personality_task_effects import (
        NOW as SHOP_NOW,
        Stack,
        _make_task,
        _task_plan,
    )

    stack = await Stack(tmp_path).init()
    plan = _task_plan(
        steps=[{"action": "deliver", "text": "SHOP-TARGET"}],
        trigger={"kind": "at", "at": int(SHOP_NOW.timestamp()) + 60})
    order, _grant, ref = await _make_task(stack, plan)
    directive = await md.get_directive(stack.db, ref.split(":", 2)[-1])
    assert directive is not None
    assert directive.source_kind == md.SOURCE_SHOP_ORDER
    return stack, order, directive


@pytest.mark.asyncio
async def test_explicit_shop_obligation_id_cancels_shop_and_spares_free(
        tmp_path):
    """An explicit shop obligation id is resolved by id, leaving free live."""
    from services.shop_orders import OrderStatus
    from tests.test_shop_panel import BUYER as SHOP_BUYER
    from tests.test_shop_panel import CHAT as SHOP_CHAT

    stack, order, directive = await _shop_stack(tmp_path)
    panel_handler.setup_shop_panel(stack.service)
    try:
        free = await _free(stack.db, text="напоминание", now=NOW - 5,
                           owner=SHOP_BUYER, chat=SHOP_CHAT,
                           key="mixed-free")
        sender = Sender()
        executor = md.build_tool_executor(
            None, bot=None, sender=sender, db=stack.db)
        free_tasks.setup(stack.db, executor=executor, sender=sender,
                         active_tools=lambda chat_id: (), clock=lambda: NOW)
        message = Message("отмени заказ из магазина", message_id=955,
                          user_id=SHOP_BUYER)
        result = await free_tasks.submit_plan(
            _cancel_plan({"obligation_id": directive.directive_id}),
            message, chat_id=SHOP_CHAT, now=NOW + 1)

        assert result[free_tasks.REASON] == "cancelled"
        assert await _state(stack.db, directive) == md.STATE_CANCELLED
        assert await _state(stack.db, free) == md.STATE_ACTIVE
        assert stack.store.get(order.order_id).status \
            is OrderStatus.CANCELLED
    finally:
        free_tasks.reset()
        panel_handler._panel_service = None
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_free_kind_with_shop_obligation_id_is_a_formal_contradiction(
        tmp_path):
    """kind=free_task naming a shop-order id is refused with no side effect."""
    from services.shop_orders import OrderStatus
    from tests.test_shop_panel import BUYER as SHOP_BUYER
    from tests.test_shop_panel import CHAT as SHOP_CHAT

    stack, order, directive = await _shop_stack(tmp_path)
    panel_handler.setup_shop_panel(stack.service)
    try:
        sender = Sender()
        executor = md.build_tool_executor(
            None, bot=None, sender=sender, db=stack.db)
        free_tasks.setup(stack.db, executor=executor, sender=sender,
                         active_tools=lambda chat_id: (), clock=lambda: NOW)
        message = Message("отмени напоминание", message_id=956,
                          user_id=SHOP_BUYER)
        result = await free_tasks.submit_plan(
            _cancel_plan({"kind": "free_task",
                          "obligation_id": directive.directive_id}),
            message, chat_id=SHOP_CHAT, now=NOW + 1)

        assert result[free_tasks.REASON] == free_tasks.REASON_INVALID_TARGET
        assert result[free_tasks.SUPPRESS_WRITER] is True
        assert message.answers
        assert await _state(stack.db, directive) == md.STATE_ACTIVE
        assert stack.store.get(order.order_id).status is OrderStatus.EXECUTING
    finally:
        free_tasks.reset()
        panel_handler._panel_service = None
        await stack.db.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_another_chat_and_owner_targets_are_denied_without_side_effects(
        db):
    """Owner/chat scope is re-validated for a targeted cancel."""
    local = await _free(db, text="local", now=NOW - 5, key="local")
    foreign_chat = await _free(db, text="foreign-chat", now=NOW - 4,
                               chat=OTHER_CHAT, key="foreign-chat")
    foreign_owner = await _free(db, text="foreign-owner", now=NOW - 3,
                                owner=USER + 1, key="foreign-owner")

    sender = Sender()
    _setup(db, sender)
    # A local live obligation exists, so a foreign id is not "nothing active";
    # it is an unresolvable target and the user is asked, with no side effect.
    for target in (foreign_chat.directive_id, foreign_owner.directive_id):
        message = Message("отмени", message_id=957)
        result = await free_tasks.submit_plan(
            _cancel_plan({"kind": "free_task", "obligation_id": target}),
            message, chat_id=CHAT, now=NOW + 1)
        assert result[free_tasks.REASON] == "needs_clarification"
        assert free_tasks.CANCEL_DONE_TEXT not in message.answers

    assert await _state(db, local) == md.STATE_ACTIVE
    assert await _state(db, foreign_chat) == md.STATE_ACTIVE
    assert await _state(db, foreign_owner) == md.STATE_ACTIVE
