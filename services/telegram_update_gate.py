"""Durable acknowledgement gate for native vote updates.

Aiogram's concurrent polling loop starts the handler task and immediately
fetches the next update batch; Telegram confirms the previous update as soon
as the next ``getUpdates`` request carries the incremented offset.  If the
process dies while a ``poll_answer``/``poll`` handler is waiting for SQLite or
writing its durable spool, the already-confirmed update is lost forever.

This module provides a tiny gate used by the production Dispatcher subclass:
the polling stream does not advance the offset past a critical vote update
until the handler explicitly confirms that its durable write completed (or
that the update was deliberately unrelated/ignored).  On a write failure the
gate raises instead of acknowledging data that was not persisted.
"""
from __future__ import annotations

import asyncio
from typing import Any

from aiogram import Dispatcher

_CRITICAL_EVENTS = frozenset({"poll_answer", "poll"})
_ARMED: dict[tuple[int, int], asyncio.Future[bool]] = {}


def _key(update_id: int) -> tuple[int, int]:
    try:
        loop_id = id(asyncio.get_running_loop())
    except RuntimeError:
        loop_id = 0
    return (loop_id, int(update_id))


def arm(update_id: int) -> asyncio.Future[bool]:
    loop = asyncio.get_running_loop()
    future: asyncio.Future[bool] = loop.create_future()
    _ARMED[_key(update_id)] = future
    return future


def confirm(update_id: int | None, *, ok: bool = True) -> None:
    if update_id is None:
        return
    future = _ARMED.get(_key(int(update_id)))
    if future is None or future.done():
        return
    future.set_result(bool(ok))


async def wait_durable(update_id: int, future: asyncio.Future[bool]) -> None:
    key = _key(update_id)
    try:
        ok = await future
    finally:
        _ARMED.pop(key, None)
    if not ok:
        raise RuntimeError(
            f"critical telegram update {int(update_id)} was not durably "
            "persisted; polling offset is not advanced")


class DurableUpdateDispatcher(Dispatcher):
    """Dispatcher that withholds offset advance for vote updates until gated."""

    async def _listen_updates(self, bot, *args: Any, **kwargs: Any):
        stream = super()._listen_updates(bot, *args, **kwargs)
        try:
            async for update in stream:
                critical = False
                try:
                    critical = update.event_type in _CRITICAL_EVENTS
                except Exception:
                    critical = (getattr(update, "poll_answer", None) is not None
                                or getattr(update, "poll", None) is not None)
                if not critical:
                    try:
                        from services import event_ingress as _ingress
                        critical = _ingress.is_gate_critical(update)
                    except Exception:
                        critical = False
                future = arm(int(update.update_id)) if critical else None
                yield update
                if future is not None:
                    await wait_durable(int(update.update_id), future)
        finally:
            aclose = getattr(stream, "aclose", None)
            if callable(aclose):
                try:
                    await aclose()
                except Exception:
                    pass


__all__ = [
    "DurableUpdateDispatcher", "arm", "confirm", "wait_durable",
]
