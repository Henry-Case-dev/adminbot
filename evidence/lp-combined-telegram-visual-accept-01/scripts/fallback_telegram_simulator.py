#!/usr/bin/env python3
"""Independent visual/scenario verification for P0D-REPLY-DUPLICATION-QUALITY-01.

Runs the real product DirectChatService / aiogram Dispatcher on the existing
populated virtual Telegram stand (only the external model provider and
Telegram network are simulated; no production/live Telegram access).

Builds two durable virtual-sim runs:
  1. main: active vote, two different participants during simulated provider
     outage (neutral fallback each, reply to current message, one message per
     turn, no keyboard), duplicate redelivery, recovery to normal Writer reply;
  2. technical: concurrent duplicate update (one generation/reply), post-send
     failure injections (unexpected + LLMError) do not add a second emergency
     message, no fallback event emitted there.

The script only writes under evidence/p0d-reply-duplication-quality-visual/ and
/tmp/opencode. It does not edit product/test/workflow files.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("ADMINBOT_SKIP_DOTENV", "1")
sys.dont_write_bytecode = True

from aiogram.types import Chat, Message, User  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import Settings  # noqa: E402
from services import bot_persona  # noqa: E402
from services import hot_config as hot  # noqa: E402
from services import mca_events  # noqa: E402
from services import semantic_schedule  # noqa: E402
from services import shop_votes as votes  # noqa: E402
from services import turn_trace as ttrace  # noqa: E402
import services.direct_chat_service as _dcs  # noqa: E402
import services.factcheck_service as _fs  # noqa: E402
import services.negative_constraints as _nc  # noqa: E402
import services.summary_generator as _sg  # noqa: E402
import services.direct_context_composer as _dcomp  # noqa: E402
import services.model_capacity as _mcap  # noqa: E402
import services.agentic_events as _ae  # noqa: E402
import services.auto_budget as _ab  # noqa: E402
import services.config_migrations as _cm  # noqa: E402
import services.summary_hybrid_budget as _shb  # noqa: E402
import services.summary_l1_clusterizer as _sl1  # noqa: E402
import services.summary_fact_package as _sfp  # noqa: E402
from services.llm_client import LLMAuthError, LLMError  # noqa: E402
from services.smart_cache import SmartCache  # noqa: E402
from services.smartmodule_phrases import (  # noqa: E402
    CHAT_ERROR_PHRASES,
    CHAT_LLM_DOWN_PHRASES,
)
from tests.qnd_fakes import FakeQuantumSource  # noqa: E402
from tests.support.virtual_semantic import (  # noqa: E402
    DEFAULT_CHAT,
    build_semantic_stack,
)
from tests.support.virtual_telegram_log import start_run  # noqa: E402
from tests.support.virtual_telegram_sim import (  # noqa: E402
    DEFAULT_BUYER,
    DEFAULT_OWNER,
    VirtualParticipant,
    latest_vote,
    publish_via_worker,
)

EVIDENCE = Path(__file__).resolve().parents[1]
TMP_ROOT = Path("/tmp/opencode/lp-combined-telegram-visual-accept-01")
TMP_ROOT.mkdir(parents=True, exist_ok=True)
RUNS_ROOT = EVIDENCE / "raw" / "telegram-sim-runs"
JSON_DIR = EVIDENCE / "json"
CHECKS_DIR = EVIDENCE / "checks"
CODE_CANDIDATE = "d04d56a435767df12dfc498ef97bf93f7f748251"
BASE_COMMIT = "07235661b729fe23d00f59b62b5f6c1907ed57d8"
EVIDENCE_HEAD = "07235661b729fe23d00f59b62b5f6c1907ed57d8"
CODE_CANDIDATE_TREE = "b199fae45ac18f1dfc5a1cadf2341784647e5932"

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
    VirtualParticipant(FEDYA, "member", first_name="Федя", username="u13"),
    VirtualParticipant(SOLID_OLYA, "member", first_name="Оля-2",
                       username="u14"),
    VirtualParticipant(BOT_ID, "bot", first_name="Бот",
                       username=BOT_USERNAME),
)

VERSION_META = {
    "repo": str(ROOT),
    "commit": CODE_CANDIDATE,
    "dirty": False,
    "worktree_head": EVIDENCE_HEAD,
    "code_candidate_tree": CODE_CANDIDATE_TREE,
    "note": ("product code/tests identical to code candidate 1e22471b; only "
             "evidence/ files added at evidence HEAD"),
}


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
    """External model boundary only: typed L1 plan + Writer text.

    Provider failure is raised as the same LLMAuthError shape observed in the
    production incident (403 insufficient_user_quota), without any network
    call. No product handler/service is replaced.
    """

    def __init__(self) -> None:
        self._chat_model = "deepseek/deepseek-v4.1-flash-1017-uncensored"
        self._base_url = "https://nano-gpt.com/api/v1"
        self._fallback_model = "deepseek-v4.1-flash"
        self.fail_l1 = False
        self.fail_l2 = False
        self.reply_text = "Снова на связи, всё в порядке."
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
            return self.reply_text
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


class EventCapture:
    """Spy around the existing mca_events.emit_mca_event contract point.

    Calls the real emit function so the built/sanitized event is observed,
    and records both the raw call fields and the returned built event.
    """

    def __init__(self) -> None:
        self.original = mca_events.emit_mca_event
        self.calls: list[dict] = []

    def install(self) -> None:
        mca_events.emit_mca_event = self.spy  # type: ignore[assignment]

    def restore(self) -> None:
        mca_events.emit_mca_event = self.original  # type: ignore[assignment]

    def spy(self, event_name: str, *, outcome: str, **fields):
        raw = {"event_name": event_name, "outcome": outcome, **fields}
        try:
            built = self.original(event_name, outcome=outcome, **fields)
        except Exception:  # pragma: no cover - fail-open observation
            built = None
        self.calls.append({"raw": raw, "built": built})
        return built

    def named(self, event_name: str) -> list[dict]:
        return [item for item in self.calls
                if item["raw"].get("event_name") == event_name]

    def built_named(self, event_name: str) -> list[dict]:
        return [item["built"] for item in self.calls
                if item["raw"].get("event_name") == event_name
                and isinstance(item["built"], dict)]


def _json_safe(value):
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


def _participant(user_id: int) -> VirtualParticipant:
    for item in PEOPLE:
        if int(item.user_id) == int(user_id):
            return item
    return VirtualParticipant(user_id=int(user_id), role="member",
                              first_name=f"U{int(user_id)}")


def _chat() -> Chat:
    return Chat(id=DEFAULT_CHAT, type="supergroup",
                title="Виртуальная тестовая")


def _user(user_id: int, *, is_bot: bool = False) -> User:
    participant = _participant(user_id)
    return User(
        id=int(user_id), is_bot=bool(is_bot),
        first_name=participant.first_name or f"U{int(user_id)}",
        last_name=participant.last_name or "",
        username=participant.username)


def _message(backend, message_id: int, user_id: int, text: str, *,
             reply_to: Message | None = None) -> Message:
    moment = datetime.fromtimestamp(int(backend.stack.clock["now"]),
                                    tz=timezone.utc)
    return Message(
        message_id=int(message_id), date=moment, chat=_chat(),
        from_user=_user(user_id), text=text, reply_to_message=reply_to)


def _bot_message(backend, message_id: int, text: str = "") -> Message:
    moment = datetime.fromtimestamp(int(backend.stack.clock["now"]),
                                    tz=timezone.utc)
    return Message(
        message_id=int(message_id), date=moment, chat=_chat(),
        from_user=_user(BOT_ID, is_bot=True), text=text)


async def _open_active_vote(semantic) -> object:
    outcome = await semantic.intake.describe(
        user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
        product_key="moderation", text="замуть u11 на 300 секунд")
    assert outcome.preview is not None, outcome
    preview = dict(outcome.preview or {})
    confirmed = await semantic.intake.confirm(
        user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
        session_id=outcome.session_id,
        expected_fingerprint=str(preview.get("fingerprint") or ""))
    assert confirmed.order_id, confirmed
    await publish_via_worker(semantic.stack)
    return latest_vote(semantic.stack, confirmed.order_id)


async def _send_user(run, semantic, user_id: int, name: str,
                     message_id: int, text: str, *,
                     reply_to: Message | None = None) -> Message:
    event_data = {
        "user_id": int(user_id), "name": name,
        "message_id": int(message_id), "text": text,
    }
    if reply_to is not None:
        event_data["reply_to_message_id"] = int(reply_to.message_id)
    run.event("user_message", source="virtual_participant", **event_data)
    message = _message(semantic, message_id, user_id, text,
                       reply_to=reply_to)
    await semantic.stack.feed(message=message)
    return message


def _rows_since(semantic, before: int) -> list[dict]:
    return [dict(item) for item in semantic.stack.session.messages[before:]]


async def _ledger_rows(semantic) -> list[dict]:
    cursor = await semantic.stack.db.db.execute(
        "SELECT tg_message_id, output_kind, content_text, "
        "parent_message_ref, correlation_id FROM mca_bot_outputs "
        "WHERE chat_id = ? ORDER BY output_id", (int(DEFAULT_CHAT),))
    rows = await cursor.fetchall()
    return [dict(row) for row in rows]


def _no_keyboard(row: dict) -> bool:
    return row.get("reply_markup") is None


def _copy_audit(text: str) -> dict:
    has_url = bool(re.search(r"https?://|www\.", text, re.I))
    has_id = bool(re.search(r"\b\d[\d:._-]{2,}\b|[A-Za-z0-9_]{8,}", text))
    has_tech = bool(re.search(
        r"error|trace|token|api|http|llm|exception|stack|timeout|provider|"
        r"fallback|модел[ьи]|провайдер|ошибк|тайм-аут", text, re.I))
    return {
        "text": text,
        "chars": len(text),
        "in_neutral_pool": text in CHAT_LLM_DOWN_PHRASES,
        "in_aggressive_pool": text in CHAT_ERROR_PHRASES,
        "has_url": has_url,
        "looks_like_internal_id": has_id,
        "has_technical_jargon": has_tech,
        "single_paragraph": "\n" not in text,
    }


async def _build(semantic_tmp: Path, model: ChatModel):
    semantic_tmp.mkdir(parents=True, exist_ok=True)
    semantic = await build_semantic_stack(
        semantic_tmp, participants=PEOPLE, llm=model, price=0, seed=7,
        strict=False)
    cache = SmartCache(semantic.stack.path)
    semantic.direct._cache = cache
    return semantic, cache


async def scenario_main(tmp_root: Path) -> dict:
    run = start_run(
        scenario="lp-combined-tg-neutral-fallback", seed=7,
        config={
            "mode": "deterministic",
            "surface": "telegram-direct-chat",
            "chat_size": len(PEOPLE),
            "provider_failure": "simulated at external model boundary",
            "telegram": "virtual populated chat (not live Telegram)",
            "note": ("combined candidate d04d56a4; test-isolation flags from tests/conftest.py for the "
                     "non-system2/non-asap suites; product handlers/services "
                     "and virtual Telegram transport are real"),
        },
        expected=("Нейтральный in-character ответ при недоступности модели, "
                  "адресованный текущему сообщению; ровно один ответ на ход; "
                  "голосование и клавиатуры не затронуты; после "
                  "восстановления — обычный ответ Writer"),
        version=VERSION_META, root=RUNS_ROOT)
    model = ChatModel()
    semantic = None
    cache = None
    capture = EventCapture()
    capture.install()
    try:
        semantic, cache = await _build(tmp_root / "main", model)
        run.attach_session(semantic.stack.session)
        semantic.stack.run_log = run

        run.event("user_message", source="virtual_participant",
                  user_id=DEFAULT_BUYER, name="Покупатель",
                  message_id=5000, text="замуть u11 на 300 секунд")
        vote = await _open_active_vote(semantic)
        poll_before = semantic.stack.session.poll_snapshot(vote.poll_id)
        vote_state_before = semantic.stack.vote_store.get(vote.vote_id).state
        run.check("Голосование открыто до сбоя",
                  expected=True,
                  actual=(poll_before["is_closed"] is False
                          and vote_state_before == votes.VOTE_OPEN))
        run.event("vote_state_snapshot", source="scenario_check",
                  poll_id=vote.poll_id, is_closed=poll_before["is_closed"],
                  state=str(vote_state_before))

        # ── Provider outage for two different participants ─────────────
        model.fail_l1 = True
        model.fail_l2 = True
        model.reply_text = "Да, снова на связи, всё в порядке."

        before = len(semantic.stack.session.messages)
        await _send_user(run, semantic, OLYA, "Оля", 5101,
                         "Бот, что там с планом на вечер?")
        rows = _rows_since(semantic, before)
        run.check("Оля: ровно один ответ на сообщение",
                  expected=1, actual=len(rows))
        fallback1 = rows[0] if rows else {}
        run.check("Оля: ответ адресован её текущему сообщению",
                  expected=5101,
                  actual=fallback1.get("reply_to_message_id"))
        run.check("Оля: нейтральная фраза CHAT_LLM_DOWN_PHRASES",
                  expected=True,
                  actual=fallback1.get("text") in CHAT_LLM_DOWN_PHRASES)
        run.check("Оля: не агрессивная CHAT_ERROR_PHRASES",
                  expected=True,
                  actual=fallback1.get("text") not in CHAT_ERROR_PHRASES)
        run.check("Оля: текст ответа",
                  expected="нейтральная in-character фраза",
                  actual=fallback1.get("text", ""), ok=True)
        run.check("Оля: ответ без клавиатуры",
                  expected=True, actual=_no_keyboard(fallback1))
        run.check("Оля: правильный чат-получатель",
                  expected=DEFAULT_CHAT, actual=fallback1.get("chat_id"))

        # Second participant replies to the bot's fallback message (natural
        # reply-to-bot trigger) instead of repeating the keyword form.
        bot_parent = _bot_message(semantic, int(fallback1.get("message_id") or 0),
                                  str(fallback1.get("text") or ""))
        before = len(semantic.stack.session.messages)
        await _send_user(run, semantic, LILYA, "Лиля", 5102,
                         "Спасибо. А ты сам как, держишься?",
                         reply_to=bot_parent)
        rows = _rows_since(semantic, before)
        run.check("Лиля: ровно один ответ на сообщение",
                  expected=1, actual=len(rows))
        fallback2 = rows[0] if rows else {}
        run.check("Лиля: ответ адресован её текущему сообщению",
                  expected=5102,
                  actual=fallback2.get("reply_to_message_id"))
        run.check("Лиля: нейтральная фраза CHAT_LLM_DOWN_PHRASES",
                  expected=True,
                  actual=fallback2.get("text") in CHAT_LLM_DOWN_PHRASES)
        run.check("Лиля: не агрессивная CHAT_ERROR_PHRASES",
                  expected=True,
                  actual=fallback2.get("text") not in CHAT_ERROR_PHRASES)
        run.check("Лиля: текст ответа",
                  expected="нейтральная in-character фраза",
                  actual=fallback2.get("text", ""), ok=True)
        run.check("Лиля: ответ без клавиатуры",
                  expected=True, actual=_no_keyboard(fallback2))
        run.check("Лиля: правильный чат-получатель",
                  expected=DEFAULT_CHAT, actual=fallback2.get("chat_id"))

        # Duplicate sequential redelivery of the same failed update must not
        # add a second fallback message.
        fallback_events_before = len(capture.named("direct_fallback_delivery"))
        before = len(semantic.stack.session.messages)
        dup = _message(semantic, 5102, LILYA,
                       "Спасибо. А ты сам как, держишься?",
                       reply_to=bot_parent)
        await semantic.stack.feed(message=dup)
        run.check("Повторная доставка того же update не добавила ответ",
                  expected=0,
                  actual=len(semantic.stack.session.messages) - before)
        run.check("Повторная доставка не добавила fallback-событие",
                  expected=fallback_events_before,
                  actual=len(capture.named("direct_fallback_delivery")))

        # Vote/keyboard state untouched by the outage dialogue.
        poll_after = semantic.stack.session.poll_snapshot(vote.poll_id)
        vote_state_after = semantic.stack.vote_store.get(vote.vote_id).state
        run.check("Голосование не изменилось во время сбоя",
                  expected=True,
                  actual=(poll_after == poll_before
                          and vote_state_after == vote_state_before
                          and vote_state_after == votes.VOTE_OPEN))

        # No false success: generation/delivery stages stay skipped.
        writer_events = capture.built_named("direct_turn_writer")
        delivery_events = capture.built_named("direct_turn_delivery")
        run.check("Writer не отмечен успешным на аварийных ходах",
                  expected=True,
                  actual=bool(writer_events)
                  and all(e.get("outcome") == "skipped"
                          for e in writer_events))
        run.check("Генеративная доставка не отмечена успешной",
                  expected=True,
                  actual=bool(delivery_events)
                  and all(e.get("outcome") == "skipped"
                          for e in delivery_events))

        fallback_ids = [fallback1.get("message_id"),
                        fallback2.get("message_id")]
        ledger = await _ledger_rows(semantic)
        run.check("Аварийные фразы не записаны как ответ модели",
                  expected=True,
                  actual=all(row["tg_message_id"] not in fallback_ids
                             for row in ledger))

        # Fallback delivery event contract.
        fallback_calls = capture.named("direct_fallback_delivery")
        run.check("direct_fallback_delivery: два события",
                  expected=2, actual=len(fallback_calls))
        run.check("direct_fallback_delivery: оба success",
                  expected=True,
                  actual=all(item["built"] and item["built"].get("outcome")
                             == "success" for item in fallback_calls))
        event_ids = []
        event_fields_ok = True
        event_no_raw_text = True
        event_trace_ids = []
        event_records = []
        for index, item in enumerate(fallback_calls):
            raw = item["raw"]
            built = item["built"] or {}
            usage_raw = raw.get("usage_json") or {}
            try:
                usage_built = json.loads(built.get("usage_json") or "{}")
            except Exception:
                usage_built = {}
            phrase = (fallback1 if index == 0 else fallback2).get("text", "")
            expected_id = fallback_ids[index]
            event_ids.append(usage_raw.get("tg_message_id"))
            event_trace_ids.append(built.get("trace_id"))
            fields_ok = (
                usage_raw.get("tg_message_id") == expected_id
                and usage_built.get("tg_message_id") == expected_id
                and usage_built.get("fallback_kind") == "llm_error"
                and usage_built.get("phrase_digest") == ttrace.text_digest(phrase)
                and usage_built.get("phrase_chars") == len(phrase)
                and bool(built.get("trace_id"))
                and built.get("component") == "direct_chat"
                and built.get("stage") == "fallback"
                and str(built.get("chat_id")) == str(DEFAULT_CHAT)
                and built.get("level") in ("INFO", "WARN", "ERROR")
            )
            event_fields_ok = event_fields_ok and fields_ok
            serialized = json.dumps([raw, built], ensure_ascii=False,
                                    default=str)
            if phrase and phrase in serialized:
                event_no_raw_text = False
            event_records.append({
                "raw": _json_safe(raw),
                "built": _json_safe(built),
                "phrase_digest_expected": ttrace.text_digest(phrase),
                "phrase_chars_expected": len(phrase),
                "raw_text_absent": bool(phrase) and phrase not in serialized,
            })
        run.check("direct_fallback_delivery: tg_message_id фактических сообщений",
                  expected=fallback_ids, actual=event_ids)
        run.check("direct_fallback_delivery: digest/длина/reason/trace",
                  expected=True, actual=event_fields_ok)
        run.check("direct_fallback_delivery: нет raw-текста",
                  expected=True, actual=event_no_raw_text)
        run.check("direct_fallback_delivery: trace не пустой и различается",
                  expected=True,
                  actual=(all(bool(x) for x in event_trace_ids)
                          and len(set(event_trace_ids)) == 2))

        # Recovery: provider is back; normal Writer reply to current message.
        model.fail_l1 = False
        model.fail_l2 = False
        model.reply_text = "Да, снова на связи, всё в порядке."
        before = len(semantic.stack.session.messages)
        writers_before = len(model.writer_calls)
        await _send_user(run, semantic, OLYA, "Оля", 5103,
                         "Бот, ты снова на связи? Расскажи про утренний чай.")
        rows = _rows_since(semantic, before)
        run.check("Восстановление: ровно один обычный ответ",
                  expected=1, actual=len(rows))
        recovered = rows[0] if rows else {}
        run.check("Восстановление: ответ относится к текущему сообщению",
                  expected=True,
                  actual=recovered.get("reply_to_message_id") in (None, 5103))
        run.check("Восстановление: обычный ответ Writer, не аварийная фраза",
                  expected=True,
                  actual=(bool(recovered.get("text"))
                          and recovered.get("text") not in CHAT_LLM_DOWN_PHRASES
                          and recovered.get("text") not in CHAT_ERROR_PHRASES
                          and "снова на связи" in str(recovered.get("text"))))
        run.check("Восстановление: Writer вызван для нового хода",
                  expected=writers_before + 1,
                  actual=len(model.writer_calls))
        run.check("Восстановление: Writer-запрос содержит текущий вопрос",
                  expected=True,
                  actual=("утренний чай" in str(
                      model.writer_calls[-1]["messages"])
                      if model.writer_calls else False))
        ledger = await _ledger_rows(semantic)
        run.check("Восстановление: ответ Writer в ledger",
                  expected=True,
                  actual=any(row["tg_message_id"] == recovered.get("message_id")
                             and "снова на связи" in
                             str(row.get("content_text") or "")
                             for row in ledger))
        run.check("Голосование остаётся открытым после восстановления",
                  expected=True,
                  actual=(semantic.stack.vote_store.get(vote.vote_id).state
                          == votes.VOTE_OPEN))
        run.event("vote_state_snapshot", source="scenario_check",
                  poll_id=vote.poll_id,
                  is_closed=semantic.stack.session.poll_snapshot(
                      vote.poll_id)["is_closed"],
                  state=str(semantic.stack.vote_store.get(vote.vote_id).state))

        verdict = "PASS" if all(c["ok"] for c in run.checks) else "FAIL"
        final_state = semantic.stack.session.export_state()
        summary = run.finish(verdict, virtual_state=final_state)

        messages = [dict(item) for item in semantic.stack.session.messages]
        # Keep only safe serializable fields from messages.
        transcript = [{
            "chat_id": m.get("chat_id"),
            "message_id": m.get("message_id"),
            "text": m.get("text"),
            "reply_to_message_id": m.get("reply_to_message_id"),
            "has_reply_markup": m.get("reply_markup") is not None,
        } for m in messages]
        copy_audit = [_copy_audit(str(fallback1.get("text") or "")),
                      _copy_audit(str(fallback2.get("text") or ""))]
        payload = {
            "run_id": run.run_id,
            "verdict": verdict,
            "summary": summary,
            "checks": run.checks,
            "messages": transcript,
            "fallback_message_ids": fallback_ids,
            "fallback_messages": [fallback1.get("text"), fallback2.get("text")],
            "recovered_message": recovered.get("text"),
            "copy_audit": copy_audit,
            "fallback_events": event_records,
            "model_calls": {
                "l1_calls": len(model.l1_calls),
                "writer_calls": len(model.writer_calls),
                "background_calls": len(model.background_calls),
            },
            "ignored_or_irrelevant_event_count": len(capture.calls),
        }
        (JSON_DIR / "telegram_fallback_main.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        (JSON_DIR / "telegram_fallback_events.json").write_text(
            json.dumps(event_records, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        (JSON_DIR / "telegram_fallback_copy_audit.json").write_text(
            json.dumps(copy_audit, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        return {"run_id": run.run_id, "verdict": verdict,
                "checks": len(run.checks),
                "failed": summary["failed_checks"]}
    finally:
        capture.restore()
        if cache is not None:
            await cache.close()
        if semantic is not None:
            await semantic.close()
        semantic_schedule.reset_source()
        bot_persona.set_global_name_cache("")
        hot.set_config_cache(None)
        mca_events.reset_pending()


async def scenario_technical(tmp_root: Path) -> dict:
    run = start_run(
        scenario="lp-combined-tg-delivery-dedup", seed=9,
        config={
            "mode": "deterministic",
            "surface": "telegram-direct-chat",
            "chat_size": len(PEOPLE),
            "provider_failure": "not needed (normal model boundary)",
            "telegram": "virtual populated chat (not live Telegram)",
            "injected_faults": [
                "concurrent duplicate Telegram update delivery",
                "post-send persistence failure (RuntimeError) after text send",
                "post-send persistence failure (LLMError) after text send",
            ],
        },
        expected=("Одновременный дубль update даёт один ответ; сбой после "
                  "фактической отправки не добавляет второе аварийное "
                  "сообщение"),
        version=VERSION_META, root=RUNS_ROOT)
    model = ChatModel()
    model.reply_text = "Всё в порядке, отвечаю как обычно."
    semantic = None
    cache = None
    capture = EventCapture()
    capture.install()
    try:
        semantic, cache = await _build(tmp_root / "technical", model)
        run.attach_session(semantic.stack.session)
        semantic.stack.run_log = run
        service = semantic.direct

        # ── Concurrent duplicate of the same update identity ───────────
        run.event("user_message", source="virtual_participant",
                  user_id=OLYA, name="Оля", message_id=5201,
                  text="Бот, привет, как дела?")
        writers_before = len(model.writer_calls)
        before = len(semantic.stack.session.messages)
        first = _message(semantic, 5201, OLYA, "Бот, привет, как дела?")
        retry = _message(semantic, 5201, OLYA, "Бот, привет, как дела?")
        await asyncio.gather(semantic.stack.feed(message=first),
                             semantic.stack.feed(message=retry))
        rows = _rows_since(semantic, before)
        run.check("Одновременный дубль update: ровно один ответ",
                  expected=1, actual=len(rows))
        run.check("Одновременный дубль update: ровно один вызов Writer",
                  expected=1, actual=len(model.writer_calls) - writers_before)
        run.check("Одновременный дубль update: зафиксирован dedup hit",
                  expected=True,
                  actual=bool(capture.built_named("DIRECT_UPDATE_DEDUP_HIT")))

        # ── Post-send failure (unexpected exception branch) ────────────
        original_remember = service.remember_bot_reply
        fallback_before = len(capture.named("direct_fallback_delivery"))

        async def _raise_runtime(*args, **kwargs):
            raise RuntimeError("post-send persistence failure")

        service.remember_bot_reply = _raise_runtime  # type: ignore[assignment]
        try:
            before = len(semantic.stack.session.messages)
            await _send_user(run, semantic, LILYA, "Лиля", 5202,
                             "Бот, что скажешь про погоду?")
            rows = _rows_since(semantic, before)
        finally:
            service.remember_bot_reply = original_remember  # type: ignore[assignment]
        post1 = rows[0] if rows else {}
        run.check("Post-send сбой (unexpected): ровно одно сообщение",
                  expected=1, actual=len(rows))
        run.check("Post-send сбой (unexpected): нет второй аварийной фразы",
                  expected=True,
                  actual=(bool(rows)
                          and post1.get("text") not in CHAT_LLM_DOWN_PHRASES
                          and post1.get("text") not in CHAT_ERROR_PHRASES))
        run.check("Post-send сбой (unexpected): текст обычного ответа",
                  expected=model.reply_text, actual=post1.get("text"))

        # ── Post-send failure (LLMError branch) ────────────────────────
        async def _raise_llm(*args, **kwargs):
            raise LLMError("post-send llm error injection")

        service.remember_bot_reply = _raise_llm  # type: ignore[assignment]
        try:
            before = len(semantic.stack.session.messages)
            await _send_user(run, semantic, FEDYA, "Федя", 5203,
                             "Бот, а завтра будет солнце?")
            rows = _rows_since(semantic, before)
        finally:
            service.remember_bot_reply = original_remember  # type: ignore[assignment]
        post2 = rows[0] if rows else {}
        run.check("Post-send сбой (LLMError): ровно одно сообщение",
                  expected=1, actual=len(rows))
        run.check("Post-send сбой (LLMError): нет второй аварийной фразы",
                  expected=True,
                  actual=(bool(rows)
                          and post2.get("text") not in CHAT_LLM_DOWN_PHRASES
                          and post2.get("text") not in CHAT_ERROR_PHRASES))
        run.check("Post-send сбой (LLMError): текст обычного ответа",
                  expected=model.reply_text, actual=post2.get("text"))
        run.check("Post-send сбои: direct_fallback_delivery не отправлялся",
                  expected=fallback_before,
                  actual=len(capture.named("direct_fallback_delivery")))

        verdict = "PASS" if all(c["ok"] for c in run.checks) else "FAIL"
        summary = run.finish(
            verdict, virtual_state=semantic.stack.session.export_state())
        technical_events = {
            "direct_fallback_delivery": [
                _json_safe(item) for item in
                capture.built_named("direct_fallback_delivery")],
            "DIRECT_UPDATE_DEDUP_HIT": [
                _json_safe(item) for item in
                capture.built_named("DIRECT_UPDATE_DEDUP_HIT")],
            "direct_turn_writer_outcomes": [
                {"event_name": e.get("event_name"), "outcome": e.get("outcome"),
                 "trace_id": e.get("trace_id")}
                for e in capture.built_named("direct_turn_writer")],
            "direct_turn_delivery_outcomes": [
                {"event_name": e.get("event_name"), "outcome": e.get("outcome"),
                 "trace_id": e.get("trace_id"),
                 "usage_json": e.get("usage_json")}
                for e in capture.built_named("direct_turn_delivery")],
        }
        messages = [dict(item) for item in semantic.stack.session.messages]
        payload = {
            "run_id": run.run_id,
            "verdict": verdict,
            "summary": summary,
            "checks": run.checks,
            "messages": [{
                "chat_id": m.get("chat_id"),
                "message_id": m.get("message_id"),
                "text": m.get("text"),
                "reply_to_message_id": m.get("reply_to_message_id"),
                "has_reply_markup": m.get("reply_markup") is not None,
            } for m in messages],
            "technical_events": technical_events,
            "model_calls": {
                "l1_calls": len(model.l1_calls),
                "writer_calls": len(model.writer_calls),
                "background_calls": len(model.background_calls),
            },
        }
        (JSON_DIR / "telegram_fallback_technical.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        return {"run_id": run.run_id, "verdict": verdict,
                "checks": len(run.checks),
                "failed": summary["failed_checks"]}
    finally:
        capture.restore()
        if cache is not None:
            await cache.close()
        if semantic is not None:
            await semantic.close()
        semantic_schedule.reset_source()
        bot_persona.set_global_name_cache("")
        hot.set_config_cache(None)
        mca_events.reset_pending()


def _apply_test_isolation_flags() -> dict:
    """Match tests/conftest.py isolation for non-system2/non-asap suites.

    Returns previous values for restoration.
    """
    classes = {Settings, type(_dcs.settings), type(_fs.settings),
               type(_nc.settings), type(_sg.settings), type(_dcomp.settings),
               type(_mcap.settings), type(_ae.settings), type(_ab.settings),
               type(_cm.settings), type(_shb.settings), type(_sl1.settings),
               type(_sfp.settings)}
    names = (
        "SYSTEM2_FACTCHECK_ENABLED", "SYSTEM2_SUMMARY_ENABLED",
        "SYSTEM2_DIRECT_ENABLED", "SYSTEM2_VALIDATOR_LOOP_ENABLED",
        "TELEGRAM_SEND_GUARD_ENABLED",
        "DIRECT_CONTEXT_COMPOSER_ENABLED", "DIRECT_SILENT_ACK_ENABLED",
        "MODEL_CAPACITY_RESOLVER_ENABLED", "AUTO_BUDGET_RESOLVER_ENABLED",
        "DIRECT_LLM_REACTION_ENABLED",
        "DIRECT_LLM_DECISION_ENABLED", "SUMMARY_SEMANTIC_REDUCTION_ENABLED",
        "PERSONA_ENABLED",
    )
    previous = {}
    for cls in classes:
        for name in names:
            if hasattr(cls, name):
                previous[(cls, name)] = getattr(cls, name)
                setattr(cls, name, False)
    return previous


def _restore_settings(previous: dict) -> None:
    for (cls, name), value in previous.items():
        setattr(cls, name, value)


async def main() -> int:
    JSON_DIR.mkdir(parents=True, exist_ok=True)
    CHECKS_DIR.mkdir(parents=True, exist_ok=True)
    RUNS_ROOT.mkdir(parents=True, exist_ok=True)
    previous_settings = _apply_test_isolation_flags()
    semantic_schedule.set_source(FakeQuantumSource(default=0.0))
    hot.set_config_cache(None)
    bot_persona.set_global_name_cache("")
    mca_events.reset_pending()
    ttrace.reset()
    logging.basicConfig(level=logging.INFO)
    # Silence noisy libraries while keeping product warnings/errors visible.
    for noisy in ("aiosqlite", "httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    results = {}
    try:
        with tempfile.TemporaryDirectory(prefix="lp_combined_tg_fallback_",
                                         dir=TMP_ROOT) as temp:
            tmp_root = Path(temp)
            results["main"] = await scenario_main(tmp_root)
            results["technical"] = await scenario_technical(tmp_root)
    finally:
        _restore_settings(previous_settings)
        semantic_schedule.reset_source()
        bot_persona.set_global_name_cache("")
        hot.set_config_cache(None)
        mca_events.reset_pending()
        ttrace.reset()

    (JSON_DIR / "telegram_fallback_manifest.json").write_text(
        json.dumps({
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "code_candidate": CODE_CANDIDATE,
            "code_candidate_tree": CODE_CANDIDATE_TREE,
            "base": BASE_COMMIT,
            "evidence_head": EVIDENCE_HEAD,
            "results": results,
        }, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0 if all(r["verdict"] == "PASS" for r in results.values()) else 2


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
