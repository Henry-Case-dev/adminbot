"""SYS-VISION-SWEEP-TIMEOUT-01 — progress/resume/single-flight/bounded sweep.

Regression owner: системный чекап §2 (фоновое обслуживание Vision не
укладывается в `VISION_SWEEP_STAGE_TIMEOUT_SECONDS`, особенно восстановление
потерянных задач).

Проверяется фактическое поведение существующих механизмов `task_jobs` /
`media_readiness.watchdog_sweep` / `VisionMediaWorker._recover_stale`:
  * прерванный (отменённый) проход сохраняет durable-прогресс: уже
    восстановленные задачи не дублируются, осиротевшие `interrupted`-
    задачи возобновляются следующим проходом;
  * внутренний бюджет времени возвращает partial-результат до внешнего
    таймаута стадии и продолжает работу без повторной обработки;
  * одновременные запуски sweep'а не пересекаются (single-flight), а CAS по
    `fencing_token` исключает двойное восстановление одной задачи;
  * живой vision-воркер не даёт объявлять ожидающие `queued`-задачи
    потерянными (rate-limit/breaker/слоты) и сжигать их попытки;
  * терминальный исход атомарно закрывает analysis-строки; `delivery_unknown`
    не возобновляется;
  * populated-очередь под фоновой записью в БД восстанавливается полностью
    без дублей и без порчи чужого job'а.

TEST-LIFECYCLE: REGRESSION/CONTRACT owner=SYS-VISION-SWEEP-TIMEOUT-01
"""
from __future__ import annotations

import asyncio
import json
import time

import pytest
import pytest_asyncio

from services import mca_events as me
from services import mca_vision
from services import media_readiness as mr
from services.database import DatabaseService
from services.task_supervisor import TaskJobStore

CHAT = -1009100001


@pytest.fixture(autouse=True)
def _reset_state(monkeypatch, tmp_path):
    monkeypatch.setenv("MCA_TELEMETRY_SPOOL_PATH", str(tmp_path / "spool.jsonl"))
    me.reset_pending()
    yield
    me.reset_pending()


async def _db(tmp_path, name="sys-vision-sweep.db"):
    d = DatabaseService(str(tmp_path / name))
    await d.initialize()
    return d


@pytest_asyncio.fixture
async def db(tmp_path):
    d = await _db(tmp_path)
    yield d
    try:
        await d.close()
    except Exception:
        pass


async def _asset(db, asset_id: str, *, chat_id: int = CHAT) -> str:
    await db.upsert_media_asset({
        "asset_id": asset_id, "chat_id": int(chat_id),
        "tg_message_id": 9000, "asset_kind": "photo",
        "file_id": f"fid_{asset_id}", "file_unique_id": f"uniq_{asset_id}",
        "size_variant": "default", "mime": "image/jpeg",
        "byte_size": 1024, "width": 640, "height": 480,
        "media_group_id": None, "revision": 1})
    return asset_id


async def _running_analysis(db, asset_id: str, *, chat_id: int = CHAT) -> int:
    return await db.record_media_analysis({
        "asset_id": asset_id,
        "access_scope": mca_vision.access_scope_for(chat_id),
        "analysis_schema_version": mca_vision.ANALYSIS_SCHEMA_VERSION,
        "analyzer_provider": "dedicated", "analyzer_model": "test-vlm",
        "analyzer_config_revision": "cfg1",
        "prompt_version": mca_vision.PROMPT_VERSION,
        "quality_profile": mca_vision.QUALITY_PROFILE_DEFAULT,
        "status": "running", "config_revision": "cfg1", "revision": 1})


async def _job(store: TaskJobStore, *, asset_id: str, status: str = "running",
               attempt: int = 1, max_attempts: int = 4,
               heartbeat_age: int = 9000, updated_age: int = 0,
               heartbeat_fresh: int | None = None,
               reason_code: str | None = None,
               deadline_in: int | None = None,
               next_retry_in: int | None = None,
               chat_id: int = CHAT, job_id: str | None = None) -> str:
    jid = await store.enqueue(
        owner="vision.media", kind=mca_vision.VISION_JOB_KIND,
        coalesce_key=f"vision:asset:{asset_id}:{job_id or ''}",
        payload=mca_vision._vision_payload(
            asset_id=asset_id, chat_id=chat_id, tg_message_id=9000,
            file_id=f"fid_{asset_id}", media_group_id="", priority="auto",
            user_id=42),
        max_attempts=max_attempts, job_id=job_id,
        deadline_at=(int(time.time()) + deadline_in)
        if deadline_in is not None else None)
    if status == "running":
        assert await store.mark_running(jid) is True
    now = int(time.time())
    hb = now - (heartbeat_fresh if heartbeat_fresh is not None
                else heartbeat_age)
    next_retry = (now + next_retry_in) if next_retry_in is not None else None
    await store._db.db.execute(
        "UPDATE task_jobs SET status=?, attempt=?, heartbeat_at=?, "
        "updated_at=?, reason_code=?, next_retry_at=? WHERE job_id=?",
        (status, int(attempt), hb, now - int(updated_age), reason_code,
         next_retry, str(jid)))
    await store._db.db.commit()
    return jid


async def _rows(store: TaskJobStore, jids):
    return [await store.get(j) for j in jids]


@pytest.mark.asyncio
async def test_interrupted_progress_resumes_after_cancellation(db, monkeypatch):
    """Отмена после lease-revocation не теряет потерянные задачи: следующий
    проход возобновляет оставшиеся `interrupted`, уже восстановленные не
    трогает повторно (attempt/fencing не растут дважды)."""
    store = TaskJobStore(db)
    jids = [await _job(store, asset_id=f"asset-{i}", job_id=f"lost-{i}")
            for i in range(3)]
    before = {r["job_id"]: r for r in await _rows(store, jids)}

    real_recover = mr.recover_job
    calls = {"n": 0}

    async def cancel_on_second(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise asyncio.CancelledError
        return await real_recover(*args, **kwargs)

    monkeypatch.setattr(mr, "recover_job", cancel_on_second)
    with pytest.raises(asyncio.CancelledError):
        await mr.watchdog_sweep(db, store=store, time_budget_seconds=10)

    mid = await _rows(store, jids)
    assert [r["status"] for r in mid].count("queued") == 1
    assert [r["status"] for r in mid].count("interrupted") == 2

    monkeypatch.setattr(mr, "recover_job", real_recover)
    summary = await mr.watchdog_sweep(db, store=store, time_budget_seconds=10)
    assert summary["partial"] is False
    assert summary["stranded"] == 2
    assert summary["requeued"] == 2
    assert summary["actions"]
    final = await _rows(store, jids)
    for row, jid in zip(final, jids):
        assert row["status"] == "queued"
        assert int(row["attempt"]) == 2                 # ровно одна recovery
        assert int(row["fencing_token"]) == int(
            before[jid]["fencing_token"]) + 2           # revoke + requeue
        assert row["next_retry_at"] is not None
    active = await store.active()
    assert sorted(r["job_id"] for r in active) == sorted(jids)

    # Повторный проход — no-op: задачи уже в запланированном retry.
    again = await mr.watchdog_sweep(db, store=store, time_budget_seconds=10)
    assert again["requeued"] == 0
    assert not again["actions"]
    assert [int(r["attempt"]) for r in await _rows(store, jids)] == [2, 2, 2]


@pytest.mark.asyncio
async def test_watchdog_budget_partial_completion_and_continuation(db, monkeypatch):
    """Проход укладывается во внутренний бюджет: при исчерпании возвращает
    partial/deferred, сохраняет уже сделанное и продолжает с оставшихся."""
    store = TaskJobStore(db)
    count = 24
    jids = [await _job(store, asset_id=f"budget-{i}",
                       job_id=f"budget-job-{i}") for i in range(count)]

    real_recover = mr.recover_job

    async def slow_recover(*args, **kwargs):
        await asyncio.sleep(0.04)
        return await real_recover(*args, **kwargs)

    monkeypatch.setattr(mr, "recover_job", slow_recover)
    started = time.monotonic()
    first = await mr.watchdog_sweep(db, store=store,
                                    time_budget_seconds=0.34)
    elapsed = time.monotonic() - started
    assert elapsed < 1.0
    assert first["partial"] is True
    assert first["deferred"] > 0
    processed = first["requeued"]
    assert 0 < processed < count
    statuses = [r["status"] for r in await _rows(store, jids)]
    assert statuses.count("queued") == processed
    assert statuses.count("interrupted") == count - processed

    monkeypatch.setattr(mr, "recover_job", real_recover)
    total = processed
    for _ in range(6):
        step = await mr.watchdog_sweep(db, store=store,
                                       time_budget_seconds=10)
        total += step["requeued"]
        if total == count:
            break
    assert total == count
    final = await _rows(store, jids)
    assert all(r["status"] == "queued" for r in final)
    assert all(int(r["attempt"]) == 2 for r in final)   # без повторного recovery
    assert len(await store.active()) == count


@pytest.mark.asyncio
async def test_worker_recover_stage_returns_within_existing_timeout_and_resumes(
        db, monkeypatch):
    """`VisionMediaWorker._recover_stale` использует бюджет < существующего
    `VISION_SWEEP_STAGE_TIMEOUT_SECONDS`, не увеличивая таймаут, и продолжает
    восстановление следующим проходом."""
    store = TaskJobStore(db)
    count = 18
    jids = [await _job(store, asset_id=f"worker-{i}",
                       job_id=f"worker-job-{i}") for i in range(count)]
    real_recover = mr.recover_job

    async def slow_recover(*args, **kwargs):
        await asyncio.sleep(0.05)
        return await real_recover(*args, **kwargs)

    monkeypatch.setattr(mr, "recover_job", slow_recover)
    monkeypatch.setattr(mca_vision, "VISION_SWEEP_STAGE_TIMEOUT_SECONDS", 0.3)
    worker = mca_vision.VisionMediaWorker(db, None)
    worker._store = store
    started = time.monotonic()
    await asyncio.wait_for(worker._recover_stale(), timeout=0.5)
    elapsed = time.monotonic() - started
    assert elapsed < 0.5, elapsed
    statuses = [r["status"] for r in await _rows(store, jids)]
    assert statuses.count("interrupted") > 0
    assert statuses.count("queued") > 0

    monkeypatch.setattr(mr, "recover_job", real_recover)
    monkeypatch.setattr(mca_vision, "VISION_SWEEP_STAGE_TIMEOUT_SECONDS", 30.0)
    for _ in range(4):
        await worker._recover_stale()
        if all(r["status"] == "queued" for r in await _rows(store, jids)):
            break
    final = await _rows(store, jids)
    assert all(r["status"] == "queued" for r in final)
    assert all(int(r["attempt"]) == 2 for r in final)


@pytest.mark.asyncio
async def test_stranded_interrupted_recovers_and_terminal_closes_analysis(db):
    """Осиротевшая `interrupted`-задача (таймаут между recover_stale и
    recovery) возобновляется; исчерпание попыток атомарно закрывает
    analysis-строку без вечного `pending`."""
    store = TaskJobStore(db)
    asset_ok = await _asset(db, "asset-stranded")
    stranded = await _job(store, asset_id=asset_ok, status="interrupted",
                          attempt=1, reason_code="worker_lost",
                          job_id="stranded-1")
    summary = await mr.watchdog_sweep(db, store=store, time_budget_seconds=10)
    assert summary["stranded"] == 1
    assert summary["requeued"] == 1
    row = await store.get(stranded)
    assert row["status"] == "queued"
    assert int(row["attempt"]) == 2

    asset_term = await _asset(db, "asset-terminal")
    analysis_id = await _running_analysis(db, asset_term)
    terminal_job = await _job(
        store, asset_id=asset_term, status="running",
        attempt=mr.max_recoveries(), reason_code=None,
        job_id="terminal-1")
    await mr.watchdog_sweep(db, store=store, time_budget_seconds=10)
    trow = await store.get(terminal_job)
    assert trow["status"] == "failed"
    assert trow["reason_code"] == "worker_lost"
    arow = await db.get_media_analysis(analysis_id)
    assert arow["status"] == "failed"
    assert arow["error_reason"] == "worker_lost"


@pytest.mark.asyncio
async def test_delivery_unknown_interrupted_not_resumed_by_watchdog(db):
    store = TaskJobStore(db)
    jid = await _job(store, asset_id="asset-unknown", status="interrupted",
                     attempt=1, reason_code="delivery_unknown")
    before = await store.get(jid)
    summary = await mr.watchdog_sweep(db, store=store, time_budget_seconds=10)
    assert summary["requeued"] == 0
    after = await store.get(jid)
    assert after["status"] == "interrupted"
    assert after["reason_code"] == "delivery_unknown"
    assert int(after["fencing_token"]) == int(before["fencing_token"])


@pytest.mark.asyncio
async def test_queued_wait_does_not_burn_attempts_while_worker_alive(db):
    """Живой worker обслуживает rate-limit/breaker-очередь: старый queued не
    объявляется потерей владельца и не сжигает attempt. Без исполнителя
    прежнее восстановление сохраняется."""
    store = TaskJobStore(db)
    jid = await _job(store, asset_id="asset-queued", status="queued",
                     attempt=1, reason_code="vision_rate_limited",
                     updated_age=10_000)
    alive = await mr.watchdog_sweep(db, store=store, worker_alive=True,
                                    time_budget_seconds=10)
    row = await store.get(jid)
    assert row["status"] == "queued"
    assert int(row["attempt"]) == 1
    assert alive["requeued"] == 0 and alive["terminal"] == 0
    assert not alive["actions"]

    recovered = await mr.watchdog_sweep(db, store=store, worker_alive=False,
                                        time_budget_seconds=10)
    row = await store.get(jid)
    assert row["status"] == "queued"
    assert row["reason_code"] == "worker_lost"
    assert int(row["attempt"]) == 2
    assert row["next_retry_at"] is not None
    assert recovered["requeued"] == 1
    assert recovered["stalled"] == 1

    # Запланированный retry (даже с истёкшим deadline) не дёргается повторно
    # до наступления next_retry_at.
    retry_job = await _job(
        store, asset_id="asset-retry", status="queued", attempt=2,
        deadline_in=-120, next_retry_in=120, updated_age=10_000,
        reason_code="worker_lost", job_id="retry-1")
    quiet = await mr.watchdog_sweep(db, store=store, worker_alive=False,
                                    time_budget_seconds=10)
    retry_row = await store.get(retry_job)
    assert retry_row["status"] == "queued"
    assert int(retry_row["attempt"]) == 2
    assert quiet["stalled"] == 0
    assert quiet["actions"] == []


@pytest.mark.asyncio
async def test_concurrent_sweeps_singleflight_and_cas_no_duplicate(db):
    store = TaskJobStore(db)
    count = 5
    jids = [await _job(store, asset_id=f"conc-{i}",
                       job_id=f"conc-job-{i}") for i in range(count)]
    before = {r["job_id"]: r for r in await _rows(store, jids)}

    summaries = await asyncio.gather(
        mr.watchdog_sweep(db, store=store, time_budget_seconds=10),
        mr.watchdog_sweep(db, store=store, time_budget_seconds=10))
    skipped = [s for s in summaries if s.get("skipped") == "sweep_in_progress"]
    active = [s for s in summaries if s.get("skipped") != "sweep_in_progress"]
    assert len(skipped) == 1
    assert len(active) == 1
    assert active[0]["requeued"] == count
    after = await _rows(store, jids)
    for row, jid in zip(after, jids):
        assert row["status"] == "queued"
        assert int(row["attempt"]) == 2
        assert int(row["fencing_token"]) == int(
            before[jid]["fencing_token"]) + 2

    # Прямой конкурентный recover_job одной interrupted-задачи: CAS по
    # fencing_token допускает ровно одно восстановление.
    jid2 = await _job(store, asset_id="cas-job", status="running",
                      job_id="cas-1")
    lost = await store.recover_stale(
        stale_after_seconds=1, kinds=(mca_vision.VISION_JOB_KIND,))
    assert jid2 in lost
    row = await store.get(jid2)
    results = await asyncio.gather(
        mr.recover_job(db, store, dict(row), reason="worker_lost"),
        mr.recover_job(db, store, dict(row), reason="worker_lost"))
    assert sum(1 for r in results if r.get("action") == "requeued") == 1
    final = await store.get(jid2)
    assert final["status"] == "queued"
    assert int(final["attempt"]) == 2
    lost_left = [r for r in await _rows(store, jids)
                 if r["status"] == "interrupted"]
    assert not lost_left


@pytest.mark.asyncio
async def test_populated_queue_recovers_under_background_db_load(db):
    """Населённая очередь vision + фоновая запись в БД: maintenance-проход
    завершается, восстанавливает потерянные задачи без дублей, не трогает
    чужой running-job и не портит данные."""
    store = TaskJobStore(db)
    vision_jobs = []
    for i in range(30):
        asset_id = await _asset(db, f"pop-{i}")
        await _running_analysis(db, asset_id)
        vision_jobs.append(await _job(
            store, asset_id=asset_id, status="running", attempt=1,
            job_id=f"pop-job-{i}"))
    # Чужой job (другая подсистема) с живым heartbeat.
    foreign_id = await store.enqueue(
        owner="memory", kind="graphrag_rebuild",
        payload=json.dumps({"cursor": "c", "processed": 1}), max_attempts=3)
    await store.mark_running(foreign_id)
    foreign_before = await store.get(foreign_id)

    stop = {"stop": False}
    writes = {"n": 0}

    async def background_writer():
        while not stop["stop"]:
            await store.heartbeat(foreign_id)
            writes["n"] += 1
            await asyncio.sleep(0.005)

    writer = asyncio.create_task(background_writer())
    try:
        started = time.monotonic()
        summary = await mr.watchdog_sweep(db, store=store,
                                          time_budget_seconds=20)
        elapsed = time.monotonic() - started
    finally:
        stop["stop"] = True
        await writer
    assert writes["n"] > 0
    assert elapsed < 20.0
    assert summary["requeued"] == len(vision_jobs)
    assert summary["partial"] is False
    rows = await _rows(store, vision_jobs)
    assert all(r["status"] == "queued" and int(r["attempt"]) == 2
               for r in rows)
    assert len(await store.active()) == len(vision_jobs) + 1
    foreign_after = await store.get(foreign_id)
    assert foreign_after["status"] == "running"
    assert foreign_after["fencing_token"] == foreign_before["fencing_token"]
