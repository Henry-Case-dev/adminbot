# Review r2 — shop personality/task executors (2.58.297 corrective)

- Reviewer: independent (Reviewer role), no self-approval
- Candidate branch: `shop-exec-personality-task`
- Base: `3d0c0fce0` (2.58.296, v54 live, APPROVED_FOR_DEPLOY `64ff7fc5a`)
- Candidate tip under review: `31167b9ba`
- Candidate tree: `2c26a3f570c25a3388d4ae1165de1d458b91ebc6`
- Product fix: `4820313a5` (review-r1 corrective); evidence: `31167b9ba`
- Prior review: `plans/reports/shop-exec-personality-task-review-r1.md` (NEEDS_FIXES)
- Version: `APP_VERSION = "2.58.297"`; no new migration; `web/`/`handlers/` untouched; no second scheduler/executor.

## Verdict

**NEEDS_FIXES**

R1-F1 and R1-F2 are **closed** and the claimed fix matrix reproduces. However, the N5 fix introduces a new blocking regression in the personality maintenance/emergency-stop path (R2-F1). Everything else is non-blocking.

## R1-F1 — CLOSED (activation-anchored term)

Independent probe on the exact worktree (personality, quote frozen 12:00, activation/effect 12:10, duration 3600, paid order):

```
quote.frozen_at        = 2026-12-04T12:00:00+00:00
activation             = 2026-12-04T12:10:00+00:00
expected activation+1h = 1796389800
old quote anchor +1h   = 1796389200
grant.expires_at       = 1796389800  delta_vs_expected 0
directive.expires_at   = 1796389800  delta_vs_expected 0
overlay.expires_at     = 1796389800  delta_vs_expected 0
delta_vs_quote         = 600
slot.available/reason  = False slot_occupied
slot.free_at           = 2026-12-04T13:10:00+00:00 (expected 13:10)
```

- `shop_personality_effect._expiry` = effect-start `now + duration` (no `frozen_at`).
- `shop_task_plan._plan_expiry(..., now)` = compiler/effect `now + duration` (probe test `test_task_plan_default_expiry_starts_at_activation` passes; `expires_at == activation+3600`).
- `shop_grants.issue_for_order` = confirmed payment/authorization (`order.updated_at`, UTC-normalized, fallback now), not the frozen quote; `test_grant_term_anchored_at_confirmed_payment_not_quote` asserts payment+3600 and explicitly not quote+3600.
- `shop_context.StoreSlotPort` for `PERSONALITY` anchors the chat slot at `max(frozen_at, order.updated_at)`; the delivered-order probe gives `free_at = delivered_at+3600`; `test_personality_slot_covers_activation_term` passes.
- The `+600` difference vs the old quote anchor is exactly the activation delay; a late invoice no longer shortens/voids the term.

Residual (non-blocking): the grant is anchored at payment/authorization while the directive/overlay start at effect time, so a long pre-execution queue delay can make the grant a few seconds shorter than the effect term; for a task periodic run this can stop the last seconds early. This matches the requested "grant = confirmed payment/authorization" contract; note it for the assembly, not a blocker.

## R1-F2 — CLOSED (declared/versioned prompt)

Independent probe:

```
block: shop.task_plan | code_source: services.shop_task_plan.SHOP_TASK_PLAN_SYSTEM_PROMPT | scope: code
text_len: 1922  factory_chars: 1922
label: shop-task-plan-01
seal: ('shop-task-plan-01', 'ca56a17c496f') | sha12(text): ca56a17c496f
FACTORY_SET: 96668e984f63 | recomputed: 96668e984f63
audit_empty_seen: 1  (SHOP_TASK_PLAN_SYSTEM_PROMPT, line 47)
audit_real_outside_shop: []
audit_real_total_outside: 0
```

- `SHOP_TASK_PLAN_SYSTEM_PROMPT` is declared via `prompt_registry.declare_prompt` as `shop.task_plan`, composition point `shop/task_plan`, label `shop-task-plan-01`, seal `ca56a17c496f`, `FACTORY_REVISION_SEALS` and `FACTORY_SET_SHA256_12` (`96668e984f63`) updated.
- The renamed constant is now visible to the EVOL-018 heuristic (`endswith PROMPT`), is seen with an empty registry and closed by the real registry; `outside == []`.
- The test pin updates are deliberate and keep the oracle: `test_evol018_prompt_audit.py` 352/82/80 with `outside == []`; `test_p0_prompts_core.py` and `test_expression_isolation_followup.py` assert the literal and `factory_set_fingerprint()`.
- `seal == sha12(factory_text)`, `FACTORY_SET == factory_set_fingerprint()`; the new `shop.task_plan` test re-checks block/code_source/scope/text/chars/seal and the audit visibility.

## New blocking finding — R2-F1 (maintenance starvation; emergency stop not honored)

The N5 fix adds `STATE_COMPLETED` to the same `list_directives(..., limit=50)` query that handles active expiry/stop. Completed personality directives are never purged and are ordered by `created_at ASC`, so after 50 older completed directives they permanently occupy the 50-row window. An active (or stopped/expired) personality beyond that window is never seen by `maintain`, its overlay is never cleared, and `resolve_core_ref` keeps applying the purchased Core despite a chat emergency stop.

Independent counterexample (exact worktree): create 50 older `shop_personality` directives, mark them `COMPLETED`, create a 51st active personality within its paid term with an overlay, engage a chat `scope_key_for(CHAT)` emergency stop, then call `maintain(limit=50)`:

```
maintenance_cleaned_count: 50
overlay_after_stop_maintenance: present
resolve_core_source_after_stop: temporary
active_51st_in_cleaned: False
```

Expected: the active 51st is cancelled/cleared on the stop regardless of the completed backlog; the effective Core restores. Actual: the stop is not honored for that session; the purchased Core remains until `expires_at` (the reader ignores the stop). This violates the owner's §9.1 "stop removes the mode's override" and is a regression introduced by including COMPLETED in the same bounded query (the base active-only query would have returned the only active 51st and cleared it).

Minimal expected fix:
- Query active directives and completed directives separately (separate limits), or sweep completed `shop.personality` overlay rows independently of the active query; do not let completed rows consume the active stop/expiry window.
- Add a regression test: 50 completed personality directives + 1 active stopped/expired personality → `maintain` clears the active overlay and `resolve_core_ref` is no longer `temporary`.
- Re-check the simple N5 case (`test_maintenance_cleans_overlay_of_completed_session`) still passes.

## Non-blocking items / residuals

- **R1-N1 (wording):** the assembly now correctly says the `effect_started`/`outcome_unknown` path is `refund_pending`/automatic refund, not attention/manual review. Verified; no product change claimed.
- **R1-N2:** `TASK_EFFECT_TIMEOUT_SECONDS=240` is registered on the existing worker; `timeout_for(TASK)=240>30`; the hint only extends liveness, not an instruction quota. Verified by test.
- **R1-N3:** delivery falls back to the confirmed `reply_to_message_id` (sender receives 77); the preview no longer prints a numeric participant id ("Участник"). Verified by tests.
- **R1-N5:** the simple completed-`at` overlay cleanup works; the starvation edge is R2-F1.
- **R1-N6:** identity `test_deploy_identity.py` 38; three identity files 119; both reproduced. `test_evol018` 11 passed; the 352/82/80 pin is candidate-specific and test-only; the final assembly must re-pin the combined tree (commercial/moderation/avatar/panel lanes add files/prompts).
- **R1-N4:** admin cancel caller remains a separate lane. The current `maintain` still does not clear `CANCELLED`/`EXPIRED`/`STOPPED` overlays cancelled through a generic directive path; the admin lane must call `PersonalityEffect.cancel`/`default_effect()` (or maintenance must scan the affected states). Unchanged by this fix.
- **Cross-lane assembly:** `shop_grants` is generic for all term products, so the avatar lane must reconcile the same activation anchor; `shop_context` only changes PERSONALITY (personality_vote/avatar remain their own lanes); the prompt block/fingerprint/count pins must be merged with the other prompt-adding lanes. Not defects of this lane, but release-assembly checks.
- **N5b test gap:** no test with a completed backlog + an active stop (the missing oracle for R2-F1); add it with the fix.

## Test evidence (independently run)

- 16 base suites + new file: **496 passed, 1 warning** (base 462; +34 new, 0 failures).
- `tests/test_shop_personality_task_effects.py`: **34 passed**.
- Prompt-core (`test_p0_prompts_core`, `test_p0_checkup_core_contract`, `test_asap_w1_semantics`, `test_expression_isolation_followup`): **50 passed**.
- `tests/test_evol018_prompt_audit.py`: **11 passed**.
- Deploy identity: `test_deploy_identity.py` **38 passed**; three identity files **119 passed**.
- `py_compile` on all changed runtime modules: OK; `tests.routes_contract --check`: both contracts OK.
- No migration/`web/`/`handlers/` changes; version 2.58.297; `bot.py` minimal marked wiring.

## What is proven
- Exact candidate `31167b9ba`/tree `2c26a3f570c25a3388d4ae1165de1d458b91ebc6`, base `3d0c0fce0`, product fix `4820313a5`, evidence `31167b9ba`.
- R1-F1 and R1-F2 closed with independent probes and tests; N1/N2/N3/N5(simple)/N6 corrected; the previously confirmed personality/task/commerce behavior remains green.
- R2-F1 is a concrete regression in the emergency-stop cleanup under a 50-completed backlog; it must be fixed before approval.

## Evidence
- Review run: this file, committed docs-only on the candidate branch. Product tip remains `31167b9ba`; no product/test/plan edits were made by the Reviewer.
- Probes: `probe_term_r2.py` (grant/directive/overlay = activation+3600; +600 vs quote; slot free_at 13:10) and `probe_maint_starve.py` (50 completed + 1 active stopped → overlay present, `source=temporary`), executed against the exact worktree.

