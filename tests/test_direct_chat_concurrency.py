"""Раунд N (T-840/T-842): direct_chat на per-chat пуле семафоров вместо
замка R60-2. Ключевые регрессии:
  * N=2: два handle ОДНОГО чата выполняются параллельно (раньше — строго
    последовательно per-chat локом); третий ждёт слот / получает busy-фразу;
  * N=1: чат A занят — чат B НЕ блокируется (гарантия разных чатов);
  * таймаут ожидания слота → CHAT_LOCK_BUSY_PHRASES (текст лога
    «direct: lock wait timeout» сохранён).
Сервис получает собственный ChatConcurrencyPool (DI) — синглтон не задет.
"""
import asyncio
import datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

import config.settings as settings_module
from services.direct_chat_service import DirectChatService, DirectChatThrottle
from services.smartmodule_concurrency import ChatConcurrencyPool
from services.smartmodule_phrases import CHAT_LOCK_BUSY_PHRASES
from services.summary_aliases import AliasResolver

CHAT_A = -1001234567890
CHAT_B = -1001234567891


@pytest.fixture
def pool_n(monkeypatch):
    """N для НОВЫХ пулов (hot-кэш в тестах не инициализирован → settings)."""

    def _set(n: int, wait: float = 60.0):
        monkeypatch.setattr(
            "services.smartmodule_concurrency.settings",
            settings_module.Settings(
                SMARTMODULE_CONCURRENCY_PER_CHAT=n,
                SMARTMODULE_CONCURRENCY_WAIT_SECONDS=wait))
    return _set


@pytest.fixture(autouse=True)
def _self_awareness_off(monkeypatch):
    """F1/T-1482: тесты конкуренции изолированы OFF — иначе background-
    экстрактор дёргает GateLLM и ломает call_count/max_active."""
    from services import hot_config as _hot
    real_get = _hot.get
    monkeypatch.setattr(
        _hot, "get",
        lambda key, default=None: False
        if key == "flags.bot_self_awareness_enabled"
        else real_get(key, default))


@pytest.fixture(autouse=True)
def _cfg01_limits(monkeypatch):
    """CFG-01 (§01.1/§01.2): эти тесты — про per-chat СЛОТЫ, не про частотный
    лимит, поэтому effective-лимиты Direct Chat пинятся широкими через
    конфиг-слой (единственный источник рантайма после CFG-01)."""
    monkeypatch.setattr(
        "services.persistent_throttling.settings",
        settings_module.Settings(CHAT_BURST_LIMIT=50,
                                 CHAT_COOLDOWN_SECONDS=300.0))


def _user(user_id=10, first_name="Вася", last_name="Пупкин", username="vasya"):
    u = MagicMock()
    u.id = user_id
    u.first_name = first_name
    u.last_name = last_name
    u.username = username
    return u


def _message(text="привет, бот", message_id=100, user=None, chat_id=CHAT_A):
    m = MagicMock()
    m.text = text
    m.message_id = message_id
    m.chat = MagicMock()
    m.chat.id = chat_id
    m.from_user = user if user is not None else _user()
    m.reply_to_message = None
    return m


def _bot():
    bot = AsyncMock()
    sent = MagicMock()
    sent.message_id = 999
    bot.send_message = AsyncMock(return_value=sent)
    return bot


class FakeMemory:
    """Минимум для handle(): пустое окно → контекст-блоки пустые/без RAG."""

    def __init__(self, window=None, rag=""):
        self.window = window if window is not None else []
        self.rag = rag

    async def get_window_messages(self, chat_id):
        return self.window

    async def get_rag_context(self, chat_id, query, *, sort_by_timestamp=False,
                              include_direct_reply=False):
        return self.rag

    async def get_rag_facts(self, chat_id, query, *,
                            include_direct_reply=False, include_self=False):
        return [("chat_history", self.rag, None)] if self.rag else []

    async def rerank_rag_facts(self, query, facts):
        return list(facts)

    async def memorize_facts(self, chat_id, raw_text, source_type,
                             target_user=None, *, tg_message_id=None,
                             forward_from=""):
        return None

    async def memorize_self_reply(self, chat_id, essence):
        return 1


class FakeDB:
    """Заглушки БД для путей handle() с пустым окном (лучше-эффект)."""

    def __init__(self):
        self.tone_preset = None

    async def get_smart_message_by_tg_id(self, chat_id, tg_message_id):
        return None

    async def last_bot_replies(self, chat_id, limit, now):
        return []

    async def get_user_tone_preset(self, chat_id, user_id):
        return self.tone_preset

    async def set_user_tone_preset(self, chat_id, user_id, preset):
        self.tone_preset = preset

    async def get_protected_facts(self, chat_id, user_name,
                                  include_chat_level=True):
        return []

    async def clear_direct_dialogue(self, chat_id, target_user):
        return 0

    async def forget_direct_facts(self, chat_id, target_user, phrase, now_ts):
        return 0

    async def upsert_bot_reply(self, chat_id, tg_message_id, text, ts):
        return None

    async def set_bot_reply_parent(self, chat_id, tg_message_id, parent, ts):
        return None

    async def get_bot_reply_parent(self, chat_id, tg_message_id, now):
        return None

    async def get_bot_reply(self, chat_id, tg_message_id, now):
        return None

    async def get_active_participants(self, chat_id, since, cap):
        return []

    async def get_running_summary(self, chat_id, now):
        return None


class GateLLM:
    """LLM с активностью под асинхронным затвором (детерминированная гонка
    параллельных handle): generate висит на Event до явного release."""

    def __init__(self, text="всё по делу, иди нахуй"):
        self.text = text
        self.gate = asyncio.Event()
        self.call_count = 0
        self.active = 0
        self.max_active = 0

    async def generate(self, messages, temperature=None, chat_id=None,
                       **kwargs):
        self.call_count += 1
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            await self.gate.wait()
            return self.text
        finally:
            self.active -= 1


@pytest.fixture
def lock_wait_short(monkeypatch):
    """CHAT_LOCK_WAIT_SECONDS=0.05 в direct_chat_service (таймаут-ветка)."""
    monkeypatch.setattr(
        "services.direct_chat_service.settings",
        settings_module.Settings(CHAT_LOCK_WAIT_SECONDS=0.05))


@pytest.fixture
def direct_l1_off(monkeypatch):
    """ASAP 7 (F1): модуль — контракт конкуренции слотов (per-chat пул),
    а не топологии reply-пути. L1-линия (default ON) добавляет на каждый
    handle L1 planner + bounded repair + L2 writer (3 LLM-вызова) и ломает
    call_count-гейты слотов. Пин DIRECT_L1_ENABLED=false (конвенция F1,
    test_direct_chat.py) → legacy 1 вызов на handle; L1-ветка покрыта
    tests/test_asap7_direct_l1.py."""
    from config.settings import Settings
    monkeypatch.setattr(Settings, "DIRECT_L1_ENABLED", False)


def _make_service(llm=None, concurrency_pool=None, db=None, throttle=None):
    return DirectChatService(
        FakeMemory(),
        db or FakeDB(),
        llm or GateLLM(),
        AliasResolver("{}"),
        throttle=throttle or DirectChatThrottle(50, 300.0),
        bot_id=12345,
        bot_username="test_bot",
        breaker=None,
        cache=None,
        tool_router=None,
        concurrency_pool=concurrency_pool,
    )


async def _until(pred, ticks: int = 20) -> bool:
    """Дать циклу до ticks тиков, пока pred() не станет истиной."""
    for _ in range(ticks):
        if pred():
            return True
        await asyncio.sleep(0)
    return pred()


@pytest.mark.usefixtures("direct_l1_off")
class TestDirectChatConcurrency:
    @pytest.mark.asyncio
    async def test_two_handles_same_chat_parallel_at_n2(self, pool_n):
        """N=2: два handle ОДНОГО чата одновременно в генерации
        (регрессия старого per-chat лока: раньше max_active == 1)."""
        pool_n(2)
        llm = GateLLM()
        service = _make_service(llm=llm, concurrency_pool=ChatConcurrencyPool())
        bot1, bot2 = _bot(), _bot()

        task1 = asyncio.ensure_future(
            service.handle(bot1, _message(message_id=1), _user()))
        task2 = asyncio.ensure_future(
            service.handle(bot2, _message(message_id=2), _user()))
        assert await _until(lambda: llm.call_count == 2)
        assert llm.max_active == 2              # обе генерации параллельны
        llm.gate.set()
        await asyncio.gather(task1, task2)
        assert llm.active == 0
        assert bot1.send_message.await_args.args[1] == llm.text
        assert bot2.send_message.await_args.args[1] == llm.text

    @pytest.mark.asyncio
    async def test_third_handle_waits_for_slot_at_n2(self, pool_n):
        """N=2 исчерпан → третий handle встаёт в очередь и проходит после
        освобождения слота (без busy-фразы)."""
        pool_n(2)
        llm = GateLLM()
        service = _make_service(llm=llm, concurrency_pool=ChatConcurrencyPool())
        bot1, bot2, bot3 = _bot(), _bot(), _bot()

        task1 = asyncio.ensure_future(
            service.handle(bot1, _message(message_id=1), _user()))
        task2 = asyncio.ensure_future(
            service.handle(bot2, _message(message_id=2), _user()))
        assert await _until(lambda: llm.call_count == 2)
        task3 = asyncio.ensure_future(
            service.handle(bot3, _message(message_id=3), _user()))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert llm.call_count == 2              # третий ждёт слот
        assert not task3.done()
        llm.gate.set()                          # первые два завершаются →
        await asyncio.wait_for(task3, timeout=5)   # слот освободился
        assert llm.call_count == 3
        assert llm.max_active == 2
        await asyncio.gather(task1, task2)

    @pytest.mark.asyncio
    async def test_third_handle_busy_phrase_on_timeout(self, pool_n,
                                                       lock_wait_short):
        """N исчерпан и таймаут истёк → CHAT_LOCK_BUSY_PHRASES, но ход НЕ
        выбрасывается: после освобождения слота приходит настоящий ответ
        (live 2.58.315, SEM-P0-B5 — «занят» не должен терять запрос)."""
        pool_n(2)
        llm = GateLLM()
        service = _make_service(llm=llm, concurrency_pool=ChatConcurrencyPool())
        bot1, bot2, bot3 = _bot(), _bot(), _bot()

        task1 = asyncio.ensure_future(
            service.handle(bot1, _message(message_id=1), _user()))
        task2 = asyncio.ensure_future(
            service.handle(bot2, _message(message_id=2), _user()))
        assert await _until(lambda: llm.call_count == 2)
        task3 = asyncio.ensure_future(
            service.handle(bot3, _message(message_id=3), _user()))
        # Дать реальному таймауту ожидания слота (0.05 c) истечь.
        await asyncio.sleep(0.2)
        assert bot3.send_message.await_count == 1
        assert bot3.send_message.await_args.args[1] in CHAT_LOCK_BUSY_PHRASES
        assert bot3.send_message.await_args.kwargs["reply_to_message_id"] == 3
        assert not task3.done()          # ход ждёт слот, а не завершён
        llm.gate.set()
        await asyncio.wait_for(
            asyncio.gather(task1, task2, task3), timeout=5)
        # Настоящий ответ доставлен после busy-фразы (не только заглушка).
        assert bot3.send_message.await_count >= 2
        assert bot3.send_message.await_args.args[1] == llm.text
        # C1/own-target (live 2.58.317): the queued real answer must thread to
        # its OWN message (3), not to the busy phrase or an earlier turn.
        real_calls = [c for c in bot3.send_message.await_args_list
                      if len(c.args) > 1 and c.args[1] == llm.text]
        assert real_calls, "real answer not delivered"
        assert real_calls[-1].kwargs.get("reply_to_message_id") == 3

    @pytest.mark.asyncio
    async def test_queued_turn_uses_message_date_for_clock(
            self, pool_n, lock_wait_short, monkeypatch):
        """C1: очередь busy не сдвигает исходное время обращения.

        The message arrived just before midnight; while it waits for the chat
        slot the wall clock is already the next day. L1/ChatClock must receive
        the ORIGINAL ``message.date``, not the post-queue time.
        """
        from services import chat_clock
        real_snapshot = chat_clock.snapshot
        seen_as_of = []

        async def _record(chat_id, **kwargs):
            seen_as_of.append(kwargs.get("at_utc"))
            return await real_snapshot(chat_id, **kwargs)

        monkeypatch.setattr(chat_clock, "snapshot", _record)
        pool_n(1)
        llm = GateLLM()
        service = _make_service(llm=llm, concurrency_pool=ChatConcurrencyPool())
        bot1, bot2 = _bot(), _bot()
        original = datetime.datetime(
            2026, 12, 6, 23, 59, 30, tzinfo=datetime.timezone.utc)
        first = _message(message_id=1)
        first.date = datetime.datetime(
            2026, 12, 6, 23, 0, 0, tzinfo=datetime.timezone.utc)
        second = _message(message_id=2)
        second.date = original

        task1 = asyncio.ensure_future(
            service.handle(bot1, first, _user()))
        assert await _until(lambda: llm.call_count == 1)
        task2 = asyncio.ensure_future(
            service.handle(bot2, second, _user()))
        await asyncio.sleep(0.2)
        assert bot2.send_message.await_count == 1
        assert bot2.send_message.await_args.args[1] in CHAT_LOCK_BUSY_PHRASES
        llm.gate.set()
        await asyncio.wait_for(
            asyncio.gather(task1, task2), timeout=10)

        expected = int(original.timestamp())
        seen_epochs = [
            int(value.timestamp()) for value in seen_as_of
            if isinstance(value, datetime.datetime)]
        assert expected in seen_epochs, (
            "queued turn did not pass message.date to ChatClock: "
            f"expected {expected}, seen {seen_epochs!r}")

    @pytest.mark.asyncio
    async def test_busy_chat_a_does_not_block_chat_b(self, pool_n):
        """N=1: чат A держит слот — чат B генерирует параллельно
        (разные чаты никогда не блокируют друг друга)."""
        pool_n(1)
        llm = GateLLM()
        service = _make_service(llm=llm, concurrency_pool=ChatConcurrencyPool())
        bot_a, bot_b = _bot(), _bot()

        task_a = asyncio.ensure_future(
            service.handle(bot_a, _message(message_id=1, chat_id=CHAT_A),
                           _user()))
        assert await _until(lambda: llm.call_count == 1)
        task_b = asyncio.ensure_future(
            service.handle(bot_b, _message(message_id=2, chat_id=CHAT_B),
                           _user()))
        assert await _until(lambda: llm.call_count == 2)
        assert llm.max_active == 2              # оба чата в генерации
        llm.gate.set()
        await asyncio.gather(task_a, task_b)


# ═══ CFG-01 (§01.5/§01.7): анти-обход burst'а в параллель/между воркерами ════

class CountingLLM:
    """LLM без затвора: считает вызовы (для анти-обход-тестов лимита)."""

    def __init__(self, text="всё по делу, иди нахуй"):
        self.text = text
        self.call_count = 0

    async def generate(self, messages, temperature=None, chat_id=None,
                       **kwargs):
        self.call_count += 1
        return self.text


def _limit_config(monkeypatch, burst, cooldown=300.0):
    monkeypatch.setattr(
        "services.persistent_throttling.settings",
        settings_module.Settings(CHAT_BURST_LIMIT=burst,
                                 CHAT_COOLDOWN_SECONDS=cooldown))


def _count_cooldown_phrases(bot):
    """Число сообщений-отказов по шаблонам R50-7 (любой остаток времени:
    реальное время в этом тесте не подменяется, поэтому «5 мин» не гарантирован)."""
    from services.smartmodule_phrases import CHAT_COOLDOWN_PHRASES
    import re

    patterns = [
        re.compile(r"^" + re.escape(p.split("{remaining_time}")[0]))
        for p in CHAT_COOLDOWN_PHRASES]
    texts = [c.args[1] for c in bot.send_message.await_args_list]
    return sum(1 for t in texts
               if isinstance(t, str) and any(p.match(t) for p in patterns))


@pytest.mark.usefixtures("direct_l1_off")
class TestCfg01AntiBypassParallel:
    """CFG-01 §01.7: параллельные обращения и второй «воркер» не обходят
    ограничитель. TEST-LIFECYCLE: REGRESSION owner=CFG-01/F5/F7."""

    @pytest.mark.asyncio
    async def test_parallel_burst_same_chat_obeys_limit_in_memory(
            self, monkeypatch, pool_n):
        """§01.5: 6 параллельных обращений одного человека с лимитом 2 —
        ровно 2 доходят до LLM, остальные получают фразу кулдауна."""
        pool_n(6)
        _limit_config(monkeypatch, burst=2)
        llm = CountingLLM()
        service = _make_service(llm=llm,
                                concurrency_pool=ChatConcurrencyPool())
        bots = [_bot() for _ in range(6)]
        await asyncio.gather(*[
            service.handle(bots[i], _message(message_id=i, chat_id=CHAT_A),
                           _user())
            for i in range(6)])
        assert llm.call_count == 2                  # лимит жёсткий
        assert sum(_count_cooldown_phrases(b) for b in bots) == 4

    @pytest.mark.asyncio
    async def test_parallel_burst_two_workers_shared_persistent_state(
            self, tmp_path, monkeypatch, pool_n):
        """§01.5: два процесса («воркера») на одной БД делят один слот —
        суммарно допускаются ровно `limit` обращений, обход невозможен."""
        from services.database import DatabaseService
        from services.persistent_throttling import PersistentThrottle
        pool_n(6)
        _limit_config(monkeypatch, burst=2)
        path = tmp_path / "workers.db"
        d1 = DatabaseService(str(path))
        await d1.initialize()
        d2 = DatabaseService(str(path))
        await d2.initialize()
        llm1, llm2 = CountingLLM(), CountingLLM()
        # throttle инстансов собран СТАРЫМ значением (как при старте процесса),
        # конфиг уже 2 → effective-резолв обязан победить (CFG-01 §01.2)
        service1 = _make_service(
            llm=llm1, concurrency_pool=ChatConcurrencyPool(),
            throttle=PersistentThrottle(5, 300.0, "direct_chat", d1))
        service2 = _make_service(
            llm=llm2, concurrency_pool=ChatConcurrencyPool(),
            throttle=PersistentThrottle(5, 300.0, "direct_chat", d2))
        bots = []
        tasks = []
        for i in range(6):
            service = service1 if i % 2 == 0 else service2
            bot = _bot()
            bots.append(bot)
            tasks.append(asyncio.ensure_future(
                service.handle(bot, _message(message_id=i, chat_id=CHAT_A),
                               _user())))
        await asyncio.gather(*tasks)
        assert llm1.call_count + llm2.call_count == 2   # общий слот на 2
        assert sum(_count_cooldown_phrases(b) for b in bots) == 4
        await d1.close()
        await d2.close()
