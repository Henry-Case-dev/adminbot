"""Раунд 9 (AGI Memory, spec §3.5, T-827/E2, G3) — NostalgiaWorker (слой B).

Покрытие: гейты чата (не-группа/флаг/тишина/no_history/quiet hours/
cooldown/дневной лимит/Q14-стоп после 2 неотвеченных), кандидаты («год
назад» по диапазону timestamp; «золотые» по последней теме), порог
агрессивности (0.3 + aggr*0.5), 1 LLM-вызов и отправка (мок бота),
исходы лога sent/skipped/error (+unchanged/empty не тратят дневной лимит),
регистрация джоба всегда — hot-включение флага работает без рестарта
(P0-followup §2: при OFF тик — no-op, run_once режется kill-switch),
PG down/store отсутствует → no-op. LLM/бот замоканы; часы/окна — подменой
nw._now_ts/_local_hour.
"""
import asyncio
import json
import time
from unittest.mock import MagicMock

import pytest

from services import hot_config as hot
from services import nostalgia_worker as nw
from services.database import DatabaseService
from services.nostalgia_prompts import NOSTALGIA_PROMPT
from services.summary_memory import MemoryManager
from tests.qnd_fakes import FakeQuantumSource

CHAT_ID = -1002661910336
BOT_ID = 12345
USER_ID = 55
NOW = int(time.time())


@pytest.fixture
def db():
    """In-memory SQLite (миграции v1..v8) — база для всех кейсов."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    d = DatabaseService(":memory:")
    loop.run_until_complete(d.initialize())
    yield d
    loop.run_until_complete(d.close())
    loop.close()


def _hot_cache(monkeypatch, values: dict | None = None):
    """hot-кэш-заглушка (прецедент test_dream_worker): заданные ключи;
    отсутствующие — settings-дефолты (hot.get(key, default))."""
    class _FakeHotCache:
        def __init__(self, values):
            self._values = dict(values or {})

        def get(self, key, default=None):
            return self._values.get(key, default)

    monkeypatch.setattr(hot, "_cache", _FakeHotCache(values))


class _FakeLLM:
    """Мок облачного LLMClient: очередь ответов (строка или исключение)."""

    def __init__(self, *answers):
        self._answers = list(answers)
        self.calls = []                     # [(messages, temperature), ...]

    async def generate(self, messages, temperature=None):
        self.calls.append((messages, temperature))
        if self._answers:
            answer = self._answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        return "кстати, помню как тогда было"


class _RoleLLM(_FakeLLM):
    """_FakeLLM + generate_worker (F3/T-1439): фиксирует роли роутера."""

    def __init__(self, *answers):
        super().__init__(*answers)
        self.worker_roles: list[str] = []
        self.main_calls = 0

    async def generate(self, messages, temperature=None):
        self.main_calls += 1
        return await super().generate(messages, temperature=temperature)

    async def generate_worker(self, role, messages, temperature=None):
        self.worker_roles.append(role)
        return await super().generate(messages, temperature=temperature)


class _FakeBot:
    """Мок aiogram Bot: send_message записывает вызовы; error — бросок."""

    def __init__(self, error=None):
        self.error = error
        self.calls = []                     # [(chat_id, text), ...]

    async def send_message(self, chat_id, text):
        if self.error is not None:
            raise self.error
        self.calls.append((int(chat_id), str(text)))
        return MagicMock(message_id=1)


class _FakeStore:
    """Мок ChatLoreStore.list_active_chat_ids (Q13)."""

    def __init__(self, chats=None, error=None):
        self.chats = list(chats or [])
        self.error = error

    async def list_active_chat_ids(self):
        if self.error is not None:
            raise self.error
        return list(self.chats)


def _worker(db, llm=None, *, values=None, monkeypatch=None, bot=None,
            store=None, memory=None):
    w = nw.NostalgiaWorker(
        db, memory=memory, store=store,
        llm=llm if llm is not None else _FakeLLM(),
        bot=bot if bot is not None else _FakeBot(),
        bot_id=BOT_ID)
    if values:
        _hot_cache(monkeypatch, values)
    else:
        # Раунд 10 (F-10 §6): см. test_dream_worker — глобальный флаг ON
        # для фоновых кейсов (иначе gates chain скинет чат при тике);
        # НЕ перезаписываем кэш, заданный до _worker.
        if getattr(hot, "_cache", None) is None:
            _hot_cache(monkeypatch, {"memory.nostalgia_enabled": True})
    return w


def _patch_time(monkeypatch, hour: int = 12):
    """Фиксация «сейчас» + не-quiet час (гейт quiet hours детерминирован)."""
    monkeypatch.setattr(nw, "_now_ts", lambda: NOW)
    monkeypatch.setattr(nw, "_local_hour", lambda ts, tz=None: hour)


def _yb_ts(offset_seconds: int = 0, *, years_ago: int = 1,
           hour: int = 12) -> int:
    """unix ts ВНУТРИ календарного дня годовщины (years_ago лет назад):
    детерминированно относительно календарной арифметики воркера (tz чата),
    не от времени суток прогона (P0 REWORK W1: календарный день вместо
    365*86400). hour — локальный час внутри дня годовщины."""
    from config.settings import settings
    tz = nw._zone(settings.SUMMARY_TIMEZONE)
    now_local = nw._local_datetime(NOW, tz)
    anniv = nw._anniversary_date(now_local.date(), now_local.year - years_ago)
    day_start = nw._anniversary_window(anniv, tz, "day", 0, 0)[0]
    return int(day_start) + hour * 3600 + int(offset_seconds)


async def _add_user_msg(db, text, *, ts=None, uid=USER_ID, name="Вася"):
    """Юзерское сообщение чата (ts по умолчанию NOW — «тишины нет»)."""
    return await db.save_smart_message(
        uid, CHAT_ID, text, None, NOW if ts is None else int(ts),
        "text", name)


async def _add_fact(db, text, *, days_ago=400, importance=7):
    """Факт чата: старый (message_timestamp = NOW - days_ago), важный —
    «золотой»-кандидат по SQL-фильтру fetch_golden_facts."""
    return await db.insert_graph_fact(
        CHAT_ID, text, "chat_history", None,
        importance=importance,
        message_timestamp=NOW - int(days_ago) * 86400)


async def _log_rows(db, status=None):
    """Строки nostalgia_log (id ASC)."""
    sql = "SELECT id, chat_id, ts, kind, fact_id, status, meta " \
          "FROM nostalgia_log"
    params = ()
    if status:
        sql += " WHERE status = ?"
        params = (status,)
    sql += " ORDER BY id"
    cur = await db.db.execute(sql, params)
    return await cur.fetchall()


async def _sent_count(db):
    return await db.count_nostalgia_sent_since(CHAT_ID, 0)


class TestGates:
    @pytest.mark.asyncio
    async def test_chat_must_be_group(self, db, monkeypatch):
        _patch_time(monkeypatch)
        w = _worker(db, monkeypatch=monkeypatch)
        out = await w._process_chat(100500, NOW, manual=True)
        assert out == {"candidates": 0, "sent": 0, "skipped": 0,
                       "errors": 0}
        assert await _log_rows(db) == []

    @pytest.mark.asyncio
    async def test_flag_off_job_registered_and_run_once_skipped(
            self, db, monkeypatch):
        """P0-followup (§2, 18.10.2026): джоб регистрируется ВСЕГДА —
        hot-включение memory.nostalgia_enabled работает без рестарта; при
        OFF тик — дешёвый no-op, а ручной run_once по-прежнему скипается
        (ФИКС R5/F-10 §6: kill-switch стопит и ручные запуски)."""
        _patch_time(monkeypatch)
        _hot_cache(monkeypatch, {"memory.nostalgia_enabled": False})
        await _add_user_msg(db, "давно молчим", ts=NOW - 3 * 3600)
        await _add_user_msg(db, "год назад было весело",
                            ts=NOW - 365 * 86400 + 3000)
        llm = _FakeLLM("кстати, вася, помню как ты тогда выступал")
        w = _worker(db, llm, monkeypatch=monkeypatch)
        w.start()
        try:
            assert [j.id for j in w._scheduler.get_jobs()] == \
                [w.JOB_NOSTALGIA_ID]
            stats = await w._run(manual=False)      # OFF → no-op, без работы
            assert stats == {"chats": 0, "candidates": 0, "sent": 0,
                             "skipped": 0, "errors": 0}
            assert await _log_rows(db) == []
            result = await w.run_once(CHAT_ID)
            assert result["sent"] == 0              # gate nostalgia → skip
            assert llm.calls == []
            rows = await _log_rows(db)
            assert not any(r["status"] == "sent" for r in rows)
        finally:
            await w.stop()

    @pytest.mark.asyncio
    async def test_active_short_silence_not_skip(self, db, monkeypatch):
        """P0-followup §2 (18.10.2026): короткая тишина = живая беседа
        (сценарий A) — скипа «silence_too_short» больше нет; воронка идёт
        дальше (здесь кандидатов нет → честная строка no_candidates)."""
        _patch_time(monkeypatch)
        await _add_user_msg(db, "только что писали", ts=NOW - 60 * 10)
        w = _worker(db, monkeypatch=monkeypatch)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["sent"] == 0 and out["errors"] == 0
        rows = await _log_rows(db)
        assert len(rows) == 1 and rows[0]["status"] == "skipped"
        assert json.loads(rows[0]["meta"])["reason"] == "no_candidates"

    @pytest.mark.asyncio
    async def test_no_history_skip(self, db, monkeypatch):
        _patch_time(monkeypatch)
        w = _worker(db, monkeypatch=monkeypatch)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["sent"] == 0
        assert await _log_rows(db) == []

    @pytest.mark.asyncio
    async def test_quiet_hours_skip(self, db, monkeypatch):
        _patch_time(monkeypatch, hour=23)   # >= quiet_start (23)
        await _add_user_msg(db, "тихо уже сутки", ts=NOW - 26 * 3600)
        await _add_user_msg(db, "год назад текст",
                            ts=NOW - 365 * 86400 + 3000)
        w = _worker(db, monkeypatch=monkeypatch)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["sent"] == 0
        assert await _log_rows(db) == []

    @pytest.mark.asyncio
    async def test_quiet_hours_morning_skip(self, db, monkeypatch):
        _patch_time(monkeypatch, hour=3)    # < quiet_end (8)
        await _add_user_msg(db, "тихо", ts=NOW - 26 * 3600)
        w = _worker(db, monkeypatch=monkeypatch)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["sent"] == 0

    @pytest.mark.asyncio
    async def test_cooldown_skip(self, db, monkeypatch):
        _patch_time(monkeypatch)
        await _add_user_msg(db, "тихо", ts=NOW - 30 * 3600)
        await db.log_nostalgia(CHAT_ID, NOW - 3600, kind="year_back",
                               status="sent",
                               meta=json.dumps({"reason": "sent"}))
        w = _worker(db, monkeypatch=monkeypatch)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["sent"] == 0
        assert len(await _log_rows(db)) == 1    # новой строки нет

    @pytest.mark.asyncio
    async def test_max_per_day_skip(self, db, monkeypatch):
        _patch_time(monkeypatch)
        await _add_user_msg(db, "тихо", ts=NOW - 30 * 3600)
        for i in range(3):                      # лимит 3 достигнут
            await db.log_nostalgia(CHAT_ID, NOW - (i + 1) * 3600,
                                   kind="year_back", status="sent",
                                   meta=json.dumps({"reason": "sent"}))
        w = _worker(db, monkeypatch=monkeypatch)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["sent"] == 0
        assert await _sent_count(db) == 3

    @pytest.mark.asyncio
    async def test_unanswered_two_sent_stop(self, db, monkeypatch):
        _patch_time(monkeypatch)
        # юзер писал 30 часов назад (тишина ок), но ПОСЛЕ sent — ни разу
        await _add_user_msg(db, "тихо", ts=NOW - 30 * 3600)
        await db.log_nostalgia(CHAT_ID, NOW - 23 * 3600, kind="golden",
                               status="sent", meta=json.dumps({"a": 1}))
        await db.log_nostalgia(CHAT_ID, NOW - 21 * 3600, kind="golden",
                               status="sent", meta=json.dumps({"a": 2}))
        w = _worker(db, monkeypatch=monkeypatch)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["sent"] == 0 and out["errors"] == 0
        assert len(await _log_rows(db)) == 2    # skip без новых строк
        assert w.bot.calls == []

    @pytest.mark.asyncio
    async def test_unanswered_resolved_by_user_message(self, db,
                                                       monkeypatch):
        _patch_time(monkeypatch)
        # последний sent отвечен (юзер писал после него)
        await _add_user_msg(db, "ответил после первого",
                            ts=NOW - 20 * 3600)
        await db.log_nostalgia(CHAT_ID, NOW - 23 * 3600, kind="golden",
                               status="sent", meta=json.dumps({"a": 1}))
        await db.log_nostalgia(CHAT_ID, NOW - 21 * 3600, kind="golden",
                               status="sent", meta=json.dumps({"a": 2}))
        # + кандидат «год назад», чтобы тик дошёл до отправки
        await _add_user_msg(db, "год назад текст про поездку",
                            ts=NOW - 365 * 86400 + 3000)
        llm = _FakeLLM("кстати, вася, помню ту поездку")
        bot = _FakeBot()
        w = _worker(db, llm, monkeypatch=monkeypatch, bot=bot)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["sent"] == 1
        assert len(bot.calls) == 1
        assert bot.calls[0][0] == CHAT_ID

    @pytest.mark.asyncio
    async def test_store_none_tick_noop(self, db, monkeypatch):
        _patch_time(monkeypatch)
        w = _worker(db, monkeypatch=monkeypatch, store=None)
        stats = await w._run(manual=False)
        assert stats["chats"] == 0 and stats["sent"] == 0

    @pytest.mark.asyncio
    async def test_pg_down_tick_noop(self, db, monkeypatch):
        _patch_time(monkeypatch)
        store = _FakeStore(error=RuntimeError("pg down"))
        w = _worker(db, monkeypatch=monkeypatch, store=store)
        stats = await w._run(manual=False)
        assert stats["chats"] == 0 and stats["sent"] == 0

    @pytest.mark.asyncio
    async def test_no_active_chats_tick_noop(self, db, monkeypatch):
        _patch_time(monkeypatch)
        store = _FakeStore(chats=[])
        w = _worker(db, monkeypatch=monkeypatch, store=store)
        stats = await w._run(manual=False)
        assert stats["chats"] == 0


class TestCandidatesAndThreshold:
    async def _quiet_then_year_back(self, db):
        await _add_user_msg(db, "в чате тишина", ts=NOW - 30 * 3600)
        await _add_user_msg(db, "год назад был жаркий спор",
                            ts=NOW - 365 * 86400 + 1000)
        await _add_user_msg(db, "и ещё запомнилась поездка",
                            ts=NOW - 365 * 86400 - 80000)

    @pytest.mark.asyncio
    async def test_year_back_candidate_sent(self, db, monkeypatch):
        _patch_time(monkeypatch)
        await self._quiet_then_year_back(db)
        bot = _FakeBot()
        w = _worker(db, monkeypatch=monkeypatch, bot=bot)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["candidates"] == 1 and out["sent"] == 1
        rows = await _log_rows(db)
        assert len(rows) == 1
        assert rows[0]["status"] == "sent"
        assert rows[0]["kind"] == "year_back"
        assert rows[0]["ts"] == NOW
        assert rows[0]["fact_id"] is None
        meta = json.loads(rows[0]["meta"])
        assert meta["candidate"] == "year_back"
        # P0 REWORK W1 (NOST-07.3): строки пула рендерятся как
        # «[Имя ГГГГ-ММ-ДД]: текст» (provenance + дата вместо прежнего
        # «N год назад»); кандидат — первая строка пула, т.е. ФАКТИЧЕСКАЯ
        # реплика архива, а не выдуманная преамбула. Какой из двух архивных
        # сегментов станет поводом, зависит от календарной годовщины текущих
        # суток (тест использует реальный NOW) — проверяем принадлежность
        # архиву, а не конкретную строку.
        text = meta["candidate_text"]
        assert text.startswith("[Вася ") and "]: " in text
        assert ("спор" in text) or ("поездка" in text)
        # дневной лимит потрачен (sent)
        assert await _sent_count(db) == 1

    @pytest.mark.asyncio
    async def test_unchanged_echo_braked_not_sent(self, db, monkeypatch):
        """CFG-07A-2 (FA-06/G1): не-точное эхо служебного токена UNCHANGED
        («UNCHANGED, но ...») — брак, а не контент: в чат не уходит,
        в логе честный reason=unchanged_echo. Точный UNCHANGED по-прежнему
        отказ (reason=unchanged), spec §3.5.4."""
        _patch_time(monkeypatch)
        await _add_user_msg(db, "опять василий переезд обсуждают",
                            ts=NOW - 5 * 3600)
        await _add_user_msg(db, "переезд в москву долгий был",
                            ts=NOW - 4 * 3600)
        await _add_fact(db, "василий переезд в москву занял месяц",
                        days_ago=400, importance=6)
        memory = MemoryManager(db, MagicMock())
        llm = _FakeLLM("UNCHANGED, но вообще помню переезд")
        bot = _FakeBot()
        w = _worker(db, llm, monkeypatch=monkeypatch, bot=bot,
                    memory=memory)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["sent"] == 0
        rows = [r for r in await _log_rows(db) if r["kind"] == "golden"]
        assert rows and rows[0]["status"] == "skipped"
        meta = json.loads(rows[0]["meta"])
        assert meta["reason"] == "unchanged_echo"
        assert bot.calls == []          # в чат не ушло ничего

    @pytest.mark.asyncio
    async def test_golden_candidate_sent(self, db, monkeypatch):
        _patch_time(monkeypatch)
        # тишина: последние юзерские сообщения — по теме («золотой»-поиск)
        await _add_user_msg(db, "опять василий переезд обсуждают",
                            ts=NOW - 5 * 3600)
        await _add_user_msg(db, "переезд в москву долгий был",
                            ts=NOW - 4 * 3600)
        await db.log_nostalgia(CHAT_ID, NOW - 90 * 3600, kind="year_back",
                               status="skipped",
                               meta=json.dumps({"reason": "threshold"}))
        # «золотой»: старше 60 дней, важность 6 (вес 0.3+0.3=0.6 ≥ 0.45)
        fact_id = await _add_fact(
            db, "василий переезд в москву занял месяц",
            days_ago=400, importance=6)
        memory = MemoryManager(db, MagicMock())
        bot = _FakeBot()
        w = _worker(db, monkeypatch=monkeypatch, bot=bot, memory=memory)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["candidates"] == 1 and out["sent"] == 1
        rows = [r for r in await _log_rows(db) if r["status"] == "sent"]
        assert len(rows) == 1
        assert rows[0]["kind"] == "golden"
        assert rows[0]["fact_id"] == fact_id
        meta = json.loads(rows[0]["meta"])
        assert "переезд" in meta["candidate_text"]
        assert bot.calls and bot.calls[0][0] == CHAT_ID

    @pytest.mark.asyncio
    async def test_nostalgia_uses_background_role(self, db, monkeypatch):
        """F3/T-1439 (spec §5, рекомендовано): генерация ностальгии — роль
        background через generate_worker; прямой generate не тронут."""
        _patch_time(monkeypatch)
        await _add_user_msg(db, "опять василий переезд обсуждают",
                            ts=NOW - 5 * 3600)
        await _add_user_msg(db, "переезд в москву долгий был",
                            ts=NOW - 4 * 3600)
        await _add_fact(db, "василий переезд в москву занял месяц",
                        days_ago=400, importance=6)
        memory = MemoryManager(db, MagicMock())
        llm = _RoleLLM()
        w = _worker(db, llm, monkeypatch=monkeypatch, memory=memory)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["sent"] == 1
        assert llm.worker_roles == ["background"]
        assert llm.main_calls == 0          # прямой generate не тронут

    @pytest.mark.asyncio
    async def test_golden_fact_weak_importance_no_candidate(
            self, db, monkeypatch):
        _patch_time(monkeypatch)
        await _add_user_msg(db, "василий и его дела", ts=NOW - 3 * 3600)
        # важность 2 < порога 5 → fetch_golden_facts не вернёт (не «золотой»)
        await _add_fact(db, "василий ездил на выходные за город",
                        days_ago=400, importance=2)
        memory = MemoryManager(db, MagicMock())
        w = _worker(db, monkeypatch=monkeypatch, memory=memory)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        rows = await _log_rows(db)
        assert out["sent"] == 0
        # кандидатов нет → kind='none' reason=no_candidates
        assert len(rows) == 1
        assert rows[0]["kind"] == "none"
        assert json.loads(rows[0]["meta"])["reason"] == "no_candidates"

    @pytest.mark.asyncio
    async def test_aggressiveness_history_pool_reaches_semantic_verdict(
            self, db, monkeypatch):
        """NOST-05 (W2): исторический пул НЕ гейтится фиксированным весом
        происхождения — при агрессивности 1.0 (порог 0.8, выше прежнего
        веса 0.7) повод-годовщина доходит до семантической оценки модели
        (типизированный вердикт NOST-01), а не отбрасывается арифметикой."""
        _patch_time(monkeypatch)
        _hot_cache(monkeypatch, {"memory.nostalgia_aggressiveness": 1.0,
                                 "memory.nostalgia_enabled": True})
        await _add_user_msg(db, "тишина", ts=NOW - 30 * 3600)
        await _add_user_msg(db, "год назад текст для кандидата",
                            ts=NOW - 365 * 86400 + 3000)
        llm = _FakeLLM("UNCHANGED")
        bot = _FakeBot()
        w = _worker(db, llm, monkeypatch=monkeypatch, bot=bot)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        # исторический пул дошёл до семантической оценки модели
        assert len(llm.calls) == 1
        assert out["sent"] == 0 and bot.calls == []
        rows = await _log_rows(db)
        skip = [r for r in rows if r["status"] == "skipped"]
        assert skip
        meta = json.loads(skip[-1]["meta"])
        assert meta["reason"] == "unchanged"   # вердикт модели, не threshold
        assert skip[-1]["kind"] == "year_back"

    @pytest.mark.asyncio
    async def test_aggressiveness_gates_weak_golden_fact(
            self, db, monkeypatch):
        """QND-NONDET §3/§6(b): слабый «золотой» факт больше НЕ отсекается
        молчаливым порогом — он доходит до модели, а частоту публикации решает
        ОДНО квантовое значение (вес кандидата — фактор, а не вето).

        Прежняя семантика «importance 5 → вес 0.55 < порога 0.8 → skip без
        LLM» отменена владельцем: это был двойной гейт."""
        _patch_time(monkeypatch)
        _hot_cache(monkeypatch, {"memory.nostalgia_aggressiveness": 1.0,
                                 "memory.nostalgia_enabled": True})
        await _add_user_msg(db, "тишина", ts=NOW - 30 * 3600)
        await _add_user_msg(db, "василий и его дела", ts=NOW - 3 * 3600)
        await _add_fact(db, "василий ездил на выходные за город",
                        days_ago=400, importance=5)
        memory = MemoryManager(db, MagicMock())
        llm = _FakeLLM("кстати...")
        bot = _FakeBot()
        w = _worker(db, llm, monkeypatch=monkeypatch, bot=bot,
                    memory=memory)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        # Кандидат дошёл до модели: порог-вето исчез.
        assert len(llm.calls) == 1
        rows = await _log_rows(db)
        assert rows and rows[-1]["kind"] == "golden"
        meta = json.loads(rows[-1]["meta"])
        assert meta["reason"] != "threshold"
        # Решение вероятностное и записано с фактическим источником значения.
        assert meta.get("random", {}).get("source") == "quantum"
        assert meta.get("random", {}).get("probability") is not None
        assert out["candidates"] == 1

    @pytest.mark.asyncio
    async def test_no_candidates_anywhere_logged_none(self, db,
                                                      monkeypatch):
        _patch_time(monkeypatch)
        await _add_user_msg(db, "просто тихо", ts=NOW - 30 * 3600)
        w = _worker(db, monkeypatch=monkeypatch)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["candidates"] == 0 and out["sent"] == 0
        rows = await _log_rows(db)
        assert len(rows) == 1
        assert rows[0]["kind"] == "none"
        assert rows[0]["status"] == "skipped"
        assert json.loads(rows[0]["meta"])["reason"] == "no_candidates"


class TestLLMAndSend:
    async def _candidate_setup(self, db):
        await _add_user_msg(db, "тишина в чате", ts=NOW - 30 * 3600)
        await _add_user_msg(db, "год назад пили чай у вас дома",
                            ts=NOW - 365 * 86400 + 3000)

    @pytest.mark.asyncio
    async def test_unchanged_skips_no_daily_spend(self, db, monkeypatch):
        _patch_time(monkeypatch)
        await self._candidate_setup(db)
        llm = _FakeLLM("  unchanged \n")
        bot = _FakeBot()
        w = _worker(db, llm, monkeypatch=monkeypatch, bot=bot)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["sent"] == 0 and out["skipped"] == 1
        assert bot.calls == []
        rows = await _log_rows(db)
        assert len(rows) == 1
        assert rows[0]["status"] == "skipped"
        meta = json.loads(rows[0]["meta"])
        assert meta["reason"] == "unchanged"
        assert meta.get("llm_skipped") is True
        assert await _sent_count(db) == 0   # лимит дня НЕ потрачен

    @pytest.mark.asyncio
    async def test_empty_llm_text_skips(self, db, monkeypatch):
        _patch_time(monkeypatch)
        await self._candidate_setup(db)
        llm = _FakeLLM("   ")
        bot = _FakeBot()
        w = _worker(db, llm, monkeypatch=monkeypatch, bot=bot)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["sent"] == 0 and out["skipped"] == 1
        assert bot.calls == []
        assert json.loads((await _log_rows(db))[0]["meta"])["reason"] == \
            "empty"

    @pytest.mark.asyncio
    async def test_send_failure_logs_error(self, db, monkeypatch):
        _patch_time(monkeypatch)
        await self._candidate_setup(db)
        llm = _FakeLLM("кстати, помню чай у вас")
        bot = _FakeBot(error=RuntimeError("chat kicked bot"))
        w = _worker(db, llm, monkeypatch=monkeypatch, bot=bot)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["sent"] == 0 and out["errors"] == 1
        rows = await _log_rows(db)
        assert len(rows) == 1
        assert rows[0]["status"] == "error"
        assert json.loads(rows[0]["meta"])["reason"] == "bot_api"

    @pytest.mark.asyncio
    async def test_llm_error_logs_error(self, db, monkeypatch):
        _patch_time(monkeypatch)
        await self._candidate_setup(db)
        llm = _FakeLLM(RuntimeError("upstream down"))
        bot = _FakeBot()
        w = _worker(db, llm, monkeypatch=monkeypatch, bot=bot)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["errors"] == 1 and out["sent"] == 0
        assert bot.calls == []
        rows = await _log_rows(db)
        assert rows[0]["status"] == "error"
        assert json.loads(rows[0]["meta"])["reason"] == "llm_error"

    @pytest.mark.asyncio
    async def test_long_reply_preserved_full_without_cap(self, db,
                                                          monkeypatch):
        """NOSTALGIA-OUTPUT-TRUNCATION-01: старый ключ max_send_chars не
        действует, полный текст модели уходит целиком (слова/абзацы)."""
        _patch_time(monkeypatch)
        monkeypatch.setattr(nw, "_intent_delegation_enabled",
                            lambda: False)
        _hot_cache(monkeypatch, {"memory.nostalgia_max_send_chars": 40,
                                 "memory.nostalgia_enabled": True})
        await self._candidate_setup(db)
        raw = "первый абзац " + "слово " * 100 + "\n\nвторой абзац"
        llm = _FakeLLM(raw)
        bot = _FakeBot()
        w = _worker(db, llm, monkeypatch=monkeypatch, bot=bot)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["sent"] == 1
        sent_text = "".join(call[1] for call in bot.calls)
        assert sent_text == raw.strip()
        assert len(sent_text) > 40
        assert "\n\n" in sent_text

    @pytest.mark.asyncio
    async def test_one_llm_call_one_send(self, db, monkeypatch):
        """B4: один вызов модели и одна отправка — при УПРАВЛЯЕМОМ источнике.

        Публикация теперь действительно разыгрывается (§3), поэтому тест
        обязан подставлять `FakeQuantumSource`, а не надеяться на «повезёт»:
        иначе релизный гейт зависел бы от броска монеты (1 падение из 25
        изолированных прогонов на 0cebea92).
        """
        _patch_time(monkeypatch)
        await self._candidate_setup(db)
        llm = _FakeLLM()
        bot = _FakeBot()
        w = _worker(db, llm, monkeypatch=monkeypatch, bot=bot)
        # u=0.0 → публикуем (p_min > 0); направление/интервал тоже от этого
        # источника — второго генератора случайности в тесте нет.
        w._random = FakeQuantumSource(default=0.0, indices=[0])
        await w._process_chat(CHAT_ID, NOW, manual=True)
        assert len(llm.calls) == 1          # максимум 1 LLM-вызов на чат
        assert len(bot.calls) == 1          # и 1 отправка
        assert bot.calls[0][0] == CHAT_ID


class TestTickFlow:
    @pytest.mark.asyncio
    async def test_tick_processes_store_chats(self, db, monkeypatch):
        """QND-NONDET §1: heartbeat создаёт пер-чатовое расписание (один draw
        на чат) и исполняет ТОЛЬКО наступившее событие."""
        _patch_time(monkeypatch)
        _hot_cache(monkeypatch, {"memory.nostalgia_enabled": True})
        await _add_user_msg(db, "тишина", ts=NOW - 30 * 3600)
        await _add_user_msg(db, "год назад был матч",
                            ts=NOW - 365 * 86400 + 3000)
        store = _FakeStore(chats=[CHAT_ID, -1002222])
        bot = _FakeBot()
        w = _worker(db, monkeypatch=monkeypatch, store=store, bot=bot)
        stats = await w._run(manual=False)
        assert stats["chats"] == 2
        # Наступивших событий ещё нет — смысловой проверки не было.
        assert stats["sent"] == 0 and bot.calls == []
        cur = await db.db.execute(
            "SELECT chat_id FROM semantic_schedule WHERE mechanism = ?",
            ("nostalgia",))
        assert {int(r["chat_id"]) for r in await cur.fetchall()} == {
            CHAT_ID, -1002222}
        # Срок первого чата наступил → ровно одно исполнение и одна отправка.
        await db.db.execute(
            "UPDATE semantic_schedule SET next_due_ts = ? WHERE chat_id = ? "
            "AND mechanism = ?", (NOW - 60, CHAT_ID, "nostalgia"))
        await db.db.commit()
        stats = await w._run(manual=False)
        assert stats["sent"] == 1           # второй чат пуст — кандидатов нет
        assert len(bot.calls) == 1


class TestAsap5W1SourceDecline:
    """ASAP5 W1 (source-2026-10-26 §1-§6) + P0 REWORK W1 (source-2026-10-27
    NOST-01): инцидент «не та история». Пул: репост внешней новости
    (is_forward, forward_source) + посторонняя реплика участника.

    Отказ ДО публикации теперь типизированным вердиктом того же вызова
    (NOST-01): ровно UNCHANGED — бот молчит, дневной лимит не тратится,
    объяснение отказа в чат не уходит. Семантический страж по фразам
    удалён из runtime (не существует); проза-самоотказ как «контент» не
    является рабочей формой — канон требует вердикт."""

    async def _incident_pool(self, db) -> None:
        # «тишина» за окном сценария + год-назад пул: репост новости и
        # посторонняя реплика участника — ОДИН сегмент (тот же календарный
        # день годовщины, гэп < 30 минут — детерминированный календарный ts
        # через _yb_ts)
        await _add_user_msg(db, "в чате тишина", ts=NOW - 30 * 3600)
        await db.save_smart_message(
            USER_ID, CHAT_ID, "Вера Косачева умерла за 300 метров до финиша",
            None, _yb_ts(3000), "text", "Вася",
            is_forward=True, forward_source="Спорт-Новости")
        await _add_user_msg(db, "а я тогда писал про тромбы, жесть",
                            ts=_yb_ts(3600))

    @pytest.mark.asyncio
    async def test_incident_shape_declined_not_posted(self, db, monkeypatch):
        """РЕПРО ИНЦИДЕНТА (NOST-16: свойство результата, не фраза): память
        инцидентной формы (репост + посторонняя реплика); модель отказывается
        типизированным вердиктом UNCHANGED → в чат не уходит НИЧЕГО, включая
        объяснение отказа; дневной лимит не тратится."""
        _patch_time(monkeypatch)
        await self._incident_pool(db)
        bot = _FakeBot()
        w = _worker(db, _FakeLLM("UNCHANGED"), monkeypatch=monkeypatch,
                    bot=bot)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert bot.calls == []              # НИЧЕГО не опубликовано
        assert out["sent"] == 0
        rows = await _log_rows(db)
        assert not [r for r in rows if r["status"] == "sent"]
        skip = [r for r in rows if r["status"] == "skipped"]
        assert skip and \
            json.loads(skip[-1]["meta"])["reason"] == "unchanged"
        assert await _sent_count(db) == 0   # отказ не тратит дневной лимит

    @pytest.mark.asyncio
    async def test_say_verdict_posts_replica(self, db, monkeypatch):
        """NOST-01: SAY + вторая строка — содержательный ответ того же
        вызова; публикуется ТОЛЬКО реплика, маркера в чате нет."""
        _patch_time(monkeypatch)
        await self._incident_pool(db)
        bot = _FakeBot()
        w = _worker(db, _FakeLLM("SAY\nкстати, про тромбы помню, жесть была"),
                    monkeypatch=monkeypatch, bot=bot)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["sent"] == 1 and len(bot.calls) == 1
        assert bot.calls[0][1] == "кстати, про тромбы помню, жесть была"
        rows = await _log_rows(db)
        meta = json.loads(
            [r for r in rows if r["status"] == "sent"][0]["meta"])
        assert meta["protocol"] == "say"

    @pytest.mark.asyncio
    async def test_legacy_free_text_still_content(self, db, monkeypatch):
        """Обратная совместимость: ответ без вердикта (старые клиенты) —
        легаси-контент (публикуется); протокол в логе честный (legacy)."""
        _patch_time(monkeypatch)
        await self._incident_pool(db)
        bot = _FakeBot()
        w = _worker(db, _FakeLLM("кстати, год назад было весело"),
                    monkeypatch=monkeypatch, bot=bot)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["sent"] == 1 and bot.calls[0][1] == \
            "кстати, год назад было весело"
        rows = await _log_rows(db)
        meta = json.loads(
            [r for r in rows if r["status"] == "sent"][0]["meta"])
        assert meta["protocol"] == "legacy"

    @pytest.mark.asyncio
    async def test_unchanged_decline_still_works(self, db, monkeypatch):
        """Существующий отказ UNCHANGED сохранён (source §5): skip unchanged,
        без публикации."""
        _patch_time(monkeypatch)
        await self._incident_pool(db)
        bot = _FakeBot()
        w = _worker(db, _FakeLLM("UNCHANGED"), monkeypatch=monkeypatch,
                    bot=bot)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert bot.calls == [] and out["sent"] == 0
        rows = await _log_rows(db)
        skip = [r for r in rows if r["status"] == "skipped"]
        assert skip and \
            json.loads(skip[-1]["meta"])["reason"] == "unchanged"

    @pytest.mark.asyncio
    async def test_coherent_episode_posted_naturally(self, db, monkeypatch):
        """Связный эпизод (одна связанная история) — публикуется штатно
        (без цензуры/словесных стражей)."""
        _patch_time(monkeypatch)
        await _add_user_msg(db, "тишина", ts=NOW - 30 * 3600)
        await _add_user_msg(db, "год назад уронили торт у Васи",
                            ts=_yb_ts(2000))
        bot = _FakeBot()
        w = _worker(db, _FakeLLM(
            "SAY\nкстати, год назад торт у васи пол отвесил, до сих пор "
            "смешно"), monkeypatch=monkeypatch, bot=bot)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["sent"] == 1 and len(bot.calls) == 1
        rows = await _log_rows(db)
        meta = json.loads(
            [r for r in rows if r["status"] == "sent"][0]["meta"])
        assert meta["reason"] == "sent"

    @pytest.mark.asyncio
    async def test_forward_provenance_reaches_llm(self, db, monkeypatch):
        """ASAP5 W1 (source §6): provenance репоста («Переслано: источник»)
        доходит до user-блока LLM — модель различает репост и реплику
        участника (в одном сегменте-эпизоде)."""
        _patch_time(monkeypatch)
        await self._incident_pool(db)
        llm = _FakeLLM("UNCHANGED")
        w = _worker(db, llm, monkeypatch=monkeypatch)
        await w._process_chat(CHAT_ID, NOW, manual=True)
        assert len(llm.calls) == 1
        user_text = llm.calls[0][0][1]["content"]
        assert "Переслано: Спорт-Новости" in user_text
        # репост маркирован, обычная реплика участника — без лейбла
        news_line = [l for l in user_text.splitlines()
                     if "Косачева" in l][0]
        ordinary_line = [l for l in user_text.splitlines()
                         if "тромбы" in l][0]
        assert "| Переслано: Спорт-Новости]" in news_line
        assert "Переслано" not in ordinary_line
        assert ordinary_line.startswith("[Вася ")


class TestAsap5W1Delegation:
    """ASAP5 W1 (source §7): делегированный маршрут (единый Decision) —
    решение о публикации, происхождение кандидата и отказ Decision; второго
    пути отправки нет."""

    async def _pool(self, db) -> None:
        await _add_user_msg(db, "живая беседа", ts=NOW - 300)
        await _add_user_msg(db, "год назад был концерт",
                            ts=NOW - 365 * 86400 + 4000)

    @pytest.mark.asyncio
    async def test_delegate_sent_no_double_send(self, db, monkeypatch):
        """K1+K3 ON: кандидат уходит в единый Decision с происхождением
        (nostalgia:*), отправка логируется sent; legacy-отправки нет."""
        _patch_time(monkeypatch)
        await self._pool(db)
        monkeypatch.setattr(nw, "_intent_delegation_enabled", lambda: True)
        captured: dict = {}

        async def _spy(*, bot, chat_id, situation, candidates,
                       prepared_text=None, db=None, correlation_id=None,
                       writer_service=None, publish_guard=None):
            captured["text"] = prepared_text
            captured["ref"] = candidates[0].prepared_text_ref
            return {"status": "sent", "delivery_kind": "text"}

        from services import direct_chat_service as dcs
        monkeypatch.setattr(dcs, "handle_initiative", _spy)
        bot = _FakeBot()
        w = _worker(db, _FakeLLM("кстати, помню концерт"),
                    monkeypatch=monkeypatch, bot=bot)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["sent"] == 1
        assert len(captured) == 2           # ровно один вызов Decision
        assert captured["text"] == "кстати, помню концерт"
        assert captured["ref"].startswith("nostalgia:")   # origin не потерян
        assert bot.calls == []              # второго send-пути нет
        rows = await _log_rows(db)
        meta = json.loads(
            [r for r in rows if r["status"] == "sent"][0]["meta"])
        assert meta["path"] == "initiative"
        assert meta["candidate"] == "year_back"

    @pytest.mark.asyncio
    async def test_delegate_silent_declines_without_send(self, db,
                                                         monkeypatch):
        """Общий Decision отказался (silent) → skipped, бот молчит, без
        повторной отправки (fallback-контура нет)."""
        _patch_time(monkeypatch)
        await self._pool(db)
        monkeypatch.setattr(nw, "_intent_delegation_enabled", lambda: True)

        async def _spy(**kwargs):
            return {"status": "silent"}

        from services import direct_chat_service as dcs
        monkeypatch.setattr(dcs, "handle_initiative", _spy)
        bot = _FakeBot()
        w = _worker(db, _FakeLLM("кстати, помню концерт"),
                    monkeypatch=monkeypatch, bot=bot)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["sent"] == 0 and out["errors"] == 0
        assert bot.calls == []
        rows = await _log_rows(db)
        skip = [r for r in rows if r["status"] == "skipped"]
        assert skip and \
            json.loads(skip[-1]["meta"])["reason"] == "initiative_silent"

    @pytest.mark.asyncio
    async def test_delegate_error_no_legacy_fallback(self, db, monkeypatch):
        """Сбой единственного транспорта → честный error; legacy direct-send
        НЕ вызывается (второго пути отправки нет — T-5038)."""
        _patch_time(monkeypatch)
        await self._pool(db)
        monkeypatch.setattr(nw, "_intent_delegation_enabled", lambda: True)

        async def _spy(**kwargs):
            return {"status": "error"}

        from services import direct_chat_service as dcs
        monkeypatch.setattr(dcs, "handle_initiative", _spy)
        bot = _FakeBot()
        w = _worker(db, _FakeLLM("кстати, помню концерт"),
                    monkeypatch=monkeypatch, bot=bot)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert out["errors"] == 1 and out["sent"] == 0
        assert bot.calls == []

    @pytest.mark.asyncio
    async def test_unchanged_verdict_guards_delegated_path(self, db,
                                                           monkeypatch):
        """P0 REWORK W1 (NOST-01): отказ — типизированный вердикт UNCHANGED
        ДО делегирования: ни Decision, ни чат ничего не получают, объяснение
        отказа не публикуется."""
        _patch_time(monkeypatch)
        await self._pool(db)
        monkeypatch.setattr(nw, "_intent_delegation_enabled", lambda: True)
        calls: list = []

        async def _spy(**kwargs):
            calls.append(kwargs)
            return {"status": "sent"}

        from services import direct_chat_service as dcs
        monkeypatch.setattr(dcs, "handle_initiative", _spy)
        bot = _FakeBot()
        w = _worker(db, _FakeLLM("UNCHANGED"), monkeypatch=monkeypatch,
                    bot=bot)
        out = await w._process_chat(CHAT_ID, NOW, manual=True)
        assert calls == []                  # Decision не вызывался
        assert bot.calls == [] and out["sent"] == 0
        rows = await _log_rows(db)
        skip = [r for r in rows if r["status"] == "skipped"]
        assert skip and \
            json.loads(skip[-1]["meta"])["reason"] == "unchanged"
