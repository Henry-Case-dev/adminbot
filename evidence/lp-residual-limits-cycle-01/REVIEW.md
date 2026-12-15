# Independent review — LP-RESIDUAL-LIMITS-CYCLE-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d8534ac6cffeZRFf54izOb2AZg` (2026-12-15). This is the Reviewer verdict,
> not an Orchestrator approval. Reviewer inspected read-only worktree
> `/workspace/adminbot/.review-residual-limits` at evidence HEAD
> `9d5edc468eec...` / exact `9d5edc44a2cc449f4a09bdcb7d3aacea75d2ccd8`.

## Verdict: APPROVED / READY_TO_SHIP

**Exact product candidate:** `e114ffe97a255c9a0f4f0c630134fa7845bf58d3`
**Evidence HEAD:** `9d5edc44a2cc449f4a09bdcb7d3aacea75d2ccd8`
(branch `fix/lp-residual-limits-cycle-2026-12-15`)
**Base:** `7be4b9a7291839611d56a4e301d73661c6d89872` (includes approved
self-code fix)
**Recommended `review_ref`:** `evidence/lp-residual-limits-cycle-01/REVIEW.md`

## Verified by code/tests/evidence

1. **Limits removed:** active code has no `FREE_TASK_GOAL_MAX`,
   `FINAL_GOAL_MAX`, `EXTERNAL_CLAIMS_MAX`, `EXTERNAL_CLAIM_FIELD_MAX`,
   `CAPABILITIES_MAX`, `FREE_TASK_DAY_RANGE`, `FUTURE_INTENT_GOAL_MAX`,
   `TONE_MAX`, `RESPONSE_ACT_MAX`, `CLARIFY_TARGET_MAX`, `GOAL_MAX_CHARS`,
   `REASON_MAX_CHARS` (matches only in docs/evidence and negative assertions).
   `services/direct_l1.py` preserves full `free_task.goal`, `final_goal`,
   `external_claims`/claim fields, `future_intent.goal`,
   `clarification_target`, `tone`, unknown `response_act` and capability names;
   `normalize_free_task` no longer limits `day_offset` ±3660 while preserving
   strict integer check and `free_tasks.resolve_due`/`chat_clock` real date
   validation. `mca_intents.py`, `initiative_observer.py`,
   `direct_chat_service.py` drop `[:200]` clips on goal/reason/rationale while
   preserving R17 masking/whitespace normalization. Real Telegram/model/context/
   diagnostic/interval limits preserved; formal `normalize_service_params` and
   `CANCEL_TARGET_REF_MAX` left justified.
2. **Active prompt wording:** `chat_prompts.py:2564-2602` defines new
   `PREV_DIRECT_L1_PLANNER_RESIDUAL_LIMITS_01` + deterministic transformation;
   length-goal/“короткая фраза”/“короткие понятия” caps removed from active L1
   prompt; `DIRECT_L1_FREE_TASK_ADDENDUM` uses semantic purpose; observer prompt
   no longer has “до 200 символов”. Frozen `PREV_*` snapshots (incl lines
   789/855) and fixture `tests/fixtures/soul1/direct-runtime-assembly-asap2.txt`
   preserved byte-for-byte; owner-authored Core/Expression/Style untouched.
3. **Prompt versioning:** new revision properly recorded: PREV snapshot,
   forward migration/rollback head in `prompt_migrations.py`, labels/seals
   `l1-planner-residual-limits-01`/`5c9dee8a084a`, observer
   `initiative-observer-goal-no-cap`/`3e4cb0c53d09`,
   `FACTORY_SET_SHA256_12 = 1ade908a92cc`; prompt audit counts
   `398 files / 96 candidates / 94 code_source / 2 allowlist / 0 outside`
   consistent across `prompt_registry.py`, `test_evol018_prompt_audit.py`,
   `docs/prompt-versioning-contract.md` and `prompt-audit.json`. P4 golden
   parity and historical hash pins preserved; test updates are pin/label/
   migration/long-goal, not weakened assertions.
4. **Cycle detection:** `seen_fps` absent in `direct_execution.py`; replaced by
   `outcome_fps`/`outcome_progress_seq` and `progress_seq`. Same-args retry
   after external state/new data/other progress continues; identical no-progress
   result and A/B alternation stop `cycle_detected`; no fixed call-count cap.
   `_dispatch_step`/`tool_loop._reuse_reason` keep non-idempotent side-effect
   guard, terminal repeat, transient retry (initial+2), explicit operator
   `MCA_TOOL_MAX_SAME_CALL`/`same_call`, idempotent repeat only OK/EMPTY.
   `test_lp_residual_limits_cycle_01.py` covers budgets OFF/ON/fallback, long
   goal, state-change repeats, no-progress, alternating, idempotency,
   terminal/transient retry, operator policy.
5. **Evidence/tests:** `pytest-targeted.log` 1297 passed, 2 failed, both
   pre-existing/base (`TestChatLock::test_lock_wait_timeout_sends_busy_phrase`
   already base/candidate failure in self-code evidence;
   `test_asap2_clar_contract.py::test_24_truncated_window_and_branch_are_honest`
   fails on unchanged `services/capability_catalog.py:826-828`). compileall rc0,
   SHA256SUMS consistent, no secrets. Self-code diagnostic fields/forwarding
   preserved.

## Blocking findings

None.

## Non-blocking observations / honest gaps

- Evidence limited to deterministic unit/integration; no real model/Telegram
  live E2E claimed per §7 scope.
- `services/evidence_policy.py:1088-1105` retains derived `claims_query(limit=160)`
  search-query clipping, not in §7 list and does not alter stored claim/plan;
  separate audit if owner includes it in residual class.
- `services/turn_trace.py:722` diagnostic `response_act` `_code(...,32)` R17
  trace; product plan stores full value.
- Historical comments in `tests/test_mca09_intents_block_a_round1040.py:6` and
  some prompt-pin comments still mention ≤200/old labels while actual
  assertions are correct.

## Russian outcome

Кандидат `e114ffe97a255c9a0f4f0c630134fa7845bf58d3` одобрен и готов к
штатной доставке; критических замечаний нет, два падения тестов относятся к
уже существующим/базовым дефектам.
