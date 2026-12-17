# SYS-SQLITE-LOCK-CONTENTION-01 — evidence

Owner directive: `plans/owner_inputs/2026-12-15-systemic-checkup-fixes.md` §1.
Scope: backend SQLite lock contention only; no deploy/version/workflow/AGENTS
changes, no SQLite→PostgreSQL migration, no new queue.

## Identity

- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/SYS-SQLITE-LOCK-CONTENTION-01`
- Branch: `fix/sys-sqlite-lock-2026-12-15`
- Base: `03cfcb3cd0fccd06d196f52e3150c2ed5e264f48`
- Production observed (read-only): ref `960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d`,
  version `2.58.350`, branch `release/2.58.350-lp-fixes`.
- Candidate commit and evidence HEAD are recorded in `SHA.txt` after commit.

## Production root cause (read-only recon)

See `production-evidence-sanitized.md`. Summary:

- 63 `shop_votes` `begin immediate failed | attempt=3 | busy_timeout_ms=5000`
  warnings and 6 `meme_initiative` attempt-spool warnings over 7 days, clustered
  with loop-lag/vision sweep timeouts.
- Largest recent community build in production: 47,225 nodes / 105,657 edges,
  taking ~15 s; lock windows correlate with `[memory07] communities built`
  activity.
- Deployed code inserted each community member with one `await conn.execute`
  inside a single `DatabaseService.write_transaction` (holding the main
  single-writer lock for tens of thousands of event-loop round-trips), while
  computing communities/overpoints on the event loop.
- `ShopVoteStore` used a separate SQLite connection and private RLock/BEGIN
  retry, competing with the main writer through SQLite busy_timeout; sync
  store writes could also run on the event loop.
- Meme attempt journal file writes hit the same lock and spooled.

## Fixes

- New canonical `services/sqlite_write_gate.py`: one reentrant single-writer
  gate per SQLite file path (async Task / sync thread tokens), async waiting
  without blocking the event loop, bounded retry helper, canonical
  `database_lock_exhausted_total` / `database_lock_retry_total` counters and
  structural WARNING `event=database_lock_exhausted | subsystem=... | op=...`.
- Reused the gate across `DatabaseService` (`_lock` adapter + `write_transaction`
  / `serialized`), `ShopVoteStore`, `SQLiteShopStore`, `SQLitePanelDraftStore`
  (including previously ungated `save`), `SQLiteAvatarStore`,
  `SqliteQuotaLedger` (schema/reserve/mark/merge/attempt), `SqliteClaimStore`,
  `SqliteSlotClaimStore`, `smart_cache`.
- Eliminated event-loop sync writes that could deadlock on the shared gate:
  shop vote lifecycle writes/claim acquire/refunds/reconcile; shop orders/
  payment/ledger in service/execution/avatar/web/panel/cancel/free tasks;
  panel store/window/sweep/tier operations; meme attempt ledger flush/retry/
  diagnostics/commands; publication/slot claim writers already use worker
  calls; startup store schema creation offloaded.
- Query/transaction optimization: community members published via batch
  `executemany` inside the one atomic publication transaction; community
  building/link grouping and overlap mapping made linear-ish and offloaded to
  a worker thread; shop order list loading batches events/idempotency instead
  of N+1 queries.
- Preserved transactional integrity/atomicity/idempotency/payments/votes/ACL/
  durability; preserved existing WAL dedicated read connections; did not
  increase busy_timeout or retry counts.
- Fixed same-live-draft CAS race in panel pending input
  (`_save_session_with_same_draft_retry`) so a concurrent prompt-send revision
  bump does not drop the buyer's answer.

## Reviewer follow-up (candidate `cdff8e24fd68a106ed9f2101a952ad047bd56c5f`)

Reviewer finding: `services/meme_initiative.py::on_initiative_cycle` called the
sync `_bridge_failure` journaling path on the event-loop thread. That path
reaches `_finish` → `SqliteQuotaLedger.record_attempt` → `sync_write_guard` /
`WriteGate.acquire_sync` (indefinite `Condition.wait`). When another asyncio
task holds the same-file gate (`DatabaseService._single_writer`, `SmartCache`
etc.), the event loop waits in `acquire_sync` while the holder can never run to
release it — a process-level deadlock.

Fixed:

- `on_initiative_cycle` now awaits `asyncio.to_thread(_bridge_failure, ...)`.
  Failure journaling, durable-spool fallback and result/state semantics are
  unchanged; only the blocking SQLite gate wait moved to a worker thread.
- `_consider_once` now offloads the read-only `ledger.table_present()` and
  `PublicationCoordinator.available()` probes from the event loop;
  `PublicationCoordinator`'s async methods use a new
  `available_async()` (`asyncio.to_thread(self.available)`), while the sync
  `available()` API stays intact.
- `bot.py` startup constructs `SQLiteAvatarStore` via `asyncio.to_thread` (its
  constructor opens SQLite and runs PRAGMAs), matching the already-offloaded
  shop/vote/panel store constructors.
- Audit of all direct gate users (`sync_write_guard`/`sync_retry_write`/
  `acquire_sync`) confirmed remaining async-reachable writers are already
  offloaded (`to_thread` / store `run_async` helpers): `SqliteQuotaLedger`
  reserve/mark/attempt/merge and cancellation `record_run_interrupted`,
  publication/slot claims, shop stores/lifecycle, meme command/diagnostics/
  API reads. Remaining sync store reads use dedicated read connections and do
  not take the write gate.
- Regression test
  `test_bridge_failure_offloads_sync_gate_without_deadlock` holds the real
  shared gate in an asyncio task, triggers the `on_initiative_cycle` bridge
  failure, asserts deadline completion, event-loop pulses, gate release, and
  the persisted failed-attempt row without spool/unpersisted fallback. A
  threaded watchdog release makes the old blocking behavior fail promptly
  instead of hanging pytest.

Files in follow-up: `services/meme_initiative.py`,
`services/publication_coordination.py`, `bot.py`,
`tests/test_sqlite_lock_contention_stress.py`. Shared shop/web files from the
prior candidate (`handlers/shop_*`, `services/shop_*`, `web/api/shop.py`,
`web/api/routes.py`, `web/api/initiative_publications.py`) were not modified
by this follow-up; no merge conflict or contract change with them. No deploy,
version, workflow DB or `AGENTS.md` changes.

Verification (follow-up, candidate `cdff8e24fd68a106ed9f2101a952ad047bd56c5f`):

- `followup-tests-focused.txt`: 322 passed (gate + meme pipeline/diagnostics/
  publication hotfix/image-only/marker/command/joke layers + publication
  binding + initiative publications API + smart cache + shop panel/lifecycle).
- `followup-tests-focused2.txt`: 314 passed (db lock resilience + publication
  + shop claims/vote store/write contention/lifecycle/effects/acceptance +
  directives + memory communities retrieval/maintenance + mtproto identity).
- `followup-tests-meme-targeted.txt`: 1 passed
  (`test_meme_phase_bridge_exception_is_cycle_exception`).
- `followup-tests-stress.txt`: 9 passed; gate tests + populated simulator +
  new bridge-failure deadlock regression. Stress metrics: elapsed 0.653 s,
  event-loop max lag 0.0018 s, canonical lock retries 0, lock exhaustions 0.
- `followup-checks.txt`: compileall rc 0; commit whitespace check rc 0.
- Prior candidate verification (`tests-focused.txt` 1004 passed,
  `tests-stress.txt` 8 passed, `compileall.txt`) remains valid for unchanged
  paths; see `gaps.md` for pre-existing unrelated failures.

## Verification (candidate-bound)

- `tests-focused.txt`: 1004 passed in 224.59 s — gate/stress + smart cache +
  vote store/contention/lifecycle/effects/acceptance + shop panel/windows/
  avatar/auction/agency/agentic/personality + memory communities/period +
  meme diagnostics/pipeline/p0im + scheduler/claims/publication/directives/
  database/lock resilience/mtproto identity.
- `tests-stress.txt`: 8 passed; populated virtual Telegram chat + real
  Dispatcher + native poll ballots + shop orders/effects + panel drafts +
  vote sessions + smart cache + meme quota + publication/slot claims +
  memory messages/community build + durable directives + background lifecycle:
  elapsed 1.009 s, event-loop max lag 0.0037 s, canonical lock retries 0,
  lock exhaustions 0.
- `compileall.txt`: compileall rc 0; `git diff --check` rc 0.
- Broad shop suite (`tests/test_shop*.py`) before the last race fix:
  2296 passed, 2 failed; one is confirmed pre-existing on base HEAD
  (`test_visual_window_expiry...`), the other (`test_pending_input...`) was
  fixed and its affected files re-run green (160 passed in the post-fix panel/
  window/lifecycle run).
- Broad meme/initiative suite: 429 passed, 15 failed (pre-existing stale
  migration version/time-based/BOM/stub failures in unmodified files; see
  `gaps.md`).
- Additional targeted runs: memory period vector 31 passed; memory
  communities retrieval/maintenance and related green; avatar/vote/settlement
  groups green; mtproto `_lock` TOCTOU tests 6 passed.

## Gaps

See `gaps.md`: read-only production only, no deploy; pre-existing unrelated
failures documented; cross-process writers keep existing SQLite busy_timeout.
