# Independent review — release 2.58.307

- **Verdict: NEEDS FIXES** — one blocking merge-specific defect (`REL-307-F1`) in the merged tree; everything else in the candidate verifies.
- **Product freeze:** `a19ce6435c98b688fc2e0e9b20f2a3054d2133ea` (parent `dece05919`; CRLF-only test commit).
- **Docs tip (not deployed):** `4a22928a4` = freeze + `plans/reports/release-2.58.307-assembly.md`.
- **Base:** `599fe77eb` (2.58.306, deployed).
- **No deploy performed.** Rollback target: `599fe77eb`.
- Reviewer: independent subagent, 2026-12-04.

## 1. Scope integrity

- Range `599fe77eb..a19ce6435` = **24 commits / 66 files**: 9 merge commits + 13 branch commits + version bump + CRLF commit.
- All nine approved items are present as real merges: `75c6c69d3`, `a6d286637`, `5ecca8998`, `478c9b913`, `a4f8a2dfb`, `7d0789e98`, `ff9988199`, `9fa5d1583`, `9598e5aa` (each has an APPROVED review; r2 where required).
- `172ef4c44` is an ancestor of the base `599fe77eb` (shipped in 2.58.306); no duplicate merge in the range.
- `a79bf9f25` (plan delivery shape) and `ec0adb85d` (lexical removal) are **not ancestors**; their signatures are absent (`plan_delivery_is_multi` absent, `response_extent.explicit_separate_messages` still present).
- `a19ce6435` is a linear child of `dece05919`; `git diff --ignore-cr-at-eol dece05919 a19ce6435` is **empty**. Only the two prompt-pin test files differ, by line endings (see §3).

## 2. Build hygiene

- Version `2.58.307`: **5 files / 9 occurrences** (`config/settings.py`, `plans/docs/param-registry-round1025.meta.md`, `tests/test_q07_field_stats.py` ×3, `tools/ui_mod_acl_m4b2_status_e2e.py` ×3, `tools/ui_mod_acl_m4b3_status_e2e.py`). Two additional comment mentions exist in `services/prompt_registry.py`; no stale `2.58.306` in code (one docstring reference to a live defect on 2.58.306 is intentional).
- `services/database.py` blob is **byte-identical** to base (`afd16c5dbf6e4eee6033b45f0888783196693fe2` both sides). No DDL.
- Schema constants: `ACTION_GRANTS_SCHEMA_VERSION = 52` (`services/action_grants.py:134`), `_SCHEMA_VERSION_MANAGED_DIRECTIVES = 54`, `_SCHEMA_VERSION_SHOP_CLAIMS = 59`.
- Pins recomputed independently on the merged registry (not trusted from the assembly):
  `factory_set_fingerprint() = FACTORY_SET_SHA256_12 = "e7526810f638"`; `seal_integrity() = {}`.
  Seals: `shop.task_plan ('shop-task-plan-05','02654a5d4149')`, `shop.moderation.intent ('shop-moderation-intent-02','183dbd4b7540')`, `shop.moderation.edit_intent ('shop-moderation-edit-intent-01','a6e3755a7738')`.
  Literal pins in `tests/test_p0_prompts_core.py:202` and `tests/test_expression_isolation_followup.py:249` equal the recomputed value; no laundering.
- `python -m compileall -q bot.py config handlers services web tools` → exit 0.
- `git diff --check 599fe77eb a19ce6435` → exit 0.

## 3. CRLF commit `a19ce6435`

- Blob evidence: `dece05919` stores the two files with LF (0 CRLF); `a19ce6435` stores them with CRLF (434 / 253 CRLF); `--ignore-cr-at-eol` diff between them is empty. CRLF-only confirmed.
- Content base → freeze is **+5 / −1 per file**: one replaced pin assertion (`e55b2833e4bf` → `e7526810f638`) plus four explanatory comment lines. No other assertion, helper or expected value changed.
- The two files are not matched by the broad `-k` selection, so the broad results below apply unchanged to the freeze.

## 4. Merge resolution (inspected by intent)

- `services/managed_directives.py`: `_delivery_result(..., unit_total)` compares `sent_count == len(units)`, so a partial batch stores `delivered/ok=False`; all call sites pass `len(units)`. The delivery review's F-1 is fixed and tested (`test_partial_delivery_result_never_claims_full_delivery`).
- `bot.py`/`services/smartmodule_utils.py`: the managed sender passes `retry_guard=gate.assert_live`; `send_chunked_reply` calls it after the FloodWait sleep, before the single retry; tests assert the guard runs after sleep and that a raising guard prevents the second send (F-3 fixed).
- `services/prompt_registry.py`: one coherent contract — shipping `shop.moderation.intent` with roster refs, `shop.task_plan` with `targets.addressed_ref` + typed `needs` + earlier-step `$ref`, `shop.moderation.edit_intent` for one-field edits. All three labels/seals kept; pin recomputed once. `test_evol018` and the field-audit count pin (118/117/117/108/78; doc §5 85/83) pass.
- `services/addressee_resolution.py` / `shop_task_plan.py`: replan gating condition #1 satisfied — `prompt_block(schema)` is data-only and `task_plan` receives `targets.addressed_ref` wording with `needs` when the person is absent; no field-name contradiction between consumers.
- `services/shop_moderation_intake.py`: merged CAS/`expected_state`/`expected_revision` writes preserved; `_clarify` keeps the verified `established` addressee without wiping an existing intent; edit path re-resolves the target through the roster (`target_ref` from exact names) and `verify_target` before purchase. Sequential and edit-vs-confirm race tests pass.
- `services/shop_task_plan.py`: **broken reference found — see §6.**
- `services/shop_grants.py`: `managed_behavior` added for TASK and PERSONALITY; `tool_router` denies when no decision. Default-deny intact.

## 5. Independent test evidence (measured on the freeze tree)

| Selection | Result |
|---|---|
| Seven `*_2026_12_04` files (interval, term, full sequence, default-deny, prod follow-up, editable, replan) | **127 passed** |
| `test_addressee_resolution`, `test_shop_duration_limits`, `test_shop_image_credits` | **81 passed** (1 aiosqlite warning) |
| `test_prompt_field_audit` + `test_evol018` + `test_p0_prompts_core` + `test_expression_isolation_followup` | **38 passed / 1 failed** — only the pre-existing `direct.base.synthesizer` surface test; `test_prompt_field_audit.py` alone is 14/1, identical on base `599fe77eb` (14/1) |
| Broad `-k "shop or vote or grant or managed_directive or schedule_calendar or delivery"` at candidate | **1288 passed / 4 failed** (227 s) |
| Same selection at base `599fe77eb` | **1173 passed / 8 failed** (200 s) |

The four candidate failures are exactly four of the base failures, by name:
`test_initiative_delivery_telemetry.py::{test_send_records_actual_reply_form_and_ledger_parent, test_mismatch_chosen_reply_sent_chat_keeps_reason}`,
`test_ur_f_inspector_step1.py::{test_evicted_quoted_thread_line_reports_no_delivery, test_quote_on_cut_header_line_still_reports_delivery}`.
The other four base failures are the grant/union set (`test_shop_durable` ×1, `test_shop_union_grants` ×3), absent at the candidate because `7d0789e98` pins the `action_grants` test clock to the simulated instant (test-only helper; production grant logic untouched). No new failure was observed, and no long/hanging unrelated test blocked this selection.

## 6. Blocking finding

### REL-307-F1 — repair path raises `AttributeError` on any invalid plan that contains a multi-message `deliver`

- **Where:** `services/shop_task_plan.py:518-520` (`_step_schema_detail`), reached from `validate_plan` whenever `managed_directives._validate_steps` rejects a plan.
- **Expected:** an invalid plan returns `PlanValidation(reason='steps_invalid', detail=..., repairable=True)`; the model receives the detail and repairs within the existing bounded attempts.
- **Actual:** `managed_directives.MAX_DELIVER_MESSAGES` was **deleted** by included change `a6d286637`; the reference was introduced by `ff9988199` while the constant still existed on its base. In the merged tree the lookup raises `AttributeError`, which escapes `validate_plan` and `compile_plan_outcome` (call at line 950 is outside the `try`); `TaskEffect._resolve_plan` catches it as a generic compiler failure and raises `ShopEffectFailed("task_compiler_failed")`. Each branch alone is green; only the merged release fails.
- **Reproduced directly** (freeze tree):
  `validate_plan({"steps":[{"action":"deliver","text":["a","b"]},{"action":"tool"}], "trigger":{"kind":"interval","every":60,"until":4102444800}, "limits":{"max_runs":1}}, allowed_tools={"execute_web_search"}, now=1700000000)`
  → `AttributeError: module 'services.managed_directives' has no attribute 'MAX_DELIVER_MESSAGES'`.
  Control without the `deliver` list returns the normal repairable detail.
- **Impact:** for a paid TASK whose first plan is invalid in any step but contains a multi-message `deliver` (the shape this release now teaches the planner), the order fails post-payment through `task_compiler_failed` + the existing refund path instead of being repaired. No double charge, no data corruption, but a real product-visible failure of the shipped repair contour; no test covers invalid-plan + deliver list.
- **Fix:** remove the cap comparison in `_step_schema_detail` (keep the empty-text check; the upstream validator is uncapped), and add a regression test that compiles an invalid plan containing a `deliver` list and asserts a repairable validation outcome (and a second compile call) rather than an exception.

Because of REL-307-F1 the freeze is **not approved for deployment** as-is. It is a one-line code fix plus one test; re-review can be limited to that line and the new test.

## 7. Non-blocking / disclosed

- **Clause 12 buyer seam is not complete:** `task_parameters_required` has no buyer-facing consumer; a paid addressed task fails and refunds without asking and re-running. The assembly discloses this (§12); it is a separate seam, fail-closed, and not counted as a defect of this batch. It must not be presented as clause 12 delivered end-to-end.
- `direct_chat_service._separate_answer_parts` docstring still says "same hard cap" (delivery review F-5) — stale docstring only.
- Four base-identical broad failures listed in §5 (unrelated modules).
- Pre-existing `test_every_editable_prompt_has_reachable_surface` failure (`direct.base.synthesizer`), identical on base.
- Committing the two pin tests with CRLF is acceptable (repo already stores CRLF in other test blobs; content verified).
- `EDIT_FIELDS[MODERATION]` offering a duration for `kick`/`delete_message` (visible no-op) and `price_changed` showing unavailable instead of a fresh card are previously recorded residuals, unchanged.

## 8. Deploy preconditions (for the corrected freeze)

1. **Worker drain** per the default-deny review §6: finish or cancel paid/authorized orders without `execution_ref` and orders in `EXECUTING` with a behavioral step; a grant issued before the deploy does not match a `behavior` plan afterwards (fail-closed, no double charge).
2. Write `.deploy/release.json` with `previous_sha=599fe77eb` before the single `systemctl restart admin_bot`.
3. Verify identity/version `2.58.307`, runtime/manifest, health local and public, schema v59 without pending migration, settings unchanged, journal without ERROR/CRITICAL, disk/free space, no new shop/directive rows in the window.
4. Mandatory controlled post-deploy live check of the editable pre-confirmation keyboard in «Тестовая» (preview, each field button, natural correction, old-card confirm, published-edit refusal, raw message ids), per editable-preview R2-6. UI is not verified until that evidence exists.
5. Rollback: code only, to `599fe77eb` (2.58.306); schema and data unchanged.

## 9. Evidence index

- Worktrees: release `.../RELEASE-2-58-307-d78c383a9cd6-f67a8f44` (now at `0290fe3fe`, code = freeze `8fcc95279`), base `.../RELEASE-2-58-307-BASE-96b7090e2b45-952f3ba9` (detached `599fe77eb`). Read-only; no worktrees created or removed.
- Commands of record: `git rev-list --count 599fe77eb..a19ce6435` = 24; `git diff --ignore-cr-at-eol dece05919 a19ce6435` empty; `git rev-parse a19ce6435:services/database.py` = base blob; `python -m compileall`; `git diff --check`; pytest selections in §5; direct `validate_plan` probe in §6.
- No deploy, no settings change, no production access. Reviewer probes were in-memory only; no temp artifacts left in the repo.

---

# R2 verdict — REL-307-F1 fix on `8fcc95279`

- **Verdict: APPROVED_FOR_RELEASE_PREPARATION.**
- **Product freeze:** `8fcc95279c769c00c178419557255c1d13d8dc97` (parent `4a22928a4`, docs; previous freeze `a19ce6435`).
- **Docs tip (not deployed):** `0290fe3fe` = freeze + updated assembly report.
- **Base:** `599fe77eb`. No deploy performed. Rollback target unchanged: `599fe77eb`.
- Scope: bounded re-review of the fix only; the release-wide scope, CRLF, version, schema, seals and broad counts were re-used where the tree is unchanged.

## R2-1. Fix actually removes the dead reference and reintroduces no cap

- `services/shop_task_plan.py:515-523`: the `deliver` list branch now only rejects an empty sequence; no length comparison remains. A 500-element `deliver` list validates and is kept verbatim (independently probed).
- `git grep MAX_DELIVER_MESSAGES 8fcc95279` finds only historical report text and two test docstrings — no runtime reference.
- Symbol sweep over everything removed by `a6d286637`: only `MAX_DELIVER_MESSAGES` and two old tests were deleted; `_split_separate_messages` still exists (signature without a limit; called by `direct_chat_service` and `managed_directives` only). No stale reference to any removed symbol remains.

## R2-2. Reproducer, control and repair contour

- Former reproducer now returns `PlanValidation(reason='steps_invalid', detail='steps[1] с action=tool требует непустой tool.', repairable=True)`; the no-`deliver` control returns the same shape for `steps[0]`.
- The new compiler test proves the repair contour: three bounded calls, the offending-step detail is present in the third request, and the outcome is a non-ok plan (no immediate `task_compiler_failed`).

## R2-3. Regression tests are real

- RED in a scratch copy of the freeze (`git archive` outside the repo; the two-line fix reverted only there): both new tests fail with `AttributeError: module 'services.managed_directives' has no attribute 'MAX_DELIVER_MESSAGES'` at `services/shop_task_plan.py:518`.
- GREEN on the freeze: both tests pass (6.1 s). Scratch copy removed afterwards; reviewed tree untouched.

## R2-4. Docstring and blast radius

- `services/direct_chat_service.py:2492-2499` now says "same blank-line boundary, no cap and no truncation"; no longer misleading.
- Fix commit `8fcc95279` touches exactly three files: `services/shop_task_plan.py` (defensive detail path), `services/direct_chat_service.py` (docstring), `tests/test_shop_replan_recovery_2026_12_04.py` (two regression tests). Since `a19ce6435`, no other product/test file changed except the docs report.
- The freeze still contains exactly the nine approved merges (`git log --merges 599fe77eb..8fcc95279` = 9); version is still 5 files / 9 occurrences; `services/database.py`, `services/prompt_registry.py`, `config/settings.py` and the param-registry meta are unchanged since `a19ce6435`; `compileall` and `git diff --check 599fe77eb 8fcc95279` are clean.

## R2-5. Counts measured on the freeze

| Selection | Result |
|---|---|
| Seven `*_2026_12_04` files (now including the two new replan tests) | **129 passed** |
| `test_shop_replan_recovery_2026_12_04.py` new tests only | 2 passed (RED 2 failed with the fix reverted in a scratch copy) |
| Broad `-k "shop or vote or grant or managed_directive or schedule_calendar or delivery"` | **1290 passed / 4 failed** (252 s) |
| Same selection at base `599fe77eb` (prior run) | 1173 passed / 8 failed |

The four freeze failures are exactly the four base-identical ones already recorded: `initiative_delivery_telemetry` ×2 and `ur_f_inspector_step1` ×2. The four base grant/union failures remain fixed by the test-only clock pin `7d0789e98`; no new failure.

## R2 conclusion

REL-307-F1 is closed with an independent reproducer, RED→GREEN proof and no behavioural change outside the invalid-plan detail path. The earlier deploy preconditions and the mandatory post-deploy editable-preview live check remain in force; rollback stays `599fe77eb`. State: approved for controlled deployment preparation (deploy still not performed).

