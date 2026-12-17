# Independent review — P0-INCIDENT-SHOP-WORKER-WRITE-GATE-DEADLOCK-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d81e0d2e7ffelrxmQ4UieWA5am` (2026-12-16). Read-only verdict; no Reviewer edits.

## Verdict: APPROVED / READY_TO_SHIP

**Exact product candidate:** `04a1bab1a3189611273501ade366fe0a0cafef1f`
(tree `950ab9f791ce91a0b3d92ba6cebc0c73d014b251`)
**Branch:** `hotfix/2.58.355-shop-writegate-offload`
**Base production:** `2.58.354` ref `eb41c177e16c5b638bfdd4fa3f2642e5244d4659`,
product `c14067c2d`
**Reviewed evidence HEAD:** `a0532df0f259453f73a9cbc6c27d68fc3f0f54d4`
**Review_ref:** `evidence/p0-shop-writegate-hotfix-2.58.355/REVIEW.md`

## Verified

- **Sweep/offload root cause fixed:** `handlers/shop_panel.py:7630-7995` offloads
  `_active_checkout_processing`, `expire_due_drafts`, `session_snapshot`, all
  readers (`tier_waits_due`, `tariff_selections_due`, `stale_main_panels_due`,
  `expired_windows`, `draft_windows_due`, `stale_session_windows_due`,
  `done_session_windows_due`), claims/defer/finish, `mark_done`, detach/clear
  via `asyncio.to_thread`, `_sessions_call`, or `store.run_async`. Sequential
  ordering and existing `TypeError`/error handling preserved. Affected async
  shop handlers' session-store writes/detach paths offloaded
  (`:2192-2193, :4349-4350, :5030-5032, :5098-5101, :5892-5894, :6011-6012,
  :6429-6443, :6483-6492, :7061-7067, :7189-7198, :7237-7238, :7277-7317,
  :7440-7441`). No remaining direct synchronous write-gate write path in
  sweep/affected handlers; remaining direct reads are read-only helpers and
  not the write-gate deadlock path.
- **WriteGate fail-fast contract correct:** `services/sqlite_write_gate.py:43-74,188-212`
  raises `SyncGateEventLoopBlockedError` only for contended sync acquisition on
  a running event-loop thread; messages contain safe short `key`/`owner` and
  actionable offload hint. Uncontended/reentrant sync acquisition,
  worker-thread blocking, async waiter/release semantics unchanged.
  `sync_retry_write` does not retry this non-lock error.
- **Error containment:** sweep readers/expiry/detach/defer catch and log
  failures while maintenance continues; `_shop_worker_loop` retains outer
  catch-all around `sweep_shop_windows` (`bot.py:375-381`), so failure cannot
  kill maintenance silently or corrupt state.
- **Tests valid and logs match:** new
  `tests/test_shop_writegate_offload_2_58_355.py` uses real
  `SQLitePanelDraftStore`, real `WriteGate`, real `sweep_shop_windows` with
  async holder across `await`; verifies loop ticks, completed timeout expiry
  (`stage=expired`, `timed_out=1`), unlocked gate. New fail-fast test validates
  exception, elapsed budget, diagnostics, loop responsiveness, uncontended
  reentrancy. Logs confirm writegate+reproducer 9 passed, shop panel/window
  181, hotfix/systemic 158, affected smoke 130, version/schema/prompt 141,
  compile/node OK. `test_round1025_f8_registry.py` 20/9 documented
  pre-existing catalog/screen-map/routes drift, unchanged.
- **Version/docs/contracts:** `APP_VERSION 2.58.355`; schema unchanged
  `user_version 65` / shop 56 / votes 55; factory `1ade908a92cc`, seal `{}`,
  audit `405/96/94/2/0`; no prompt/Law14/payment/moderation logic changes, no
  new limits/features. `CHANGELOG.md`/`README.md` document rollback baseline
  correctly as `2.58.354` product `c14067c2d` / ref `eb41c177e`; no DB restore
  over accepted votes/orders. Evidence/SHA present; no secrets observed.
- **Production facts:** supplied 14:07Z restart / health 200 / PID 605432 /
  verified ban `until_date=0` and data preservation were not independently
  re-executed here; hotfix not deployed.

## Deployment conditions

- Deploy exact product `04a1bab1` with fresh verified pre-deploy backup;
  preserve vote/order/restoration data; code-only rollback to `2.58.354`
  (`c14067c2d` / `eb41c177e`) after writer quiesce, no destructive DB restore.
- Post-deploy verify exact ref, `APP_VERSION 2.58.355`, health, schema
  65/56/55, moderation ban state preserved, next 300s shop sweep completes
  under concurrent writes without freeze or `SyncGateEventLoopBlockedError`/
  `window cleanup failed`, and run disk audit/cleanup per runbook.

## Russian outcome

Хотфикс устраняет подтверждённую причину production-зависания
(`sweep_shop_windows` → sync `WriteGate.acquire_sync` на event loop),
сохраняет семантику и покрывает смежные пути; тесты и документация
соответствуют кандидату. **APPROVED / READY_TO_SHIP** — можно деплоить
`04a1bab1` штатным процессом после backup и с последующей проверкой sweep.
