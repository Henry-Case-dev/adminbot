# FIX — write-gate offload and fail-fast hardening

## Product commit

`04a1bab1a3189611273501ade366fe0a0cafef1f`
(tree `950ab9f791ce91a0b3d92ba6cebc0c73d014b251`), parent/base
`eb41c177e16c5b638bfdd4fa3f2642e5244d4659` (production 2.58.354 product
`c14067c2da9160f0bd863d94dc60af9224dfd406`). Version bumped to **2.58.355**.

## 1. Sweep and affected shop handler calls are off the event loop

`handlers/shop_panel.py`:

- `sweep_shop_windows` now runs every synchronous session-store/SQLite call
  through `asyncio.to_thread`/the existing `_sessions_call` seam
  (`run_async` when available, otherwise `asyncio.to_thread`):
  - `skip_tokens = await asyncio.to_thread(_active_checkout_processing, moment)`
  - `expire_due_drafts` (offloaded; preserves the old keyword → positional
    `TypeError` compatibility fallback)
  - `intake.session_snapshot` (offloaded)
  - `tier_waits_due`, `tariff_selections_due`, `stale_main_panels_due`,
    `expired_windows`, `draft_windows_due`, `stale_session_windows_due`,
    `done_session_windows_due` readers
  - existing claims/defer/finish/resolve calls already used
    `asyncio.to_thread` and remain so
  - `_detach_session_window` moved to `_detach_session_window_async` using
    `_sessions_call`
- Same class of direct synchronous session-store calls in affected async shop
  paths was also offloaded, without changing order/results/error handling:
  - `_discard_session_window`, `_handle_close`, `_release_checkout_surface`
    (now async), `_edit_session_message` window-detach fallback;
  - `_handle_intake_confirm` / `_handle_recover` `expire_tariff_selection`;
  - `_handle_intake_cancel` / `_handle_cancel_session` `cancel_tier_wait`;
  - `_handle_back` `clear_session_window`;
  - `_edit_session_message`, `_send_session_message_locked` and
    `_render_session_preview_outcome` session reads (`by_token_any`, `get`).
- Existing `_sessions.run_async` semantics (thread-safe store write in worker
  thread) remain the shared offload seam; prior systemic offloads
  (`record_member_join`, deferred delivery) were preserved untouched.

## 2. `WriteGate` fail-fast for contended sync acquisition on event loop

`services/sqlite_write_gate.py`:

- Added `SyncGateEventLoopBlockedError(RuntimeError)` with safe short
  `key`/`owner` diagnostics and actionable hint
  (`offload via asyncio.to_thread or store.run_async`).
- `WriteGate.acquire_sync` checks `asyncio.get_running_loop()` only when the
  gate is contended (`owner is not None and owner != token`). If called from a
  running event-loop thread it logs an actionable ERROR and raises the specific
  exception immediately instead of entering `Condition.wait`.
- Uncontended sync acquisition, reentrant sync/async acquisition, the async
  waiter future path, and worker-thread blocking `Condition.wait` contract are
  unchanged.
- Updated module/class/guard docstrings.

## 3. Tests and version/docs

- Added `tests/test_sqlite_write_gate.py::test_event_loop_sync_acquire_fails_fast_on_contended_gate`
  and new `tests/test_shop_writegate_offload_2_58_355.py` exact sweep
  reproducer (async task holds shared gate across await; sweep offloads,
  event loop ticks, release completes expiry with correct result/draft state).
- Existing `tests/test_sqlite_write_gate.py` worker-thread/reentrancy tests
  retained and passing.
- `config/settings.py` `APP_VERSION = "2.58.355"`; `README.md` current version
  and short hotfix note; `CHANGELOG.md` 2.58.355 entry with incident cause,
  rollback baseline `2.58.354` product `c14067c2d` / ref `eb41c177e`, unchanged
  schema (`user_version 65`, shop 56, votes 55), prompt identity `1ade908a92cc`
  seal empty audit 405/96/94/2/0, no prompt/Law 14 changes;
  `plans/docs/param-registry-round1025.meta.md` APP_VERSION `2.58.355`.
- No migration/DDL; no prompt, moderation, payment or UI changes.
