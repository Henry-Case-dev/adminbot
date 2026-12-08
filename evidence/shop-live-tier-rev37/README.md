# SHOP-INTERFACE-LIFECYCLE-01 rev37 evidence

Base candidate: `0f359b688eb54b914a926c8ce9468d9efbcdf48d` (rev31, tree
`859271b0030b78439fe833c37ad3173564725202`).

Two reviewer gaps in rev31:

1. A stale `sp:ifd` button from the 30-second tier warning could still reach
   `intake.edit_field` after the wait had left `awaiting_tier` (timeout CAS
   window `tier_resolving`, or a terminal/cancelled draft), mutating the
   winner's frozen duration/tier.
2. `_schedule_tier_wait_wake` used an anonymous `loop.call_later` handle with
   no owner: repeated setup/recover/rearm could multiply wake-ups, manual
   choice/cancel/timeout could not retire a pending wake, and there was no
   stale-handle defence.

## RED on `0f359b688`

Detached worktree at the base commit; only the final regression module
`tests/test_shop_live_tier_rev31.py` was copied in:

- `red-base-0f359b688.txt` — `7 failed, 4 passed`:
  * `test_timeout_winner_rejects_stale_warning_callback` — the stale warning
    click fell through to intake and answered silently (no alert) instead of
    rejecting the frozen selection;
  * `test_timeout_then_stale_callback_cannot_create_second_poll` — same
    fall-through after the sweep had already claimed the wait;
  * `test_manual_tier_choice_retires_pending_wake`,
    `test_actual_wake_handle_runs_once`,
    `test_failed_delivery_does_not_arm_wake`,
    `test_repeated_setup_dedupes_and_cancel_retires_wake`,
    `test_sqlite_reopen_rearms_same_deadline` — no retained/owned wake handle
    exists at base.
  * The 4 passing tests are the existing rev31 contracts plus the cancel path
    that already deleted the draft (so the stale click already alerted).

The temporary worktree was removed after preserving the log.

## GREEN

- `green-focused-rev37.txt` — `352 passed` across rev31, rev8/rev14/rev20
  lifecycle, window lifecycle/cleanup/done-retry, cancel history/race, natural
  purchase, moderation intake, web and owner-free suites.
- `green-all-shop-rev37.txt` — `1475 passed` for `tests/test_shop*.py`
  (baseline 1467 + 8 new regressions).
- `static-checks-rev37.txt` — `node --check web/app.js`, `py_compile` of the
  touched modules and `git diff --check` pass.
- The 5 pinned audit failures in `test_cfg03_param_audit.py` /
  `test_param_catalog.py` remain base-identical (`5 failed, 55 passed`).

## Mechanism

- `_handle_intake_edit_duration` now treats `tier_resolving` as owned by the
  CAS winner and rejects old warning buttons with an alert before any intake
  edit; `cancelled`/`done` are rejected the same way. Ordinary preview and
  duplicate-duration chooser stages (`intake_preview`, `awaiting_edit_duration`)
  still edit `intake.edit_field` normally.
- One retained `asyncio.TimerHandle` per warning token. Re-arming the same
  token cancels the previous handle and stores the replacement, so repeated
  setup/recover cannot multiply wakes. Manual choice, cancel, timeout sweep,
  setup/rearm and state reset retire the handle. `_fire` only consumes and
  sweeps if it still owns the token, so a superseded handle cannot retire the
  replacement even when Python 3.12 `TimerHandle._run` is invoked directly.
- The durable `deadline_epoch` remains authoritative: the wake delay is derived
  from it, startup re-arm uses the stored epoch unchanged, and the timeout path
  still goes through the existing `resolve_tier_wait` CAS.

## Residual

- No production/SSH/Telegram/Stars/deploy/push/version change in this rev.
- The 5 pinned audit failures are pre-existing on the base commit.
