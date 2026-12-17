"""NOSTALGIA-OUTPUT-TRUNCATION-01 (owner P0, 2026-12-18).

Regression coverage for the class of defect fixed by removing mechanical
truncation of generated user-facing replies:
* no NOSTALGIA_MAX_SEND_CHARS / memory.nostalgia_max_send_chars plumbing
  (settings, catalog, UI/overrides read path);
* clean_llm_text preserves paragraphs/formatting and never caps;
* ordinary delivery, legacy nostalgia delivery and unified initiative
  delivery preserve the full model text for <400, >400 and >4096 chars;
* >4096 is split by the existing Telegram splitter without content loss;
* provider finish_reason=length uses existing services/l2_continuation.py;
  an incomplete continuation is not published as a finished reply.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from config.settings import settings
from services import hot_config as hot
from services import mca_events, mca_gates
from services import mca_intents as mi
from services import nostalgia_worker as nw
from services import param_catalog as pc
from services.database import DatabaseService
from services.direct_chat_service import DirectChatService, handle_initiative
from services.llm_client import LLMCompletion
from services.nostalgia_prompts import clean_llm_text

ROOT = Path(__file__).resolve().parent.parent
CHAT = -1004482340693  # production «Нейрохуйня» incident chat
BOT_ID = 8802473181


class _Hot:
    def __init__(self, values=None):
        self.values = dict(values or {})

    def get(self, key, default=None):
        return self.values.get(key, default)


class _FakeBot:
    def __init__(self, *, fail=None, reply_prefix=1):
        self.id = BOT_ID
        self.fail = fail
        self.calls: list[tuple[int, str]] = []
        self._msg_id = reply_prefix

    async def send_message(self, chat_id, text, **kwargs):
        if self.fail is not None:
            raise self.fail
        self.calls.append((int(chat_id), str(text)))
        self._msg_id += 1
        return SimpleNamespace(message_id=self._msg_id)


class _FakeLLM:
    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    async def generate(self, messages, temperature=None, **kwargs):
        self.calls.append((messages, temperature))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    async def generate_worker(self, role, messages, temperature=None):
        return await self.generate(messages, temperature=temperature)


def _word_text(target: int) -> str:
    """Stable prose of at least target chars with spaces (single spaces)."""
    words = ["воспоминание", "старый", "эпизод", "история", "разговор"]
    out: list[str] = []
    size = 0
    index = 0
    while size < target:
        word = f"{words[index % len(words)]}{index}"
        out.append(word)
        size += len(word) + 1
        index += 1
    text = " ".join(out)
    return text


def _paragraph_text(target: int, *, paragraphs: int = 4) -> str:
    """Stable prose >= target chars with blank-line paragraph breaks."""
    per = max(80, target // max(2, paragraphs))
    return "\n\n".join(_word_text(per) for _ in range(max(2, paragraphs)))


async def _db(tmp_path, name="nost_out.db") -> DatabaseService:
    db = DatabaseService(str(tmp_path / name))
    await db.initialize()
    return db


def _set_hot_and_reset():
    hot.set_config_cache(_Hot())


@pytest.fixture(autouse=True)
def _clean_events():
    mca_events.reset_pending()
    hot.set_config_cache(None)
    yield
    mca_events.reset_pending()
    hot.set_config_cache(None)


# ── 1. plumbing removed ─────────────────────────────────────────────────────

def test_no_nostalgia_max_send_chars_in_active_surfaces():
    assert not hasattr(settings, "NOSTALGIA_MAX_SEND_CHARS")
    assert "NOSTALGIA_MAX_SEND_CHARS" not in pc.REGISTRY
    assert pc.get_by_pg_key("memory.nostalgia_max_send_chars") is None
    # Active runtime surfaces must not contain the removed key/parameter.
    for rel in ("config", "services", "handlers", "web"):
        root = ROOT / rel
        for path in root.rglob("*"):
            if not path.is_file() or path.suffix not in (
                    ".py", ".js", ".html", ".json"):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            assert "NOSTALGIA_MAX_SEND_CHARS" not in text, path
            assert "max_send_chars" not in text, path
    # Generated registry artifacts and committed baselines must not resurrect
    # the removed parameter; generator --check must stay green.
    for rel in (
        "plans/docs/param-registry-round1025.tsv",
        "plans/docs/screen-map-round1025.md",
        "plans/docs/param-registry-round1025.meta.md",
        "tests/fixtures/round1025/catalog_baseline.json",
        "tests/fixtures/round1025/f8_baseline.json",
    ):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "NOSTALGIA_MAX_SEND_CHARS" not in text, rel
        assert "max_send_chars" not in text, rel
    from tools import gen_param_registry_round1025 as gen
    assert gen.run_check() == 0


def test_chunk_text_preserves_paragraphs_across_boundaries():
    body = _paragraph_text(4500, paragraphs=4)
    assert len(body) > mi.CHUNK_LIMIT
    chunks = mi.chunk_text(body)
    assert len(chunks) >= 2
    assert all(len(chunk) <= mi.CHUNK_LIMIT for chunk in chunks)
    assert "".join(chunks) == body
    assert "".join(chunks).count("\n\n") == body.count("\n\n")
    assert len("".join(chunks).split("\n\n")) == 4


def test_clean_llm_text_preserves_formatting_and_never_caps():
    raw = "  первый абзац\n\n  второй  абзац\r\nтретья строка  "
    assert clean_llm_text(raw) == "первый абзац\n\n  второй  абзац\nтретья строка"
    long_text = "слово " * 300 + "конец"
    assert clean_llm_text(long_text) == long_text
    assert len(clean_llm_text(long_text)) > 400


# ── 2. ordinary Direct delivery keeps full text / chunks >4096 ──────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("size", [80, 1200, 5200])
async def test_direct_delivery_preserves_ordinary_reply_and_splits_long(
        monkeypatch, size):
    async def _no_sleep(*_a, **_k):
        return None

    monkeypatch.setattr("services.smartmodule_utils.asyncio.sleep", _no_sleep)
    monkeypatch.setattr("services.telegram_send._maybe_sanitize", lambda t: t)
    bot = _FakeBot()
    text = _word_text(size)
    await DirectChatService._send_direct_answer(bot, CHAT, text, None)
    assert bot.calls
    assert all(len(chunk) <= 4096 for _, chunk in bot.calls)
    chunks = [chunk for _, chunk in bot.calls]
    assert " ".join(chunks) == text
    assert " ".join(" ".join(chunks).split()) == " ".join(text.split())
    if size > 4096:
        assert len(chunks) >= 2


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [420, 1200, 5200])
async def test_direct_delivery_preserves_paragraphs(monkeypatch, size):
    async def _no_sleep(*_a, **_k):
        return None

    monkeypatch.setattr("services.smartmodule_utils.asyncio.sleep", _no_sleep)
    monkeypatch.setattr("services.telegram_send._maybe_sanitize", lambda t: t)
    bot = _FakeBot()
    text = _paragraph_text(size, paragraphs=4)
    assert len(text) > size and text.count("\n\n") == 3
    await DirectChatService._send_direct_answer(bot, CHAT, text, None)
    chunks = [chunk for _, chunk in bot.calls]
    assert chunks
    assert all(len(chunk) <= 4096 for chunk in chunks)
    reconstructed = " ".join(chunks)
    assert reconstructed == text
    assert reconstructed.count("\n\n") == text.count("\n\n")
    assert len(reconstructed.split("\n\n")) == len(text.split("\n\n"))
    if size > 4096:
        assert len(chunks) >= 2


# ── 3. legacy nostalgia delivery: no cap, >400, >4096 split ────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("size", [80, 411, 5200])
async def test_nostalgia_legacy_delivery_preserves_full_long_reply(
        tmp_path, monkeypatch, size):
    db = await _db(tmp_path, f"nost_legacy_{size}.db")
    try:
        now = 1_800_000_000
        monkeypatch.setattr(nw, "_now_ts", lambda: now)
        monkeypatch.setattr(nw, "_local_hour", lambda ts, tz=None: 12)
        monkeypatch.setattr(nw, "_intent_delegation_enabled", lambda: False)
        _set_hot_and_reset()
        hot.set_config_cache(_Hot({
            "memory.nostalgia_enabled": True,
            # stale removed parameter must be ignored if it remains in DB/cache
            "memory.nostalgia_max_send_chars": 100,
        }))
        # Silent chat + a year-old message.
        await db.save_smart_message(1, CHAT, "живая беседа", None,
                                    now - 300, "text", "Вася")
        await db.save_smart_message(1, CHAT, "год назад был концерт", None,
                                    now - 365 * 86400 + 4000, "text", "Вася")
        body = _word_text(size)
        if size < 1000:
            body = body + "\n\nвторой абзац"
        llm = _FakeLLM("SAY\n" + body)
        bot = _FakeBot()
        worker = nw.NostalgiaWorker(
            db, memory=None, store=None, llm=llm, bot=bot, bot_id=BOT_ID)
        worker._tz_name = settings.SUMMARY_TIMEZONE
        out = await worker._process_chat(CHAT, now, manual=True)
        assert out["sent"] == 1
        chunks = [text for _, text in bot.calls]
        assert chunks
        assert all(len(chunk) <= 4096 for chunk in chunks)
        delivered = "".join(chunks)
        assert " ".join(delivered.split()) == " ".join(body.split())
        if "\n\n" in body:
            assert "\n\n" in delivered
        if size > 4096:
            assert len(chunks) >= 2
    finally:
        await db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [420, 5200])
async def test_nostalgia_legacy_delivery_preserves_paragraphs(
        tmp_path, monkeypatch, size):
    db = await _db(tmp_path, f"nost_legacy_par_{size}.db")
    try:
        now = 1_800_000_000
        monkeypatch.setattr(nw, "_now_ts", lambda: now)
        monkeypatch.setattr(nw, "_local_hour", lambda ts, tz=None: 12)
        monkeypatch.setattr(nw, "_intent_delegation_enabled", lambda: False)
        monkeypatch.setattr("services.telegram_send._maybe_sanitize",
                            lambda t: t)
        _set_hot_and_reset()
        hot.set_config_cache(_Hot({
            "memory.nostalgia_enabled": True,
            "memory.nostalgia_max_send_chars": 100,
        }))
        await db.save_smart_message(1, CHAT, "живая беседа", None,
                                    now - 300, "text", "Вася")
        await db.save_smart_message(1, CHAT, "год назад был концерт", None,
                                    now - 365 * 86400 + 4000, "text", "Вася")
        body = _paragraph_text(size, paragraphs=3 if size < 4096 else 5)
        assert len(body) > size and body.count("\n\n") >= 2
        llm = _FakeLLM("SAY\n" + body)
        bot = _FakeBot()
        worker = nw.NostalgiaWorker(
            db, memory=None, store=None, llm=llm, bot=bot, bot_id=BOT_ID)
        worker._tz_name = settings.SUMMARY_TIMEZONE
        out = await worker._process_chat(CHAT, now, manual=True)
        assert out["sent"] == 1
        chunks = [text for _, text in bot.calls]
        assert chunks
        assert all(len(chunk) <= 4096 for chunk in chunks)
        delivered = "".join(chunks)
        assert delivered == body
        assert delivered.count("\n\n") == body.count("\n\n")
        assert len(delivered.split("\n\n")) == len(body.split("\n\n"))
        if size > 4096:
            assert len(chunks) >= 2
    finally:
        await db.close()


# ── 4. unified initiative delivery: full text/trace/ledger >4096 ────────────

@pytest.mark.asyncio
async def test_unified_initiative_delivery_preserves_full_long_reply_and_trace(
        tmp_path, monkeypatch):
    db = await _db(tmp_path, "nost_initiative_long.db")
    try:
        import services.mca_exploration as expl
        from services import initiative_observer as io

        async def _expl_off(*_a, **_k):
            return False, "test_disabled"

        monkeypatch.setattr(expl, "exploration_allowed", _expl_off)
        monkeypatch.setattr(mca_gates, "intents_enabled", lambda: True)
        monkeypatch.setattr(mca_gates, "intent_decision_enabled", lambda: True)
        monkeypatch.setattr(mca_gates, "intents_env_enabled", lambda: True)
        async def _chat_on(*_a, **_k):
            return True
        monkeypatch.setattr(io, "initiative_chat_enabled", _chat_on)
        monkeypatch.setattr("services.telegram_send._maybe_sanitize",
                            lambda t: t)

        now = 1_800_000_000
        svc = mi.get_service(db)
        intent_id, created = await svc.create_intent(
            CHAT, "follow_up", "unanswered_question",
            goal="вспомнить старую историю", source_refs=("msg:1",),
            not_before=now - 1, activation_condition="time_due",
            created_at=now - 10)
        assert created
        cand = mi.candidate_from_trigger(
            trigger_kind="intent_due", chat_id=CHAT,
            intent_id=intent_id, source="nostalgia",
            prepared_text_ref="nostalgia:year_back")
        assert cand is not None
        situation = mi.InitiativeSituation(
            trigger_kind="intent_due", chat_id=CHAT)
        text = _word_text(5200)
        bot = _FakeBot()
        result = await handle_initiative(
            bot=bot, chat_id=CHAT, situation=situation,
            candidates=[cand], prepared_text=text, db=db,
            correlation_id="nostalgia-out-364")
        assert result["status"] == "sent"
        assert result["chunks"] >= 2
        chunks = [chunk for _, chunk in bot.calls]
        assert len(chunks) == result["chunks"]
        assert all(len(chunk) <= 4096 for chunk in chunks)
        assert "".join(chunks) == text
        # durable ledger holds the full generated reply, not a chunk/tail.
        outputs = await db.list_recent_bot_outputs(CHAT, limit=5)
        assert outputs and outputs[0]["content_text"] == text
        # existing payload trace records the full post-recheck length.
        await mca_events.flush_events(db)
        cursor = await db.db.execute(
            "SELECT usage_json FROM mca_events WHERE chat_id = ? AND "
            "event_name = 'initiative_recheck' ORDER BY id DESC LIMIT 1",
            (CHAT,))
        row = await cursor.fetchone()
        assert row is not None
        payload = json.loads(row[0])
        assert payload["chars"] == len(text)
    finally:
        await db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [420, 1200, 5200])
async def test_unified_initiative_delivery_preserves_paragraphs_full_text(
        tmp_path, monkeypatch, size):
    db = await _db(tmp_path, f"nost_initiative_par_{size}.db")
    try:
        import services.mca_exploration as expl
        from services import initiative_observer as io

        async def _expl_off(*_a, **_k):
            return False, "test_disabled"

        monkeypatch.setattr(expl, "exploration_allowed", _expl_off)
        monkeypatch.setattr(mca_gates, "intents_enabled", lambda: True)
        monkeypatch.setattr(mca_gates, "intent_decision_enabled", lambda: True)
        monkeypatch.setattr(mca_gates, "intents_env_enabled", lambda: True)

        async def _chat_on(*_a, **_k):
            return True

        monkeypatch.setattr(io, "initiative_chat_enabled", _chat_on)
        monkeypatch.setattr("services.telegram_send._maybe_sanitize",
                            lambda t: t)

        now = 1_800_000_000
        svc = mi.get_service(db)
        intent_id, created = await svc.create_intent(
            CHAT, "follow_up", "unanswered_question",
            goal="вспомнить старую историю", source_refs=("msg:1",),
            not_before=now - 1, activation_condition="time_due",
            created_at=now - 10)
        assert created
        cand = mi.candidate_from_trigger(
            trigger_kind="intent_due", chat_id=CHAT,
            intent_id=intent_id, source="nostalgia",
            prepared_text_ref="nostalgia:year_back")
        assert cand is not None
        situation = mi.InitiativeSituation(
            trigger_kind="intent_due", chat_id=CHAT)
        text = _paragraph_text(size, paragraphs=4)
        assert len(text) > size and text.count("\n\n") == 3
        bot = _FakeBot()
        result = await handle_initiative(
            bot=bot, chat_id=CHAT, situation=situation,
            candidates=[cand], prepared_text=text, db=db,
            correlation_id=f"nostalgia-out-364-par-{size}")
        assert result["status"] == "sent"
        chunks = [chunk for _, chunk in bot.calls]
        assert len(chunks) == result["chunks"]
        assert all(len(chunk) <= 4096 for chunk in chunks)
        delivered = "".join(chunks)
        assert delivered == text
        assert delivered.count("\n\n") == text.count("\n\n")
        if size > 4096:
            assert len(chunks) >= 2
        # durable ledger and existing trace carry the full post-recheck text
        outputs = await db.list_recent_bot_outputs(CHAT, limit=5)
        assert outputs and outputs[0]["content_text"] == text
        await mca_events.flush_events(db)
        cursor = await db.db.execute(
            "SELECT usage_json FROM mca_events WHERE chat_id = ? AND "
            "event_name = 'initiative_recheck' ORDER BY id DESC LIMIT 1",
            (CHAT,))
        row = await cursor.fetchone()
        assert row is not None
        payload = json.loads(row[0])
        assert payload["chars"] == len(text)
    finally:
        await db.close()


# ── 5. nostalgia provider window exhaustion → existing l2_continuation ───────

def _completion(text: str, finish_reason: str) -> LLMCompletion:
    return LLMCompletion(
        text=text, finish_reason=finish_reason, provider="unit",
        model="unit-model", usage=None, max_output_tokens_sent=None,
        attempt=1, correlation_id=None)


class _ContinuationLLM:
    _chat_model = "unit-model"
    _base_url = "https://unit.example/v1"

    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = 0

    async def generate_worker_with_metadata(self, role, messages, *,
                                            temperature=None, task_id=None):
        self.calls += 1
        item = self.answers.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, str):
            return item
        return item


def _bare_worker(llm):
    worker = nw.NostalgiaWorker.__new__(nw.NostalgiaWorker)
    worker.llm = llm
    worker.store = None
    worker.db = SimpleNamespace(list_chat_memes=AsyncMock(return_value=[]))
    return worker


@pytest.mark.asyncio
async def test_nostalgia_length_continuation_joins_full_answer():
    llm = _ContinuationLLM([
        _completion("Начало истории,", "length"),
        _completion(" продолжение и конец.", "stop"),
    ])
    worker = _bare_worker(llm)
    candidate = {"kind": "year_back", "text": "событие",
                 "year_lines": ["[Вася 2025-01-01]: событие"],
                 "golden_lines": []}
    raw = await worker._llm_once(candidate, CHAT)
    assert raw == "Начало истории, продолжение и конец."
    assert llm.calls == 2


@pytest.mark.asyncio
async def test_nostalgia_incomplete_continuation_is_not_published():
    llm = _ContinuationLLM([
        _completion("часть один ", "length"),
        _completion("часть два ", "length"),
        _completion("часть три", "length"),
    ])
    worker = _bare_worker(llm)
    candidate = {"kind": "year_back", "text": "событие",
                 "year_lines": ["[Вася 2025-01-01]: событие"],
                 "golden_lines": []}
    raw = await worker._llm_once(candidate, CHAT)
    assert raw is None
