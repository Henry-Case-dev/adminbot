# Reuse / equivalence — exact 354 LP services → exact 355 delta

## Previous exact evidence (valid, reused where unchanged)

- Prior package: `/scratch/worktrees/b09e23f3a1543f6e/LP-SERVICES-FINAL-ACCEPT-354/evidence/lp-services-final-accept-354`
  (branch `evidence/lp-services-final-accept-354`, commit
  `61c2b4719d5b7550db818d9cca2ec320c517793c`), exact product
  `c14067c2da9160f0bd863d94dc60af9224dfd406` / tree
  `ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d` (2.58.354), deployed ref
  `eb41c177e16c5b638bfdd4fa3f2642e5244d4659`.
- It recorded 14/14 LP service categories PASS/REUSE, probes 26/26 + 10/10,
  clean focused tests 1763 passed, combined harness 93/93 + 150/150, and a
  **critical production blocker**: deployed 2.58.354 event loop deadlocked at
  13:00:36Z in sync `WriteGate.acquire_sync` called from `_shop_worker_loop`
  `sweep_shop_windows` -> `expire_due_drafts` -> `atomic`.
- This 2.58.355 delta task fresh-verifies exact deployed hotfix
  `04a1bab1a3189611273501ade366fe0a0cafef1f` / ref
  `d41a2922981147a808890fb1bec5e9128fe4cc87` / tree
  `7972f2d4295a0cf2f50b2ca35feaa1155051e1d0` (version 2.58.355).

## Exact product delta `c14067c2d → 04a1bab1`

Only behavioral product files changed:
- `handlers/shop_panel.py`: `sweep_shop_windows` and affected async shop
  handlers/deferred detach paths offload session store/SQLite work via
  `asyncio.to_thread`/`_sessions_call`; existing ordering/error/compat fallback
  preserved; no UI copy/stage semantics change.
- `services/sqlite_write_gate.py`: add `SyncGateEventLoopBlockedError` fail-fast
  when contended `acquire_sync` is called from running event-loop thread;
  uncontended sync/worker/async waiter semantics unchanged.
- Version/docs/tests: `config/settings.py` 2.58.355, README, CHANGELOG,
  param-registry meta, `tests/test_sqlite_write_gate.py`,
  `tests/test_shop_writegate_offload_2_58_355.py`; evidence
  `evidence/p0-shop-writegate-hotfix-2.58.355` at deployed ref only.
No changes to schema (65/56/55), prompt files/audit 405/96/94/2/0, factory
1ade908a92cc/seal {}, Law14, personality/avatar/auction/image/commercial/vote/
moderation contract files, `web/`, or `services/shop_panel_store.py`,
`services/shop_store.py`, `services/shop_votes.py`, `services/shop_vote_lifecycle.py`.

## Exact-2.58.355 fresh checks (not mere reuse)

- Re-ran both probes adapted to candidate/tree 355: image delivery **26/26**,
  vote→BotPersonaPort→Writer **10/10**.
- Re-ran hotfix focused groups on exact tree: writegate+reproducer **9**,
  shop panel/window lifecycle **181**, moderation/systemic/hotfix **158**,
  affected smoke **130**, version/schema/prompt **141**; all **0 failed**.
- F8 registry `20 passed / 9 failed` known base-identical catalog/screen-map
  drift (prior hotfix evidence), not introduced/weakened.
- Production read-only snapshot at 14:48:42Z: **44/44 checks true**; exact
  ref/tree/PID 615488/NRestarts 0/one worker; health 200 `2.58.355` after
  >5 sweeps (26m11s from 14:22:31 start); zero SyncGate/loop_lag|lag_ms/
  locked/window-cleanup-failed/APINet since 14:22:31; state preserved;
  raw Telegram kicked until 0; fresh backup full SHA matches `6a1d77de…`,
  size 13,093,765,120, manifest integrity ok; one full copy, ~51.5 GiB avail.

## Reused prior real-model / visual evidence

Unchanged contract paths reuse prior valid real-model evidence
(`shop-exec-personality-final-60235` 84/84+11/11,
`shop-natural-purchase-01` 27/27, combined 8/8+71/71, F-01 6/6+4/4) and
visuals (Web/MiniApp 2092/2092, T01 1974/1974, P0D/Law14 241/241). Exact 355
did not change prompts/personality/UI markup; no new paid calls. Official
Telegram/real image provider/real Stars remain platform/provider gaps.
