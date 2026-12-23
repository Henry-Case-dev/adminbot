# Integration recheck — tool-canon fix + updated AGENTS (2.58.383 candidate)

## Verdict

**PASS — engineering release readiness confirmed for candidate `release/2.58.383-audit` HEAD `671ff615177e306be769f2605868c3a278c56b28`.**

The prior integration blocker (new tools inserted before the canonical tail)
is fixed and its 34 candidate-induced old-test failures are gone. The updated
owner `AGENTS.md` is applied exactly and the affected combined/R06 architecture
has no concrete gap against it. All previously verified combined/R06/UI/route
areas remain green.

Reviewed state (read-only):
- Worktree `/scratch/worktrees/b09e23f3a1543f6e/AUDIT-COMBINED-INTEGRATE-2-58--1ba1ec8cd8bd-555026be`;
- HEAD `671ff615177e306be769f2605868c3a278c56b28`, tree `8b606373dc285ee79e6c2a29121360522f006ace`;
- linear commits `2ef8b3ed7` (merge of production `3e844754` + combined `399406308`) → `cd32590fc` (owner AGENTS) → `671ff6151` (canon fix);
- `HEAD == origin/release/2.58.383-audit`, worktree clean; `3e844754`, `2ef8b3ed7`, `399406308` are ancestors;
- no product edits/deploy/real Telegram/Stars/paid calls/secrets by reviewer.

## 1. Canonical tool order/count — resolved

Independent probe (`branch_identity_version_checks.log`):
- `services/capability_catalog.py::_builtin_declarations` now appends
  `chart_render` and `linked_chat` after `browser_use`;
- `TOOL_CALLING_TOOLS` has **34** unique entries; the first 32 are **exactly**
  the prior production order indices 0..31 (including `shop_service_request`
  index 30 and `browser` index 31); tail indices 32/33 are `render_chart`,
  `linked_chat`;
- both new tools resolve through the single canonical catalog (`get_handler` and
  `declaration_for_tool` present), synced via `sync_tool_schemas`; no parallel
  catalog/router/planner/payment introduced.

Test synchronization (`git diff 2ef8b3ed7..HEAD -- tests` inspected):
- 27 test files updated with count/order/tail assertions (`34`, explicit
  `names[32:] == ["render_chart", "linked_chat"]` on key canon tests, active
  counts adjusted, expected lists appended with both tools). No skips/xfails,
  no removed meaningful assertions; 61 added / 53 deleted lines are canon
  expectation updates.
- Original 21 tool-canon/action-runtime files: **6 failed, 854 passed**
  (`tool_canon_21.log`). The 34 previously candidate-induced failures are gone;
  remaining 6 are exactly the prior baseline failures:
  3 `Settings` 479==478 tests, 2 video-download callback gate tests,
  1 `read_source_code` target-claim assertion.
- Those 6 failures were independently reproduced on extracted production base
  `3e844754` (`baseline_6_on_base.log`) → candidate-induced failures **0**.
- Extra affected files: claimed canonical subset **121 passed**
  (`extra_canon_claimed.log`); broader 9-file run has 303 passed / 21
  pre-existing unrelated failures (nostalgia fixtures, factcheck envelope/
  handlers, no-progress loop assertions, Settings field count, browser network);
  their changed lines are canon assertions only and no canonical test fails
  (`extra_canon_tests.log`).
- Static scan found no remaining old canonical list/count assertion missing the
  two new tools.

## 2. Updated owner AGENTS — exact copy and architectural re-evaluation

- `/workspace/adminbot/AGENTS.md`, `git show cd32590fc:AGENTS.md`, and
  `git show HEAD:AGENTS.md` all have SHA-256
  `245eccd1d28d943bf2dc698cd104ce4ed5b40e503e21bd5e2f760683a884cbc4`.
- `git diff 2ef8b3ed7..cd32590fc -- AGENTS.md` has 15 additions and **0
  deletions**; it contains the owner's Adminbot intent, Action Router main
  criterion, composite-goal/handoff, example-not-route, capability extension,
  anti-fitting review, roles/results, rights/price, obligations/reconcile
  principles. No existing requirement/changes lost.

Re-evaluation of affected combined/R06 area (`merge_boundary_probe` results,
diff inspection, new probes):
- No example-specific route/branch/name/number/order/hidden prompt found in
  changed product code. Search-vs-Direct gate depends on canonical
  `direct_l1.is_search_command` plus semantic L1 plan fields
  (`capabilities_needed`, clarification/free-task/service/future flags), not
  wording examples. Simple explicit search uses existing fast SearchService;
  composite goals stay in Direct; own custom query through real
  Dispatcher/Direct passed (`probe_r06_search_variant.log`).
- New operations are declared through the single common catalog and existing
  ToolRouter/universal/action runtime; declarations carry inputs/outputs,
  availability, consequences, authority class, cost (`payment=none` for
  render_chart), composability, confirmation, idempotency/retry semantics.
  `render_chart` is available in direct and managed-plan modes (own plan probe
  accepted both new tools and created a 2-step durable directive:
  `probe_managed_novel_plan.log`).
- **Reviewer-selected novel valid combination** (not the Builder example):
  `render_chart` → `linked_chat(operation="transfer_media")` through an
  explicit directional link, via real ToolRouter/chat_links/media_artifacts
  and simulated target chat (`probe_novel_combination.log`). Chart PNG SHA
  `f81c2098...` matched delivered photo bytes in target chat `-100952` on
  topic 5; reverse direction was denied `no_link`. No code/prompt/route/tariff
  branch was added for this combination.
- TypedOutputs/artifact selectors, role/source/chat isolation, rights/price
  checks (autonomous paid/media effects denied, free chart read allowed,
  forged target authority ignored), chat-links source/direction/data/authority
  isolation, obligation/event persistence/retry and unknown-state handling
  remain covered by combined tests/probes (`probe_integration_seams.log`).
- No second router/catalog/planner/payment; Builder re-evaluation notes in the
  integration README match the observed state (combined 358, R06 614, matrix
  231, tool-canon 854 passed / 6 baseline failures, probes, JS/compile). No
  concrete gap found; no new procedure/report/quota introduced.

## 3. Preserved checks and identity

- Combined audit suite (10 files): **358 passed** (`combined_suite.log`).
- R06 focused closure suite (15 files): **614 passed** (`r06_focused.log`).
- R06 matrix: **73 IDs / 231 runs, 231 passed, 0 failed** (`r06_matrix.log`,
  `r06-scenarios/`); baseline comparison **7/7 fixed, 0 candidate failures**
  (`baseline_compare.log`).
- E1–E3 + prompt/version/directives smoke: **83 passed**
  (`e1_e3_prompt_directives.log`); own integration/seam probes passed
  (`probe_integration_seams.log`, `probe_r06_search_variant.log`).
- JS/node: `node --check web/app.js`, 4 JS tests OK; `py_compile` changed
  Python files OK; `git diff --check` clean (`js_compile_checks.log`).
- Identity/ancestry/pushed/clean verified (`branch_identity_version_checks.log`).
- `APP_VERSION` remains `2.58.382`; schema constants `66/56/55` unchanged;
  no schema/migration or `config/settings.py` diff vs production base.
- No owner Personality Core/Style/Expression/owner prompts/settings/PERMsoc
  changes; combined technical shop prompt labels/seals/pin remain as reviewed,
  prompt tests pass (including `test_p0_prompts_core.py`).
- Live residuals remain honest: no real Telegram/Stars/paid generation/real
  product LLM/live TMA client executed; R06 behavioral 72-sample remains
  `blocked_no_product_llm`; local Chromium UI and deterministic real-route
  simulation evidence used as before.

## Raw files

- `tool_canon_21.log`, `baseline_6_on_base.log`, `extra_canon_claimed.log`,
  `extra_canon_tests.log`, `e1_e3_prompt_directives.log`.
- `probe_integration_seams.py` + `.log`, `probe_r06_search_variant.py` + `.log`,
  `probe_novel_combination.py` + `.log`, `probe_managed_novel_plan.log`.
- `combined_suite.log`, `r06_focused.log`, `r06_matrix.log`, `r06-scenarios/`,
  `baseline_compare.log`.
- `branch_identity_version_checks.log`, `js_compile_checks.log`.
