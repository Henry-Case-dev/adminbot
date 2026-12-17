"""Epic 50 (R50-3/R50-7, Section 58.5/58.6): DirectChatThrottle (token bucket)
и DirectChatService (context partitioning, handle-поток, memorize-хук).
Epic 60 (Section 63.1/63.2, T-460/T-461): persistent-троттлинг
(PersistentThrottle), bot_replies в БД, per-chat замок генерации.
Epic 60 (Section 65, T-469/T-471/T-472/T-476/T-477): 🗿-молчание, стачка
кулдаунов, стилевые якоря, temperature-пресеты, mood-блок."""
import asyncio
import dataclasses
import logging
import re
import time
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio

from config.settings import settings
from services import mca_gates
from services.chat_prompts import CHAT_SYSTEM_PROMPT
from services.database import DatabaseService
from services.direct_chat_service import DirectChatService, DirectChatThrottle
from services.llm_circuit_breaker import (
    LLMCircuitBreaker,
    STATE_CLOSED,
    STATE_HALF_OPEN,
    STATE_OPEN,
)
from services.llm_client import (
    LLMAuthError,
    LLMBadResponseError,
    LLMError,
    LLMRateLimitError,
    LLMServerError,
    LLMTimeoutError,
    LLMTransportError,
)
from services.persistent_throttling import PersistentThrottle, SilenceStreak
from services.smart_cache import SmartCache, build_key
from services.smartmodule_phrases import (
    CHAT_COOLDOWN_PHRASES,
    CHAT_ERROR_PHRASES,
    CHAT_LLM_DOWN_PHRASES,
    CHAT_LOCK_BUSY_PHRASES,
)
from services.summary_aliases import AliasResolver

CHAT_ID = -1001234567890


@pytest.fixture(autouse=True)
def _legacy_direct_l1_off(monkeypatch):
    """ASAP 7 (F1): этот модуль — контракт legacy direct-пайплайна
    (single-call/Decision Task/System2). L1-линия (default ON с F1)
    переключает топологию, поэтому здесь пин DIRECT_L1_ENABLED=false;
    L1-ветка покрыта tests/test_asap7_direct_l1.py."""
    from config.settings import Settings
    monkeypatch.setattr(Settings, "DIRECT_L1_ENABLED", False)
    yield


def _force_self_awareness(monkeypatch, value: bool) -> None:
    """F1/T-1482: точечно задать flags.bot_self_awareness_enabled (hot.get).
    Не-F1 тесты модуля изолированы OFF (background-экстрактор иначе меняет
    call_count основного LLM); F1-тесты включают ON явно."""
    from services import hot_config as _hot
    real_get = _hot.get
    monkeypatch.setattr(
        _hot, "get",
        lambda key, default=None: value
        if key == "flags.bot_self_awareness_enabled"
        else real_get(key, default))


@pytest.fixture(autouse=True)
def _self_awareness_default_off(monkeypatch):
    """Изоляция не-F1 тестов: флаг самоосознания OFF (см. helper)."""
    _force_self_awareness(monkeypatch, False)


@pytest.fixture
def fake_time(monkeypatch):
    """Заменяем time в direct_chat_service на управляемый счётчик
    (monotonic — CB/throttle; time — bot_replies TTL)."""
    state = {"now": 1000.0}

    class FakeTime:
        @staticmethod
        def monotonic():
            return state["now"]

        @staticmethod
        def time():
            return state["now"]

    monkeypatch.setattr("services.direct_chat_service.time", FakeTime)
    return state


@pytest.fixture
def fake_wall(monkeypatch):
    """Заменяем time.time() в persistent_throttling на управляемую стену."""
    state = {"now": 1_800_000_000.0}

    class FakeTime:
        @staticmethod
        def time():
            return state["now"]

    monkeypatch.setattr("services.persistent_throttling.time", FakeTime)
    return state


@pytest.fixture
def chat_limits(monkeypatch):
    """CFG-01 (§01.1–§01.4): эффективные лимиты Direct Chat читаются из
    конфиг-слоя на КАЖДОМ ходу (chat override → global ConfigCache →
    settings-дефолт), поэтому «лимит N» задаётся в конфиг-слое, а не полями
    инъектированного throttle (иначе параметр MiniApp снова не влиял бы на
    рантайм). Frozen-Settings → подмена модульного объекта (прецедент
    `test_cb_disabled_by_settings`)."""
    import dataclasses

    def _set(burst=None, cooldown=None):
        overrides = {}
        if burst is not None:
            overrides["CHAT_BURST_LIMIT"] = burst
        if cooldown is not None:
            overrides["CHAT_COOLDOWN_SECONDS"] = cooldown
        monkeypatch.setattr("services.persistent_throttling.settings",
                            dataclasses.replace(settings, **overrides))
    return _set


def _user(user_id=10, first_name="Вася", last_name="Пупкин", username="vasya"):
    u = MagicMock()
    u.id = user_id
    u.first_name = first_name
    u.last_name = last_name
    u.username = username
    return u


def _message(text="привет, бот", message_id=100, user=None, chat_id=CHAT_ID):
    m = MagicMock()
    m.text = text
    m.message_id = message_id
    m.chat = MagicMock()
    m.chat.id = chat_id
    m.from_user = user if user is not None else _user()
    # Раунд 8 (D4/T-801): reply-маркер триггера <Conversation_Branch> —
    # у обычного сообщения его нет (MagicMock без явного поля авто-создал бы).
    m.reply_to_message = None
    return m


def _bot():
    bot = AsyncMock()
    sent = MagicMock()
    sent.message_id = 999
    bot.send_message = AsyncMock(return_value=sent)
    return bot


def _block_tag(block: str) -> str:
    """Первая строка-тег блока для сравнения порядка (sandwich — без тега)."""
    if block.startswith("отвечай на последний вопрос"):
        return "<sandwich>"
    m = re.match(r"<[A-Za-z_]+>", block)
    return m.group(0) if m else block.split("\n", 1)[0][:24]


class FakeMemory:
    """Раунд 8 (F1-F4/T-807-T-810): direct-путь ходит в memory через
    get_rag_facts (список 3-кортежей rel-порядка) + rerank_rag_facts
    (LLM-фильтр; вызов записывается — флаг проверяет direct-слой)."""

    def __init__(self, window=None, rag="", rag_facts=None,
                 memorize_error=None):
        self.window = window if window is not None else []
        self.rag = rag
        self.rag_facts = rag_facts               # None → производное от rag
        self.memorize_error = memorize_error
        self.rag_facts_calls = []
        self.unified_calls = []
        self.rerank_calls = []
        self.memorized = []
        self.self_memorized = []

    async def get_window_messages(self, chat_id):
        return self.window

    async def get_rag_context(self, chat_id, query, *, sort_by_timestamp=False,
                              include_direct_reply=False):
        self.rag_facts_calls.append(("ctx", chat_id, query, sort_by_timestamp,
                                     include_direct_reply))
        return self.rag

    async def get_rag_facts(self, chat_id, query, *,
                            include_direct_reply=False,
                            include_self=False):
        self.rag_facts_calls.append(
            (chat_id, query, include_direct_reply, include_self))
        if self.rag_facts is not None:
            return list(self.rag_facts)
        return [("chat_history", self.rag, None)] if self.rag else []

    async def retrieve_fact_candidates(self, chat_id, query, *, limit=None,
                                       include_direct_reply=False,
                                       include_self=False,
                                       include_archived=False):
        """MEMORY-06 (§7.5): двойник ЕДИНОГО канала фактов-кандидатов.

        Те же факты, что отдаёт `get_rag_facts`, но в форме единого
        retrieval-контракта (`id`/`rag_ts` + v17-поля, чтобы
        `read_policy_rank` работал как на реальном MemoryManager)."""
        self.unified_calls.append(
            (chat_id, query, include_direct_reply, include_self,
             include_archived))
        if self.rag_facts is not None:
            source = list(self.rag_facts)
        else:
            source = ([("chat_history", self.rag, None)] if self.rag else [])
        rows = []
        for idx, item in enumerate(source, start=1):
            if isinstance(item, dict):
                row = dict(item)
            elif isinstance(item, (tuple, list)) and len(item) >= 2:
                row = {"origin": item[0], "fact": item[1],
                       "rag_ts": item[2] if len(item) > 2 else None}
            else:
                continue
            row.setdefault("id", idx)
            row.setdefault("item_id", f"fact:{row['id']}")
            row.setdefault("status", "confirmed")
            row.setdefault("subject_ref_id", 1)
            row.setdefault("speaker_author_id", 1)
            rows.append(row)
        return rows[:limit] if limit else rows

    async def rerank_rag_facts(self, query, facts):
        self.rerank_calls.append((query, len(facts)))
        return list(facts)

    async def memorize_facts(self, chat_id, raw_text, source_type,
                             target_user=None, *, tg_message_id=None,
                             forward_from=""):
        if self.memorize_error:
            raise self.memorize_error
        self.memorized.append(dict(
            chat_id=chat_id, raw=raw_text, source=source_type,
            target_user=target_user, tg_message_id=tg_message_id,
            forward_from=forward_from))

    async def memorize_self_reply(self, chat_id, essence):
        self.self_memorized.append((chat_id, essence))
        return 1


class FakeDB:
    def __init__(self, rows=None, tone_preset=None):
        self.rows = rows if rows is not None else {}   # tg_message_id -> row
        self.lookups = []
        self.tone_preset = tone_preset
        self.tone_sets = []

    async def get_smart_message_by_tg_id(self, chat_id, tg_message_id):
        self.lookups.append((chat_id, tg_message_id))
        return self.rows.get(tg_message_id)

    # Epic 60 Фаза C: заглушки новых методов (реальный DatabaseService их
    # имеет; FakeDB — для контекст-тестов без БД).
    async def last_bot_replies(self, chat_id, limit, now):
        return []

    async def get_user_tone_preset(self, chat_id, user_id):
        return self.tone_preset

    async def set_user_tone_preset(self, chat_id, user_id, preset):
        self.tone_preset = preset
        self.tone_sets.append((chat_id, user_id, preset))

    async def get_protected_facts(self, chat_id, user_name,
                                  include_chat_level=True):
        return []

    async def clear_direct_dialogue(self, chat_id, target_user):
        return 0

    async def forget_direct_facts(self, chat_id, target_user, phrase, now_ts):
        return 0


class FakeLLM:
    def __init__(self, text="всё по делу, иди нахуй", error=None):
        self.text = text
        self.error = error
        self.messages = None
        self.call_count = 0
        self.temperature = None

    async def generate(self, messages, temperature=None, chat_id=None,
                       **kwargs):
        self.call_count += 1
        self.messages = messages
        self.temperature = temperature
        if self.error:
            raise self.error
        return self.text


class GatedLLM:
    """Блокирующий LLM для тестов конкуренции: generate висит на asyncio.Event
    до явного release — детерминированная гонка двух handle()."""

    def __init__(self, text="всё по делу, иди нахуй"):
        self.text = text
        self.enter = asyncio.Event()
        self.call_count = 0

    async def generate(self, messages, temperature=None, chat_id=None,
                       **kwargs):
        self.call_count += 1
        await self.enter.wait()
        return self.text


def _window_row(user_id=10, author_name="старое имя", text="сообщение", ts=100):
    return {"user_id": user_id, "author_name": author_name, "text": text,
            "timestamp": ts, "media_type": "text", "reply_to_id": None,
            "tg_message_id": None}


def _thread_row(tg_id, user_id=10, author_name="вася", text="сообщение",
                reply_to_id=None):
    return {"user_id": user_id, "author_name": author_name, "text": text,
            "reply_to_id": reply_to_id, "media_type": "text", "tg_message_id": tg_id}


def _make_service(memory=None, db=None, llm=None, aliases=None, throttle=None,
                  bot_id=12345, bot_username="test_bot", breaker=None,
                  cache=None, tool_router=None):
    return DirectChatService(
        memory or FakeMemory(),
        db or FakeDB(),
        llm or FakeLLM(),
        aliases or AliasResolver("{}"),
        throttle=throttle,
        bot_id=bot_id,
        bot_username=bot_username,
        breaker=breaker,
        cache=cache,
        tool_router=tool_router,
    )


class TestDirectChatThrottle:
    """63.6 #5 (правка 58.10 #5): persistent-версия token bucket
    (PersistentThrottle) — те же семантики + bucket переживает рестарт."""

    async def _make_throttle(self, path, burst=3, cooldown=300.0):
        d = DatabaseService(str(path))
        await d.initialize()
        return d, PersistentThrottle(burst, cooldown, "direct_chat", d)

    @pytest.mark.asyncio
    async def test_burst_limit_exhausted(self, tmp_path, fake_wall):
        d, t = await self._make_throttle(tmp_path / "p0.db")
        assert await t.allow(CHAT_ID, 10) == 0.0
        assert await t.allow(CHAT_ID, 10) == 0.0
        assert await t.allow(CHAT_ID, 10) == 0.0
        denied = await t.allow(CHAT_ID, 10)
        assert denied > 0
        assert denied == 300.0            # ceil-по-остатку, ничего не прошло
        await d.close()

    @pytest.mark.asyncio
    async def test_denied_does_not_spend_charges(self, tmp_path, fake_wall):
        d, t = await self._make_throttle(tmp_path / "p1.db", burst=1)
        assert await t.allow(CHAT_ID, 10) == 0.0
        fake_wall["now"] += 10
        assert await t.allow(CHAT_ID, 10) > 0
        fake_wall["now"] += 10
        assert await t.allow(CHAT_ID, 10) > 0   # по-прежнему denied (заряд не списан)
        await d.close()

    @pytest.mark.asyncio
    async def test_full_refill_after_cooldown(self, tmp_path, fake_wall):
        d, t = await self._make_throttle(tmp_path / "p2.db")
        for _ in range(3):
            assert await t.allow(CHAT_ID, 10) == 0.0
        assert await t.allow(CHAT_ID, 10) > 0
        fake_wall["now"] += 300.0         # cooldown прошёл → полное восстановление
        assert await t.allow(CHAT_ID, 10) == 0.0
        await d.close()

    @pytest.mark.asyncio
    async def test_remaining_is_ceiled_cooldown_elapsed(self, tmp_path, fake_wall):
        d, t = await self._make_throttle(tmp_path / "p3.db", burst=1)
        assert await t.allow(CHAT_ID, 10) == 0.0
        fake_wall["now"] += 100.0
        assert await t.allow(CHAT_ID, 10) == 200.0
        await d.close()

    @pytest.mark.asyncio
    async def test_isolation_per_chat_and_user(self, tmp_path, fake_wall):
        d, t = await self._make_throttle(tmp_path / "p4.db")
        assert await t.allow(CHAT_ID, 10) == 0.0
        assert await t.allow(CHAT_ID, 10) == 0.0
        assert await t.allow(CHAT_ID, 20) == 0.0      # другой юзер — свой слот
        assert await t.allow(-200, 10) == 0.0         # другой чат — свой слот
        await d.close()

    @pytest.mark.asyncio
    async def test_bucket_survives_restart(self, tmp_path, fake_wall):
        """63.6 #5: исчерпанный bucket НЕ «перезаряжается» рестартом."""
        path = tmp_path / "p_restart.db"
        d1 = DatabaseService(str(path))
        await d1.initialize()
        t1 = PersistentThrottle(3, 300.0, "direct_chat", d1)
        for _ in range(3):
            assert await t1.allow(CHAT_ID, 10) == 0.0
        await d1.close()

        d2 = DatabaseService(str(path))               # «рестарт»
        await d2.initialize()
        t2 = PersistentThrottle(3, 300.0, "direct_chat", d2)
        assert await t2.allow(CHAT_ID, 10) > 0        # кулдаун продолжает течь
        await d2.close()

    @pytest.mark.asyncio
    async def test_handle_uses_persistent_throttle_across_restart(
            self, tmp_path, chat_limits):
        """63.6 #5: handle() с persistent-троттлингом — после «рестарта»
        (новый сервис на той же БД) флудер получает кулдаун-фразу R50-7.
        CFG-01: лимит 1 задаётся конфиг-слоем (effective-резолв на каждом
        ходу), а не параметрами инъектированного throttle."""
        chat_limits(burst=1, cooldown=300.0)
        path = tmp_path / "svc.db"
        d1 = DatabaseService(str(path))
        await d1.initialize()
        service = _make_service(
            db=d1, llm=FakeLLM(),
            throttle=PersistentThrottle(1, 300.0, "direct_chat", d1))
        await service.handle(_bot(), _message(message_id=1), _user())
        await d1.close()

        d2 = DatabaseService(str(path))
        await d2.initialize()
        service2 = _make_service(
            db=d2, llm=FakeLLM(),
            throttle=PersistentThrottle(1, 300.0, "direct_chat", d2))
        bot = _bot()
        await service2.handle(bot, _message(message_id=2), _user())
        assert bot.send_message.await_args.args[1] in [
            p.replace("{remaining_time}", "5 мин") for p in CHAT_COOLDOWN_PHRASES]
        await d2.close()


class TestDirectChatThrottleInMemory:
    """58.10 #5 (R51-4а): in-memory DirectChatThrottle — fallback-режим
    (THROTTLE_PERSISTENT_ENABLED=false) сохраняет исходные семантики."""

    def test_burst_limit_exhausted(self, fake_time):
        t = DirectChatThrottle(3, 300.0)
        assert t.allow(CHAT_ID, 10) == 0.0
        assert t.allow(CHAT_ID, 10) == 0.0
        assert t.allow(CHAT_ID, 10) == 0.0
        denied = t.allow(CHAT_ID, 10)
        assert denied > 0
        assert denied == 300.0            # ceil-по-остатку, ничего не прошло

    def test_denied_does_not_spend_charges(self, fake_time):
        t = DirectChatThrottle(1, 300.0)
        assert t.allow(CHAT_ID, 10) == 0.0
        fake_time["now"] += 10
        assert t.allow(CHAT_ID, 10) > 0
        fake_time["now"] += 10
        assert t.allow(CHAT_ID, 10) > 0   # по-прежнему denied (заряд не списан)

    def test_full_refill_after_cooldown(self, fake_time):
        t = DirectChatThrottle(3, 300.0)
        for _ in range(3):
            assert t.allow(CHAT_ID, 10) == 0.0
        assert t.allow(CHAT_ID, 10) > 0
        fake_time["now"] += 300.0         # cooldown прошёл → полное восстановление
        assert t.allow(CHAT_ID, 10) == 0.0

    def test_remaining_is_ceiled_cooldown_elapsed(self, fake_time):
        t = DirectChatThrottle(1, 300.0)
        assert t.allow(CHAT_ID, 10) == 0.0
        fake_time["now"] += 100.0
        assert t.allow(CHAT_ID, 10) == 200.0

    def test_isolation_per_chat_and_user(self, fake_time):
        t = DirectChatThrottle(3, 300.0)
        assert t.allow(CHAT_ID, 10) == 0.0
        assert t.allow(CHAT_ID, 10) == 0.0
        assert t.allow(CHAT_ID, 20) == 0.0      # другой юзер — свой слот
        assert t.allow(-200, 10) == 0.0         # другой чат — свой слот

    def test_refresh_applies_new_limit_and_pause_without_reset(self, fake_time):
        """CFG-01 (§01.2, fallback-режим THROTTLE_PERSISTENT_ENABLED=false):
        refresh меняет лимит/паузу на следующей проверке; накопленный остаток
        обрезается до нового лимита, состояние (время) не сбрасывается."""
        t = DirectChatThrottle(10, 300.0)
        for _ in range(5):                      # 5 зарядов из 10
            assert t.allow(CHAT_ID, 10) == 0.0
        t.refresh(2, 60.0)                      # MiniApp: 10/300 → 2/60
        assert t.allow(CHAT_ID, 10) == 0.0      # кламп: остаётся ровно 2
        assert t.allow(CHAT_ID, 10) == 0.0
        denied = t.allow(CHAT_ID, 10)
        assert 0.0 < denied <= 60.0             # 3-е обращение ограничено
        fake_time["now"] += 61.0                # новая пауза истекла
        assert t.allow(CHAT_ID, 10) == 0.0

    def test_refresh_limit_increase_no_bonus(self, fake_time):
        """CFG-01 (§01.2): увеличение лимита не выдаёт заряды до истечения
        окна — сброса состояния нет."""
        t = DirectChatThrottle(1, 300.0)
        assert t.allow(CHAT_ID, 10) == 0.0
        t.refresh(5, 300.0)
        assert t.allow(CHAT_ID, 10) > 0         # окно то же — бонуса нет
        fake_time["now"] += 300.0
        for _ in range(5):                      # после окна — 5 зарядов
            assert t.allow(CHAT_ID, 10) == 0.0
        assert t.allow(CHAT_ID, 10) > 0


class TestContextPartitioning:
    """58.10 #6/#7: порядок секций, escape, лимиты, RAG-флаги.
    Раунд 8 (B2/T-791, spec §3.B2): реордер «важное к концу» — map → rag →
    global → thread → target → current → … → sandwich; uid-рендеры строк
    (C1/T-792)."""

    @pytest.mark.asyncio
    async def test_section_order_and_flags(self, fake_time):
        window = [
            _window_row(user_id=10, author_name="вася", text="привет"),
            _window_row(user_id=20, author_name="петя", text="как дела"),
        ]
        memory = FakeMemory(window=window, rag="фон из памяти")
        db = FakeDB({100: _thread_row(100, user_id=10, author_name="вася",
                                      text="расскажи про дроны", reply_to_id=None)})
        service = _make_service(memory=memory, db=db)
        msg = _message(text="расскажи про дроны")
        blocks = await service._build_user_content(CHAT_ID, msg, "вася")
        # Раунд 8 (§3.B2): map → rag → global → thread → target → current;
        # sandwich — последняя строка (блоки, которых нет, пропущены).
        assert blocks[0].startswith("<UserResolutionMap>")
        assert blocks[1].startswith("<RAG_Memory>")
        assert blocks[2].startswith("<Global_Context>")
        assert blocks[3].startswith("<Conversation_Thread>")
        assert blocks[4] == "<Target_User>вася</Target_User>"
        assert blocks[5].startswith("<Current_Question>")
        assert blocks[-1].startswith("отвечай на последний вопрос")
        # Раунд 8 (F1/T-807): RAG-факты direct — rel-порядок memory
        # (sort_by_timestamp на direct-пути больше не передаётся);
        # include_direct_reply=True — только DirectChat.
        # MEMORY-06 (§7.5): чтение идёт ЕДИНЫМ каналом кандидатов.
        assert memory.unified_calls == [
            (CHAT_ID, "расскажи про дроны", True, True, False)]
        assert memory.rerank_calls == [("расскажи про дроны", 1)]  # дефолт ON
        # F3/T-809: direct-рендер с origin-меткой («[чат] …»); MEMORY-06 (§7.5):
        # канонический item_id из единого retrieval (как у with_meta прод-пути).
        assert blocks[1] == "<RAG_Memory>\n[чат] [fact:1]: фон из памяти\n</RAG_Memory>"
        # C1/T-792 + 10.20 (БЛОК 0, точка 2): канонические строки Global_Context
        # («[ts | имя [uid] | ID]: текст»)
        assert "01.01.1970 00:01 UTC | вася [10]]: привет" in blocks[2]
        assert "01.01.1970 00:01 UTC | петя [20]]: как дела" in blocks[2]

    @pytest.mark.asyncio
    async def test_sandwich_last_and_order_with_all_blocks(self, fake_time):
        """Раунд 8 (п.24/п.25/FR-22/FR-23) + UR-E (UR-14/UR-16): полный
        порядок §3.B2 — map → rag → global → thread → target → protected →
        current → sandwich-строка в самом конце; секций <style_anchors>/
        <mood> в активной сборке нет."""
        d = DatabaseService(":memory:")
        await d.initialize()
        await d.db.execute(
            "INSERT INTO protected_facts (chat_id, user_name, fact, created_at) "
            "VALUES (?, 'вася', 'день рождения 5 мая', 1.0)", (CHAT_ID,))
        await d.db.commit()
        await d.save_smart_message(
            user_id=10, chat_id=CHAT_ID, text="спросил", reply_to_id=None,
            timestamp=100, media_type="text", author_name="вася", message_id=100)
        await d.upsert_bot_reply(CHAT_ID, 1, "норм отвечаю", 1000.0)
        window = [_window_row(user_id=10, author_name="вася", text="привет"),
                  _window_row(user_id=20, author_name="петя", text="как дела")]
        memory = FakeMemory(window=window, rag="<context>фон</context>")
        service = _make_service(memory=memory, db=d)
        msg = _message(text="нахуй это всё бесит")
        blocks = await service._build_user_content(CHAT_ID, msg, "вася")
        kinds = [_block_tag(b) for b in blocks]
        expected = ["<UserResolutionMap>", "<RAG_Memory>", "<Global_Context>",
                    "<Conversation_Thread>", "<Target_User>",
                    "<protected_facts>", "<Current_Question>"]
        positions = [kinds.index(k) for k in expected]
        assert positions == sorted(positions)       # строгий порядок «важное к концу»
        assert blocks[-1].startswith("отвечай на последний вопрос")
        # UR-E: автоподражание и mood-ярлык в payload не возвращаются.
        assert kinds[-2] == "<Current_Question>"
        assert all("<style_anchors>" not in b for b in blocks)
        assert all("<mood>" not in b for b in blocks)
        await d.close()

    @pytest.mark.asyncio
    async def test_xml_escape_applied(self, fake_time):
        window = [_window_row(text="1 < 2 & 3")]
        memory = FakeMemory(window=window)
        service = _make_service(memory=memory)
        blocks = await service._build_user_content(CHAT_ID, _message(), "вася")
        global_block = next(b for b in blocks if b.startswith("<Global_Context>"))
        assert "01.01.1970 00:01 UTC | старое имя [10]]: 1 &lt; 2 &amp; 3" in global_block
        assert "1 < 2" not in global_block

    @pytest.mark.asyncio
    async def test_empty_rag_section_omitted(self, fake_time):
        memory = FakeMemory(window=[_window_row()], rag="")
        service = _make_service(memory=memory)
        blocks = await service._build_user_content(CHAT_ID, _message(), "вася")
        assert all("<RAG_Memory>" not in b for b in blocks)

    @pytest.mark.asyncio
    async def test_global_context_truncated_with_warning(self, fake_time, caplog,
                                                         monkeypatch):
        """Раунд 8 (D2/T-799): потолок <Global_Context> — keep-head с
        importance-удержанием: под давлением первыми жертвуются шумные строки
        со стороны начала (старое), метка-строка объёма держится; WARNING.
        F4: потолок задаётся явным токенным лимитом (не chars-env)."""
        from config.settings import settings as _s

        monkeypatch.setattr(
            "services.direct_chat_service.settings",
            _cfg(CHAT_GLOBAL_CONTEXT_MAX_TOKENS=200))
        window = [_window_row(text="х" * _s.CHAT_GLOBAL_CONTEXT_MAX_CHARS + "!"),
                  _window_row(text="конец")]
        memory = FakeMemory(window=window)
        service = _make_service(memory=memory)
        with caplog.at_level(logging.WARNING):
            blocks = await service._build_user_content(CHAT_ID, _message(), "вася")
        global_block = next(b for b in blocks if b.startswith("<Global_Context>"))
        body = global_block[len("<Global_Context>\n"):-len("\n</Global_Context>")]
        assert body.startswith("фон: дословно последние 2 сообщений")  # D5-метка
        assert "конец" in body                       # свежайшая строка держится
        assert body.count("х") < _s.CHAT_GLOBAL_CONTEXT_MAX_CHARS  # шум выпал
        assert any("global context truncated" in r.message for r in caplog.records)

    @pytest.mark.asyncio
    async def test_thread_renders_top_down_with_bot_reply(self, fake_time):
        d = DatabaseService(":memory:")
        await d.initialize()
        await d.save_smart_message(
            user_id=10, chat_id=CHAT_ID, text="ты кто?", reply_to_id=50,
            timestamp=100, media_type="text", author_name="вася", message_id=100)
        service = _make_service(db=d)
        await service.remember_bot_reply(CHAT_ID, 50, "я твой кошмар")
        blocks = await service._build_user_content(CHAT_ID, _message(text="ты кто?"), "вася")
        thread = next(b for b in blocks if b.startswith("<Conversation_Thread>"))
        # 10.20 (БЛОК 0, точка 3): канонический ход цепочки (бот-ход без ts,
        # ID `tg:50`; user-ход — ts+ID `tg:100`)
        assert thread.index("test_bot [bot] | tg:50]: я твой кошмар") < \
            thread.index("вася [10] | tg:100 | ответ на tg:50]: ты кто?")
        await d.close()

    @pytest.mark.asyncio
    async def test_thread_depth_capped(self, fake_time):
        rows = {}
        # цепочка 100 → 99 → 98 → … → 91 (10 уровней)
        for i in range(91, 101):
            rows[i] = _thread_row(i, user_id=10, author_name="вася",
                                  text=f"сообщение {i}",
                                  reply_to_id=(i - 1) if i > 91 else None)
        service = _make_service(db=FakeDB(rows))
        blocks = await service._build_user_content(CHAT_ID, _message(message_id=100), "вася")
        thread = next(b for b in blocks if b.startswith("<Conversation_Thread>"))
        from config.settings import settings
        assert thread.count("вася [10] | tg:") == settings.CHAT_THREAD_MAX_DEPTH
        assert "сообщение 91" not in thread       # глубина 6, дальше — стоп

    @pytest.mark.asyncio
    async def test_thread_break_on_missing(self, fake_time):
        service = _make_service(db=FakeDB({}))
        blocks = await service._build_user_content(CHAT_ID, _message(), "вася")
        assert all("<Conversation_Thread>" not in b for b in blocks)


class TestRound8RendersAndParticipants:
    """Раунд 8 (C1/C2/C3/C5/T-792…T-796): uid-рендеры строк и Target_User,
    карта по активным участникам (вне окна — в периоде), cap, дискриминатор
    коллизий имён только во внутренних рендерах (NFR-2)."""

    async def _db(self):
        d = DatabaseService(":memory:")
        await d.initialize()
        return d

    @pytest.mark.asyncio
    async def test_target_user_block_with_uid(self, fake_time):
        """C5/T-796: <Target_User>{имя} [{uid}]</Target_User> — uid автора
        запроса; без uid (None/0) — без скобки (§3.0)."""
        service = _make_service(memory=FakeMemory(window=[]))
        blocks = await service._build_user_content(
            CHAT_ID, _message(), "вася", target_user_id=10)
        target = next(b for b in blocks if b.startswith("<Target_User>"))
        assert target == "<Target_User>вася [10]</Target_User>"
        blocks = await service._build_user_content(
            CHAT_ID, _message(), "вася", target_user_id=0)
        target = next(b for b in blocks if b.startswith("<Target_User>"))
        assert target == "<Target_User>вася</Target_User>"

    @pytest.mark.asyncio
    async def test_global_lines_without_uid_for_anonymous(self, fake_time):
        """C1: строка анонима/канала (user_id None) — без скобки [uid]."""
        window = [{"user_id": None, "author_name": "канал",
                   "text": "анонс", "timestamp": 100, "media_type": "text",
                   "reply_to_id": None, "tg_message_id": None},
                  _window_row(user_id=10, author_name="вася",
                              text="спросил")]
        service = _make_service(memory=FakeMemory(window=window))
        blocks = await service._build_user_content(CHAT_ID, _message(), "вася")
        global_block = next(b for b in blocks if b.startswith("<Global_Context>"))
        assert "01.01.1970 00:01 UTC | канал]: анонс" in global_block
        assert "канал [None]" not in global_block and "[None]" not in global_block
        assert "01.01.1970 00:01 UTC | вася [10]]: спросил" in global_block

    @pytest.mark.asyncio
    async def test_active_participant_outside_window_in_map(self, fake_time):
        """C2/T-793: участник, молчавший дольше окна, но в пределах периода
        (limits.chat_map_participants_hours) — есть в карте."""
        d = await self._db()
        await d.save_smart_message(
            user_id=10, chat_id=CHAT_ID, text="привет", reply_to_id=None,
            timestamp=100, media_type="text", author_name="вася", message_id=1)
        await d.save_smart_message(
            user_id=20, chat_id=CHAT_ID, text="давно писал", reply_to_id=None,
            timestamp=50, media_type="text", author_name="петя", message_id=2)
        # окно (FakeMemory) знает только васю — петя вне окна
        window = [_window_row(user_id=10, author_name="вася", text="привет")]
        service = _make_service(db=d, memory=FakeMemory(window=window))
        blocks = await service._build_user_content(CHAT_ID, _message(), "вася")
        assert blocks[0].startswith("<UserResolutionMap>")
        assert "вася — 10" in blocks[0]
        assert "петя — 20" in blocks[0]            # вне окна, но в периоде
        await d.close()

    @pytest.mark.asyncio
    async def test_active_participants_ordered_by_activity(self, fake_time):
        """C2.3: порядок карты — по убыванию активности (cnt DESC, uid ASC)."""
        d = await self._db()
        await d.save_smart_message(
            user_id=10, chat_id=CHAT_ID, text="1", reply_to_id=None,
            timestamp=100, media_type="text", author_name="вася", message_id=1)
        for i in range(3):
            await d.save_smart_message(
                user_id=20, chat_id=CHAT_ID, text=f"петя {i}", reply_to_id=None,
                timestamp=100 + i, media_type="text", author_name="петя",
                message_id=10 + i)
        window = [_window_row(user_id=10, author_name="вася", text="1")]
        service = _make_service(db=d, memory=FakeMemory(window=window))
        blocks = await service._build_user_content(CHAT_ID, _message(), "вася")
        assert blocks[0].index("петя — 20") < blocks[0].index("вася — 10")
        await d.close()

    @pytest.mark.asyncio
    async def test_map_cap_limits_rows(self, fake_time, monkeypatch):
        """C2: cap limits.chat_map_participants_cap ограничивает карту."""
        monkeypatch.setattr(
            "services.direct_chat_service.settings",
            _cfg(CHAT_MAP_PARTICIPANTS_CAP=1))
        d = await self._db()
        await d.save_smart_message(
            user_id=10, chat_id=CHAT_ID, text="привет", reply_to_id=None,
            timestamp=100, media_type="text", author_name="вася", message_id=1)
        await d.save_smart_message(
            user_id=20, chat_id=CHAT_ID, text="привет", reply_to_id=None,
            timestamp=101, media_type="text", author_name="петя", message_id=2)
        window = [_window_row(user_id=10, author_name="вася", text="привет"),
                  _window_row(user_id=20, author_name="петя", text="привет")]
        service = _make_service(db=d, memory=FakeMemory(window=window))
        blocks = await service._build_user_content(CHAT_ID, _message(), "вася")
        assert blocks[0].startswith("<UserResolutionMap>")
        assert blocks[0].count("\n") == 3         # инструкция + одна строка + теги
        await d.close()

    @pytest.mark.asyncio
    async def test_map_and_render_collision_discriminator(self, fake_time):
        """C3/T-794: два разных uid с одинаковым display → второй (по uid ASC)
        получает суффикс « (#хвост)» в карте и строках; каскад-резолв для
        чистовых путей суффикс НЕ содержит (NFR-2)."""
        window = [
            _window_row(user_id=2, author_name="саша", text="реплика саши"),
            _window_row(user_id=1, author_name="саша", text="другая реплика"),
        ]
        service = _make_service(memory=FakeMemory(window=window))
        blocks = await service._build_user_content(CHAT_ID, _message(), "вася")
        assert blocks[0].startswith("<UserResolutionMap>")
        # суффикс у ВТОРОГО по uid ASC (uid=2); первый — без суффикса
        assert "саша (#2) — 2" in blocks[0]
        assert "саша — 1" in blocks[0]
        global_block = next(b for b in blocks if b.startswith("<Global_Context>"))
        assert "саша (#2) [2]]: реплика саши" in global_block
        assert "саша [1]]: другая реплика" in global_block
        # чистый путь: каскад resolve НЕ тронут суффиксами
        assert service.aliases.resolve(2, "саша", None) == "саша"
        assert service._resolve_name(
            _user(user_id=2, first_name="Саша", last_name=None)) == "Саша"

    @pytest.mark.asyncio
    async def test_discriminator_does_not_leak_into_clean_renders(self, fake_time):
        """C3/NFR-2: карта и внутренние строки несут суффиксы, но чистые
        пути (карточка/persona/resolve/canon) их не содержат."""
        d = await self._db()
        await d.insert_graph_fact(
            CHAT_ID, "саша любит дроны", "bot_direct_reply", None,
            target_user="Саша")
        service = _make_service(db=d)
        assert service._resolve_name(
            _user(user_id=2, first_name="Саша", last_name=None)) == "Саша"
        card = await service.build_persona_card(CHAT_ID, "Саша")
        assert card is not None
        assert "саша любит дроны" in card
        assert "(#2)" not in card
        await d.close()


class TestRound8CurrentQuestionAndBranch:
    """Раунд 8 (D1/T-798, D4/T-801): блок <Current_Question>, компактный
    <Conversation_Branch> над фоном (без LLM)."""

    @pytest.mark.asyncio
    async def test_current_question_block_and_prefix_strip(self, fake_time):
        service = _make_service(memory=FakeMemory(window=[]))
        msg = _message(text="бот, расскажи про дроны")
        blocks = await service._build_user_content(CHAT_ID, msg, "вася")
        current = next(b for b in blocks if b.startswith("<Current_Question>"))
        assert current == "<Current_Question>\nрасскажи про дроны\n</Current_Question>"
        msg = _message(text="@test_bot: как дела?")
        blocks = await service._build_user_content(CHAT_ID, msg, "вася")
        current = next(b for b in blocks if b.startswith("<Current_Question>"))
        assert "как дела?" in current and "@test_bot" not in current

    @pytest.mark.asyncio
    async def test_current_question_omitted_when_empty(self, fake_time):
        service = _make_service(memory=FakeMemory(window=[]))
        blocks = await service._build_user_content(
            CHAT_ID, _message(text="бот"), "вася")
        # блок отсутствует (sandwich-строка упоминает тег в тексте — не считаем)
        assert all(not b.startswith("<Current_Question>") for b in blocks)
        assert blocks[-1].startswith("отвечай на последний вопрос")

    @pytest.mark.asyncio
    async def test_current_question_escape_and_no_char_cap(self, fake_time,
                                                          monkeypatch):
        service = _make_service(memory=FakeMemory(window=[]))
        # escape в блоке (полный текст)
        msg = _message(text="расскажи про <дроны> и & роботов")
        blocks = await service._build_user_content(CHAT_ID, msg, "вася")
        current = next(b for b in blocks if b.startswith("<Current_Question>"))
        assert "&lt;дроны&gt;" in current and "&amp;" in current
        assert "расскажи про <дроны>" not in current
        # SXR-C2-01: настроенный символьный «кап» больше не режет вопрос
        monkeypatch.setattr(
            "services.direct_chat_service.settings",
            _cfg(CHAT_CURRENT_QUESTION_MAX_CHARS=10))
        msg = _message(text="бот, очень длинный вопрос про дроны и всё такое")
        blocks = await service._build_user_content(CHAT_ID, msg, "вася")
        current = next(b for b in blocks if b.startswith("<Current_Question>"))
        inner = current[len("<Current_Question>\n"):-len("\n</Current_Question>")]
        assert inner == "очень длинный вопрос про дроны и всё такое"

    @pytest.mark.asyncio
    async def test_current_question_without_style_blocks(self, fake_time):
        """UR-E (UR-14/UR-16): <Current_Question> на месте, секций
        <style_anchors>/<mood> в payload нет ни при каких флагах (прошлый
        тест «before anchors after mood» переопределён новым контрактом)."""
        d = DatabaseService(":memory:")
        await d.initialize()
        await d.upsert_bot_reply(CHAT_ID, 1, "норм отвечаю", 1000.0)
        service = _make_service(db=d)
        msg = _message(text="нахуй это всё, расскажи про дроны")
        blocks = await service._build_user_content(CHAT_ID, msg, "вася")
        kinds = [_block_tag(b) for b in blocks]
        assert "<Current_Question>" in kinds
        assert "<style_anchors>" not in kinds
        assert "<mood>" not in kinds
        await d.close()

    async def _reply_chain_db(self):
        d = DatabaseService(":memory:")
        await d.initialize()
        # 40 (вася, старый вопрос) ← бот-ответ 50 ← 100 (петя, текущий)
        await d.save_smart_message(
            user_id=10, chat_id=CHAT_ID, text="а что там с дронами?",
            reply_to_id=None, timestamp=100, media_type="text",
            author_name="вася", message_id=40)
        await d.save_smart_message(
            user_id=20, chat_id=CHAT_ID, text="вот теперь про дроны",
            reply_to_id=50, timestamp=300, media_type="text",
            author_name="петя", message_id=100)
        service = _make_service(db=d)
        await service.remember_bot_reply(
            CHAT_ID, 50, "дроны летят нормально",
            parent_tg_message_id=40)
        return d

    @pytest.mark.asyncio
    async def test_branch_block_rendered_for_reply_chain(self, fake_time):
        d = await self._reply_chain_db()
        service = _make_service(db=d)
        msg = _message(message_id=100, text="вот теперь про дроны")
        msg.reply_to_message = MagicMock()          # reply-триггер
        blocks = await service._build_user_content(CHAT_ID, msg, "петя")
        kinds = [_block_tag(b) for b in blocks]
        assert "<Conversation_Branch>" in kinds
        # позиция: сразу после map (над RAG/фоном); полный Thread ниже
        assert kinds[0] == "<UserResolutionMap>"
        assert kinds[1] == "<Conversation_Branch>"
        assert kinds.index("<Conversation_Branch>") < \
            kinds.index("<Conversation_Thread>")
        branch = next(b for b in blocks
                      if b.startswith("<Conversation_Branch>"))
        assert "вася [10] | tg:40]: а что там с дронами?" in branch
        assert "test_bot [bot] | tg:50 | ответ на tg:40]: дроны летят нормально" in branch
        assert "петя [20] | tg:100 | ответ на tg:50]: вот теперь про дроны" in branch
        await d.close()

    @pytest.mark.asyncio
    async def test_no_branch_for_plain_message(self, fake_time):
        d = await self._reply_chain_db()
        service = _make_service(db=d)
        msg = _message(message_id=100, text="вот теперь про дроны")
        # без reply_to_message — обычное сообщение
        blocks = await service._build_user_content(CHAT_ID, msg, "петя")
        assert all("<Conversation_Branch>" not in b for b in blocks)
        # полный Thread рендерится как обычно
        assert any("<Conversation_Thread>" in b for b in blocks)
        await d.close()

    @pytest.mark.asyncio
    async def test_branch_capped_by_hops(self, fake_time, monkeypatch):
        """D4: <Conversation_Branch> — последние limits.chat_branch_context_hops
        ходов цепочки."""
        monkeypatch.setattr(
            "services.direct_chat_service.settings",
            _cfg(CHAT_BRANCH_CONTEXT_HOPS=1))
        d = await self._reply_chain_db()
        service = _make_service(db=d)
        msg = _message(message_id=100, text="вот теперь про дроны")
        msg.reply_to_message = MagicMock()
        blocks = await service._build_user_content(CHAT_ID, msg, "петя")
        branch = next(b for b in blocks
                      if b.startswith("<Conversation_Branch>"))
        assert "петя [20] | tg:100 | ответ на tg:50]: вот теперь про дроны" in branch
        assert "вася [10]" not in branch and "test_bot" not in branch
        await d.close()


class TestRound8ThreadThroughBot:
    """Раунд 8 (D3/T-800): Conversation_Thread НЕ рвётся на бот-сообщениях —
    цепочка идёт сквозь bot_reply_parents; обрыв только терминальный."""

    async def _full_chain_db(self):
        d = DatabaseService(":memory:")
        await d.initialize()
        # 30(вася) → бот40(parent 30) → 50(петя) → бот60(parent 50) → 70(юзер)
        await d.save_smart_message(
            user_id=10, chat_id=CHAT_ID, text="ты кто?", reply_to_id=None,
            timestamp=100, media_type="text", author_name="вася", message_id=30)
        await d.save_smart_message(
            user_id=20, chat_id=CHAT_ID, text="а почему так?",
            reply_to_id=40, timestamp=200, media_type="text",
            author_name="петя", message_id=50)
        await d.save_smart_message(
            user_id=10, chat_id=CHAT_ID, text="вот это новости",
            reply_to_id=60, timestamp=300, media_type="text",
            author_name="вася", message_id=70)
        service = _make_service(db=d)
        await service.remember_bot_reply(
            CHAT_ID, 40, "я твой кошмар", parent_tg_message_id=30)
        await service.remember_bot_reply(
            CHAT_ID, 60, "потому что так надо", parent_tg_message_id=50)
        return d

    @pytest.mark.asyncio
    async def test_thread_full_chain_through_bot_replies(self, fake_time):
        """юзер→бот→юзер→бот — полная цепочка (без обрыва на боте)."""
        d = await self._full_chain_db()
        service = _make_service(db=d)
        blocks = await service._build_user_content(
            CHAT_ID, _message(message_id=70, text="вот это новости"), "вася")
        thread = next(b for b in blocks if b.startswith("<Conversation_Thread>"))
        assert thread.index("вася [10] | tg:30]: ты кто?") < \
            thread.index("test_bot [bot] | tg:40 | ответ на tg:30]: я твой кошмар")
        assert thread.index("test_bot [bot] | tg:40 | ответ на tg:30]: я твой кошмар") < \
            thread.index("петя [20] | tg:50 | ответ на tg:40]: а почему так?")
        assert thread.index("петя [20] | tg:50 | ответ на tg:40]: а почему так?") < \
            thread.index("test_bot [bot] | tg:60 | ответ на tg:50]: потому что так надо")
        assert thread.index("test_bot [bot] | tg:60 | ответ на tg:50]: потому что так надо") < \
            thread.index("вася [10] | tg:70 | ответ на tg:60]: вот это новости")
        assert thread.count("[bot] |") == 2
        await d.close()

    @pytest.mark.asyncio
    async def test_thread_breaks_without_parent_link(self, fake_time):
        """D3/Edge-case 4: бот-ответ без parent-линка (легаси) — цепочка
        обрывается на боте ровно как раньше (обратная совместимость)."""
        d = DatabaseService(":memory:")
        await d.initialize()
        await d.save_smart_message(
            user_id=10, chat_id=CHAT_ID, text="ты кто?", reply_to_id=None,
            timestamp=100, media_type="text", author_name="вася", message_id=30)
        await d.save_smart_message(
            user_id=20, chat_id=CHAT_ID, text="а почему так?",
            reply_to_id=40, timestamp=200, media_type="text",
            author_name="петя", message_id=50)
        service = _make_service(db=d)
        await service.remember_bot_reply(CHAT_ID, 40, "я твой кошмар")
        blocks = await service._build_user_content(
            CHAT_ID, _message(message_id=50, text="а почему так?"), "петя")
        thread = next(b for b in blocks if b.startswith("<Conversation_Thread>"))
        assert "test_bot [bot] | tg:40]: я твой кошмар" in thread
        assert "вася [10]" not in thread             # parent нет — стоп на боте
        await d.close()

    @pytest.mark.asyncio
    async def test_thread_break_after_ttl_expiry(self, fake_time):
        """D3: протухшие записи бота (TTL 3600) — терминальный обрыв на
        бот-сообщении (как если бы parent/текста не было)."""
        d = await self._full_chain_db()
        fake_time["now"] += 4000.0                   # > TTL 3600
        service = _make_service(db=d)
        blocks = await service._build_user_content(
            CHAT_ID, _message(message_id=70, text="вот это новости"), "вася")
        thread = next(b for b in blocks if b.startswith("<Conversation_Thread>"))
        assert "вася [10] | tg:70 | ответ на tg:60]: вот это новости" in thread   # текущее сообщение
        assert "ты кто?" not in thread
        assert "я твой кошмар" not in thread            # протухло по TTL
        await d.close()

    @pytest.mark.asyncio
    async def test_handle_records_bot_reply_parent(self, fake_time):
        """D3/T-800: handle() пишет parent-линк «бот-ответ → сообщение, на
        которое отвечал» — цепочка продолжается через бот на следующем ходу."""
        d = DatabaseService(":memory:")
        await d.initialize()
        await d.save_smart_message(
            user_id=10, chat_id=CHAT_ID, text="первый вопрос",
            reply_to_id=None, timestamp=100, media_type="text",
            author_name="вася", message_id=77)
        service = _make_service(db=d, memory=FakeMemory(window=[]))
        await service.handle(
            _bot(), _message(message_id=77, text="первый вопрос"), _user())
        assert await service._bot_reply_parent(CHAT_ID, 999) == 77
        await d.close()


class TestHandleFlow:
    """58.4: кулдаун-фраза, payload system@0, Reply на сообщение, memorize-хук."""

    def _collect_fire_forget(self, monkeypatch):
        tasks = []

        def sync_fire_and_forget(coro, tag):
            tasks.append(coro)

        monkeypatch.setattr("services.direct_chat_service.fire_and_forget",
                            sync_fire_and_forget)
        return tasks

    @pytest.mark.asyncio
    async def test_success_reply_and_memorize(self, fake_time, monkeypatch):
        from config.settings import Settings
        _force_self_awareness(monkeypatch, True)     # F1: ON-путь явно
        # MCA-23: план OFF — этот тест про R51/memorize-контракт и
        # байт-паритет системного промпта (extent-блок не едет).
        monkeypatch.setattr(Settings, "DIRECT_RESPONSE_PLAN_ENABLED", False,
                            raising=False)
        tasks = self._collect_fire_forget(monkeypatch)
        memory = FakeMemory(window=[_window_row()])
        llm = FakeLLM(text="короткий ответ бота")
        aliases = AliasResolver('{"10": "вася"}')
        service = _make_service(memory=memory, llm=llm, aliases=aliases)
        bot = _bot()
        msg = _message(text="расскажи про себя", message_id=77)
        await service.handle(bot, msg, msg.from_user)
        # payload: system на индексе 0 (R51-4в)
        assert llm.messages[0]["role"] == "system"
        assert llm.messages[0]["content"] == CHAT_SYSTEM_PROMPT
        assert llm.messages[1]["role"] == "user"
        # UR-C-CLOCK (UR-25.6/26.2, контракт §3.2): прежняя строка
        # `[Текущее время в чате: …]` заменена единым блоком
        # <Chat_Time_Context> (phase="answer" на legacy answer path); system
        # при этом статичен (выше).
        user_content = llm.messages[1]["content"]
        assert user_content.count("<Chat_Time_Context") == 1
        assert user_content.startswith('<Chat_Time_Context source="server"')
        assert 'phase="answer"' in user_content
        assert "\n\n<UserResolutionMap>" in user_content
        # Reply на сообщение юзера
        assert bot.send_message.await_args.kwargs["reply_to_message_id"] == 77
        assert bot.send_message.await_args.args[1] == "короткий ответ бота"
        # memorize (F1/T-1482, флаг ON по умолчанию): запрос юзера пишется
        # отдельным bot_direct_reply; суть ответа — отдельным self-фактом.
        assert tasks, "memorize-hook не запланирован"
        await tasks[0]
        assert memory.memorized[0]["source"] == "bot_direct_reply"
        assert memory.memorized[0]["target_user"] == "вася"
        assert memory.memorized[0]["chat_id"] == CHAT_ID
        assert memory.memorized[0]["raw"] == "расскажи про себя"
        assert memory.self_memorized == [(CHAT_ID, "короткий ответ бота")]

    @pytest.mark.asyncio
    async def test_bot_reply_recorded_for_thread(self, fake_time):
        d = DatabaseService(":memory:")
        await d.initialize()
        service = _make_service(db=d)
        bot = _bot()
        msg = _message(message_id=77)
        await service.handle(bot, msg, msg.from_user)
        assert await service.get_bot_reply(CHAT_ID, 999) == "всё по делу, иди нахуй"
        await d.close()

    @pytest.mark.asyncio
    async def test_empty_answer_silence_with_moai(self, fake_time, monkeypatch, caplog):
        """65.1 (T-469): пустой ответ модели → МОЛЧАНИЕ (без заглушки/ошибки
        пустого текста) + реакция 🗿; memorize НЕ вызывается."""
        tasks = []

        def sync_fire_and_forget(coro, tag):
            tasks.append(coro)

        monkeypatch.setattr("services.direct_chat_service.fire_and_forget",
                            sync_fire_and_forget)
        d = DatabaseService(":memory:")
        await d.initialize()
        memory = FakeMemory(window=[])
        service = _make_service(memory=memory, db=d, llm=FakeLLM(text="   "))
        bot = _bot()
        msg = _message(message_id=77)
        with caplog.at_level(logging.WARNING):
            await service.handle(bot, msg, msg.from_user)
        bot.send_message.assert_not_called()          # молчание гарантировано
        bot.set_message_reaction.assert_awaited_once()
        reaction_call = bot.set_message_reaction.await_args
        assert reaction_call.args[:2] == (CHAT_ID, 77)
        reactions = reaction_call.kwargs["reaction"]
        assert len(reactions) == 1 and reactions[0].emoji == "🗿"
        assert any("empty answer" in r.message for r in caplog.records)
        assert tasks == []                            # memorize не запланирован
        assert not memory.memorized
        assert await service.get_bot_reply(CHAT_ID, 999) is None
        await d.close()

    @pytest.mark.asyncio
    async def test_bad_response_silence_with_moai(self, fake_time, caplog):
        """65.1: LLMBadResponseError (модель жива, ответила пустым) → молчание
        + 🗿; R13-фраза НЕ отправляется (это НЕ сбой LLM)."""
        llm = FakeLLM(error=LLMBadResponseError("chat/completions: empty content"))
        service = _make_service(llm=llm)
        bot = _bot()
        msg = _message(message_id=88)
        with caplog.at_level(logging.WARNING):
            await service.handle(bot, msg, msg.from_user)
        bot.send_message.assert_not_called()
        bot.set_message_reaction.assert_awaited_once()
        assert any("empty answer" in r.message for r in caplog.records)

    @pytest.mark.asyncio
    async def test_temperature_from_user_prefs(self, fake_time):
        """65.8 (T-476): пресет юзера из user_prefs попадает в generate."""
        d = DatabaseService(":memory:")
        await d.initialize()
        await d.set_user_tone_preset(CHAT_ID, 10, "chatty")
        llm = FakeLLM()
        service = _make_service(db=d, llm=llm)
        await service.handle(_bot(), _message(), _user())
        assert llm.temperature == settings.CHAT_TEMPERATURE_CHATTY
        await d.close()

    @pytest.mark.asyncio
    async def test_temperature_default_preset(self, fake_time):
        """65.8: нет пресета в user_prefs → дефолт-пресет (balanced)."""
        llm = FakeLLM()
        service = _make_service(db=FakeDB(), llm=llm)
        await service.handle(_bot(), _message(), _user())
        assert llm.temperature == settings.CHAT_TEMPERATURE_BALANCED

    @pytest.mark.asyncio
    async def test_cooldown_phrase_after_burst(self, fake_time):
        llm = FakeLLM()
        service = _make_service(llm=llm, throttle=DirectChatThrottle(3, 300.0))
        bot = _bot()
        for i in range(3):
            await service.handle(bot, _message(message_id=i), _user())
        llm_calls_after_burst = llm.messages
        await service.handle(bot, _message(message_id=99), _user())
        assert llm.messages is llm_calls_after_burst   # LLM НЕ вызван (кулдаун)
        assert bot.send_message.await_args.kwargs["reply_to_message_id"] == 99
        text = bot.send_message.await_args.args[1]
        candidates = [p.replace("{remaining_time}", "5 мин") for p in CHAT_COOLDOWN_PHRASES]
        assert text in candidates                   # фраза R50-7 с подстановкой

    @pytest.mark.asyncio
    async def test_cooldown_does_not_call_llm(self, fake_time, chat_limits):
        chat_limits(burst=1, cooldown=300.0)
        llm = FakeLLM()
        service = _make_service(llm=llm, throttle=DirectChatThrottle(1, 300.0))
        bot = _bot()
        await service.handle(bot, _message(), _user())
        assert llm.messages is not None              # первый — сработал
        await service.handle(bot, _message(message_id=2), _user())
        assert bot.send_message.await_args.args[1] in [
            p.replace("{remaining_time}", "5 мин") for p in CHAT_COOLDOWN_PHRASES]

    @pytest.mark.asyncio
    async def test_llm_error_uses_error_pool(self, fake_time, caplog):
        llm = FakeLLM(error=LLMError("апи сдохло"))
        service = _make_service(llm=llm)
        bot = _bot()
        with caplog.at_level(logging.WARNING):
            await service.handle(bot, _message(), _user())
        assert any("[direct] LLM failed" in r.message for r in caplog.records)
        assert bot.send_message.await_args.args[1] in CHAT_ERROR_PHRASES

    @pytest.mark.asyncio
    async def test_unexpected_error_uses_error_pool(self, fake_time):
        llm = FakeLLM(error=RuntimeError("внезапно"))
        service = _make_service(llm=llm)
        bot = _bot()
        await service.handle(bot, _message(), _user())
        assert bot.send_message.await_args.args[1] in CHAT_ERROR_PHRASES

    @pytest.mark.asyncio
    async def test_post_delivery_exception_does_not_send_fallback(
            self, fake_time):
        """P0D: после фактической доставки текста сбой пост-фазы не должен
        добавлять в чат второе аварийное сообщение."""
        service = _make_service(llm=FakeLLM(text="готовый ответ"))
        service._send_direct_answer = AsyncMock(return_value=777)
        service.remember_bot_reply = AsyncMock(
            side_effect=RuntimeError("post-send failure"))
        bot = _bot()
        await service.handle(bot, _message(message_id=201), _user())
        service._send_direct_answer.assert_awaited_once()
        bot.send_message.assert_not_called()

    @pytest.mark.asyncio
    async def test_error_fallback_preserves_author_pool_and_random_choice(
            self, fake_time, monkeypatch):
        """Owner 2026-12-16: аварийная ветка использует дословный
        CHAT_ERROR_PHRASES через random.choice, включая исходную тональность."""
        chosen = "мои мозги расплавились от твоего бреда"
        calls = []

        def fake_choice(seq):
            calls.append(seq)
            return chosen

        monkeypatch.setattr(
            "services.direct_chat_service.random.choice", fake_choice)
        llm = FakeLLM(error=LLMError("апи сдохло"))
        service = _make_service(llm=llm)
        bot = _bot()
        await service.handle(bot, _message(message_id=301), _user())
        assert calls == [CHAT_ERROR_PHRASES]
        assert bot.send_message.await_args.args[1] == chosen
        assert bot.send_message.await_args.kwargs["reply_to_message_id"] == 301

    @pytest.mark.asyncio
    async def test_identical_error_phrase_is_not_suppressed(
            self, fake_time, monkeypatch):
        """Совпадение двух независимо выбранных случайных реплик — не дефект:
        запрета на повторение одинаковой аварийной фразы нет."""
        chosen = "мои мозги расплавились от твоего бреда"
        monkeypatch.setattr(
            "services.direct_chat_service.random.choice",
            lambda seq: chosen)
        llm = FakeLLM(error=LLMError("апи сдохло"))
        service = _make_service(llm=llm)
        bot = _bot()
        await service.handle(bot, _message(message_id=302), _user())
        await service.handle(bot, _message(message_id=303), _user())
        sent = [call.args[1] for call in bot.send_message.await_args_list]
        assert sent == [chosen, chosen]
        reply_targets = [call.kwargs.get("reply_to_message_id")
                         for call in bot.send_message.await_args_list]
        assert reply_targets == [302, 303]


def _cfg(**overrides):
    """Копия frozen-Settings с переопределениями (65.x-выключатели в тестах)."""
    return dataclasses.replace(settings, **overrides)


class TestSilenceAfterCooldowns:
    """65.3 (T-471): стачка кулдаунов подряд (throttle_state scope=
    'direct_silence') → при CHAT_SILENCE_AFTER_COOLDOWNS — молчание без фразы;
    успешный допуск сбрасывает стачку."""

    async def _make(self, path, chat_limits=None):
        if chat_limits is not None:
            chat_limits(burst=1, cooldown=300.0)
        d = DatabaseService(str(path))
        await d.initialize()
        service = _make_service(
            db=d, llm=FakeLLM(),
            throttle=PersistentThrottle(1, 300.0, "direct_chat", d))
        return d, service

    async def _streak(self, d, chat_id, user_id):
        cursor = await d.db.execute(
            "SELECT burst_left FROM throttle_state "
            "WHERE scope='direct_silence' AND chat_id=? AND user_id=?",
            (chat_id, user_id))
        row = await cursor.fetchone()
        return None if row is None else row["burst_left"]

    @pytest.mark.asyncio
    async def test_silence_after_five_cooldowns(self, tmp_path, fake_wall, caplog,
                                                chat_limits):
        """1 успех → 4 кулдаун-фразы (стачка 1..4) → 5-й кулдаун — МОЛЧАНИЕ
        (без фразы R50-7), счётчик в БД."""
        d, service = await self._make(tmp_path / "silence.db", chat_limits)
        bot = _bot()
        for i in range(1, 7):
            await service.handle(bot, _message(message_id=i), _user())
        assert service.llm.call_count == 1
        assert bot.send_message.await_count == 5     # 1 ответ + 4 кулдаун-фразы
        assert await self._streak(d, CHAT_ID, 10) == 5
        with caplog.at_level(logging.WARNING):
            await service.handle(bot, _message(message_id=99), _user())
        assert bot.send_message.await_count == 5     # 6-й кулдаун — молчание
        assert any("silent after" in r.message for r in caplog.records)
        await d.close()

    @pytest.mark.asyncio
    async def test_success_resets_streak(self, tmp_path, fake_wall,
                                         monkeypatch, chat_limits):
        # MCA-22 (C7): тест проверяет таргетированно silence-streak —
        # duplicate guard выключен (детерминированный FakeLLM дал бы
        # санкционированную §18 regeneration-попытку на повторном вопросе).
        monkeypatch.setattr(mca_gates, "response_freshness_guard_enabled",
                            lambda: False)
        d, service = await self._make(tmp_path / "reset.db", chat_limits)
        bot = _bot()
        for i in range(1, 7):
            await service.handle(bot, _message(message_id=i), _user())
        assert await self._streak(d, CHAT_ID, 10) == 5
        fake_wall["now"] += 301.0                  # кулдаун истёк → допуск
        # P0 (26.11.2026): «бот» больше не форсирует reply (вопрос — всегда
        # содержательный REPLY, поэтому тест меряет именно сброс стачки).
        await service.handle(bot, _message(text="как дела?", message_id=7),
                             _user())
        assert service.llm.call_count == 2         # успех — LLM вызван
        assert await self._streak(d, CHAT_ID, 10) is None   # стачка сброшена
        await d.close()

    @pytest.mark.asyncio
    async def test_silence_disabled_old_behavior(self, tmp_path, fake_wall, monkeypatch,
                                                 chat_limits):
        """65.3: CHAT_SILENCE_ENABLED=false → стачка не считается — фраза
        R50-7 приходит на КАЖДЫЙ кулдаун (ровно старое поведение)."""
        chat_limits(burst=1, cooldown=300.0)
        monkeypatch.setattr(
            "services.direct_chat_service.settings",
            _cfg(CHAT_SILENCE_ENABLED=False))
        d, service = await self._make(tmp_path / "off.db")
        bot = _bot()
        for i in range(1, 8):
            await service.handle(bot, _message(message_id=i), _user())
        assert bot.send_message.await_count == 7   # 1 ответ + 6 фраз
        assert await self._streak(d, CHAT_ID, 10) is None
        await d.close()

    @pytest.mark.asyncio
    async def test_streak_lazy_reset_after_cooldown(self, tmp_path, fake_wall):
        """65.3: bump обнуляет стачку, если last_ts (последний кулдаун) старше
        CHAT_COOLDOWN_SECONDS («кулдауны уже не подряд»); reset — полный сброс."""
        d = DatabaseService(str(tmp_path / "lazy.db"))
        await d.initialize()
        streak = SilenceStreak(300.0, d)
        assert await streak.bump(CHAT_ID, 10) == 1
        fake_wall["now"] += 150.0
        assert await streak.bump(CHAT_ID, 10) == 2
        fake_wall["now"] += 301.0                 # > 300 от последнего кулдауна
        assert await streak.bump(CHAT_ID, 10) == 1
        await streak.reset(CHAT_ID, 10)
        assert await streak.bump(CHAT_ID, 10) == 1
        await d.close()


class TestStyleAnchorsAndMoodRemoved:
    """UR-E (UNIFIED-REPLY, UR-14/UR-16/UR-RES-06): секции <style_anchors> и
    <mood> УДАЛЕНЫ из активной сборки. Прошлые реплики бота остаются в
    истории (данные не трогаются), но не становятся стилевой инструкцией;
    тон выбирает L1. <protected_facts> (65.10) сохранён; системный промпт
    и владельческие инструкции не менялись."""

    @pytest.mark.asyncio
    async def test_no_style_anchors_even_with_replies(self, fake_time):
        """UR-14: записи прошлых ответов бота в истории есть, но блок
        <style_anchors> с «подражай…» в payload не строится (флаг
        legacy/read-only — поведение не зависит от его значения)."""
        d = DatabaseService(":memory:")
        await d.initialize()
        service = _make_service(db=d)
        replies = ["норм отвечаю", "сцуко, ну держи", "да блин, всё пучком",
                   "короче, работает"]
        for i, text in enumerate(replies):
            await service.remember_bot_reply(CHAT_ID, i, text)
            fake_time["now"] += 1.0
        blocks = await service._build_user_content(CHAT_ID, _message(), "вася")
        assert all("<style_anchors>" not in b for b in blocks)
        assert all("подражай" not in b for b in blocks)
        # История не удалялась: те же реплики читаются как факты коммуникации.
        history = await d.last_bot_replies(CHAT_ID, 10, 2000.0)
        assert "норм отвечаю" in history
        await d.close()

    @pytest.mark.asyncio
    async def test_anchors_disabled_still_no_section(self, fake_time,
                                                     monkeypatch):
        monkeypatch.setattr(
            "services.direct_chat_service.settings",
            _cfg(CHAT_STYLE_ANCHORS_ENABLED=False))
        service = _make_service(db=FakeDB())
        blocks = await service._build_user_content(CHAT_ID, _message(), "вася")
        assert all("<style_anchors>" not in b for b in blocks)

    @pytest.mark.asyncio
    async def test_no_mood_label_flag_on(self, fake_time):
        """UR-16: лексический mood-ярлык не подмешивается в L2 даже при
        включённом совместимом флаге (флаг больше не создаёт скрытых
        директив)."""
        service = _make_service()
        blocks = await service._build_user_content(
            CHAT_ID, _message(text="нахуй это всё бесит"), "вася")
        assert all("<mood>" not in b for b in blocks)
        assert all("подстрой тон" not in b for b in blocks)

    @pytest.mark.asyncio
    async def test_mood_disabled_no_block(self, fake_time, monkeypatch):
        monkeypatch.setattr(
            "services.direct_chat_service.settings",
            _cfg(CHAT_MOOD_ENABLED=False))
        service = _make_service()
        blocks = await service._build_user_content(
            CHAT_ID, _message(text="нахуй это всё бесит"), "вася")
        assert all("<mood>" not in b for b in blocks)

    @pytest.mark.asyncio
    async def test_protected_facts_block(self, fake_time):
        d = DatabaseService(":memory:")
        await d.initialize()
        await d.db.execute(
            "INSERT INTO protected_facts (chat_id, user_name, fact, created_at) "
            "VALUES (?, ?, ?, ?)",
            (CHAT_ID, "вася", "день рождения 5 мая", 1.0))
        await d.db.commit()
        service = _make_service(db=d)
        blocks = await service._build_user_content(CHAT_ID, _message(), "вася")
        protected = next(b for b in blocks if b.startswith("<protected_facts>"))
        assert "день рождения 5 мая" in protected
        # чужой юзер → секции нет
        blocks_other = await service._build_user_content(CHAT_ID, _message(), "петя")
        assert all("<protected_facts>" not in b for b in blocks_other)
        await d.close()

    @pytest.mark.asyncio
    async def test_chat_level_fact_visible_to_everyone(self, fake_time):
        """Раунд 5 (T-732): чат-уровневый protected-факт (user_name NULL —
        лор чата) виден ВСЕМ юзерам чата в <protected_facts>."""
        d = DatabaseService(":memory:")
        await d.initialize()
        await d.db.execute(
            "INSERT INTO protected_facts (chat_id, user_name, fact, created_at) "
            "VALUES (?, NULL, 'конфа пермская, из джаббера', 1.0)",
            (CHAT_ID,))
        await d.db.commit()
        service = _make_service(db=d)
        for name in ("вася", "петя"):
            blocks = await service._build_user_content(
                CHAT_ID, _message(), name)
            protected = next(b for b in blocks
                             if b.startswith("<protected_facts>"))
            assert "конфа пермская, из джаббера" in protected
        # user-факты других юзеров по-прежнему не видны (include False-путь)
        blocks_other = await service._build_user_content(
            CHAT_ID, _message(), "вася")
        assert any(b.startswith("<protected_facts>") for b in blocks_other)
        await d.close()


class TestForgetAndClear:
    """65.5/65.10 (T-478): /forget — FTS-удаление конкретных фактов юзера,
    protected_facts НЕ трогаются, журнал graph_fact_compressions; /clear —
    bot_replies чата + bot_direct_reply-факты юзера, chat_history живёт."""

    @pytest.mark.asyncio
    async def test_forget_removes_matching_direct_facts(self, tmp_path):
        d = DatabaseService(str(tmp_path / "forget.db"))
        await d.initialize()
        await d.insert_graph_fact(
            CHAT_ID, "вася любит дроны", "bot_direct_reply", None, target_user="вася")
        await d.insert_graph_fact(
            CHAT_ID, "вася любит пиво", "bot_direct_reply", None, target_user="вася")
        await d.insert_graph_fact(
            CHAT_ID, "петя любит дроны", "bot_direct_reply", None, target_user="петя")
        removed = await d.forget_direct_facts(CHAT_ID, "вася", "дроны", int(time.time()))
        assert removed == 1
        cursor = await d.db.execute("SELECT fact FROM graph_facts WHERE chat_id = ?", (CHAT_ID,))
        facts = [row["fact"] for row in await cursor.fetchall()]
        assert "вася любит дроны" not in facts
        assert "вася любит пиво" in facts
        assert "петя любит дроны" in facts
        cursor = await d.db.execute(
            "SELECT reason, fact_before, fact_after FROM graph_fact_compressions")
        rows = await cursor.fetchall()
        assert len(rows) == 1
        assert rows[0]["reason"] == "forget"
        assert rows[0]["fact_before"] == "вася любит дроны"
        assert rows[0]["fact_after"] is None
        await d.close()

    @pytest.mark.asyncio
    async def test_forget_skips_protected_facts(self, tmp_path):
        d = DatabaseService(str(tmp_path / "protected.db"))
        await d.initialize()
        await d.insert_graph_fact(
            CHAT_ID, "вася любит дроны", "bot_direct_reply", None, target_user="вася")
        await d.db.execute(
            "INSERT INTO protected_facts (chat_id, user_name, fact, created_at) "
            "VALUES (?, ?, ?, ?)",
            (CHAT_ID, "вася", "вася любит дроны", 1.0))
        await d.db.commit()
        removed = await d.forget_direct_facts(CHAT_ID, "вася", "дроны", int(time.time()))
        assert removed == 0                            # защищённый факт НЕ удалён
        cursor = await d.db.execute("SELECT fact FROM graph_facts WHERE chat_id = ?", (CHAT_ID,))
        facts = [row["fact"] for row in await cursor.fetchall()]
        assert "вася любит дроны" in facts
        await d.close()

    @pytest.mark.asyncio
    async def test_forget_empty_phrase_returns_zero(self, tmp_path):
        d = DatabaseService(str(tmp_path / "empty.db"))
        await d.initialize()
        assert await d.forget_direct_facts(CHAT_ID, "вася", "  ", int(time.time())) == 0
        await d.close()

    @pytest.mark.asyncio
    async def test_forget_fts_failure_fail_open(self, tmp_path, monkeypatch, caplog):
        """T-502: падение FTS MATCH (битый индекс) → WARNING + возврат 0
        (fail-open); факты не тронуты, хендлер не роняется."""
        import sqlite3

        d = DatabaseService(str(tmp_path / "forget_broken.db"))
        await d.initialize()
        await d.insert_graph_fact(
            CHAT_ID, "вася любит дроны", "bot_direct_reply", None,
            target_user="вася")
        original = d.db.execute

        async def broken_match(query, params=None):
            if "MATCH" in str(query):
                raise sqlite3.OperationalError(
                    "database disk image is malformed")
            return await original(query, params)

        monkeypatch.setattr(d.db, "execute", broken_match)
        with caplog.at_level(logging.WARNING):
            removed = await d.forget_direct_facts(
                CHAT_ID, "вася", "дроны", int(time.time()))
        assert removed == 0
        assert any("/forget FTS search failed" in r.message
                   for r in caplog.records)
        cursor = await original(
            "SELECT fact FROM graph_facts WHERE chat_id = ?", (CHAT_ID,))
        facts = [row["fact"] for row in await cursor.fetchall()]
        assert facts == ["вася любит дроны"]      # fail-open: ничего не удалено
        await d.close()

    @pytest.mark.asyncio
    async def test_clear_direct_dialogue(self, tmp_path):
        d = DatabaseService(str(tmp_path / "clear.db"))
        await d.initialize()
        await d.insert_graph_fact(
            CHAT_ID, "вася любит дроны", "bot_direct_reply", None, target_user="вася")
        await d.insert_graph_fact(
            CHAT_ID, "петя любит дроны", "bot_direct_reply", None, target_user="петя")
        await d.insert_graph_fact(CHAT_ID, "фон чата", "chat_history", None)
        await d.upsert_bot_reply(CHAT_ID, 1, "ответ", time.time())
        removed = await d.clear_direct_dialogue(CHAT_ID, "вася")
        assert removed == 1
        cursor = await d.db.execute("SELECT COUNT(*) AS c FROM bot_replies WHERE chat_id = ?", (CHAT_ID,))
        assert (await cursor.fetchone())["c"] == 0       # цепочки чата стёрты
        cursor = await d.db.execute("SELECT fact FROM graph_facts WHERE chat_id = ?", (CHAT_ID,))
        facts = [row["fact"] for row in await cursor.fetchall()]
        assert "вася любит дроны" not in facts           # факт юзера удалён
        assert "петя любит дроны" in facts               # чужой факт живёт
        assert "фон чата" in facts                       # chat_history не тронут
        await d.close()


class TestBotRepliesLru:
    """63.6 #6: персистентные bot_replies (TTL 3600 + cap 200) — правка
    in-memory LRU 58.6; get после «рестарта» работает."""

    @pytest.mark.asyncio
    async def test_lru_eviction_and_ttl(self, fake_time):
        d = DatabaseService(":memory:")
        await d.initialize()
        service = _make_service(db=d)
        for i in range(5):
            await service.remember_bot_reply(CHAT_ID, i, f"ответ {i}")
        assert await service.get_bot_reply(CHAT_ID, 0) == "ответ 0"
        fake_time["now"] += 3601.0                   # TTL истёк
        assert await service.get_bot_reply(CHAT_ID, 1) is None
        cursor = await d.db.execute(
            "SELECT COUNT(*) AS c FROM bot_replies WHERE chat_id = ? AND tg_message_id = ?",
            (CHAT_ID, 1))
        assert (await cursor.fetchone())["c"] == 0   # ленивый DELETE на чтении
        await d.close()

    @pytest.mark.asyncio
    async def test_evicts_oldest_when_over_limit(self, fake_time):
        d = DatabaseService(":memory:")
        await d.initialize()
        service = _make_service(db=d)
        for i in range(300):
            await service.remember_bot_reply(CHAT_ID, i, f"ответ {i}")
            fake_time["now"] += 1.0          # монотонная стена → детерминированный LRU
        cursor = await d.db.execute("SELECT COUNT(*) AS c FROM bot_replies")
        assert (await cursor.fetchone())["c"] == 200
        assert await service.get_bot_reply(CHAT_ID, 0) is None     # вытеснен
        assert await service.get_bot_reply(CHAT_ID, 299) == "ответ 299"
        await d.close()

    @pytest.mark.asyncio
    async def test_survives_restart(self, tmp_path):
        """63.6 #6: новый сервис на той же БД видит ответы бота."""
        path = str(tmp_path / "replies.db")
        d1 = DatabaseService(path)
        await d1.initialize()
        service1 = _make_service(db=d1)
        await service1.remember_bot_reply(CHAT_ID, 42, "цепочка жива")
        await d1.close()

        d2 = DatabaseService(path)
        await d2.initialize()
        service2 = _make_service(db=d2)
        assert await service2.get_bot_reply(CHAT_ID, 42) == "цепочка жива"
        await d2.close()

    @pytest.mark.asyncio
    async def test_get_missing_is_none(self, fake_time):
        d = DatabaseService(":memory:")
        await d.initialize()
        service = _make_service(db=d)
        assert await service.get_bot_reply(CHAT_ID, 777) is None
        await d.close()


class RecordingLLM:
    """Считает параллельные вызовы generate: active > 1 = замок нарушен;
    порядок входов фиксируется."""

    def __init__(self, text="ок", delay=0.02):
        self.text = text
        self.delay = delay
        self.active = 0
        self.max_active = 0
        self.order = []

    async def generate(self, messages, temperature=None, chat_id=None,
                       **kwargs):
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        self.order.append(len(self.order) + 1)
        await asyncio.sleep(self.delay)
        self.active -= 1
        return self.text


class TestChatLock:
    """63.6 #7 (T-461, R60-2) — раунд N (T-840): per-chat пул семафоров
    вместо замка. При N=1 (limits.smartmodule_concurrency_per_chat=1) —
    строгая очередь как раньше: генерация сериализована, порядок ответов
    сохранён (FIFO), таймаут → CHAT_LOCK_BUSY_PHRASES. Поведение N>1 —
    tests/test_direct_chat_concurrency.py."""

    @pytest.fixture
    def serial_pool(self, monkeypatch):
        """Чистый синглтон пула со строгой очередью (N=1) на время теста."""
        import config.settings as settings_module
        from services import smartmodule_concurrency as smc
        from services.smartmodule_concurrency import (
            reset_smartmodule_concurrency_pool,
        )
        monkeypatch.setattr(
            smc, "settings",
            settings_module.Settings(
                SMARTMODULE_CONCURRENCY_PER_CHAT=1,
                SMARTMODULE_CONCURRENCY_WAIT_SECONDS=60.0))
        reset_smartmodule_concurrency_pool()
        yield
        reset_smartmodule_concurrency_pool()

    @pytest.mark.asyncio
    async def test_parallel_handles_serialized_and_ordered(self, fake_time,
                                                           serial_pool):
        llm = RecordingLLM()
        service = _make_service(llm=llm, throttle=DirectChatThrottle(10, 300.0))

        async def run(mid):
            await service.handle(_bot(), _message(message_id=mid), _user())

        await asyncio.gather(run(1), run(2), run(3))
        assert llm.max_active == 1          # генерация НЕ параллельна (N=1)
        assert llm.order == [1, 2, 3]       # FIFO: ответы в порядке обращений

    @pytest.mark.asyncio
    async def test_lock_wait_timeout_sends_busy_phrase(self, fake_time,
                                                       monkeypatch,
                                                       serial_pool):
        import config.settings as settings_module
        monkeypatch.setattr(
            "services.direct_chat_service.settings",
            settings_module.Settings(CHAT_LOCK_WAIT_SECONDS=0.05))
        gated = GatedLLM(text="пробный ответ")
        service = _make_service(llm=gated, throttle=DirectChatThrottle(10, 300.0))
        bot1, bot2 = _bot(), _bot()

        async def run_first():
            await service.handle(bot1, _message(message_id=1), _user())

        task = asyncio.ensure_future(run_first())
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert gated.call_count == 1              # первая генерация висит на gated
        # Live 2.58.315 (SEM-P0-B5): таймаут слота даёт busy-фразу, но ход не
        # теряется — он ждёт слот и затем доставляет настоящий ответ.
        second = asyncio.ensure_future(
            service.handle(bot2, _message(message_id=2), _user()))
        await asyncio.sleep(0.2)
        assert bot2.send_message.await_count == 1
        assert bot2.send_message.await_args.args[1] in CHAT_LOCK_BUSY_PHRASES
        assert bot2.send_message.await_args.kwargs["reply_to_message_id"] == 2
        assert not second.done()
        gated.enter.set()
        await asyncio.wait_for(
            asyncio.gather(task, second), timeout=5)
        assert bot1.send_message.await_args.args[1] == gated.text   # первая не пострадала
        assert bot2.send_message.await_count >= 2                   # настоящий ответ
        assert bot2.send_message.await_args.args[1] == gated.text

    @pytest.mark.asyncio
    async def test_different_chats_not_blocked(self, fake_time, serial_pool):
        gated = GatedLLM(text="думаю")
        service = _make_service(llm=gated, throttle=DirectChatThrottle(10, 300.0))
        other_chat = -999

        async def run_first():
            await service.handle(_bot(), _message(message_id=1), _user())

        async def run_other():
            msg = _message(message_id=5, chat_id=other_chat)
            await service.handle(_bot(), msg, msg.from_user)

        task1 = asyncio.ensure_future(run_first())
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert gated.call_count == 1              # первый чат висит в генерации
        task2 = asyncio.ensure_future(run_other())
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert gated.call_count == 2              # другой чат НЕ ждал замок первого
        gated.enter.set()
        await asyncio.gather(task1, task2)

    @pytest.mark.asyncio
    async def test_cooldown_not_blocked_by_lock(self, fake_time, serial_pool,
                                                chat_limits):
        """63.2: кулдаун-фразы мгновенные — НЕ стоят в очереди за пулом."""
        chat_limits(burst=2, cooldown=300.0)
        gated = GatedLLM(text="думаю")
        service = _make_service(
            llm=gated, throttle=DirectChatThrottle(2, 300.0))

        async def run_first():
            await service.handle(_bot(), _message(message_id=1), _user())

        async def run_second():
            await service.handle(_bot(), _message(message_id=2), _user())

        task1 = asyncio.ensure_future(run_first())
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert gated.call_count == 1
        task2 = asyncio.ensure_future(run_second())   # заряд 2 списан → встаёт на слот
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        bot3 = _bot()
        await service.handle(bot3, _message(message_id=3), _user())   # 3-й — кулдаун сразу
        assert bot3.send_message.await_args.args[1] in [
            p.replace("{remaining_time}", "5 мин") for p in CHAT_COOLDOWN_PHRASES]
        gated.enter.set()
        await asyncio.gather(task1, task2)

    @pytest.mark.asyncio
    async def test_lock_released_after_llm_error(self, fake_time, serial_pool):
        """Слот пула освобождается и при падении генерации (finally)."""
        llm = FakeLLM(error=LLMError("апи сдохло"))
        service = _make_service(llm=llm, throttle=DirectChatThrottle(10, 300.0))
        await service.handle(_bot(), _message(message_id=1), _user())
        await service.handle(_bot(), _message(message_id=2), _user())
        assert llm.call_count == 2              # второй вызов НЕ завис на пуле


@pytest.fixture
def breaker_time(monkeypatch):
    """Мок time.monotonic в llm_circuit_breaker (CB живёт в своём модуле)."""
    state = {"now": 1000.0}

    class FakeTime:
        @staticmethod
        def monotonic():
            return state["now"]

    monkeypatch.setattr("services.llm_circuit_breaker.time", FakeTime)
    return state


class TestCircuitBreakerIntegration:
    """Epic 53 (62.3.3, тест-план 62.5 #11-13): CB-обёртка в DirectChatService."""

    @pytest.mark.asyncio
    async def test_cb_open_skips_llm_and_sends_down_phrase(self, fake_time, caplog):
        """62.5 #11: CB OPEN → llm.generate НЕ вызван, фраза из
        CHAT_LLM_DOWN_PHRASES, WARNING «circuit breaker open», reply_to."""
        breaker = LLMCircuitBreaker(failure_threshold=1, cooldown_seconds=300.0)
        breaker.on_failure()                          # OPEN
        llm = FakeLLM()
        service = _make_service(
            llm=llm, breaker=breaker,
            throttle=DirectChatThrottle(10, 300.0),
        )
        bot = _bot()
        msg = _message(message_id=55)
        with caplog.at_level(logging.WARNING):
            await service.handle(bot, msg, msg.from_user)
        assert llm.call_count == 0                    # 0 вызовов LLM
        assert bot.send_message.await_args.kwargs["reply_to_message_id"] == 55
        assert bot.send_message.await_args.args[1] in CHAT_LLM_DOWN_PHRASES
        assert any("circuit breaker open" in r.message for r in caplog.records)

    @pytest.mark.asyncio
    async def test_three_transient_failures_open_fourth_skips_llm(
            self, fake_time, chat_limits):
        """62.5 #12: 3× LLMServerError → CHAT_ERROR_PHRASES + OPEN; 4-й вызов —
        БЕЗ LLM, CHAT_LLM_DOWN_PHRASES."""
        chat_limits(burst=10, cooldown=300.0)   # CFG-01: лимит из конфиг-слоя
        breaker = LLMCircuitBreaker(failure_threshold=3, cooldown_seconds=300.0)
        llm = FakeLLM(error=LLMServerError(
            "LLM server error 502 after 3 attempts: https://api.test/v1/chat/completions"))
        service = _make_service(
            llm=llm, breaker=breaker,
            throttle=DirectChatThrottle(10, 300.0),
        )
        bot = _bot()
        for i in range(3):
            await service.handle(bot, _message(message_id=i), _user())
            assert bot.send_message.await_args.args[1] in CHAT_ERROR_PHRASES
        assert breaker.state == STATE_OPEN
        assert llm.call_count == 3
        await service.handle(bot, _message(message_id=99), _user())
        assert llm.call_count == 3                    # 4-й — без вызова LLM
        assert bot.send_message.await_args.args[1] in CHAT_LLM_DOWN_PHRASES

    @pytest.mark.asyncio
    async def test_transient_failure_increments_counter(self, fake_time):
        """LLMServerError → CHAT_ERROR_PHRASES (R50-8) + _failures==1."""
        breaker = LLMCircuitBreaker(failure_threshold=3)
        llm = FakeLLM(error=LLMServerError("LLM server error 500 after 3 attempts: u"))
        service = _make_service(llm=llm, breaker=breaker)
        bot = _bot()
        await service.handle(bot, _message(), _user())
        assert bot.send_message.await_args.args[1] in CHAT_ERROR_PHRASES
        assert breaker._failures == 1
        assert breaker.state == STATE_CLOSED

    @pytest.mark.asyncio
    async def test_auth_error_does_not_increment(self, fake_time):
        """62.5 #13: LLMAuthError → CHAT_ERROR_PHRASES, счётчик НЕ инкрементится."""
        breaker = LLMCircuitBreaker(failure_threshold=3)
        llm = FakeLLM(error=LLMAuthError("LLM auth failed (401): u"))
        service = _make_service(llm=llm, breaker=breaker)
        bot = _bot()
        await service.handle(bot, _message(), _user())
        assert bot.send_message.await_args.args[1] in CHAT_ERROR_PHRASES
        assert breaker._failures == 0

    @pytest.mark.asyncio
    async def test_success_resets_breaker(self, fake_time):
        """62.5 #13: 2 транзиентных фейла + успех → полный сброс CB."""
        breaker = LLMCircuitBreaker(failure_threshold=3)
        llm = FakeLLM(error=LLMServerError("LLM server error 502 after 3 attempts: u"))
        service = _make_service(llm=llm, breaker=breaker)
        bot = _bot()
        for _ in range(2):
            await service.handle(bot, _message(), _user())
        assert breaker._failures == 2
        llm.error = None                             # апстрим ожил
        await service.handle(bot, _message(), _user())
        assert breaker._failures == 0
        assert breaker.state == STATE_CLOSED

    @pytest.mark.asyncio
    async def test_half_open_non_transient_probe_reopens(self, breaker_time):
        """Отклонение от буквы 62.3.3 (см. отчёт): пробная генерация в
        HALF_OPEN, упавшая НЕ-транзиентно (LLMAuthError), снова открывает CB —
        иначе CB залипает в HALF_OPEN навсегда (пробная уже израсходована)."""
        breaker = LLMCircuitBreaker(failure_threshold=1, cooldown_seconds=300.0)
        llm = FakeLLM(error=LLMServerError("LLM server error 502 after 3 attempts: u"))
        service = _make_service(
            llm=llm, breaker=breaker,
            throttle=DirectChatThrottle(10, 300.0),
        )
        bot = _bot()
        await service.handle(bot, _message(), _user())   # OPEN (threshold=1)
        assert breaker.state == STATE_OPEN
        breaker_time["now"] += 300.0
        llm.error = LLMAuthError("LLM auth failed (401): u")   # проба: апстрим ответил 401
        await service.handle(bot, _message(), _user())
        assert breaker.state == STATE_OPEN              # не залипли в HALF_OPEN

    @pytest.mark.asyncio
    async def test_half_open_non_llm_error_probe_reopens(self, breaker_time, fake_time):
        """H1: half-open-проба падает НЕ-LLMError (RuntimeError из generate —
        аналог TelegramRetryAfter/ошибки БД в except Exception) → CB снова
        OPEN, а не навсегда HALF_OPEN."""
        breaker = LLMCircuitBreaker(failure_threshold=1, cooldown_seconds=300.0)
        llm = FakeLLM(error=LLMServerError("LLM server error 502 after 3 attempts: u"))
        service = _make_service(
            llm=llm, breaker=breaker,
            throttle=DirectChatThrottle(10, 300.0),
        )
        bot = _bot()
        await service.handle(bot, _message(), _user())   # OPEN (threshold=1)
        assert breaker.state == STATE_OPEN
        breaker_time["now"] += 300.0                     # кулдаун истёк
        llm.error = RuntimeError("внезапно")             # проба: не-LLMError
        await service.handle(bot, _message(), _user())
        assert bot.send_message.await_args.args[1] in CHAT_ERROR_PHRASES
        assert breaker.state == STATE_OPEN               # не залипли в HALF_OPEN

    @pytest.mark.asyncio
    async def test_timeout_error_increments_counter(self, fake_time):
        """62.3.3: LLMTimeoutError — транзиентный класс → CB._failures==1."""
        breaker = LLMCircuitBreaker(failure_threshold=3)
        llm = FakeLLM(error=LLMTimeoutError(
            "LLM request timed out after 3 attempts: u"))
        service = _make_service(llm=llm, breaker=breaker)
        bot = _bot()
        await service.handle(bot, _message(), _user())
        assert bot.send_message.await_args.args[1] in CHAT_ERROR_PHRASES
        assert breaker._failures == 1
        assert breaker.state == STATE_CLOSED

    @pytest.mark.asyncio
    async def test_transport_error_increments_counter(self, fake_time):
        """62.3.3: LLMTransportError — транзиентный класс → CB._failures==1."""
        breaker = LLMCircuitBreaker(failure_threshold=3)
        llm = FakeLLM(error=LLMTransportError(
            "LLM transport error after 3 attempts: u"))
        service = _make_service(llm=llm, breaker=breaker)
        bot = _bot()
        await service.handle(bot, _message(), _user())
        assert bot.send_message.await_args.args[1] in CHAT_ERROR_PHRASES
        assert breaker._failures == 1
        assert breaker.state == STATE_CLOSED

    @pytest.mark.asyncio
    async def test_half_open_concurrent_handles_single_probe(self, breaker_time, fake_time):
        """M2д: два параллельных handle() при истёкшем кулдауне → РОВНО одна
        пробная генерация; вторая получает down-фразу (CB HALF_OPEN)."""
        breaker = LLMCircuitBreaker(failure_threshold=1, cooldown_seconds=300.0)
        llm = FakeLLM(error=LLMServerError("LLM server error 502 after 3 attempts: u"))
        service = _make_service(
            llm=llm, breaker=breaker,
            throttle=DirectChatThrottle(10, 300.0),
        )
        await service.handle(_bot(), _message(), _user())   # OPEN (threshold=1)
        assert breaker.state == STATE_OPEN
        breaker_time["now"] += 300.0                     # кулдаун истёк
        gated = GatedLLM(text="пробный ответ")
        service.llm = gated
        bot1, bot2 = _bot(), _bot()
        async def run(bot, mid):
            await service.handle(bot, _message(message_id=mid), _user())
            return bot

        task = asyncio.ensure_future(
            asyncio.gather(run(bot1, 1), run(bot2, 2)))
        await asyncio.sleep(0)                           # обе задачи начали handle
        await asyncio.sleep(0)                           # дожали до точек блокировки
        # Пробная генерация висит на gated — второй handle должен увидеть
        # HALF_OPEN и отдать down-фразу БЕЗ вызова LLM.
        assert breaker.state == STATE_HALF_OPEN
        assert gated.call_count == 1                     # ровно одна проба
        assert bot2.send_message.await_args.args[1] in CHAT_LLM_DOWN_PHRASES
        gated.enter.set()                                # проба успешна
        await task
        assert breaker.state == STATE_CLOSED             # успех → сброс
        assert gated.call_count == 1

    @pytest.mark.asyncio
    async def test_cb_disabled_by_settings(self, fake_time, monkeypatch):
        """LLM_CB_ENABLED=False → breaker None, поведение как раньше."""
        import config.settings as settings_module
        new_settings = settings_module.Settings(LLM_CB_ENABLED=False)
        monkeypatch.setattr("services.direct_chat_service.settings", new_settings)
        llm = FakeLLM(error=LLMError("апи сдохло"))
        service = _make_service(llm=llm)
        assert service._breaker is None
        bot = _bot()
        await service.handle(bot, _message(), _user())
        assert bot.send_message.await_args.args[1] in CHAT_ERROR_PHRASES

    @pytest.mark.asyncio
    async def test_throttle_charge_spent_when_cb_open(self, fake_time, chat_limits):
        """62.1 в.5: при CB OPEN заряд троттлинга списывается как обычно."""
        chat_limits(burst=1, cooldown=300.0)     # CFG-01: лимит из конфиг-слоя
        breaker = LLMCircuitBreaker(failure_threshold=1, cooldown_seconds=300.0)
        breaker.on_failure()
        throttle = DirectChatThrottle(1, 300.0)
        service = _make_service(llm=FakeLLM(), breaker=breaker, throttle=throttle)
        bot = _bot()
        await service.handle(bot, _message(), _user())           # OPEN → down-фраза
        assert bot.send_message.await_args.args[1] in CHAT_LLM_DOWN_PHRASES
        assert throttle.allow(CHAT_ID, 10) > 0                   # заряд израсходован


class SummaryDB:
    """FakeDB + бегущий конспект (64.6). Раунд 8 (D5/T-802): строка несёт
    raw_count (метка объёма «фон: конспект из N сообщений…»).
    Раунд 8 (E2/T-804): get_summary_level — уровень 2 (широкий фон), None —
    уровня нет (инжект L2 не выполняется)."""

    def __init__(self, summary=None, level2=None):
        self.summary = summary          # dict | None
        self.level2 = level2            # dict | None (chat_summary_levels)

    async def get_running_summary(self, chat_id, now):
        return self.summary

    async def get_summary_level(self, chat_id, level):
        return self.level2

    async def get_smart_message_by_tg_id(self, chat_id, tg_message_id):
        return None


class TestEpic60RunningSummaryContext:
    """Epic 60 (64.6, T-467): <Global_Context> = конспект + дословный хвост
    сообщений с ts > window_end_ts. Раунд 8 (D2/D5/T-799/T-802): голова
    (метка + конспект) держится при обрезке, хвост режется первым; метка
    объёма — первая строка body."""

    @pytest.mark.asyncio
    async def test_global_context_uses_summary_plus_tail(self, fake_time):
        summary = {"summary": "суть окна: спорили про дроны",
                   "window_end_ts": 200, "raw_count": 3}
        window = [
            _window_row(ts=100, text="старое сообщение"),
            _window_row(ts=200, text="последнее покрытое"),
            _window_row(ts=300, text="новое сообщение"),
        ]
        service = _make_service(memory=FakeMemory(window=window),
                                db=SummaryDB(summary))
        blocks = await service._build_user_content(CHAT_ID, _message(), "вася")
        global_block = next(b for b in blocks if b.startswith("<Global_Context>"))
        body = global_block[len("<Global_Context>\n"):-len("\n</Global_Context>")]
        # D5: метка summary-режима первой строкой (каноническая форма);
        # SPEECH-P0-A2: конспект помечен «пересказ, не источник».
        assert body.split("\n")[0] == (
            "фон: конспект из 3 сообщений, ниже дословно свежий хвост "
            "— пересказ, не источник")
        assert "суть окна: спорили про дроны" in body
        assert "новое сообщение" in body
        assert "старое сообщение" not in body
        assert "последнее покрытое" not in body

    @pytest.mark.asyncio
    async def test_summary_kept_when_tail_trimmed(self, fake_time, caplog):
        """D2/T-799: под внутренним давлением первым режется verbatim-хвост
        (после summary), конспект-голова остаётся."""
        summary = {"summary": "суть окна: спорили про дроны",
                   "window_end_ts": 100, "raw_count": 1}
        tail = [f"хвостовая реплика {i} очень длинная чтобы переполнить лимит токенов в блоке фона" * 40
                for i in range(6)]
        window = ([_window_row(ts=50, text="покрытое")] +
                  [_window_row(ts=200 + i, text=t) for i, t in enumerate(tail)])
        service = _make_service(memory=FakeMemory(window=window),
                                db=SummaryDB(summary))
        with caplog.at_level(logging.WARNING):
            blocks = await service._build_user_content(CHAT_ID, _message(), "вася")
        global_block = next(b for b in blocks if b.startswith("<Global_Context>"))
        body = global_block[len("<Global_Context>\n"):-len("\n</Global_Context>")]
        assert ("фон: конспект из 1 сообщений, ниже дословно свежий хвост "
                "— пересказ, не источник") in body
        assert "суть окна: спорили про дроны" in body    # конспект держится
        assert any("global context truncated" in r.message
                   for r in caplog.records)

    @pytest.mark.asyncio
    async def test_no_summary_falls_back_to_recent_window(self, fake_time):
        window = [_window_row(ts=300, text="обычное сообщение")]
        service = _make_service(memory=FakeMemory(window=window),
                                db=SummaryDB(None))
        blocks = await service._build_user_content(CHAT_ID, _message(), "вася")
        global_block = next(b for b in blocks if b.startswith("<Global_Context>"))
        body = global_block[len("<Global_Context>\n"):-len("\n</Global_Context>")]
        # D5: verbatim-метка — первая строка
        assert body.split("\n")[0] == "фон: дословно последние 1 сообщений"
        assert "обычное сообщение" in body

    @pytest.mark.asyncio
    async def test_summary_db_error_falls_back(self, fake_time, caplog):
        """Ошибка чтения конспекта → обычный путь (WARNING, не бросает)."""
        import logging

        class BrokenSummaryDB:
            async def get_running_summary(self, chat_id, now):
                raise RuntimeError("бд упала")

            async def get_summary_level(self, chat_id, level):
                return None

            async def get_smart_message_by_tg_id(self, chat_id, tg_message_id):
                return None

        window = [_window_row(ts=300, text="обычное сообщение")]
        service = _make_service(memory=FakeMemory(window=window),
                                db=BrokenSummaryDB())
        with caplog.at_level(logging.WARNING):
            blocks = await service._build_user_content(CHAT_ID, _message(), "вася")
        global_block = next(b for b in blocks if b.startswith("<Global_Context>"))
        assert "обычное сообщение" in global_block
        assert any("running summary read failed" in r.message
                   for r in caplog.records)

    @pytest.mark.asyncio
    async def test_level2_injected_first_line_with_l1(self, fake_time):
        """E2/T-804: при наличии L1 и level-2 строка «широкий фон: …» —
        ПЕРВАЯ строка body <Global_Context>, затем метка summary-режима."""
        summary = {"summary": "суть окна: спорили про дроны",
                   "window_end_ts": 200, "raw_count": 3}
        level2 = {"summary": "раньше спорили про ракеты и запуски",
                  "msg_count_highwater": 500}
        window = [
            _window_row(ts=100, text="старое сообщение"),
            _window_row(ts=200, text="последнее покрытое"),
            _window_row(ts=300, text="новое сообщение"),
        ]
        service = _make_service(memory=FakeMemory(window=window),
                                db=SummaryDB(summary, level2))
        blocks = await service._build_user_content(CHAT_ID, _message(), "вася")
        global_block = next(b for b in blocks if b.startswith("<Global_Context>"))
        body = global_block[len("<Global_Context>\n"):-len("\n</Global_Context>")]
        lines = body.split("\n")
        assert lines[0] == (
            "широкий фон: пересказ, не источник: "
            "раньше спорили про ракеты и запуски")
        assert lines[1] == (
            "фон: конспект из 3 сообщений, ниже дословно свежий хвост "
            "— пересказ, не источник")
        assert "суть окна: спорили про дроны" in body
        assert "новое сообщение" in body

    @pytest.mark.asyncio
    async def test_level2_not_injected_without_l1(self, fake_time):
        """E2: level-2 инжектится ТОЛЬКО вместе с L1 (без конспекта — только
        verbatim-фон; широкая строка не выводится)."""
        level2 = {"summary": "широкий фон: раньше спорили про ракеты",
                  "msg_count_highwater": 500}
        window = [_window_row(ts=300, text="обычное сообщение")]
        service = _make_service(memory=FakeMemory(window=window),
                                db=SummaryDB(None, level2))
        blocks = await service._build_user_content(CHAT_ID, _message(), "вася")
        global_block = next(b for b in blocks if b.startswith("<Global_Context>"))
        body = global_block[len("<Global_Context>\n"):-len("\n</Global_Context>")]
        assert "широкий фон" not in body
        assert body.split("\n")[0] == "фон: дословно последние 1 сообщений"

    @pytest.mark.asyncio
    async def test_level2_not_capped_by_char_budget(self, fake_time,
                                                   monkeypatch):
        """SXR-C3-02: L2-пересказ едет ПОЛНЫМ; секционный кап 1500 удалён,
        упаковку по реальному окну делает композер."""
        import dataclasses as _dc

        mod = _dc.replace(settings, CHAT_LEVEL2_MAX_CHARS=40)
        monkeypatch.setattr("services.direct_chat_service.settings", mod)
        level2_text = "начало-маркер " + "м" * 100 + " конец-маркер"
        summary = {"summary": "суть окна", "window_end_ts": 100, "raw_count": 1}
        level2 = {"summary": level2_text, "msg_count_highwater": 500}
        window = [_window_row(ts=200, text="новое сообщение")]
        service = _make_service(memory=FakeMemory(window=window),
                                db=SummaryDB(summary, level2))
        blocks = await service._build_user_content(CHAT_ID, _message(), "вася")
        global_block = next(b for b in blocks if b.startswith("<Global_Context>"))
        body = global_block[len("<Global_Context>\n"):-len("\n</Global_Context>")]
        assert "начало-маркер" in body
        assert "конец-маркер" in body                    # хвост больше не срезан

    @pytest.mark.asyncio
    async def test_level2_db_error_fail_open_keeps_l1(self, fake_time, caplog):
        """E2/NFR-6: ошибка чтения level-2 → WARNING, конспект L1 как был."""
        import logging

        class L2BrokenDB(SummaryDB):
            async def get_summary_level(self, chat_id, level):
                raise RuntimeError("бд упала")

        summary = {"summary": "суть окна: спорили про дроны",
                   "window_end_ts": 100, "raw_count": 2}
        window = [_window_row(ts=100, text="покрытое"),
                  _window_row(ts=200, text="свежее")]
        service = _make_service(memory=FakeMemory(window=window),
                                db=L2BrokenDB(summary))
        with caplog.at_level(logging.WARNING):
            blocks = await service._build_user_content(CHAT_ID, _message(), "вася")
        global_block = next(b for b in blocks if b.startswith("<Global_Context>"))
        body = global_block[len("<Global_Context>\n"):-len("\n</Global_Context>")]
        assert body.startswith("фон: конспект из 2 сообщений")
        assert "суть окна: спорили про дроны" in body
        assert any("level2 read failed" in r.message for r in caplog.records)


class TestRagDirectPipeline:
    """Раунд 8 (F2/T-808, F4/T-810): direct-сборка <RAG_Memory> — словарный
    дедуп фактов против текста <Global_Context>; LLM-реранк вызывается
    при flags.chat_rag_rerank_enabled=True, а фабричный дефолт флага — ON
    (условие, в котором измерялся приём памяти); явный flag off → 0 вызовов,
    ошибка реранка → исходные факты (fail-open)."""

    @pytest.mark.asyncio
    async def test_rag_fact_duplicating_tail_dropped(self, fake_time):
        window = [_window_row(user_id=10, author_name="вася",
                              text="вася купил новый айфон за сто тысяч")]
        rag_facts = [
            ("chat_history", "вася купил новый айфон", None),
            ("search_fact", "про дроны вчера обсуждали", None),
        ]
        memory = FakeMemory(window=window, rag_facts=rag_facts)
        service = _make_service(memory=memory)
        blocks = await service._build_user_content(CHAT_ID, _message(), "вася")
        rag_block = next(b for b in blocks if b.startswith("<RAG_Memory>"))
        assert "купил новый айфон" not in rag_block    # дубль хвоста выпал
        # MEMORY-06 (§7.5): канонический item_id приходит из единого retrieval
        # (как и у `with_meta`-выдачи прод-пути) — префикс «[fact:N]:» часть
        # существующего канонического рендера строки.
        assert "[поиск] [fact:2]: про дроны вчера обсуждали" in rag_block

    @pytest.mark.asyncio
    async def test_close_rag_fact_survives_dedup(self, fake_time):
        """Близкий, но не покрытый факт (0.75 < 0.8) остаётся в блоке."""
        window = [_window_row(user_id=10, author_name="вася",
                              text="вася купил новый айфон за сто тысяч")]
        rag_facts = [("chat_history", "вася купил новый айфон и чехол", None)]
        memory = FakeMemory(window=window, rag_facts=rag_facts)
        service = _make_service(memory=memory)
        blocks = await service._build_user_content(CHAT_ID, _message(), "вася")
        rag_block = next(b for b in blocks if b.startswith("<RAG_Memory>"))
        assert "вася купил новый айфон и чехол" in rag_block

    @pytest.mark.asyncio
    async def test_all_rag_deduped_block_omitted(self, fake_time):
        window = [_window_row(user_id=10, author_name="вася",
                              text="вася купил новый айфон за сто тысяч")]
        rag_facts = [("chat_history", "вася купил новый айфон", None)]
        memory = FakeMemory(window=window, rag_facts=rag_facts)
        service = _make_service(memory=memory)
        blocks = await service._build_user_content(CHAT_ID, _message(), "вася")
        assert all("<RAG_Memory>" not in b for b in blocks)

    @pytest.mark.asyncio
    async def test_rerank_off_flag_explicit_zero_calls(self, fake_time,
                                                       monkeypatch):
        """Флаг, выключенный явно (env/PG/чат), по-прежнему означает 0 LLM-
        вызовов: ветка реранка выходит до сериализации кандидатов."""
        import dataclasses as _dc

        mod = _dc.replace(settings, CHAT_RAG_RERANK_ENABLED=False)
        monkeypatch.setattr("services.direct_chat_service.settings", mod)
        memory = FakeMemory(
            window=[_window_row()],
            rag_facts=[("chat_history", "про дроны вчера", None)])
        service = _make_service(memory=memory)
        blocks = await service._build_user_content(
            CHAT_ID, _message(text="дроны"), "вася")
        rag_block = next(b for b in blocks if b.startswith("<RAG_Memory>"))
        assert "про дроны вчера" in rag_block
        assert memory.rerank_calls == []       # флаг off → 0 LLM-вызовов

    def test_rerank_factory_default_on_env_overrides(self, monkeypatch):
        """Фабричный дефолт флага — ON: ровно то состояние, в котором
        измерялись приём памяти и защита периодического добора (при OFF
        протектор добора — мёртвая ветка, добор нефильтрован). Явная
        env-переменная по-прежнему переопределяет дефолт."""
        import importlib

        import config.settings as _cs

        monkeypatch.delenv("CHAT_RAG_RERANK_ENABLED", raising=False)
        importlib.reload(_cs)
        assert _cs.Settings.CHAT_RAG_RERANK_ENABLED is True

        monkeypatch.setenv("CHAT_RAG_RERANK_ENABLED", "0")
        importlib.reload(_cs)
        assert _cs.Settings.CHAT_RAG_RERANK_ENABLED is False

        monkeypatch.setenv("CHAT_RAG_RERANK_ENABLED", "1")
        importlib.reload(_cs)
        assert _cs.Settings.CHAT_RAG_RERANK_ENABLED is True

    @pytest.mark.asyncio
    async def test_self_facts_not_in_factual_rag(self, fake_time):
        """SPEECH-P0-A2 (§self-echo; ПЕРЕОПРЕДЕЛЯЕТ F1/T-1482 D5/D7):
        self-факт (`bot_self_reply`) — не факт мира: в фактический
        <RAG_Memory> он не попадает (прошлые ответы остаются фрагментами
        истории диалога, не стилевыми инструкциями — UR-14), анти-эхо-
        инструкция не нужна."""
        memory = FakeMemory(
            window=[_window_row()],
            rag_facts=[("bot_self_reply", "[Бот] заявил: любит грибы",
                        1_700_000_000)])
        service = _make_service(memory=memory)
        blocks = await service._build_user_content(
            CHAT_ID, _message(text="грибы"), "вася")
        assert not any(b.startswith("<RAG_Memory>") for b in blocks)

    @pytest.mark.asyncio
    async def test_no_self_facts_no_anti_echo(self, fake_time):
        """F1: без self-фактов анти-эхо-инструкция НЕ добавляется."""
        from services.summary_memory import _SELF_ECHO_INSTRUCTION
        memory = FakeMemory(
            window=[_window_row()],
            rag_facts=[("chat_history", "про грибы вчера", None)])
        service = _make_service(memory=memory)
        blocks = await service._build_user_content(
            CHAT_ID, _message(text="грибы"), "вася")
        rag_block = next(b for b in blocks if b.startswith("<RAG_Memory>"))
        assert _SELF_ECHO_INSTRUCTION not in rag_block

    @pytest.mark.asyncio
    async def test_rerank_on_calls_memory_filter(self, fake_time, monkeypatch):
        import dataclasses as _dc

        mod = _dc.replace(settings, CHAT_RAG_RERANK_ENABLED=True)
        monkeypatch.setattr("services.direct_chat_service.settings", mod)
        memory = FakeMemory(
            window=[_window_row()],
            rag_facts=[("chat_history", "про дроны вчера", None),
                       ("search_fact", "про дроны в поиске", None)])
        service = _make_service(memory=memory)
        await service._build_user_content(
            CHAT_ID, _message(text="дроны"), "вася")
        assert len(memory.rerank_calls) == 1
        assert memory.rerank_calls[0][0] == "дроны"

    @pytest.mark.asyncio
    async def test_rerank_error_fail_open_keeps_facts(self, fake_time,
                                                      monkeypatch):
        import dataclasses as _dc

        mod = _dc.replace(settings, CHAT_RAG_RERANK_ENABLED=True)
        monkeypatch.setattr("services.direct_chat_service.settings", mod)

        class BoomMemory(FakeMemory):
            async def rerank_rag_facts(self, query, facts):
                raise RuntimeError("llm упал")

        memory = BoomMemory(
            window=[_window_row()],
            rag_facts=[("chat_history", "про дроны вчера", None)])
        service = _make_service(memory=memory)
        blocks = await service._build_user_content(
            CHAT_ID, _message(text="дроны"), "вася")
        rag_block = next(b for b in blocks if b.startswith("<RAG_Memory>"))
        assert "про дроны вчера" in rag_block       # fail-open


class _GateHot:
    """Фейк ConfigCache: только `.get(key, default)` (контракт hot_config)."""

    def __init__(self, values=None):
        self.values = dict(values or {})

    def get(self, key, default=None):
        return self.values.get(key, default)


class _GateChatParams:
    """Фейк кэша chat_params: реальная форма root `{"overrides": {...}}`.

    `get_chat_param`/`_override_layer` читают только `get_chat_params`;
    PG-загрузка покрыта тестами services/chat_params, здесь нужен реальный
    резолв-порядок над заданными слоями."""

    def __init__(self, overrides=None):
        self.overrides = dict(overrides or {})

    async def get_chat_params(self, chat_id):
        return {"v": 1, "overrides": dict(self.overrides)}


class TestRerankGatePrecedence:
    """Гейт реранка читается тем же per-chat путём, что остальные параметры
    direct-сервиса (`_cp_g` → `chat_params.get_chat_param`): override чата →
    глобальный hot → env/фабричный дефолт. Считаем ФАКТИЧЕСКИЕ вызовы
    реранка на реальном `_build_user_content`; `_cp_g` не подменяется."""

    @pytest.fixture
    def gate(self, monkeypatch):
        from services import chat_params as _cpar
        from services import hot_config as _hotc

        def setup(*, hot=None, chat=None):
            _hotc.set_config_cache(
                _GateHot({} if hot is None
                         else {"flags.chat_rag_rerank_enabled": hot}))
            _cpar.set_chat_params_cache(_GateChatParams(
                {} if chat is None
                else {"flags.chat_rag_rerank_enabled": chat}))

        yield setup
        _hotc.set_config_cache(None)
        _cpar.set_chat_params_cache(None)

    async def _calls(self):
        memory = FakeMemory(
            window=[_window_row()],
            rag_facts=[("chat_history", "про дроны вчера", None)])
        service = _make_service(memory=memory)
        blocks = await service._build_user_content(
            CHAT_ID, _message(text="дроны"), "вася")
        return memory.rerank_calls, blocks

    @pytest.mark.asyncio
    async def test_chat_opt_out_beats_factory_and_global(self, gate, fake_time):
        """Фабрика ON + глобально ON + чат OFF → 0 вызовов (opt-out honored)."""
        assert settings.CHAT_RAG_RERANK_ENABLED is True
        gate(hot=True, chat=False)
        calls, blocks = await self._calls()
        assert calls == []
        # выключенный реранк = ровно порядок поиска, блок на месте
        rag = next(b for b in blocks if b.startswith("<RAG_Memory>"))
        assert "про дроны вчера" in rag

    @pytest.mark.asyncio
    async def test_chat_opt_in_beats_global_off(self, gate, fake_time):
        """Чат ON + глобально OFF → 1 вызов."""
        gate(hot=False, chat=True)
        calls, _blocks = await self._calls()
        assert len(calls) == 1
        assert calls[0][0] == "дроны"

    @pytest.mark.asyncio
    async def test_no_overrides_factory_default_on(self, gate, fake_time):
        """Ни override чата, ни глобального значения → фабричный ON → 1."""
        gate()
        calls, _blocks = await self._calls()
        assert len(calls) == 1

    @pytest.mark.asyncio
    async def test_env_zero_without_overrides_no_calls(self, gate, fake_time,
                                                      monkeypatch):
        """env `0` без override чата/глобального → 0 вызовов."""
        import importlib

        import config.settings as _cs

        monkeypatch.setenv("CHAT_RAG_RERANK_ENABLED", "0")
        importlib.reload(_cs)
        assert _cs.settings.CHAT_RAG_RERANK_ENABLED is False
        monkeypatch.setattr("services.direct_chat_service.settings",
                            _cs.settings)
        gate()
        calls, _blocks = await self._calls()
        assert calls == []


class TestPersonaCard:
    """Epic 60 Фаза D (66.9, T-487): карточка человека — агрегация графа
    (прямые факты + связи + защищённые), формат VERBATIM, права доступа."""

    @pytest.fixture
    def db(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        d = DatabaseService(":memory:")
        loop.run_until_complete(d.initialize())
        yield d
        loop.run_until_complete(d.close())
        loop.close()

    def _service(self, db):
        return _make_service(db=db, aliases=AliasResolver('{"10": "вася"}'))

    @pytest.mark.asyncio
    async def test_card_format_verbatim(self, db):
        """66.9: «карточка: {имя}\nзнаю о тебе: {N} фактов, {M} связей\n1. …»."""
        await db.insert_graph_fact(CHAT_ID, "вася любит дроны", "bot_direct_reply",
                                   None, target_user="вася", weight=0.7)
        service = self._service(db)
        card = await service.build_persona_card(CHAT_ID, "Вася")   # алиас → канон
        assert card is not None
        assert card.startswith("карточка: вася")
        assert "знаю о тебе: 1 фактов, 0 связей" in card
        assert "1. вася любит дроны" in card

    @pytest.mark.asyncio
    async def test_card_counts_links_and_protected(self, db):
        a = await db.upsert_node(CHAT_ID, "вася", "user")
        b = await db.upsert_node(CHAT_ID, "ракеты", "topic")
        await db.upsert_edge(a, b, "фанатеет от")
        await db.insert_graph_fact(CHAT_ID, "вася любит дроны", "bot_direct_reply",
                                   None, target_user="вася")
        import time as _time
        await db.db.execute(
            "INSERT INTO protected_facts (chat_id, user_name, fact, created_at) "
            "VALUES (?, 'вася', 'вася живёт в екатеринбурге', ?)",
            (CHAT_ID, _time.time()))
        await db.db.commit()
        service = self._service(db)
        card = await service.build_persona_card(CHAT_ID, "вася")
        assert "знаю о тебе: 2 фактов, 1 связей" in card
        assert "вася живёт в екатеринбурге" in card          # защищённый первым
        assert "вася (фанатеет от) ракеты" in card

    @pytest.mark.asyncio
    async def test_card_empty_returns_none(self, db):
        service = self._service(db)
        assert await service.build_persona_card(CHAT_ID, "петя") is None

    @pytest.mark.asyncio
    async def test_card_db_error_fail_open_empty_phrase(
            self, db, monkeypatch, caplog):
        """T-503: ошибка БД при чтении карточки → build_persona_card = None
        (WARNING, fail-open) → маппинг хендлера 66.9 даёт VERBATIM-фразу
        CHAT_PERSONA_EMPTY_PHRASE с именем."""
        async def broken(chat_id, canon, limit, now):
            raise RuntimeError("бд упала")

        monkeypatch.setattr(db, "get_persona_card", broken)
        service = self._service(db)
        with caplog.at_level(logging.WARNING):
            card = await service.build_persona_card(CHAT_ID, "вася")
        assert card is None
        assert any("persona card read failed" in r.message
                   for r in caplog.records)
        from services.smartmodule_phrases import CHAT_PERSONA_EMPTY_PHRASE
        # хендлер 66.9: card is None → VERBATIM-фраза пустой карточки с именем
        assert (card if card is not None else
                CHAT_PERSONA_EMPTY_PHRASE.replace("{имя}", "вася")) == (
            "в памяти про вася пока пусто, "
            "пусть хоть раз нормально пообщается")

    @pytest.mark.asyncio
    async def test_persona_access_own_foreign_admin(self, db):
        service = self._service(db)
        own = MagicMock()
        own.id = 10
        other = MagicMock()
        other.id = 999
        admin = MagicMock()
        admin.id = settings.ADMIN_USER_ID
        assert service.persona_access(own, "вася") is True       # своя
        assert service.persona_access(other, "вася") is False    # чужая не админом
        assert service.persona_access(admin, "кто угодно") is True   # админ видит всех
        assert service.persona_access(None, "вася") is False

    @pytest.mark.asyncio
    async def test_persona_names_list(self, db):
        await db.insert_graph_fact(CHAT_ID, "вася любит дроны", "bot_direct_reply",
                                   None, target_user="вася")
        service = self._service(db)
        names = await service.list_persona_names(CHAT_ID)
        assert names == [("вася", 1)]


class TestContextBudgets:
    """Epic 60 Фаза D (66.12, T-490): бюджеты контекста direct_chat — доли от
    CHAT_CONTEXT_BUDGET_TOKENS; Target_User неприкосновенен; порядок урезания
    Style_Anchors → Global_Context → Thread → RAG_Memory → Map."""

    def _svc(self):
        return _make_service()

    def test_small_blocks_untouched(self):
        svc = self._svc()
        blocks = [
            ("map", "<UserResolutionMap>\nвася — 10\n</UserResolutionMap>"),
            ("target", "<Target_User>вася</Target_User>"),
            ("global", "<Global_Context>\nкороткий текст\n</Global_Context>"),
        ]
        result = svc._apply_context_budget(blocks)
        assert result == [text for _, text in blocks]

    def test_huge_rag_truncated_to_ratio(self):
        svc = self._svc()
        big = "слово " * 20000                     # сильно больше 15% × 4000
        blocks = [("rag", f"<RAG_Memory>\n{big}\n</RAG_Memory>")]
        result = svc._apply_context_budget(blocks)
        text = result[0]
        from services.token_counter import count_tokens
        limit = int(settings.CHAT_CONTEXT_BUDGET_TOKENS * settings.CHAT_BUDGET_RAG_RATIO)
        assert count_tokens(text) <= limit + 10    # + closing tag
        assert text.startswith("<RAG_Memory>")     # открывающий тег сохранён
        assert text.rstrip().endswith("</RAG_Memory>")

    def test_target_user_never_truncated(self):
        svc = self._svc()
        huge_name = "оченьдлинноебессмысленноемя" * 200
        target = f"<Target_User>{huge_name}</Target_User>"
        blocks = [("target", target), ("global", "<Global_Context>\nх\n</Global_Context>")]
        result = svc._apply_context_budget(blocks)
        assert result[0] == target                 # Target_User цел всегда

    def test_mood_fully_cut_when_target_exceeds_share(self, caplog):
        """T-505: mood_limit <= 0 (Target_User съел всю долю target) → mood
        срезан ПОЛНОСТЬЮ (блока нет в выдаче), Target_User цел."""
        svc = self._svc()
        huge_name = "оченьдлинноебессмысленноемя" * 200
        blocks = [
            ("target", f"<Target_User>{huge_name}</Target_User>"),
            ("mood", "<mood>собеседник звучит зло, подстрой тон</mood>"),
            ("global", "<Global_Context>\nх\n</Global_Context>"),
        ]
        with caplog.at_level(logging.WARNING):
            result = svc._apply_context_budget(blocks)
        assert result[0] == blocks[0][1]           # Target_User цел
        assert all(not b.startswith("<mood>") for b in result)
        assert any("block=mood" in r.message for r in caplog.records)

    def test_reduction_order_anchors_first(self):
        svc = self._svc()
        budget = settings.CHAT_CONTEXT_BUDGET_TOKENS
        filler = "текстовыйнаполнитель " * (budget * 2)
        blocks = [
            ("target", "<Target_User>вася</Target_User>"),
            ("global", f"<Global_Context>\n{filler}\n</Global_Context>"),
            ("thread", f"<Conversation_Thread>\n{filler}\n</Conversation_Thread>"),
            ("anchors", f"<style_anchors>\n{filler}\n</style_anchors>"),
        ]
        result = svc._apply_context_budget(blocks)
        texts = {kind: text for (kind, _), text in zip(blocks, result)}
        from services.token_counter import count_tokens
        total = sum(count_tokens(t) for t in texts.values() if t)
        assert total <= budget
        anchors_left = count_tokens(texts["anchors"]) if texts["anchors"] else 0
        global_left = count_tokens(texts["global"])
        assert anchors_left <= global_left         # самое дешёвое урезано первым

    def test_budgets_disabled_old_behavior(self, monkeypatch):
        svc = self._svc()
        big = "слово " * 20000
        blocks = [("rag", f"<RAG_Memory>\n{big}\n</RAG_Memory>")]
        mod = dataclasses.replace(settings, CHAT_CONTEXT_BUDGETS_ENABLED=False)
        monkeypatch.setattr("services.direct_chat_service.settings", mod)
        result = svc._apply_context_budget(blocks)
        assert result[0] == blocks[0][1]           # без обрезки бюджетами


class TestRound8ContextBudgets:
    """Раунд 8 (B2/D2/T-791/T-799, spec §3.B2): effective-база бюджета
    (неприкосновенные target/protected/lore/current/sandwich вне лимитов и
    вне порядка урезания), новая доля branch, порядок урезания anchors →
    rag → thread → global(keep-head) → map; mood делит долю target."""

    def _svc(self):
        return _make_service()

    def test_uncuttable_kinds_never_truncated(self):
        svc = self._svc()
        target = "<Target_User>" + "оченьдлинноебессмысленноемя" * 400 + "</Target_User>"
        current = "<Current_Question>\n" + "вопрос " * 20000 + "\n</Current_Question>"
        protected = "<protected_facts>\nважные факты:\n- " + "факт " * 20000 + "\n</protected_facts>"
        lore = "<chat_lore>\n" + "лор " * 20000 + "\n</chat_lore>"
        sandwich = "отвечай коротко " * 20000
        blocks = [
            ("target", target), ("current", current),
            ("protected", protected), ("lore", lore),
            ("sandwich", sandwich),
        ]
        result = svc._apply_context_budget(blocks)
        texts = {kind: text for (kind, _), text in zip(blocks, result)}
        # неприкосновенные kinds вне лимитов и вне порядка урезания — целы
        assert texts["target"] == target
        assert texts["current"] == current
        assert texts["protected"] == protected
        assert texts["lore"] == lore
        assert texts["sandwich"] == sandwich

    def test_effective_base_reduces_cuttable_shares(self):
        """B2: лимиты долей считаются от effective = max(1, budget − fixed):
        большой неприкосновенный блок ужимает доли режущихся."""
        svc = self._svc()
        from services.token_counter import count_tokens

        def _big(tokens: int) -> str:
            unit = "текстовыйнаполнитель "
            text = ""
            while count_tokens(text) < tokens:
                text += unit
            return text

        big_map = f"<UserResolutionMap>\n{_big(4000)}\n</UserResolutionMap>"
        small_target = "<Target_User>вася</Target_User>"
        # (1) без fixed → доля от полного бюджета
        result = svc._apply_context_budget([("map", big_map)])
        full = count_tokens(result[0])
        # (2) с большим (но влезающим) fixed → effective заметно меньше
        fixed = f"<Target_User>{_big(1200)}</Target_User>"
        result2 = svc._apply_context_budget([("map", big_map),
                                             ("target", fixed)])
        texts2 = {kind: text for (kind, _), text in
                  zip([("map", big_map), ("target", fixed)], result2)}
        assert texts2["target"] == fixed               # неприкосновенный цел
        assert count_tokens(texts2["map"]) < full      # доля от effective

    def test_reduction_order_anchors_rag_thread_global_map(self):
        svc = self._svc()
        budget = settings.CHAT_CONTEXT_BUDGET_TOKENS
        filler = "текстовыйнаполнитель " * (budget * 3)
        blocks = [
            ("target", "<Target_User>вася</Target_User>"),
            ("map", f"<UserResolutionMap>\n{filler}\n</UserResolutionMap>"),
            ("rag", f"<RAG_Memory>\n{filler}\n</RAG_Memory>"),
            ("global", f"<Global_Context>\n{filler}\n</Global_Context>"),
            ("thread", f"<Conversation_Thread>\n{filler}\n</Conversation_Thread>"),
            ("anchors", f"<style_anchors>\n{filler}\n</style_anchors>"),
        ]
        result = svc._apply_context_budget(blocks)
        texts = {kind: text for (kind, _), text in zip(blocks, result)}
        from services.token_counter import count_tokens
        # первым дешёвое: anchors урезаны сильнее всех режущихся
        anchors_t = count_tokens(texts["anchors"]) if texts["anchors"] else 0
        map_t = count_tokens(texts["map"])
        assert anchors_t <= map_t
        assert texts["map"].startswith("<UserResolutionMap>")
        assert texts["global"].startswith("<Global_Context>")

    def test_global_keep_head_vs_thread_keep_end(self):
        """D2: урезание kind=global держит голову (конец body режется),
        thread/map — keep-end (как сегодня)."""
        svc = self._svc()
        head = "AAAA-начало-конспекта " * 300
        tail = "BBBB-свежий-хвост " * 300
        global_block = f"<Global_Context>\n{head}{tail}\n</Global_Context>"
        from services.token_counter import count_tokens
        limit = count_tokens(f"<Global_Context>\n{head}\n</Global_Context>") + 5
        cut = svc._truncate_block(global_block, limit, kind="global")
        assert "AAAA-начало-конспекта" in cut       # голова держится
        assert "BBBB-свежий-хвост" not in cut       # конец режется первым
        thread_block = f"<Conversation_Thread>\n{head}{tail}\n</Conversation_Thread>"
        cut_t = svc._truncate_block(thread_block, limit, kind="thread")
        assert "AAAA-начало-конспекта" not in cut_t  # keep-end: старое режется
        assert "BBBB-свежий-хвост" in cut_t

    def test_branch_share_applied(self, monkeypatch):
        """B2: доля branch = limits.chat_budget_branch_ratio от effective."""
        svc = self._svc()
        big = "<Conversation_Branch>\n" + "ход " * 20000 + "\n</Conversation_Branch>"
        result = svc._apply_context_budget([("branch", big)])
        from services.token_counter import count_tokens
        share = settings.CHAT_CONTEXT_BUDGET_TOKENS * \
            settings.CHAT_BUDGET_BRANCH_RATIO
        assert count_tokens(result[0]) <= share + 10

    def test_sandwich_not_added_by_budget(self):
        """B2/FR-23: sandwich добавляется в сборке (не бюджетом) — бюджет
        просто не режет kind вне лимитов; пустой список не ломается."""
        svc = self._svc()
        assert svc._apply_context_budget([]) == []


class TestRound8Importance:
    """Раунд 8 (E1/T-803): importance-удержание verbatim-строк — маркеры
    без LLM (имя из карты / «бот» / кавычки / число / «?» / ≥3 слов);
    флаг chat_importance_keep_enabled off → старое поведение."""

    def test_line_markers_matrix(self):
        from services.direct_chat_service import _line_markers
        names = frozenset(("вася", "саша"))
        assert _line_markers("петя: вася принёс торт", names) == {"name", "long"}
        assert _line_markers("петя: бот вчера отвечал", names) == {"bot", "long"}
        assert _line_markers("петя: он сказал \"да\"", names) == {"quote", "long"}
        assert _line_markers("петя: цифра 42", names) == {"number"}
        assert _line_markers("петя: 42", names) == {"number"}
        assert "qmark" in _line_markers("петя: а ты кто?", names)
        assert "long" in _line_markers("петя: а ты кто?", names)
        assert _line_markers("петя: лол", names) == frozenset()      # шум
        assert _line_markers("петя: лол кек", names) == frozenset()

    def test_trim_keeps_important_drops_noise_from_old(self):
        from services.direct_chat_service import trim_verbatim_lines
        lines = [
            "петя: лол",                        # шум (старая)
            "петя: 42",                         # слабый (ровно один маркер: число)
            "петя: вася принёс торт",           # сильный (имя в тексте)
            "петя: кек",                        # шум (новая)
        ]
        # chars-мера для детерминизма
        kept = trim_verbatim_lines(lines, 22, names=frozenset(("вася",)),
                                   measure=len)
        assert kept == ["петя: вася принёс торт"]  # шум+слабый выпали, strong жив
        kept2 = trim_verbatim_lines(lines, 35, names=frozenset(("вася",)),
                                    measure=len)
        assert kept2 == ["петя: 42", "петя: вася принёс торт"]  # шум выпал первым
        # порядок ASC не меняется
        kept3 = trim_verbatim_lines(lines, 60, names=frozenset(("вася",)),
                                    measure=len)
        assert kept3 == lines

    def test_trim_weak_markers_drop_after_noise(self):
        from services.direct_chat_service import trim_verbatim_lines
        lines = [
            "петя: лол",                    # шум
            "петя: хватит уже спорить",     # слабый (≥3 слов, ровно один)
            "петя: вася принёс торт",       # сильный
        ]
        kept = trim_verbatim_lines(lines, 22, names=frozenset(("вася",)),
                                   measure=len)
        # шум ушёл первым, потом слабый; сильный остался
        assert kept == ["петя: вася принёс торт"]

    def test_trim_flag_off_old_behavior(self):
        from services.direct_chat_service import trim_verbatim_lines
        lines = [
            "петя: лол",
            "петя: завтра в 12",
            "петя: вася принёс торт",
            "петя: кек",
        ]
        kept = trim_verbatim_lines(lines, 45, names=frozenset(("вася",)),
                                   keep_important=False, measure=len)
        # старое поведение: жертвы со стороны начала, маркеры НЕ влияют
        assert kept == ["петя: вася принёс торт", "петя: кек"]
        assert "петя: лол" not in kept
        # с включённым удержанием при том же давлении шум ушёл бы первым
        kept_on = trim_verbatim_lines(lines, 45, names=frozenset(("вася",)),
                                      keep_important=True, measure=len)
        assert kept_on == ["петя: завтра в 12", "петя: вася принёс торт"]

    @pytest.mark.asyncio
    async def test_global_keeps_important_lines_under_pressure(self, fake_time,
                                                               caplog,
                                                               monkeypatch):
        """E1.4(а): при урезании global verbatim-хвоста шумные строки
        выпадают первыми, важные (числа/длина/имя) держатся."""
        monkeypatch.setattr(
            "services.direct_chat_service.settings",
            _cfg(CHAT_GLOBAL_CONTEXT_MAX_TOKENS=300))
        important = ("завтра в 12 идём смотреть дроны очень круто потому что "
                     "вася сказал это точно")            # name+number+long
        window = []
        for i in range(40):
            text = important if i % 2 == 0 else "лол"
            row = _window_row(user_id=10, author_name="старое имя",
                              text=text, ts=100 + i)
            window.append(row)
        window[-1] = _window_row(user_id=10, author_name="старое имя",
                                 text="угу", ts=100 + len(window))
        memory = FakeMemory(window=window)
        service = _make_service(memory=memory)
        with caplog.at_level(logging.WARNING):
            blocks = await service._build_user_content(
                CHAT_ID, _message(), "вася")
        global_block = next(b for b in blocks
                            if b.startswith("<Global_Context>"))
        body = global_block[len("<Global_Context>\n"):-len("\n</Global_Context>")]
        assert important in body                    # важное держится
        assert body.count("лол") == 0               # весь шум выпал
        # 10.20 (БЛОК 0): канонические заголовки удлиняют строки → эффективный
        # бюджет меньше; свежий хвост держится keep-end-семантикой (ранее
        # падал при более коротких строках). Ассерт «свежий шум — жертва» снят
        # осознанно как бюджет-зависимый, не метаданные.
        assert any("global context truncated" in r.message
                   for r in caplog.records)

    @pytest.mark.asyncio
    async def test_importance_flag_off_old_behavior(self, fake_time,
                                                    monkeypatch):
        """E1.3: флаг chat_importance_keep_enabled off → trim без маркер-
        фильтра (срез со стороны начала, ровно старое поведение)."""
        from services.direct_chat_service import trim_verbatim_lines
        monkeypatch.setattr(
            "services.direct_chat_service.settings",
            _cfg(CHAT_IMPORTANCE_KEEP_ENABLED=False))
        lines = [
            "петя: лол",
            "петя: завтра в 12",
            "петя: вася принёс торт",
            "петя: кек",
        ]
        # флаг off: и в _build_global_context, и в чистой функции
        kept = trim_verbatim_lines(
            lines, 45, names=frozenset(("вася",)),
            keep_important=False, measure=len)
        # жертвы со стороны начала, маркеры НЕ влияют
        assert kept == ["петя: вася принёс торт", "петя: кек"]
        assert trim_verbatim_lines(lines, 45, names=frozenset(("вася",)),
                                   keep_important=False, measure=len) == \
            ["петя: вася принёс торт", "петя: кек"]


class TestRound8FactAttribution:
    """Раунд 8 (C6/T-797): memorize-хук «кто спрашивал» + пост-фаза — факт
    про третье лицо НЕ приписывается спрашивающему (target_user → subject)."""

    async def _db(self):
        d = DatabaseService(":memory:")
        await d.initialize()
        return d

    async def _participants(self, d):
        for uid, author in ((10, "вася"), (20, "саша"), (30, "петя")):
            await d.save_smart_message(
                user_id=uid, chat_id=CHAT_ID, text="реплика",
                reply_to_id=None, timestamp=100, media_type="text",
                author_name=author, message_id=uid)

    @pytest.mark.asyncio
    async def test_fact_about_third_person_not_attributed_to_asker(self,
                                                                    fake_time):
        """Петя спросил про Васю → факт с subject=вася записывается на васю
        (target_user=вася), карточка/квота спрашивающего не засоряется."""
        d = await self._db()
        await self._participants(d)
        # батч «после min_id=0», записанный на Петю (asker)
        await d.insert_graph_fact(
            CHAT_ID, "вася любит дроны", "bot_direct_reply", None,
            target_user="петя")
        await d.insert_graph_fact(
            CHAT_ID, "саша купил машину", "bot_direct_reply", None,
            target_user="петя")
        await d.insert_graph_fact(
            CHAT_ID, "проект переезжает в офис", "bot_direct_reply", None,
            target_user="петя")                    # тема — остаётся Пете
        await d.insert_graph_fact(
            CHAT_ID, "петя любит пиво", "bot_direct_reply", None,
            target_user="петя")                    # self-факт — остаётся Пете
        service = _make_service(db=d)
        await service._reassign_fact_owners(CHAT_ID, "петя", min_id=0)
        cursor = await d.db.execute(
            "SELECT fact, target_user FROM graph_facts "
            "WHERE chat_id = ? ORDER BY id", (CHAT_ID,))
        rows = {row["fact"]: row["target_user"] for row in await cursor.fetchall()}
        assert rows["вася любит дроны"] == "вася"      # третье лицо → ему
        assert rows["саша купил машину"] == "саша"
        assert rows["проект переезжает в офис"] == "петя"   # тема остаётся
        assert rows["петя любит пиво"] == "петя"            # self остаётся
        await d.close()

    @pytest.mark.asyncio
    async def test_memorize_direct_reply_wrapper_keeps_path(self, fake_time,
                                                            monkeypatch):
        """C6: handle-путь — memorize_facts зовётся с target_user=канон
        спрашивающего; пост-фаза fail-open (FakeDB без graph) не роняет.
        F1/T-1482: флаг ON — запрос отдельно + self-суть."""
        _force_self_awareness(monkeypatch, True)
        tasks = []

        def sync_fire_and_forget(coro, tag):
            tasks.append(coro)

        monkeypatch.setattr("services.direct_chat_service.fire_and_forget",
                            sync_fire_and_forget)
        memory = FakeMemory(window=[_window_row()])
        llm = FakeLLM(text="короткий ответ бота")
        aliases = AliasResolver('{"10": "вася"}')
        service = _make_service(memory=memory, llm=llm, aliases=aliases)
        bot = _bot()
        msg = _message(text="расскажи про себя", message_id=77)
        await service.handle(bot, msg, msg.from_user)
        assert tasks
        await tasks[0]                               # wrapper отработал без падения
        assert memory.memorized[0]["source"] == "bot_direct_reply"
        assert memory.memorized[0]["target_user"] == "вася"
        # F1/T-1482 (флаг ON): запрос отдельно; суть ответа — self-факт.
        assert memory.memorized[0]["raw"] == "расскажи про себя"
        assert memory.self_memorized == [(CHAT_ID, "короткий ответ бота")]
        assert bot.send_message.await_args.args[1] == "короткий ответ бота"

    @pytest.mark.asyncio
    async def test_flag_off_keeps_query_answer_pair(self, fake_time,
                                                    monkeypatch):
        """F1/T-1482: флаг OFF → байт-в-байт прежняя пара query\\nanswer;
        self-факт не пишется, LLM-экстрактор не вызывается."""
        _force_self_awareness(monkeypatch, False)
        memory = FakeMemory()
        llm = FakeLLM(text="ответ бота")
        service = _make_service(memory=memory, llm=llm)
        await service._memorize_direct_reply(
            CHAT_ID, "вопрос", "ответ бота", "вася")
        assert memory.memorized[0]["source"] == "bot_direct_reply"
        assert memory.memorized[0]["raw"] == "вопрос\nответ бота"
        assert memory.self_memorized == []
        assert llm.call_count == 0               # экстрактор не дёргался


class TestCanonP20MemoryGuards:
    """67.1 (T-491, правило п.20, D243/D249): в память идут ТОЛЬКО факты из
    УСПЕШНО отправленных ответов (гейт sent_id). Заглушки/мусор — НИКОГДА:
    пустой ответ/LLMError/исключение/fail отправки — memorize не планируется.
    Стражи-тесты БЕЗ изменения поведения."""

    def _collect_fire_forget(self, monkeypatch):
        tasks = []
        monkeypatch.setattr("services.direct_chat_service.fire_and_forget",
                            sync_fire_forget_helper(tasks))
        return tasks

    @pytest.mark.asyncio
    async def test_llm_error_never_memorizes(self, fake_time, monkeypatch):
        tasks = self._collect_fire_forget(monkeypatch)
        memory = FakeMemory()
        service = _make_service(memory=memory,
                                llm=FakeLLM(error=LLMError("апи упал")))
        await service.handle(_bot(), _message(text="привет"), _user())
        assert tasks == []                         # memorize НЕ запланирован
        assert not memory.memorized

    @pytest.mark.asyncio
    async def test_send_failure_never_memorizes(self, fake_time, monkeypatch):
        """sent_id None (отправка не удалась) → факты НЕ пишутся."""
        tasks = self._collect_fire_forget(monkeypatch)
        memory = FakeMemory()
        service = _make_service(memory=memory)
        bot = _bot()
        bot.send_message = AsyncMock(return_value=None)
        await service.handle(bot, _message(text="привет"), _user())
        assert tasks == []
        assert not memory.memorized

    @pytest.mark.asyncio
    async def test_cooldown_phrase_never_memorizes(self, fake_time, monkeypatch):
        """Кулдаун-фраза (R50-7) — заглушка: в память не попадает."""
        tasks = self._collect_fire_forget(monkeypatch)
        memory = FakeMemory()
        llm = FakeLLM()
        throttle = DirectChatThrottle(1, 300.0)
        service = _make_service(memory=memory, llm=llm, throttle=throttle)
        throttle.allow(CHAT_ID, 10)                # заранее сжечь заряд
        await service.handle(_bot(), _message(text="ну что"), _user())
        assert tasks == []
        assert not memory.memorized
        assert llm.call_count == 0                 # LLM даже не вызывался

    @pytest.mark.asyncio
    async def test_unexpected_error_never_memorizes(self, fake_time, monkeypatch):
        tasks = self._collect_fire_forget(monkeypatch)
        memory = FakeMemory()

        class BoomMemory(FakeMemory):
            async def get_window_messages(self, chat_id):
                raise RuntimeError("БД упала")

        service = _make_service(memory=BoomMemory())
        await service.handle(_bot(), _message(text="привет"), _user())
        assert tasks == []
        assert not memory.memorized


class TestHandleDedup:
    """EVOL-031 (30.10.2026): replay-ветка direct_dedup (Epic 60, 67.4)
    УДАЛЕНА по продуктовому решению владельца — повторный идентичный текст
    обрабатывается заново (новая генерация, никакие флаги не возвращают
    старый ответ). Дедуп Telegram-update по (chat, tg, revision) — отдельный
    механизм идентичности, покрыт своими тестами. Retirement-контракты:
    tests/test_evol031_smart_cache_retirement.py."""

    @pytest_asyncio.fixture
    async def cache(self, tmp_path):
        c = SmartCache(str(tmp_path / "dedup.db"))
        yield c
        await c.close()                     # L4: не оставлять aiosqlite-хвост

    @pytest.mark.asyncio
    async def test_context_policy_on_disables_text_replay(self, fake_time, cache,
                                                          monkeypatch):
        """MCA-07 (T-3851, SC-15): ON → прежний text-replay по одному
        нормализованному query/chat/user ОТКЛЮЧЁН (повтор вызывает LLM снова;
        update-дедуп — отдельный механизм идентичности)."""
        monkeypatch.setattr(
            "services.mca_gates.context_answer_cache_enabled", lambda: True)
        llm = FakeLLM()
        service = _make_service(llm=llm, cache=cache)
        bot = _bot()
        await service.handle(bot, _message(text="почему?", message_id=1), _user())
        await service.handle(bot, _message(text="почему?", message_id=2), _user())
        assert llm.call_count == 2                 # текстового реплея нет

    @pytest.mark.asyncio
    async def test_repeat_identical_text_runs_llm_again(self, fake_time, cache):
        """EVOL-031: повтор идентичного текста (нормализация совпала бы в
        старом EMC) → НОВАЯ генерация и новый ответ; реплея нет."""
        llm = FakeLLM(text="короткий ответ бота")
        service = _make_service(llm=llm, cache=cache)
        bot = _bot()
        await service.handle(bot, _message(text="бот, привет", message_id=1), _user())
        n_first = llm.call_count
        assert n_first >= 1
        await service.handle(bot, _message(text="БОТ, ПРИВЕТ", message_id=2), _user())
        assert llm.call_count == n_first + 1        # живая генерация, не шорткат
        assert bot.send_message.await_count == 2
        second = bot.send_message.await_args_list[1]
        assert second.args[1] == "короткий ответ бота"
        assert second.kwargs["reply_to_message_id"] == 2   # reply на НОВОЕ сообщение

    @pytest.mark.asyncio
    async def test_different_user_independent(self, fake_time, cache):
        llm = FakeLLM()
        service = _make_service(llm=llm, cache=cache)
        bot = _bot()
        await service.handle(bot, _message(text="одинаковый текст"), _user(user_id=10))
        await service.handle(bot, _message(text="одинаковый текст"), _user(user_id=20))
        assert llm.call_count == 2                 # ключ включает user_id

    @pytest.mark.asyncio
    async def test_different_text_not_deduped(self, fake_time, cache,
                                              monkeypatch):
        # MCA-22 (C7): тест legacy text-дедупа — freshness guard выключен
        # (identity update-дедуп MCA-22 по (chat, tg, rev, user) склеил бы
        # два хенда с одним message_id — в Telegram невозможно, сценарий
        # симуляционный).
        monkeypatch.setattr(mca_gates, "response_freshness_guard_enabled",
                            lambda: False)
        llm = FakeLLM()
        service = _make_service(llm=llm, cache=cache)
        bot = _bot()
        await service.handle(bot, _message(text="первый вопрос"), _user())
        await service.handle(bot, _message(text="второй вопрос"), _user())
        assert llm.call_count == 2

    @pytest.mark.asyncio
    async def test_switch_off_restores_old_behavior(self, fake_time, cache, monkeypatch):
        """EVOL-031: legacy-рубильник CHAT_DEDUP_ENABLED больше не читается
        кодом — при ЛЮБОМ его значении повтор текста обрабатывается заново
        (ключ инертен, replay не возвращается)."""
        monkeypatch.setattr(
            "services.smart_cache.settings",
            dataclasses.replace(settings, CHAT_DEDUP_ENABLED=False))
        llm = FakeLLM()
        service = _make_service(llm=llm, cache=cache)
        bot = _bot()
        await service.handle(bot, _message(text="задвоенный текст",
                                           message_id=1201), _user())
        n_first = llm.call_count
        assert n_first >= 1
        await service.handle(bot, _message(text="задвоенный текст",
                                           message_id=1202), _user())
        assert llm.call_count == n_first + 1        # флаг ни на что не влияет

    @pytest.mark.asyncio
    async def test_update_dedup_hit_releases_concurrency_slot(
            self, tmp_path, monkeypatch):
        """Fix round-1 (M-1 wiring): ранний return на dedup-hit ОБЯЗАН
        отпустить per-chat слот пула smartmodule_concurrency. Регресс:
        повторная доставка того же update'а навсегда съедала слот —
        каждое следующее сообщение чата ждало lock-wait и получало
        «занят» (чат вставал; дефект маскировался TTL 300 с маркера)."""
        from services.smart_cache import SmartCache
        from services.smartmodule_concurrency import (
            get_smartmodule_concurrency_pool,
            reset_smartmodule_concurrency_pool,
        )
        monkeypatch.setattr(
            "services.direct_chat_service.settings",
            dataclasses.replace(settings, CHAT_LOCK_WAIT_SECONDS=2))
        cache = SmartCache(str(tmp_path / "upd_slot.db"))
        llm = FakeLLM()
        service = _make_service(llm=llm, cache=cache)
        bot = _bot()
        chat = -987777                      # уникальный чат — не задевает соседей
        try:
            await service.handle(bot, _message(text="первый вопрос",
                                               message_id=1301), _user())
            assert llm.call_count == 1
            # повторная доставка ТОГО ЖЕ update → dedup-hit, 0 LLM
            await service.handle(bot, _message(text="первый вопрос",
                                               message_id=1301), _user())
            assert llm.call_count == 1
            # НОВЫЙ update того же чата → обязан дойти до LLM БЕЗ lock-wait
            await service.handle(bot, _message(text="второй вопрос",
                                               message_id=1302), _user())
            assert llm.call_count == 2      # слот пула был отпущен
        finally:
            await cache.close()
            reset_smartmodule_concurrency_pool()

    @pytest.mark.asyncio
    async def test_no_cache_injected_feature_dormant(self, fake_time):
        """cache=None (старая сигнатура/тесты) → фича полностью прозрачна."""
        llm = FakeLLM()
        service = _make_service(llm=llm)           # без cache=
        bot = _bot()
        await service.handle(bot, _message(text="текст"), _user())
        await service.handle(bot, _message(text="текст"), _user())
        assert llm.call_count == 2

    @pytest.mark.asyncio
    async def test_empty_answer_repeat_retried_live(self, fake_time, cache):
        """EVOL-031: «в прошлый раз ответа не было» больше НЕ кешируется —
        повтор того же текста даёт НОВУЮ попытку генерации (🗿-ветка 65.1
        работает каждый раз, маркера молчания нет)."""
        llm = FakeLLM(text="   ")                  # пустой ответ
        service = _make_service(llm=llm, cache=cache)
        bot = _bot()
        await service.handle(bot, _message(text="бот, эй", message_id=1), _user())
        bot.send_message.assert_not_called()       # 🗿-ветка (65.1)
        n_first = llm.call_count
        assert n_first >= 1
        await service.handle(bot, _message(text="бот, эй", message_id=2), _user())
        assert llm.call_count == n_first + 1       # новая попытка, не маркер молчания
        bot.send_message.assert_not_called()       # 🗿 снова, без реплея молчания

    @pytest.mark.asyncio
    async def test_llm_error_repeat_gets_fresh_attempt(self, fake_time, cache):
        """EVOL-031: после LLMError повтор того же текста — НОВАЯ попытка
        генерации (своя фраза-ошибка на каждый ход); старый «маркер молчания»
        не существует."""
        llm = FakeLLM(error=LLMError("апи упал"))
        service = _make_service(llm=llm, cache=cache)
        bot = _bot()
        await service.handle(bot, _message(text="бот, эй", message_id=1), _user())
        assert bot.send_message.await_count == 1   # фраза CHAT_ERROR_PHRASES
        n_first = llm.call_count
        assert n_first >= 1
        await service.handle(bot, _message(text="бот, эй", message_id=2), _user())
        assert llm.call_count == n_first + 1       # свежая попытка
        assert bot.send_message.await_count == 2   # своя фраза-ошибка на ход

    @pytest.mark.asyncio
    async def test_throttle_stays_first_barrier(self, fake_time, cache):
        """D237 (EVOL-031): троттлинг — первый барьер ДО любой генерации.
        Заряд исчерпан ДО ходов → оба сообщения получают cooldown-фразу;
        ни генерации, ни (бывшего) реплея из кэша."""
        llm = FakeLLM()
        throttle = DirectChatThrottle(1, 300.0)
        service = _make_service(llm=llm, cache=cache, throttle=throttle)
        bot = _bot()
        # Заряд бакета (burst=1) исчерпан ещё ДО первого сообщения.
        assert throttle.allow(CHAT_ID, 10) == 0.0
        await service.handle(bot, _message(text="спам", message_id=1), _user())
        assert llm.call_count == 0                 # кулдаун: генерации нет
        before = bot.send_message.await_count
        await service.handle(bot, _message(text="спам", message_id=2), _user())
        assert llm.call_count == 0                 # и на повторе — никаких ответов
        assert bot.send_message.await_count > before   # cooldown-фраза R50-7


# ═══════════════════════════════════════════════════════════════════
# Эпик 04.09.2026 (3.3, FR-17): direct_chat с настроенным tool_router —
# цикл chat_with_tools вместо generate; tool_router=None — старое поведение.
# ═══════════════════════════════════════════════════════════════════


class _ToolsLLM:
    """FakeLLM + generate_chat: первый вызов отдаёт tool_calls, второй — текст."""

    def __init__(self, final_text="итоговый ответ"):
        self.final_text = final_text
        self.call_count = 0
        self.seen_tools = None

    async def generate_chat(self, messages, *, temperature=None, tools=None,
                            tool_choice="auto", chat_id=None, **kwargs):
        self.call_count += 1
        self.seen_tools = tools
        if self.call_count == 1:
            from services.llm_client import LLMChatResult, LLMToolCall
            return LLMChatResult(
                content=None,
                tool_calls=[LLMToolCall(id="call_1", name="execute_web_search",
                                        arguments='{"query": "новости"}')],
                finish_reason="tool_calls")
        from services.llm_client import LLMChatResult
        return LLMChatResult(content=self.final_text, tool_calls=None,
                             finish_reason="stop")

    async def generate(self, messages, temperature=None, chat_id=None,
                       **kwargs):
        raise AssertionError("generate не должен зваться при живом tools-цикле")


class _FakeToolRouter:
    def __init__(self):
        self.calls = []

    async def dispatch(self, name, arguments, ctx):
        self.calls.append((name, arguments, ctx.chat_id))
        return "данные поиска"


class TestDirectChatToolCalling:
    @pytest.mark.asyncio
    async def test_tool_router_enabled_runs_loop_and_replies(self, fake_time):
        """Настроенный tool_router → chat_with_tools: инструмент отработал,
        финальный текст ушёл юзеру обычным reply."""
        llm = _ToolsLLM(final_text="вот данные: новости такие")
        router = _FakeToolRouter()
        memory = FakeMemory(window=[])
        service = _make_service(memory=memory, llm=llm, tool_router=router)
        bot = _bot()
        msg = _message(text="бот, загугли новости", message_id=77)
        await service.handle(bot, msg, msg.from_user)
        assert router.calls == [("execute_web_search", {"query": "новости"},
                                 CHAT_ID)]
        assert llm.call_count == 2                    # tools-раунд + финал
        assert bot.send_message.await_args.kwargs["reply_to_message_id"] == 77
        assert bot.send_message.await_args.args[1] == "вот данные: новости такие"

    @pytest.mark.asyncio
    async def test_tool_router_none_plain_generate(self, fake_time):
        """tool_router=None → старый вызов generate (без tools): ровно одно
        обращение к модели, инструменты не объявляются."""
        llm = FakeLLM(text="обычный ответ")
        service = _make_service(llm=llm)              # tool_router=None
        bot = _bot()
        await service.handle(bot, _message(message_id=1), _user())
        assert llm.call_count == 1
        assert bot.send_message.await_args.args[1] == "обычный ответ"

    @pytest.mark.asyncio
    async def test_tool_round_failure_sends_error_phrase(self, fake_time):
        """Сбой LLM во время tools-раунда → существующая фраза CHAT_ERROR_PHRASES
        (классы ошибок те же; юзер не видит деталей инструментов)."""

        class _FailingToolsLLM(_ToolsLLM):
            async def generate_chat(self, messages, *, temperature=None,
                                    tools=None, tool_choice="auto",
                                    chat_id=None, **kwargs):
                from services.llm_client import LLMServerError
                raise LLMServerError("LLM server error 503 after 3 attempts: u")

        service = _make_service(llm=_FailingToolsLLM(),
                                tool_router=_FakeToolRouter())
        bot = _bot()
        await service.handle(bot, _message(message_id=1), _user())
        assert bot.send_message.await_args.args[1] in CHAT_ERROR_PHRASES


class TestDirectChatDigPreGateRemoved:
    """P1 semantic-routing (2026-11-10, owner corrective §6 «Ностальгия»).

    Лексический пре-гейт снят: упоминание прошлого/года/«помнишь» само по себе
    НЕ запускает исторический поиск, даже при включённом
    `flags.dig_pre_gate_enabled`. Инструмент `dig_into_lore` сохранён и
    доступен модели (положительный путь — решение L1/канон промпта)."""

    @staticmethod
    def _hot_cache(monkeypatch, values):
        from services import hot_config as hot

        class _FakeHotCache:
            def __init__(self, values):
                self._values = dict(values or {})

            def get(self, key, default=None):
                return self._values.get(key, default)

        monkeypatch.setattr(hot, "_cache", _FakeHotCache(values))

    def _capture_router(self, result="[вася 2024-05-12]: тогда и гуляли"):
        class _CaptureRouter:
            def __init__(self):
                self.calls = []
                self.result = result

            async def dispatch(self, name, arguments, ctx):
                self.calls.append((name, dict(arguments), ctx.chat_id))
                return self.result

        return _CaptureRouter()

    async def _run(self, monkeypatch, text, router, flags=None,
                   chat_id=CHAT_ID):
        captured = {}

        async def _fake_chat_with_tools(llm, payload, *, tools, router, ctx,
                                        temperature, chat_id=None, **kwargs):
            captured["payload"] = payload
            return "готовый ответ"

        self._hot_cache(monkeypatch, flags or {})
        monkeypatch.setattr("services.direct_chat_service.chat_with_tools",
                            _fake_chat_with_tools)
        service = _make_service(llm=FakeLLM(), tool_router=router)
        bot = _bot()
        user = _user()
        await service.handle(bot, _message(text=text, user=user), user)
        content = captured["payload"][1]["content"]
        return content, router

    @pytest.mark.asyncio
    async def test_markers_do_not_force_dig_even_with_flag_on(
            self, monkeypatch, fake_time):
        """Негатив: маркер прошлого + флаг ON → принудительного dig нет."""
        router = self._capture_router()
        content, router = await self._run(
            monkeypatch, "бот, помнишь как мы тогда гуляли в 2024?",
            router, flags={"flags.dig_pre_gate_enabled": True})
        assert router.calls == []
        assert "<dig_result>" not in content

    @pytest.mark.asyncio
    async def test_year_mention_does_not_force_dig(self, monkeypatch,
                                                  fake_time):
        router = self._capture_router()
        content, router = await self._run(
            monkeypatch, "бот, а было же лето в 2023...", router,
            flags={"flags.dig_pre_gate_enabled": True})
        assert router.calls == []
        assert "<dig_result>" not in content

    @pytest.mark.asyncio
    async def test_dig_tool_still_available_to_model(self, monkeypatch,
                                                    fake_time):
        """Позитив: `dig_into_lore` остаётся инструментом модели."""
        from services import tool_schemas as _ts
        from services import direct_capabilities as _caps
        assert _caps.CAPABILITY_TOOLS["historical_search"] == (
            "dig_into_lore", "compile_lore_story")
        names = {t["function"]["name"] for t in _ts.active_tools()}
        assert "dig_into_lore" in names
        router = self._capture_router()
        content, router = await self._run(
            monkeypatch, "бот, что было с Васей в 2022?", router)
        assert router.calls == []          # пре-гейта нет
        assert "<dig_result>" not in content


def sync_fire_forget_helper(tasks):
    def sync_fire_and_forget(coro, tag):
        tasks.append(coro)
    return sync_fire_and_forget


# ── Раунд 10.14 (F2 persona-storage-core, spec §3.2): склейка persona-блока ──

def _force_persona_flag(monkeypatch, value: bool) -> None:
    """Точечно задать flags.persona_enabled поверх изоляции self-awareness."""
    from services import hot_config as _hot
    real_get = _hot.get
    monkeypatch.setattr(
        _hot, "get",
        lambda key, default=None: value
        if key == "flags.persona_enabled" else real_get(key, default))


class TestPersonaPromptIntegration:
    @pytest.mark.asyncio
    async def test_block_appended_to_system_prompt(self, monkeypatch, fake_time):
        from config.settings import Settings
        from services import bot_persona
        # MCA-23: план OFF — тест про persona-слои, байт-паритет хвоста.
        monkeypatch.setattr(Settings, "DIRECT_RESPONSE_PLAN_ENABLED", False,
                            raising=False)
        _force_persona_flag(monkeypatch, True)

        async def _resolve(chat_id):
            return bot_persona.BotPersona(
                name="Костик", biography="дворовый кот", overrides="циник",
                is_aware_ai=False, is_global=True)

        async def _traits(limit=50, chat_id=None):
            return [{"text": "шутит про грибы"}]

        monkeypatch.setattr(bot_persona, "resolve_bot_persona", _resolve)
        monkeypatch.setattr(bot_persona, "get_traits", _traits)
        llm = FakeLLM(text="ок")
        service = _make_service(llm=llm)
        msg = _message(text="расскажи о себе", message_id=90)
        await service.handle(_bot(), msg, msg.from_user)
        block = ("<Persona>\n"
                 "Имя: Костик\n"
                 "Биография: дворовый кот\n"
                 "Характер: циник\n"
                 "Черты, которые ты приобрёл: • шутит про грибы\n"
                 "</Persona>\n"
                 + bot_persona._NO_AI_DISCLOSURE_BLOCK)
        assert llm.messages[0]["role"] == "system"
        # MCA-08 (D2, K1 default ON): после персона-блока — канон
        # <Character_Rules> (мнение vs факт / запрет выдуманных событий).
        assert llm.messages[0]["content"] == (
            CHAT_SYSTEM_PROMPT + "\n\n" + block + "\n\n"
            + bot_persona.build_character_rules_block())

    @pytest.mark.asyncio
    async def test_flag_off_keeps_prompt_byte_identical(self, monkeypatch,
                                                        fake_time):
        from config.settings import Settings
        from services import bot_persona
        # MCA-23: план OFF — тест про persona-флаг, байт-паритет промпта.
        monkeypatch.setattr(Settings, "DIRECT_RESPONSE_PLAN_ENABLED", False,
                            raising=False)
        _force_persona_flag(monkeypatch, False)

        async def _boom(chat_id):       # не должен вызываться при OFF
            raise AssertionError("resolve вызван при флаге OFF")

        monkeypatch.setattr(bot_persona, "resolve_bot_persona", _boom)
        llm = FakeLLM(text="ок")
        service = _make_service(llm=llm)
        msg = _message(text="привет", message_id=91)
        await service.handle(_bot(), msg, msg.from_user)
        assert llm.messages[0]["content"] == CHAT_SYSTEM_PROMPT


# ═══ CFG-01 (ADD-1, §01.1–§01.7): лимиты Direct Chat в рантайме ══════════════
# TEST-LIFECYCLE: REGRESSION owner=CFG-01/F1..F7

def _fake_hot_values(monkeypatch, values=None):
    """ConfigCache-двойник: глобальный слой настроек. Возвращает ЖИВОЙ dict —
    тест меняет значение «как POST /api/config» и проверяет рантайм без
    рестарта. Пропущенные ключи → factory-дефолт (контракт hot.get)."""
    from services import hot_config as hot
    store = dict(values or {})

    class _FakeConfigCache:
        def get(self, key, default=None):
            return store.get(key, default)

    monkeypatch.setattr(hot, "_cache", _FakeConfigCache())
    return store


def _fake_chat_overrides(monkeypatch, by_chat):
    """chat_params-двойник: per-chat override'ы (живой dict по ссылке)."""
    from services import chat_params

    class _FakeChatParamsCache:
        def __init__(self, overrides):
            self._by_chat = overrides

        async def get_chat_params(self, chat_id):
            return {"overrides": dict(self._by_chat.get(int(chat_id), {}))}

    monkeypatch.setattr(chat_params, "_chat_params_cache",
                        _FakeChatParamsCache(by_chat))
    return by_chat


class TestCfg01DirectChatLimits:
    """CFG-01: изменение лимитов в MiniApp меняет РЕАЛЬНОЕ поведение без
    рестарта; per-chat override независим; отказ — с фактическим остатком до
    дорогого вызова; обход через альтернативные маршруты исключён."""

    @pytest.mark.asyncio
    async def test_global_hot_reload_without_restart(self, fake_time, monkeypatch):
        """AC1/§01.2 (RED→GREEN): MiniApp burst 10 → 2 — после смены доступны
        ровно 2 обращения, третье ограничено; возврат значения без рестарта
        снова меняет поведение."""
        hot_values = _fake_hot_values(monkeypatch, {
            "limits.chat_burst_limit": 10,
            "limits.chat_cooldown_seconds": 300.0,
        })
        llm = FakeLLM()
        service = _make_service(llm=llm,
                                throttle=DirectChatThrottle(10, 300.0))
        bot = _bot()
        for i in range(4):
            await service.handle(bot, _message(message_id=i), _user())
        assert llm.call_count == 4                      # лимит 10 не мешает

        hot_values["limits.chat_burst_limit"] = 2       # MiniApp: 10 → 2
        await service.handle(bot, _message(message_id=10), _user())
        await service.handle(bot, _message(message_id=11), _user())
        assert llm.call_count == 6                      # ровно 2 обращения
        await service.handle(bot, _message(message_id=12), _user())
        assert llm.call_count == 6                      # 3-е — отказ (LLM не вызван)
        assert bot.send_message.await_args.args[1] in [
            p.replace("{remaining_time}", "5 мин") for p in CHAT_COOLDOWN_PHRASES]

        hot_values["limits.chat_burst_limit"] = 10      # обратно, без рестарта
        fake_time["now"] += 301.0                       # окно истекло
        await service.handle(bot, _message(message_id=13), _user())
        assert llm.call_count == 7

    @pytest.mark.asyncio
    async def test_per_chat_override_isolated_and_inherit_restored(
            self, fake_time, monkeypatch):
        """AC2/§01.3: другой burst/cooldown одному чату — второй чат работает
        по global; удаление override возвращает наследование."""
        _fake_hot_values(monkeypatch, {
            "limits.chat_burst_limit": 10,
            "limits.chat_cooldown_seconds": 300.0,
        })
        overrides = {CHAT_ID: {"limits.chat_burst_limit": 1,
                               "limits.chat_cooldown_seconds": 60.0}}
        _fake_chat_overrides(monkeypatch, overrides)
        other_chat = CHAT_ID - 1
        llm = FakeLLM()
        service = _make_service(llm=llm,
                                throttle=DirectChatThrottle(10, 300.0))
        bot = _bot()
        # чат с override: 1 обращение, второе — отказ с паузой 60 с
        await service.handle(bot, _message(message_id=1), _user())
        assert llm.call_count == 1
        fake_time["now"] += 45.0
        await service.handle(bot, _message(message_id=2), _user())
        assert llm.call_count == 1                      # override 1 — отказ
        assert bot.send_message.await_args.args[1] in [
            p.replace("{remaining_time}", "15 сек") for p in CHAT_COOLDOWN_PHRASES]
        # другой чат по global (10): 3 обращения подряд проходят
        for i in range(3):
            await service.handle(
                bot, _message(message_id=20 + i, chat_id=other_chat), _user())
        assert llm.call_count == 4                      # override чужого чата не влияет

        overrides.pop(CHAT_ID)                          # reset to inherited
        fake_time["now"] += 400.0                       # окно global-паузы (300 с)
        for i in range(3):
            await service.handle(bot, _message(message_id=30 + i), _user())
        assert llm.call_count == 7                      # снова global (10)

    @pytest.mark.asyncio
    async def test_refusal_reports_factual_remaining_and_source(
            self, fake_time, monkeypatch, caplog):
        """AC4/§01.6: отказ до дорогого вызова, остаток фактический и
        неотрицательный; источник лимита — в логе и в наблюдаемости."""
        from services import mca_events
        _fake_hot_values(monkeypatch, {
            "limits.chat_burst_limit": 2,
            "limits.chat_cooldown_seconds": 300.0,
        })
        _fake_chat_overrides(monkeypatch, {
            CHAT_ID: {"limits.chat_burst_limit": 2}})
        events = []
        monkeypatch.setattr(mca_events, "emit_mca_event",
                            lambda name, **kw: events.append((name, kw)))
        llm = FakeLLM()
        service = _make_service(llm=llm,
                                throttle=DirectChatThrottle(2, 300.0))
        bot = _bot()
        await service.handle(bot, _message(message_id=1), _user())
        fake_time["now"] += 10.0
        await service.handle(bot, _message(message_id=2), _user())
        assert llm.call_count == 2
        fake_time["now"] += 30.0                        # 40 с от первого заряда
        with caplog.at_level(logging.WARNING):
            await service.handle(bot, _message(message_id=3), _user())
        assert llm.call_count == 2                      # отказ ДО LLM/tool
        # остаток = 300 - 30 = 270 с (от последнего допущенного обращения)
        assert bot.send_message.await_args.args[1] in [
            p.replace("{remaining_time}", "4 мин 30 сек")
            for p in CHAT_COOLDOWN_PHRASES]
        assert any("remaining=270s" in r.message
                   and "source=chat/global" in r.message
                   and "burst_limit=2" in r.message
                   for r in caplog.records)
        refusals = [kw for name, kw in events
                    if name == "direct_chat_throttle"]
        # burst — из override чата, пауза — из глобального слоя (§01.6)
        assert refusals and refusals[0]["usage_json"] == {
            "burst_limit": 2, "cooldown_seconds": 300.0,
            "remaining_seconds": 270.0, "source": "chat/global"}

    @pytest.mark.asyncio
    async def test_active_cooldown_not_reset_by_limit_change(
            self, fake_time, monkeypatch):
        """§01.2: активный кулдаун при смене лимита НЕ сбрасывается
        случайным образом — новый лимит применяется к следующему окну, а
        текущая пауза продолжает течь."""
        hot_values = _fake_hot_values(monkeypatch, {
            "limits.chat_burst_limit": 1,
            "limits.chat_cooldown_seconds": 300.0,
        })
        llm = FakeLLM()
        service = _make_service(llm=llm,
                                throttle=DirectChatThrottle(1, 300.0))
        bot = _bot()
        await service.handle(bot, _message(message_id=1), _user())
        assert llm.call_count == 1
        hot_values["limits.chat_burst_limit"] = 5        # смена на активной паузе
        await service.handle(bot, _message(message_id=2), _user())
        assert llm.call_count == 1                       # пауза не сброшена
        assert bot.send_message.await_args.args[1] in [
            p.replace("{remaining_time}", "5 мин") for p in CHAT_COOLDOWN_PHRASES]
        fake_time["now"] += 301.0
        for i in range(5):                               # новое окно — 5 зарядов
            await service.handle(bot, _message(message_id=10 + i), _user())
        assert llm.call_count == 6
        await service.handle(bot, _message(message_id=20), _user())
        assert llm.call_count == 6                       # шестое — отказ

    @pytest.mark.asyncio
    async def test_persistent_limits_survive_restart_with_new_values(
            self, tmp_path, fake_time, fake_wall, monkeypatch):
        """§01.2/§01.5: активная пауза и счётчики живут в БД (рестарт их не
        сбрасывает), а новые лимиты из конфига вступают в силу сразу — в том
        числе уже после «перезапуска» процесса."""
        from services.database import DatabaseService
        hot_values = _fake_hot_values(monkeypatch, {
            "limits.chat_burst_limit": 5,
            "limits.chat_cooldown_seconds": 300.0,
        })
        path = tmp_path / "cfg01.db"
        d1 = DatabaseService(str(path))
        await d1.initialize()
        service = _make_service(
            db=d1, llm=FakeLLM(),
            throttle=PersistentThrottle(5, 300.0, "direct_chat", d1))
        bot = _bot()
        # P0 (26.11.2026): «бот» больше не форсирует reply; тест меряет
        # лимиты, поэтому берём содержательный вопрос (всегда REPLY).
        for i in range(5):
            await service.handle(
                bot, _message(text="как дела?", message_id=i), _user())
        assert bot.send_message.await_count == 5         # 5 допущенных ходов
        await service.handle(bot, _message(message_id=9), _user())
        assert bot.send_message.await_count == 6         # лимит исчерпан
        assert bot.send_message.await_args.args[1] in [
            p.replace("{remaining_time}", "5 мин") for p in CHAT_COOLDOWN_PHRASES]
        await d1.close()

        hot_values["limits.chat_burst_limit"] = 2        # смена во время рестарта
        d2 = DatabaseService(str(path))
        await d2.initialize()
        service2 = _make_service(
            db=d2, llm=FakeLLM(),
            throttle=PersistentThrottle(5, 300.0, "direct_chat", d2))
        bot2 = _bot()
        await service2.handle(bot2, _message(message_id=10), _user())
        assert service2.llm.call_count == 0              # пауза из БД не сброшена
        assert bot2.send_message.await_args.args[1] in [
            p.replace("{remaining_time}", "5 мин") for p in CHAT_COOLDOWN_PHRASES]

        fake_wall["now"] += 301.0                        # окно истекло
        for i in range(2):                               # новый лимит 2
            await service2.handle(
                bot2, _message(text="как дела?", message_id=20 + i), _user())
        assert bot2.send_message.await_count == 3        # +2 допущенных хода
        allowed_calls = service2.llm.call_count
        await service2.handle(bot2, _message(message_id=30), _user())
        assert bot2.send_message.await_count == 4        # 3-е — отказ
        assert service2.llm.call_count == allowed_calls  # отказ ДО LLM
        await d2.close()