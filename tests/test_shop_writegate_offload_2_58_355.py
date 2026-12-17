"""P0-INCIDENT-SHOP-WORKER-WRITE-GATE-DEADLOCK-01 exact reproducer.

An async task owns the process-wide SQLite write gate while awaiting.  The
shop maintenance sweep must offload every synchronous session-store read/write
(including atomic ``expire_due_drafts`` / window detach) to a worker thread so
the loop keeps ticking, the worker waits for the gate, and the sweep finishes
with the correct expired-draft result once the holder releases it.
"""
from __future__ import annotations

import asyncio
import time
from datetime import timedelta

import pytest

from handlers import shop_panel as panel_handler
from services import shop_panel as panel
from services import sqlite_write_gate as gate
from tests.test_shop_panel import BUYER, CHAT, NOW
from tests.test_shop_window_done_retry_05 import (
    _draft,
    _durable,
    _stack,
)


@pytest.fixture(autouse=True)
def _isolate_panel():
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    yield
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()


@pytest.mark.asyncio
async def test_sweep_offloads_contended_write_gate_and_expires_draft(
        tmp_path):
    clock = [NOW]
    stack = _stack()
    path = tmp_path / "panel.db"
    store = _durable(stack, path, clock)
    try:
        draft = _draft(store, stage="awaiting_description", message_id=701)
        token = draft.token
        # Advance beyond the default 180s clarification wait: the sweep's
        # atomic expire_due_drafts must spend the shared write gate.
        clock[0] = NOW + timedelta(seconds=600)

        entered = asyncio.Event()
        release = asyncio.Event()

        async def holder():
            async with gate.async_write_guard(path):
                entered.set()
                await release.wait()

        holder_task = asyncio.create_task(holder())
        await entered.wait()
        ticks = 0
        done = False

        async def ticker():
            nonlocal ticks
            while not done:
                ticks += 1
                await asyncio.sleep(0.01)

        tick_task = asyncio.create_task(ticker())
        sweep_task = asyncio.create_task(
            panel_handler.sweep_shop_windows(now=clock[0]))
        try:
            await asyncio.sleep(0.15)
            # The sweep is waiting in an off-loop worker for the gate; the
            # loop remains fully responsive and the sweep has not finished.
            assert not sweep_task.done()
            assert ticks >= 3, ticks
            started = time.monotonic()
            release.set()
            result = await asyncio.wait_for(sweep_task, timeout=5.0)
            elapsed = time.monotonic() - started
            assert elapsed < 2.0, elapsed
        finally:
            done = True
            release.set()
            await asyncio.gather(tick_task, return_exceptions=True)
            await asyncio.wait_for(holder_task, timeout=5.0)

        assert result["timed_out"] == 1, result
        saved = await asyncio.to_thread(store.get, CHAT, BUYER)
        assert saved is not None and saved.token == token
        assert saved.stage == "expired"
        assert not gate.get_write_gate(path).is_locked()
    finally:
        await asyncio.to_thread(store.close)
