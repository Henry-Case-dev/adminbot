"""VMQ `<Memory_Originals>` → Writer на composer/live-selection пути.

Дефект (независимое ревью VMQ TIME-04 r1, F1 HIGH): слой оригиналов
собирается `_build_rag_block` (`services/direct_chat_service.py:18449-18451`,
`18577-18578`), но composer-путь строит Writer-payload заново из
`rag_memory["rows"]` (`:13313`) и пересобирает `<RAG_Memory>` только из
фактов (`_materialize_selection`, `:5212-5225`) — оригиналы в Writer-payload
не попадали (`writer.rag_text_identical=false` 8/8).

Контракт (внешний, по финальному user-content):
  * composer ON: Writer user-content содержит `<Memory_Originals>` со строками
    оригиналов и ИХ реальными годами (год берётся из `sent_at` строки
    сообщения, а не из текущей даты);
  * composer ON: факты того же блока памяти не теряются;
  * composer OFF: прежний legacy-путь (оригиналы уже доставлялись) — сборка
    идёт без selection-материализатора.

TEST-LIFECYCLE: CONTRACT owner=VMQ-ONTO-01/vmq-mem Memory_Originals delivery.
R17: только синтетические сообщения/факты, никаких реальных переписок.
Сеть/LLM не вызываются.
"""
from __future__ import annotations

import datetime
from types import SimpleNamespace

import pytest

import services.direct_chat_service as dcs
from config.settings import settings as app_settings
from services import direct_context_composer as comp
from services.database import DatabaseService
from tests.test_direct_chat import FakeMemory, _make_service, _message, _user
from tests.test_ur_c_3_real_fts import BOT_UID, _force_budget, _row

pytestmark = [pytest.mark.asap3, pytest.mark.asap31, pytest.mark.asap32]

# `_seed_dense_year` (test_p0_memory_relevance_r1) живёт на этом чате/авторе.
CHAT = -9003001
AUTHOR = 138811255
AUTHOR_NAME = "Аня"
ORIGINAL_STEM = "моя декабрьская речь"
UNCOVERED_TEXT = "обсуждали погоду и планы на январь"
# Год берётся относительным: окно `author_window` — три ЗАВЕРШЁННЫХ года,
# поэтому прошлый год всегда внутри окна, а тест не протухает со временем.
YEAR_NOW = datetime.datetime.now(datetime.timezone.utc).year
ORIGINAL_YEAR = YEAR_NOW - 1
QUERY = f"что Аня говорила про манеру речи в {ORIGINAL_YEAR} году?"


async def _db(tmp_path, name: str) -> DatabaseService:
    db = DatabaseService(str(tmp_path / name))
    await db.initialize()
    return db


async def _seed_author_speech(db) -> None:
    """Речь автора прошлого (завершённого) года — `author_window` её находит."""
    base = int(datetime.datetime(
        ORIGINAL_YEAR, 12, 20, 12, 0, tzinfo=datetime.timezone.utc).timestamp())
    for index in range(3):
        await db.save_smart_message(
            user_id=AUTHOR, chat_id=CHAT,
            text=f"{ORIGINAL_STEM} {index}", reply_to_id=None,
            timestamp=base + index, media_type="text", author_name=AUTHOR_NAME,
            message_id=7000 + index)
    await db.db.commit()


async def _seed_uncovered_speech(db) -> None:
    """Речь автора того же года вне episode-спана (январь), не по теме запроса.

    `author_window` читает её по автору/периоду, а episode/lexical-слой её не
    находит (нет общих основ и другой временной кластер)."""
    ts = int(datetime.datetime(
        ORIGINAL_YEAR, 1, 5, 9, 0, tzinfo=datetime.timezone.utc).timestamp())
    await db.save_smart_message(
        user_id=AUTHOR, chat_id=CHAT, text=UNCOVERED_TEXT, reply_to_id=None,
        timestamp=ts, media_type="text", author_name=AUTHOR_NAME,
        message_id=6900)
    await db.db.commit()


async def _seed_gap_noise(db) -> None:
    """Посторонние сообщения между январской и декабрьской речью автора.

    Без них `get_messages_around` тянет январскую строку в episode-спан как
    соседа; с ними январская речь остаётся ВНЕ покрытия episode-слоя (и
    доставляется только слоем оригиналов)."""
    base = int(datetime.datetime(
        ORIGINAL_YEAR, 6, 1, 12, 0,
        tzinfo=datetime.timezone.utc).timestamp())
    for index in range(5):
        await db.save_smart_message(
            user_id=777, chat_id=CHAT, text=f"посторонняя болтовня {index}",
            reply_to_id=None, timestamp=base + index, media_type="text",
            author_name="Борис", message_id=6800 + index)
    await db.db.commit()


async def _seed_fact(db) -> str:
    fact_text = "Аня любит манеру речи и старые формулировки"
    ts = int(datetime.datetime(
        ORIGINAL_YEAR, 11, 10, 9, 0, tzinfo=datetime.timezone.utc).timestamp())
    await db.insert_graph_fact(
        CHAT, fact_text, "chat_history", None,
        subject_ref_id=AUTHOR, target_user=AUTHOR_NAME,
        speaker_author_id=AUTHOR, tg_message_id=7100, message_timestamp=ts)
    await db.db.commit()
    return fact_text


def _window():
    """Свежее окно: реальный архив старше, окно к нему не относится."""
    return [
        _row(i, text=f"свежая болтовня {i}", uid=30 + i,
             ts=1_780_000_000 + i, tg=900 + i)
        for i in range(3)
    ]


def _service(db):
    return _make_service(
        memory=FakeMemory(window=_window()), db=db, bot_id=BOT_UID)


def _msg(message_id: int = 6000):
    return _message(
        text=QUERY, message_id=message_id,
        user=_user(user_id=AUTHOR, first_name=AUTHOR_NAME, last_name="",
                   username="anya"))


def _originals_block(payload: str) -> str:
    """Тело слоя `<Memory_Originals>…</Memory_Originals>` ("" — слоя нет)."""
    start = payload.find("<Memory_Originals>")
    if start < 0:
        return ""
    end = payload.find("</Memory_Originals>", start)
    if end < 0:
        return ""
    return payload[start:end + len("</Memory_Originals>")]


def _originals_line(payload: str, *, needle: str = "") -> str:
    """Строка слоя оригиналов по маркеру ("" — слоя/строки нет)."""
    marker = needle or ORIGINAL_STEM
    for line in _originals_block(payload).splitlines():
        if marker in line:
            return line
    return ""


@pytest.mark.asyncio
async def test_composer_payload_delivers_originals_with_real_year(
        tmp_path, monkeypatch):
    """CONTRACT: оригиналы доходят до Writer с годом из sent_at строки.

    Доставляемая часть слоя — речь, которой нет в episode-слое (январская
    реплика); покрытые им декабрьские строки не дублируются (F1 r1)."""
    db = await _db(tmp_path, "originals_live.db")
    try:
        await _seed_author_speech(db)
        await _seed_gap_noise(db)
        await _seed_uncovered_speech(db)
        svc = _service(db)
        _force_budget(monkeypatch, svc, 60_000)
        assert comp.composer_on() is True
        seen = {"allocate": 0}
        real_allocate = comp.allocate_selection

        def _allocate(*args, **kwargs):
            seen["allocate"] += 1
            return real_allocate(*args, **kwargs)

        monkeypatch.setattr(comp, "allocate_selection", _allocate)

        blocks = await svc._build_user_content(
            CHAT, _msg(), AUTHOR_NAME, target_user_id=AUTHOR)
        payload = "\n".join(str(block) for block in blocks or ())

        assert seen["allocate"] >= 1, "это composer/live-selection путь"
        # F2 r1: ровно один блок памяти и один слой оригиналов (без дублей).
        assert payload.count("<RAG_Memory>") == 1, payload[:2000]
        assert payload.count("<Memory_Originals>") == 1, payload[:2000]
        originals = _originals_block(payload)
        assert UNCOVERED_TEXT in originals, originals[:2000]
        assert ORIGINAL_STEM not in originals, originals[:2000]
        line = _originals_line(payload, needle=UNCOVERED_TEXT)
        assert line, originals[:2000]
        assert f"{ORIGINAL_YEAR}" in line, (
            f"год оригинала обязан быть из sent_at, а не текущий: {line!r}")
        assert str(YEAR_NOW) not in line, (
            f"текущий год не должен подменять дату оригинала: {line!r}")
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_composer_payload_keeps_facts_next_to_originals(
        tmp_path, monkeypatch):
    """CONTRACT: доставка оригиналов не вытесняет факты того же блока."""
    db = await _db(tmp_path, "originals_facts.db")
    try:
        await _seed_author_speech(db)
        await _seed_gap_noise(db)
        await _seed_uncovered_speech(db)
        await _seed_fact(db)
        svc = _service(db)
        _force_budget(monkeypatch, svc, 60_000)

        blocks = await svc._build_user_content(
            CHAT, _msg(6001), AUTHOR_NAME, target_user_id=AUTHOR)
        payload = "\n".join(str(block) for block in blocks or ())

        # F2 r1: кратность блоков — один `<RAG_Memory>` и один слой оригиналов.
        assert payload.count("<RAG_Memory>") == 1, payload[:2000]
        assert payload.count("<Memory_Originals>") == 1, payload[:2000]
        assert _originals_line(payload, needle=UNCOVERED_TEXT), payload[:2000]
        assert "старые формулировки" in payload, (
            "факт того же среза обязан остаться в блоке памяти")
        # Оригиналы и факты — ОДИН `<RAG_Memory>`; оригиналы перед фактами,
        # как в сборке блока до selection.
        rag = payload[payload.index("<RAG_Memory>"):payload.index(
            "</RAG_Memory>")]
        assert "<Memory_Originals>" in rag, rag[:2000]
        assert "старые формулировки" in rag, rag[:2000]
        assert rag.index("<Memory_Originals>") < rag.index(
            "старые формулировки"), rag[:2000]
        # F1 r1: покрытая episode-слоем речь в оригиналы не продублирована.
        assert ORIGINAL_STEM not in rag, rag[:2000]
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_composer_off_keeps_legacy_delivery_without_selection(
        tmp_path, monkeypatch):
    """CONTRACT-паритет: composer OFF — legacy-путь, selection не исполняется."""
    db = await _db(tmp_path, "originals_legacy.db")
    try:
        await _seed_author_speech(db)
        await _seed_fact(db)
        svc = _service(db)
        _force_budget(monkeypatch, svc, 60_000)
        monkeypatch.setattr(
            type(app_settings), "DIRECT_CONTEXT_COMPOSER_ENABLED", False)
        assert comp.composer_on() is False
        seen = {"allocate": 0}
        real_allocate = comp.allocate_selection

        def _allocate(*args, **kwargs):
            seen["allocate"] += 1
            return real_allocate(*args, **kwargs)

        monkeypatch.setattr(comp, "allocate_selection", _allocate)

        blocks = await svc._build_user_content(
            CHAT, _msg(6002), AUTHOR_NAME, target_user_id=AUTHOR)
        payload = "\n".join(str(block) for block in blocks or ())

        assert seen["allocate"] == 0, "legacy-путь не идёт через selection"
        assert "<Memory_Originals>" in payload, payload[:2000]
        assert _originals_line(payload), payload[:2000]
        assert "старые формулировки" in payload, payload[:2000]
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_originals_layer_absent_when_no_author_window_rows(
        tmp_path, monkeypatch):
    """Негативный контроль: без оригиналов слой не рисуется (не выдумываем)."""
    db = await _db(tmp_path, "originals_empty.db")
    try:
        svc = _service(db)
        _force_budget(monkeypatch, svc, 60_000)
        blocks = await svc._build_user_content(
            CHAT, _msg(6003), AUTHOR_NAME, target_user_id=AUTHOR)
        payload = "\n".join(str(block) for block in blocks or ())
        assert "<Memory_Originals>" not in payload, payload[:2000]
        assert ORIGINAL_STEM not in payload
    finally:
        await db.close()


# ── F1 r1: один дословный слой на сообщение (БЕЗ подмены episode-слоя) ──────


@pytest.mark.asyncio
async def test_no_duplicate_when_episode_layer_covers_author_speech(
        tmp_path, monkeypatch):
    """F1 CONTRACT: на реальном episode-слое каждое сообщение входит ОДИН раз.

    База/кандидат до фикса: `Old_Episode` 3 + `<Memory_Originals>` 3 = 6
    вхождений одного и того же текста. GREEN: 3 (слой отдаёт episode, а
    оригиналы не повторяют уже доставленное)."""
    db = await _db(tmp_path, "originals_dedup_full.db")
    try:
        await _seed_author_speech(db)
        svc = _service(db)
        _force_budget(monkeypatch, svc, 60_000)   # episode-слой реальный
        blocks = await svc._build_user_content(
            CHAT, _msg(6010), AUTHOR_NAME, target_user_id=AUTHOR)
        payload = "\n".join(str(block) for block in blocks or ())

        assert payload.count(ORIGINAL_STEM) == 3, payload[:2500]
        for index in range(3):
            assert payload.count(f"{ORIGINAL_STEM} {index}") == 1, (
                payload[:2500])
        # Вхождение сохранил episode-слой; вторая копия в оригиналы не идёт.
        assert payload.count("<Memory_Originals>") == 0, payload[:2500]
        assert payload.count("<RAG_Memory>") == 0, payload[:2500]
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_uncovered_author_speech_delivered_once_by_originals(
        tmp_path, monkeypatch):
    """F1 CONTRACT: не покрытая episode-слоем речь доходит (и только раз).

    Январская реплика того же года не попадает в episode-спан (другой
    временной кластер, нет общих основ); её должен доставить слой оригиналов —
    с реальной датой и без второй копии декабрьских реплик."""
    db = await _db(tmp_path, "originals_dedup_partial.db")
    try:
        await _seed_author_speech(db)
        await _seed_gap_noise(db)
        await _seed_uncovered_speech(db)
        svc = _service(db)
        _force_budget(monkeypatch, svc, 60_000)
        blocks = await svc._build_user_content(
            CHAT, _msg(6011), AUTHOR_NAME, target_user_id=AUTHOR)
        payload = "\n".join(str(block) for block in blocks or ())

        assert payload.count(ORIGINAL_STEM) == 3, payload[:2500]
        assert payload.count(UNCOVERED_TEXT) == 1, payload[:2500]
        assert payload.count("<Memory_Originals>") == 1, payload[:2500]
        assert payload.count("<RAG_Memory>") == 1, payload[:2500]
        originals = _originals_block(payload)
        assert UNCOVERED_TEXT in originals, originals[:2000]
        assert ORIGINAL_STEM not in originals, originals[:2000]
        assert str(ORIGINAL_YEAR) in originals, originals[:2000]
        assert str(YEAR_NOW) not in originals, originals[:2000]
    finally:
        await db.close()


def _plan(act: str = "research", scope: str = "auto"):
    return SimpleNamespace(
        memory_scope=scope, response_act=act,
        capabilities_needed=("chat_memory",), target_user_id=AUTHOR,
        target_message_id=None)


@pytest.mark.asyncio
async def test_plan_rescope_keeps_single_copy_of_verbatim_speech(
        tmp_path, monkeypatch):
    """F1/F3: plan-пересборка `<RAG_Memory>` не возвращает дубль episode-строк."""
    db = await _db(tmp_path, "originals_dedup_rescope.db")
    try:
        await _seed_author_speech(db)
        await _seed_gap_noise(db)
        await _seed_uncovered_speech(db)
        svc = _service(db)
        _force_budget(monkeypatch, svc, 60_000)
        rag_ctx: dict = {}
        blocks = await svc._build_user_content(
            CHAT, _msg(6012), AUTHOR_NAME, target_user_id=AUTHOR,
            out_rag_ctx=rag_ctx)
        assert rag_ctx, "plan-пересборке нужен контекст блока памяти"
        out = await svc._apply_plan_memory_scope(blocks, rag_ctx, _plan())
        payload = "\n".join(str(block) for block in out or ())

        assert payload.count(ORIGINAL_STEM) == 3, payload[:2500]
        assert payload.count(UNCOVERED_TEXT) == 1, payload[:2500]
        assert payload.count("<Memory_Originals>") == 1, payload[:2500]
        assert payload.count("<RAG_Memory>") == 1, payload[:2500]
    finally:
        await db.close()


def test_verbatim_dedup_key_prefers_tg_and_local_message_id():
    """Ключ дедупа: tg-id, иначе стабильный local `smart_messages.id`."""
    episode_rows = [{"tg_message_id": 11, "text": "реплика", "timestamp": 100}]
    originals = [
        {"tg_message_id": 11, "text": "реплика", "timestamp": 100},
        {"id": 20, "tg_message_id": None, "text": "без tg id", "timestamp": 200},
        {"id": 21, "tg_message_id": None, "text": "чужой текст", "timestamp": 300},
    ]
    keys = dcs._verbatim_keys(episode_rows) | dcs._verbatim_keys([
        {"id": 20, "tg_message_id": None, "text": "без tg id", "timestamp": 200}])
    kept = dcs._originals_excluding_keys(originals, keys)
    assert [row["text"] for row in kept] == ["чужой текст"], kept


def test_verbatim_dedup_does_not_merge_distinct_local_messages():
    """Одинаковые text+timestamp без tg-id у разных строк сохраняются обе."""
    episode_rows = [{"id": 31, "tg_message_id": None,
                     "text": "одинаковая реплика", "timestamp": 400}]
    originals = [
        {"id": 31, "tg_message_id": None,
         "text": "одинаковая реплика", "timestamp": 400},
        {"id": 32, "tg_message_id": None,
         "text": "одинаковая реплика", "timestamp": 400},
    ]
    kept = dcs._originals_excluding_keys(
        originals, dcs._verbatim_keys(episode_rows))
    assert [row["id"] for row in kept] == [32], kept


def test_verbatim_dedup_fails_open_without_stable_identity():
    """Без tg/local ID text+timestamp не блокирует потенциальную реплику."""
    row = {"tg_message_id": None, "text": "одинаковая реплика", "timestamp": 400}
    assert dcs._verbatim_message_key(row) is None
    assert dcs._originals_excluding_keys([row], dcs._verbatim_keys([row])) == [row]
