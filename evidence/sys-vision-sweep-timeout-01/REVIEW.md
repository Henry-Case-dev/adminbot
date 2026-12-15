# Independent review — SYS-VISION-SWEEP-TIMEOUT-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d84f7ae53ffeh9Wor2irLXak3U` (2026-12-15). This is the Reviewer verdict,
> not an Orchestrator approval. Reviewer inspected read-only worktree
> `/workspace/adminbot/.review-sys-vision` at evidence HEAD
> `8340d3a7c1b49c6b30c640ffb96862aae75ad7a3`.

## Verdict: APPROVED / READY_TO_SHIP (engineering acceptance, not deploy)

**Exact product candidate:** `900e1ab55fee87f10b6bc2644cb0638b4403856c`
**Base:** `03cfcb3cd0fccd06d196f52e3150c2ed5e264f48`
**Branch:** `fix/sys-vision-sweep-2026-12-15`
**Reviewed evidence HEAD:** `8340d3a7c1b49c6b30c640ffb96862aae75ad7a3`
**Recommended `review_ref`:** `evidence/sys-vision-sweep-timeout-01/REVIEW.md`

## Change composition

Only 3 files per identity/SHA/history:
- `services/media_readiness.py`
- `services/mca_vision.py`
- `tests/test_sys_vision_sweep_timeout_01.py`

No migrations, version/AGENTS/deploy-config changes. Backend-only; UI unchanged.

## Independent verification of cause and fix

Cause confirmed by code and sanitized prod evidence: old `watchdog_sweep` had
no budget/resume for `interrupted`, `recover_job` used multiple write
transactions (`fence`->`requeue`->`set_next_retry`, `fence`->`finish` +
separate analysis close), checked `deadline_at` before `retrying`, treated old
`queued` as worker loss, and had no single-flight/CAS. External SQLite lock
(`shop_votes`) correctly assigned to adjacent §1 task. Prod-sanitized data
contains no secrets/private payloads: counters, stages, dates, HEAD, path only.

Fix is correct:
- `media_readiness.py:1997`: internal `time_budget_seconds`, `partial`/
  `deferred`, progress saved in `task_jobs`, next pass continues (`2136-2147`);
  this is chunking, not artificial task cap—budget never finishes/deletes rows.
- `media_readiness.py:2088-2111`: resume orphaned
  `interrupted/worker_lost|deadline_exceeded`; `delivery_unknown` excluded by
  SQL guards (`1779-1795`, `1820-1843`).
- `media_readiness.py:1779-1843`: atomic CAS transactions by fencing_token/
  status and `delivery_unknown`; terminal + analysis close one transaction
  (`1836-1842`); attempt reread from stored row (`1881-1888`).
- `media_readiness.py:2026-2035,2234-2235`: in-process single-flight via `id(db)`
  with finally; multi-process relies on row-CAS (SQLite WAL+CAS prevents double
  requeue/terminal).
- `media_readiness.py:2174-2203`: `stage=="retrying"` checked before
  `deadline_at`; `worker_alive=True` waiting `queued` not marked lost / no
  burned attempts; `False` preserves old recovery.
- `mca_vision.py:3296-3306,4551-4564,4806-4834`:
  `VISION_SWEEP_STAGE_TIMEOUT_SECONDS=30.0` not increased; `_recover_stale`
  passes derived budget and `worker_alive=self.is_alive()`; legacy fallback/
  fencing/heartbeat preserved. No new watchdog/queues/tables.

## Tests and evidence

8 new tests in `tests/test_sys_vision_sweep_timeout_01.py` match claims and
exercise real mechanisms: populated queue with background writes, cancel
mid-sweep continuation, partial budget, worker stage return before timeout,
orphan interrupted + atomic terminal/analysis, delivery_unknown, live/dead
worker and retrying, concurrent sweep/recover_job CAS, no duplicates.
Monkeypatch only `recover_job` for delay/cancel injection against real DB and
timeout for speed; no substitution of tested mechanism. Claimed results 8
passed; regressions 53/143/97/48+38 skipped; simulator 9; compileall OK
consistent with tests (Reviewer read-only did not execute shell).
Pre-existing failures (`test_mca01...` BOM in `image_credits.py`,
`test_mca19_block_e/f`) are untouched files, honestly separated in tests/gaps.

## Blocking findings

None.

## Non-blocking observations / honest gaps

- External SQLite lock (`shop_votes`, §1) not fixed here; under it
  `recover_stale` now correctly partial but other stages may hit external 30s
  timeout—disclosed in gaps.
- Single-flight in-process only; multi-process relies on row-CAS, no durable
  sweep-lease; production has single `bot.py` process; disclosed.
- Production recon was Builder sanitized evidence; Reviewer had no shell/access
  to independently reread production. No client deploy/live check claimed.
- Minor: `_finish_terminal` return does not affect `action` in rare concurrent
  terminal race (row protected by CAS, only summary miscount possible); budget
  formula duplicated in `media_readiness._default_watchdog_budget` and
  `mca_vision._sweep_stage_budget`.

## Russian outcome

Исправление подтверждено по коду и доказательствам: таймаут не увеличивался,
sweep сохраняет и продолжает прогресс, осиротевшие `interrupted`
восстанавливаются без `delivery_unknown`, дубли исключены CAS/single-flight,
`queued` при живом воркере и `retrying` больше не сжигают попытки. Кандидат
`900e1ab5` одобрен к доставке; внешний SQLite-лок и production-проверка
остаются за рамками этого кандидата.
