# ROOTCAUSE — P0 shop worker write-gate deadlock

## Production incident fact

After the 2.58.354 deploy, at `2026-12-16T13:00:36Z` the bot event loop hung.
The supplied main-thread stack showed:

`bot.py:376 _shop_worker_loop` → `handlers/shop_panel.py:7623 sweep_shop_windows`
→ `services/shop_panel_store.py:2796 expire_due_drafts` → `1723 atomic`
→ `services/sqlite_write_gate.py:238 sync_write_guard`
→ `151 acquire_sync` → `threading.Condition.wait`.

The service was restarted at `13:48:27Z` and `/healthz` returned 200, but the
next 300-second `_shop_worker_loop` sweep re-enters the same path.

## Cause

`_shop_worker_loop` is an async coroutine on the asyncio event loop. Its
`sweep_shop_windows` called synchronous `SQLitePanelDraftStore` methods directly
from that loop. In particular `expire_due_drafts` acquires the process-wide
`services.sqlite_write_gate.WriteGate` via `with self.atomic()` →
`sync_write_guard` → `WriteGate.acquire_sync`, which waits on a
`threading.Condition` in the calling thread.

The same shared gate is owned by async tasks (for example `DatabaseService`
async writers using `aquire_async`) across `await`. When the event-loop thread
blocks in `Condition.wait`, the owner task can never resume on that loop to
release the gate. This is a permanent self-deadlock. `WriteGate.acquire_sync`
had no guard against being misused from a thread that is running an asyncio
event loop.

The same class of synchronous session-store calls also existed in other sweep
branches (tier/tariff/panel/window/draft/stale/done readers and claim/defer/
finish/detach writes) and in several async shop-panel handlers
(`expire_tariff_selection`, `cancel_tier_wait`, `clear_session_window`, window
detach/release helpers), so fixing only `expire_due_drafts` would leave other
deadlock paths. The sweep also called synchronous `intake.session_snapshot` and
the in-memory checkout-processing lease helper directly.
