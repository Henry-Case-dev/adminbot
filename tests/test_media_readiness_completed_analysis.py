"""LIVE 2.58.292 — готовность медиа должна видеть ЗАВЕРШЁННЫЙ анализ.

Прод-факт (2026-12-02, тест-чат): фото tg:23, vision-джоба `2a149a9b…`
завершилась 19:39:55, но интерактивная готовность в 19:40:10 отдала
`analysis=pending reason=vision_queued` и создала `vision.pending_intent`
`ce110a79…`, который остался `queued` после уже доставленного ответа.

Cause: worker завершил джобу через cross-asset reuse по `content_hash`
(`mca_vision.process_asset_job` → `find_reusable_analysis_by_content_hash`),
поэтому собственной `mca_media_analyses`-строки у нового актива нет. А
ожидающий потребитель держал снимок реестра, прочитанный ДО привязки хеша
(`content_hash` пуст), и `resolve_ready_for_asset` не мог найти
переиспользованную строку ни по активу, ни по содержимому. Тот же дефект не
давал resume-sweep'у увидеть завершение: он строит актив из payload без
`content_hash`.

Контракт: готовность читает ТУ ЖЕ авторитетную строку, что записал worker
(по активу → по `content_hash`, с перечитыванием хеша из реестра), а
отложенное намерение закрывается терминально, когда ход-владелец завершился.

Границы: без Telegram, без сети, без LLM; контролируемые durable-строки.

TEST-LIFECYCLE: REGRESSION owner=LIVE-2.58.292-MEDIA-READINESS-RACE
(prod turn 2026-12-02, asset 32908a0c…, job ce110a79…).
"""
from __future__ import annotations

import asyncio
import time
from contextlib import contextmanager

import pytest
import pytest_asyncio

from config.settings import settings
from services import hot_config as hot
from services import mca_vision
from services import media_readiness as mr
from services.database import DatabaseService
from services.task_supervisor import TaskJobStore

pytestmark = [pytest.mark.asap3]

CHAT = -1009100001
USER_ID = 4242
NOW = int(time.time())

HASH_A = "a" * 64
HASH_REUSED = HASH_A


@contextmanager
def patched_settings(**kw):
    saved = {k: getattr(settings, k) for k in kw}
    for key, value in kw.items():
        object.__setattr__(settings, key, value)
    try:
        yield
    finally:
        for key, value in saved.items():
            object.__setattr__(settings, key, value)


@pytest.fixture(autouse=True)
def _vision_enabled():
    mca_vision.reset_capability_cache()
    mca_vision.reset_route_param_memo()
    hot.set_config_cache(None)
    with patched_settings(VISION_ENABLED=True):
        yield
    mca_vision.reset_capability_cache()
    mca_vision.reset_route_param_memo()
    hot.set_config_cache(None)


@pytest_asyncio.fixture
async def db(tmp_path):
    service = DatabaseService(str(tmp_path / "readiness-completed.db"))
    await service.initialize()
    yield service
    try:
        await service.close()
    except Exception:
        pass


# ── обвязка durable-строк ───────────────────────────────────────────────────

async def _add_message(db, tg_id: int, *, chat_id: int = CHAT,
                       text: str = "", media_type: str = "text",
                       caption: str = ""):
    cursor = await db.db.execute(
        "INSERT INTO smart_messages (user_id, chat_id, text, reply_to_id, "
        "timestamp, sent_at, media_type, caption, author_name, is_forward, "
        "tg_message_id, media_group_id) VALUES (?,?,?,?,?,?,?,?,?,0,?,?)",
        (USER_ID, int(chat_id), text, None, NOW, NOW, media_type,
         caption or "", "Сергей", int(tg_id), None))
    await db.db.commit()
    return int(cursor.lastrowid)


async def _add_image(db, tg_id: int, *, chat_id: int = CHAT, serial: int = 1,
                     content_hash: str = ""):
    asset_id = mca_vision.make_asset_id(chat_id, tg_id, f"uniq_{serial}",
                                        "default")
    await db.upsert_media_asset({
        "asset_id": asset_id, "chat_id": int(chat_id),
        "tg_message_id": int(tg_id), "asset_kind": "photo",
        "file_id": f"fid_{serial}", "file_unique_id": f"uniq_{serial}",
        "size_variant": "default", "mime": "image/jpeg",
        "byte_size": 1234, "width": 800, "height": 600,
        "media_group_id": None, "revision": 1})
    if content_hash:
        await db.set_media_asset_content_hash(asset_id, content_hash)
    return asset_id


async def _record(db, asset_id: str, *, chat_id: int = CHAT,
                  status: str = "ready", text: str = "",
                  description: str = "скриншот"):
    analysis_id = await db.record_media_analysis({
        "asset_id": asset_id,
        "access_scope": mca_vision.access_scope_for(chat_id),
        "analysis_schema_version": mca_vision.ANALYSIS_SCHEMA_VERSION,
        "analyzer_provider": "dedicated", "analyzer_model": "test-vlm",
        "analyzer_config_revision": "cfg1",
        "prompt_version": mca_vision.PROMPT_VERSION,
        "quality_profile": mca_vision.QUALITY_PROFILE_DEFAULT,
        "status": status, "config_revision": "cfg1", "revision": 1})
    if status != "running":
        await db.finish_media_analysis(
            analysis_id, expected_revision=1, status=status,
            ocr_blocks=([{"text": text, "channel": "untrusted_data"}]
                        if text else None),
            visual_description=description or None)
    return analysis_id


async def _job_row(db, job_id: str) -> dict | None:
    cur = await db.db.execute(
        "SELECT * FROM task_jobs WHERE job_id=?", (str(job_id),))
    row = await cur.fetchone()
    return dict(row) if row is not None else None


async def _enqueue_vision_job(db, asset_id: str) -> str:
    store = TaskJobStore(db)
    return await store.enqueue(
        owner="vision.media", kind=mca_vision.VISION_JOB_KIND,
        coalesce_key=f"vision:asset:{asset_id}", payload="{}",
        max_attempts=1)


# ════════════════════════════════════════════════════════════════════════════
# 1. Завершённый worker'ом cross-asset reuse должен быть виден сразу.
# ════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_completed_hash_reuse_is_visible_to_stale_wait(db):
    """Снимок актива без `content_hash` + завершённая джоба (reuse чужой
    ready-строки) → ожидание готовности НЕ должно упереться в pending.

    RED на 2.58.292: `resolve_ready_for_asset` доверял пустому хешу из
    снимка, переиспользованная строка не находилась, ожидание возвращало
    `pending/vision_queued` (ровно прод-лог 19:40:10)."""
    await _add_message(db, 1000, media_type="photo", caption="edit bg")
    asset_a = await _add_image(db, 1000, serial=1, content_hash=HASH_A)
    await _record(db, asset_a, status="ready", text="на фото кот")
    await _add_message(db, 1001, media_type="photo", caption="edit bg")
    asset_b = await _add_image(db, 1001, serial=2)      # хеш ещё не привязан

    stale_asset = {"asset_id": asset_b, "tg_message_id": 1001,
                   "asset_kind": "photo", "media_group_id": "",
                   "content_hash": ""}
    job_id = await _enqueue_vision_job(db, asset_b)

    # worker: привязал хеш и завершил джобу переиспользованием строки A;
    # собственной analysis-строки у B НЕТ (как в проде).
    await db.set_media_asset_content_hash(asset_b, HASH_REUSED)
    assert await TaskJobStore(db).finish(job_id, status="completed") is True
    assert await mca_vision.latest_asset_analysis(
        db, asset_b, mca_vision.access_scope_for(CHAT)) is None

    waited = await mca_vision.await_asset_ready(
        db, stale_asset, chat_id=CHAT, wait_seconds=0.0)
    assert waited["status"] == "ready"
    analysis = mca_vision.analysis_from_row(waited["analysis"])
    assert any("на фото кот" in str((b or {}).get("text") or "")
               for b in (analysis.ocr_blocks or ()))


@pytest.mark.asyncio
async def test_readiness_returns_ready_when_worker_finishes_during_wait(db):
    """Точный прод-порядок: готовность стартовала со снимком без хеша, worker
    завершил reuse ПОСЛЕ старта ожидания — ход получает ready, а не pending."""
    await _add_message(db, 2000, media_type="photo", caption="edit bg")
    asset_a = await _add_image(db, 2000, serial=11, content_hash=HASH_A)
    await _record(db, asset_a, status="ready", text="фон синий")
    await _add_message(db, 2001, media_type="photo", caption="edit bg")
    asset_b = await _add_image(db, 2001, serial=12)

    task = asyncio.create_task(mr.prepare_media_evidence(
        db, chat_id=CHAT, message_id=2001, caption="edit bg",
        query="сделай фон синим", consumer="direct", wait_seconds=1.0))

    store = TaskJobStore(db)
    job_id = ""
    for _ in range(400):
        rows = [j for j in await store.active()
                if j.get("coalesce_key") == f"vision:asset:{asset_b}"]
        if rows:
            job_id = str(rows[0]["job_id"])
            break
        await asyncio.sleep(0.005)
    assert job_id, "prepare_asset должен поставить durable-джобу"

    await db.set_media_asset_content_hash(asset_b, HASH_REUSED)
    assert await store.finish(job_id, status="completed") is True

    readiness = await asyncio.wait_for(task, timeout=4.0)
    assert readiness is not None
    assert readiness.ready is True
    assert readiness.analysis_status == mr.ANALYSIS_READY
    assert "фон синий" in readiness.evidence_block()


# ════════════════════════════════════════════════════════════════════════════
# 2. Отложенный запрос возобновляется завершением worker'а (не «через 5 мин»).
# ════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_deferred_resumes_on_completion_via_reuse(db):
    """Pending → defer; worker завершил reuse → первый же sweep возобновляет и
    закрывает намерение (completed), без ожидания TTL/5 минут.

    RED на 2.58.292: sweep строил актив из payload без `content_hash` и вечно
    видел `missing` — намерение оставалось queued (прод `ce110a79…`)."""
    await _add_message(db, 3000, media_type="photo", caption="edit bg")
    asset_a = await _add_image(db, 3000, serial=21, content_hash=HASH_A)
    await _record(db, asset_a, status="ready", text="фон зелёный")
    await _add_message(db, 3001, media_type="photo", caption="edit bg")
    asset_b = await _add_image(db, 3001, serial=22)      # хеш не привязан

    readiness = await mr.prepare_media_evidence(
        db, chat_id=CHAT, message_id=3001, caption="edit bg",
        query="сделай фон синим", consumer="direct", wait_seconds=0.0)
    assert readiness.pending is True

    deferred = await mr.defer_until_ready(
        db, readiness, consumer="direct", message_id=3001,
        query="сделай фон синим", notify=False)
    assert deferred.get("job_id")

    # worker завершает ту же джобу переиспользованием ready-строки A.
    await db.set_media_asset_content_hash(asset_b, HASH_REUSED)
    jobs = [j for j in await TaskJobStore(db).active()
            if j.get("coalesce_key") == f"vision:asset:{asset_b}"]
    assert jobs, "активная vision-джоба должна существовать"
    assert await TaskJobStore(db).finish(
        str(jobs[0]["job_id"]), status="completed") is True

    calls: list = []

    async def _resume(intent, states):
        calls.append((intent, states))
        return True

    summary = await mr.resume_deferred_requests(db, chat_id=CHAT,
                                                resume=_resume)
    assert summary["resumed"] == 1
    assert len(calls) == 1
    assert all(state.ready for state in calls[0][1])
    # намерение закрыто терминально (после доставки), а не висит queued
    intent_row = await _job_row(db, deferred["job_id"])
    assert intent_row["status"] == "completed"
    # ready получен из переиспользованной строки A, своей строки у B нет
    assert await mca_vision.latest_asset_analysis(
        db, asset_b, mca_vision.access_scope_for(CHAT)) is None


# ════════════════════════════════════════════════════════════════════════════
# 3. Ход-владелец закрывает своё отложенное намерение (без orphan до TTL).
# ════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_completed_analysis_row_makes_readiness_true(db):
    """Авторитетная завершённая строка анализа (status='ready') — то, что
    делает готовность истинной; никакого pending/deferral при ней быть не
    должно."""
    await _add_message(db, 4000, media_type="photo", caption="что тут?")
    asset_id = await _add_image(db, 4000, serial=31, content_hash=HASH_A)
    await _record(db, asset_id, status="ready", text="строка 42")

    state = await mr.assess_asset(
        db, chat_id=CHAT,
        asset={"asset_id": asset_id, "tg_message_id": 4000,
               "asset_kind": "photo"})
    assert state.ready is True
    assert any("строка 42" in str(block.get("text"))
               for block in state.ocr_blocks)

    readiness = await mr.prepare_media_evidence(
        db, chat_id=CHAT, message_id=4000, caption="что тут?",
        query="что тут?", consumer="direct", wait_seconds=0.0)
    assert readiness.ready is True
    assert readiness.deferred_intent_id == ""


@pytest.mark.asyncio
async def test_close_deferred_intent_is_terminal_and_cas(db):
    """Закрытие отложенного намерения ходом: честный терминальный статус,
    повтор — no-op, sweep его больше не рассматривает."""
    await _add_message(db, 5000, media_type="photo", caption="edit bg")
    asset_id = await _add_image(db, 5000, serial=41)
    await _record(db, asset_id, status="running")

    readiness = await mr.prepare_media_evidence(
        db, chat_id=CHAT, message_id=5000, caption="edit bg",
        query="edit bg", consumer="direct", wait_seconds=0.0,
        enqueue=False)
    assert readiness.pending is True
    deferred = await mr.defer_until_ready(
        db, readiness, consumer="direct", message_id=5000,
        query="edit bg", notify=False)
    job_id = deferred["job_id"]

    assert await mr.close_deferred_intent(
        db, job_id, reason="stage_skipped") is True
    row = await _job_row(db, job_id)
    assert row["status"] == "cancelled"
    assert row["reason_code"] == "stage_skipped"
    assert row["finished_at"]
    # CAS: второй раз ничего не перезаписывает
    assert await mr.close_deferred_intent(db, job_id) is False

    async def _resume(intent, states):
        return True

    summary = await mr.resume_deferred_requests(db, chat_id=CHAT,
                                                resume=_resume)
    assert summary == {"resumed": 0, "terminal": 0, "waiting": 0, "failed": 0}
