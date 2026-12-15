"""Единый in-process single-writer gate и счётчики lock-контеншна SQLite.

Все SQLite-соединения процесса к одному файлу БД (основное aiosqlite-
соединение ``DatabaseService``, магазин, голосования, панель, аватар,
журнал мемов, smart_cache, файловые claim/слоты) сериализуют запись через
один gate на канонический путь файла. Это устраняет конкуренцию разных
соединений за SQLite write-lock внутри процесса: ожидание происходит в
Python (асинхронно для event loop и в worker-thread для sync-store), а не
в ``busy_timeout`` SQLite и не с блокировкой event loop.

Gate поддерживает reentrancy по владельцу: asyncio-задача или поток.
Счётчики ``lock retry`` / ``lock exhausted`` — единые для всех подсистем
(``database_lock_retry_total`` / ``database_lock_exhausted_total`` в
``services.database`` читают их отсюда). Внешний процесс (CLI) gate не
видит: для него сохраняются штатные SQLite ``busy_timeout`` и bounded
retry вызывающего, без увеличения лимитов.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import threading
import time
import weakref
from pathlib import Path
from typing import Any, Callable, Iterable

logger = logging.getLogger(__name__)

#: Совпадает с каноническими константами ``services.database``.
LOCK_RETRIES = 3
LOCK_BACKOFF = 0.1
#: Стандартные паузы bounded-retry sync-хранилищ (3 попытки всего).
SYNC_BACKOFFS = (0.05, 0.10, 0.20)

_lock_exhausted_total = 0
_lock_retry_total = 0
_counter_lock = threading.Lock()


def database_lock_exhausted_total() -> int:
    with _counter_lock:
        return _lock_exhausted_total


def database_lock_retry_total() -> int:
    with _counter_lock:
        return _lock_retry_total


def note_lock_retry() -> None:
    """Учесть одну выполненную повторную попытку (единый счётчик)."""
    global _lock_retry_total
    with _counter_lock:
        _lock_retry_total += 1


def note_lock_exhausted(
    subsystem: str,
    op_name: str,
    attempts: int,
    exc: BaseException,
    *,
    chat_id: Any = None,
    log: logging.Logger | None = None,
) -> None:
    """Учесть исчерпание попыток ровно один раз и записать WARNING.

    ``subsystem`` — владелец операции (``database``, ``shop_votes``,
    ``shop_store``, ``shop_panel``, ``smart_cache``, ``meme_initiative``...).
    Счётчик канонический: mca_events/self_diag видят все подсистемы.
    """
    global _lock_exhausted_total
    with _counter_lock:
        _lock_exhausted_total += 1
    target = log or logger
    target.warning(
        "database: lock exhausted | event=database_lock_exhausted | "
        "subsystem=%s | op=%s | attempts=%d | chat_id=%s | error=%s",
        subsystem, op_name, int(attempts), chat_id, exc, exc_info=True,
    )


def is_locked_error(exc: BaseException) -> bool:
    """Только SQLite ``locked``/``busy`` ошибки (не маскируем остальные)."""
    if not isinstance(exc, (Exception,)):
        return False
    try:
        import sqlite3
        import aiosqlite
        if not isinstance(exc, (sqlite3.OperationalError,
                                aiosqlite.OperationalError)):
            return False
    except Exception:      # pragma: no cover - defensive
        pass
    text = str(exc).lower()
    return "locked" in text or "busy" in text


def is_memory_path(path: Any) -> bool:
    if path is None:
        return True
    try:
        raw = os.fspath(path)
    except TypeError:
        raw = str(path)
    token = str(raw).strip()
    return (not token or token == ":memory:"
            or token.startswith("file::memory:")
            or "mode=memory" in token)


def canonical_path_key(path: Any) -> str:
    """Ключ gate: реальный путь файла (in-memory — уникальный ключ)."""
    raw = os.fspath(path) if isinstance(path, (str, os.PathLike)) \
        else str(path)
    try:
        return str(Path(raw).resolve())
    except Exception:
        return os.path.abspath(raw)


class WriteGate:
    """Reentrant single-writer gate для одного SQLite-файла.

    Ожидающие asyncio-задачи не блокируют event loop; sync-потоки ждут на
    ``threading.Condition``. Владелец — объект-токен (Task или tuple потока),
    поэтому gate безопасно захватывать и освобождать из разных потоков.
    """

    def __init__(self, key: str) -> None:
        self.key = key
        self._cond = threading.Condition(threading.Lock())
        self._owner: Any = None
        self._depth = 0
        self._async_waiters: list[tuple[asyncio.Future, asyncio.AbstractEventLoop]] = []

    def is_locked(self) -> bool:
        with self._cond:
            return self._owner is not None

    def owner(self) -> Any:
        with self._cond:
            return self._owner

    def acquire_sync(self, token: Any) -> None:
        with self._cond:
            while self._owner is not None and self._owner != token:
                self._cond.wait()
            self._owner = token
            self._depth += 1

    async def acquire_async(self, token: Any) -> None:
        loop = asyncio.get_running_loop()
        while True:
            with self._cond:
                if self._owner is None or self._owner == token:
                    self._owner = token
                    self._depth += 1
                    return
                future = loop.create_future()
                self._async_waiters.append((future, loop))
            try:
                await future
            except asyncio.CancelledError:
                with self._cond:
                    self._async_waiters = [
                        item for item in self._async_waiters
                        if item[0] is not future
                    ]
                raise

    def release(self, token: Any) -> None:
        wake: list[tuple[asyncio.Future, asyncio.AbstractEventLoop]] = []
        with self._cond:
            if self._owner != token:
                # Неверный владелец не должен молча освободить чужой lock.
                raise RuntimeError(
                    f"sqlite write gate release by non-owner | key={self.key}")
            self._depth -= 1
            if self._depth > 0:
                return
            self._owner = None
            self._depth = 0
            self._cond.notify_all()
            if self._async_waiters:
                wake = self._async_waiters
                self._async_waiters = []
        for future, loop in wake:
            try:
                loop.call_soon_threadsafe(_wake_future, future)
            except RuntimeError:
                # Loop уже закрыт — ожидающий получил отмену/ошибку сам.
                pass


def _wake_future(future: asyncio.Future) -> None:
    if not future.done():
        future.set_result(None)


_gates_lock = threading.Lock()
_gates: "weakref.WeakValueDictionary[str, WriteGate]" = (
    weakref.WeakValueDictionary())


def get_write_gate(path: Any) -> WriteGate:
    """Общий gate процесса для файла ``path`` (in-memory — отдельный)."""
    if is_memory_path(path):
        return WriteGate(":memory:")
    key = canonical_path_key(path)
    with _gates_lock:
        gate = _gates.get(key)
        if gate is None:
            gate = WriteGate(key)
            _gates[key] = gate
        return gate


def sync_token() -> tuple:
    return ("thread", threading.get_ident())


async def async_token() -> asyncio.Task:
    task = asyncio.current_task()
    if task is None:      # pragma: no cover - вызов вне задачи
        raise RuntimeError("async sqlite write gate requires a running task")
    return task


@contextlib.contextmanager
def sync_write_guard(path: Any):
    """Синхронный захват канонического single-writer gate (reentrant)."""
    gate = get_write_gate(path)
    token = sync_token()
    gate.acquire_sync(token)
    try:
        yield gate
    finally:
        gate.release(token)


@contextlib.asynccontextmanager
async def async_write_guard(path: Any):
    """Асинхронный захват gate без блокировки event loop."""
    gate = get_write_gate(path)
    token = await async_token()
    await gate.acquire_async(token)
    try:
        yield gate
    finally:
        gate.release(token)


def sync_retry_write(
    path: Any,
    fn: Callable[[], Any],
    *,
    subsystem: str,
    op_name: str,
    attempts: int = LOCK_RETRIES,
    backoffs: Iterable[float] = SYNC_BACKOFFS,
    busy_timeout_ms: int | None = None,
    chat_id: Any = None,
    log: logging.Logger | None = None,
) -> Any:
    """Выполнить короткую sync-запись под gate с bounded retry на locked.

    Повтор только для SQLite ``locked``; каждая повторная попытка
    учитывается в каноническом счётчике, исчерпание — ровно один WARNING +
    канонический счетчик + re-raise. Внешний lock (другой процесс) лечится
    существующим busy_timeout и bounded retry, без его увеличения.
    """
    delays = tuple(backoffs) or (0.0,)
    total = max(1, int(attempts))
    attempt = 0
    last_exc: BaseException | None = None
    target_log = log or logger
    while True:
        attempt += 1
        try:
            with sync_write_guard(path):
                return fn()
        except BaseException as exc:
            if not is_locked_error(exc):
                raise
            last_exc = exc
            if attempt >= total:
                note_lock_exhausted(
                    subsystem, op_name, attempt, exc,
                    chat_id=chat_id, log=target_log)
                raise
            note_lock_retry()
        delay = delays[min(attempt - 1, len(delays) - 1)]
        if delay:
            time.sleep(delay)
    # unreachable
    raise last_exc if last_exc is not None else RuntimeError("unreachable")
