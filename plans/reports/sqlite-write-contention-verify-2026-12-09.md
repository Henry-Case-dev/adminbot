# SQLITE-WRITE-CONTENTION-01 rev3 — verification / closure

Token: `15435d75-b4b0-4244-a041-040b67e87810`
Date: 2026-12-09
Scope: bounded verification/closure of the SQLite write-contention concern that LP-VOTING-ENGINE-01 blocked and later delivered. No feature work, no production/Telegram/settings/DB writes, isolated local tests only.

## Verdict: VERIFIED / CLOSE

Root cause, fix, tests and mechanism are all confirmed present in the deployed artifact `9a166dad44c5f3bf767cf7fb9e2ac0ecf569d5c2` (`release/2.58.338-corrective`, `APP_VERSION = "2.58.338"`). All targeted suites pass. No concrete remaining defect. No change proposed.

## Verified target

- Deployed commit: `9a166dad44c5f3bf767cf7fb9e2ac0ecf569d5c2`
- `config/settings.py:3643` → `APP_VERSION = "2.58.338"`
- The 2.58.329 release note also lists "SQLite contention" as shipped, so the fix long predates this corrective and is settled.
- Verification executed in a detached temp worktree at exactly `9a166dad`:
  `WorkspaceData/worktrees/c742e4de9e92c489/SQLITE-WRITE-CONTENTION-VERIFY` (clean, `git status` empty).
- Import provenance checked: `services.shop_votes.__file__` resolved to the worktree copy, not the main checkout.

## Root cause (confirmed in code, not just claimed)

Pre-fix `ShopVoteStore` (`services/shop_votes.py`) had three contributing conditions:
1. Default (deferred) sqlite3 connection — an implicit write transaction could stay open.
2. `BEGIN IMMEDIATE` with no retry: a competing writer (main DB / web read path) holding the lock past `busy_timeout` made `BEGIN IMMEDIATE` raise `sqlite3.OperationalError: database is locked` and fail the write.
3. `expire_sessions` / `purge_sessions` ran synchronously inside `recover_stale`, holding the write lock on the event loop and taking an unbounded (whole-table) scope.

## Fix commit(s)

- Primary fix: `becbf7a081032ecce87f2b93c447540ce3e7294b` — "fix(voting): bound SQLite write contention and expiry batches".
- Ancestry confirmed in the deployed ref (`git merge-base --is-ancestor … 9a166dad`, exit 0) for:
  - `becbf7a08` (contention fix)
  - `f0ce1ca7` (LP-VOTING-ENGINE-01 electorate)
  - `aa6b192c` (LP-VOTING rich notify)
  - `727ef48c` (MOD-CANCEL-RACE-01)
- Note: `becbf7a08` is also an ancestor of base `d34ffa56` (`release/2.58.337-combined`), so nothing here is a fresh regression introduced only in 2.58.338.

## Fix mechanisms (present in `services/shop_votes.py` @ 9a166dad)

- Bounded contention policy, lines 40–42:
  - `BUSY_TIMEOUT_MS = 5000`
  - `BEGIN_LOCK_ATTEMPTS = 3`
  - `BEGIN_LOCK_BACKOFF_SECONDS = (0.05, 0.10, 0.20)`
- Autocommit connection + explicit transaction: `sqlite3.connect(..., isolation_level=None)`; explicit `PRAGMA busy_timeout={BUSY_TIMEOUT_MS}`, WAL, `synchronous=NORMAL` (lines ~1236–1247).
- `atomic()` (lines 1312–1350): retries `BEGIN IMMEDIATE` on `OperationalError` whose message contains "locked" up to `BEGIN_LOCK_ATTEMPTS`, with bounded backoff; final failure is logged with attempt/busy_timeout and re-raised (never suppressed); commit on success, rollback on any exception.
- Dedicated WAL read connection preserved (`_read_conn` / `_read_lock`, `_read_ctx`) so readers never share the write lock.
- Expiry/purge bounded and off the event loop (`services/shop_vote_lifecycle.py` @ 2698–2701): `recover_stale` now `await self._store.run_async("expire_sessions", now, limit=int(limit))` and `await self._store.run_async("purge_sessions", …, limit=int(limit))`; `run_async` is `asyncio.to_thread` (line 1309). Each tick drains a bounded batch instead of holding one unbounded write lock.
- `expire_sessions` / `purge_sessions` use `SELECT … LIMIT ?` with the limit param (lines 2347–2370).

## Tests run (exact node IDs, all PASS)

Env: repo `.venv` Python 3.12 / pytest 9.1.1, cwd = worktree, `PYTHONPATH` = worktree.

### `tests/test_shop_vote_write_contention.py` — 5 passed in 5.80s
- `tests/test_shop_vote_write_contention.py::test_two_connection_contention_is_absorbed_by_bounded_retry` PASSED
- `tests/test_shop_vote_write_contention.py::test_expiry_batches_are_bounded` PASSED
- `tests/test_shop_vote_write_contention.py::test_recover_stale_offloads_expiry_with_the_same_batch` PASSED
- `tests/test_shop_vote_write_contention.py::test_no_await_inside_a_write_transaction_block` PASSED
- `tests/test_shop_vote_write_contention.py::test_read_connection_and_busy_timeout_are_preserved` PASSED

### Lifecycle / effects regression — 86 passed in 17.92s
`tests/test_shop_vote_lifecycle.py` (35), `tests/test_shop_vote_lifecycle_adaptive.py` (44), `tests/test_shop_vote_effects.py` (7) — all PASSED.
Highlights relevant to the contract:
- `…/test_shop_vote_lifecycle_adaptive.py::test_v60_concurrent_finalizers_execute_once` PASSED
- `…/test_shop_vote_lifecycle_adaptive.py::test_v60_restart_does_not_execute_twice` PASSED
- `…/test_shop_vote_lifecycle.py::test_worker_tick_finalizes_and_expires_without_background_loop` PASSED
- `…/test_shop_vote_lifecycle.py::test_restart_replays_durable_state_without_second_poll` PASSED
- `…/test_shop_vote_lifecycle_adaptive.py::test_v55_database_is_additively_upgraded_to_v60` PASSED

### Store + DB-lock resilience regression — 20 passed in 6.24s
- `tests/test_shop_vote_store.py` (7) PASSED
- `tests/test_db_lock_resilience_round1025.py` (13) PASSED, incl.
  `…::test_locked_retry_succeeds`, `…::test_exhaustion_warns_and_counts`, `…::test_non_lock_not_retried`, `…::test_write_transactions_serialized`.

## Lock-rate / serialization evidence

No dedicated percentile "lock-rate" harness exists in `services/` (grep for `lock_rate` returns nothing); the property is proven deterministically instead of by a sampled rate:

- `test_two_connection_contention_is_absorbed_by_bounded_retry` is a real two-connection contention (not a mock): a second raw connection holds `BEGIN IMMEDIATE`, the store's write is shortened to `busy_timeout=50 ms`, the competing writer releases at 0.15 s, and the test asserts `create_session(...) is True`, elapsed `< 2.0 s`, the row is readable, and `store._conn.in_transaction is False` afterward. This proves the bounded retry absorbs a transient competing writer and that no write transaction is left open (no lost update / no dangling lock).
- `test_expiry_batches_are_bounded` proves bounded draining: with 5 expired + 1 active session, successive `expire_sessions(limit=2)` return `2, 2, 1, 0` and the active session stays `SESSION_COLLECTING` — a backlog drains over ticks instead of one unbounded lock.
- `test_recover_stale_offloads_expiry_with_the_same_batch` proves expiry/purge are offloaded via `run_async` with `limit` = recovery batch.
- `test_no_await_inside_a_write_transaction_block` is an AST guard: no `await` may appear inside a `store.atomic()` block (lock never held across a suspension).

## Base-identical / stale-failure distinction

Not applicable: every targeted test passes on the deployed ref, so there is no failing test to triage against base `d34ffa56`. For completeness, `becbf7a08` is an ancestor of both `d34ffa56` and `9a166dad`, so the fix is shared base state, not a 2.58.338-only change.

## Cleanup

- Temp worktree `…/SQLITE-WRITE-CONTENTION-VERIFY` removed with plain `git worktree remove` (no `--force`); branches untouched (detached HEAD, no branch created). Worktree list re-verified after removal.
- No background/orphan processes; tests ran synchronously against `tmp_path` fixtures only.
- No production, Telegram, settings, or repo DB writes. No new production fixtures.

## Result

`status: READY` — VERIFIED/CLOSE. Fix commit `becbf7a08` present in deployed `9a166dad`; 111 relevant tests pass (5 contention + 86 lifecycle/effects + 20 store/lock-resilience); root cause and bounded-retry/offload mechanism confirmed in code. No concrete remaining defect.
