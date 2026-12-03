# Independent review - full multi-message directive delivery

- Candidate: `a6d286637c34d0e9d379016ce821081eb0504cc2` (branch `feat/delivery-full-sequence-2026-12-04`)
- Base: `f892c0358` (`release(2.58.305)` base of the worktree)
- Worktree reviewed: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\delivery-full-sequence-2026-12-86e81361fa7f-c42bae34`
- Diff: `bot.py`, `services/direct_chat_service.py`, `services/managed_directives.py`, `services/shop_task_effect.py`, `tests/test_prod_agentic_delivery_258302.py`, plus new `tests/test_managed_directives_full_sequence_2026_12_04.py` (6 files, +996/-159).

## Verdict

**APPROVED_FOR_RELEASE_PREPARATION**

No blocking correctness, security, data-loss or duplicate-delivery defect was found on the owner directive section 4 path. One non-blocking per-part result inconsistency (F-1) should be corrected before or with the merge because it is cheap and inside the new feature's own result contract; it does not change the authoritative step/order/refund outcome.

## Covered behavior

- A `deliver` list is accepted and sent in full (21/50/200 parts), in order, with one durable step result containing every part.
- A `loop` with `separate: true` delivers every blank-line paragraph, in order, with no cap.
- The old write-time `[:4000]` truncation of `deliver.text` and directive `source_text` is removed; a part longer than 4096 chars is split into platform-sized messages and the sequence continues.
- The per-part cursor lives in the existing step row (`result_json.delivery.cursor`), and a restart resumes after the last confirmed unit.
- A crash in the pre-send `in_flight` window resolves to an honest UNKNOWN, never a re-send.
- Cancel between parts, emergency stop, grant/scope state and directive state are re-read before every unit.
- A failed part leaves a terminal UNKNOWN step, `_outcome_unknown`, order FAILED + REFUND_ATTENTION; performed parts are never auto-refunded.
- The preview gains `message_count` as additive information; it is not a gate.

## Per-item evidence

### 1. Durable cursor, resume, in-flight and no double send

- `services/managed_directives.py:3246-3403` `_deliver_parts`: for every physical unit it writes `cursor=unit, in_flight=unit` before the send and `cursor=unit+1, in_flight=None` after the confirmed send; both writes go through `_write_step_progress` (`:2379-2439`), which only updates a row owned by this worker (`state=STEP_RUNNING AND lease_owner=worker`).
- `:3188-3206` `_delivery_resume_state` returns `None` when `in_flight` is present, when the signature/shape changed, or when the loop text is not persisted. The runner then takes the existing `consume.already_consumed` branch (`:4229-4247`) and records `STEP_UNKNOWN` with `_directive_step_outcome_unknown`; it never calls the executor again.
- The runner re-reads the claimed step after `claim_step` (`:4146-4156`) so the stale pre-claim snapshot is not used for resume.
- `_mark_step_attempt` now merges into the existing `result_json` (`:2348-2371`) instead of overwriting it, so the `delivery` cursor survives the attempt marker.
- Double-send scenarios constructed and resolved:
  - crash after send, before the post-send write: `in_flight` remains from the pre-send write; resume is refused; no re-send;
  - crash after the post-send write: resume starts at `cursor=unit+1`; the already-confirmed unit is not sent again;
  - two workers: `claim_step` (`:2262-2331`) is lease-guarded. If worker B reclaims after A's lease expiry, B sees `in_flight` and resolves UNKNOWN without sending; if A still owns the step, A's next pre-send progress write fails and A stops before sending. If A's pre-send write wins first, B sees `in_flight` and does not send.
- Tests: `tests/test_managed_directives_full_sequence_2026_12_04.py::test_restart_mid_sequence_resumes_without_duplicate` and `::test_restart_after_unconfirmed_send_is_unknown_not_duplicated` pass on the candidate and fail on the base.

### 2. No count cap remains; MAX_DELIVER_MESSAGES is gone

- `git grep MAX_DELIVER_MESSAGES` at the candidate finds only historical text in `plans/reports/prod-agentic-delivery-2026-12-03.md` and the new test's explanatory docstring. No runtime reference remains.
- `_validate_steps` (`:886-924`) accepts any non-empty `deliver` list; no length check.
- `_split_separate_messages` (`:3124-3137`) has no cap and no truncation warning.
- `shop_task_plan.parse_plan` keeps a 200-element deliver list (`test_compiler_keeps_a_large_deliver_list` passes).
- `TELEGRAM_MESSAGE_LIMIT = 4096` (`:673`) is used only by `_split_platform_message` (`:3138-3168`) to split; it is not a task cap.
- `max_steps` remains a plan-declared structural bound for number of steps, not a message cap; it is not set on this path.

### 3. Every send passes through the splitter

- `deliver` (list or single string) -> `_deliver_parts` (`:3473-3480`).
- `loop` final answer -> `_finish_loop_delivery` -> `_deliver_parts` (`:3639-3693`, `:3799-3801`); a resumed loop reuses the persisted `loop_text` and does not call the model again (`:3703-3708`).
- `_deliver_parts` expands every logical part with `_split_platform_message` (`:3260-3266`), and every physical unit is <= 4096 chars (`:3138-3168`).
- Production sender `bot.py:820-833` reuses `send_chunked_reply`, which is bounded to the same 4096 physical limit and handles `TelegramRetryAfter` with one retry (`services/smartmodule_utils.py:331-381`).
- Directive `source_text` is no longer truncated (`services/managed_directives.py:1508-1509`, `:1643`); it is instruction context, not a delivered message. The delivered step text is split at send time.
- Test: `test_overlong_part_is_split_and_sequence_continues` asserts full content (whitespace-normalised at boundaries only), `len(sent) > 2`, every message <= 4096, and `tail` last.

### 4. Cancel, emergency stop, expiry, lease renewal

- `_deliver_parts` calls `gate.assert_live()` before every unit (`:3310-3329`); the gate is `_step_live_gate` (`:3096-3121`) or the loop's existing `_GatedLoopRouter`.
- `_GatedLoopRouter._check_live` (`:3041-3076`) re-reads the directive (state, generation, revision, `expires_at`), scope emergency stop, the managed-action gate (cancel/stop), and grant generation/expiry for every unit.
- Cancel between parts: `test_cancel_between_parts_stops_cleanly` (2 parts sent, directive CANCELLED, step SKIPPED, later runner idle).
- Emergency stop: `test_emergency_stop_before_run_blocks_delivery` (blocked, no send, STOPPED).
- Expiry/lease: the time checks run against the claimed-run instant (`ctx.now`), deliberately per the DEF-1 boundary comment (`:3757-3762`), so an occurrence admitted at the term boundary is not re-expired mid-sequence. `_write_step_progress` renews only `lease_until`; it never changes `expires_at`, `next_due_at` or the directive's term. This is a stated, bounded behavior (see F-2), not an extension of the directive's own bound.

### 5. Volume disclosure and permission path

- `services/shop_task_effect.py:152-169` `_planned_message_count` counts deliver parts; `:223-227` adds `message_count` only when > 1. It is additive to `targets["preview"]`; nothing branches on it.
- `create_directive` still requires an active `paid_directive` grant with matching owner/chat, the `MANAGED_DIRECTIVE_CAPABILITY`, matching generation and unexpired term, plus a clear scope stop (`:1370-1386`, `:1462-1474`). A missing grant is rejected (`test_mass_plan_requires_the_existing_grant_authority`).
- No replacement cap is hidden in the preview or sender; the preview is information only.

### 6. Order and payment

- `_deliver_parts` returns `outcome_unknown=True` whenever any part was already sent and a later send/stop/checkpoint fails (`:3331-3401`); the runner maps that to `STEP_UNKNOWN` and `_outcome_unknown` (`:4382-4399`).
- `services/shop_execution.py:1340-1363` turns a terminal UNKNOWN/FAILED directive into `REFUND_ATTENTION` (`attention=True`), never an automatic refund; a clean FAILED with no external effect still uses the normal refund path.
- Test: `test_failed_part_is_honest_unknown_with_refund_path` asserts 3 parts sent, `outcome_unknown=True`, order FAILED, `FinancialState.REFUND_ATTENTION`, refund status `attention`.

### 7. Conflict with feat/plan-delivery-shape-2026-12-04

- `git merge-tree --write-tree --messages a6d286637 a6a14e3f8` exits 0 with "Auto-merging services/direct_chat_service.py" and tree `c1c2750`.
- The overlapping region is `_separate_answer_parts` (`services/direct_chat_service.py:2492-2510`): this branch changes the body (`len(lines) >= 2`, no `MAX_DELIVER_MESSAGES`), while `feat/plan-delivery-shape` changes only the docstring and the `_send_direct_answer` callers/parameters. The merged file was inspected: it keeps `len(lines) >= 2` and `_delivery_separate = _l1.plan_delivery_is_multi(l1_plan)`.
- Recommended merge order: merge `feat/plan-delivery-shape-2026-12-04` first (it removes `_extent.explicit_separate_messages` and rewires the callers), then rebase/merge this branch. Resolve the `_separate_answer_parts` docstring (it still says "same hard cap" after the merge) and keep the uncapped splitter. Re-run `tests/test_plan_delivery_shape_2026_12_04.py` and this branch's suites after the merge.
- Either order produces the same code; the plan-shape branch first is preferred because its caller/docstring changes are the broader structural change, and its `_send_direct_answer` multi-part tests then exercise the uncapped splitter.

### 8. Tests: RED, GREEN, focused, broad

- RED on base `f892c0358` (new test file copied into a clean base extraction):
  `pytest tests/test_managed_directives_full_sequence_2026_12_04.py -q` -> **15 failed, 1 passed** (`test_failed_part_is_honest_unknown_with_refund_path` is the one that the old 20-part cap did not affect). This matches the claimed RED 15/1.
- GREEN on candidate:
  `pytest tests/test_managed_directives_full_sequence_2026_12_04.py -q` -> **16 passed**.
- Focused:
  `pytest tests/test_managed_directives.py tests/test_managed_directives_full_sequence_2026_12_04.py tests/test_prod_agentic_delivery_258302.py tests/test_shop_agentic_execution.py -q` -> **106 passed**.
  `pytest tests/test_shop_personality_task_effects.py tests/test_prod_exec_followup_2026_12_04.py tests/test_smartmodule_utils.py -q` -> **146 passed** (the process exit was nonzero only because PowerShell surfaced a stderr warning about closed aiosqlite connections; the pytest result line is 146 passed).
- Broad selection (33 test files importing `managed_directives`, `shop_task_effect`, `shop_task_plan`, `_separate_answer_parts`, `send_chunked_reply` or `DirectiveRunner`): 979 tests collected. The run was cut at 60% by an unrelated pre-existing hang in `tests/test_rlr_acceptance_rows.py::test_r0815_provider_fallback_same_stage_protected_blocks` (>25 s). Before the hang, 12 failures were recorded in `test_evol_factcheck_critical.py`, `test_lore_compiler_round1020.py`, `test_mca01_tx_task_supervisor_round1027.py` and `test_mca20_integration_round1045.py`; all 12 were re-run on base `f892c0358` and failed identically. No failure was in the changed modules.
- The builder's "broad 1163/8" number could not be reproduced exactly because the working selection differs; the comparability check that matters (every broad failure is base-identical, none in the changed area) passes.
- No assertion was weakened: the old cap tests were replaced by stronger full-sequence assertions (50/200 parts in order, full message-id list, per-part `index`/`sent`), and the new RED suite fails on base for the removed cap/truncation.

## Non-blocking findings (stable IDs)

- **F-1 (correctness, non-blocking): `_delivery_result` reports `delivered`/`ok` true for a partial delivery.**
  File `services/managed_directives.py:3406-3427`. `delivered = bool(sent_count) and sent_count == sum(record["sent"] ...)`; `record["sent"]` is incremented exactly once for each successful `sent_count += 1` (`:3393-3396`), so the equality is tautological. On a 2-of-10 partial send the stored `result_json` says `ok=True, delivered=True` while `delivered_count=2`, `count=10`, and `parts` correctly marks 8 unsent. Expected: `delivered/ok` true only when every physical unit was sent (`sent_count == len(units)`), or rename the field to the sent-subset meaning. Impact: misleading diagnostics/per-part result only; the authoritative step state is UNKNOWN, settlement uses `outcome_unknown`, and the order/refund path is correct. Fix is small (pass the unit total or re-split the parts) and should be included before/with the merge.
- **F-2 (boundary behavior, documented): expiry checks use the claimed-run instant.** `_step_live_gate` (`:3096-3121`) and the loop proxy use `ctx.now` (DEF-1, `:3757-3762`), and `_write_step_progress` renews only `lease_until`, never `expires_at`. A sequence admitted at the term boundary can therefore continue past `expires_at` in wall time by design. State-changing guards (cancel/stop/revocation) are still re-read from durable state before every unit. This is a stated basis/scope/boundary, not a silent extension of the directive's own bound.
- **F-3 (FloodWait boundary, non-blocking):** `bot.py:820-833` delegates to `send_chunked_reply`, which sleeps the Telegram `retry_after` and retries once (`services/smartmodule_utils.py:364-370`) without re-checking the live gate and without a duration cap. The step lease is 30 s (`:275`), so a long wait can outlive the lease; a second worker then sees `in_flight`, resolves UNKNOWN and does not re-send, while the original worker may send the retried unit after a cancel/stop committed during the sleep. No duplicate confirmed unit and the outcome is attention/UNKNOWN, but one part can be sent after a stop during a long FloodWait. Recommend re-checking `gate.assert_live()` after the sleep or deferring the unit to the next attempt.
- **F-4 (preview evidence, non-blocking):** `message_count` is additive information in `targets["preview"]` and no code branches on it, so it is not a gate. No existing renderer of `targets["preview"]` was found in `services/`, `handlers/` or `web/` (only the existing `what` assertion in `tests/test_shop_personality_task_effects.py:1616`); the purchase-confirmation display of the new field is therefore not proven end-to-end.
- **F-5 (merge hygiene):** after merging `feat/plan-delivery-shape`, the `_separate_answer_parts` docstring still says "same hard cap"; update it to describe the uncapped splitter.

## Residual gaps

- The broad run was not completed because of the unrelated `test_r0815_provider_fallback_same_stage_protected_blocks` hang; the directly impacted suites and the full new suite are green, and all observed broad failures are base-identical.
- No live Telegram E2E was run: this is a backend/durable-state change, and the tests exercise the real runner/executor/settlement stack; the production sender is the existing chunked sender. A live send was not necessary to prove the cursor/refund logic and was not attempted.
