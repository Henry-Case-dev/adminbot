"""P0 vote integrity audit (2026-12-16): native/durable reconciliation.

Exact production shape: Telegram reports 14 FOR / 10 AGAINST (total 24),
durable store holds 12 FOR / 10 AGAINST plus one retracted empty ballot; two
FOR poll_answers were lost before P0AB.  The frozen policy is quorum-free
strict majority (FOR > AGAINST).  The old finalizer compared total 24 vs
recorded 22 and failed as ``incomplete_ballots`` / refund-attention even
though the outcome is reliably approved from verified period ballots plus
Telegram's native option breakdown.

All lifecycle tests use the real store/lifecycle/grant/order code on an
isolated SQLite file; only the Telegram boundary is simulated.
"""
from __future__ import annotations

import asyncio
import sqlite3
import stat
import threading
import time
from types import SimpleNamespace

import pytest

from services import shop_vote_conditions as conditions
from services import shop_votes as votes
from services.shop_votes import ShopVoteStore
from services import telegram_update_gate as update_gate
from handlers import shop_votes as shop_handlers
from services.shop_orders import OrderStatus
from tests.support import vote_simulation as sim


class Crash(BaseException):
    """Simulated abrupt process termination (bypasses Exception handlers)."""


VOTER_IDS = list(range(1001, 1023))
RETRACTED = 1023
LOST_A, LOST_B = 9002, 9003


def _members(*extra: int) -> dict[int, str]:
    ids = [*VOTER_IDS, RETRACTED, LOST_A, LOST_B,
           sim.DEFAULT_TARGET, sim.DEFAULT_BUYER, *extra]
    return {int(uid): "member" for uid in ids}


def _document(*, poll_seconds: int = 43200) -> dict:
    return conditions.build_deterministic_document(
        capability="mute",
        duration_seconds=600,
        cadence=1,
        target_scope="member",
        target_user_id=sim.DEFAULT_TARGET,
        target_username=f"u{sim.DEFAULT_TARGET}",
        target_label=f"U{sim.DEFAULT_TARGET}",
        initiator_user_id=sim.DEFAULT_BUYER,
        revision=1,
        decision_mode="poll",
        poll_duration_seconds=poll_seconds,
    )


async def _open_vote(stack, *, poll_seconds: int = 43200, price: int = 0):
    order = await sim.purchase(
        stack, sim.ProductKey.MODERATION, price=price,
        duration_seconds=600,
        target=sim.moderation_target(duration_seconds=600),
        vote_policy=_document(poll_seconds=poll_seconds))
    await sim.publish_via_worker(stack)
    return order, sim.latest_vote(stack, order.order_id)


def _add_native_ballots(stack, vote, *, lost_yes: int = 0, lost_no: int = 0):
    poll = stack.session.polls[vote.poll_id]
    for index in range(lost_yes):
        poll["ballots"][LOST_A if index == 0 else LOST_B] = (
            votes.OPTION_YES,)
    for index in range(lost_no):
        poll["ballots"][LOST_A if index == 0 else LOST_B] = (
            votes.OPTION_NO,)


async def _production_shape(stack, *, lost_yes: int = 2, lost_no: int = 0,
                            price: int = 0):
    order, vote = await _open_vote(stack, poll_seconds=43200, price=price)
    assert vote.closes_at - vote.opens_at == 43200
    # 12 FOR, 10 AGAINST durable; one participant voted then retracted.
    for uid in VOTER_IDS[:12]:
        await stack.cast(vote.vote_id, uid, votes.OPTION_YES)
    for uid in VOTER_IDS[12:22]:
        await stack.cast(vote.vote_id, uid, votes.OPTION_NO)
    await stack.cast(vote.vote_id, RETRACTED, votes.OPTION_YES)
    await stack.cast(vote.vote_id, RETRACTED, None)
    stored = stack.vote_store.ballots(vote.vote_id)
    assert sum(1 for b in stored if b.retracted) == 1
    assert len([b for b in stored if not b.retracted]) == 22
    if lost_yes or lost_no:
        _add_native_ballots(stack, vote, lost_yes=lost_yes, lost_no=lost_no)
    return order, vote


async def _finalize_at_deadline(stack, vote):
    stack.advance(int(vote.closes_at) - int(stack.clock["now"]) + 1)
    await stack.run_vote_worker()


@pytest.mark.asyncio
async def test_production_shape_lost_two_yes_still_executes_approved(tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=30, members=_members())
    try:
        order, vote = await _production_shape(stack)
        await _finalize_at_deadline(stack, vote)
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_EXECUTED, (
            row.failure_reason, dict(row.result or {}))
        assert row.result["approved"] is True
        assert row.result["yes"] == 12 and row.result["no"] == 10
        assert row.result["native_total"] == 24
        assert row.result["native_options"] == [14, 10]
        assert row.result["native_missing_yes"] == 2
        assert row.result["native_missing_no"] == 0
        assert row.result["reconciled_from_native"] is True
        assert row.result["recorded"] == 22
        assert row.result["period_recorded"] == 22
        assert [r["user_id"] for r in stack.session.restricted] \
            == [sim.DEFAULT_TARGET]
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
        # Restart after execution never repeats the moderation effect.
        restarted = await sim.restart(stack)
        stack = restarted
        await stack.run_vote_worker()
        assert stack.vote_store.get(vote.vote_id).state == (
            votes.VOTE_EXECUTED)
        assert len(stack.session.restricted) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_lost_no_votes_could_flip_outcome_fails_honestly(tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=30, members=_members())
    try:
        order, vote = await _production_shape(stack, lost_yes=0, lost_no=2)
        await _finalize_at_deadline(stack, vote)
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_FAILED
        assert row.failure_reason == "incomplete_ballots"
        assert row.result["reason"] == "incomplete_ballots"
        assert row.result["reconciliation"] == (
            "ambiguous_lost_ballot_eligibility")
        assert row.result["native_options"] == [12, 12]
        assert row.result["native_missing_no"] == 2
        assert stack.session.restricted == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_lost_yes_reliably_rejected_when_even_best_case_fails(tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=20, members=_members())
    try:
        order, vote = await _open_vote(stack, poll_seconds=43200)
        for uid in VOTER_IDS[:2]:
            await stack.cast(vote.vote_id, uid, votes.OPTION_YES)
        for uid in VOTER_IDS[2:12]:
            await stack.cast(vote.vote_id, uid, votes.OPTION_NO)
        _add_native_ballots(stack, vote, lost_yes=2)
        await _finalize_at_deadline(stack, vote)
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_REJECTED
        assert row.failure_reason == "vote_not_passed"
        assert row.result["approved"] is False
        assert row.result["yes"] == 2 and row.result["no"] == 10
        assert row.result["native_options"] == [4, 10]
        assert row.result["reconciled_from_native"] is True
        assert stack.session.restricted == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_native_option_contradiction_fails_closed(tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=30, members=_members())
    try:
        order, vote = await _production_shape(stack, lost_yes=0, lost_no=0)
        # Same 24 total, but native says 11 FOR while durable has 12 FOR:
        # the two records cannot describe the same closed poll.
        poll = stack.session.polls[vote.poll_id]
        # Remove one recorded yes from Telegram and add two lost no's so the
        # native totals become 11 FOR / 13 AGAINST (24).
        first_yes = VOTER_IDS[0]
        poll["ballots"].pop(first_yes, None)
        for index in range(2):
            poll["ballots"][LOST_A if index == 0 else LOST_B] = (
                votes.OPTION_NO,)
        await _finalize_at_deadline(stack, vote)
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_FAILED
        assert row.failure_reason == "incomplete_ballots"
        assert row.result["reconciliation"] == "native_record_inconsistent"
        assert stack.session.restricted == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_closed_update_snapshot_options_survive_failed_stop_poll(
        tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=30, members=_members())
    try:
        order, vote = await _production_shape(stack)
        assert stack.lifecycle.record_poll_closed(
            vote.poll_id, native_total=24, native_options=[14, 10])
        snapshot = stack.vote_store.get(vote.vote_id).result
        assert snapshot["closed"] is True
        assert snapshot["native_total"] == 24
        assert snapshot["native_options"] == [14, 10]
        stack.session.stop_poll_raises = True
        await _finalize_at_deadline(stack, vote)
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_EXECUTED, (
            row.failure_reason, dict(row.result or {}))
        assert row.result["closed_source"] == "closed_update"
        assert row.result["native_options"] == [14, 10]
        assert row.result["yes"] == 12 and row.result["no"] == 10
        assert [r["user_id"] for r in stack.session.restricted] \
            == [sim.DEFAULT_TARGET]
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_total_only_snapshot_production_shape_is_ambiguous(tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=30, members=_members())
    try:
        order, vote = await _production_shape(stack)
        # An old/partial closed snapshot knows only total 24, not the option
        # split; with 12:10 durable the two lost ballots could be 2 NO and
        # change the outcome, so honest non-execution is required.
        assert stack.lifecycle.record_poll_closed(
            vote.poll_id, native_total=24)
        stack.session.stop_poll_raises = True
        await _finalize_at_deadline(stack, vote)
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_FAILED
        assert row.failure_reason == "incomplete_ballots"
        assert row.result["reconciliation"] == (
            "ambiguous_lost_ballot_eligibility")
        assert "native_options" not in row.result
        assert stack.session.restricted == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_total_only_clear_margin_still_confirms_via_bounds(tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=11, members=_members())
    try:
        order, vote = await _open_vote(stack, poll_seconds=43200)
        for uid in VOTER_IDS[:2]:
            await stack.cast(vote.vote_id, uid, votes.OPTION_YES)
        _add_native_ballots(stack, vote, lost_yes=1)
        assert stack.lifecycle.record_poll_closed(
            vote.poll_id, native_total=3)
        stack.session.stop_poll_raises = True
        await _finalize_at_deadline(stack, vote)
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        assert row.result["yes"] == 2 and row.result["no"] == 0
        assert row.result["native_missing_bound"] == 1
        assert row.result["tally_source"] == (
            "verified_period_ballots_bounded_native_total")
        assert [r["user_id"] for r in stack.session.restricted] \
            == [sim.DEFAULT_TARGET]
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_restart_immediately_before_deadline_executes_once(tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=30, members=_members())
    try:
        order, vote = await _production_shape(stack)
        stack.advance(int(vote.closes_at) - int(stack.clock["now"]) - 1)
        restarted = await sim.restart(stack)
        stack = restarted
        assert stack.vote_store.get(vote.vote_id).state == votes.VOTE_OPEN
        # Existing votes and Telegram's lost native ballots survive restart.
        assert len([b for b in stack.vote_store.ballots(vote.vote_id)
                    if not b.retracted]) == 22
        await _finalize_at_deadline(stack, vote)
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        assert row.result["yes"] == 12 and row.result["no"] == 10
        assert len(stack.session.restricted) == 1
        # Second restart/tick is idempotent.
        restarted2 = await sim.restart(stack)
        stack = restarted2
        await stack.lifecycle.finalize_due()
        await stack.lifecycle.recover_stale()
        assert stack.vote_store.get(vote.vote_id).state == (
            votes.VOTE_EXECUTED)
        assert len(stack.session.restricted) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_revote_retract_and_lost_ballot_combination(tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=10, members=_members())
    try:
        order, vote = await _open_vote(stack, poll_seconds=43200)
        # V0 changes FOR -> AGAINST -> FOR; V1 votes then retracts; V2 AGAINST;
        # V3 FOR; one lost native FOR.
        v0, v1, v2, v3 = VOTER_IDS[:4]
        await stack.cast(vote.vote_id, v0, votes.OPTION_YES)
        await stack.cast(vote.vote_id, v0, votes.OPTION_NO)
        await stack.cast(vote.vote_id, v0, votes.OPTION_YES)
        await stack.cast(vote.vote_id, v1, votes.OPTION_YES)
        await stack.cast(vote.vote_id, v1, None)
        await stack.cast(vote.vote_id, v2, votes.OPTION_NO)
        await stack.cast(vote.vote_id, v3, votes.OPTION_YES)
        _add_native_ballots(stack, vote, lost_yes=1)
        # Known 2 FOR / 1 AGAINST + 1 lost FOR = native 3 FOR / 1 AGAINST.
        await _finalize_at_deadline(stack, vote)
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_EXECUTED, (
            row.failure_reason, dict(row.result or {}))
        assert row.result["yes"] == 2 and row.result["no"] == 1
        assert row.result["native_options"] == [3, 1]
        assert row.result["native_missing_yes"] == 1
        stored = stack.vote_store.ballots(vote.vote_id)
        assert [b.user_id for b in stored if b.retracted] == [v1]
        assert len(stack.session.restricted) == 1
    finally:
        await stack.close()


# ── durable ballot spool audit ─────────────────────────────────────────────
async def _open_spool_vote(tmp_path, name="spool.db"):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=6, members=_members())
    order, vote = await _open_vote(stack, poll_seconds=600)
    return stack, order, vote


@pytest.mark.asyncio
async def test_write_ahead_spool_exists_before_sqlite_lock_wait(tmp_path):
    stack, order, vote = await _open_spool_vote(tmp_path)
    try:
        store = stack.vote_store
        store._conn.execute("PRAGMA busy_timeout=250")
        blocker = sqlite3.connect(stack.path, timeout=0,
                                  isolation_level=None,
                                  check_same_thread=False)
        blocker.execute("BEGIN IMMEDIATE")
        result: dict = {}

        def _write():
            try:
                result["value"] = store.record_ballot_open_result(
                    vote.vote_id, VOTER_IDS[0], [votes.OPTION_YES],
                    update_order=1, received_at=int(vote.closes_at) - 5)
            except BaseException as exc:  # noqa: BLE001
                result["error"] = exc

        worker = threading.Thread(target=_write, daemon=True)
        started = time.monotonic()
        worker.start()
        try:
            spool = store._ballot_spool_dir()
            deadline = time.monotonic() + 1.5
            while time.monotonic() < deadline:
                if spool is not None and any(spool.glob("*.json")):
                    break
                time.sleep(0.01)
            elapsed = time.monotonic() - started
            assert spool is not None and any(spool.glob("*.json")), (
                "write-ahead spool must exist before the lock wait ends")
            assert elapsed < 1.5
            assert worker.is_alive(), "DB transaction still waiting on lock"
            deadline = time.monotonic() + 1.5
            while time.monotonic() < deadline:
                if store.metrics()["ballot_spooled"] >= 1:
                    break
                time.sleep(0.01)
            assert worker.is_alive()
        finally:
            blocker.rollback()
            blocker.close()
            worker.join(timeout=5.0)
        assert "error" not in result, result.get("error")
        assert result["value"].accepted is True
        ballots = stack.vote_store.ballots(vote.vote_id)
        assert [(b.user_id, b.choice) for b in ballots] == [
            (VOTER_IDS[0], votes.OPTION_YES)]
        spool = store._ballot_spool_dir()
        assert spool is None or not any(spool.glob("*.json"))
        assert store.metrics()["ballot_spooled"] >= 1
    finally:
        await stack.close()


def test_spool_fsyncs_file_and_directory_and_cleans_failed_rename(
        tmp_path, monkeypatch):
    from services import shop_votes as sv

    path = str(tmp_path / "spool-fsync.db")
    conn = sqlite3.connect(path)
    votes.ensure_schema(conn)
    conn.close()
    store = ShopVoteStore(path)
    events: list[tuple] = []
    real_fsync = sv.os.fsync
    real_replace = sv.os.replace
    real_fsync_dir = sv._fsync_directory

    def _fsync(fd):
        try:
            is_dir = stat.S_ISDIR(sv.os.fstat(fd).st_mode)
        except OSError:
            is_dir = False
        events.append(("dir_fsync_fd" if is_dir else "file_fsync",
                       sv.os.path.basename(sv.os.readlink(
                           f"/proc/self/fd/{fd}")) if False else ""))
        real_fsync(fd)

    def _replace(src, dst):
        events.append(("replace", str(dst)))
        real_replace(src, dst)

    def _fsync_dir(directory):
        events.append(("fsync_dir", str(directory)))
        real_fsync_dir(directory)

    try:
        monkeypatch.setattr(sv.os, "fsync", _fsync)
        monkeypatch.setattr(sv.os, "replace", _replace)
        monkeypatch.setattr(sv, "_fsync_directory", _fsync_dir)
        payload = {"kind": "ballot", "vote_id": "v1", "user_id": 5,
                   "option_ids": [0], "update_order": 1,
                   "received_at": 100}
        target = store._write_spool_entry(payload)
        assert target is not None and target.exists()
        names = [event[0] for event in events]
        assert "file_fsync" in names and "replace" in names
        assert "fsync_dir" in names
        replace_index = names.index("replace")
        assert any(event[0] == "fsync_dir" and event[1] == str(target.parent)
                   for event in events[replace_index + 1:])
        assert names.index("file_fsync") < replace_index
        # Failed atomic rename returns None, leaves no partial/temp entries.
        monkeypatch.setattr(sv.os, "replace",
                            lambda *_a, **_k: (_ for _ in ()).throw(
                                OSError("disk full")))
        failed = store._write_spool_entry(payload)
        assert failed is None
        leftovers = list(target.parent.glob("*"))
        assert leftovers == [target]
        assert not any(p.name.endswith(".tmp") for p in leftovers)
    finally:
        store.close()


@pytest.mark.asyncio
async def test_spool_write_failure_never_reports_success_without_db_write(
        tmp_path, monkeypatch):
    stack, order, vote = await _open_spool_vote(tmp_path)
    try:
        store = stack.vote_store
        monkeypatch.setattr(store, "_write_spool_entry", lambda _payload: None)
        store._conn.execute("PRAGMA busy_timeout=100")
        blocker = sqlite3.connect(stack.path, timeout=0,
                                  isolation_level=None,
                                  check_same_thread=False)
        blocker.execute("BEGIN IMMEDIATE")
        try:
            with pytest.raises(sqlite3.OperationalError):
                store.record_ballot_open_result(
                    vote.vote_id, VOTER_IDS[0], [votes.OPTION_YES],
                    update_order=1, received_at=int(vote.closes_at) - 5,
                    retry_on_lock=False)
        finally:
            blocker.rollback()
            blocker.close()
        assert store.ballots(vote.vote_id) == []
        # With DB available the same call still persists the ballot.
        outcome = store.record_ballot_open_result(
            vote.vote_id, VOTER_IDS[0], [votes.OPTION_YES],
            update_order=1, received_at=int(vote.closes_at) - 5)
        assert outcome.accepted is True
        assert [b.user_id for b in store.ballots(vote.vote_id)] == [
            VOTER_IDS[0]]
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_crash_before_db_commit_preserves_spool_and_replays_restart(
        tmp_path, monkeypatch):
    stack, order, vote = await _open_spool_vote(tmp_path)
    try:
        store = stack.vote_store
        stack.session.apply_answer(vote.poll_id, VOTER_IDS[0],
                                   (votes.OPTION_YES,))

        def _crash(*_args, **_kwargs):
            raise Crash("killed before SQLite commit")

        monkeypatch.setattr(store, "_record_ballot_open_result_tx", _crash)
        with pytest.raises(Crash):
            store.record_ballot_open_result(
                vote.vote_id, VOTER_IDS[0], [votes.OPTION_YES],
                update_order=1, received_at=int(vote.closes_at) - 5)
        spool = store._ballot_spool_dir()
        assert spool is not None and len(list(spool.glob("*.json"))) == 1
        assert store.ballots(vote.vote_id) == []
        restarted = await sim.restart(stack)
        stack = restarted
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_EXECUTED, (
            row.failure_reason, dict(row.result or {}))
        assert row.result["yes"] == 1 and row.result["no"] == 0
        assert [r["user_id"] for r in stack.session.restricted] \
            == [sim.DEFAULT_TARGET]
        spool2 = stack.vote_store._ballot_spool_dir()
        assert spool2 is None or not any(spool2.glob("*.json"))
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_poll_closed_spool_preserves_option_counts_across_restart(
        tmp_path):
    stack, order, vote = await _open_spool_vote(tmp_path)
    try:
        for uid in VOTER_IDS[:2]:
            await stack.cast(vote.vote_id, uid, votes.OPTION_YES)
        # Total 3 / FOR 3: one lost native FOR; outcome remains approved.
        poll = stack.session.polls[vote.poll_id]
        poll["ballots"][LOST_A] = (votes.OPTION_YES,)
        store = stack.vote_store
        store._conn.execute("PRAGMA busy_timeout=50")
        blocker = sqlite3.connect(stack.path, timeout=0,
                                  isolation_level=None,
                                  check_same_thread=False)
        blocker.execute("BEGIN IMMEDIATE")
        try:
            with pytest.raises(sqlite3.OperationalError):
                store.record_poll_closed_update(
                    vote.poll_id, native_total=3, native_options=[3, 0],
                    received_at=int(vote.closes_at) - 2,
                    retry_on_lock=False)
        finally:
            blocker.rollback()
            blocker.close()
        spool = store._ballot_spool_dir()
        assert spool is not None
        files = list(spool.glob("*.json"))
        assert len(files) == 1
        import json
        entry = json.loads(files[0].read_text(encoding="utf-8"))
        assert entry["native_options"] == [3, 0]
        restarted = await sim.restart(stack)
        stack = restarted
        flushed = await stack.lifecycle.flush_pending_ballots(limit=50)
        assert flushed["drained"] >= 1
        snap = stack.vote_store.get(vote.vote_id).result
        assert snap["closed"] is True and snap["native_total"] == 3
        assert snap["native_options"] == [3, 0]
        stack.session.stop_poll_raises = True
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_EXECUTED, (
            row.failure_reason, dict(row.result or {}))
        assert row.result["yes"] == 2 and row.result["no"] == 0
        assert row.result["native_missing_yes"] == 1
    finally:
        await stack.close()


# ── polling acknowledgement gate ───────────────────────────────────────────
@pytest.mark.asyncio
async def test_polling_offset_withheld_until_durable_confirmation(monkeypatch):
    from aiogram import Dispatcher
    from aiogram.types import Update, PollAnswer, User

    dp = update_gate.DurableUpdateDispatcher()
    state = {"next_called": False}

    async def fake_listen(bot, *args, **kwargs):
        update = Update(
            update_id=777,
            poll_answer=PollAnswer(
                poll_id="poll-x", option_ids=[0],
                option_persistent_ids=["0"],
                user=User(id=1, is_bot=False, first_name="U")))
        yield update
        # Reaching this point means the offset was advanced to update_id+1.
        state["next_called"] = True
        if False:
            yield update

    monkeypatch.setattr(Dispatcher, "_listen_updates",
                        classmethod(fake_listen))
    gen = dp._listen_updates(bot=None)
    try:
        update = await gen.__anext__()
        assert update.update_id == 777
        pending = asyncio.create_task(gen.__anext__())
        await asyncio.sleep(0)
        assert not pending.done()
        assert state["next_called"] is False
        update_gate.confirm(777, ok=True)
        with pytest.raises(StopAsyncIteration):
            await pending
        assert state["next_called"] is True
        # A failed durable write refuses to acknowledge/advance the offset.
        update_gate.confirm(888, ok=True)   # no armed entry -> no-op
        fut = update_gate.arm(889)
        update_gate.confirm(889, ok=False)
        assert fut.done() and fut.result() is False
        with pytest.raises(RuntimeError):
            await update_gate.wait_durable(889, fut)
    finally:
        await gen.aclose()


@pytest.mark.asyncio
async def test_poll_answer_handler_marks_gate_failed_on_write_error():
    class _BrokenLifecycle:
        def record_ballot(self, *args, **kwargs):
            raise RuntimeError("sqlite/spool failure")

    shop_handlers.setup_shop_votes(intake=None, lifecycle=_BrokenLifecycle())
    fut = update_gate.arm(901)
    answer = SimpleNamespace(
        poll_id="p1", user=SimpleNamespace(id=11), option_ids=[0],
        voter_chat=None)
    event = SimpleNamespace(update_id=901)
    try:
        with pytest.raises(RuntimeError):
            await shop_handlers.shop_vote_answer(answer, event_update=event)
        assert fut.done() and fut.result() is False
        with pytest.raises(RuntimeError):
            await update_gate.wait_durable(901, fut)
    finally:
        shop_handlers.setup_shop_votes(intake=None, lifecycle=None)


@pytest.mark.asyncio
async def test_closed_poll_handler_forwards_native_option_counts():
    class _Lifecycle:
        def __init__(self):
            self.calls = []

        def record_poll_closed(self, poll_id, *, native_total,
                               native_options=None):
            self.calls.append((poll_id, native_total, native_options))
            return True

    lifecycle = _Lifecycle()
    shop_handlers.setup_shop_votes(intake=None, lifecycle=lifecycle)
    poll = SimpleNamespace(
        id="poll-1", is_closed=True, total_voter_count=24,
        options=[SimpleNamespace(voter_count=14),
                 SimpleNamespace(voter_count=10)])
    try:
        await shop_handlers.shop_vote_closed(poll)
        assert lifecycle.calls == [("poll-1", 24, [14, 10])]
    finally:
        shop_handlers.setup_shop_votes(intake=None, lifecycle=None)


@pytest.mark.asyncio
async def test_poll_not_closed_at_deadline_fails_undecidable(tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=10, members=_members())
    try:
        order, vote = await _open_vote(stack, poll_seconds=43200)
        await stack.cast(vote.vote_id, VOTER_IDS[0], votes.OPTION_YES)

        async def _still_open(**_kwargs):
            return SimpleNamespace(
                is_closed=False, total_voter_count=1,
                options=[SimpleNamespace(voter_count=1),
                         SimpleNamespace(voter_count=0)])

        stack.bot.stop_poll = _still_open
        await _finalize_at_deadline(stack, vote)
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_FAILED
        assert row.failure_reason == "poll_not_closed"
        assert row.result["reason"] == "poll_not_closed"
        assert stack.session.restricted == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_grace_waits_durably_before_deadline_for_closed_total(tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=10, members=_members())
    try:
        order, vote = await _open_vote(stack, poll_seconds=43200)
        await stack.cast(vote.vote_id, VOTER_IDS[0], votes.OPTION_YES)
        assert stack.vote_store.transition(
            vote.vote_id, expected=(votes.VOTE_OPEN,),
            state=votes.VOTE_FINALIZING)

        async def _closed_without_total(**_kwargs):
            return SimpleNamespace(
                is_closed=True, total_voter_count=None, options=None)

        stack.bot.stop_poll = _closed_without_total
        stack.advance(61)       # stale finalizing, still long before deadline
        await stack.lifecycle.recover_stale()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_FINALIZING
        assert row.failure_reason == ""
        assert any(e["action"] == "awaiting_closed_total"
                   for e in stack.vote_store.events(vote.vote_id))
        assert stack.session.restricted == []
        # At the declared deadline, with still no native total, durable
        # period ballots remain the authoritative result and execute once.
        stack.advance(int(vote.closes_at) - int(stack.clock["now"]) + 1)
        await stack.run_vote_worker()
        done = stack.vote_store.get(vote.vote_id)
        assert done.state == votes.VOTE_EXECUTED
        assert done.result["yes"] == 1 and done.result["no"] == 0
        assert done.result["tally_source"] == "durable_period_ballots"
    finally:
        await stack.close()
