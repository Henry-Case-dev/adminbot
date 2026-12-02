"""EPIC-SHOP-01 — durable execution enqueue через существующий task_jobs.

Магазин не создаёт второй планировщик: оплаченный/бесплатно-авторизованный
заказ кладётся в ``task_jobs`` (owner ``shop``, kind ``shop_order_execute``)
с coalesce-key по заказу. Managed action регистрируется в grants, чтобы
emergency stop мог отменить запуск. Ничего не исполняется здесь: worker —
следующий срез.
"""
from __future__ import annotations

import json
import logging
from typing import Protocol

from services import shop_catalog
from services.shop_grants import GrantPort
from services.task_supervisor import TaskJobStore

logger = logging.getLogger(__name__)

SHOP_JOB_OWNER = "shop"
SHOP_JOB_KIND = "shop_order_execute"


class ExecutionQueuePort(Protocol):
    async def enqueue(self, order, grant_id: str | None) -> str | None: ...


class NullExecutionQueue:
    """Explicit fail-closed queue when durable enqueue is unavailable."""

    async def enqueue(self, order, grant_id: str | None) -> str | None:
        return None


class TaskJobExecutionQueue:
    def __init__(self, db, grant_port: GrantPort):
        self._jobs = TaskJobStore(db)
        self._grants = grant_port

    async def enqueue(self, order, grant_id: str | None) -> str | None:
        quote = order.quote
        if quote is None:
            return None
        if grant_id is None:
            # Managed effect without a verified grant is denied.
            logger.warning("[shop] execution denied without grant | order=%s",
                           order.order_id)
            return None
        payload = json.dumps({
            "order_id": order.order_id,
            "product_key": quote.product_key.value,
            "scope": quote.scope.value,
            "chat_id": order.chat_id,
            "duration_seconds": quote.duration_seconds,
            "directives": [d.value for d in quote.directives],
            "grant_id": grant_id,
            "revision": quote.revision,
        }, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        job_id = await self._jobs.enqueue(
            owner=SHOP_JOB_OWNER, kind=SHOP_JOB_KIND,
            coalesce_key=f"shop_order:{order.order_id}",
            payload=payload, max_attempts=3)
        if not job_id:
            return None
        scope_key = ("global"
                     if quote.scope is shop_catalog.ProductScope.GLOBAL
                     else f"chat:{order.chat_id}")
        registered = await self._grants.register_managed_action(
            job_id, grant_id, scope_key)
        if not registered:
            # Fail closed: an unregistered managed action cannot be stopped
            # by emergency-stop. Cancel the just-enqueued job and report no
            # durable execution instead of silently leaving it runnable.
            logger.warning("[shop] managed action not registered; cancelling "
                           "job | order=%s | job=%s", order.order_id, job_id)
            try:
                await self._jobs.cancel(
                    job_id, reason_code="managed_action_unavailable")
            except Exception:      # noqa: BLE001 — job stays but is reported
                logger.warning("[shop] managed action cancel failed | job=%s",
                               job_id, exc_info=True)
            return None
        logger.info("[shop] execution enqueued | order=%s | job=%s",
                    order.order_id, job_id)
        return job_id


__all__ = [
    "ExecutionQueuePort",
    "NullExecutionQueue",
    "SHOP_JOB_KIND",
    "SHOP_JOB_OWNER",
    "TaskJobExecutionQueue",
]
