"""SQLITE-LOCK-CONTENTION-01 — shared in-process single-writer gate.

Verifies the canonical gate reused by DatabaseService and the sync SQLite
stores: cross-subsystem serialization, reentrancy, non-blocking event-loop
waiting, and one canonical lock-retry/exhaustion counter across subsystems.
"""
from __future__ import annotations

import asyncio
import logging
import sqlite3
import threading
import time

import pytest

from services import sqlite_write_gate as gate
from services.database import (
    DatabaseService,
    database_lock_exhausted_total,
    database_lock_retry_total,
)
from services.shop_catalog import ProductKey
from services.shop_panel_store import SQLitePanelDraftStore
from services.smart_cache import smart_cache_lock_exhausted_total


def _locked() -> sqlite3.OperationalError:
    return sqlite3.OperationalError("database is locked")


def test_gate_is_shared_for_same_canonical_file(tmp_path):
    path = tmp_path / "shared.db"
    db = DatabaseService(str(path))
    try:
        canonical = gate.get_write_gate(path)
        assert db._gate is canonical
        assert gate.get_write_gate(str(path)) is canonical
        assert gate.get_write_gate(path.resolve()) is canonical
    finally:
        # No connection opened; nothing to close in DatabaseService.
        pass


def test_gate_reentrant_for_sync_thread_and_async_task(tmp_path):
    path = tmp_path / "reentrant.db"
    with gate.sync_write_guard(path):
        with gate.sync_write_guard(path):
            assert gate.get_write_gate(path).is_locked()

    async def scenario():
        async with gate.async_write_guard(path):
            async with gate.async_write_guard(path):
                assert gate.get_write_gate(path).is_locked()
        assert not gate.get_write_gate(path).is_locked()

    asyncio.run(scenario())


@pytest.mark.asyncio
async def test_database_transaction_and_sync_store_share_the_same_gate(
        tmp_path):
    path = tmp_path / "shared-store.db"
    db = DatabaseService(str(path))
    await db.initialize()
    panel = await asyncio.to_thread(SQLitePanelDraftStore, str(path))
    try:
        entered = asyncio.Event()
        release = asyncio.Event()

        async def hold_database_writer():
            async with db.serialized():
                entered.set()
                await release.wait()

        holder = asyncio.create_task(hold_database_writer())
        await entered.wait()
        panel_task = asyncio.create_task(asyncio.to_thread(
            panel.create, chat_id=-1001, user_id=77,
            product_key=ProductKey.MODERATION, duration_seconds=600,
            stage="awaiting_description"))
        ticks = 0
        for _ in range(5):
            await asyncio.sleep(0.01)
            ticks += 1
        assert not panel_task.done(), "sync store must wait on the shared gate"
        assert ticks == 5, "waiting must not block the event loop"
        release.set()
        await asyncio.wait_for(asyncio.gather(holder, panel_task), timeout=5.0)
        session = await asyncio.to_thread(panel.get, -1001, 77)
        assert session is not None
        saved = session
        saved.description = "saved through the shared gate"
        assert await panel.run_async("save", saved) is not None
        assert (await asyncio.to_thread(panel.get, -1001, 77)).description == \
            "saved through the shared gate"
    finally:
        await asyncio.to_thread(panel.close)
        await db.close()


@pytest.mark.asyncio
async def test_async_gate_wait_does_not_block_event_loop(tmp_path):
    path = tmp_path / "wait.db"
    order: list[tuple[str, float]] = []
    entered = asyncio.Event()

    async def owner():
        async with gate.async_write_guard(path):
            order.append(("owner_acquire", time.monotonic()))
            entered.set()
            await asyncio.sleep(0.15)
            order.append(("owner_release", time.monotonic()))

    def sync_writer():
        with gate.sync_write_guard(path):
            order.append(("sync_acquire", time.monotonic()))

    ticks = 0

    async def ticker():
        nonlocal ticks
        while not any(item[0] == "sync_acquire" for item in order):
            ticks += 1
            await asyncio.sleep(0.01)

    owner_task = asyncio.create_task(owner())
    await entered.wait()
    sync_task = asyncio.create_task(asyncio.to_thread(sync_writer))
    tick_task = asyncio.create_task(ticker())
    await asyncio.wait_for(asyncio.gather(owner_task, sync_task, tick_task),
                           timeout=5.0)
    assert ticks >= 3, "event loop must keep ticking while sync writer waits"
    assert [name for name, _ in order] == [
        "owner_acquire", "owner_release", "sync_acquire"]
    assert order[2][1] >= order[1][1]


def test_retry_exhaustion_uses_canonical_counters_and_subsystem_log(
        tmp_path, caplog):
    path = tmp_path / "counters.db"
    before_retry = database_lock_retry_total()
    before_exhausted = database_lock_exhausted_total()
    before_cache = smart_cache_lock_exhausted_total()
    calls = {"n": 0}

    def always_locked():
        calls["n"] += 1
        raise _locked()

    with caplog.at_level(logging.WARNING):
        with pytest.raises(sqlite3.OperationalError):
            gate.sync_retry_write(
                path, always_locked, subsystem="test_sub",
                op_name="probe_op", attempts=2, backoffs=(0.0,))

    assert calls["n"] == 2
    assert database_lock_retry_total() == before_retry + 1
    assert database_lock_exhausted_total() == before_exhausted + 1
    assert smart_cache_lock_exhausted_total() == before_cache + 1
    events = [r for r in caplog.records
              if "event=database_lock_exhausted" in r.message]
    assert events, "exhaustion must emit the canonical structural WARNING"
    assert "subsystem=test_sub" in events[0].message
    assert "op=probe_op" in events[0].message


def test_non_lock_error_not_retried_or_counted(tmp_path):
    path = tmp_path / "nonlock.db"
    before_retry = database_lock_retry_total()
    before_exhausted = database_lock_exhausted_total()
    calls = {"n": 0}

    def boom():
        calls["n"] += 1
        raise ValueError("not a sqlite lock")

    with pytest.raises(ValueError):
        gate.sync_retry_write(
            path, boom, subsystem="test_sub", op_name="probe_op",
            attempts=3, backoffs=(0.0,))

    assert calls["n"] == 1
    assert database_lock_retry_total() == before_retry
    assert database_lock_exhausted_total() == before_exhausted


def test_sync_gate_serializes_real_threads(tmp_path):
    path = tmp_path / "threads.db"
    active = {"n": 0, "max": 0}
    lock = threading.Lock()
    errors: list[BaseException] = []

    def worker():
        try:
            for _ in range(5):
                with gate.sync_write_guard(path):
                    with lock:
                        active["n"] += 1
                        active["max"] = max(active["max"], active["n"])
                    time.sleep(0.002)
                    with lock:
                        active["n"] -= 1
        except BaseException as exc:      # pragma: no cover - failure detail
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5.0)
        assert not thread.is_alive()
    assert errors == []
    assert active["max"] == 1
    assert not gate.get_write_gate(path).is_locked()


@pytest.mark.asyncio
async def test_event_loop_sync_acquire_fails_fast_on_contended_gate(tmp_path):
    """A misused sync guard on a running loop must never wait forever.

    The owner task holds the shared gate across ``await``; a synchronous
    acquisition on the same event-loop thread now raises a specific diagnostic
    exception immediately instead of blocking Condition.wait forever.
    """
    path = tmp_path / "loop-contended.db"
    entered = asyncio.Event()
    release = asyncio.Event()

    async def owner():
        async with gate.async_write_guard(path):
            entered.set()
            await release.wait()

    owner_task = asyncio.create_task(owner())
    try:
        await entered.wait()
        started = time.monotonic()
        with pytest.raises(gate.SyncGateEventLoopBlockedError) as caught:
            with gate.sync_write_guard(path):
                pass  # pragma: no cover - must fail fast
        elapsed = time.monotonic() - started
        assert elapsed < 1.0, (
            f"event-loop sync gate wait took {elapsed:.3f}s instead of failing")
        message = str(caught.value)
        assert "event-loop thread" in message
        assert "key=" in message and gate.canonical_path_key(path) in message
        assert "owner=task:" in message
        assert "asyncio.to_thread" in message
        # The event loop remained responsive after the diagnostic failure.
        await asyncio.sleep(0)
        assert not owner_task.done()
    finally:
        release.set()
        await asyncio.wait_for(owner_task, timeout=5.0)
    # Once uncontended, a sync guard on the loop thread remains fast and
    # reentrant (no artificial ban on the API, only on contended waiting).
    with gate.sync_write_guard(path):
        with gate.sync_write_guard(path):
            assert gate.get_write_gate(path).is_locked()
    assert not gate.get_write_gate(path).is_locked()
