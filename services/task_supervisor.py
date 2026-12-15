"""Раунд 10.27 (MCA Wave 0, `mca-01-tx-task-supervisor`) — TaskSupervisor.

In-process реестр фоновых задач + coalescing/singleflight + bounded-очередь
(ADR-1027-3 D5/D6, spec §4.5) **и** durable-персистенция в `task_jobs` (v14,
T-3740, ADR-1027-3 D5/D8/D10; рамка §1.1.1): восстановление после рестарта,
`heartbeat_at`/`attempt`/`status`/`reason_code`/`result_ref`/`generation`/
`fencing_token`. Запись/чтение — через общий write-механизм `mca-01`
(`DatabaseService.write_transaction`) и короткие SELECT'ы.

Контракт:
  * **Реестр:** каждая фоновая задача зарегистрирована с
    `task_id/owner/kind/deadline/result_ref/exception_handler`; handler
    гарантирует **видимый терминальный исход** (не `except: pass`).
  * **Coalescing/singleflight:** повторяющееся задание по одному
    `coalesce_key` (чат/версия) не запускается дважды — второй запрос
    получает тот же future/результат.
  * **Bounded-очередь:** при заполнении важное задание (durable-класс) не
    теряется молча, второстепенное объединяется/отклоняется **с причиной**
    (`queue_coalesced`/`queue_full`).

Kill-switch `MCA_TASK_SUPERVISOR_ENABLED` (default ON): OFF → задачи
выполняются как раньше, без реестра/коалесинга/ограничения (точный
pass-through, паритет baseline). Резолв per-call, никогда не бросает.
"""
from __future__ import annotations

import asyncio
import datetime
import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Awaitable, Callable

from services import mca_gates
from services.mca_gates import task_supervisor_enabled

logger = logging.getLogger(__name__)

# Класс задания: важное (durable — не терять молча) / второстепенное.
KIND_IMPORTANT = "important"
KIND_SECONDARY = "secondary"

# Причины отказа (словарь MCA-13).
REASON_QUEUE_COALESCED = "queue_coalesced"
REASON_QUEUE_FULL = "queue_full"

# Терминальные исходы.
OUTCOME_COMPLETED = "completed"
OUTCOME_FAILED = "failed"
OUTCOME_REJECTED = "rejected"
OUTCOME_CANCELLED = "cancelled"


@dataclass
class TaskRecord:
    """Запись реестра: владелец/тип/срок/результат/handler (spec §4.5 D5)."""

    task_id: str
    owner: str
    kind: str
    deadline_at: float | None = None
    result_ref: str | None = None
    exception_handler: Callable[[BaseException], Awaitable[None]] | None = None
    status: str = "running"
    coalesce_key: str | None = None
    created_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    error_code: str | None = None
    job_id: str | None = None       # T-3740: durable job_id (v14)

    def to_dict(self) -> dict:
        return {
            "task_id": self.task_id,
            "owner": self.owner,
            "kind": self.kind,
            "status": self.status,
            "coalesce_key": self.coalesce_key,
            "deadline_at": self.deadline_at,
            "result_ref": self.result_ref,
            "error_code": self.error_code,
            "created_at": self.created_at,
            "finished_at": self.finished_at,
        }


class QueueFullError(RuntimeError):
    """Bounded-очередь заполнена; второстепенное задание отклонено с причиной."""

    reason_code = REASON_QUEUE_FULL


async def _safe_finish(job_store, job_id: str, status: str,
                       reason_code: str | None, *,
                       result_ref: str | None = None,
                       error_code: str | None = None,
                       fencing_token: int | None = None) -> None:
    """Durable-финализация задачи (fail-safe: ошибка БД не рвёт поток).

    B-MCA01-3: при заданном `fencing_token` финализация обусловлена им —
    устаревший владелец после takeover получает no-op (A51)."""
    if job_store is None or not job_id:
        return
    try:
        await job_store.finish(job_id, status=status, reason_code=reason_code,
                               result_ref=result_ref, error_code=error_code,
                               fencing_token=fencing_token)
    except Exception:
        logger.warning("task_supervisor: durable finish failed | job_id=%s",
                       job_id, exc_info=True)


def _emit_start(owner: str, kind: str, coalesce_key) -> None:
    """T-3746: start-событие задачи через контракт MCA-13 (fail-open)."""
    try:
        from services import mca_events as me
        me.emit_mca_event("TASK_START", outcome=me.OUTCOME_START,
                          component="task_supervisor",
                          operation_id=coalesce_key or owner,
                          reason_code=None)
    except Exception:
        return


def _emit_terminal(owner: str, kind: str, coalesce_key, outcome: str,
                   result_ref) -> None:
    try:
        from services import mca_events as me
        me.emit_mca_event("TASK_TERMINAL", outcome=outcome,
                          component="task_supervisor",
                          operation_id=coalesce_key or owner,
                          reason_code=None)
    except Exception:
        return


def _emit_failure(exc: BaseException, owner: str, kind: str,
                  coalesce_key) -> None:
    try:
        from services import mca_events as me
        meta = me.build_error_metadata(exc, stage="task", retryable=False)
        me.emit_mca_event("TASK_FAILED", outcome=me.OUTCOME_FAILED,
                          level=me.LEVEL_ERROR, component="task_supervisor",
                          operation_id=coalesce_key or owner,
                          error_json=meta)
    except Exception:
        return


class TaskSupervisor:
    """In-process реестр задач + coalescing + bounded-очередь.

    max_concurrent — потолок одновременно выполняемых задач (bounded).
    Класс `important` при заполнении ожидает слот (не теряется молча);
    `secondary` при заполнении отклоняется `QueueFullError` с причиной.
    """

    def __init__(self, max_concurrent: int = 16,
                 max_registry: int = 1024) -> None:
        self._max_concurrent = max(1, max_concurrent)
        self._max_registry = max(1, max_registry)
        self._registry: dict[str, TaskRecord] = {}
        self._running = 0
        # B-MCA01-2: `asyncio.Condition` вместо Lock+Event — `wait_for`
        # освобождает блокировку во время ожидания слота, поэтому
        # завершающаяся задача может освободить слот и разбудить ожидающего
        # (устранён deadlock важной очереди).
        self._cond = asyncio.Condition()
        # singleflight: coalesce_key → task_id владельца
        self._coalesce: dict[str, str] = {}

    # ── интроспекция (тесты/витрина) ──────────────────────────────────────

    def get(self, task_id: str) -> TaskRecord | None:
        return self._registry.get(task_id)

    def registry_size(self) -> int:
        return len(self._registry)

    def running_count(self) -> int:
        return self._running

    def active(self) -> list[TaskRecord]:
        return [r for r in self._registry.values() if r.status == "running"]

    # ── выполнение ────────────────────────────────────────────────────────

    async def run(self, coro_factory: Callable[[], Awaitable],
                  *, owner: str, kind: str = KIND_SECONDARY,
                  coalesce_key: str | None = None,
                  deadline_at: float | None = None,
                  exception_handler: Callable[[BaseException], Awaitable[None]]
                  | None = None,
                  job_store: "TaskJobStore | None" = None,
                  emit_event: bool = True,
                  pipeline_run_id: str | None = None,
                  span_id: str | None = None,
                  parent_span_id: str | None = None,
                  causation_id: str | None = None,
                  attempt_id: str | None = None,
                  checkpoint_ref: str | None = None) -> TaskRecord:
        """Запустить задачу под реестром/коалесингом/лимитом.

        `coro_factory()` вызывается ровно один раз при реальном старте.
        OFF-паритет (`MCA_TASK_SUPERVISOR_ENABLED=false`) → без реестра/
        коалесинга/лимита: просто await корутины.

        `job_store` (T-3740) → durable-жизненный цикл в `task_jobs`
        (queued→running→terminal) + heartbeat. `emit_event` (T-3746) →
        события контракта MCA-13 (start/terminal, `failure`/`success`)."""
        if not task_supervisor_enabled():
            await coro_factory()
            return TaskRecord(task_id="", owner=owner, kind=kind,
                              status=OUTCOME_COMPLETED)
        # L-MCA01-3: in-process singleflight проверяется ДО durable-enqueue —
        # коалесцированный вызов не создаёт и не «трогает» durable-строку
        # (attempt/heartbeat не инкрементируются впустую).
        async with self._cond:
            if coalesce_key is not None:
                existing_id = self._coalesce.get(coalesce_key)
                if existing_id is not None:
                    existing = self._registry.get(existing_id)
                    if existing is not None and existing.status == "running":
                        return existing
        job_id: str | None = None
        fence: int | None = None
        if job_store is not None:
            try:
                job_id = await job_store.enqueue(
                    owner=owner, kind=kind, coalesce_key=coalesce_key,
                    deadline_at=(int(deadline_at) if deadline_at else None),
                    pipeline_run_id=pipeline_run_id, span_id=span_id,
                    parent_span_id=parent_span_id, causation_id=causation_id,
                    attempt_id=attempt_id, checkpoint_ref=checkpoint_ref)
                await job_store.mark_running(job_id)
                # B-MCA01-3: запоминаем выданный fencing_token владельца —
                # все терминальные записи обусловлены им. После takeover
                # (`recover_stale` бампает токен) устаревший владелец не
                # перезапишет результат нового (A51).
                row = await job_store.get(job_id)
                if row is not None:
                    fence = int(row.get("fencing_token") or 0)
            except Exception:
                logger.warning("task_supervisor: durable enqueue failed",
                               exc_info=True)
                job_id = None
                fence = None
        _emit_start(owner, kind, coalesce_key) if emit_event else None
        # S5B/W-06: durable-job получил `running` — держим живой heartbeat на
        # всё время работы (включая ожидание слота), иначе долгая задача
        # выглядит потерявшей владельца при пороге stale 60 с.
        heartbeat = (JobHeartbeat.start(job_store, job_id, fencing_token=fence)
                     if job_id is not None else None)
        # B-MCA01-2: безопасное ожидание слота под Condition.
        # `wait_for` освобождает блокировку во время ожидания — завершающаяся
        # задача успевает снять слот и разбудить ожидающего (нет deadlock).
        async with self._cond:
            if coalesce_key is not None:
                existing_id = self._coalesce.get(coalesce_key)
                if existing_id is not None:
                    existing = self._registry.get(existing_id)
                    if existing is not None and existing.status == "running":
                        # race-окно: коалесцированный вызов успел создать свою
                        # durable-строку — снимаем её как лишнюю.
                        if job_id is not None:
                            await _safe_finish(job_store, job_id,
                                               JOB_CANCELLED,
                                               REASON_QUEUE_COALESCED)
                        if heartbeat is not None:
                            await heartbeat.stop()
                        return existing
            # bounded: важное ждёт слот, второстепенное отклоняется с причиной.
            # `Condition.wait_for` освобождает блокировку во время ожидания —
            # завершающаяся задача успевает снять слот (нет deadlock).
            if self._running >= self._max_concurrent:
                if kind != KIND_IMPORTANT:
                    if job_id is not None:
                        await _safe_finish(job_store, job_id, JOB_CANCELLED,
                                           REASON_QUEUE_FULL,
                                           fencing_token=fence)
                    if heartbeat is not None:
                        await heartbeat.stop()
                    raise QueueFullError(REASON_QUEUE_FULL)
                await self._cond.wait_for(
                    lambda: self._running < self._max_concurrent)
            record = TaskRecord(
                task_id=uuid.uuid4().hex, owner=owner, kind=kind,
                deadline_at=deadline_at, coalesce_key=coalesce_key,
                exception_handler=exception_handler)
            record.job_id = job_id
            self._registry[record.task_id] = record
            if coalesce_key is not None:
                self._coalesce[coalesce_key] = record.task_id
            self._running += 1
            if len(self._registry) > self._max_registry:
                self._prune_finished_locked()
        try:
            result = await coro_factory()
            async with self._cond:
                record.status = OUTCOME_COMPLETED
                record.result_ref = (
                    result if isinstance(result, str) else None)
                record.finished_at = time.time()
                self._release_locked(record)
            if job_id is not None:
                await _safe_finish(job_store, job_id, JOB_COMPLETED, None,
                                   result_ref=record.result_ref,
                                   fencing_token=fence)
            if emit_event:
                _emit_terminal(owner, kind, coalesce_key, "success",
                               record.result_ref)
            return record
        except asyncio.CancelledError:
            async with self._cond:
                record.status = OUTCOME_CANCELLED
                record.finished_at = time.time()
                self._release_locked(record)
            if job_id is not None:
                # L-MCA01-5: fencing и в cancelled-пути — после takeover
                # «медленный» владелец не перезапишет терминальную строку.
                await _safe_finish(job_store, job_id, JOB_CANCELLED,
                                   "cancelled", fencing_token=fence)
            if emit_event:
                _emit_terminal(owner, kind, coalesce_key, "cancelled",
                               None)
            raise
        except BaseException as exc:  # noqa: BLE001 — видимый терминальный исход
            record.status = OUTCOME_FAILED
            record.error_code = type(exc).__name__
            record.finished_at = time.time()
            if job_id is not None:
                # L-MCA01-5: fencing и в failed-пути (симметрично success).
                await _safe_finish(job_store, job_id, JOB_FAILED,
                                   "task_failed",
                                   error_code=type(exc).__name__,
                                   fencing_token=fence)
            if exception_handler is not None:
                try:
                    await exception_handler(exc)
                except Exception:
                    logger.warning(
                        "task_supervisor: exception_handler failed | "
                        "task_id=%s", record.task_id, exc_info=True)
            else:
                logger.warning(
                    "task_supervisor: task failed | owner=%s | kind=%s | "
                    "error=%s", owner, kind, type(exc).__name__, exc_info=True)
            async with self._cond:
                self._release_locked(record)
            if emit_event:
                _emit_failure(exc, owner, kind, coalesce_key)
            raise
        finally:
            # S5B/W-06: живой heartbeat на всё время выполнения job — долгая
            # задача с исправным владельцем не помечается потерянной.
            if heartbeat is not None:
                await heartbeat.stop()

    def _release_locked(self, record: TaskRecord) -> None:
        """Под Condition: снять слот, снять коалесинг, разбудить ожидающих.

        B-MCA01-2: `notify_all` вместо `Event.set` — будит важных ожидающих,
        которые пере-проверят условие и займут освободившийся слот."""
        self._running = max(0, self._running - 1)
        if record.coalesce_key is not None and \
                self._coalesce.get(record.coalesce_key) == record.task_id:
            self._coalesce.pop(record.coalesce_key, None)
        self._cond.notify_all()

    def _prune_finished_locked(self) -> None:
        """Под Condition: удалить старейшие терминальные записи (bounded)."""
        finished = sorted(
            (r for r in self._registry.values()
             if r.status != "running" and r.finished_at is not None),
            key=lambda r: r.finished_at or 0.0)
        for rec in finished:
            if len(self._registry) <= self._max_registry:
                break
            self._registry.pop(rec.task_id, None)


_supervisor_singleton: TaskSupervisor | None = None


def get_task_supervisor() -> TaskSupervisor:
    """Модульный синглтон супервизора (как get_smart_cache/pool)."""
    global _supervisor_singleton
    if _supervisor_singleton is None:
        _supervisor_singleton = TaskSupervisor()
    return _supervisor_singleton


def reset_task_supervisor() -> None:
    """Сброс синглтона для тестов."""
    global _supervisor_singleton
    _supervisor_singleton = None


# ── T-3740 (v14): durable-стор `task_jobs` ──────────────────────────────────

# Статусы durable-очереди (рамка §1.1.1).
JOB_QUEUED = "queued"
JOB_RUNNING = "running"
JOB_COMPLETED = "completed"
JOB_FAILED = "failed"
JOB_CANCELLED = "cancelled"
JOB_INTERRUPTED = "interrupted"
ACTIVE_JOB_STATUSES = (JOB_QUEUED, JOB_RUNNING)
# S5A/W-05: устойчивый итог задачи — только после него инцидент может быть
# автоматически сверен с фактическим состоянием (interrupted — не итог:
# задача припаркована и может быть возобновлена).
SETTLED_JOB_STATUSES = (JOB_COMPLETED, "succeeded", JOB_FAILED, JOB_CANCELLED)

# S5A/W-02/W-03: причины takeover/recovery (данные task_jobs, не словарь
# событий — событийный reason_code остаётся `worker_lost`/`takeover_recovered`).
REASON_WORKER_LOST = "worker_lost"
REASON_CHECKPOINT_MISSING = "checkpoint_missing"
REASON_ATTEMPTS_EXHAUSTED = "attempts_exhausted"
# S5B/W-08: снятие lease по истёкшему абсолютному сроку (`deadline_at`), а не
# по пропавшему heartbeat — отдельная причина, честно различимая в строке.
REASON_DEADLINE_EXCEEDED = "deadline_exceeded"
# S5A/W-07: снятие lease этими причинами означает «строка уже отобрана
# takeover'ом» → терминальная запись без токена запрещена.
RECOVERY_REVOKE_REASONS = (REASON_WORKER_LOST, REASON_DEADLINE_EXCEEDED)

# F-S5A-02/03: durable-маркер `delivery_unknown` (в reason_code ИЛИ error_code)
# запрещает любой resume/retry/re-arm: слепой повтор side effect/доставки
# возможен только после отдельной сверки по operation ID.
DELIVERY_UNKNOWN_REASON = "delivery_unknown"
_DELIVERY_UNKNOWN_GUARD_SQL = (
    " AND COALESCE(reason_code, '') != 'delivery_unknown'"
    " AND COALESCE(error_code, '') != 'delivery_unknown'")


def has_delivery_unknown(row: dict | None) -> bool:
    """Маркер `delivery_unknown` в ЛЮБОМ из двух durable-полей (F-S5B-01).

    F-S5A-02/03 сделал маркер двупольным (`reason_code` И `error_code`), но
    takeover-путь проверял только `reason_code`: строка с маркером лишь в
    `error_code` уходила в requeue, а ветка requeue обнуляла `error_code` —
    защита терялась, и неопределённая доставка/оплата могла повториться.
    Единая проверка обоих полей обязательна во всех recovery-путях."""
    if not isinstance(row, dict):
        return False
    return (str(row.get("reason_code") or "") == DELIVERY_UNKNOWN_REASON
            or str(row.get("error_code") or "") == DELIVERY_UNKNOWN_REASON)


# Колонки `task_jobs` (порядок INSERT; `updated_at`/`finished_at` — отдельно).
# v19 (`mca-17a`, ADR-1027-8 D2/D4): correlation/span/progress-колонки.
_JOB_INSERT_COLS = (
    "job_id", "owner", "kind", "coalesce_key", "payload", "status",
    "reason_code", "result_ref", "error_code", "attempt", "max_attempts",
    "deadline_at", "heartbeat_at", "generation", "fencing_token",
    "created_at", "updated_at", "finished_at",
    "pipeline_run_id", "span_id", "parent_span_id", "causation_id",
    "attempt_id", "progress_at", "next_retry_at", "checkpoint_ref",
)


def _payload_has_checkpoint(raw) -> bool:
    """Есть ли durable checkpoint (payload JSON-объект с данными).

    Resume-контракт `TaskJobStore` уже живёт в `payload` (cursor/processed
    и owner-specific identity); пустой/битый payload безопасным resume не
    считается."""
    if not raw:
        return False
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return False
    return isinstance(data, dict) and bool(data)


# ── S5B/W-06: периодический heartbeat durable-задачи ────────────────────────

def heartbeat_period_seconds() -> int:
    """Период heartbeat durable-задачи — документированный
    `MCA_JOB_HEARTBEAT_SECONDS` (env, default 15; всегда < stale-порога)."""
    try:
        return max(1, int(mca_gates.job_heartbeat_seconds()))
    except Exception:      # pragma: no cover - защитная ветка
        return 15


class JobHeartbeat:
    """Живой heartbeat долгого durable-job (W-06).

    Пока владелец выполняет работу, `heartbeat_at` обновляется каждые
    `MCA_JOB_HEARTBEAT_SECONDS`, поэтому watchdog не считает живую задачу
    потерянной (порог stale по умолчанию 60 с). Запись обусловлена
    `fencing_token` владельца: после takeover устаревший владелец heartbeat
    не продлевает. Остановка — всегда явная (`stop()`/`async with`), без
    фоновых «вечных» циклов."""

    def __init__(self, job_store, job_id: str, *,
                 fencing_token: int | None = None,
                 interval_seconds: float | None = None) -> None:
        self._store = job_store
        self._job_id = str(job_id)
        self._token = fencing_token
        self._interval = float(max(
            1.0, float(interval_seconds or heartbeat_period_seconds())))
        self._task: asyncio.Task | None = None
        self.beats = 0

    @classmethod
    def start(cls, job_store, job_id: str, *,
              fencing_token: int | None = None,
              interval_seconds: float | None = None,
              ) -> "JobHeartbeat | None":
        if job_store is None or not job_id:
            return None
        hb = cls(job_store, job_id, fencing_token=fencing_token,
                 interval_seconds=interval_seconds)
        hb._task = asyncio.create_task(hb._loop())
        return hb

    async def _loop(self) -> None:
        while True:
            try:
                await asyncio.sleep(self._interval)
                await self._store.heartbeat(self._job_id,
                                            fencing_token=self._token)
                self.beats += 1
            except asyncio.CancelledError:
                return
            except Exception:
                logger.debug("job heartbeat failed | job_id=%s",
                             self._job_id, exc_info=True)

    async def stop(self) -> None:
        task = self._task
        self._task = None
        if task is None:
            return
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):
            pass

    async def __aenter__(self) -> "JobHeartbeat":
        if self._task is None:
            self._task = asyncio.create_task(self._loop())
        return self

    async def __aexit__(self, *exc_info) -> None:
        await self.stop()


class TaskJobStore:
    """Durable-очередь задач в SQLite-таблице `task_jobs` (v14).

    Записи идут через `DatabaseService.write_transaction` (mca-01, single-
    writer); чтения — короткие SELECT'ы. Fail-safe: методы не бросают наружу
    ничего, кроме явных ошибок БД на write-пути (их видит вызывающий).
    """

    def __init__(self, db) -> None:
        self._db = db

    # ── write ─────────────────────────────────────────────────────────────

    async def enqueue(self, *, owner: str, kind: str, coalesce_key=None,
                      payload=None, max_attempts: int = 1,
                      deadline_at=None, generation: int = 0,
                      job_id: str | None = None,
                      pipeline_run_id=None, span_id=None, parent_span_id=None,
                      causation_id=None, attempt_id=None,
                      progress_at=None, next_retry_at=None,
                      checkpoint_ref=None) -> str:
        """Поставить задачу в очередь. Возвращает `job_id`.

        Dedup активного `coalesce_key` — по unique partial-индексу (v14): при
        конфликте возвращается `job_id` уже активной задачи (singleflight).
        Correlation/span-поля (v19, §27.3) сохраняются в durable-очереди и
        восстанавливаются при resume."""
        jid = job_id or uuid.uuid4().hex
        now = int(time.time())

        async def _body(conn):
            await conn.execute(
                "INSERT OR IGNORE INTO task_jobs ("
                + ", ".join(_JOB_INSERT_COLS) + ") VALUES ("
                + ", ".join("?" * len(_JOB_INSERT_COLS)) + ")",
                (jid, owner, kind, coalesce_key, payload, JOB_QUEUED,
                 None, None, None, 0, max(1, int(max_attempts)),
                 deadline_at, now, int(generation), 0, now, now, None,
                 pipeline_run_id, span_id, parent_span_id, causation_id,
                 attempt_id, progress_at, next_retry_at, checkpoint_ref))
            if coalesce_key is None:
                return jid
            cursor = await conn.execute(
                "SELECT job_id FROM task_jobs WHERE coalesce_key = ? "
                "AND status IN (?, ?) LIMIT 1",
                (coalesce_key, JOB_QUEUED, JOB_RUNNING))
            row = await cursor.fetchone()
            return row["job_id"] if row is not None else jid

        return await self._db.write_transaction(
            _body, op_name="task_jobs_enqueue")

    async def mark_running(self, job_id: str, *, fencing_token: int | None
                           = None, lease: dict | None = None) -> bool:
        """Перевести задачу в `running`, обновить heartbeat/attempt/fencing.

        L-MCA01-3: UPDATE обусловлен `status = 'queued'` — если переданный
        `job_id` это уже активная (запущенная) задача из durable-dedup, повторный
        `mark_running` не инкрементирует `attempt`/heartbeat впустую.

        F1 (shop): `lease` — durable идентичность владельца (instance/pid/
        process/started). Записывается в `payload` той же транзакцией, что и
        claim, поэтому рестарт может отличить свой осиротевший `running`-job
        от job'а живого процесса без ожидания heartbeat. Payload не теряется:
        при битом JSON прежний payload сохраняется, плюс lease не пишется.

        S5B/W-08: для kind'ов с контрактом `progress` baseline `progress_at`
        ставится при входе в `running` (явно переданный producer'ом baseline
        сохраняется) — job с живым heartbeat больше не «невидим» для
        progress-диагностики. Для `heartbeat`/`deadline` kind'ов
        `progress_at` не подменяется (долгий внешний вызов не обязан
        публиковать промежуточный прогресс)."""
        now = int(time.time())
        token = fencing_token

        async def _body(conn):
            cursor = await conn.execute(
                "SELECT fencing_token, kind, owner, payload FROM task_jobs "
                "WHERE job_id = ?", (job_id,))
            row = await cursor.fetchone()
            if row is None:
                return 0
            use_token = int(token) if token is not None \
                else int(row["fencing_token"] or 0)
            # S5B/W-08: baseline прогресса по контракту конкретной задачи.
            track_progress = mca_gates.job_progress_required(
                row["kind"], row["owner"])
            assignments = [
                "status = ?", "heartbeat_at = ?", "attempt = attempt + 1",
                "fencing_token = ?", "updated_at = ?",
                "progress_at = (CASE WHEN ? THEN COALESCE(progress_at, ?) "
                "ELSE progress_at END)",
            ]
            params: list = [JOB_RUNNING, now, use_token, now,
                            1 if track_progress else 0, now]
            if lease is not None and row["payload"]:
                base: dict | None = None
                try:
                    parsed = json.loads(row["payload"])
                except (TypeError, ValueError):
                    parsed = None
                if isinstance(parsed, dict):
                    base = parsed
                if base is not None:
                    base["execution_lease"] = dict(lease)
                    assignments.insert(0, "payload = ?")
                    params.insert(0, json.dumps(base, ensure_ascii=False))
            cur2 = await conn.execute(
                "UPDATE task_jobs SET " + ", ".join(assignments)
                + " WHERE job_id = ? AND status = ?"
                + _DELIVERY_UNKNOWN_GUARD_SQL,
                tuple(params + [job_id, JOB_QUEUED]))
            return cur2.rowcount

        return bool(await self._db.write_transaction(
            _body, op_name="task_jobs_running"))

    async def heartbeat(self, job_id: str, *,
                        fencing_token: int | None = None) -> bool:
        """Обновить `heartbeat_at` (живость владельца).

        B-MCA01-3: при заданном `fencing_token` запись обусловлена им —
        устаревший владелец (токен не совпал) получает `False` (no-op)."""
        now = int(time.time())
        token = fencing_token

        async def _body(conn):
            if token is None:
                cursor = await conn.execute(
                    "UPDATE task_jobs SET heartbeat_at = ?, updated_at = ? "
                    "WHERE job_id = ?", (now, now, job_id))
            else:
                cursor = await conn.execute(
                    "UPDATE task_jobs SET heartbeat_at = ?, updated_at = ? "
                    "WHERE job_id = ? AND fencing_token = ?",
                    (now, now, job_id, int(token)))
            return cursor.rowcount

        return bool(await self._db.write_transaction(
            _body, op_name="task_jobs_heartbeat"))

    async def finish(self, job_id: str, *, status: str,
                     reason_code: str | None = None,
                     result_ref: str | None = None,
                     error_code: str | None = None,
                     generation: int | None = None,
                     fencing_token: int | None = None,
                     recovery: bool = False) -> bool:
        """Терминальный исход: `completed|failed|cancelled|interrupted`.

        B-MCA01-3: при заданном `fencing_token` UPDATE обусловлен им — запись
        устаревшего владельца после takeover отклоняется (no-op, `False`).

        S5A/W-07: терминальная запись БЕЗ `fencing_token` разрешена только из
        активного состояния (`queued`/`running`). Строка, уже получившая
        устойчивый итог (`completed`/`succeeded`/`failed`/`cancelled` или
        `interrupted` после takeover), не переписывается: устаревший владелец
        не «воскрешает» задачу. Явный recovery-путь (внутренний watchdog)
        передаёт `recovery=True` — это осознанное восстановление, а не
        терминальная запись живого владельца."""
        now = int(time.time())
        token = fencing_token

        async def _body(conn):
            if token is None and not recovery:
                cursor = await conn.execute(
                    "SELECT status, fencing_token, reason_code FROM task_jobs "
                    "WHERE job_id = ?", (job_id,))
                current = await cursor.fetchone()
                if current is None:
                    return 0
                status_now = str(current["status"])
                if status_now not in ACTIVE_JOB_STATUSES:
                    return 0
                # Задача уже была отобрана takeover'ом и возвращена в очередь
                # (`worker_lost`/`deadline_exceeded` + fencing>0): терминальная
                # запись без токена принадлежала бы устаревшему владельцу —
                # no-op. Новый владелец обязан предъявить токен, полученный
                # при claim.
                if (int(current["fencing_token"] or 0) > 0
                        and str(current["reason_code"] or "")
                        in RECOVERY_REVOKE_REASONS):
                    return 0
            fence = "" if token is None else " AND fencing_token = ?"
            base_params = [status, reason_code, result_ref, error_code]
            if generation is not None:
                sql = ("UPDATE task_jobs SET status = ?, reason_code = ?, "
                       "result_ref = ?, error_code = ?, generation = ?, "
                       "updated_at = ?, finished_at = ? WHERE job_id = ?")
                params = base_params + [int(generation), now, now, job_id]
            else:
                sql = ("UPDATE task_jobs SET status = ?, reason_code = ?, "
                       "result_ref = ?, error_code = ?, updated_at = ?, "
                       "finished_at = ? WHERE job_id = ?")
                params = base_params + [now, now, job_id]
            if token is not None:
                sql += fence
                params.append(int(token))
            if status in ACTIVE_JOB_STATUSES:
                # F-S5A-03: перевод в queued/running — это resume; для
                # `delivery_unknown` он запрещён даже с recovery/токеном.
                sql += _DELIVERY_UNKNOWN_GUARD_SQL
            cursor = await conn.execute(sql, tuple(params))
            return cursor.rowcount

        return bool(await self._db.write_transaction(
            _body, op_name="task_jobs_finish"))

    async def recover_stale(self, *, stale_after_seconds: int,
                            kinds: tuple[str, ...] | list[str] | None = None,
                            owners: tuple[str, ...] | list[str] | None = None
                            ) -> list[str]:
        """Пометить `running`-задачи без свежего heartbeat как `interrupted`.

        Возвращает список job_id (takeover-кандидаты). `fencing_token`
        увеличивается — старый владелец потеряет право записи (A51).

        S5B/W-04: снятие lease может быть ОГРАНИЧЕНО владельцем/типом задачи
        (`owners`/`kinds`). Специализированный watchdog (vision/media)
        восстанавливает только свои задачи: чужие `running`-job (memory,
        graphrag, qdrant и пр.) не прерываются молча. Без фильтров поведение
        прежнее (общий watchdog)."""
        cutoff = int(time.time()) - max(1, int(stale_after_seconds))
        kind_scope = tuple(str(k) for k in (kinds or ()) if str(k))
        owner_scope = tuple(str(o) for o in (owners or ()) if str(o))

        async def _body(conn):
            sql = ("SELECT job_id, reason_code, error_code FROM task_jobs "
                   "WHERE status = ? "
                   "AND (heartbeat_at IS NULL OR heartbeat_at < ?)")
            params: list = [JOB_RUNNING, cutoff]
            if kind_scope:
                sql += " AND kind IN (" + ", ".join("?" * len(kind_scope)) + ")"
                params.extend(kind_scope)
            if owner_scope:
                sql += " AND owner IN (" + ", ".join("?" * len(owner_scope)) + ")"
                params.extend(owner_scope)
            cursor = await conn.execute(sql, tuple(params))
            rows = [dict(r) for r in await cursor.fetchall()]
            ids = [r["job_id"] for r in rows]
            for row in rows:
                # F-S5A-02/F-S5B-01: lease-revocation не затирает защитный
                # маркер `delivery_unknown` в ЛЮБОМ из двух полей; consumer'ы
                # обязаны видеть reconcile. Маркер нормализуется в reason_code,
                # чтобы ни один читатель не остался с «worker_lost».
                reason = (DELIVERY_UNKNOWN_REASON
                          if has_delivery_unknown(row)
                          else "worker_lost")
                await conn.execute(
                    "UPDATE task_jobs SET status = ?, reason_code = ?, "
                    "fencing_token = fencing_token + 1, updated_at = ? "
                    "WHERE job_id = ?",
                    (JOB_INTERRUPTED, reason, int(time.time()),
                     row["job_id"]))
            return ids

        return await self._db.write_transaction(
            _body, op_name="task_jobs_recover")

    async def takeover_stale(self, *, stale_after_seconds: int,
                             retry_delay_seconds: int = 0,
                             dangerous_owners=(),
                             include_overdue: bool = False,
                             now: int | None = None) -> list[dict]:
        """Честный bounded-takeover потерявших владельца `running`-задач.

        S5A/W-02/W-03: снятие lease само по себе не является recovery.
        Одна атомарная транзакция на проход:

        1. `running` без свежего heartbeat → `interrupted`/`worker_lost`,
           `fencing_token + 1` (старый владелец теряет право записи, A51);
        2. решение по существующему recovery-контракту:
           * `delivery_unknown` → `no_change` (слепой повтор запрещён);
           * опасный owner без durable checkpoint → `failed`
             (`checkpoint_missing`, строка остаётся `interrupted`);
           * durable checkpoint есть, попытки не исчерпаны
             (`attempt < max_attempts`) → `queued` + `next_retry_at`
             (`recovered`, переход подтверждён rowcount той же транзакции);
           * checkpoint нет либо попытки исчерпаны → терминальный
             `no_change`/`failed` (без ложного success).

        S5B/W-08: `include_overdue=True` добавляет второй законный повод
        снятия lease — истёкший абсолютный `deadline_at` у `running`-задачи
        (причина `deadline_exceeded`, та же bounded-политика). Queued-задачи
        этим методом не трогаются никогда (W-09: queued только
        диагностируется).

        Возвращает per-job записи с `outcome` ∈
        `recovered|failed|no_change` (обнаружение/попытка выводятся
        вызывающим). `attempt`/`max_attempts`/`next_retry_at` сохраняются.
        """
        ts = int(now if now is not None else time.time())
        cutoff = ts - max(1, int(stale_after_seconds))
        delay = max(1, int(retry_delay_seconds or 0))
        dangerous = frozenset(str(o) for o in (dangerous_owners or ()))
        overdue = bool(include_overdue)

        async def _body(conn):
            sql = ("SELECT * FROM task_jobs WHERE status = ? AND ("
                   "heartbeat_at IS NULL OR heartbeat_at < ?"
                   + (" OR (deadline_at IS NOT NULL AND deadline_at < ?)" if overdue
                      else "") + ")")
            params: list = [JOB_RUNNING, cutoff]
            if overdue:
                params.append(ts)
            cursor = await conn.execute(sql, tuple(params))
            rows = [dict(r) for r in await cursor.fetchall()]
            out: list[dict] = []
            for row in rows:
                jid = str(row["job_id"])
                owner = str(row.get("owner") or "")
                attempt = int(row.get("attempt") or 0)
                max_attempts = max(1, int(row.get("max_attempts") or 1))
                checkpoint = _payload_has_checkpoint(row.get("payload"))
                token_after = int(row.get("fencing_token") or 0) + 1
                heartbeat_stale = (row.get("heartbeat_at") is None
                                   or int(row.get("heartbeat_at")) < cutoff)
                deadline_passed = bool(
                    row.get("deadline_at") is not None
                    and int(row.get("deadline_at")) < ts)
                # S5B/W-08: честная причина снятия lease — пропавший владелец
                # или истёкший срок задачи.
                revoke_root = (REASON_DEADLINE_EXCEEDED
                               if (overdue and deadline_passed
                                   and not heartbeat_stale)
                               else REASON_WORKER_LOST)
                # F-S5A-01/F-S5B-01: `delivery_unknown` — защитный durable-маркер
                # (слепой повтор side effect запрещён). Снятие lease не имеет
                # права затирать его на `worker_lost`: consumer (recover_job)
                # обязан и после takeover видеть reconcile-требование. Маркер
                # читается в ОБОИХ полях — иначе error_code-only строка уходила
                # в requeue, а ветка requeue обнуляла `error_code`.
                delivery_unknown = has_delivery_unknown(row)
                revoke_reason = (DELIVERY_UNKNOWN_REASON if delivery_unknown
                                 else revoke_root)
                record = {
                    "job_id": jid, "owner": owner, "kind": row.get("kind"),
                    "status_before": str(row.get("status") or ""),
                    "attempt": attempt, "max_attempts": max_attempts,
                    "fencing_token": token_after,
                    "checkpoint": bool(checkpoint),
                    "outcome": "no_change", "action": "lease_revoked",
                    "reason": revoke_reason, "next_retry_at": None,
                }
                revoked = await conn.execute(
                    "UPDATE task_jobs SET status = ?, reason_code = ?, "
                    "fencing_token = ?, updated_at = ? "
                    "WHERE job_id = ? AND status = ?",
                    (JOB_INTERRUPTED, revoke_reason, token_after, ts,
                     jid, JOB_RUNNING))
                if not revoked.rowcount:
                    # Параллельный писатель уже изменил строку — не recovery.
                    record["action"] = "state_changed"
                    out.append(record)
                    continue
                if delivery_unknown:
                    record.update(action="reconcile_required",
                                  reason="delivery_unknown")
                    out.append(record)
                    continue
                if dangerous and owner in dangerous and not checkpoint:
                    await conn.execute(
                        "UPDATE task_jobs SET reason_code = ?, updated_at = ? "
                        "WHERE job_id = ? AND status = ? AND fencing_token = ?",
                        (REASON_CHECKPOINT_MISSING, ts, jid, JOB_INTERRUPTED,
                         token_after))
                    record.update(outcome="failed",
                                  action="dangerous_no_checkpoint",
                                  reason=REASON_CHECKPOINT_MISSING)
                    out.append(record)
                    continue
                if not checkpoint:
                    # Нельзя доказать безопасный resume — задача припаркована,
                    # а не объявлена восстановленной.
                    await conn.execute(
                        "UPDATE task_jobs SET reason_code = ?, updated_at = ? "
                        "WHERE job_id = ? AND status = ? AND fencing_token = ?",
                        (REASON_CHECKPOINT_MISSING, ts, jid, JOB_INTERRUPTED,
                         token_after))
                    record.update(action="parked_no_checkpoint",
                                  reason=REASON_CHECKPOINT_MISSING)
                    out.append(record)
                    continue
                if attempt >= max_attempts:
                    await conn.execute(
                        "UPDATE task_jobs SET status = ?, reason_code = ?, "
                        "error_code = ?, finished_at = ?, updated_at = ? "
                        "WHERE job_id = ? AND status = ? AND fencing_token = ?",
                        (JOB_FAILED, REASON_ATTEMPTS_EXHAUSTED,
                         REASON_ATTEMPTS_EXHAUSTED, ts, ts, jid,
                         JOB_INTERRUPTED, token_after))
                    record.update(outcome="failed", action="terminal",
                                  reason=REASON_ATTEMPTS_EXHAUSTED)
                    out.append(record)
                    continue
                next_retry = ts + delay
                requeued = await conn.execute(
                    "UPDATE task_jobs SET status = ?, reason_code = ?, "
                    "finished_at = NULL, error_code = NULL, next_retry_at = ?, "
                    "updated_at = ? WHERE job_id = ? AND status = ? AND "
                    "fencing_token = ?",
                    (JOB_QUEUED, revoke_root, next_retry, ts, jid,
                     JOB_INTERRUPTED, token_after))
                if requeued.rowcount:
                    record.update(outcome="recovered", action="requeued",
                                  next_retry_at=next_retry)
                else:
                    record.update(outcome="failed",
                                  action="requeue_not_confirmed")
                out.append(record)
            return out

        return await self._db.write_transaction(
            _body, op_name="task_jobs_takeover")

    async def prune(self, *, terminal_retention_seconds: int,
                    keep_active: bool = True) -> int:
        """Удалить терминальные задачи старше ретенции (bounded disk).

        SYS-WATCHDOG-INCIDENT-RECONCILE-01: перед удалением минимальный
        терминальный итог (status/reason/error/finished_at, без payload)
        сохраняется в `mca_incidents.job_evidence_json` для активных
        инцидентов, ссылающихся на эти job. Архивация и DELETE выполняются в
        одной транзакции: если сохранить доказательство нельзя, очистка не
        удаляет связанные записи (fail-safe).
        """
        now = int(time.time())
        cutoff = now - max(1, int(terminal_retention_seconds))

        async def _body(conn):
            cursor = await conn.execute(
                "SELECT job_id, status, reason_code, error_code, finished_at "
                "FROM task_jobs WHERE status NOT IN (?, ?) AND "
                "finished_at IS NOT NULL AND finished_at < ?",
                (JOB_QUEUED, JOB_RUNNING, cutoff))
            rows = [dict(r) for r in await cursor.fetchall()]
            if rows:
                from services import mca_incidents
                await mca_incidents.archive_terminal_jobs(
                    conn, rows, now=now)
            cursor = await conn.execute(
                "DELETE FROM task_jobs WHERE status NOT IN (?, ?) AND "
                "finished_at IS NOT NULL AND finished_at < ?",
                (JOB_QUEUED, JOB_RUNNING, cutoff))
            return cursor.rowcount

        return int(await self._db.write_transaction(
            _body, op_name="task_jobs_prune") or 0)

    # ── read ──────────────────────────────────────────────────────────────

    async def get(self, job_id: str) -> dict | None:
        cursor = await self._db.db.execute(
            "SELECT * FROM task_jobs WHERE job_id = ?", (job_id,))
        row = await cursor.fetchone()
        return dict(row) if row is not None else None

    async def by_coalesce_key(self, coalesce_key: str) -> dict | None:
        """Последняя durable-строка по coalesce-ключу в ЛЮБОМ статусе (read).

        Нужно восстановлению (AR-C4): partial-unique индекс дедуплицирует
        только активные (`queued`/`running`) строки, поэтому повторный
        `enqueue` после takeover создал бы новую строку и «забыл» уже
        состоявшуюся попытку. Чтение по ключу без фильтра статуса закрывает
        эту дыру: попытка, оставшаяся в `interrupted`/`cancelled`/`completed`,
        видна до любого нового enqueue. Только чтение."""
        key = str(coalesce_key or "")
        if not key:
            return None
        cursor = await self._db.db.execute(
            "SELECT * FROM task_jobs WHERE coalesce_key = ? "
            "ORDER BY created_at DESC, job_id DESC LIMIT 1", (key,))
        row = await cursor.fetchone()
        return dict(row) if row is not None else None

    async def active(self) -> list[dict]:
        cursor = await self._db.db.execute(
            "SELECT * FROM task_jobs WHERE status IN (?, ?) "
            "ORDER BY created_at", (JOB_QUEUED, JOB_RUNNING))
        return [dict(r) for r in await cursor.fetchall()]

    async def overdue(self, *, now: int | None = None) -> list[dict]:
        ts = int(now if now is not None else time.time())
        cursor = await self._db.db.execute(
            "SELECT * FROM task_jobs WHERE status IN (?, ?) AND "
            "deadline_at IS NOT NULL AND deadline_at < ? "
            "ORDER BY deadline_at", (JOB_QUEUED, JOB_RUNNING, ts))
        return [dict(r) for r in await cursor.fetchall()]

    async def depth(self) -> int:
        cursor = await self._db.db.execute(
            "SELECT COUNT(*) AS c FROM task_jobs WHERE status = ?",
            (JOB_QUEUED,))
        row = await cursor.fetchone()
        return int(row["c"]) if row is not None else 0

    async def save_checkpoint(self, job_id: str, *, cursor_token: str,
                              processed: int,
                              fencing_token: int | None = None,
                              checkpoint_ref: str | None = None) -> bool:
        """T-3757: сохранить checkpoint архивного задания (после фиксации).

        Checkpoint — R17-safe JSON в `payload`; короткая транзакция (не
        держим её на весь диапазон). B-MCA01-3: при заданном `fencing_token`
        запись устаревшего владельца отклоняется (no-op, `False`).
        v19 (`mca-17a`): обновляются `checkpoint_ref`/`progress_at`
        (фактический progress marker, §27.5).
        ASAP-4 волна B (L-EXTRA-6, spec §2 B.5, T-4416): payload — MERGE, не
        overwrite: `cursor`/`processed` вливаются в существующий payload
        (cover-джобы хранят там chat_id/correlation_id/style_id — рестарт
        восстанавливает identity джобы; graphrag-resume workaround остаётся
        валидным — он срабатывает только при отсутствующих полях)."""
        now = int(time.time())
        token = fencing_token
        cref = checkpoint_ref or f"cp:{int(processed)}"

        async def _body(conn):
            cursor = await conn.execute(
                "SELECT payload FROM task_jobs WHERE job_id = ?", (job_id,))
            row = await cursor.fetchone()
            base: dict = {}
            if row is not None and row["payload"]:
                try:
                    parsed = json.loads(row["payload"])
                    if isinstance(parsed, dict):
                        base = parsed
                except ValueError:
                    base = {}
            merged = dict(base)
            merged["cursor"] = str(cursor_token)
            merged["processed"] = int(processed)
            payload = json.dumps(merged, ensure_ascii=False)
            update = ("UPDATE task_jobs SET payload = ?, result_ref = ?, "
                      "checkpoint_ref = ?, progress_at = ?, updated_at = ? "
                      "WHERE job_id = ?")
            params = [payload, str(processed), cref, now, now, job_id]
            if token is not None:
                update += " AND fencing_token = ?"
                params.append(int(token))
            cursor = await conn.execute(update, tuple(params))
            return cursor.rowcount

        return bool(await self._db.write_transaction(
            _body, op_name="task_jobs_checkpoint"))

    async def set_progress(self, job_id: str, *,
                           fencing_token: int | None = None) -> bool:
        """Обновить `progress_at` (фактический progress marker; ≠ heartbeat)."""
        now = int(time.time())
        token = fencing_token

        async def _body(conn):
            if token is None:
                cursor = await conn.execute(
                    "UPDATE task_jobs SET progress_at = ?, updated_at = ? "
                    "WHERE job_id = ?", (now, now, job_id))
            else:
                cursor = await conn.execute(
                    "UPDATE task_jobs SET progress_at = ?, updated_at = ? "
                    "WHERE job_id = ? AND fencing_token = ?",
                    (now, now, job_id, int(token)))
            return cursor.rowcount

        return bool(await self._db.write_transaction(
            _body, op_name="task_jobs_progress"))

    async def cancel(self, job_id: str, *,
                     reason_code: str | None = None) -> bool:
        """mca-17c (round 10.47, ADR-1028-23 D10): отменить АКТИВНУЮ задачу
        (queued/running → cancelled) — санкционированный expose для
        `POST /api/oversight/jobs/{job_id}/action`.

        Тот же терминальный исход, что internal-cancel supervisor'а
        (`finish`/JOB_CANCELLED), + bump `fencing_token` (механизм
        `recover_stale`, A51/B-MCA01-3): устаревший владелец после отмены
        не перезапишет терминальный статус — его `finish` станет no-op.
        Терминальные строки не трогаются (no-op, `False`) —
        идемпотентность state-машины; повторный cancel — no-op."""
        now = int(time.time())

        async def _body(conn):
            cursor = await conn.execute(
                "UPDATE task_jobs SET status = ?, "
                "reason_code = COALESCE(?, reason_code), "
                "fencing_token = fencing_token + 1, updated_at = ?, "
                "finished_at = ? WHERE job_id = ? AND status IN (?, ?)",
                (JOB_CANCELLED, reason_code, now, now, job_id,
                 JOB_QUEUED, JOB_RUNNING))
            return cursor.rowcount

        return bool(await self._db.write_transaction(
            _body, op_name="task_jobs_cancel"))

    async def adopt_running(self, job_id: str, *,
                            expected_fencing_token: int | None = None,
                            reason_code: str | None = None) -> bool:
        """Вернуть `running`-job, чей владелец доказано мёртв, в `queued`.

        F1 (shop): осиротевший job нельзя ждать до истечения heartbeat —
        рестарт обязан подобрать его сразу. `fencing_token` увеличивается,
        поэтому поздняя запись старого владельца (если он всё-таки жив)
        отклоняется (`finish`/`heartbeat`/`save_checkpoint` — no-op).

        Безопасность retry остаётся на checkpoint: `effect_started`/
        `effect_done` обрабатывает consumer, а `delivery_unknown` строки не
        возобновляются вовсе (слепой повтор side effect запрещён)."""
        now = int(time.time())
        token = expected_fencing_token

        async def _body(conn):
            sql = ("UPDATE task_jobs SET status = ?, reason_code = ?, "
                   "finished_at = NULL, error_code = NULL, "
                   "fencing_token = fencing_token + 1, updated_at = ? "
                   "WHERE job_id = ? AND status = ?")
            params = [JOB_QUEUED, reason_code, now, job_id, JOB_RUNNING]
            sql += _DELIVERY_UNKNOWN_GUARD_SQL
            if token is not None:
                sql += " AND fencing_token = ?"
                params.append(int(token))
            cursor = await conn.execute(sql, tuple(params))
            return cursor.rowcount

        return bool(await self._db.write_transaction(
            _body, op_name="task_jobs_adopt"))

    async def requeue(self, job_id: str, *,
                      reason_code: str | None = None,
                      fencing_token: int | None = None) -> bool:
        """Вернуть задачу в `queued` (resume/retry): снять терминальность.

        `finished_at` очищается (задача снова активна), `attempt` не сбрасывается
        (история попыток сохраняется; retry = новая попытка, §27.3).

        F-S5A-03: durable `delivery_unknown` (reason_code ИЛИ error_code) —
        resume запрещён: слепой повтор side effect/доставки недопустим."""
        now = int(time.time())
        token = fencing_token

        async def _body(conn):
            sql = ("UPDATE task_jobs SET status = ?, reason_code = ?, "
                   "finished_at = NULL, error_code = NULL, updated_at = ? "
                   "WHERE job_id = ?")
            params = [JOB_QUEUED, reason_code, now, job_id]
            sql += _DELIVERY_UNKNOWN_GUARD_SQL
            if token is not None:
                sql += " AND fencing_token = ?"
                params.append(int(token))
            cursor = await conn.execute(sql, tuple(params))
            return cursor.rowcount

        return bool(await self._db.write_transaction(
            _body, op_name="task_jobs_requeue"))

    async def set_next_retry(self, job_id: str, next_retry_at: int,
                             *, reason_code: str | None = None,
                             error_code: str | None = None) -> bool:
        """Запланировать bounded-retry: `next_retry_at` + `retry_scheduled`.

        F-S5A-03: для `delivery_unknown` (reason/error) re-arm запрещён.
        `error_code` (P0 vision download): R17-safe класс причины временного
        отказа сохраняется в durable-строке — причина видна в очереди и
        чекапе ещё до терминального исхода."""
        now = int(time.time())

        async def _body(conn):
            cursor = await conn.execute(
                "UPDATE task_jobs SET next_retry_at = ?, status = ?, "
                "reason_code = COALESCE(?, reason_code), "
                "error_code = COALESCE(?, error_code), updated_at = ? "
                "WHERE job_id = ? AND status != ?"
                + _DELIVERY_UNKNOWN_GUARD_SQL,
                (int(next_retry_at), JOB_QUEUED, reason_code, error_code, now,
                 job_id, JOB_INTERRUPTED))
            return cursor.rowcount

        return bool(await self._db.write_transaction(
            _body, op_name="task_jobs_next_retry"))

    async def get_checkpoint(self, job_id: str) -> dict | None:
        """T-3757: прочитать checkpoint для resume (None — нет/битый)."""
        row = await self.get(job_id)
        if row is None or not row.get("payload"):
            return None
        try:
            data = json.loads(row["payload"])
            return data if isinstance(data, dict) else None
        except Exception:
            return None


# ═══════════════════════════════════════════════════════════════════════════
# AR-C4 (§2.5; COMP-14/15/16/17/21/22) — durable сверка медиа-действий
# ═══════════════════════════════════════════════════════════════════════════
# Контракт: производство (AR-C3) отделено от доставки. Если процесс умер между
# ними, артефакт уже durable (файл + `mca_media_assets`), деньги — открытая
# строка `image_reservation`, а ledger-квитанции нет. Восстановление обязано
# ДОСТАВИТЬ ТОТ ЖЕ артефакт (0 платных вызовов, 0 новых списаний), а при
# неизвестном исходе отправки — честно пометить `delivery_unknown` и НЕ
# повторять слепо (прецедент F-S5A-01/F-S5B-01: side effect не повторяется).
#
# Инфраструктура не создаётся: durable-строка попытки — существующий
# `task_jobs` (kind `media.delivery`, coalesce-ключ по `asset_id`), деньги —
# существующий `worker_budget`, квитанция — существующий `mca_bot_outputs`.

MEDIA_DELIVERY_OWNER = "action.runtime"
MEDIA_DELIVERY_KIND = "media.delivery"
#: Исходы сверки (словарь §17.2/MCA-13; новых «статусов доставки» нет).
REASON_MEDIA_DELIVERED = "delivered"
REASON_ARTIFACT_NOT_DELIVERED = "artifact_not_delivered"
REASON_RECEIPT_MISSING = "receipt_missing"
REASON_ARTIFACT_MISSING = "artifact_missing"
REASON_AMBIGUOUS_MONEY_LINK = "ambiguous_money_link"
REASON_CANCELLED_BEFORE_DELIVERY = "cancelled_before_delivery"
REASON_MODULE_DISABLED = "module_disabled"
REASON_SCOPE_MISMATCH = "ref_out_of_scope"

#: Свежий артефакт ещё принадлежит живому действию — не трогаем.
DEFAULT_MEDIA_GRACE_SECONDS = 90
#: Окно сверки: старее — история (не живое восстановление), новее — текущее
#: действие. Узкое окно ограничивает и скан `mca_media_assets` (нового
#: индекса/DDL не вводится).
DEFAULT_MEDIA_WINDOW_SECONDS = 6 * 3600
#: Допустимый разрыв между резервом (деньги) и артефактом (результат).
DEFAULT_MEDIA_LINK_WINDOW_SECONDS = 1800

_UNDELIVERED_ARTIFACTS_SQL = (
    "SELECT a.asset_id, a.chat_id, a.message_key, a.created_at "
    "FROM mca_media_assets a WHERE a.size_variant = 'artifact' "
    "AND a.asset_kind IN ('generated', 'edited') "
    "AND a.created_at >= ? AND a.created_at <= ? "
    "AND NOT EXISTS (SELECT 1 FROM mca_bot_outputs o "
    "WHERE o.chat_id = a.chat_id "
    "AND o.content_ref = 'artifact:' || a.asset_id) "
    "ORDER BY a.created_at LIMIT ?"
)


def media_delivery_key(asset_id: str) -> str:
    """Coalesce-ключ durable-попытки доставки конкретного артефакта."""
    token = str(asset_id or "").strip()
    return f"media:deliver:{token}" if token else ""


def media_delivery_payload(*, asset_id: str, chat_id: int, idem_key: str = "",
                           correlation_id: str | None = None,
                           user_id: int | None = None) -> str:
    """R17-safe payload попытки (id/коды/числа, без байтов и промптов)."""
    return json.dumps({
        "asset_id": str(asset_id or ""),
        "chat_id": int(chat_id or 0),
        "idem_key": str(idem_key or ""),
        "correlation_id": (str(correlation_id)
                           if correlation_id is not None else None),
        "user_id": int(user_id) if user_id else None,
    }, ensure_ascii=False)


async def _undelivered_artifacts(db, *, now: float, grace_seconds: int,
                                 window_seconds: int, limit: int
                                 ) -> list[dict]:
    """Артефакты без ledger-квитанции в окне `[now-window, now-grace]`."""
    if db is None or getattr(db, "db", None) is None:
        return []
    try:
        cursor = await db.db.execute(
            _UNDELIVERED_ARTIFACTS_SQL,
            (int(now - max(0, int(window_seconds))),
             int(now - max(0, int(grace_seconds))), max(1, int(limit))))
        rows = await cursor.fetchall()
    except Exception:
        logger.debug("[ar-c4] artifact scan failed", exc_info=True)
        return []
    out: list[dict] = []
    for row in rows or ():
        item = dict(row)
        try:
            item["chat_id"] = int(item.get("chat_id") or 0)
            item["created_at"] = float(item.get("created_at") or 0)
        except (TypeError, ValueError):
            continue
        if not str(item.get("asset_id") or ""):
            continue
        out.append(item)
    return out


def _reservation_ts(row: dict) -> float:
    created = row.get("created_at")
    try:
        if hasattr(created, "timestamp"):
            return float(created.timestamp())
        return float(created or 0)
    except (TypeError, ValueError):
        return 0.0


def _pair_reservation(candidate: dict, rows: list[dict], *,
                      link_window_seconds: int) -> dict | None:
    """Единственная денежная строка того же чата рядом с артефактом.

    Выбирается БЛИЖАЙШАЯ по времени строка (резерв → провайдер → артефакт;
    разрыв = длительность платного вызова). Неоднозначность (0 кандидатов,
    или две строки одинаково близко) НЕ разрешается догадкой: без однозначной
    пары сверка ничего не делает (деньги/доставка не трогаются)."""
    chat_id = int(candidate.get("chat_id") or 0)
    created = float(candidate.get("created_at") or 0.0)
    window = max(1, int(link_window_seconds))
    near = [row for row in rows
            if int(row.get("chat_id") or 0) == chat_id
            and abs(_reservation_ts(row) - created) <= window]
    if not near:
        return None
    near.sort(key=lambda row: abs(_reservation_ts(row) - created))
    if len(near) > 1:
        first = abs(_reservation_ts(near[0]) - created)
        second = abs(_reservation_ts(near[1]) - created)
        if second - first < 1.0:
            return None                     # ничья — пара не определена
    return near[0]


async def plan_media_delivery(db, *, asset_id: str, chat_id: int,
                              idem_key: str = "",
                              correlation_id: str | None = None,
                              user_id: int | None = None) -> dict:
    """Завести/прочитать durable-попытку и попытаться её захватить (fencing).

    Возвращает `{"job_id", "claimed", "status", "attempt", "fencing_token",
    "row"}`. `claimed=True` означает: попыток не было, ровно этот вызов
    получил право на ОДНУ доставку (rowcount `mark_running` = 1). Повторный
    вызов после падения попытки `claimed=False` — слепого повтора нет."""
    empty = {"job_id": "", "claimed": False, "status": "", "attempt": 0,
             "fencing_token": 0, "row": None}
    key = media_delivery_key(asset_id)
    if db is None or not key:
        return empty
    store = TaskJobStore(db)
    row = await store.by_coalesce_key(key)
    if row is None:
        job_id = await store.enqueue(
            owner=MEDIA_DELIVERY_OWNER, kind=MEDIA_DELIVERY_KIND,
            coalesce_key=key, max_attempts=1,
            payload=media_delivery_payload(
                asset_id=asset_id, chat_id=chat_id, idem_key=idem_key,
                correlation_id=correlation_id, user_id=user_id))
        row = await store.get(job_id)
    if row is None:
        return empty
    job_id = str(row.get("job_id") or "")
    status = str(row.get("status") or "")
    attempt = int(row.get("attempt") or 0)
    token = int(row.get("fencing_token") or 0)
    claimed = False
    if status == JOB_QUEUED and attempt == 0:
        token += 1
        claimed = bool(await store.mark_running(job_id, fencing_token=token))
        row = await store.get(job_id) or row
        status = str(row.get("status") or status)
        attempt = int(row.get("attempt") or attempt)
    return {"job_id": job_id, "claimed": claimed, "status": status,
            "attempt": attempt, "fencing_token": token, "row": row}


async def cancel_media_delivery(db, *, asset_id: str = "", job_id: str = "",
                                reason: str = REASON_CANCELLED_BEFORE_DELIVERY
                                ) -> bool:
    """Отменить доставку ДО отправки (cancel/revoke, COMP-16).

    Пользуется существующим `TaskJobStore.cancel` (queued/running → cancelled
    + bump fencing): устаревший доставщик теряет право записи, а сама строка
    остаётся честным durable-следом «отменено»."""
    if db is None:
        return False
    jid = str(job_id or "")
    if not jid and asset_id:
        store = TaskJobStore(db)
        row = await store.by_coalesce_key(media_delivery_key(asset_id))
        jid = str((row or {}).get("job_id") or "")
    if not jid:
        return False
    return bool(await TaskJobStore(db).cancel(jid, reason_code=reason))


async def _mark_not_delivered(db, *, job_id: str, fencing_token: int,
                              asset_id: str, reason: str) -> bool:
    """Терминальный след отмены: run cancelled + артефакт not-delivered.

    Без новой колонки: «не доставлено» фиксируется в `result_ref`
    (`artifact:<id>:not_delivered`) и `error_code` (причина)."""
    if not job_id:
        return False
    return bool(await TaskJobStore(db).finish(
        job_id, status=JOB_CANCELLED,
        reason_code=REASON_ARTIFACT_NOT_DELIVERED,
        result_ref=f"artifact:{asset_id}:not_delivered",
        error_code=str(reason or "")[:64], recovery=True,
        fencing_token=int(fencing_token)))


async def _close_reservation(pg, idem_key: str, *, delivery_failed: bool
                             ) -> bool:
    """Ровно один commit открытого резерва (guard: только из `reserved`)."""
    if not idem_key:
        return False
    from services import worker_budget
    state = await worker_budget.reservation_state(pg, idem_key)
    if not state or str(state.get("status") or "") != "reserved":
        return False
    await worker_budget.commit_image(pg, idem_key,
                                     delivery_failed=bool(delivery_failed))
    return True


async def _default_media_sender(bot, chat_id: int, content: bytes,
                                filename: str):
    """Штатная медиа-отправка тем же egress-контуром (без caption)."""
    from aiogram.types import BufferedInputFile
    from services import telegram_send
    photo = BufferedInputFile(bytes(content or b""),
                              filename=filename or "artifact.png")
    return await telegram_send.send_photo_with_id(bot, chat_id, photo)


def _emit_reconciled(*, asset_id: str, chat_id: int, outcome: str,
                     reason_code: str) -> None:
    # reason_code здесь — словарь сверки (не §17.2), поэтому он едет в
    # usage_json: закрытый набор MCA-13 не расширяется (никаких
    # `unmapped:<sha>`-предупреждений на каждом проходе).
    try:
        from services import mca_events as me
        me.emit_mca_event(
            "action_delivery_reconciled", outcome=outcome,
            component="action.runtime", stage="delivery",
            reason_code=None, chat_id=int(chat_id or 0) or None,
            entity_ids={"asset_id": str(asset_id or "")},
            usage_json={"code": str(reason_code or "")})
    except Exception:
        return


async def ensure_media_receipts(db, *, chat_id: int, ctx, correlation_id=None
                                ) -> int:
    """Дописать durable-квитанции артефактов, доставленных В ЭТОМ ходе.

    Точка вызова — медиа-ветка завершения хода (AR-C4): факт подтверждённой
    доставки известен из typed-выходов шага (`ArtifactRef` + `DeliveryReceipt`).
    Штатную запись делает AR-C3 сразу после send; если она потерялась, сверка
    после рестарта увидела бы «артефакт без квитанции» и могла бы отправить то
    же изображение второй раз. Здесь дописывается РОВНО недостающая строка
    (id/asset, без текста и байтов). Возвращает число дописанных строк."""
    if db is None or ctx is None:
        return 0
    receipt = getattr(ctx, "action_delivery_receipt", None) or {}
    try:
        tg_id = int((receipt or {}).get("tg_message_id") or 0)
    except (TypeError, ValueError):
        tg_id = 0
    if not tg_id:
        return 0
    bucket = getattr(ctx, "action_runtime_outputs", None)
    if not isinstance(bucket, dict):
        return 0
    written = 0
    for outputs in bucket.values():
        for ref in (getattr(outputs, "artifacts", ()) or ()):
            asset_id = str(getattr(ref, "ref_id", "") or "")
            if not asset_id:
                continue
            content_ref = f"artifact:{asset_id}"
            try:
                cursor = await db.db.execute(
                    "SELECT 1 FROM mca_bot_outputs WHERE chat_id = ? "
                    "AND content_ref = ? LIMIT 1",
                    (int(chat_id), content_ref))
                exists = await cursor.fetchone()
            except Exception:
                logger.debug("[ar-c4] receipt lookup failed", exc_info=True)
                continue
            if exists is not None:
                continue
            try:
                from services import bot_output_ledger
                await bot_output_ledger.record_media_output(
                    db, chat_id=int(chat_id), tg_message_id=tg_id,
                    asset_id=asset_id, correlation_id=correlation_id,
                    source_feature="image_generation")
                written += 1
            except Exception:
                logger.debug("[ar-c4] receipt backfill failed", exc_info=True)
    return written


async def reconcile_media_deliveries(db, *, bot, pg=None,
                                     now: float | None = None,
                                     grace_seconds: int =
                                     DEFAULT_MEDIA_GRACE_SECONDS,
                                     window_seconds: int =
                                     DEFAULT_MEDIA_WINDOW_SECONDS,
                                     link_window_seconds: int =
                                     DEFAULT_MEDIA_LINK_WINDOW_SECONDS,
                                     limit: int = 50,
                                     send=None) -> dict:
    """Сверка «произведено, но не доставлено» (restart/uncertain/revoke).

    Для каждого артефакта без ledger-квитанции:
      * нет durable-попытки → захват (fencing) и РОВНО ОДНА доставка тех же
        байтов, затем один commit и квитанция с реальным `tg_message_id`;
      * попытка уже была → НИЧЕГО не отправляем: `committed` без
        `delivery_failed` → `receipt_missing` (сообщение уже доставлено),
        иначе `delivery_unknown`; резерв закрывается один раз;
      * отменено (`cancelled`) → run остаётся cancelled, артефакт помечен
        `not_delivered`, отправки нет;
      * неоднозначная денежная пара → пропуск без действий.

    Платный провайдер здесь НЕ вызывается ни на одном пути. Возвращает
    счётчики исходов (для наблюдения/тестов)."""
    summary = {"candidates": 0, "delivered": 0, "delivery_unknown": 0,
               "receipt_missing": 0, "cancelled": 0, "skipped": 0,
               "failed": 0}
    if db is None or getattr(db, "db", None) is None:
        return summary
    ts = float(now if now is not None else time.time())
    candidates = await _undelivered_artifacts(
        db, now=ts, grace_seconds=grace_seconds,
        window_seconds=window_seconds, limit=limit)
    if not candidates:
        return summary
    from services import worker_budget
    created_from = datetime.datetime.fromtimestamp(
        ts - max(0, int(window_seconds)), tz=datetime.timezone.utc)
    created_to = datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc)
    rows = await worker_budget.reservation_rows(
        pg, created_from=created_from, created_to=created_to,
        limit=max(int(limit) * 4, 50))
    sender = send or _default_media_sender
    store = TaskJobStore(db)
    for candidate in candidates:
        summary["candidates"] += 1
        asset_id = str(candidate.get("asset_id") or "")
        chat_id = int(candidate.get("chat_id") or 0)
        reservation = _pair_reservation(
            candidate, rows, link_window_seconds=link_window_seconds)
        if reservation is None:
            summary["skipped"] += 1
            _emit_reconciled(asset_id=asset_id, chat_id=chat_id,
                             outcome="skipped",
                             reason_code=REASON_AMBIGUOUS_MONEY_LINK)
            continue
        idem_key = str(reservation.get("reservation_key") or "")
        if int(reservation.get("chat_id") or 0) != chat_id:
            summary["skipped"] += 1
            _emit_reconciled(asset_id=asset_id, chat_id=chat_id,
                             outcome="skipped",
                             reason_code=REASON_SCOPE_MISMATCH)
            continue
        # Деньги — источник истины о том, состоялась ли отправка:
        # `committed` = отправка уже подтверждена штатным AR-C3-порядком
        # (commit идёт ДО ledger-записи) → второй отправки нет ни при каком
        # раскладе; `reserved` = доставки ещё не было → она и есть работа.
        money_status = str(reservation.get("status") or "")
        if money_status == "committed":
            outcome = await _settle_settled_money(
                db, store=store, asset_id=asset_id, chat_id=chat_id,
                idem_key=idem_key, reservation=reservation, pg=pg,
                correlation_id=str(candidate.get("message_key") or "") or None)
            summary[outcome] += 1
            continue
        if money_status != "reserved":
            summary["skipped"] += 1
            continue
        plan = await plan_media_delivery(
            db, asset_id=asset_id, chat_id=chat_id, idem_key=idem_key,
            correlation_id=str(candidate.get("message_key") or "") or None)
        if not plan.get("job_id"):
            summary["skipped"] += 1
            continue
        token = int(plan.get("fencing_token") or 0)
        job_id = str(plan.get("job_id") or "")
        if not plan.get("claimed"):
            outcome = await _settle_attempted(
                db, store=store, plan=plan, reservation=reservation,
                asset_id=asset_id, chat_id=chat_id, pg=pg)
            summary[outcome] += 1
            continue
        outcome = await _deliver_once(
            db, store=store, job_id=job_id, token=token, asset_id=asset_id,
            chat_id=chat_id, idem_key=idem_key, reservation=reservation,
            bot=bot, pg=pg, send=sender)
        summary[outcome] += 1
    return summary


async def _settle_settled_money(db, *, store, asset_id: str, chat_id: int,
                                idem_key: str, reservation: dict, pg,
                                correlation_id: str | None = None) -> str:
    """Артефакт без квитанции, но деньги уже закрыты (`committed`).

    Отправка состоялась (commit штатно идёт ДО ledger-записи), поэтому
    повторной отправки нет: фиксируется durable-след сверки —
    `receipt_missing` (доставлено, ledger потерян) или `delivery_unknown`
    (исход отправки был неизвестен уже при штатном commit)."""
    plan = await plan_media_delivery(
        db, asset_id=asset_id, chat_id=chat_id, idem_key=idem_key,
        correlation_id=correlation_id)
    if not plan.get("job_id"):
        return "skipped"
    if not plan.get("claimed"):
        return await _settle_attempted(
            db, store=store, plan=plan, reservation=reservation,
            asset_id=asset_id, chat_id=chat_id, pg=pg)
    delivery_failed = bool(reservation.get("delivery_failed"))
    reason = (DELIVERY_UNKNOWN_REASON if delivery_failed
              else REASON_RECEIPT_MISSING)
    await store.finish(
        str(plan.get("job_id") or ""), status=JOB_INTERRUPTED,
        reason_code=reason, result_ref=f"artifact:{asset_id}", recovery=True,
        fencing_token=int(plan.get("fencing_token") or 0))
    _emit_reconciled(asset_id=asset_id, chat_id=chat_id, outcome="skipped",
                     reason_code=reason)
    return "delivery_unknown" if delivery_failed else "receipt_missing"


async def _settle_attempted(db, *, store, plan: dict, reservation: dict,
                            asset_id: str, chat_id: int, pg) -> str:
    """Исход для артефакта, у которого попытка уже состоялась (без отправки)."""
    status = str(plan.get("status") or "")
    if status == JOB_CANCELLED:
        await _mark_not_delivered(
            db, job_id=str(plan.get("job_id") or ""),
            fencing_token=int(plan.get("fencing_token") or 0),
            asset_id=asset_id, reason=REASON_CANCELLED_BEFORE_DELIVERY)
        await _close_reservation(pg, str(reservation.get("reservation_key")
                                         or ""), delivery_failed=True)
        _emit_reconciled(asset_id=asset_id, chat_id=chat_id,
                         outcome="cancelled",
                         reason_code=REASON_ARTIFACT_NOT_DELIVERED)
        return "cancelled"
    if status == JOB_COMPLETED:
        # Доставка уже подтверждена durable-строкой; переписывать итог нечем
        # и незачем (повторной отправки нет).
        _emit_reconciled(asset_id=asset_id, chat_id=chat_id,
                         outcome="skipped",
                         reason_code=REASON_RECEIPT_MISSING)
        return "receipt_missing"
    if status == JOB_FAILED:
        row = plan.get("row") or {}
        prior = str(row.get("reason_code") or row.get("error_code") or "")
        if REASON_ARTIFACT_MISSING in (
                str(row.get("reason_code") or ""),
                str(row.get("error_code") or "")):
            # Настоящий терминал «байтов нет»: `_deliver_once` уже закрыл
            # резерв с delivery_failed — второй записи нет, причина честная.
            _emit_reconciled(asset_id=asset_id, chat_id=chat_id,
                             outcome="failed",
                             reason_code=REASON_ARTIFACT_MISSING)
            return "failed"
        # F1 (review AR-C4 r1): production-reaper (`mca_watchdog` →
        # `takeover_stale`) завершает ЗАХВАЧЕННУЮ попытку как
        # `failed/attempts_exhausted`. Для медиа-доставки это НЕ «результат
        # пропал», а НЕИЗВЕСТНЫЙ исход отправки: резерв закрывается ровно
        # одним commit(delivery_failed=True), строка получает честный
        # `interrupted/delivery_unknown`. Слепого повтора и повторной
        # генерации нет; ложный `artifact_missing` не эмитится.
        if prior:
            logger.info("[ar-c4] reaper terminal on media delivery | "
                        "asset=%s | prior=%s", asset_id, prior)
        return await _settle_unknown_outcome(
            store=store, plan=plan, reservation=reservation,
            asset_id=asset_id, chat_id=chat_id, pg=pg)
    if status == JOB_RUNNING:
        # Попытку держит ЖИВОЙ доставщик (heartbeat свежий — иначе строка уже
        # снята takeover'ом): сверка не вмешивается в чужую работу.
        _emit_reconciled(asset_id=asset_id, chat_id=chat_id, outcome="skipped",
                         reason_code="attempt_in_progress")
        return "skipped"
    return await _settle_unknown_outcome(
        store=store, plan=plan, reservation=reservation, asset_id=asset_id,
        chat_id=chat_id, pg=pg)


async def _settle_unknown_outcome(*, store, plan: dict, reservation: dict,
                                  asset_id: str, chat_id: int, pg,
                                  reason: str = DELIVERY_UNKNOWN_REASON) -> str:
    """Неизвестный исход доставки: без отправки, один честный терминал.

    Деньги: открытый резерв закрывается ровно одним
    `commit(delivery_failed=True)`; уже закрытый `committed` без
    `delivery_failed` означает подтверждённую отправку с потерянной
    ledger-строкой → `receipt_missing`. Повторной отправки и платного вызова
    здесь нет ни на одном пути; `delivery_unknown` пишется и в `reason_code`,
    и в `error_code` — существующий guard F-S5A-01/F-S5B-01 запрещает
    resume/retry/re-arm такой строки."""
    reservation_status = str(reservation.get("status") or "")
    delivery_failed = bool(reservation.get("delivery_failed"))
    await _close_reservation(pg, str(reservation.get("reservation_key") or ""),
                             delivery_failed=True)
    receipt_missing = (reservation_status == "committed"
                       and not delivery_failed)
    code = (REASON_RECEIPT_MISSING if receipt_missing
            else str(reason or DELIVERY_UNKNOWN_REASON))
    await store.finish(
        str(plan.get("job_id") or ""), status=JOB_INTERRUPTED,
        reason_code=code,
        error_code=(None if receipt_missing else code),
        result_ref=f"artifact:{asset_id}", recovery=True)
    _emit_reconciled(asset_id=asset_id, chat_id=chat_id, outcome="skipped",
                     reason_code=code)
    return "receipt_missing" if receipt_missing else "delivery_unknown"


async def _deliver_once(db, *, store, job_id: str, token: int, asset_id: str,
                        chat_id: int, idem_key: str, reservation: dict,
                        bot, pg, send) -> str:
    """Одна доставка уже произведённого артефакта (без провайдера/генерации)."""
    from services import image_generation
    from services import mca_intents

    # 1) Право на отправку: строка не отменена/не отобрана (fencing).
    row = await store.get(job_id)
    if row is None or str(row.get("status") or "") != JOB_RUNNING \
            or int(row.get("fencing_token") or 0) != int(token):
        await _mark_not_delivered(
            db, job_id=job_id, fencing_token=token, asset_id=asset_id,
            reason=REASON_CANCELLED_BEFORE_DELIVERY)
        await _close_reservation(pg, idem_key, delivery_failed=True)
        _emit_reconciled(asset_id=asset_id, chat_id=chat_id,
                         outcome="cancelled",
                         reason_code=REASON_ARTIFACT_NOT_DELIVERED)
        return "cancelled"
    # 2) Модуль мог быть выключен между производством и доставкой.
    try:
        module_on = bool(await image_generation.resolve_module_enabled(chat_id))
    except Exception:
        module_on = True
    if not module_on:
        await _mark_not_delivered(
            db, job_id=job_id, fencing_token=token, asset_id=asset_id,
            reason=REASON_MODULE_DISABLED)
        await _close_reservation(pg, idem_key, delivery_failed=True)
        _emit_reconciled(asset_id=asset_id, chat_id=chat_id,
                         outcome="skipped", reason_code=REASON_MODULE_DISABLED)
        return "skipped"
    # 3) Единый пред-отправочный слой (существующий SendRecheck).
    outcome = mca_intents.recheck_before_delivery(
        context=mca_intents.RecheckContext(enabled=True))
    if not outcome.proceed:
        await _mark_not_delivered(
            db, job_id=job_id, fencing_token=token, asset_id=asset_id,
            reason=str(outcome.reason_code or REASON_CANCELLED_BEFORE_DELIVERY))
        await _close_reservation(pg, idem_key, delivery_failed=True)
        _emit_reconciled(asset_id=asset_id, chat_id=chat_id,
                         outcome="cancelled",
                         reason_code=str(outcome.reason_code
                                         or REASON_CANCELLED_BEFORE_DELIVERY))
        return "cancelled"
    # 4) Байты ТОГО ЖЕ артефакта (платного вызова нет).
    artifact = image_generation.load_artifact_bytes(asset_id, chat_id=chat_id)
    if artifact is None:
        await store.finish(job_id, status=JOB_FAILED,
                           reason_code=REASON_ARTIFACT_MISSING,
                           result_ref=f"artifact:{asset_id}",
                           recovery=True, fencing_token=token)
        await _close_reservation(pg, idem_key, delivery_failed=True)
        _emit_reconciled(asset_id=asset_id, chat_id=chat_id,
                         outcome="failed",
                         reason_code=REASON_ARTIFACT_MISSING)
        return "failed"
    # 4.5) Последняя проверка права отправки НЕПОСРЕДСТВЕННО перед send:
    # отмена/revoke, пришедшая во время recheck, обязана остановить доставку
    # (COMP-16) — fenced-чтение той же durable-строки.
    row = await store.get(job_id)
    if row is None or str(row.get("status") or "") != JOB_RUNNING \
            or int(row.get("fencing_token") or 0) != int(token):
        await _mark_not_delivered(
            db, job_id=job_id, fencing_token=token, asset_id=asset_id,
            reason=REASON_CANCELLED_BEFORE_DELIVERY)
        await _close_reservation(pg, idem_key, delivery_failed=True)
        _emit_reconciled(asset_id=asset_id, chat_id=chat_id,
                         outcome="cancelled",
                         reason_code=REASON_ARTIFACT_NOT_DELIVERED)
        return "cancelled"
    # 5) Ровно одна отправка.
    try:
        message_id = await send(bot, chat_id, artifact.content,
                                artifact.filename)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.warning("[ar-c4] redelivery failed | chat=%s | error=%s",
                       chat_id, type(exc).__name__)
        await _close_reservation(pg, idem_key, delivery_failed=True)
        await store.finish(job_id, status=JOB_INTERRUPTED,
                           reason_code=DELIVERY_UNKNOWN_REASON,
                           result_ref=f"artifact:{asset_id}",
                           recovery=True, fencing_token=token)
        _emit_reconciled(asset_id=asset_id, chat_id=chat_id,
                         outcome="skipped",
                         reason_code=DELIVERY_UNKNOWN_REASON)
        return "delivery_unknown"
    # 6) Подтверждённая отправка → один commit и квитанция.
    await _close_reservation(pg, idem_key, delivery_failed=False)
    receipt_id = None
    if message_id is not None:
        try:
            from services import bot_output_ledger
            receipt_id = await bot_output_ledger.record_media_output(
                db, chat_id=chat_id, tg_message_id=int(message_id),
                asset_id=asset_id,
                correlation_id=str(reservation.get("reservation_key") or ""),
                source_feature="image_recovery")
        except Exception:      # pragma: no cover - квитанция не рвёт доставку
            receipt_id = None
    await store.finish(
        job_id, status=JOB_COMPLETED, reason_code=REASON_MEDIA_DELIVERED,
        result_ref=f"artifact:{asset_id}", recovery=True,
        fencing_token=token)
    _emit_reconciled(asset_id=asset_id, chat_id=chat_id, outcome="success",
                     reason_code=REASON_MEDIA_DELIVERED)
    logger.info("[ar-c4] artifact redelivered | chat=%s | message_id=%s | "
                "receipt=%s", chat_id, message_id, receipt_id)
    return "delivered"
