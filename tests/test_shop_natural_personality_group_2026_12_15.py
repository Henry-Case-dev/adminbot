"""Group natural checkout continuation — production conflict regression.

Owner incident (2026-12-14 20:55–20:58 UTC, group ``-1002661910336``):

* ``/shop`` opened a content-first personality draft in the group;
* the buyer's plain description hit ``pending_input`` in L1, which chose
  ordinary banter and Writer mocked the description instead of continuing the
  checkout;
* a reply to the bot's prompt carried Telegram's non-forum reply-chain
  ``message_thread_id`` (the root bot card id), while the draft had
  ``thread_id=None``; the exact scope check rejected the valid session, so the
  pre-L1 reply continuation and L1 open-checkout context were both empty.

These tests reproduce the real group Dispatcher/Update/Message path with the
real panel/session store, DirectChatService wiring and content-confirmation
flow.  Only the model boundary is a deterministic fixture: it proves routing,
state, scope and exact-once continuation, not real-model language quality.
The populated real-model simulator/live acceptance is separate evidence.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest
from aiogram.types import CallbackQuery, Chat, Message, PhotoSize, User

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_panel as panel
from services.direct_chat_service import (
    DirectChatService,
    DirectChatThrottle,
)
from services.shop_catalog import ProductKey
from tests.test_shop_acceptance_virtual_e2e import (
    DEFAULT_BUYER,
    DEFAULT_CHAT,
    make_stack as _acceptance_stack,
    settings_values as _acceptance_values,
)
from tests.support.virtual_semantic import EmptyMemorySeam

NOW = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)
BOT_USERNAME = "adminbot"
BUYER = int(DEFAULT_BUYER)
FOREIGN = 7002
CHAT = int(DEFAULT_CHAT)
PRIVATE_CHAT = 9001
TOPIC_A = 11
TOPIC_B = 22


class _MarkerCache:
    """In-memory smart-cache marker boundary (update-identity dedup)."""

    def __init__(self) -> None:
        self.markers: dict[str, str] = {}

    async def get_update_marker(self, key: str, ttl_seconds=None):
        return self.markers.get(key)

    async def set_update_marker(self, key: str, value: str, ttl_seconds=None):
        self.markers[key] = value
        return True


class _FakeL1:
    """Model boundary only: returns structured plans and records L1 context."""

    def __init__(self, plan=None, *, plans=None, text=None):
        self.plan = plan
        self.plans = list(plans) if plans is not None else None
        self.answer_text = text or "Обычный ответ Writer."
        self.l1_calls = 0
        self.steps: list[str] = []
        self.l1_messages: list = []

    def _payload(self, messages):
        if self.plans is not None:
            return self.plans.pop(0)
        if callable(self.plan):
            return self.plan(messages)
        return self.plan

    async def generate(self, messages, *, step=None, **kwargs):
        self.steps.append(str(step))
        if step == "l1_planner":
            self.l1_calls += 1
            self.l1_messages.append(messages)
            payload = self._payload(messages)
            if payload is None:
                return ""
            if isinstance(payload, str):
                return payload
            return json.dumps(payload, ensure_ascii=False)
        return self.answer_text


def _workspace_values() -> dict:
    values = _acceptance_values()
    values["shop.products.personality.pricing_mode"] = "tiers"
    values["shop.products.personality.tiers"] = [{
        "tier_id": "hour", "name": "Час", "duration_seconds": 3600,
        "price_xtr": 10, "order": 0,
    }]
    values["shop.products.personality_vote.pricing_mode"] = "tiers"
    values["shop.products.personality_vote.tiers"] = [{
        "tier_id": "vote-hour", "name": "Час", "duration_seconds": 3600,
        "price_xtr": 150, "order": 0,
    }]
    return values


@pytest.fixture(autouse=True)
def _isolate():
    from handlers import direct_chat as direct_module
    panel_handler.shop_panel_router._parent_router = None
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    direct_module.setup_direct_chat(None, None, None)
    yield
    panel_handler.shop_panel_router._parent_router = None
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    direct_module.setup_direct_chat(None, None, None)


async def _stack(tmp_path, *, values=None):
    stack = await _acceptance_stack(
        tmp_path, values=values if values is not None else _workspace_values())
    panel_handler.setup_shop_panel(stack.service)
    return stack


def _wire_direct(stack, llm, *, cache=None):
    from handlers.direct_chat import setup_direct_chat
    from handlers.shop_service_cancel import execute_service_request
    from services.summary_aliases import AliasResolver
    service = DirectChatService(
        EmptyMemorySeam(), stack.db, llm, AliasResolver("{}"),
        bot_id=stack.bot.id, bot_username=BOT_USERNAME,
        throttle=DirectChatThrottle(50, 0.0), tool_router=None,
        cache=cache,
        pending_session=panel_handler.try_pending_session,
        service_request=execute_service_request)
    setup_direct_chat(service, stack.bot.id, BOT_USERNAME)
    return service


def _message(text, user_id, message_id, *, chat_id=CHAT,
             chat_type="supergroup", reply_to=None, thread_id=None,
             forum=False, is_topic_message=None) -> Message:
    # Non-forum group messages may carry Telegram's reply-chain root in
    # ``message_thread_id`` while ``is_topic_message``/``is_forum`` are absent.
    return Message(
        message_id=int(message_id), date=NOW,
        chat=Chat(
            id=int(chat_id), type=chat_type,
            title="Тестовая" if chat_type != "private" else None,
            is_forum=True if forum else None),
        from_user=User(id=int(user_id), is_bot=False,
                       first_name=f"U{user_id}"),
        message_thread_id=thread_id,
        is_topic_message=(True if forum and thread_id is not None
                          else is_topic_message),
        text=text, reply_to_message=reply_to)


def _bot_message(message_id, *, chat_id=CHAT, text="вопрос магазина",
                 bot_id=42, thread_id=None) -> Message:
    return Message(
        message_id=int(message_id), date=NOW,
        chat=Chat(id=int(chat_id), type="supergroup", title="Тестовая"),
        from_user=User(id=int(bot_id), is_bot=True, first_name="Adminbot"),
        message_thread_id=thread_id, text=text)


def _callback(data, user_id, message_id, *, chat_id=CHAT,
              thread_id=None, forum=False, bot_id=42) -> CallbackQuery:
    msg_from = User(id=int(bot_id), is_bot=True, first_name="Adminbot")
    ephemeral = int(message_id) >= 50000
    msg_kwargs = {"message_id": 0 if ephemeral else int(message_id)}
    if ephemeral:
        msg_kwargs["ephemeral_message_id"] = int(message_id)
    return CallbackQuery(
        id=f"cb-{user_id}-{message_id}-{data}"[:60],
        from_user=User(id=int(user_id), is_bot=False, first_name=f"U{user_id}"),
        chat_instance="shop-group-regression",
        data=data,
        message=Message(
            date=NOW,
            chat=Chat(
                id=int(chat_id), type="supergroup", title="Тестовая",
                is_forum=True if forum else None),
            from_user=msg_from,
            message_thread_id=thread_id,
            is_topic_message=True if forum and thread_id is not None else None,
            text="panel", **msg_kwargs))


def _plan(**over) -> dict:
    base = {
        "action": "reply", "reaction": None, "response_act": "answer",
        "extent": "auto", "tone": "inherit", "emotional_mirroring": "none",
        "structure": "chat", "delivery_hint": "plain",
        "tool_policy": "none", "capabilities_needed": [],
        "needs_clarification": False, "clarification_target": None,
        "confidence": 0.9,
    }
    base.update(over)
    return base


def _personality_continue(text, *, relation="continue") -> dict:
    return _plan(
        request_kind="managed_service", service_id="personality",
        service_params={"description": text, "duration_seconds": 0,
                        "relation": relation})


def _ordinary_reply() -> dict:
    return _plan(
        action="reply", response_act="banter", request_kind="ordinary",
        service_params={"relation": "new"})


def _prompt_text(llm, index=-1) -> str:
    return "\n".join(
        str(m.get("content") or "")
        for m in llm.l1_messages[index] if isinstance(m, dict))


def _card_markup(entry: dict | None):
    return getattr((entry or {}).get("reply_markup"), "inline_keyboard", ()) or ()


def _card_data(entry: dict | None) -> list[str]:
    return [str(getattr(button, "callback_data", "") or "")
            for row in _card_markup(entry) for button in row
            if getattr(button, "callback_data", None)]


def _card_labels(entry: dict | None) -> list[str]:
    return [str(getattr(button, "text", "") or "")
            for row in _card_markup(entry) for button in row]


def _recent_cards(stack) -> list[dict]:
    entries = []
    for item in stack.session.messages:
        entries.append({"order": int(item.get("message_id") or 0),
                        "seq": int(item.get("seq") or 0),
                        "key": f"m:{item.get('message_id')}",
                        "receiver_user_id": None,
                        "text": str(item.get("text") or ""),
                        "reply_markup": item.get("reply_markup")})
    for item in stack.session.ephemeral_messages:
        entries.append({"order": int(item.get("ephemeral_message_id") or 0),
                        "seq": int(item.get("seq") or 0),
                        "key": f"e:{item.get('ephemeral_message_id')}",
                        "receiver_user_id": int(item.get("receiver_user_id") or 0),
                        "text": str(item.get("text") or ""),
                        "reply_markup": item.get("reply_markup")})
    for index, item in enumerate(stack.session.edited_messages):
        eph = int(item.get("ephemeral_message_id") or 0)
        mid = item.get("message_id")
        key = (f"e:{eph}" if eph else
               f"m:{mid}" if mid else f"edit:{index}")
        entries.append({"order": 10_000_000 + index,
                        "seq": int(item.get("seq") or 900000 + index),
                        "key": key,
                        "receiver_user_id": item.get("receiver_user_id"),
                        "text": str(item.get("text") or ""),
                        "reply_markup": item.get("reply_markup")})
    entries.sort(key=lambda item: (item.get("seq") or 0, item["order"]))
    return entries


def _latest_card_with(stack, prefix: str) -> dict | None:
    for entry in reversed(_recent_cards(stack)):
        if any(data.startswith(prefix) for data in _card_data(entry)):
            return entry
    return None


def _owner_ephemeral_id(session):
    for row in panel_handler._sessions.logical_deliveries(
            panel_handler._session_logical(session)):
        if row.recipient_role == "buyer" and row.ephemeral_message_id:
            return int(row.ephemeral_message_id)
    return int(session.session_message_id or 0)


async def _open_shop_window(stack, *, buyer=BUYER, message_id=1,
                            thread_id=None, forum=False):
    await stack.feed(message=_message(
        "/shop@adminbot", buyer, message_id,
        thread_id=thread_id, forum=forum))
    entries = [item for item in stack.session.ephemeral_messages
               if int(item.get("receiver_user_id") or 0) == int(buyer)]
    if not entries:
        panel_entry = stack.session.messages[-1]
        return int(panel_entry["message_id"])
    return int(entries[-1]["ephemeral_message_id"])


async def _open_product_on_main(stack, data, *, buyer=BUYER, message_id=1,
                                thread_id=None, forum=False):
    panel_id = await _open_shop_window(
        stack, buyer=buyer, message_id=message_id,
        thread_id=thread_id, forum=forum)
    await stack.feed(callback_query=_callback(
        data, buyer, panel_id, thread_id=thread_id, forum=forum,
        bot_id=stack.bot.id))
    return panel_handler._sessions.get(CHAT, buyer), panel_id


async def _open_product_via_card(stack, product_value, *,
                                 buyer=BUYER, message_id=1):
    panel_id = await _open_shop_window(
        stack, buyer=buyer, message_id=message_id)
    await stack.feed(callback_query=_callback(
        f"sp:p:{product_value}", buyer, panel_id, bot_id=stack.bot.id))
    card = _latest_card_with(stack, f"sp:start:{product_value}:")
    assert card is not None
    start_data = next(
        data for data in _card_data(card)
        if data.startswith(f"sp:start:{product_value}:"))
    await stack.feed(callback_query=_callback(
        start_data, buyer, panel_id, bot_id=stack.bot.id))
    return panel_handler._sessions.get(CHAT, buyer), panel_id


async def _open_shop_personality(stack):
    panel_id = await _open_shop_window(stack, buyer=BUYER, message_id=1)
    await stack.feed(callback_query=_callback(
        "sp:per", BUYER, panel_id, bot_id=stack.bot.id))
    start_entry = _latest_card_with(stack, "sp:start:personality:0")
    assert start_entry is not None
    start_data = next(
        data for data in _card_data(start_entry)
        if data.startswith("sp:start:personality:0"))
    await stack.feed(callback_query=_callback(
        start_data, BUYER, panel_id, bot_id=stack.bot.id))
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None
    assert session.stage == "awaiting_description"
    assert session.content_required is True
    session.session_message_id = _owner_ephemeral_id(session)
    return session, panel_id


# ---------------------------------------------------------------------------
# (a) plain description in populated group continues the same draft via L1
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
@pytest.mark.parametrize("description", [
    "Будь весёлой учительницей младших классов, которая обожает загадки.",
    "Стань сосредоточенным шахматным комментатором с сухим юмором.",
])
async def test_group_plain_description_continues_personality_checkout_once(
        tmp_path, description):
    cache = _MarkerCache()
    llm = _FakeL1(_personality_continue(description))
    stack = await _stack(tmp_path)
    _wire_direct(stack, llm, cache=cache)
    try:
        session, panel_id = await _open_shop_personality(stack)
        token = session.token
        prompt_id = session.session_message_id
        assert prompt_id is not None

        # Other participants are active in the group before/while the buyer
        # answers; their messages never touch this buyer's draft.
        await stack.feed(message=_message(
            "Всем привет, что нового?", FOREIGN, 150))
        assert panel_handler._sessions.get(CHAT, BUYER).token == token

        message = _message(description, BUYER, 200)
        await stack.feed(message=message)
        # Duplicate Telegram delivery of the exact same update is idempotent.
        await stack.feed(message=message)

        fresh = panel_handler._sessions.by_token_any(token)
        assert fresh is not None
        assert fresh.token == token, "a new draft replaced the open checkout"
        assert fresh.stage == "awaiting_content_confirm"
        assert fresh.description == description
        assert fresh.content_confirmed is False
        assert fresh.duration_seconds == 0
        assert llm.l1_calls == 1
        assert "l2_writer" not in llm.steps, (
            "ordinary Writer replied alongside the checkout continuation")
        assert not stack.orders.store.list_by_user(BUYER)
        assert not stack.session.invoices

        prompt = _prompt_text(llm)
        assert "Опиши, каким я должен стать." in prompt
        assert "услуга: personality" in prompt
        assert 'service_id="personality"' in prompt
        assert 'relation="continue"' in prompt
        assert "описать поручение: что сделать" not in prompt
        assert "Срок: 0 с" not in prompt

        cards = _recent_cards(stack)
        confirm = next(
            (item for item in reversed(cards)
             if "Меняем мою личность на:" in item["text"]
             and description in item["text"]
             and item.get("receiver_user_id") in (None, BUYER)),
            None)
        assert confirm is not None, "content confirmation card was not shown"
        assert "Все верно?" in confirm["text"]
        labels = _card_labels(confirm)
        assert "Да, изменить" in labels and "Отмена" in labels
        assert any(data.startswith("sp:cc:") for data in _card_data(confirm))
        assert any(data.startswith("sp:cx:") for data in _card_data(confirm))

        # «Да» confirms the content and opens real tariff choice without a
        # charge or order.
        yes_data = next(
            data for data in _card_data(confirm) if data.startswith("sp:cc:"))
        await stack.feed(callback_query=_callback(
            yes_data, BUYER, fresh.session_message_id or prompt_id,
            bot_id=stack.bot.id))
        confirmed = panel_handler._sessions.by_token_any(token)
        assert confirmed is not None
        assert confirmed.stage == "awaiting_duration"
        assert confirmed.content_confirmed is True
        assert not stack.orders.store.list_by_user(BUYER)
        assert not stack.session.invoices
    finally:
        await stack.close()


# ---------------------------------------------------------------------------
# (b) reply to the prompt with Telegram's non-forum reply-chain thread root
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_group_reply_with_reply_chain_thread_root_continues_pre_l1_once(
        tmp_path):
    cache = _MarkerCache()
    description = "Говори как спокойный экскурсовод по старым библиотекам."
    llm = _FakeL1(_personality_continue(description))
    stack = await _stack(tmp_path)
    _wire_direct(stack, llm, cache=cache)
    try:
        session, panel_id = await _open_shop_personality(stack)
        token = session.token
        prompt_id = session.session_message_id
        assert prompt_id is not None
        # Telegram puts the root bot card id into message_thread_id for a
        # reply chain in a non-forum supergroup; is_topic_message/is_forum stay
        # absent.  This must not be mistaken for a forum topic scope.
        bot_prompt = _bot_message(
            prompt_id, text="Опиши, каким я должен стать.",
            bot_id=stack.bot.id)
        reply = _message(
            description, BUYER, 201, reply_to=bot_prompt,
            thread_id=panel_id, is_topic_message=None)
        assert panel_handler._thread_id_of(reply) is None
        await stack.feed(message=reply)
        await stack.feed(message=reply)

        fresh = panel_handler._sessions.by_token_any(token)
        assert fresh is not None and fresh.token == token
        assert fresh.stage == "awaiting_content_confirm"
        assert fresh.description == description
        assert fresh.content_confirmed is False
        assert llm.l1_calls == 0, "reply-to-live-prompt is pre-L1 state"
        assert "l2_writer" not in llm.steps
        assert not stack.orders.store.list_by_user(BUYER)
        assert not stack.session.invoices
        cards = _recent_cards(stack)
        assert any(
            "Меняем мою личность на:" in item["text"]
            and description in item["text"]
            for item in cards)
    finally:
        await stack.close()


# ---------------------------------------------------------------------------
# (c) unrelated text stays ordinary; other participants are not captured
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_unrelated_buyer_text_is_answered_by_writer_and_keeps_draft(
        tmp_path):
    llm = _FakeL1(_ordinary_reply(), text="Норм, сам как?")
    stack = await _stack(tmp_path)
    _wire_direct(stack, llm)
    try:
        session, _panel_id = await _open_shop_personality(stack)
        token = session.token
        await stack.feed(message=_message("как сам вообще?", BUYER, 301))
        fresh = panel_handler._sessions.by_token_any(token)
        assert fresh is not None and fresh.token == token
        assert fresh.stage == "awaiting_description"
        assert fresh.description == ""
        assert llm.l1_calls == 1
        assert "l2_writer" in llm.steps
        assert any(
            item.get("text") == "Норм, сам как?"
            for item in stack.session.messages)
        assert not any(
            "Меняем мою личность на:" in str(item.get("text") or "")
            for item in stack.session.messages)
        assert not any(
            "Меняем мою личность на:" in str(item.get("text") or "")
            for item in stack.session.edited_messages)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_other_participant_is_answered_normally_and_not_captured(
        tmp_path):
    llm = _FakeL1(_ordinary_reply(), text="Привет, иностранец.")
    stack = await _stack(tmp_path)
    _wire_direct(stack, llm)
    try:
        session, _panel_id = await _open_shop_personality(stack)
        token = session.token
        # Plain text from another participant without an address is not a
        # trigger and never captured as the owner's description.
        await stack.feed(message=_message("просто болтаю", FOREIGN, 302))
        assert panel_handler._sessions.by_token_any(token).description == ""
        assert llm.l1_calls == 0
        # Addressed message from that participant is still answered normally.
        await stack.feed(message=_message(
            f"@{BOT_USERNAME} привет", FOREIGN, 303))
        assert llm.l1_calls == 1
        assert "l2_writer" in llm.steps
        assert "ОТКРЫТОЕ ОФОРМЛЕНИЕ" not in _prompt_text(llm)
        fresh = panel_handler._sessions.by_token_any(token)
        assert fresh is not None and fresh.token == token
        assert fresh.stage == "awaiting_description"
        assert fresh.description == ""
        assert not panel_handler._sessions.get(CHAT, FOREIGN)
        assert any(
            item.get("text") == "Привет, иностранец."
            for item in stack.session.messages)
    finally:
        await stack.close()


# ---------------------------------------------------------------------------
# (d) real forum topic isolation is preserved
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_forum_topic_isolation_preserved_with_real_forum_fields(
        tmp_path):
    llm = _FakeL1(_personality_continue("описание из темы А"))
    stack = await _stack(tmp_path)
    _wire_direct(stack, llm)
    try:
        # Open topic-A draft through the real /shop command and start callback
        # on the registered main window in a forum chat.
        session, _panel_id = await _open_product_on_main(
            stack, "sp:start:personality:0", message_id=500,
            thread_id=TOPIC_A, forum=True)
        assert session is not None and session.thread_id == TOPIC_A
        token = session.token
        other_topic = _message(
            "описание из темы Б", BUYER, 502,
            thread_id=TOPIC_B, forum=True)
        assert panel_handler._thread_id_of(other_topic) == TOPIC_B
        assert panel_handler.pending_input_trigger(other_topic) is None
        assert panel_handler.pending_input_context(
            CHAT, BUYER, thread_id=TOPIC_B) == ""
        assert panel_handler.pending_input_context(
            CHAT, BUYER, thread_id=TOPIC_A) != ""
        await stack.feed(message=other_topic)
        assert llm.l1_calls == 0
        fresh = panel_handler._sessions.by_token_any(token)
        assert fresh is not None and fresh.token == token
        assert fresh.thread_id == TOPIC_A
        assert fresh.description == ""

        same_topic = _message(
            "описание из темы А", BUYER, 503,
            thread_id=TOPIC_A, forum=True)
        assert panel_handler.pending_input_trigger(same_topic) == \
            "pending_input"
        await stack.feed(message=same_topic)
        fresh = panel_handler._sessions.by_token_any(token)
        assert fresh is not None and fresh.token == token
        assert fresh.stage == "awaiting_content_confirm"
        assert fresh.description == "описание из темы А"
        assert llm.l1_calls == 1
        assert not any(step == "l2_writer" for step in llm.steps)
    finally:
        await stack.close()


# ---------------------------------------------------------------------------
# (e) shared interactive products and window lifecycle
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_personality_vote_group_plain_description_reaches_content_confirm(
        tmp_path):
    description = "Сделай бота загадочным астрономом."
    llm = _FakeL1(_personality_continue(description))
    stack = await _stack(tmp_path)
    _wire_direct(stack, llm)
    try:
        session, _panel_id = await _open_product_on_main(
            stack, "sp:start:personality_vote:0", message_id=600)
        assert session is not None
        assert session.product_key is ProductKey.PERSONALITY_VOTE
        assert session.stage == "awaiting_description"
        token = session.token
        await stack.feed(message=_message(description, BUYER, 602))
        fresh = panel_handler._sessions.by_token_any(token)
        assert fresh is not None and fresh.token == token
        assert fresh.stage == "awaiting_content_confirm"
        assert fresh.description == description
        assert llm.l1_calls == 1
        assert "l2_writer" not in llm.steps
        prompt = _prompt_text(llm)
        assert "Опиши, какую личность предложить голосованию." in prompt
        assert "personality_vote" in prompt
        # SHOP-UNIVERSAL-AGENCY-01 exposes personality_vote as a canonical
        # natural start id, so the open vote draft keeps its own service_id
        # instead of the former fallback to the personality id.
        assert 'service_id="personality_vote"' in prompt
        cards = _recent_cards(stack)
        assert any(
            "Предлагаем новую личность:" in item["text"]
            and description in item["text"]
            for item in cards)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_task_and_moderation_contexts_use_canonical_questions(
        tmp_path):
    stack = await _stack(tmp_path)
    try:
        task = panel_handler._sessions.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.TASK,
            duration_seconds=0, stage="awaiting_description",
            panel_message_id=700, panel_message_from_bot=True)
        summary = panel_handler.open_checkout_summary(CHAT, BUYER)
        assert "Расскажи, что мне нужно сделать." in summary
        assert 'service_id="task"' in summary
        assert "Срок: 0 с" not in summary

        # A reply to the task prompt with a non-forum reply-chain root is an
        # explicit continuation (state pre-L1; no thread mismatch).
        prompt = _bot_message(task.session_message_id or 700,
                              text="Опишите поручение: ...")
        message = _message(
            "Напомни через час проверить чайник", BUYER, 701,
            reply_to=prompt, thread_id=700)
        fresh = panel_handler._sessions.get(CHAT, BUYER)
        assert panel_handler._active_session_for_message(message) is not None
        assert panel_handler._pending_session_accepts_text(
            message, fresh) is True

        # Moderation context carries its own canonical question, not the task
        # wording; its plain/reply continuation path shares the same scope.
        moderation = panel_handler._sessions.create(
            chat_id=CHAT, user_id=FOREIGN, product_key=ProductKey.MODERATION,
            duration_seconds=None, stage="awaiting_description",
            panel_message_id=710, panel_message_from_bot=True)
        mod_summary = panel_handler.open_checkout_summary(CHAT, FOREIGN)
        assert "Кого и как нужно ограничить?" in mod_summary
        assert "расскажи, что мне нужно сделать" not in mod_summary.lower()
        assert 'service_id="moderation"' in mod_summary
        mod_reply = _message(
            "замуть @u5005 на час", FOREIGN, 711,
            reply_to=_bot_message(710), thread_id=710)
        assert panel_handler._pending_session_accepts_text(
            mod_reply, moderation) is True
        assert panel_handler.pending_input_trigger(
            _message("на час", FOREIGN, 712)) == "pending_input"
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_avatar_photo_with_reply_chain_root_is_consumed_without_l1(
        tmp_path):
    llm = _FakeL1(_ordinary_reply(), text="не должен отвечать")
    stack = await _stack(tmp_path)
    _wire_direct(stack, llm)
    try:
        session, _panel_id = await _open_product_via_card(
            stack, "avatar", message_id=800)
        assert session is not None
        assert session.product_key is ProductKey.AVATAR
        assert session.stage == "awaiting_image"
        token = session.token
        prompt_id = session.session_message_id
        photo = PhotoSize(
            file_id="photo-avatar-test", file_unique_id="unique-photo-test",
            width=64, height=64)
        photo_message = Message(
            message_id=802, date=NOW,
            chat=Chat(id=CHAT, type="supergroup", title="Тестовая"),
            from_user=User(id=BUYER, is_bot=False, first_name="U"),
            message_thread_id=801,
            reply_to_message=_bot_message(prompt_id, bot_id=stack.bot.id),
            photo=[photo])
        assert panel_handler._thread_id_of(photo_message) is None
        await stack.feed(message=photo_message)
        fresh = panel_handler._sessions.by_token_any(token)
        assert fresh is not None and fresh.token == token
        assert fresh.stage == "preview"
        assert fresh.image_file_id == "photo-avatar-test"
        assert llm.l1_calls == 0
        assert "l2_writer" not in llm.steps
        assert not stack.orders.store.list_by_user(BUYER)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_two_buyers_in_group_have_independent_personality_confirmations(
        tmp_path):
    first_text = "Первый покупатель: стань добрым садовником."
    second_text = "Второй покупатель: стань строгим архивариусом."
    llm = _FakeL1(plans=[
        _personality_continue(first_text),
        _personality_continue(second_text),
    ])
    stack = await _stack(tmp_path)
    _wire_direct(stack, llm)
    try:
        first, _panel_a = await _open_product_on_main(
            stack, "sp:start:personality:0", buyer=BUYER, message_id=900)
        second, _panel_b = await _open_product_on_main(
            stack, "sp:start:personality:0", buyer=FOREIGN, message_id=901)
        assert first is not None and second is not None
        assert first.token != second.token

        await stack.feed(message=_message(first_text, BUYER, 903))
        await stack.feed(message=_message(second_text, FOREIGN, 904))
        first_after = panel_handler._sessions.by_token_any(first.token)
        second_after = panel_handler._sessions.by_token_any(second.token)
        assert first_after.stage == "awaiting_content_confirm"
        assert first_after.description == first_text
        assert second_after.stage == "awaiting_content_confirm"
        assert second_after.description == second_text
        assert llm.l1_calls == 2
        assert "l2_writer" not in llm.steps
        assert not stack.orders.store.list_by_user(BUYER)
        assert not stack.orders.store.list_by_user(FOREIGN)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_visual_window_expiry_keeps_draft_and_plain_answer_continues(
        tmp_path):
    clock = [NOW]
    description = "После окна: стань спокойным радиоведущим."
    llm = _FakeL1(_personality_continue(description))
    stack = await _stack(tmp_path)
    panel_handler.setup_shop_panel(
        stack.service, store=panel.SessionStore(now_fn=lambda: clock[0]))
    _wire_direct(stack, llm)
    try:
        session, _panel_id = await _open_shop_personality(stack)
        token = session.token
        assert session.session_message_id is not None
        clock[0] = NOW + timedelta(seconds=121)
        result = await panel_handler.sweep_shop_windows(now=clock[0])
        assert result["drafts"] == 1
        swept = panel_handler._sessions.by_token_any(token)
        assert swept is not None
        assert swept.stage == "awaiting_description"
        assert swept.session_message_id is None
        assert swept.window_lost is True
        assert swept.description == ""
        assert not stack.orders.store.list_by_user(BUYER)

        clock[0] = NOW + timedelta(seconds=130)
        await stack.feed(message=_message(description, BUYER, 1001))
        fresh = panel_handler._sessions.by_token_any(token)
        assert fresh is not None and fresh.token == token
        assert fresh.stage == "awaiting_content_confirm"
        assert fresh.description == description
        assert panel_handler._owner_delivery_for(
            panel_handler._session_logical(fresh)) is not None
        assert fresh.window_lost is False
        assert llm.l1_calls == 1
        assert "l2_writer" not in llm.steps
        assert any(
            "Меняем мою личность на:" in item["text"]
            and description in item["text"]
            for item in _recent_cards(stack))
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_window_lost_draft_continues_to_content_confirm(tmp_path):
    description = "Черновик после потери окна: стань музыкантом."
    llm = _FakeL1(_personality_continue(description))
    stack = await _stack(tmp_path)
    _wire_direct(stack, llm)
    try:
        session, _panel_id = await _open_shop_personality(stack)
        token = session.token
        panel_handler._sessions.clear_session_window(
            token, session.session_message_id)
        from services import shop_window_delivery as window_delivery
        await window_delivery.revoke_logical_window(
            panel_handler._sessions, stack.bot,
            panel_handler._session_logical(session), delete_now=True)
        lost = panel_handler._sessions.by_token_any(token)
        assert lost is not None
        assert lost.window_lost is True
        assert lost.session_message_id is None
        assert lost.stage == "awaiting_description"
        await stack.feed(message=_message(description, BUYER, 1101))
        fresh = panel_handler._sessions.by_token_any(token)
        assert fresh is not None and fresh.token == token
        assert fresh.stage == "awaiting_content_confirm"
        assert fresh.description == description
        assert panel_handler._owner_delivery_for(
            panel_handler._session_logical(fresh)) is not None
        assert fresh.window_lost is False
        assert llm.l1_calls == 1
        assert "l2_writer" not in llm.steps
        assert any(
            "Меняем мою личность на:" in item["text"]
            for item in _recent_cards(stack))
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_concurrent_duplicate_plain_update_is_processed_once(tmp_path):
    cache = _MarkerCache()
    description = "Конкурентный дубль: стань внимательным наставником."
    llm = _FakeL1(_personality_continue(description))
    stack = await _stack(tmp_path)
    _wire_direct(stack, llm, cache=cache)
    try:
        session, _panel_id = await _open_shop_personality(stack)
        token = session.token
        message = _message(description, BUYER, 1200)
        await asyncio.gather(
            stack.feed(message=message),
            stack.feed(message=message))
        fresh = panel_handler._sessions.by_token_any(token)
        assert fresh is not None and fresh.token == token
        assert fresh.stage == "awaiting_content_confirm"
        assert fresh.description == description
        assert llm.l1_calls == 1
        assert "l2_writer" not in llm.steps
        confirm_cards = [
            item for item in _recent_cards(stack)
            if "Меняем мою личность на:" in item["text"]
            and description in item["text"]
            and item.get("receiver_user_id") in (None, BUYER)
        ]
        assert len({item["key"] for item in confirm_cards}) == 1
        assert not stack.orders.store.list_by_user(BUYER)
        assert not stack.session.invoices
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_image_generation_checkout_is_not_a_pending_text_mode(
        tmp_path):
    llm = _FakeL1(_ordinary_reply(), text="Привет, отвечаю как обычно.")
    stack = await _stack(tmp_path)
    _wire_direct(stack, llm)
    try:
        session, _panel_id = await _open_product_via_card(
            stack, "image_generation", message_id=700)
        assert session is not None
        assert session.product_key is ProductKey.IMAGE_GENERATION
        assert session.stage == "preview"
        token = session.token
        assert panel_handler.pending_input_trigger(
            _message("просто текст", BUYER, 701)) is None
        assert panel_handler.pending_input_context(CHAT, BUYER) == ""
        await stack.feed(message=_message(
            f"@{BOT_USERNAME} привет", BUYER, 702))
        fresh = panel_handler._sessions.by_token_any(token)
        assert fresh is not None and fresh.token == token
        assert fresh.stage == "preview"
        assert llm.l1_calls == 1
        assert "l2_writer" in llm.steps
        assert not stack.orders.store.list_by_user(BUYER)
        assert not stack.session.invoices
    finally:
        await stack.close()
