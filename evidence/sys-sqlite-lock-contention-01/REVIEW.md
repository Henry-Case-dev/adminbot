# Independent review — SYS-SQLITE-LOCK-CONTENTION-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d84861ecdffexaKClzm8fdjvc3` (2026-12-15). This is the Reviewer verdict,
> not an Orchestrator approval. Reviewer inspected read-only worktree
> `/workspace/adminbot/.review-sys-sqlite` at evidence HEAD
> `905129d1371fe8c8306cd66cc9a3ff5f73b1dbac`.

## Verdict: APPROVED / READY_TO_SHIP (controlled deployment)

**Exact product candidate:** `cdff8e24fd68a106ed9f2101a952ad047bd56c5f`
**Evidence HEAD:** `905129d1371fe8c8306cd66cc9a3ff5f73b1dbac`
(branch `fix/sys-sqlite-lock-2026-12-15`)
**Lineage:** `03cfcb3cd` -> prior `e361d585` -> evidence `cd2c4fba` ->
candidate `cdff8e24` -> evidence `905129d`.
**Recommended `review_ref`:** `evidence/sys-sqlite-lock-contention-01/REVIEW.md`

## Blocker closure verified

- `services/meme_initiative.py:4530-4535` — `on_initiative_cycle` awaits
  `asyncio.to_thread(_bridge_failure, ...)`; sync `_finish` ->
  `record_attempt` -> `sync_write_guard`/`acquire_sync` off event loop. Result/
  outcome/ledger/retry/durable spool/state semantics preserved.
- `services/meme_initiative.py:3449,3498,3505,3528,3599,3734,3800,3806,3819,
  4762-4777` — remaining sync ledger/claim probes/writes offloaded or async;
  `_finish` sync callers only `_bridge_failure` (offloaded) and
  `record_run_interrupted` (offloaded at `3303`), plus `record_attempt_async`
  fallback (`1537`).
- `services/publication_coordination.py:810-812` — `available_async()` added;
  all async coordinator methods (`precheck`, `acquire`, `begin_sending`,
  `release`, `claim_manual_priority`, `release_manual_priority`, `snapshot`)
  use it/offload sync work; sync `available()` retained.
- `bot.py:1366-1369` — `SQLiteAvatarStore` construction/ensure_schema moved to
  `asyncio.to_thread`, matching shop/vote/panel startup stores.
- Audit `sync_write_guard`/`sync_retry_write`/`acquire_sync` users: remaining
  async-reachable gate writers offloaded via `to_thread`/`run_async`; database
  uses async gate acquisition; sync read probes use separate read connections/no
  gate (exception noted below).
- Regression `tests/test_sqlite_lock_contention_stress.py:463-561` meaningful:
  real shared gate held in asyncio task, real bridge-failure path, event-loop
  pulses `ticks>=5`, deadline completion `elapsed<1.0`, failed
  `cycle_exception` ledger row, no spool/held row, gate released; watchdog
  turns old deadlock into prompt test failure.
- Prior fixes preserved (no follow-up edits to shared shop/web files); evidence:
  focused `322 passed`, focused2 `314 passed`, meme targeted `1 passed`, stress
  `9 passed` elapsed 0.653s max loop lag 0.0018s retries 0 exhaustions 0;
  compileall/whitespace rc0. Prior unchanged evidence 1004/8 still applicable.

## Blocking findings

None.

## Non-blocking notes / gaps

- `services/publication_coordination.py:1243-1249`
  `publication_claim_store_present()` is async but calls sync
  `store.table_present()` on event loop; no production caller currently; offload
  if wired later.
- README statement "remaining sync reads use dedicated read connections" slightly
  broad: `SQLiteShopStore` has no dedicated read connection;
  `reconcile_star_transactions` (`services/shop_store.py:2316-2320,2343`) and
  exception fallback `handlers/shop_avatar.py:109` do sync reads on loop using
  store connection/RLock. Pre-existing read-only paths, acquire no shared
  gate/deadlock, may briefly wait on store lock.
- Reviewer read-only did not re-execute tests this turn; verdict based on code/
  identity inspection + candidate-bound pytest/compile artifacts. Production
  read-only recon, no deploy/version/AGENTS; pre-existing unrelated failures in
  gaps; cross-process writers retain existing busy_timeout.

## Russian outcome

Предыдущий блокер устранён: путь `_bridge_failure` и остальные
async-достижимые записи SQLite вынесены с event loop, общий gate и
durable-spool сохранены, регрессионный тест подтверждает отсутствие deadlock и
запись отказа без спула. Блокирующих замечаний нет — кандидат `cdff8e24`
одобрен для контролируемого деплоя.
