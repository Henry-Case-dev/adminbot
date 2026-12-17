"""P0D-REPLY-DUPLICATION-QUALITY-01 — populated virtual chat (matrix D01).

Production read-only correlation of the two identical bot replies in the
screenshot found two distinct direct-chat turns (19:47:24 and 19:48:07 UTC;
source messages 1283988/1283995 by two different participants) whose L1/L2
calls failed on NanoGPT 402 + APINet 403.  The canonical authorial
error-fallback pool ``CHAT_ERROR_PHRASES`` independently selected the same
phrase twice; per owner correction 2026-12-16 that coincidence is not itself a
defect and the owner-authored pool/tonality/random choice is restored.  The P0D
technical fixes (atomic update claim, delivery identity, reply binding,
post-delivery suppression, diagnostics) remain.

This suite drives the real direct-chat path on the existing populated virtual
Telegram stand (aiogram Dispatcher, DirectChatService, L1 Planner, Writer,
SmartCache, Telegram transport).  Only the external model and Telegram network
are simulated; handlers, stores, routing and transport stay real.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from aiogram.exceptions import TelegramRetryAfter
from aiogram.types import (
    Chat,
    Message,
    MessageEntity,
    MessageOriginUser,
    User,
)

from config.settings import Settings
from services import mca_events
from services import shop_votes as votes
from services.llm_client import LLMAuthError
from services.smart_cache import SmartCache
from services.smartmodule_phrases import (
    CHAT_ERROR_PHRASES,
    CHAT_LLM_DOWN_PHRASES,
)
from tests.support.virtual_semantic import (
    DEFAULT_CHAT,
    build_semantic_stack,
)
from tests.support.virtual_telegram_sim import (
    DEFAULT_BUYER,
    DEFAULT_OWNER,
    VirtualParticipant,
    latest_vote,
    publish_via_worker,
)

pytestmark = pytest.mark.asyncio

BOT_USERNAME = "adminbot"
BOT_ID = 42
OLYA = 11
LILYA = 12
FEDYA = 13
SOLID_OLYA = 14

PEOPLE = (
    VirtualParticipant(DEFAULT_OWNER, "owner", first_name="Владелец",
                       username="owner"),
    VirtualParticipant(DEFAULT_BUYER, "member", first_name="Покупатель",
                       username="buyer"),
    VirtualParticipant(OLYA, "member", first_name="Оля", username="u11"),
    VirtualParticipant(LILYA, "member", first_name="Лиля", username="u12"),
    VirtualParticipant(FEDYA, "member", first_name="Ф", username="u13"),
    VirtualParticipant(SOLID_OLYA, "member", first_name="Оля-2",
                       username="u14"),
    VirtualParticipant(BOT_ID, "bot", first_name="Бот",
                       username=BOT_USERNAME),
)


def _plan_json() -> str:
    return json.dumps({
        "action": "reply", "reaction": None,
        "response_act": "answer", "extent": "auto", "tone": "inherit",
        "emotional_mirroring": "none", "structure": "chat",
        "delivery_hint": "plain", "tool_policy": "none",
        "capabilities_needed": [], "needs_clarification": False,
        "clarification_target": None, "confidence": 0.9,
        "request_kind": "ordinary",
    }, ensure_ascii=False)


def _current_question(messages) -> str:
    for item in reversed(list(messages or ())):
        if not isinstance(item, dict) or item.get("role") != "user":
            continue
        content = str(item.get("content") or "")
        match = re.search(r"<Current_Question>(.*?)</Current_Question>",
                          content, re.S)
        if match:
            return match.group(1).strip()
        return content[-400:]
    return ""


class ChatModel:
    """External model boundary only: typed L1 plan + Writer text."""

    def __init__(self) -> None:
        self._chat_model = "deepseek/deepseek-v4.1-flash-1017-uncensored"
        self._base_url = "https://nano-gpt.com/api/v1"
        self._fallback_model = "deepseek-v4.1-flash"
        self.fail_l1 = False
        self.fail_l2 = False
        self.l1_calls: list[dict] = []
        self.writer_calls: list[dict] = []
        self.background_calls: list[dict] = []

    async def generate(self, messages, temperature=None, chat_id=None,
                       module=None, step=None, correlation_id=None,
                       **kwargs):
        record = {
            "step": step, "messages": messages,
            "chat_id": chat_id, "module": module,
            "correlation_id": correlation_id,
        }
        if step == "l1_planner":
            self.l1_calls.append(record)
            if self.fail_l1:
                raise LLMAuthError(
                    "LLM auth failed (403): "
                    "https://apinet.cloud/v1/chat/completions | "
                    "insufficient_user_quota")
            return _plan_json()
        if step == "l2_writer":
            self.writer_calls.append(record)
            if self.fail_l2:
                raise LLMAuthError(
                    "LLM auth failed (403): "
                    "https://apinet.cloud/v1/chat/completions | "
                    "insufficient_user_quota")
            question = _current_question(messages)
            return f"ответ по запросу {question}"
        return "служебный ответ"

    async def generate_background(self, messages, *, purpose,
                                  deadline=None, max_attempts=None,
                                  **kwargs):
        self.background_calls.append({"purpose": purpose,
                                      "messages": messages})
        if purpose == "shop_moderation_intent":
            return json.dumps({
                "capability": "mute", "duration_seconds": 300,
                "target_mention": "Оля", "needs_clarification": False,
            }, ensure_ascii=False)
        return "{}"


def _participant(user_id: int) -> VirtualParticipant:
    for item in PEOPLE:
        if int(item.user_id) == int(user_id):
            return item
    return VirtualParticipant(user_id=int(user_id), role="member",
                              first_name=f"U{int(user_id)}")


def _chat() -> Chat:
    return Chat(id=DEFAULT_CHAT, type="supergroup", title="Виртуальная тестовая")


def _user(user_id: int, *, is_bot: bool = False) -> User:
    participant = _participant(user_id)
    return User(
        id=int(user_id), is_bot=bool(is_bot),
        first_name=participant.first_name or f"U{int(user_id)}",
        last_name=participant.last_name or "",
        username=participant.username)


def _message(backend, message_id: int, user_id: int, text: str, *,
             reply_to: Message | None = None,
             entities: list[MessageEntity] | None = None,
             forward_origin=None) -> Message:
    moment = datetime.fromtimestamp(int(backend.stack.clock["now"]),
                                    tz=timezone.utc)
    return Message(
        message_id=int(message_id), date=moment, chat=_chat(),
        from_user=_user(user_id), text=text,
        entities=entities, forward_origin=forward_origin,
        reply_to_message=reply_to)


def _bot_message(backend, message_id: int, text: str = "сообщение бота") -> Message:
    moment = datetime.fromtimestamp(int(backend.stack.clock["now"]),
                                    tz=timezone.utc)
    return Message(
        message_id=int(message_id), date=moment, chat=_chat(),
        from_user=_user(BOT_ID, is_bot=True), text=text)


async def _open_active_vote(backend) -> object:
    outcome = await backend.intake.describe(
        user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
        product_key="moderation", text="замуть u11 на 300 секунд")
    assert outcome.preview is not None, outcome
    preview = dict(outcome.preview or {})
    confirmed = await backend.intake.confirm(
        user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
        session_id=outcome.session_id,
        expected_fingerprint=str(preview.get("fingerprint") or ""))
    assert confirmed.order_id, confirmed
    await publish_via_worker(backend.stack)
    return latest_vote(backend.stack, confirmed.order_id)


def _events_named(events, name: str):
    return [item for item in events if item.get("event_name") == name]


def _ledger_rows(backend, chat_id: int = DEFAULT_CHAT):
    async def _read():
        cursor = await backend.stack.db.db.execute(
            "SELECT tg_message_id, output_kind, content_text, "
            "parent_message_ref, correlation_id FROM mca_bot_outputs "
            "WHERE chat_id = ? ORDER BY output_id", (int(chat_id),))
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]
    return _read()


@pytest.fixture
def captured_events(monkeypatch):
    seen: list[dict] = []

    def spy(event_name, *, outcome, **fields):
        seen.append({"event_name": event_name, "outcome": outcome, **fields})
        return None

    monkeypatch.setattr(mca_events, "emit_mca_event", spy)
    return seen


@pytest_asyncio.fixture
async def backend(tmp_path, monkeypatch, captured_events):
    monkeypatch.setattr(Settings, "PERSONA_ENABLED", False)
    model = ChatModel()
    semantic = await build_semantic_stack(
        tmp_path, participants=PEOPLE, llm=model, price=0, seed=7,
        strict=False)
    cache = SmartCache(semantic.stack.path)
    semantic.direct._cache = cache
    try:
        yield semantic, model, cache, captured_events
    finally:
        await cache.close()
        await semantic.close()


async def test_populated_chat_binds_author_and_reply_and_keeps_vote(
        backend, caplog):
    semantic, model, _cache, events = backend
    stack = semantic.stack
    caplog.set_level(logging.INFO, logger="services.direct_chat_service")

    vote = await _open_active_vote(semantic)
    poll_before = stack.session.poll_snapshot(vote.poll_id)
    vote_state_before = stack.vote_store.get(vote.vote_id).state
    assert poll_before["is_closed"] is False
    assert vote_state_before == votes.VOTE_OPEN

    reply_ids: list[int] = []
    before = len(stack.session.messages)
    msg_olya = _message(semantic, 5001, OLYA,
                        "Бот, что скажешь про TOPIC_ONE?")
    await stack.feed(message=msg_olya)
    replies = stack.session.messages[before:]
    assert len(replies) == 1
    assert replies[0]["reply_to_message_id"] in (None, 5001)
    assert "TOPIC_ONE" in replies[0]["text"]
    first_reply = replies[0]["text"]
    reply_ids.append(replies[0]["message_id"])
    assert len(model.l1_calls) >= 1 and len(model.writer_calls) == 1

    before = len(stack.session.messages)
    msg_lilya = _message(
        semantic, 5002, LILYA,
        "Согласна, TOPIC_TWO тоже важный",
        reply_to=_bot_message(semantic, 5000))
    await stack.feed(message=msg_lilya)
    replies = stack.session.messages[before:]
    assert len(replies) == 1
    assert replies[0]["reply_to_message_id"] in (None, 5002)
    assert "TOPIC_TWO" in replies[0]["text"]
    second_reply = replies[0]["text"]
    reply_ids.append(replies[0]["message_id"])
    assert second_reply != first_reply
    assert len(model.writer_calls) == 2

    before = len(stack.session.messages)
    msg_fedya = _message(
        semantic, 5003, FEDYA,
        "@adminbot что думаешь про TOPIC_THREE?",
        entities=[MessageEntity(type="mention", offset=0,
                                length=len("@adminbot"))])
    await stack.feed(message=msg_fedya)
    replies = stack.session.messages[before:]
    assert len(replies) == 1
    assert replies[0]["reply_to_message_id"] in (None, 5003)
    assert "TOPIC_THREE" in replies[0]["text"]
    reply_ids.append(replies[0]["message_id"])
    assert replies[0]["text"] != second_reply
    assert len(model.writer_calls) == 3
    # The Writer prompt for this turn really carried the current question.
    assert "TOPIC_THREE" in str(model.writer_calls[-1]["messages"])

    # A human-to-human reply without addressing the bot is not hijacked.
    before = len(stack.session.messages)
    calls_before = len(model.writer_calls)
    human_parent = _message(semantic, 5004, LILYA,
                            "я про TOPIC_FOUR писала")
    user_to_user = _message(
        semantic, 5005, OLYA,
        "Лиля, это к тебе про TOPIC_FOUR",
        reply_to=human_parent)
    await stack.feed(message=user_to_user)
    assert len(stack.session.messages) == before
    assert len(model.writer_calls) == calls_before

    # Reposts/forwards never become the participant's own command.
    before = len(stack.session.messages)
    now = datetime.fromtimestamp(int(stack.clock["now"]), tz=timezone.utc)
    forwarded = _message(
        semantic, 5006, SOLID_OLYA,
        "Бот, пересланный TOPIC_FIVE",
        forward_origin=MessageOriginUser(
            date=now, sender_user=_user(LILYA)))
    await stack.feed(message=forwarded)
    assert len(stack.session.messages) == before
    assert len(model.writer_calls) == calls_before

    # Ordinary unaddressed chatter does not trigger direct chat.
    await stack.feed(message=_message(semantic, 5007, FEDYA,
                                      "просто болтовня про TOPIC_SIX"))
    assert len(stack.session.messages) == before
    assert len(model.writer_calls) == calls_before

    # Active voting state was not touched by the dialogue.
    assert stack.session.poll_snapshot(vote.poll_id) == poll_before
    assert stack.vote_store.get(vote.vote_id).state == vote_state_before

    contexts = [_payload for _payload in (
        e.get("usage_json") or {} for e in _events_named(
            events, "direct_turn_context"))]
    by_source = {int(p.get("source_message_id")): p for p in contexts
                 if p.get("source_message_id") is not None}
    assert by_source[5001]["source_author_id"] == OLYA
    assert by_source[5002]["source_author_id"] == LILYA
    assert by_source[5002]["reply_to_message_id"] == 5000
    assert by_source[5002]["reply_to_author_id"] == BOT_ID
    assert by_source[5003]["source_author_id"] == FEDYA
    assert 5005 not in by_source and 5006 not in by_source and 5007 not in by_source
    assert len(by_source) == 3

    writer_events = _events_named(events, "direct_turn_writer")
    delivery_events = _events_named(events, "direct_turn_delivery")
    assert len(writer_events) == 3 and len(delivery_events) == 3
    delivered_ids = []
    for event in delivery_events:
        delivery = (event.get("usage_json") or {}).get("delivery") or {}
        assert delivery.get("outcome") == "success"
        delivered_ids.extend(delivery.get("tg_message_ids") or [])
    assert set(delivered_ids) == set(reply_ids)

    log_text = "\n".join(record.getMessage() for record in caplog.records)
    assert "[direct] triggered" in log_text
    assert "[direct] l2 writer" in log_text
    assert "[direct] reply sent" in log_text


async def test_outage_fallback_is_honest_and_recovery_is_fresh(
        backend, caplog):
    semantic, model, _cache, events = backend
    stack = semantic.stack
    caplog.set_level(logging.INFO, logger="services.direct_chat_service")

    model.fail_l1 = True
    model.fail_l2 = True
    before = len(stack.session.messages)
    await stack.feed(message=_message(
        semantic, 5101, OLYA, "Бот, TOPIC_DOWN_ONE что там?"))
    replies = stack.session.messages[before:]
    assert len(replies) == 1
    assert replies[0]["reply_to_message_id"] == 5101
    assert replies[0]["text"] in CHAT_ERROR_PHRASES
    assert replies[0]["text"] not in CHAT_LLM_DOWN_PHRASES
    fallback_id = replies[0]["message_id"]

    before = len(stack.session.messages)
    await stack.feed(message=_message(
        semantic, 5102, LILYA, "Бот, TOPIC_DOWN_TWO расскажи"))
    replies = stack.session.messages[before:]
    assert len(replies) == 1
    assert replies[0]["reply_to_message_id"] == 5102
    assert replies[0]["text"] in CHAT_ERROR_PHRASES
    assert replies[0]["text"] not in CHAT_LLM_DOWN_PHRASES
    second_fallback_id = replies[0]["message_id"]

    # No Writer completion / successful generated delivery is faked.
    writer_events = _events_named(events, "direct_turn_writer")
    assert writer_events and all(e.get("outcome") == "skipped"
                                 for e in writer_events)
    delivery_events = _events_named(events, "direct_turn_delivery")
    assert delivery_events and all(e.get("outcome") == "skipped"
                                   for e in delivery_events)
    fallback_events = _events_named(events, "direct_fallback_delivery")
    assert len(fallback_events) == 2
    assert all(e.get("outcome") == "success" for e in fallback_events)
    fallback_ids = [(e.get("usage_json") or {}).get("tg_message_id")
                    for e in fallback_events]
    assert fallback_ids == [fallback_id, second_fallback_id]
    assert all((e.get("usage_json") or {}).get("fallback_kind") == "llm_error"
               for e in fallback_events)

    # Fallback replies do not enter the generated-output ledger as model output.
    ledger = await _ledger_rows(semantic)
    assert all(row["tg_message_id"] not in (fallback_id, second_fallback_id)
               for row in ledger)

    # Duplicate delivery of the same failed update is idempotent.
    before = len(stack.session.messages)
    fallback_before = len(_events_named(events, "direct_fallback_delivery"))
    await stack.feed(message=_message(
        semantic, 5102, LILYA, "Бот, TOPIC_DOWN_TWO расскажи"))
    assert len(stack.session.messages) == before
    assert len(_events_named(events,
                             "direct_fallback_delivery")) == fallback_before

    # Provider recovered: the next turn is a real Writer reply to the current
    # participant/message, not an old or fallback answer.
    model.fail_l1 = False
    model.fail_l2 = False
    before = len(stack.session.messages)
    await stack.feed(message=_message(
        semantic, 5103, OLYA, "Бот, после восстановления TOPIC_UP?"))
    replies = stack.session.messages[before:]
    assert len(replies) == 1
    assert replies[0]["reply_to_message_id"] in (None, 5103)
    assert "TOPIC_UP" in replies[0]["text"]
    assert replies[0]["text"] not in CHAT_LLM_DOWN_PHRASES
    assert replies[0]["text"] not in CHAT_ERROR_PHRASES
    recovered_id = replies[0]["message_id"]
    assert len(model.writer_calls) >= 1
    ledger = await _ledger_rows(semantic)
    assert any(row["tg_message_id"] == recovered_id and "TOPIC_UP" in
               (row["content_text"] or "") for row in ledger)

    log_text = "\n".join(record.getMessage() for record in caplog.records)
    assert "[direct] LLM failed" in log_text
    assert "[direct] fallback phrase success" in log_text
    assert f"tg_message_id={fallback_id}" in log_text
    assert f"tg_message_id={second_fallback_id}" in log_text
    assert "[direct] l2 writer" in log_text
    assert "[direct] reply sent" in log_text


async def test_concurrent_duplicate_update_and_delivery_retry(
        backend, monkeypatch, caplog):
    semantic, model, _cache, events = backend
    stack = semantic.stack
    caplog.set_level(logging.INFO, logger="smartmodule_utils")

    # Two concurrent deliveries of the same Telegram message identity must
    # produce exactly one generation and one outbound reply.
    before = len(stack.session.messages)
    writers_before = len(model.writer_calls)
    first = _message(semantic, 5201, LILYA, "Бот, TOPIC_DUP привет?")
    retry_copy = _message(semantic, 5201, LILYA, "Бот, TOPIC_DUP привет?")
    await asyncio.gather(stack.feed(message=first),
                         stack.feed(message=retry_copy))
    replies = stack.session.messages[before:]
    assert len(replies) == 1
    assert replies[0]["reply_to_message_id"] in (None, 5201)
    assert "TOPIC_DUP" in replies[0]["text"]
    assert len(model.writer_calls) == writers_before + 1
    assert _events_named(events, "DIRECT_UPDATE_DEDUP_HIT")

    # Telegram 429 on send: existing retry path delivers once, not twice.
    original_send = stack.session._virtual_SendMessage
    retry_state = {"failed": False}

    async def flaky_send(bot, method):
        text = str(getattr(method, "text", "") or "")
        if "TOPIC_RETRY" in text and not retry_state["failed"]:
            retry_state["failed"] = True
            raise TelegramRetryAfter(method=method,
                                     message="Too Many Requests",
                                     retry_after=0)
        return await original_send(bot, method)

    monkeypatch.setattr(stack.session, "_virtual_SendMessage", flaky_send)
    before = len(stack.session.messages)
    await stack.feed(message=_message(
        semantic, 5202, OLYA, "Бот, TOPIC_RETRY проверка?"))
    replies = stack.session.messages[before:]
    assert retry_state["failed"] is True
    assert len(replies) == 1
    assert replies[0]["reply_to_message_id"] in (None, 5202)
    assert "TOPIC_RETRY" in replies[0]["text"]
    log_text = "\n".join(record.getMessage() for record in caplog.records)
    assert "TelegramRetryAfter" in log_text


async def test_claim_update_marker_is_atomic(tmp_path):
    cache = SmartCache(str(tmp_path / "claim.db"))
    try:
        results = await asyncio.gather(*[
            cache.claim_update_marker("direct_update\x00race", "1",
                                      ttl_seconds=60)
            for _ in range(16)
        ])
        assert sum(1 for item in results if item) == 1
        assert await cache.claim_update_marker(
            "direct_update\x00race", "1", ttl_seconds=60) is False
        assert await cache.get_update_marker(
            "direct_update\x00race", ttl_seconds=60) == "1"
    finally:
        await cache.close()
