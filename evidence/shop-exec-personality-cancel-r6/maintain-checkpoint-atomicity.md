# R6 follow-up — live-stop/checkpoint compensation atomicity

- Task: `SHOP-EXEC-PERSONALITY-TASK-01`
- Predecessor candidate: `ac5c82a0996c9b5057547a5a1b5a0deeb83303a1`
  (tree `e424faf3ab5813626edc45bcaf0eaba9946f4501`), parent
  `0f9aba4bec584224274087e8d63a58e2cd6bea27`
  (tree `a951c3469d57f9e95cd0c45e2e666c25ae18db4a`).
  See `README.md` for the original F1/F2 validation of that candidate.
- Fix candidate: the commit containing this file.
- Scope: `services/shop_personality_effect.py`,
  `tests/test_shop_personality_task_effects.py`. No prompts, Writer,
  price/ACL, scheduler, directive engine, web, queue, Telegram/Stars,
  deploy or production changes.

## Validation of the predecessor (ac5c82a0)

Both predecessor findings are genuinely fixed; their tests fail on parent
`0f9aba4b` and pass on `ac5c82a0`:

- **F1 — cancel:** `cancel()` clears the overlay first, returns `False` when
  the single-writer removal is refused, and only then transitions the
  directive (`test_personality_cancel_failed_clear_is_truthful_and_keeps_session`).
- **F2 — ownership on retry:** `_write(owned=...)` re-evaluates ownership
  against the same read that supplies the CAS token on every attempt,
  including after `ChatParamsConflict`, so a stale cleanup cannot delete a
  newer order's document (`test_personality_stale_clear_preserves_newer_order_after_conflict`).

## Remaining defect fixed here (same F1 contract)

Two other `clear()` call sites could still create the exact harmful state
F1 forbids: a terminal directive above an overlay that readers keep applying
until expiry. `prompt_composer.resolve_core_ref` consults only
`active_personality` (expiry/status), never directive state.

- **Maintenance (`maintain`, emergency stop of an unexpired session):**
  `cancel_directive` ran first and the following `clear()` result was
  ignored. A refused removal left a CANCELLED row plus a live paid Core with
  no sweep left to retry (`CANCELLED` is not re-read by the ACTIVE or COMPLETED
  sweeps). Now the live-stop branch removes the overlay first and keeps the
  directive ACTIVE (retryable) when the writer refuses.
  Expired sessions are unchanged on purpose: readers already ignore an
  expired overlay, so the durable transition stays safe and the bounded sweep
  keeps retiring old rows.
- **Handler compensation (unwritable checkpoint):** it cancelled the
  directive first and ignored a refused `clear()`. It now clears first and
  only cancels after a successful removal; on refusal the session stays
  ACTIVE for the retry. The order still fails honestly with
  `checkpoint_unwritable`.

## Tests

Two new tests, each fails on `0f9aba4b` (and on `ac5c82a0`) and passes on the
fix candidate:

- `test_maintenance_failed_clear_keeps_live_session_active` — refused clear
  during an unexpired emergency stop: `maintain()` reports nothing cleaned,
  directive stays ACTIVE, purchased Core still resolves as `temporary`; after
  the writer recovers the same pass cancels, clears and restores.
- `test_personality_checkpoint_rollback_keeps_session_until_clear` — refused
  clear on `checkpoint_unwritable`: the order still fails, the directive
  stays ACTIVE and the paid Core stays applied; on retry after recovery the
  overlay is removed before the directive becomes CANCELLED.

Results on the fix candidate:

```text
tests/test_shop_personality_task_effects.py          61 passed
negative control on 0f9aba4b (all four R6 tests)     4 failed
py_compile services/... + tests/...                  OK
git diff --check                                     clean
```

Negative-control failure of the maintenance test on the base source:
`assert await effect.maintain() == []` received `['md1_...']` — the base
terminalized the stopped session while the overlay clear was refused.

## Not claimed

- No rendered/user acceptance; the registered `visual_scope` (Writer reply
  with the temporary Core and restore after cancel) is not established by
  this code-only correction.
- No live Telegram/Stars/LLM/deploy/production action and no concurrency
  simulation beyond the deterministic interleavings above.
