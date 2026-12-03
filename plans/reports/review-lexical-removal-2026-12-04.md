# Independent review — LP-ARCH A.5: remove lexical form/tool intent

- Candidate: `05e7290c006cbb63e53b25d539edb69555362f47` (`feat/lexical-intent-removal-2026-12-04`)
- Base / parent: `a6a14e3f81b756021b85424e0bb060d176b6eb82` (`feat/plan-delivery-shape-2026-12-04`, reviewed as NEEDS_FIXES in `plans/reports/review-plan-delivery-shape-2026-12-04.md`)
- Worktree reviewed read-only: `.../WorkspaceData/worktrees/c742e4de9e92c489/LEXICAL-INTENT-REMOVAL-01-13f36faeeea3-e8fd21b6`
- Owner source: directive §3 / AGENTS.md «Семантика — модель, исполнение — код»; approved contract `plans/reports/lp-arch-contracts-2026-12-04.md` A.5 and D (P3.5), design review `plans/reports/lp-arch-contracts-review-2026-12-04.md`.
- Method: read the exact diff and callers, traced the real executor path, dumped and diffed the active L1 prompt, ran targeted suites on tracked copies of candidate and base (`%TEMP%/opencode/lexrev-cand`, `lexrev-base`). No product/test/shared-plan file was edited.

## VERDICT: NEEDS_FIXES

The two removals are real and the structured path is correct when the plan carries the decision: no production caller of the deleted symbols remains, `extent` flows through `L1Plan.to_response_plan()`/the style validator, and `capabilities_needed`/`execution_mode` flow through `_l1_tool_phase` -> `direct_execution.run_tool_phase`/`derive_simple_steps`. What blocks approval is (a) the approved contract's pre-deletion real-L1 emission evidence (P3.5) is still absent while this commit removes the form/tool fallback, (b) the prompt does not name the explicit one-word/short form (only the detailed/full-report form), and (c) one existing guard is now red on the candidate only. The candidate also sits on an unapproved base and must be rebased.

## Per-item evidence

### 1. The two removals are real; readers moved to structured fields
- `services/response_extent.py`: `explicit_form_override`, `build_tool_plan`, `tool_plan_enabled`, `resolve_tool_name`, the local `CAPABILITY_TOOLS`, `PLAN_MAX_FETCH_STEPS`, `_fetch_steps_policy`, `_EXPLICIT_*_RE`, `_TOOL_HINT_RE`, `_MULTI_READ_RE`, `_URL_STRIP_RE` are gone. `services/direct_l1.py`: `L1Plan.form_override`, `effective_extent()`, `apply_form_override()` are gone. `config/settings.py`: `DIRECT_TOOL_PLAN_ENABLED` is gone.
- Independent grep over the whole worktree: no production reference in `services/`, `handlers/`, `config/`, `tools/`. Remaining hits are tests, docs, and one archived evidence harness (`plans/features/soul-1/evidence/ab/scripts/ab_harness.py`).
- `extent` readers now use the plan field: `direct_l1.to_response_plan()` (`extent = self.extent`), `is_longform()` (`self.extent`), `_l1_usage_plan_meta` and `emit_l1_plan_event` (`getattr(p, "extent", "")`), `analysis_directive_needed` (comment + `_renders_extent_block`). Style: `style_policy._apply_one_word` already reads `getattr(plan, "extent", "")` and `check_extent` resolves the plan extent; the removed `explicit_form=` argument was only ever `l1_plan.form_override`, so in legacy/outage it was already empty.
- Tool path: `direct_chat_service._l1_tool_phase` passes the plan to `direct_execution.run_tool_phase`; `resolve_execution_mode` reads `plan.execution_mode`, `derive_simple_steps` reads `plan.capabilities_needed` (and `required_caps` from evidence policy). The removed `build_tool_plan` call was only in the `elif self.tool_router is not None:` **legacy (L1 OFF)** branch; the default L1 path never used it.

### 2. Equivalence when the plan sets the fields
Independent script in the candidate copy:
- `L1Plan(capabilities_needed=("fetch_url",))` + «сравни https://a.example/x и https://b.example/y» -> `derive_simple_steps` = `fetch_1/fetch_2` (`fetch_article`, same URLs, `failure_policy=optional`) — identical to the old `build_tool_plan` result for the same request/announced tools.
- URL-only message with no capability -> 0 steps — same as old `build_tool_plan` (it required 2+ URLs).
- `extent=one_word|compact|detailed` -> the corresponding Writer block (`РОВНО ОДНО СЛОВО`/`КОМПАКТНО`/`ПОДРОБНО`); `extent=auto` -> no block.
- Longform cap-scrub and the one-word validator are covered by the new plan-shaped tests (green).
- Silent loss identified: an explicit one-word/«коротко» request no longer has a deterministic producer; if the planner emits `normal`/`auto`, the strict form disappears. The new `d3b` test deliberately codifies that the model's `extent=detailed` wins over the literal «одним словом» — acceptable only if the planner reliably emits the form (see item 3/5). In the L1-OFF legacy path «сравни две ссылки» is likewise no longer guaranteed to fetch both links; this is the intended removal and is stated in the code comment.

### 3. Prompt sufficiency
- Active L1 canon is unchanged by this commit: `git diff a6a14e3 05e7290c0 -- services/chat_prompts.py services/prompt_registry.py services/prompt_migrations.py services/prompt_composer.py` is empty; `sha12(DIRECT_L1_PLANNER_SYSTEM_PROMPT) = 6e4dab7eb3b5`, matching the base seal.
- The SC12 canon already has `extent` in the JSON schema, rule 1 («Решение семантическое: длина сообщения не определяет extent … развёрнутая просьба - развёрнутого ответа») and rule 8 («явная просьба подробного разбора - detailed; полного отчёта - detailed или longform»). It has `capabilities_needed` in the schema and rule 4 for external-search semantics. `execution_mode` is not in the schema, but `normalize_l1_plan` derives it from `capabilities_needed` (`derive_execution_mode`), so omitting it is safe.
- Gap: the canon does **not** name the explicit one-word or short/compact form. `one_word` exists only as an enum member with no semantic instruction; the deleted detector was the only guarantee for «ответь одним словом» / «коротко». Therefore the plan-shaped tests prove the downstream is correct *if* the model emits the field, not that it will. This is exactly the class the owner directive and the contract's P3.5 gate cover.

### 4. `classify_request`
- Body: empty/whitespace -> neutral default; strip an address prefix (`_PEER_PREFIX_RE`); `endswith("?") and len(words) <= 3` -> micro. No category or form words. It cannot decide user intent and is used only for legacy/L1-outage neutral defaults. Acceptable under the owner rule; not a defect (contract A.5 explicitly says so).

### 5. Honest gaps and release decision
- Real-planner smoke is unavailable in this environment (the builder reports provider `ReadError`/401). I did not substitute a mock for it.
- The plan-shaped tests plus the prompt check are **not** sufficient to release the deletion. The approved contract makes P3.5 a release gate (`P2/P3/P4 не релизить` without it), and the base review already blocks on the same missing evidence. Required (bounded, not open-ended): 6–10 representative requests through the real L1 on the P2 canon — explicit one word, explicit short, explicit long, two-link comparison, URL-only, plain question, L1 outage — recording the raw `extent`/`capabilities_needed` (and `delivery_shape` once P2 is present). A wrong `one_word`/`compact` emission blocks the deletion. Alternatively, add one bounded semantic sentence to the L1 canon («явная просьба формы ответа — одно слово, короче, подробнее — задаёт extent») with the ADR-1013-3 revision ladder and re-pin; that is a product prompt change, not a lexical detector.

### 6. Test comparability (independently reproduced)
- New file `tests/test_lexical_intent_removal_2026_12_04.py`: candidate **11 passed**; the same file copied onto base **3 failed / 8 passed** (the 3 absence/caller tests). The behavioural `d3b`, the plan-extent test, the soul1 one-word test and the mca23 absence test fail on base (**4 failed** in an independent selection) — the oracle is genuine, not laundered.
- Edited modules (6 files): candidate **166 passed**; base **177 passed** (no failures). The count reconciles exactly: 13 retired tests (10 in `test_mca23_phase2`, 3 in `test_smart_exec_evidence`) replaced by 2 added tests in existing files + 11 in the new file; `166 + 11 = 177`. The DAG normalization/topology and `TestToolPlanExecution` tests remain and pass.
- Direct/reply core (`test_direct_chat`, `test_action_runtime_plan`, `test_prod_exec_followup_2026_12_04`, `test_direct_l1_corrective_r1`): candidate **203 passed / 2 failed**; base **204 passed / 1 failed**. The base-identical failure is the known `test_build_l1_context_bot_replies_caps_and_limit`; the **candidate-only** failure is `test_action_runtime_plan::test_direct_chat_plain_turn_passes_tool_plan_none` (base green). The builder's «direct/reply 264 with 1 base-identical» claim is therefore not supported for this set.
- Prompt/canon guards (7 files, including `test_prompt_migrations`, `test_p0_goal_media_2026_11_25`, `test_post_asap5_w1/w2`, `test_speech_p0_corrective_l1_route`, `test_lp12b_social_selection`, `test_direct_chat_prompts`): candidate **12 failed / 151 passed**; base **the same 12 failed / 151 passed** — inherited, not caused by this commit (LPARCH-R1).
- Settings/clar/audit (`test_asap7_direct_settings`, `test_evol018_prompt_audit`, `test_asap2_clar_contract`): candidate **1 failed / 54 passed**; base identical.
- The broad 589/15 run was not reproduced (the unfiltered `-k` run hangs in this environment); the targeted sets above are sufficient to expose the new red and to prove the inherited reds are base-identical.

### 7. Rebase note
Yes, this commit must be rebased. It sits on `a6a14e3`, which is still NEEDS_FIXES. It inherits:
- LPARCH-R1: 12 stale canon-pin/rollback guards (reproduced identically here, 12/151 on both candidate and base), all green on `f892c0358`;
- LPARCH-R2: missing P3.5 real-L1 evidence, now more critical because this commit removes the form/tool fallback.
The revised delivery-shape base will change the canon pins and add P3.5 evidence. Rebase this commit onto that corrected base, then re-run the edited modules, the direct/reply core and the prompt/canon guards. The product diff is small and should rebase mechanically; `chat_prompts.py` is untouched by this commit, so the conflicts should be in the surrounding tests only.

## Findings

| ID | Severity | Expected | Actual | Impact / action |
|---|---|---|---|---|
| LEXR-1 | Blocking (release evidence) | P3.5: 6–10 representative requests through the real L1 on the P2 canon, raw `extent`/`capabilities_needed` (and `delivery_shape`) recorded; the prompt names every form the deleted detector served | No evidence artifact; live planner unavailable (401); canon instructs general `extent` + explicit detailed/full-report, but not explicit one-word/short; plan-shaped tests prove only the downstream | An explicit one-word/«коротко» request can silently degrade to the default extent. Produce the bounded P3.5 evidence, or add one bounded semantic sentence to the canon and re-pin. This is a bounded release gate, not an open-ended eval. |
| LEXR-2 | Blocking (test integration) | Every existing guard green on the candidate | `test_action_runtime_plan::test_direct_chat_plain_turn_passes_tool_plan_none` fails (base green): it asserts the `tool_plan` kwarg is present; the candidate removes the kwarg, while `chat_with_tools(tool_plan=None)` is the default and behaviour is identical | Update the guard to assert the effective value/behaviour (`kwargs.get("tool_plan") is None` or call-shape equivalence) or keep passing `tool_plan=None`; do not delete the test. Product behaviour is not wrong, but the suite must not be left red. |
| LEXR-3 | Blocking for release (inherited/base) | Branch based on an approved base | Base `a6a14e3` is NEEDS_FIXES: 12 stale canon-pin guards fail (identical on candidate and base) and P3.5 is absent | Rebase onto the corrected delivery-shape base after LPARCH-R1/R2, then re-run the edited/direct/prompt sets. Do not release the combined branch before that. |
| LEXR-4 | Non-blocking | No stale references to removed symbols | `plans/features/soul-1/evidence/ab/scripts/ab_harness.py` still calls `explicit_form_override`/`apply_form_override` | Archived evidence harness, not production; update if it is ever re-run. |
| LEXR-5 | Non-blocking | Caller-scan test covers production | `test_production_callers_do_not_reference_removed_symbols` scans only three modules; the actual tree is clean (verified by repo-wide grep) | Widen the scan or document the module set so a future caller in `handlers/`/`direct_execution` cannot slip through. |
| LEXR-6 | Non-blocking (documented change) | Removal of `build_tool_plan` affects only the L1-OFF legacy path | Default L1 path never used it; structural `fetch_url` derivation reproduces the 2-URL fetch; legacy «сравни две ссылки» is now model-driven, not guaranteed | Acceptable per contract; already stated in the code comment. No new limit or test-only bypass. |

## Bottom line

The two lexical mechanisms are genuinely removed, no production caller remains, and the real structured executor path (`extent` -> Writer; `capabilities_needed`/`execution_mode` -> tool phase) is correct. No product-behaviour regression was found in the default L1 path and no security/data hazard was introduced. The candidate is not approvable yet because the contract's pre-deletion real-L1 emission evidence is missing (and the canon does not name the one-word/short form), one existing guard is red on the candidate only, and the branch must be rebased onto the corrected delivery-shape base. Fix LEXR-2, attach the bounded P3.5 evidence (or add the bounded canon sentence and re-pin), rebase, and re-review the exact correction and the affected suites.

---

## r2 (bounded re-review of the correction) — 04.12.2026

- Candidate: `ec0adb85dfebd43ebadf524910ee609046ae72c5` (`feat/lexical-intent-removal-2026-12-04`)
- Parent: `a79bf9f258cf8ac4a4ae7b77f8a5e77cc5337837` (corrected delivery-shape base)
- Scope: only LEXR-1/2/3 and the `classify_request` residual. Read-only; no product/test file edited.

### VERDICT: APPROVED_FOR_RELEASE_PREPARATION

The three blocking findings are resolved: the canon names the explicit form by one semantic sentence with a real revision ladder, the LEXR-2 guard is green with an explicit `tool_plan=None`, and the branch is rebased on `a79bf9f25` with the removal diff unchanged. No candidate-only test failure remains in the affected set; the two red tests are base-identical. Two evidence details are unverified but non-blocking (below).

### LEXR-1 — canon sentence and ladder (verified)
- Exactly one insertion inside L1 rule 8: `явная просьба короткого ответа - compact или micro, ровно одного слова - one_word;` before the existing detailed/full-report text. `_DIRECT_L1_RULE8_FORM_OLD` -> `_DIRECT_L1_RULE8_FORM_NEW`; one replacement, no phrase list, no field, no second semantic contour. The sentence occurs exactly once in the active canon.
- Recomputed independently in the candidate worktree:
  - active `sha12 = 1d3fac099fb2` (canon 23625 chars);
  - `PREV_DIRECT_L1_PLANNER_SC13` (bytes before reassignment) `sha12 = 6e4dab7eb3b5` (23539 chars);
  - `FACTORY_SET_SHA256_12 = 26f77cf6ce3e` equals `factory_set_fingerprint()`;
  - seal/label `('l1-planner-explicit-form','1d3fac099fb2')`; label `l1-planner-explicit-form`.
- Ladder is real: forward `PROMPT_MIGRATIONS[...]` starts `(SC13 -> active)`; rollback starts `(active -> SC13)`, `(SC13 -> SC12)`, `(SC12 -> SC0)`, then the old stack. `PREV_DIRECT_L1_PLANNER_SC13` is the previous active bytes, not a relabel of SC12.
- Byte/ladder oracle: `test_asap_speech_r3b_canon::test_l1_owner_contract_byte_intact`, `test_direct_l1_l1d_contract::test_canon_schema_has_delivery_fields`, `test_direct_l1_corrective_r1::test_l1_rules_positive_criteria_present`, and `test_prompt_migrations` reconstruct the active canon from SC13 + the rule-8 replacement and pin the seal/factory set. `test_asap_speech_r3b_canon`, `test_direct_l1_l1d_contract`, `test_direct_l1_corrective_r1`, `test_p0_prompts_core` = 42 passed / 1 base-identical failure; `test_prompt_migrations` + pins = 97 passed.
- The new `test_canon_names_explicit_short_and_one_word_form` itself asserts exact content substrings (not the seal); it is not a trivial always-true guard (the strings exist only after this change), and the exact-byte/ladder identity is covered by the four tests above. Not a blocker.
- No instruction quota/truncation introduced: the prompt diff adds 132 bytes only; no max/truncate/budget token or slicing in `services/chat_prompts.py`; no `DIRECT_*` instruction budget touched. `DIRECT_TOOL_PLAN_ENABLED` removal is unrelated config cleanup.

### LEXR-2 — `tool_plan=None` guard (verified)
- `test_action_runtime_plan::test_direct_chat_plain_turn_passes_tool_plan_none` passes (file: 13 passed). The legacy call now passes an explicit `tool_plan=None`.
- The guard is meaningful: it asserts `captured["has_kwarg"] is True` and `captured.get("tool_plan") is None`. Removing the kwarg fails the first assertion; changing the effective value fails the second. It was not deleted or weakened.

### LEXR-3 — rebase and unchanged removal (verified)
- `git merge-base --is-ancestor a79bf9f25 ec0adb85d` = true.
- The corrected base `a6a14e3..a79bf9f25` changed only `services/direct_chat_service.py` (9+/7-, delivery-live-gate doc + `is_media_delivery`) among services, plus evidence and test pins. `git diff` over `response_extent.py`, `direct_l1.py`, `settings.py`, `direct_capabilities.py` is 0 lines both `a6a14e3..a79bf9f25` and `05e7290c0..ec0adb85d`; the candidate file contents are identical to the previously reviewed removal. `05e7290c0..ec0adb85d -- services/` contains only the LEXR-1 prompt addition, the SC13/SEAL/factory pins, the explicit `tool_plan=None`, and the base-carried `direct_chat_service` hunks. The removal itself is unchanged.
- All 23 changed test modules on the candidate: **542 passed, 2 failed**. Failures:
  - `test_direct_l1_corrective_r1::test_build_l1_context_bot_replies_caps_and_limit`;
  - `test_asap2_clar_contract::test_24_truncated_window_and_branch_are_honest`.
  Both reproduce identically on base `a79bf9f25` (2 failed), same assertion and failure text. No candidate-only failure remains.
- `test_asap8_initreply_binding.py`: all 14 tests fail on both candidate and base (14/14), so the inherited group is base-identical, not caused by this branch.
- The prior LEXR-2 red is gone: `test_action_runtime_plan` is fully green (13/13); the earlier 15-failure sweep's omission of this file is moot.
- Note on the builder's exact aggregates: the committed evidence records “prompt/canon 365 passed / 1 inherited” and “direct/reply 447 passed / 1 inherited”, but the grouping command is not recorded, so I could not reproduce those exact two totals. I verified the material claim instead by running every changed module (542/2) and both named failures on the base; the counts differ only because the grouping differs, not the pass/fail state.

### LEXR-1 evidence note (non-blocking)
- The branch's committed note (`plans/features/epic-living-personality/evidence/lexical-removal-2026-12-04.md`) documents the re-attempt as “primary provider transport `ReadError`; fallback `401`; no mock substituted”. It does **not** contain the literal “8/8 `LLMTransportError`”, and I found no committed artifact or shell transcript with that exact count. The substantive honesty claim (live path unavailable, no mock) is documented; the exact 8/8 figure is unverified. This does not block: the selected remediation is the bounded canon-sentence option (the alternative accepted in r1), which does not depend on a live P3.5 rerun. The new canon's live emission remains an operational observation, not a release gate under BOUNDED ACCEPTANCE.

### Residual — `classify_request`
- Body remains structural only: empty -> default; strip peer prefix; `endswith("?") and words <= 3` -> `micro`; else default. No category/form word branching. Accepted in r1 and excluded by contract A.5; no new issue.

### Bottom line
No remaining blocker for release preparation. The canon change is real, pinned by genuine recomputations and a real forward/rollback ladder; the LEXR-2 guard is restored and meaningful; the rebase preserved the reviewed removal, and every remaining red is base-identical. Unverified but non-blocking: the literal “8/8 LLMTransportError” figure and the builder's exact 365/447 grouping were not independently reproduced.
