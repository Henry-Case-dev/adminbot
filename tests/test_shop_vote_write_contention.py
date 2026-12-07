"""SQLITE-WRITE-CONTENTION-01 — bounded write contention and expiry batches.

Real two-connection contention (not a mock): one connection holds
``BEGIN IMMEDIATE`` while the store's bounded busy/retry path writes.  The
D3 dedicated read connection is preserved; expiry/purge stay bounded and run
off the event loop.
"""
from __future__ import annotations

import ast
import pathlib
import sqlite3
import threading
import time

import pytest

from services import shop_votes as votes
from tests.test_shop_vote_lifecycle import CHAT, BUYER, _close, _stack

PRODUCT = "moderation"


def _session(session_id: str, *, expires_at: int) -> votes.CheckoutSession:
    return votes.CheckoutSession(
        session_id=session_id, user_id=BUYER, chat_id=CHAT,
        product_key=PRODUCT, state=votes.SESSION_COLLECTING,
        proposal_text="probe", expires_at=int(expires_at),
        created_at=1, updated_at=1)


def test_two_connection_contention_is_absorbed_by_bounded_retry(tmp_path):
    path = str(tmp_path / "contention.db")
    store = votes.ShopVoteStore(path)
    writer = sqlite3.connect(path, isolation_level=None,
                             check_same_thread=False)
    writer.execute("BEGIN IMMEDIATE")
    # Make each SQLite wait short so the bounded retry, not a long busy wait,
    # is what absorbs the transient lock.
    store._conn.execute("PRAGMA busy_timeout=50")
    release = threading.Timer(0.15, writer.rollback)
    release.start()
    started = time.monotonic()
    try:
        created = store.create_session(_session("contended", expires_at=10_000))
        elapsed = time.monotonic() - started
        assert created is True
        assert elapsed < 2.0, f"write waited {elapsed:.2f}s"
        assert store.session("contended") is not None
        assert store._conn.in_transaction is False
    finally:
        release.cancel()
        writer.close()
        store.close()


def test_expiry_batches_are_bounded(tmp_path):
    store = votes.ShopVoteStore(str(tmp_path / "expiry.db"))
    try:
        for index in range(5):
            assert store.create_session(
                _session(f"expired-{index}", expires_at=100)) is True
        assert store.create_session(
            _session("active", expires_at=10_000)) is True
        assert store.expire_sessions(now=200, limit=2) == 2
        assert store.expire_sessions(now=200, limit=2) == 2
        assert store.expire_sessions(now=200, limit=2) == 1
        assert store.expire_sessions(now=200, limit=2) == 0
        assert store.session("active").state == votes.SESSION_COLLECTING
    finally:
        store.close()


@pytest.mark.asyncio
async def test_recover_stale_offloads_expiry_with_the_same_batch(tmp_path):
    stack = _stack(tmp_path)
    try:
        calls: list[tuple] = []
        original = stack.store.run_async

        async def spy(op, *args, **kwargs):
            calls.append((op, args, kwargs))
            return await original(op, *args, **kwargs)

        stack.store.run_async = spy
        await stack.lifecycle.recover_stale(limit=3)
        expiry = [call for call in calls if call[0] == "expire_sessions"]
        purge = [call for call in calls if call[0] == "purge_sessions"]
        assert expiry and expiry[0][2].get("limit") == 3
        assert purge and purge[0][2].get("limit") == 3
    finally:
        _close(stack)


def test_no_await_inside_a_write_transaction_block():
    """A write lock must never be held across an await/IO suspension."""
    root = pathlib.Path(__file__).resolve().parent.parent
    tree = ast.parse((root / "services" / "shop_votes.py").read_text(
        encoding="utf-8"))
    offenders = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.With):
            continue
        atomic = any(
            isinstance(item.context_expr, ast.Call)
            and isinstance(item.context_expr.func, ast.Attribute)
            and item.context_expr.func.attr == "atomic"
            for item in node.items)
        if atomic and any(isinstance(child, ast.Await)
                          for child in ast.walk(node)):
            offenders.append(node.lineno)
    assert offenders == [], f"await inside store.atomic() at lines {offenders}"


def test_read_connection_and_busy_timeout_are_preserved(tmp_path):
    store = votes.ShopVoteStore(str(tmp_path / "pragmas.db"))
    try:
        assert store._read_conn is not None
        busy = store._conn.execute("PRAGMA busy_timeout").fetchone()[0]
        assert int(busy) == votes.BUSY_TIMEOUT_MS
        journal = store._conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert str(journal).lower() == "wal"
    finally:
        store.close()
