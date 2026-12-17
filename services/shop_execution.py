"""EPIC-SHOP-01 — ``shop_order_execute`` worker.

Оплаченный/бесплатно-авторизованный заказ уже стоит в ``task_jobs``
(owner ``shop``, kind ``shop_order_execute``); этот модуль — единственный
потребитель этой очереди. Он не создаёт второй планировщик и не обходит
grants:

1. забирает только свои queued-задачи с fencing-token;
2. перед эффектом проверяет durable ``managed_action_gate`` (emergency stop,
   отмена managed action, чужой scope);
3. переводит заказ в ``executing`` и идемпотентно вызывает
   ``consume_for_action`` на том же ``DatabaseService``, что и выдача grant;
4. пишет durable checkpoint ``effect_started`` ДО внешнего эффекта и
   ``effect_done`` после; после рестарта незавершённый внешний эффект не
   повторяется вслепую, а заказ честно проваливается с полным возвратом;
5. терминальный исход пишется в ``task_jobs`` только после durable-состояния
   заказа; повторный job не исполняет эффект второй раз.

Ошибка gate/consume/исполнителя не исполняет действие: платный заказ
переходит в ``failed`` + refund-pending/outbox, бесплатный — в ``cancelled``.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import logging
import os
import time
import uuid
import weakref
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable, Mapping, Protocol

from services.shop_catalog import ProductKey, ProductScope
from services.shop_grants import ConsumeOutcome
from services.shop_outcome_reaction import (
    OUTCOME_COMPLETED,
    OUTCOME_REFUND_ATTENTION,
)
from services.shop_orders import (
    Order,
    OrderService,
    OrderStatus,
    RefundRecord,
)
from services.shop_runtime import SHOP_JOB_KIND, SHOP_JOB_OWNER
from services.stars_payments import LedgerEntry, LedgerKind
from services.task_supervisor import JobHeartbeat, TaskJobStore

logger = logging.getLogger(__name__)

SHOP_EXECUTE_POLL_SECONDS = 2.0
SHOP_EXECUTE_BATCH = 3
SHOP_EXECUTE_TIMEOUT_SECONDS = 30.0
SHOP_EXECUTE_STALE_SECONDS = 60
SHOP_EXECUTE_RECOVERY_SECONDS = 30.0
SHOP_EXECUTE_SWEEP_SECONDS = 300.0
#: IMAGE-STARS-CREDITS: зависший free/paid резерв старше порога освобождается
#: штатной maintenance-сверкой (не второй планировщик).
IMAGE_CREDIT_STALE_SECONDS = 900
CHECKPOINT_EFFECT_STARTED = "effect_started"
CHECKPOINT_EFFECT_DONE = "effect_done"
#: Ссылка на доставленный артефакт в терминальном cursor'е: recovery берёт из
#: него ``execution_ref=artifact:<asset_id>``, совпадающий с receipt'ом, а не
#: job id. Формат: ``effect_done:<asset_id>``; голый ``effect_done`` — legacy.
CHECKPOINT_EFFECT_DONE_PREFIX = "effect_done:"
#: Внешний эффект произведён (например, изображение уже сгенерировано), но
#: доставка ещё не подтверждена. Рестарт доставляет ТОТ ЖЕ артефакт, не
#: повторяя платный provider-call. Формат: ``effect_produced:<artifact_ref>``.
CHECKPOINT_EFFECT_PRODUCED_PREFIX = "effect_produced:"
#: Durable pre-send marker: выставлен непосредственно ПЕРЕД внешней отправкой.
#: Если после рестарта receipt'а нет, повторный send вслепую запрещён —
#: честный исход ``refund_attention``/support. Формат:
#: ``effect_delivering:<artifact_ref>``.
CHECKPOINT_EFFECT_DELIVERING_PREFIX = "effect_delivering:"
#: Durable pre-send marker для эффекта, который ещё НЕ является доставкой
#: (например, публикация нативного опроса модерации): доставкой считается
#: только фактически выполненное действие. Такой cursor не создаёт delivery
#: hold и не разрешает повторный send вслепую. Формат:
#: ``effect_pending:<ref>``.
CHECKPOINT_EFFECT_PENDING_PREFIX = "effect_pending:"
#: Результат обработчика «принято, но доставка завершится позже» (внешний
#: опрос/голосование). Worker фиксирует execution_ref и оставляет заказ в
#: ``executing``: delivery подтверждает владелец эффекта после фактического
#: действия. Формат возврата: ``pending:<ref>``.
PENDING_RESULT_PREFIX = "pending:"
#: Durable, non-cancellable pre-send hold. Записывается ДО внешней отправки
#: и переживает любой последующий сбой записи attention-исхода; пока hold
#: активен, ни один путь (`_fail_order`, orphan-sweep, timeout) не имеет
#: права автоматически вернуть Stars. Формат ключа:
#: ``shop-delivery-hold:<order_id>:<charge_id>``.
DELIVERY_HOLD_KEY_PREFIX = "shop-delivery-hold:"
LEASE_PAYLOAD_KEY = "execution_lease"
#: Reason codes, при которых исход внешнего эффекта не доказан. Заказ
#: завершается ``refund_attention`` (ручная сверка), а не автоматическим
#: возвратом за возможно оказанную услугу.
_ATTENTION_REASON_CODES = frozenset({"delivery_unknown", "outcome_unknown"})
#: Терминальный исход оплаченного поручения, где часть обещанных запусков не
#: выполнилась. Это не автоматический возврат и не «не выполнено целиком»:
#: исполненная часть не отменяется, деньги уходят на ручную сверку, а
#: покупатель получает честный текст, различающий эти состояния.
REASON_TASK_RUNS_INCOMPLETE = "task_runs_incomplete"
#: Срок, после которого заказ, оставшийся `paid`/`authorized_unpaid`/
#: `executing` без активного job, честно проваливается с возвратом.
_ORPHANABLE_STATUSES = (
    OrderStatus.PAID,
    OrderStatus.AUTHORIZED_UNPAID,
    OrderStatus.EXECUTING,
)

# F1: durable identity процесса. `_PROCESS_TOKEN` отличает рестарт даже при
# переиспользованном PID; `_PROCESS_STARTED` исключает ложное «жив» для чужого
# процесса с тем же PID. WeakSet живых worker-объектов этого процесса решает ту
# же задачу внутри process без ожидания heartbeat.
#
# Идентичность старта берётся из стабильного источника. На Linux это field 22
# (`starttime`, тики с момента загрузки) из `/proc/<pid>/stat`: он не зависит от
# изменений wall-clock и от того, насколько psutil/create_time «плывёт» на
# виртуализированном хосте. Прежний допуск ±2 с по `create_time` мог скрыть
# живой процесс и привести к краже его job'а. Только вне Linux используется
# `create_time` psutil (с прежним допуском для legacy-строк).
try:                                    # psutil — заявленная зависимость
    import psutil as _psutil
except Exception:                       # pragma: no cover — defensive
    _psutil = None


def _proc_identity(pid: int) -> tuple[int, str] | None:
    """`(starttime_ticks, state)` из `/proc/<pid>/stat`; None вне Linux."""
    try:
        with open(f"/proc/{int(pid)}/stat", "rb") as handle:
            data = handle.read()
    except OSError:
        return None
    # Поле 2 (comm) может содержать пробелы и скобки; поля снова идут после
    # ПОСЛЕДНЕЙ ')'. Поле 3 — state (data[0]), поле 22 — starttime (data[19]).
    end = data.rfind(b")")
    if end < 0:
        return None
    try:
        fields = data[end + 2:].split()
        return int(fields[19]), fields[0].decode("ascii", "replace")
    except (IndexError, ValueError):
        return None


def _process_start_identity(pid: int) -> int | float | None:
    """Стабильная identity процесса: тики `/proc` либо `create_time` psutil."""
    proc = _proc_identity(pid)
    if proc is not None:
        return proc[0]
    if _psutil is not None:
        try:
            return float(_psutil.Process(int(pid)).create_time())
        except Exception:               # pragma: no cover — defensive
            return None
    return None


def _is_tick_identity(value) -> bool:
    """Тики `/proc` сериализуются как int; legacy `started` — float."""
    return isinstance(value, int) and not isinstance(value, bool)


_PROCESS_TOKEN = uuid.uuid4().hex
_PROCESS_PID = os.getpid()
_PROCESS_STARTED = _process_start_identity(_PROCESS_PID)
if _PROCESS_STARTED is None:            # pragma: no cover — defensive
    _PROCESS_STARTED = time.time()
_LIVE_WORKERS: "weakref.WeakSet[ShopOrderExecuteWorker]" = weakref.WeakSet()


def _pid_alive(pid, started) -> bool:
    """Жив ли чужой процесс с этой identity (без доверия к heartbeat).

    Если `started` — тики `/proc`, совпадение starttime доказывает, что это
    тот же самый процесс: никакой временной допуск не нужен и не может
    ошибочно объявить живой процесс мёртвым. Legacy-значение `create_time`
    (float) сверяется через psutil с прежним допуском.
    """
    try:
        pid_int = int(pid)
    except (TypeError, ValueError):
        return False
    if pid_int <= 0:
        return False
    proc = _proc_identity(pid_int)
    if proc is not None and (started is None or _is_tick_identity(started)):
        ticks, state = proc
        if _is_tick_identity(started) and int(started) != ticks:
            return False            # PID переиспользован другим процессом
        return state != "Z"         # zombie считается мёртвым
    if _psutil is not None:
        try:
            proc = _psutil.Process(pid_int)
            if started is not None and not _is_tick_identity(started):
                try:
                    if abs(float(proc.create_time()) - float(started)) > 2.0:
                        return False    # legacy: PID переиспользован
                except (TypeError, ValueError, OSError):
                    pass
            return (proc.is_running()
                    and proc.status() != _psutil.STATUS_ZOMBIE)
        except Exception:               # no such process / access denied
            return False
    if os.name == "nt":                 # без psutil доказать нельзя — fail-closed
        return False
    try:
        os.kill(pid_int, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


class ShopEffectUnavailable(RuntimeError):
    """Для продукта нет зарегистрированного реального исполнителя."""


class ShopEffectFailed(RuntimeError):
    """Эффект не выполнен; ``reason_code`` — R17-safe причина для заказа."""

    def __init__(self, reason_code: str):
        super().__init__(str(reason_code or "effect_failed"))
        self.reason_code = str(reason_code or "effect_failed")[:96]


EffectHandler = Callable[..., Awaitable[str | None]]
#: Owner-scoped stop seam for a just-created effect (same method the panel and
#: admin use). Optional per product; called by the worker if the order turns
#: terminal immediately after the effect returns.
EffectCancel = Callable[..., Awaitable[bool]]


def _handler_accepts(handler: EffectHandler, name: str) -> bool:
    """Принимает ли обработчик необязательный kwarg (обратная совместимость).

    Старые/тестовые обработчики с сигнатурой
    ``(order, *, grant_id, job_id, action_key)`` продолжают работать без
    изменений: новые ``checkpoint``/``resume_cursor`` передаются только тому,
    кто их объявил.
    """
    try:
        parameters = inspect.signature(handler).parameters
    except (TypeError, ValueError):        # pragma: no cover — builtins
        return False
    for parameter in parameters.values():
        if parameter.kind is inspect.Parameter.VAR_KEYWORD:
            return True
        if parameter.name == name:
            return parameter.kind in (
                inspect.Parameter.KEYWORD_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            )
    return False


class ShopEffectRegistry:
    """Карта product -> реальный исполнитель эффекта.

    Пока эффект продукта не реализован, продукт нельзя продавать: витрина и
    контекст видят ``executor_available=False``. Регистрация обработчика —
    единственный способ открыть платный checkout.
    """

    def __init__(self) -> None:
        self._handlers: dict[ProductKey, EffectHandler] = {}
        self._cancels: dict[ProductKey, EffectCancel] = {}
        self._supports: dict[ProductKey, set[str]] = {}
        self._timeouts: dict[ProductKey, float] = {}

    def register(self, product_key: ProductKey | str,
                 handler: EffectHandler,
                 *, timeout_seconds: float | None = None,
                 cancel: EffectCancel | None = None) -> None:
        key = ProductKey(product_key)
        self._handlers[key] = handler
        if cancel is None:
            self._cancels.pop(key, None)
        else:
            self._cancels[key] = cancel
        supported = set()
        for name in ("checkpoint", "resume_cursor"):
            if _handler_accepts(handler, name):
                supported.add(name)
        self._supports[key] = supported
        if timeout_seconds is not None:
            try:
                value = float(timeout_seconds)
            except (TypeError, ValueError):
                value = 0.0
            if value > 0:
                self._timeouts[key] = value
            else:
                self._timeouts.pop(key, None)

    def handler_for(
            self, product_key: ProductKey | str) -> EffectHandler | None:
        return self._handlers.get(ProductKey(product_key))

    def available(self, product_key: ProductKey | str) -> bool:
        try:
            return ProductKey(product_key) in self._handlers
        except ValueError:
            return False

    def cancel_handler_for(
            self, product_key: ProductKey | str) -> EffectCancel | None:
        return self._cancels.get(ProductKey(product_key))

    async def cancel(self, product_key: ProductKey | str, order,
                     **kwargs) -> bool:
        """Stop a just-created effect through the product's own seam."""
        cancel = self.cancel_handler_for(product_key)
        if cancel is None:
            return False
        return bool(await cancel(order, **kwargs))

    def timeout_for(self, product_key: ProductKey | str) -> float | None:
        """Per-handler execution timeout hint (provider calls > global 30s)."""
        key = ProductKey(product_key)
        if key in self._timeouts:
            return self._timeouts[key]
        handler = self.handler_for(key)
        raw = getattr(handler, "timeout_seconds", None)
        try:
            value = float(raw) if raw is not None else None
        except (TypeError, ValueError):
            return None
        return value if value and value > 0 else None

    async def execute(self, product_key: ProductKey | str, order: Order, *,
                      grant_id: str, job_id: str,
                      action_key: str,
                      resume_cursor: str = "",
                      checkpoint: Callable[[str], Awaitable[bool]]
                      | None = None) -> str | None:
        key = ProductKey(product_key)
        handler = self.handler_for(key)
        if handler is None:
            raise ShopEffectUnavailable(key.value)
        extras: dict = {}
        supported = self._supports.get(key, set())
        if "resume_cursor" in supported:
            extras["resume_cursor"] = str(resume_cursor or "")
        if "checkpoint" in supported and checkpoint is not None:
            extras["checkpoint"] = checkpoint
        return await handler(order, grant_id=grant_id, job_id=job_id,
                             action_key=action_key, **extras)


_DEFAULT_EFFECTS = ShopEffectRegistry()


def default_effect_registry() -> ShopEffectRegistry:
    """Process-wide registry shared by bot wiring and effect slices."""
    return _DEFAULT_EFFECTS


def register_effect(product_key: ProductKey | str,
                    handler: EffectHandler,
                    *, timeout_seconds: float | None = None,
                    cancel: EffectCancel | None = None) -> None:
    """Register a real product effect for the shop executor."""
    _DEFAULT_EFFECTS.register(product_key, handler,
                              timeout_seconds=timeout_seconds, cancel=cancel)


class ShopExecutionGrantsPort(Protocol):
    async def managed_action_gate(self, action_ref: str,
                                  scope_key: str) -> tuple[bool, str]: ...

    async def consume_for_action(self, grant_id: str,
                                 action_key: str) -> ConsumeOutcome: ...


@dataclass(frozen=True)
class ShopExecutionResult:
    job_id: str
    order_id: str | None
    status: str
    reason: str = ""
    executed: bool = False


class ShopOrderExecuteWorker:
    """Bounded polling consumer for the existing ``task_jobs`` shop queue."""

    def __init__(self, *, store, orders: OrderService,
                 grants: ShopExecutionGrantsPort,
                 effects: ShopEffectRegistry, db,
                 poll_seconds: float = SHOP_EXECUTE_POLL_SECONDS,
                 batch: int = SHOP_EXECUTE_BATCH,
                 timeout_seconds: float = SHOP_EXECUTE_TIMEOUT_SECONDS,
                 stale_seconds: int = SHOP_EXECUTE_STALE_SECONDS,
                 recovery_interval_seconds: float =
                 SHOP_EXECUTE_RECOVERY_SECONDS,
                 executing_sweep_seconds: float = SHOP_EXECUTE_SWEEP_SECONDS,
                 heartbeat_interval_seconds: float | None = None,
                 instance_id: str | None = None,
                 pending_guard=None,
                 extra_maintainers: tuple | list = (),
                 supersede_handler=None,
                 notifier=None,
                 outcome_notifier=None,
                 now_fn=None) -> None:
        self._store = store
        self._orders = orders
        self._grants = grants
        self._effects = effects
        self._jobs = TaskJobStore(db)
        self._db = db
        self._supersede_handler = supersede_handler
        #: Optional in-character line next to a real shop outcome event.  It
        #: runs outside the execution job/transaction (background task), so a
        #: slow/failed LLM can never delay or fail settlement.  The
        #: deterministic panel/report text is the source of truth.
        self._outcome_notifier = outcome_notifier
        self._outcome_tasks: set = set()
        #: Optional buyer-facing notice for a task that reached a terminal
        #: directive state without delivering (live defect P2: an accepted
        #: task must never be cancelled silently). It is not a second delivery
        #: path: it only reports the honest failure to the order chat.
        self._notifier = notifier
        self._poll_seconds = max(0.05, float(poll_seconds))
        self._batch = max(1, int(batch))
        self._timeout = max(0.1, float(timeout_seconds))
        self._stale_seconds = max(1, int(stale_seconds))
        self._recovery_interval = max(1.0, float(recovery_interval_seconds))
        self._sweep_seconds = max(1.0, float(executing_sweep_seconds))
        self._heartbeat_interval = heartbeat_interval_seconds
        self.instance_id = str(instance_id or uuid.uuid4().hex)
        # Optional predicate: заказ с принятым внешним эффектом (например,
        # опубликованным нативным опросом) не является orphan'ом, пока его
        # владелец не завершит delivery/recovery.
        self._pending_guard = pending_guard
        self._extra_maintainers = tuple(extra_maintainers or ())
        self._stopped = False
        self._now_fn = now_fn or (lambda: datetime.now(timezone.utc))
        self._task: asyncio.Task | None = None
        self._register()

    # --- lifecycle ------------------------------------------------------
    def _register(self) -> None:
        if not self._stopped:
            _LIVE_WORKERS.add(self)

    def close(self) -> None:
        """Пометить worker мёртвым (без async shutdown).

        Используется тестами и аварийным путём; после `close()` его
        `running`-job'ы считаются осиротевшими и подбираются рестартом.
        Optional outcome reactions are cancelled: they are best-effort and must
        not outlive the worker's event loop.
        """
        self._stopped = True
        self._cancel_outcome_tasks()
        try:
            _LIVE_WORKERS.discard(self)
        except Exception:               # pragma: no cover — defensive
            pass

    def _cancel_outcome_tasks(self) -> None:
        for task in tuple(self._outcome_tasks):
            task.cancel()
        self._outcome_tasks.clear()

    @property
    def lease(self) -> dict:
        """Durable identity владельца, записываемая в `task_jobs.payload`."""
        return {
            "instance": self.instance_id,
            "pid": _PROCESS_PID,
            "process": _PROCESS_TOKEN,
            "started": _PROCESS_STARTED,
        }

    def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stopped = False
        self._register()
        self._task = asyncio.create_task(self._loop(),
                                         name="shop_order_execute")

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is None or task.done():
            self.close()
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        finally:
            self.close()

    # --- optional shop-outcome reaction ---------------------------------
    def _notify_outcome(self, order: Order | None, kind: str) -> None:
        """Schedule one optional personality line outside the job transaction.

        Never awaited by execution/settlement: a slow or broken LLM must not
        extend a job lease or change an order outcome.  Delivery is
        best-effort; the deterministic factual report already exists.
        """
        notifier = self._outcome_notifier
        if notifier is None or order is None or not kind:
            return
        try:
            result = notifier(order, kind)
        except Exception:      # noqa: BLE001 — optional, never blocks
            logger.info("[shop] outcome notifier failed to start | order=%s",
                        getattr(order, "order_id", "-"), exc_info=True)
            return
        if not inspect.isawaitable(result):
            return
        try:
            task = asyncio.create_task(result)
        except RuntimeError:   # no running loop (sync tests/tooling)
            return
        self._outcome_tasks.add(task)

        def _done(finished) -> None:
            self._outcome_tasks.discard(finished)
            try:
                finished.exception()
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                logger.info("[shop] outcome notifier failed | order=%s",
                            getattr(order, "order_id", "-"), exc_info=True)

        task.add_done_callback(_done)

    def notify_outcome(self, order: Order | None, kind: str) -> None:
        """Public scheduler used by a product effect's real user-facing stage.

        It is the same optional notifier contour; it only exposes the existing
        background scheduling to the vote lifecycle's publication seam.
        """
        self._notify_outcome(order, kind)

    async def flush_outcome_notifications(self) -> None:
        """Await outstanding optional reactions (tests/shutdown only)."""
        while self._outcome_tasks:
            pending = tuple(self._outcome_tasks)
            await asyncio.gather(*pending, return_exceptions=True)

    async def _loop(self) -> None:
        try:
            await self.maintain()
        except asyncio.CancelledError:
            raise
        except Exception:      # noqa: BLE001 — старт не должен падать
            logger.warning("[shop] execute startup maintenance failed",
                           exc_info=True)
        last_maintenance = time.monotonic()
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:      # noqa: BLE001 — consumer не должен умирать
                logger.warning("[shop] execute tick failed", exc_info=True)
            if time.monotonic() - last_maintenance >= self._recovery_interval:
                last_maintenance = time.monotonic()
                try:
                    await self.maintain()
                except asyncio.CancelledError:
                    raise
                except Exception:      # noqa: BLE001
                    logger.warning("[shop] execute maintenance failed",
                                   exc_info=True)
            await asyncio.sleep(self._poll_seconds)

    # --- recovery -------------------------------------------------------
    async def maintain(self) -> dict:
        """Bounded periodic recovery + sweep (вызывается loop'ом и тестами)."""
        adopted = await self.recover()
        settled = await self.settle_task_orders()
        swept = await self.sweep_executing()
        replacements = 0
        try:
            replacements = len(await self.reconcile_replacements())
        except Exception:      # noqa: BLE001 — additive maintenance only
            logger.warning("[shop] replacement reconciliation failed",
                           exc_info=True)
        credits_released = 0
        try:
            from services import image_credits
            credits_released = await image_credits.reconcile_stale_reservations(
                self._db, older_than_seconds=IMAGE_CREDIT_STALE_SECONDS)
        except Exception:      # noqa: BLE001 — maintenance не должен падать
            logger.warning("[shop] image credit reconciliation failed",
                           exc_info=True)
        outcome = {"adopted": adopted, "swept": swept,
                   "credits_released": credits_released,
                   "task_settled": settled, "replacements": replacements}
        for index, maintainer in enumerate(self._extra_maintainers):
            try:
                outcome[f"extra_{index}"] = await maintainer()
            except Exception:      # noqa: BLE001 — additive maintenance only
                logger.warning("[shop] extra maintenance failed | index=%s",
                               index, exc_info=True)
        return outcome

    async def recover(self) -> list[str]:
        """Requeue own ``running`` jobs left by a previous process.

        F1: identity владельца durable в payload; job мёртвого owner'а
        подбирается немедленно, даже при свежем heartbeat. Job живого
        worker'а/процесса не забирается никогда. Для строк без identity
        (старый формат) сохраняется прежний heartbeat-порог.

        The external effect is protected by checkpoint: a job that crashed
        after ``effect_started`` will not be replayed blindly by ``tick``.
        """
        try:
            active = await self._jobs.active()
        except Exception:      # noqa: BLE001 — старт не должен падать
            logger.warning("[shop] execute recovery read failed", exc_info=True)
            return []
        now_ts = int(time.time())
        requeued: list[str] = []
        for job in active:
            if str(job.get("owner") or "") != SHOP_JOB_OWNER:
                continue
            if str(job.get("kind") or "") != SHOP_JOB_KIND:
                continue
            if str(job.get("status") or "") != "running":
                continue
            if not self._owner_is_gone(job, now_ts):
                continue
            job_id = str(job.get("job_id") or "")
            if not job_id:
                continue
            try:
                adopted = await self._jobs.adopt_running(
                    job_id,
                    expected_fencing_token=job.get("fencing_token"),
                    reason_code="shop_restart")
            except Exception:      # noqa: BLE001
                logger.warning("[shop] execute adopt failed | job=%s",
                               job_id, exc_info=True)
                continue
            if adopted:
                requeued.append(job_id)
        if requeued:
            logger.info("[shop] execute recovered | jobs=%s",
                        ",".join(requeued))
        return requeued

    def _owner_is_gone(self, job: Mapping, now_ts: int) -> bool:
        """Подобрать job, только если владелец реально потерян.

        Доказанно мёртвая identity — сразу (fresh heartbeat не спасает).
        Живая identity — только по истёкшему lease/heartbeat: живой worker
        продлевает heartbeat во время эффекта, поэтому его job не забирается.
        Строки без identity (старый формат) — по прежнему heartbeat-порогу.
        """
        lease = ShopOrderExecuteWorker._lease_of(job)
        alive = ShopOrderExecuteWorker._lease_alive(lease)
        if alive is False:
            return True
        raw = job.get("heartbeat_at")
        if raw in (None, ""):
            return True
        try:
            return int(raw) < now_ts - self._stale_seconds
        except (TypeError, ValueError):
            return True

    @staticmethod
    def _lease_of(job: Mapping) -> dict | None:
        raw = job.get("payload")
        if not raw:
            return None
        try:
            payload = json.loads(raw)
        except (TypeError, ValueError):
            return None
        if not isinstance(payload, dict):
            return None
        lease = payload.get(LEASE_PAYLOAD_KEY)
        return lease if isinstance(lease, dict) else None

    @staticmethod
    def _lease_alive(lease: Mapping | None) -> bool | None:
        """True/False для известной identity; None — identity отсутствует."""
        if not isinstance(lease, dict):
            return None
        process = str(lease.get("process") or "")
        instance = str(lease.get("instance") or "")
        if process and process == _PROCESS_TOKEN:
            if not instance:
                return None
            return any(w.instance_id == instance and not w._stopped
                       for w in list(_LIVE_WORKERS))
        if not instance and not lease.get("pid"):
            return None
        return _pid_alive(lease.get("pid"), lease.get("started"))

    # --- polling --------------------------------------------------------
    async def tick(self) -> list[ShopExecutionResult]:
        results: list[ShopExecutionResult] = []
        try:
            active = await self._jobs.active()
        except Exception:      # noqa: BLE001 — store read failure = no claim
            logger.warning("[shop] execute queue read failed", exc_info=True)
            return results
        candidates = [
            job for job in active
            if str(job.get("owner") or "") == SHOP_JOB_OWNER
            and str(job.get("kind") or "") == SHOP_JOB_KIND
            and str(job.get("status") or "") == "queued"
            and self._due(job)
        ]
        for job in candidates[:self._batch]:
            results.append(await self._run_job(job))
        return results

    @staticmethod
    def _due(job: Mapping) -> bool:
        raw = job.get("next_retry_at")
        if raw in (None, ""):
            return True
        try:
            return int(raw) <= int(datetime.now(timezone.utc).timestamp())
        except (TypeError, ValueError, OSError):
            return True

    async def _run_job(self, job: Mapping) -> ShopExecutionResult:
        job_id = str(job.get("job_id") or "")
        token = job.get("fencing_token")
        if not job_id:
            return ShopExecutionResult("", None, "failed", "missing_job_id")
        try:
            claimed = await self._jobs.mark_running(
                job_id, fencing_token=token, lease=self.lease)
        except Exception:      # noqa: BLE001
            logger.warning("[shop] execute claim failed | job=%s", job_id,
                           exc_info=True)
            return ShopExecutionResult(job_id, None, "failed", "claim_failed")
        if not claimed:
            return ShopExecutionResult(job_id, None, "skipped", "not_queued")
        fresh = await self._jobs.get(job_id) or dict(job)
        fence = fresh.get("fencing_token")
        heartbeat = JobHeartbeat.start(
            self._jobs, job_id, fencing_token=fence,
            interval_seconds=self._heartbeat_interval)
        timeout = self._job_timeout(fresh)
        try:
            outcome = await asyncio.wait_for(
                self._execute_job(fresh), timeout=timeout)
        except asyncio.TimeoutError:
            order_id = self._order_id(fresh)
            if order_id is not None:
                await self._fail_order_safe(order_id, "execution_timeout")
            outcome = ShopExecutionResult(
                job_id, order_id, "failed", "execution_timeout")
        except asyncio.CancelledError:
            raise
        except Exception:      # noqa: BLE001 — honest terminal outcome
            logger.warning("[shop] execute job crashed | job=%s", job_id,
                           exc_info=True)
            order_id = self._order_id(fresh)
            if order_id is not None:
                await self._fail_order_safe(order_id, "execution_error")
            outcome = ShopExecutionResult(
                job_id, order_id, "failed", "execution_error")
        finally:
            if heartbeat is not None:
                await heartbeat.stop()
        try:
            await self._jobs.finish(
                job_id, status=outcome.status,
                reason_code=outcome.reason or None,
                error_code=(outcome.reason or None
                            if outcome.status == "failed" else None),
                fencing_token=fence)
        except Exception:      # noqa: BLE001 — order state is primary
            logger.warning("[shop] execute finish failed | job=%s", job_id,
                           exc_info=True)
        return outcome

    # --- core -----------------------------------------------------------
    @staticmethod
    def _order_id(job: Mapping) -> str | None:
        try:
            payload = json.loads(job.get("payload") or "{}")
        except (TypeError, ValueError):
            return None
        value = payload.get("order_id") if isinstance(payload, dict) else None
        return str(value) if value else None

    def _job_timeout(self, job: Mapping) -> float:
        """Global liveness timeout, extended by a product's provider-call hint.

        A paid image provider call may legitimately exceed the 30 s queue
        liveness window; the handler declares its own bound so the worker does
        not cancel a call that then gets refunded. The hint only extends, never
        shortens, the base timeout.
        """
        timeout = self._timeout
        try:
            order_id = self._order_id(job)
            if order_id is None:
                return timeout
            order = self._store.get(order_id)
            if order is None:
                return timeout
            hint = self._effects.timeout_for(order.product_key)
        except Exception:      # noqa: BLE001 — hint must never block a job
            logger.warning("[shop] timeout hint unavailable | job=%s",
                           job.get("job_id"), exc_info=True)
            return timeout
        return max(timeout, hint) if hint else timeout

    async def _execute_job(self, job: Mapping) -> ShopExecutionResult:
        job_id = str(job.get("job_id") or "")
        try:
            payload = json.loads(job.get("payload") or "{}")
        except (TypeError, ValueError):
            return ShopExecutionResult(job_id, None, "failed",
                                       "invalid_payload")
        if not isinstance(payload, dict):
            return ShopExecutionResult(job_id, None, "failed",
                                       "invalid_payload")
        order_id = str(payload.get("order_id") or "")
        grant_id = str(payload.get("grant_id") or "")
        if not order_id or not grant_id:
            return ShopExecutionResult(job_id, order_id or None, "failed",
                                       "invalid_payload")
        order = self._store.get(order_id)
        if order is None:
            return ShopExecutionResult(job_id, order_id, "failed",
                                       "order_not_found")
        if order.status in (OrderStatus.DELIVERED, OrderStatus.REFUNDED,
                            OrderStatus.CANCELLED, OrderStatus.FAILED):
            return ShopExecutionResult(
                job_id, order_id, "completed",
                f"order_terminal:{order.status.value}")
        if order.status not in (OrderStatus.PAID,
                                OrderStatus.AUTHORIZED_UNPAID,
                                OrderStatus.EXECUTING):
            return ShopExecutionResult(job_id, order_id, "failed",
                                       "order_not_authorized")
        mismatch = self._payload_mismatch(order, payload)
        if mismatch is not None:
            await self._fail_order(order_id, mismatch)
            return ShopExecutionResult(job_id, order_id, "failed", mismatch)

        scope_key = self._scope_key(order, payload)
        action_key = f"shop:{order_id}:{grant_id}"

        # F2 stale fencing: если job уже перехвачен/переоткрыт другим
        # владельцем, старый claim не читает checkpoint, не исполняет эффект
        # и не трогает заказ (новый владелец отвечает за исход).
        try:
            current = await self._jobs.get(job_id)
        except Exception:      # noqa: BLE001 — без свежего claim нет эффекта
            logger.warning("[shop] execute fence read failed | job=%s",
                           job_id, exc_info=True)
            return ShopExecutionResult(job_id, order_id, "failed",
                                       "fencing_read_failed")
        expected_fence = int(job.get("fencing_token") or 0)
        current_fence = (int(current.get("fencing_token") or 0)
                         if current is not None else None)
        if (current is None or current_fence != expected_fence
                or str(current.get("status") or "") != "running"):
            logger.info("[shop] execute skipped stale claim | job=%s | "
                        "expected=%s current=%s", job_id, expected_fence,
                        current_fence)
            return ShopExecutionResult(job_id, order_id, "failed",
                                       "stale_fencing_token")

        readable, checkpoint = await self._read_checkpoint(job_id)
        if not readable:
            # F2: нечитаемый durable checkpoint = нельзя доказать, что эффект
            # не начинался. Повторять внешний эффект вслепую запрещено;
            # честный исход — failed + attention, refund-outbox остаётся.
            await self._fail_order(order_id, "checkpoint_unreadable",
                                   refund_attention=True)
            return ShopExecutionResult(job_id, order_id, "failed",
                                       "checkpoint_unreadable")
        if (checkpoint == CHECKPOINT_EFFECT_DONE
                or checkpoint.startswith(CHECKPOINT_EFFECT_DONE_PREFIX)):
            execution_ref = job_id
            if checkpoint.startswith(CHECKPOINT_EFFECT_DONE_PREFIX):
                asset_id = checkpoint.split(":", 1)[1].strip()
                if asset_id:
                    execution_ref = f"artifact:{asset_id}"
            if await self._confirm_delivery(
                    order_id, execution_ref=execution_ref):
                return ShopExecutionResult(job_id, order_id, "completed",
                                           "effect_already_done",
                                           executed=True)
            if execution_ref.startswith("artifact:"):
                await self._fail_order_attention_safe(
                    order_id, "delivery_record_failed")
            else:
                await self._fail_order(order_id, "delivery_record_failed")
            return ShopExecutionResult(job_id, order_id, "failed",
                                       "delivery_record_failed")
        resume_cursor = ""
        if checkpoint == CHECKPOINT_EFFECT_STARTED:
            # Внешний эффект начался, но подтверждения нет. Повторять его
            # вслепую запрещено (§4.4); честный исход — failed + возврат.
            await self._fail_order(order_id, "outcome_unknown")
            return ShopExecutionResult(job_id, order_id, "failed",
                                       "outcome_unknown")
        if (checkpoint.startswith(CHECKPOINT_EFFECT_PRODUCED_PREFIX)
                or checkpoint.startswith(
                    CHECKPOINT_EFFECT_DELIVERING_PREFIX)
                or checkpoint.startswith(CHECKPOINT_EFFECT_PENDING_PREFIX)):
            # Артефакт уже произведён (один paid provider-call). Рестарт
            # доставляет ЕГО, не вызывая провайдера снова; ``delivering``
            # дополнительно запрещает повторный send без receipt'а, а
            # ``pending`` — это уже опубликованное предложение, ожидающее
            # голосования (повторный send запрещён, delivery ещё не наступила).
            resume_cursor = checkpoint
            logger.info("[shop] execute resumes produced effect | job=%s | "
                        "order=%s", job_id, order_id)
        elif checkpoint:
            # Чужой/неизвестный cursor: доказать состояние эффекта нельзя.
            await self._fail_order(order_id, "checkpoint_unreadable",
                                   refund_attention=True)
            return ShopExecutionResult(job_id, order_id, "failed",
                                       "checkpoint_unreadable")

        gate_ok, gate_reason = await self._grants.managed_action_gate(
            job_id, scope_key)
        if not gate_ok:
            await self._fail_order(order_id, f"gate:{gate_reason or 'denied'}")
            return ShopExecutionResult(job_id, order_id, "failed",
                                       f"gate:{gate_reason or 'denied'}")

        # SHOP-AUCTION-01 (§4.4): a displaced order must never apply its
        # effect.  Read the live claim immediately before the effect; the
        # winner already holds the resource and the loser is refunded by the
        # existing failure path.
        if not self._claim_held(order):
            await self._fail_order(order_id, "claim_lost")
            return ShopExecutionResult(job_id, order_id, "failed",
                                       "claim_lost")

        order = await self._start_execution_if_needed(order, job_id)
        if order is None:
            await self._fail_order(order_id, "execution_start_failed")
            return ShopExecutionResult(job_id, order_id, "failed",
                                       "execution_start_failed")
        # The EXECUTING transition is part of the same immediate checkout step
        # as the deterministic purchase confirmation; it is an internal
        # lifecycle event, not a second user-facing stage.  A product that has
        # a real later user-facing stage (e.g. the native poll publication)
        # emits its single line at that event instead.

        consumed = await self._grants.consume_for_action(grant_id, action_key)
        if not consumed.ok:
            reason = f"grant:{consumed.reason_code or 'denied'}"
            await self._fail_order(order_id, reason)
            return ShopExecutionResult(job_id, order_id, "failed", reason)

        if not resume_cursor:
            started = await self._save_checkpoint(
                job_id, CHECKPOINT_EFFECT_STARTED, job.get("fencing_token"))
            if not started:
                # F2: checkpoint не стал durable — эффект не начинаем вовсе.
                await self._fail_order(order_id, "checkpoint_unwritable")
                return ShopExecutionResult(job_id, order_id, "failed",
                                           "checkpoint_unwritable")

        async def _checkpoint(cursor: str) -> bool:
            saved = await self._save_checkpoint(
                job_id, cursor, job.get("fencing_token"))
            if not saved:
                return False
            if str(cursor).startswith(CHECKPOINT_EFFECT_DELIVERING_PREFIX):
                # Non-cancellable delivery hold BEFORE the external send:
                # a later attention/refund-write failure or orphan sweep must
                # never auto-refund an order whose send was attempted.
                try:
                    await asyncio.to_thread(
                        self._record_delivery_hold, order, self._now())
                except Exception:      # noqa: BLE001 — caller decides outcome
                    logger.warning("[shop] delivery hold write failed | "
                                   "order=%s | job=%s", order_id, job_id,
                                   exc_info=True)
                    return False
            return True

        try:
            result_ref = await self._effects.execute(
                order.product_key, order, grant_id=grant_id, job_id=job_id,
                action_key=action_key, resume_cursor=resume_cursor,
                checkpoint=_checkpoint)
        except ShopEffectUnavailable:
            await self._fail_order(order_id, "executor_unavailable")
            return ShopExecutionResult(job_id, order_id, "failed",
                                       "executor_unavailable")
        except ShopEffectFailed as exc:
            reason = f"effect:{exc.reason_code or 'failed'}"
            attention = exc.reason_code in _ATTENTION_REASON_CODES
            transitioned = await self._fail_order(
                order_id, reason, refund_attention=attention)
            # P2: an accepted task must never close silently. A plan/schedule
            # failure is raised before any directive exists, so the directive
            # settlement (which normally reports a terminal task) never sees
            # it. Notify only when THIS failure performed the terminal
            # transition: a buyer/admin cancellation or a concurrent delivery
            # must not receive a false "task failed" notice.
            fresh = self._store.get(order_id)
            if (transitioned and fresh is not None
                    and fresh.product_key is ProductKey.TASK
                    and fresh.status in (OrderStatus.FAILED,
                                         OrderStatus.CANCELLED)):
                await self._notify_task_failure(
                    fresh, reason=reason, attention=attention)
            return ShopExecutionResult(job_id, order_id, "failed", reason)
        except Exception:      # noqa: BLE001 — effect failure is truthful
            logger.warning("[shop] effect failed | order=%s", order_id,
                           exc_info=True)
            await self._fail_order(order_id, "effect_failed")
            return ShopExecutionResult(job_id, order_id, "failed",
                                       "effect_failed")
        # The panel can cancel while the handler is inside the worker
        # checkpoint (after its last fence). Re-read the durable order and stop
        # the just-created effect through the same product seam; otherwise the
        # order would stay CANCELLED while its directive/overlay keeps firing.
        terminal = await self._terminal_after_effect(order_id)
        if terminal is not None:
            return await self._fenced_result(job_id, order_id, terminal)
        # Эффект уже выполнился: сбой записи effect_done не повторяет его —
        # при рестарте сработает effect_done/effect_produced (без повтора).
        # SHOP-AUCTION-01: record the claim reference and settle a replacement
        # BEFORE delivery/refund decisions; a failure here is retried by the
        # bounded reconciliation, never by re-applying the effect.
        try:
            await self._on_effect_applied(order, result_ref)
        except Exception:      # noqa: BLE001 — reconciliation owns the retry
            logger.warning("[shop] replacement settlement deferred | "
                           "order=%s", order_id, exc_info=True)
        if result_ref and str(result_ref).startswith(PENDING_RESULT_PREFIX):
            # Публикация принята, но фактическое действие ещё впереди
            # (голосование): это НЕ доставка. Заказ остаётся executing, а
            # delivery подтвердит владелец эффекта после реального действия.
            pending_cursor = (CHECKPOINT_EFFECT_PENDING_PREFIX
                              + str(result_ref).split(":", 1)[1])
            if not await self._save_checkpoint(
                    job_id, pending_cursor, job.get("fencing_token")):
                logger.warning("[shop] pending checkpoint not durable | "
                               "order=%s | job=%s", order_id, job_id)
            try:
                fresh = self._store.get(order_id)
                if fresh is not None and fresh.status is OrderStatus.EXECUTING:
                    await asyncio.to_thread(
                        self._orders.attach_execution_ref,
                        order_id, expected_version=fresh.version,
                        idempotency_key=f"shop-pending:{order_id}",
                        execution_ref=str(result_ref), now=self._now())
            except Exception:      # noqa: BLE001 — job outcome is primary
                logger.warning("[shop] pending execution_ref attach failed | "
                               "order=%s", order_id, exc_info=True)
            logger.info("[shop] effect pending external completion | "
                        "order=%s | ref=%s", order_id, result_ref)
            # The checkpoint write above is another cancellation window: a
            # panel cancel that lands while pending is persisted must still
            # stop the just-created directive.
            terminal = await self._terminal_after_effect(order_id)
            if terminal is not None:
                return await self._fenced_result(job_id, order_id, terminal)
            return ShopExecutionResult(job_id, order_id, "completed",
                                       "effect_pending", executed=True)
        done_cursor = CHECKPOINT_EFFECT_DONE
        if result_ref and str(result_ref).startswith("artifact:"):
            # F3: храним artifact ref в cursor'е, а не job id, чтобы recovery
            # записал тот же ``execution_ref``, что и receipt.
            done_cursor = (CHECKPOINT_EFFECT_DONE_PREFIX
                           + str(result_ref).split(":", 1)[1])
        if not await self._save_checkpoint(job_id, done_cursor,
                                           job.get("fencing_token")):
            logger.warning("[shop] effect_done checkpoint not durable | "
                           "order=%s | job=%s", order_id, job_id)
        execution_ref = result_ref or job_id
        delivered = await self._confirm_delivery(
            order_id, execution_ref=execution_ref)
        if not delivered:
            # The order may have become terminal between the post-effect check
            # and delivery (another panel/admin transition). Never leave the
            # produced effect live on a terminal order.
            terminal = await self._terminal_after_effect(order_id)
            if terminal is not None:
                return await self._fenced_result(job_id, order_id, terminal)
            # F2: подтверждённая доставка (artifact ref) не превращается в
            # автоматический refund из-за сбоя локального перехода; честный
            # исход — refund_attention/support. Retry уже выполнен.
            if str(execution_ref).startswith("artifact:"):
                await self._fail_order_attention_safe(
                    order_id, "delivery_record_failed")
            else:
                await self._fail_order(order_id, "delivery_record_failed")
            return ShopExecutionResult(job_id, order_id, "failed",
                                       "delivery_record_failed")
        logger.info("[shop] order executed | order=%s | job=%s",
                    order_id, job_id)
        return ShopExecutionResult(job_id, order_id, "completed",
                                   "delivered", executed=True)

    async def _terminal_after_effect(self, order_id: str) -> Order | None:
        """Fresh order if it is already terminal for execution, else None."""
        try:
            fresh = self._store.get(order_id)
        except Exception:      # noqa: BLE001 — read failure is not a cancel
            logger.warning("[shop] post-effect order read failed | order=%s",
                           order_id, exc_info=True)
            return None
        if fresh is not None and fresh.status in (
                OrderStatus.CANCELLED, OrderStatus.REFUNDED,
                OrderStatus.FAILED):
            return fresh
        return None

    async def _fenced_result(self, job_id: str, order_id: str,
                             order: Order) -> ShopExecutionResult:
        """Stop the just-created effect and report the terminal outcome."""
        stopped = await self._cancel_orphan_effect(order)
        logger.info("[shop] order terminal after effect | order=%s | "
                    "status=%s | effect_stopped=%s", order_id,
                    order.status.value, stopped)
        reason = f"order_terminal_after_effect:{order.status.value}"
        if not stopped and self._effects.cancel_handler_for(
                order.product_key) is not None:
            # A product with a registered cancel seam failed to stop while the
            # order is already terminal: a deferred directive/overlay may still
            # execute.  The reason carries the live marker so the queue/support
            # view surfaces it instead of an informational-only line.
            reason += ":effect_live"
        return ShopExecutionResult(job_id, order_id, "failed", reason)

    async def _cancel_orphan_effect(self, order: Order) -> bool:
        """Stop the effect of an order that became terminal after execute.

        Uses the same per-product ``cancel`` seam as the panel/admin; only
        products that registered one are affected (personality/task today).
        A failed cancel is an actionable error, not informational noise: the
        product effect may still be live while the order is already terminal.
        """
        if self._effects.cancel_handler_for(order.product_key) is None:
            # No deferred effect to stop for this product.
            return False
        try:
            stopped = bool(await self._effects.cancel(
                order.product_key, order,
                actor_user_id=int(order.buyer_user_id),
                actor_source="shop_worker",
                reason="order_terminal_after_effect"))
        except Exception:      # noqa: BLE001 — outcome is already terminal
            logger.error("[shop] ACTION REQUIRED: orphan effect cancel "
                         "raised; effect may still be live | order=%s | "
                         "product=%s", order.order_id,
                         getattr(order.product_key, "value", order.product_key),
                         exc_info=True)
            return False
        if not stopped:
            logger.error("[shop] ACTION REQUIRED: orphan effect still live "
                         "after cancel | order=%s | product=%s",
                         order.order_id,
                         getattr(order.product_key, "value", order.product_key))
        return stopped

    async def _read_checkpoint(self, job_id: str) -> tuple[bool, str]:
        """(прочитан?, cursor). Любая неопределённость — `False` (fail-closed)."""
        try:
            row = await self._jobs.get(job_id)
        except Exception:      # noqa: BLE001 — «не знаю» ≠ «эффекта не было»
            logger.warning("[shop] execute checkpoint read failed | job=%s",
                           job_id, exc_info=True)
            return False, ""
        if not isinstance(row, dict):
            return False, ""
        raw = row.get("payload")
        if raw in (None, ""):
            return True, ""
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            logger.warning("[shop] execute checkpoint payload corrupt | "
                           "job=%s", job_id)
            return False, ""
        if not isinstance(data, dict):
            return False, ""
        return True, str(data.get("cursor") or "")

    async def _save_checkpoint(self, job_id: str, cursor: str,
                               fencing_token) -> bool:
        try:
            return bool(await self._jobs.save_checkpoint(
                job_id, cursor_token=cursor, processed=0,
                fencing_token=fencing_token))
        except Exception:      # noqa: BLE001 — несохранённый checkpoint
            logger.warning("[shop] execute checkpoint write failed | job=%s",
                           job_id, exc_info=True)
            return False

    async def sweep_executing(self) -> list[str]:
        """Bounded sweep: заказ без активного job не висит вечно.

        `paid`/`authorized_unpaid`/`executing` старше порога, для которого
        нет `queued`/`running` job'а, честно проваливается штатным
        `_fail_order` (refund/outbox или cancel). Живой job заказ не трогает.
        """
        targeted = getattr(self._store, "orders_by_statuses", None)
        lister = getattr(self._store, "active_slot_orders", None)
        if not callable(targeted) and not callable(lister):
            return []
        try:
            if callable(targeted):
                candidates = await asyncio.to_thread(
                    targeted, _ORPHANABLE_STATUSES,
                    hydrate_meta=False)
            else:
                candidates = [
                    order for order in await asyncio.to_thread(
                        lister, hydrate_meta=False)
                    if order.status in _ORPHANABLE_STATUSES]
        except Exception:      # noqa: BLE001 — чтение не должно ронять loop
            logger.warning("[shop] executing sweep read failed", exc_info=True)
            return []
        try:
            active = await self._jobs.active()
        except Exception:      # noqa: BLE001 — без очереди не свипаем
            logger.warning("[shop] executing sweep queue read failed",
                           exc_info=True)
            return []
        busy = {self._order_id(job) for job in active}
        busy.discard(None)
        cutoff = self._now() - timedelta(seconds=self._sweep_seconds)
        swept: list[str] = []
        for order in candidates[:self._batch]:
            if order.order_id in busy:
                continue
            # A task order whose execution_ref points to a durable directive is
            # owned by that directive's settlement, not by the orphan sweep:
            # the message must not be refunded while the task is still
            # scheduled or while its real outcome is being reconciled.
            try:
                directive, had_directive = await self._task_directive(order)
            except Exception:      # noqa: BLE001 — uncertain: never refund
                logger.warning("[shop] executing sweep directive read failed | "
                               "order=%s", order.order_id, exc_info=True)
                continue
            if directive is not None or had_directive:
                continue
            if self._pending_guard is not None:
                try:
                    if self._pending_guard(order):
                        continue
                except Exception:      # noqa: BLE001 — guard не должен ронять
                    logger.warning("[shop] pending guard failed | order=%s",
                                   order.order_id, exc_info=True)
            updated = order.updated_at
            if updated.tzinfo is None:
                updated = updated.replace(tzinfo=timezone.utc)
            if updated > cutoff:
                continue
            try:
                await self._fail_order(order.order_id, "execution_orphaned")
            except Exception:      # noqa: BLE001 — свип не роняет loop
                logger.warning("[shop] executing sweep failed | order=%s",
                               order.order_id, exc_info=True)
                continue
            fresh = self._store.get(order.order_id)
            if fresh is not None and fresh.status in (
                    OrderStatus.FAILED, OrderStatus.CANCELLED,
                    OrderStatus.REFUNDED):
                swept.append(order.order_id)
        if swept:
            logger.info("[shop] executing sweep closed | orders=%s",
                        ",".join(swept))
        return swept

    @staticmethod
    def _scope_key(order: Order, payload: Mapping) -> str:
        scope = str(payload.get("scope") or "")
        if scope == ProductScope.GLOBAL.value:
            return "global"
        return f"chat:{order.chat_id}" if order.chat_id is not None \
            else "global"

    @staticmethod
    def _payload_mismatch(order: Order, payload: Mapping) -> str | None:
        expected_product = str(payload.get("product_key") or "")
        if expected_product and expected_product != order.product_key.value:
            return "payload_product_mismatch"
        try:
            raw_chat = payload.get("chat_id")
            if raw_chat is not None and order.chat_id is not None \
                    and int(raw_chat) != int(order.chat_id):
                return "payload_chat_mismatch"
            quote = order.quote
            if quote is not None:
                raw_revision = payload.get("revision")
                if raw_revision is not None \
                        and int(raw_revision) != int(quote.revision):
                    return "payload_revision_mismatch"
        except (TypeError, ValueError):
            return "payload_invalid"
        quote = order.quote
        if quote is not None:
            expected_scope = str(payload.get("scope") or "")
            if expected_scope and expected_scope != quote.scope.value:
                return "payload_scope_mismatch"
        return None

    async def _start_execution_if_needed(self, order: Order,
                                         job_id: str) -> Order | None:
        if order.status is OrderStatus.EXECUTING:
            return order
        try:
            return await asyncio.to_thread(
                self._orders.start_execution,
                order.order_id, expected_version=order.version,
                idempotency_key=f"shop-exec-start:{order.order_id}:{job_id}",
                now=self._now())
        except Exception:      # noqa: BLE001 — no execution without state
            logger.warning("[shop] execution start failed | order=%s",
                           order.order_id, exc_info=True)
            return None

    async def _ensure_delivered(self, order_id: str, *,
                                execution_ref: str) -> bool:
        order = self._store.get(order_id)
        if order is None:
            return False
        if order.status is OrderStatus.DELIVERED:
            return True
        if order.status is not OrderStatus.EXECUTING:
            return False
        try:
            await asyncio.to_thread(
                self._orders.mark_delivered,
                order_id, expected_version=order.version,
                idempotency_key=f"shop-delivered:{order_id}",
                execution_ref=execution_ref, now=self._now())
            return True
        except Exception:      # noqa: BLE001
            logger.warning("[shop] delivered record failed | order=%s",
                           order_id, exc_info=True)
            return False

    @staticmethod
    def _delivery_outcome_kind(order: Order) -> str:
        """Personality line for a delivery transition.

        A delivered long-lived session (personality/avatar) is the *start* of
        the paid window, not its completion; completion of such sessions is
        enforced by the effect reader/expiry, and this worker must not claim
        otherwise.  One-shot products (task/image/moderation/vote) are really
        completed by the delivery transition.
        """
        if order.product_key in (ProductKey.PERSONALITY, ProductKey.AVATAR):
            return ""
        return OUTCOME_COMPLETED

    async def _confirm_delivery(self, order_id: str, *,
                                execution_ref: str,
                                attempts: int = 3) -> bool:
        """Записать локальный переход ``delivered``, повторяя сбой.

        Эффект уже подтвердил отправку (``artifact:<asset_id>``); сбой
        локальной записи не означает недоставку. Bounded retry восстанавливает
        ``mark_delivered`` из ссылки на receipt/артефакт. Только после
        исчерпания попыток вызывающий фиксирует ``refund_attention``.
        """
        previous = self._store.get(order_id)
        already_delivered = (previous is not None
                             and previous.status is OrderStatus.DELIVERED)
        for _ in range(max(1, int(attempts))):
            if await self._ensure_delivered(
                    order_id, execution_ref=execution_ref):
                await asyncio.to_thread(
                    lambda: self._resolve_delivery_hold(
                        order_id, self._payment_charge_id(order_id)))
                if not already_delivered:
                    fresh = self._store.get(order_id)
                    if fresh is not None:
                        kind = self._delivery_outcome_kind(fresh)
                        if kind:
                            self._notify_outcome(fresh, kind)
                return True
            fresh = self._store.get(order_id)
            if fresh is not None and fresh.status is OrderStatus.DELIVERED:
                await asyncio.to_thread(
                    lambda: self._resolve_delivery_hold(
                        order_id, self._payment_charge_id(order_id)))
                return True
        return False

    # --- task directive settlement --------------------------------------
    _DIRECTIVE_REF_PREFIX = "directive:"
    _TASK_TARGET_KIND = "shop_task"
    _MODERATION_PERIODIC_KIND = "moderation_periodic"

    @classmethod
    def _directive_id_from_ref(cls, ref) -> str:
        """Extract a directive id from an order/checkpoint reference.

        Accepted forms: ``directive:md1_x``, ``pending:directive:md1_x`` and
        the durable checkpoint forms ``effect_pending:directive:md1_x`` /
        ``effect_produced:directive:md1_x``.
        """
        value = str(ref or "")
        prefixes = (PENDING_RESULT_PREFIX, CHECKPOINT_EFFECT_PENDING_PREFIX,
                    CHECKPOINT_EFFECT_PRODUCED_PREFIX,
                    CHECKPOINT_EFFECT_DELIVERING_PREFIX,
                    CHECKPOINT_EFFECT_DONE_PREFIX)
        changed = True
        while changed:
            changed = False
            for prefix in prefixes:
                if value.startswith(prefix):
                    value = value[len(prefix):]
                    changed = True
        if value.startswith(cls._DIRECTIVE_REF_PREFIX):
            value = value[len(cls._DIRECTIVE_REF_PREFIX):]
        return value if value.startswith("md1_") else ""

    async def _task_directive(self, order: Order):
        """``(directive, ref_was_directive)`` for a shop-task order."""
        try:
            from services import managed_directives as directives
        except Exception:      # noqa: BLE001 — no store, no claim
            return None, False
        directive_id = self._directive_id_from_ref(order.execution_ref)
        if directive_id:
            directive = await directives.get_directive(self._db, directive_id)
            return directive, True
        if order.product_key not in (ProductKey.TASK, ProductKey.MODERATION) \
                or order.chat_id is None:
            return None, False
        try:
            candidates = await directives.list_for_chat(
                self._db, int(order.chat_id), limit=200)
        except Exception:      # noqa: BLE001 — uncertain read is not proof
            logger.warning("[shop] task directive read failed | order=%s",
                           order.order_id, exc_info=True)
            return None, True
        for directive in candidates:
            if str(directive.order_id or "") != str(order.order_id):
                continue
            targets = directive.targets if isinstance(
                directive.targets, Mapping) else {}
            if str(targets.get("kind") or "") in (
                    self._TASK_TARGET_KIND,
                    self._MODERATION_PERIODIC_KIND):
                return directive, True
        return None, False

    async def settle_directive(self, directive) -> str | None:
        """Confirm a purchased task's real outcome from its directive state.

        Plan creation is not delivery: the order is marked ``delivered`` only
        after at least one directive occurrence completed all its steps *and*
        the delivered-occurrence count reached the promised grid. A terminal
        directive that never ran fails the order through the existing
        refund/cancel path; an unknown outcome stays an attention case; a
        failed/unknown run after an earlier delivery (even under
        ``stop_on_failure=False``) is a shortfall: attention, never a false
        ``delivered`` and never an automatic refund of the performed part.
        """
        if directive is None:
            return None
        try:
            from services import managed_directives as directives
        except Exception:      # noqa: BLE001
            return None
        if str(getattr(directive, "source_kind", "") or "") \
                != directives.SOURCE_SHOP_ORDER:
            return None
        order_id = str(getattr(directive, "order_id", "") or "")
        if not order_id:
            return None
        targets = getattr(directive, "targets", None)
        kind = (str(targets.get("kind") or "")
                if isinstance(targets, Mapping) else "")
        if kind not in (self._TASK_TARGET_KIND,
                        self._MODERATION_PERIODIC_KIND):
            return None
        periodic = kind == self._MODERATION_PERIODIC_KIND
        order = self._store.get(order_id)
        if order is None:
            return None
        if order.status is OrderStatus.DELIVERED:
            return "delivered"
        if order.status in (OrderStatus.REFUNDED, OrderStatus.CANCELLED,
                            OrderStatus.FAILED):
            return None
        if order.status is not OrderStatus.EXECUTING:
            return None
        # Delivery is a durable occurrence-level fact: every step of the last
        # completed occurrence must be ``done``. ``run_count`` alone is not
        # proof — a skipped/failed last step can advance it.
        ran = directives.delivery_confirmed(directive)
        state = str(getattr(directive, "state", "") or "")
        if periodic:
            # A periodic moderation order is delivered only after a real
            # occurrence applied its one-shot effect. The directive may still
            # be active for future occurrences.
            if ran:
                ref = f"{self._DIRECTIVE_REF_PREFIX}{directive.directive_id}"
                if await self._confirm_delivery(order_id, execution_ref=ref):
                    return "delivered"
                await self._fail_order_attention_safe(
                    order_id, "delivery_record_failed")
                return "failed"
            if state in directives.TERMINAL_STATES \
                    or state == directives.STATE_STOPPED:
                last_error = str(getattr(directive, "last_error", "") or "")
                permanent = last_error in {
                    str(item) for item in
                    directives.PERMANENT_MODERATION_REASONS}
                attention = (not permanent) and (
                    directives.outcome_unknown(directive)
                    or last_error in (
                        "outcome_unknown", "delivery_unknown",
                        directives.REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN))
                reason = f"periodic_{state}"[:128]
                await self._fail_order(
                    order_id, reason, refund_attention=attention)
                if state in (directives.STATE_EXPIRED,
                             directives.STATE_FAILED):
                    await self._notify_task_failure(
                        order, reason=reason, attention=attention)
                logger.info(
                    "[shop] periodic moderation terminal without delivery | "
                    "order=%s | directive=%s | state=%s | last_error=%s",
                    order_id, directive.directive_id, state,
                    last_error or "-")
                return "failed"
            return "pending"
        # OBS-1 (2.58.303 live): a multi-run task is not finished after its
        # first occurrence. While the directive is active/paused there are
        # further runs ahead (a one-shot ``at`` run settles ``completed`` inside
        # ``complete_step``), so the order stays honestly ``executing`` and no
        # early "Выполнено" is shown. Settlement happens when the directive is
        # no longer live; an already delivered task that later expires still
        # settles delivered below (no refund for a performed action).
        live = state in (directives.STATE_ACTIVE, directives.STATE_PAUSED)
        if ran and not live:
            if directives.requested_run_shortfall(directive):
                # The task promised a bounded grid of runs but its directive
                # delivered fewer of them (a merged/skipped misfire, the term,
                # a hard failure or a failed/unknown run under
                # ``stop_on_failure=False``). Every delivered occurrence was
                # real, so a clean ``delivered`` would hide the shortfall, and a
                # performed action must never auto-refund: this reuses the
                # existing failure + refund-attention path so the buyer is told
                # honestly and the payment is reviewed manually.
                reason = REASON_TASK_RUNS_INCOMPLETE
                await self._fail_order(order_id, reason, refund_attention=True)
                await self._notify_task_failure(
                    order, reason=reason, attention=True)
                logger.info("[shop] task runs incomplete | order=%s | "
                            "directive=%s | state=%s | promised=%s | ran=%s",
                            order_id, directive.directive_id, state,
                            directives.promised_run_count(directive),
                            directives.completed_run_count(directive))
                return "failed"
            ref = f"{self._DIRECTIVE_REF_PREFIX}{directive.directive_id}"
            if await self._confirm_delivery(order_id, execution_ref=ref):
                logger.info("[shop] task delivered after execution | "
                            "order=%s | directive=%s", order_id,
                            directive.directive_id)
                return "delivered"
            # The action really happened but the local delivery transition is
            # permanently unwritable. Never auto-refund a performed action and
            # never retry the effect: a durable attention case is the honest
            # terminal state.
            await self._fail_order_attention_safe(
                order_id, "delivery_record_failed")
            logger.warning("[shop] task delivery record unwritable → "
                           "attention | order=%s | directive=%s", order_id,
                           directive.directive_id)
            return "failed"
        if state in directives.TERMINAL_STATES \
                or state == directives.STATE_STOPPED:
            reason = f"directive_{state}"[:128]
            # Durable unknown-outcome marker (any completed/terminal
            # occurrence) or the directive's last error: the external effect
            # may already have happened, so never auto-refund. Independent of
            # the plan's stop_on_failure policy.
            attention = (directives.outcome_unknown(directive)
                         or str(getattr(directive, "last_error", "") or "") in (
                             "outcome_unknown", "delivery_unknown",
                             directives.REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN))
            await self._fail_order(order_id, reason,
                                   refund_attention=attention)
            # A terminal EXPIRED/FAILED directive without delivery is the
            # exact silent-cancel defect (P2). A user/admin cancel is already
            # visible on the panel, so only genuine system failures notify.
            if state in (directives.STATE_EXPIRED,
                         directives.STATE_FAILED):
                await self._notify_task_failure(
                    order, reason=reason, attention=attention)
            logger.info("[shop] task directive terminal without delivery | "
                        "order=%s | directive=%s | state=%s",
                        order_id, directive.directive_id, state)
            return "failed"
        return "pending"

    async def settle_task_orders(self, *, limit: int | None = None) -> list[str]:
        """Reconcile EXECUTING task orders with their durable directive.

        Restart/crash safety: a directive may have executed (and delivered its
        message) while the process died before recording the order transition.
        This pass is the same shop worker's bounded maintenance, not a second
        scheduler, and is idempotent with the runner's fast-path observer.
        """
        targeted = getattr(self._store, "orders_by_statuses", None)
        lister = getattr(self._store, "active_slot_orders", None)
        if not callable(targeted) and not callable(lister):
            return []
        budget = int(limit) if limit is not None else self._batch
        try:
            if callable(targeted):
                candidates = await asyncio.to_thread(
                    targeted, (OrderStatus.EXECUTING,),
                    limit=max(1, budget), hydrate_meta=False)
            else:
                candidates = [
                    order for order in await asyncio.to_thread(
                        lister, hydrate_meta=False)
                    if order.status is OrderStatus.EXECUTING][:max(1, budget)]
        except Exception:      # noqa: BLE001 — read failure is not proof
            logger.warning("[shop] task settlement read failed", exc_info=True)
            return []
        settled: list[str] = []
        for order in candidates[:max(1, budget)]:
            try:
                directive, was_directive = await self._task_directive(order)
                if directive is None:
                    if was_directive:
                        await self._fail_order_safe(order.order_id,
                                                    "directive_missing")
                        # An accepted task that lost its directive is closed
                        # without a delivery; tell the buyer instead of a
                        # silent cancel (only once the terminal write landed).
                        fresh = self._store.get(order.order_id)
                        if fresh is not None and fresh.status in (
                                OrderStatus.FAILED, OrderStatus.CANCELLED):
                            await self._notify_task_failure(
                                fresh, reason="directive_missing",
                                attention=fresh.status is OrderStatus.FAILED)
                        settled.append(order.order_id)
                    continue
                outcome = await self.settle_directive(directive)
            except Exception:      # noqa: BLE001 — isolate one order's failure
                logger.warning("[shop] task settlement failed | order=%s",
                               order.order_id, exc_info=True)
                continue
            if outcome in ("delivered", "failed"):
                settled.append(order.order_id)
        if settled:
            logger.info("[shop] task orders settled | orders=%s",
                        ",".join(settled))
        return settled

    # --- SHOP-AUCTION-01: claims/replacements ---------------------------
    def _claims_for_order(self, order_id: str):
        reader = getattr(self._store, "claims_for_order", None)
        if not callable(reader):
            return ()
        try:
            return tuple(reader(order_id))
        except Exception:      # noqa: BLE001 — legacy/unsupported store
            return ()

    def _claim_held(self, order: Order) -> bool:
        """True unless the order lost its live exclusive claim.

        A legacy order (pre-v59) has no claim rows at all and keeps the
        pre-auction behaviour; only a *present but no longer ours* claim means
        the effect must not run.
        """
        claims = self._claims_for_order(order.order_id)
        if not claims:
            return True
        now_ts = int(self._now().timestamp())
        for claim in claims:
            active_until = int(getattr(claim, "active_until", 0) or 0)
            # 0 is a real no-expiry obligation (sold indefinite term), not an
            # expired claim; see shop_claims.CLAIM_NO_EXPIRY.
            if (str(getattr(claim, "holder_order_id", "")) == order.order_id
                    and str(getattr(getattr(claim, "state", ""), "value",
                                   getattr(claim, "state", ""))) == "held"
                    and (active_until == 0 or active_until > now_ts)):
                return True
        return False

    async def _on_effect_applied(self, order: Order,
                                 result_ref: str | None) -> None:
        """Persist the claim reference and settle a replacement chain."""
        ref = str(result_ref or order.order_id)
        claims = [claim for claim in self._claims_for_order(order.order_id)
                  if str(getattr(getattr(claim, "state", ""), "value",
                                 getattr(claim, "state", ""))) == "held"]
        if claims:
            atomic = getattr(self._store, "atomic", None)
            context = atomic() if callable(atomic) else _NullContext()

            def _update_refs() -> None:
                with context:
                    for claim in claims:
                        try:
                            self._store.transition_claim(
                                claim.resource_key, order.order_id,
                                expected_revision=int(claim.revision),
                                expected_state="held", new_state="held",
                                holder_ref=ref, now=int(
                                    self._now().timestamp()))
                        except Exception:      # noqa: BLE001 — ref is a hint
                            logger.info("[shop] claim ref update skipped | "
                                        "order=%s | resource=%s", order.order_id,
                                        claim.resource_key)
            try:
                await asyncio.to_thread(_update_refs)
            except Exception:      # noqa: BLE001 — reconciliation retries
                logger.warning("[shop] claim ref update failed | order=%s",
                               order.order_id, exc_info=True)
        await self._settle_replacements(order)

    async def _settle_replacements(self, order: Order) -> int:
        """``swapped → applied``: supersede old service, queue its refund."""
        from services import shop_auction
        reader = getattr(self._store, "replacements_for_new", None)
        if not callable(reader):
            return 0
        try:
            rows = tuple(reader(order.order_id))
        except Exception:      # noqa: BLE001 — no swap record = nothing to do
            return 0
        settled = 0
        for replacement in rows:
            if replacement.state != shop_auction.STATE_SWAPPED:
                continue
            claim = next((c for c in self._claims_for_order(order.order_id)
                          if c.resource_key == replacement.resource_key), None)
            if (claim is None or claim.holder_order_id != order.order_id
                    or str(getattr(claim.state, "value", claim.state))
                    != "held"):
                # The winner owns the resource now and will refund us.
                continue
            hook = self._supersede_handler
            if hook is not None:
                try:
                    value = hook(replacement)
                    if hasattr(value, "__await__"):
                        await value
                except Exception:      # noqa: BLE001 — retried by maintain
                    logger.warning("[shop] supersede hook failed | new=%s | "
                                   "old=%s", replacement.new_order_id,
                                   replacement.replaced_order_id, exc_info=True)
                    continue
            moment = self._now()
            atomic = getattr(self._store, "atomic", None)
            context = atomic() if callable(atomic) else _NullContext()

            def _settle_one() -> None:
                with context:
                    quote = order.quote
                    duration = int(quote.duration_seconds or 0) \
                        if quote is not None else 0
                    indefinite = bool(
                        quote is not None
                        and isinstance(quote.terms, Mapping)
                        and quote.terms.get("indefinite"))
                    self._store.transition_claim(
                        replacement.resource_key, order.order_id,
                        expected_revision=int(claim.revision),
                        expected_state="held", new_state="held",
                        active_until=(0 if indefinite else
                                      int(moment.timestamp()) + max(1,
                                                                    duration)),
                        now=int(moment.timestamp()))
                    if replacement.refund_required:
                        self._queue_replaced_refund(replacement, moment)
                    self._store.transition_replacement(
                        replacement.replacement_id,
                        expected_state=shop_auction.STATE_SWAPPED,
                        new_state=shop_auction.STATE_APPLIED,
                        # Only a displacement that actually carries a Stars
                        # charge queues a refund. A free→free replacement has
                        # ``refund_required=False`` and no outbox/ledger event,
                        # so the audit flag must stay false (owner §18: never
                        # report a refund that never existed).
                        refund_queued=bool(replacement.refund_required),
                        now=int(moment.timestamp()))
            try:
                await asyncio.to_thread(_settle_one)
            except Exception:      # noqa: BLE001 — reconciliation retries
                logger.warning("[shop] replacement settlement failed | "
                               "new=%s | old=%s", replacement.new_order_id,
                               replacement.replaced_order_id, exc_info=True)
                continue
            settled += 1
        return settled

    def _queue_replaced_refund(self, replacement, moment: datetime) -> None:
        """Queue the full refund of the displaced Stars purchase, exactly once.

        The ledger idempotency key is shared with the order-failure path, so a
        displaced order that also failed can never produce two refunds for one
        charge.  Free/zero/admin displacements carry no payment fact and are
        never refunded (owner §18: no fictional financial event).
        """
        order = self._store.get(replacement.replaced_order_id)
        if order is None or order.payment is None:
            return
        payment = order.payment
        amount = int(payment.amount_xtr or 0)
        if amount <= 0:
            return
        from services.shop_orders import FinancialState
        if (order.financial_state in (FinancialState.REFUND_PENDING,
                                      FinancialState.REFUNDED,
                                      FinancialState.REFUND_ATTENTION)
                or (order.refund is not None
                    and order.refund.status in ("pending", "attention")
                    and order.refund.confirmed_at is None)):
            return             # already queued/processed by another path
        charge = str(payment.charge_id or "")
        key = f"shop-exec-refund:{order.order_id}:{charge}"
        try:
            existing = self._store.charge_entry(charge) \
                if hasattr(self._store, "charge_entry") else None
        except Exception:      # noqa: BLE001 — best effort dedupe
            existing = None
        if existing is not None and existing.requires_refund:
            return
        entry = LedgerEntry(
            entry_id=uuid.uuid4().hex,
            kind=LedgerKind.ADJUSTMENT,
            order_id=order.order_id,
            charge_id=charge,
            amount_xtr=amount,
            balance_effect_xtr=0,
            idempotency_key=key,
            created_at=moment,
            requires_refund=True,
            note="displaced by a successful outbid: full refund"[:200],
            payer_user_id=int(payment.payer_user_id),
        )
        self._store.append(entry)
        refund = RefundRecord(
            refund_id=f"shop-exec:{order.order_id}:{charge}",
            amount_xtr=amount,
            reason_code="superseded_by_bid",
            status="pending",
            created_at=moment,
        )
        try:
            self._orders.record_refund_pending(
                order.order_id, refund, expected_version=order.version,
                idempotency_key=f"shop-refund-pending:{order.order_id}",
                now=moment)
        except Exception:      # noqa: BLE001 — ledger fact already durable
            logger.info("[shop] displaced refund order record skipped | "
                        "order=%s", order.order_id)

    def _release_order_claims(self, order_id: str, reason: str,
                              moment: datetime) -> None:
        for claim in self._claims_for_order(order_id):
            if str(getattr(claim.state, "value", claim.state)) not in (
                    "held", "pending"):
                continue
            try:
                self._store.transition_claim(
                    claim.resource_key, order_id,
                    expected_revision=int(claim.revision),
                    expected_state=str(getattr(claim.state, "value",
                                               claim.state)),
                    new_state="released", release_reason=reason,
                    now=int(moment.timestamp()))
            except Exception:      # noqa: BLE001 — expiry still ends it
                logger.info("[shop] claim release skipped | order=%s | "
                            "resource=%s", order_id, claim.resource_key)

    def _restore_replacements(self, order_id: str, moment: datetime) -> int:
        """Roll a ``swapped`` replacement back when the new order failed.

        The old service was never terminated before settlement, so restoring
        its claim is enough and the old buyer is NOT refunded (design §4.5).
        If the resource was re-taken, the row becomes ``failed`` with an
        attention audit and the still-running old service is not refunded.
        """
        from services import shop_auction
        reader = getattr(self._store, "replacements_for_new", None)
        if not callable(reader):
            return 0
        try:
            rows = tuple(reader(order_id))
        except Exception:      # noqa: BLE001
            return 0
        restored = 0
        for replacement in rows:
            if replacement.state != shop_auction.STATE_SWAPPED:
                continue
            old_order = self._store.get(replacement.replaced_order_id)
            alive = (old_order is not None
                     and old_order.status.value not in (
                         "refunded", "cancelled", "failed"))
            if not alive:
                try:
                    self._store.transition_replacement(
                        replacement.replacement_id,
                        expected_state=shop_auction.STATE_SWAPPED,
                        new_state=shop_auction.STATE_FAILED,
                        reason="replaced_order_terminal",
                        now=int(moment.timestamp()))
                except Exception:      # noqa: BLE001
                    pass
                continue
            try:
                shop_auction.restore_claim_from_snapshot(
                    self._store, replacement,
                    now=int(moment.timestamp()))
            except Exception:      # noqa: BLE001 — claim re-taken/unknown
                logger.warning("[shop] claim restore impossible | new=%s | "
                               "old=%s", replacement.new_order_id,
                               replacement.replaced_order_id, exc_info=True)
                try:
                    self._store.transition_replacement(
                        replacement.replacement_id,
                        expected_state=shop_auction.STATE_SWAPPED,
                        new_state=shop_auction.STATE_FAILED,
                        reason="restore_impossible",
                        now=int(moment.timestamp()))
                except Exception:      # noqa: BLE001
                    pass
                continue
            try:
                self._store.transition_replacement(
                    replacement.replacement_id,
                    expected_state=shop_auction.STATE_SWAPPED,
                    new_state=shop_auction.STATE_RESTORED, now=int(
                        moment.timestamp()))
            except Exception:      # noqa: BLE001 — claim is already restored
                logger.warning("[shop] replacement restore record failed | "
                               "new=%s", replacement.new_order_id,
                               exc_info=True)
            restored += 1
        return restored

    async def reconcile_replacements(self, *, limit: int = 20) -> list[str]:
        """Resolve ``swapped`` rows left by a restart (same maintenance loop)."""
        from services import shop_auction
        reader = getattr(self._store, "replacements_by_state", None)
        if not callable(reader):
            return []
        try:
            rows = tuple(reader(shop_auction.STATE_SWAPPED, limit=limit))
        except Exception:      # noqa: BLE001
            return []
        moment = self._now()
        cutoff = moment - timedelta(seconds=shop_auction.REPLACEMENT_STALE_SECONDS)
        resolved: list[str] = []
        for replacement in rows:
            updated = datetime.fromtimestamp(
                int(replacement.updated_at or 0), tz=timezone.utc)
            if updated > cutoff:
                continue
            order = self._store.get(replacement.new_order_id)
            if order is None:
                await asyncio.to_thread(
                    self._restore_replacements_once, replacement, moment)
                resolved.append(replacement.replacement_id)
                continue
            outcome = shop_auction.replacement_outcome_for_new_order(
                order.status)
            if outcome == shop_auction.STATE_APPLIED:
                try:
                    await self._settle_replacements(order)
                except Exception:      # noqa: BLE001
                    logger.warning("[shop] replacement settle retry failed | "
                                   "new=%s", order.order_id, exc_info=True)
                resolved.append(replacement.replacement_id)
            elif outcome == shop_auction.STATE_RESTORED:
                await asyncio.to_thread(
                    self._restore_replacements, order.order_id, moment)
                resolved.append(replacement.replacement_id)
        if resolved:
            logger.info("[shop] replacements reconciled | %s",
                        ",".join(resolved))
        return resolved

    def _restore_replacements_once(self, replacement, moment: datetime) -> None:
        try:
            self._store.transition_replacement(
                replacement.replacement_id,
                expected_state="swapped", new_state="restored",
                reason="new_order_missing", now=int(moment.timestamp()))
        except Exception:      # noqa: BLE001
            pass

    # --- failure/refund -------------------------------------------------
    async def _notify_task_failure(self, order: Order, *, reason: str,
                                   attention: bool = False) -> None:
        """Tell the buyer an accepted task failed instead of silently closing.

        Best-effort and idempotent at the order level: the terminal transition
        has already been committed, so a delivery failure here only loses the
        notice (it never re-runs or refunds anything).
        """
        notifier = self._notifier
        if notifier is None or order is None:
            return
        try:
            await notifier(order, reason=str(reason or ""),
                           attention=bool(attention))
        except Exception:      # noqa: BLE001 — notice never breaks settlement
            logger.warning("[shop] task failure notification failed | "
                           "order=%s", getattr(order, "order_id", "-"),
                           exc_info=True)

    async def _fail_order_attention_safe(self, order_id: str,
                                         reason: str) -> bool:
        """Зафиксировать attention-исход, не роняя его в generic refund.

        Если запись attention сама не удалась, job всё равно терминально
        ``failed``; вызывающий не должен уходить в ``_fail_order_safe``
        (это был бы автоматический возврат за подтверждённую доставку).
        """
        try:
            return await self._fail_order(
                order_id, reason, refund_attention=True)
        except Exception:      # noqa: BLE001 — job outcome is primary
            logger.warning("[shop] attention failure record failed | "
                           "order=%s | reason=%s", order_id, reason,
                           exc_info=True)
            return False

    async def _fail_order_safe(self, order_id: str, reason: str) -> bool:
        try:
            return await self._fail_order(order_id, reason)
        except Exception:      # noqa: BLE001 — worker terminal outcome stays
            logger.warning("[shop] failure recording failed | order=%s | "
                           "reason=%s", order_id, reason, exc_info=True)
            return False

    async def _fail_order(self, order_id: str, reason: str, *,
                          refund_attention: bool = False) -> bool:
        """Truthful failure: no effect, no silent paid order.

        Paid Stars order -> ``failed`` + pending full refund/outbox.
        Zero/admin order -> ``cancelled`` (no Stars refund exists).
        Replayed failure is idempotent.

        Returns True only when THIS call performed the terminal transition
        (FAILED or CANCELLED). An order already terminal for another reason
        (buyer/admin cancel, concurrent delivery, earlier failure) returns
        False, so a caller cannot mistake someone else's cause for its own.

        F2: ``refund_attention`` — исход эффекта неизвестен (нечитаемый
        checkpoint / неизвестный результат отправки). Заказ получает честный
        ``refund_attention``, а ledger-запись пишется СРАЗУ как
        ``refund_attention`` (``requires_refund=0``): refund-outbox её не
        обрабатывает автоматически. Подтверждённая доставка никогда не
        превращается в ``refundStarPayment`` только из-за сбоя локального
        перехода ``mark_delivered``.
        """
        transitioned, attention_written = await asyncio.to_thread(
            self._fail_order_sync, order_id, reason, refund_attention)
        if attention_written:
            # A refund/attention outcome is a distinct shop event; the
            # deterministic failure notice (if any) was already sent by the
            # caller.  This only adds the optional in-character line.
            fresh = self._store.get(order_id)
            if fresh is not None:
                self._notify_outcome(fresh, OUTCOME_REFUND_ATTENTION)
        return transitioned

    def _fail_order_sync(self, order_id: str, reason: str,
                         refund_attention: bool) -> tuple[bool, bool]:
        order = self._store.get(order_id)
        if order is None:
            return False, False
        if order.status in (OrderStatus.DELIVERED, OrderStatus.REFUNDED,
                            OrderStatus.CANCELLED, OrderStatus.FAILED):
            return False, False
        # A failed order never delivers the term it was priced with, so its
        # accumulation reservation must not keep inflating the target's
        # remaining time.  The DAO is idempotent and absent on test ports.
        release = getattr(self._store, "release_moderation_reservation", None)
        if callable(release):
            try:
                release(str(order_id))
            except Exception:      # noqa: BLE001 — terminal outcome stays
                logger.warning("[shop] moderation reservation release failed | "
                               "order=%s", order_id, exc_info=True)
        if order.payment is None:
            transitioned = False
            cancel_reason = f"execution_{reason}"[:128]
            if order.status in (OrderStatus.AUTHORIZED_UNPAID,
                                OrderStatus.EXECUTING):
                try:
                    cancelled = self._orders.cancel(
                        order_id, expected_version=order.version,
                        idempotency_key=f"shop-cancel:{order_id}",
                        reason=cancel_reason, now=self._now())
                    # Only our own cancellation reason proves this call made
                    # the transition; a buyer/admin cancellation carries a
                    # different reason and must not be reported as ours.
                    transitioned = (
                        cancelled.status is OrderStatus.CANCELLED
                        and str(cancelled.failure_reason or "")
                        == cancel_reason)
                except Exception:      # noqa: BLE001
                    logger.warning("[shop] free order cancel failed | "
                                   "order=%s", order_id, exc_info=True)
            moment = self._now()
            atomic = getattr(self._store, "atomic", None)
            context = atomic() if callable(atomic) else _NullContext()
            try:
                with context:
                    # SHOP-AUCTION-01: a failed free/admin replacement must
                    # put the displaced claim back, not leave the resource
                    # owned by a dead order.
                    self._restore_replacements(order_id, moment)
                    self._release_order_claims(order_id, "order_failed", moment)
            except Exception:      # noqa: BLE001 — expiry still ends claims
                logger.warning("[shop] free claim cleanup failed | order=%s",
                               order_id, exc_info=True)
            return transitioned, False
        moment = self._now()
        attention_written = False
        transitioned = False
        atomic = getattr(self._store, "atomic", None)
        context = atomic() if callable(atomic) else _NullContext()
        try:
            with context:
                current = self._store.get(order_id)
                if current is None or current.status in (
                        OrderStatus.DELIVERED, OrderStatus.REFUNDED,
                        OrderStatus.CANCELLED, OrderStatus.FAILED):
                    return False, False
                if current.payment is not None:
                    from services.shop_orders import FinancialState
                    refund_in_flight = (
                        current.financial_state in (
                            FinancialState.REFUND_PENDING,
                            FinancialState.REFUNDED,
                            FinancialState.REFUND_ATTENTION)
                        or (current.refund is not None
                            and current.refund.confirmed_at is None
                            and current.refund.status in (
                                "pending", "attention")))
                    if refund_in_flight:
                        # B2 (SHOP-AUCTION-01): a durable refund already exists
                        # for this charge (duplicate payment, outbid
                        # displacement or an earlier failure). Starting
                        # execution on a non-paid financial state raises
                        # ``PaymentStateError`` and appending another refund
                        # would duplicate money movement. Only finish claim
                        # cleanup; the outbox owns the refund.
                        self._restore_replacements(order_id, moment)
                        self._release_order_claims(
                            order_id, "order_failed", moment)
                        logger.info(
                            "[shop] failure skipped: refund already queued | "
                            "order=%s | reason=%s", order_id, reason)
                        return False, False
                if current.status in (OrderStatus.PAID,
                                      OrderStatus.AUTHORIZED_UNPAID):
                    current = self._orders.start_execution(
                        order_id, expected_version=current.version,
                        idempotency_key=f"shop-fail-start:{order_id}",
                        now=moment)
                if current.status is OrderStatus.EXECUTING:
                    current = self._orders.mark_failed(
                        order_id, expected_version=current.version,
                        idempotency_key=f"shop-failed:{order_id}",
                        failure_reason=reason[:128], now=moment)
                    transitioned = current.status is OrderStatus.FAILED
                charge_id = (current.payment.charge_id
                             if current.payment is not None else None)
                hold_active = bool(charge_id) and self._has_delivery_hold(
                    order_id, charge_id)
                explicit_attention = refund_attention
                refund_attention = refund_attention or hold_active
                attention_written = bool(refund_attention)
                if refund_attention:
                    # On an automatic path (sweep/timeout) the durable hold is
                    # already the non-processable ledger fact; reuse it instead
                    # of requiring a second append that may be unavailable.
                    self._record_refund_attention(
                        current, reason, moment,
                        ledger_already_held=(hold_active
                                             and not explicit_attention))
                else:
                    self._record_refund_pending(current, reason, moment)
                # SHOP-AUCTION-01: a failed new order either restores the
                # displaced claim (the old service was never stopped) or
                # releases its own fresh claim; both are inside this tx.
                self._restore_replacements(order_id, moment)
                self._release_order_claims(order_id, "order_failed", moment)
        except Exception:      # noqa: BLE001 — is raised to safe caller
            logger.warning("[shop] paid failure transaction failed | order=%s",
                           order_id, exc_info=True)
            raise
        return transitioned, attention_written

    def _payment_charge_id(self, order_id: str) -> str | None:
        order = self._store.get(order_id)
        if order is None or order.payment is None:
            return None
        return order.payment.charge_id

    def _delivery_hold_entry(self, order_id: str,
                             charge_id: str | None) -> LedgerEntry | None:
        """The durable pre-send hold row for this order/charge, if any.

        Called from ``_fail_order`` inside its atomic transaction: a ledger
        read error propagates (fail-closed) so no auto-refund can be written
        while the presence of a hold is unknown.
        """
        if not charge_id:
            return None
        reader = getattr(self._orders.store, "entries_for_order", None)
        if not callable(reader):
            return None
        entries = reader(order_id)
        for entry in entries:
            if (entry.kind is LedgerKind.REFUND_ATTENTION
                    and entry.requires_refund is False
                    and entry.refund_state == "attention"
                    and entry.charge_id == charge_id
                    and str(entry.idempotency_key).startswith(
                        DELIVERY_HOLD_KEY_PREFIX)):
                return entry
        return None

    def _has_delivery_hold(self, order_id: str,
                           charge_id: str | None) -> bool:
        return self._delivery_hold_entry(order_id, charge_id) is not None

    def _record_delivery_hold(self, order: Order,
                              moment: datetime) -> None:
        """Write the non-cancellable pre-send hold BEFORE the external send.

        The row is a ``REFUND_ATTENTION`` ledger entry (``requires_refund=0``),
        so the automatic refund outbox never processes it. Its unique
        idempotency key makes a resumed ``delivering`` checkpoint reuse the
        same durable row instead of writing a second one. Errors are not
        swallowed here: the checkpoint caller fails the send if the hold is
        not durable.
        """
        payment = order.payment
        if payment is None:
            return
        append = getattr(self._orders.store, "append", None)
        if append is None:
            logger.warning("[shop] ledger append unavailable | order=%s",
                           order.order_id)
            raise RuntimeError("shop ledger append unavailable")
        entry = LedgerEntry(
            entry_id=uuid.uuid4().hex,
            kind=LedgerKind.REFUND_ATTENTION,
            order_id=order.order_id,
            charge_id=payment.charge_id,
            amount_xtr=int(payment.amount_xtr),
            balance_effect_xtr=0,
            idempotency_key=(
                f"{DELIVERY_HOLD_KEY_PREFIX}{order.order_id}:"
                f"{payment.charge_id}"),
            created_at=moment,
            requires_refund=False,
            note="delivery attempted: automatic refund requires review",
            payer_user_id=int(payment.payer_user_id),
        )
        append(entry)

    def _resolve_delivery_hold(self, order_id: str,
                               charge_id: str | None) -> None:
        """Close the hold after confirmed delivery (best-effort).

        A delivered order must not keep an attention row: otherwise its
        buyer-facing status would say a refund needs manual review.
        """
        try:
            entry = self._delivery_hold_entry(order_id, charge_id)
        except Exception:      # noqa: BLE001 — delivered order stays delivered
            logger.warning("[shop] delivery hold read failed | order=%s",
                           order_id, exc_info=True)
            return
        if entry is None:
            return
        mark = getattr(self._orders.store, "mark_outbox", None)
        if not callable(mark):
            return
        try:
            mark(entry.entry_id, "done")
        except Exception:      # noqa: BLE001 — order is already delivered
            logger.warning("[shop] delivery hold resolve failed | "
                           "order=%s", order_id, exc_info=True)

    def _record_refund_attention(self, order: Order, reason: str,
                                 moment: datetime, *,
                                 ledger_already_held: bool = False) -> None:
        """Honest ``refund_attention`` the refund outbox cannot process.

        Пишет независимую ledger-запись ``REFUND_ATTENTION``
        (``requires_refund=0``, ``refund_state='attention'``) и атомарно
        переводит любую прежнюю pending-запись этого charge в то же
        non-processable состояние. Поэтому даже сбой ``mark_delivered`` после
        реальной доставки не приводит к автоматическому ``refundStarPayment``
        (F2). ``/paysupport`` видит attention-запись и показывает ручную
        проверку.

        ``ledger_already_held``: на автоматическом пути (sweep/timeout) уже
        существует durable pre-send hold того же charge — он и является
        non-processable ledger-фактом, поэтому повторный append не требуется
        (и может быть недоступен). Order-level ``RefundRecord`` всё равно
        переводится в attention.
        """
        payment = order.payment
        if payment is None:
            return
        if not ledger_already_held:
            append = getattr(self._orders.store, "append", None)
            if append is None:
                logger.warning("[shop] ledger append unavailable | order=%s",
                               order.order_id)
                raise RuntimeError("shop ledger append unavailable")
            entry = LedgerEntry(
                entry_id=uuid.uuid4().hex,
                kind=LedgerKind.REFUND_ATTENTION,
                order_id=order.order_id,
                charge_id=payment.charge_id,
                amount_xtr=int(payment.amount_xtr),
                balance_effect_xtr=0,
                idempotency_key=(
                    f"shop-refund-attention-ledger:{order.order_id}:"
                    f"{payment.charge_id}"),
                created_at=moment,
                requires_refund=False,
                note=f"execution outcome unknown: {reason}"[:200],
                payer_user_id=int(payment.payer_user_id),
            )
            append(entry)
        # An older pending row (if any) must not stay processable either.
        convert = getattr(
            self._orders.store, "convert_pending_refund_to_attention", None)
        if callable(convert):
            convert(order.order_id, payment.charge_id)
        refund = RefundRecord(
            refund_id=f"shop-exec:{order.order_id}:{payment.charge_id}",
            amount_xtr=int(payment.amount_xtr),
            reason_code=f"execution_{reason}"[:64],
            status="attention",
            created_at=moment,
        )
        try:
            self._orders.mark_refund_attention(
                order.order_id, refund, expected_version=order.version,
                idempotency_key=f"shop-refund-attention:{order.order_id}",
                now=moment)
        except Exception:      # noqa: BLE001 — ledger attention уже durable
            logger.warning("[shop] refund attention record failed | "
                           "order=%s", order.order_id, exc_info=True)

    def _record_refund_pending(self, order: Order, reason: str,
                               moment: datetime) -> None:
        payment = order.payment
        if payment is None:
            return
        append = getattr(self._orders.store, "append", None)
        if append is None:
            logger.warning("[shop] ledger append unavailable | order=%s",
                           order.order_id)
            raise RuntimeError("shop ledger append unavailable")
        entry = LedgerEntry(
            entry_id=uuid.uuid4().hex,
            kind=LedgerKind.ADJUSTMENT,
            order_id=order.order_id,
            charge_id=payment.charge_id,
            amount_xtr=int(payment.amount_xtr),
            balance_effect_xtr=0,
            idempotency_key=(
                f"shop-exec-refund:{order.order_id}:{payment.charge_id}"),
            created_at=moment,
            requires_refund=True,
            note=f"execution failed: {reason}"[:200],
            payer_user_id=int(payment.payer_user_id),
        )
        append(entry)
        refund = RefundRecord(
            refund_id=f"shop-exec:{order.order_id}:{payment.charge_id}",
            amount_xtr=int(payment.amount_xtr),
            reason_code=f"execution_{reason}"[:64],
            status="pending",
            created_at=moment,
        )
        try:
            self._orders.record_refund_pending(
                order.order_id, refund, expected_version=order.version,
                idempotency_key=f"shop-refund-pending:{order.order_id}",
                now=moment)
        except Exception:      # noqa: BLE001 — order already failed
            logger.warning("[shop] refund pending record failed | order=%s",
                           order.order_id, exc_info=True)
            raise

    async def _store_call(self, op: str, /, *args, **kwargs):
        """Выполнить sync-операцию магазина вне event loop."""
        runner = getattr(self._store, "run_async", None)
        if callable(runner):
            return await runner(op, *args, **kwargs)
        return await asyncio.to_thread(getattr(self._store, op),
                                       *args, **kwargs)

    def _now(self) -> datetime:
        value = self._now_fn()
        return (value.replace(tzinfo=timezone.utc)
                if value.tzinfo is None else value)


class _NullContext:
    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


__all__ = [
    "CHECKPOINT_EFFECT_DELIVERING_PREFIX",
    "CHECKPOINT_EFFECT_DONE",
    "CHECKPOINT_EFFECT_DONE_PREFIX",
    "CHECKPOINT_EFFECT_PRODUCED_PREFIX",
    "CHECKPOINT_EFFECT_STARTED",
    "LEASE_PAYLOAD_KEY",
    "REASON_TASK_RUNS_INCOMPLETE",
    "SHOP_EXECUTE_BATCH",
    "SHOP_EXECUTE_POLL_SECONDS",
    "SHOP_EXECUTE_RECOVERY_SECONDS",
    "SHOP_EXECUTE_STALE_SECONDS",
    "SHOP_EXECUTE_SWEEP_SECONDS",
    "SHOP_EXECUTE_TIMEOUT_SECONDS",
    "ShopEffectFailed",
    "ShopEffectRegistry",
    "ShopEffectUnavailable",
    "ShopExecutionResult",
    "ShopOrderExecuteWorker",
    "default_effect_registry",
    "register_effect",
]
