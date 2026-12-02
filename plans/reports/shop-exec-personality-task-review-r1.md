# Review r1 — shop personality/task executors (2.58.297 candidate)

- Reviewer: independent (Reviewer role), no self-approval
- Candidate branch: `shop-exec-personality-task`
- Base: `3d0c0fce0` (2.58.296, v54 live, APPROVED_FOR_DEPLOY `64ff7fc5a`)
- Candidate tip under review: `ee19701c9`
- Candidate tree: `b00405ce1cdbb0d3513d4814ca501fdc3cc3b265`
- Product commits: `474417b19` (WIP), `ab496e058` (feat/tests), `fecb85c99` (profile-provision fix), `66a8b9104` (version bump), evidence `184bfbb94`/`ee19701c9`
- Worktree: `.../shop-exec-personality-task-267f56320da2-7bc0d4ff` (clean at review start)
- Scope: executor lane only. `web/`, `handlers/shop_panel.py`, moderation/avatar/credits lanes are separate candidates of the same release train.

## Verdict

**NEEDS_FIXES**

Two concrete in-scope findings must be corrected before this candidate can be approved:

- **R1-F1 (blocking):** the paid term starts at quote freeze (`quote.frozen_at`), not at confirmed activation. This contradicts the epic contract (`plans/current_task.md`, v0.6 §2.2: «Срок начинается с подтверждённой активации, не с открытия формы или выставления инвойса»; same in §4.1 п.7) and shortens/voids the purchased term for paid orders.
- **R1-F2 (blocking):** the new LLM system prompt `_COMPILER_SYSTEM` (`services/shop_task_plan.py`) is not declared through `prompt_registry.declare_prompt` and has no registry block/version/history. This violates the mandatory project-wide prompt-versioning standard (EVOL-016, v0.6 §5/§0). The EVOL-018 audit does not catch it because the triple-quoted value starts on the next line (heuristic records the value as `"""`, length 3).

The remaining items are non-blocking observations/limitations, listed below with exact evidence.

## Exact-candidate checks (independently reproduced)

| Check | Result |
|---|---|
| Base is ancestor of tip | `git merge-base --is-ancestor 3d0c0fce0 ee19701c9` = true |
| Changed file set | 14 files: `bot.py`, `config/settings.py`, `services/{managed_directives,prompt_composer,prompt_registry,shop_catalog,shop_execution,shop_grants}.py`, new `services/shop_{personality_effect,personality_session,task_effect,task_plan}.py`, new `tests/test_shop_personality_task_effects.py`, one report doc |
| Unrelated edits | none found; `web/`, `handlers/`, `database.py`, migrations untouched |
| No new migration | `database.py`/DDL unchanged; v54 `action_directives`, `chat_params`, `action_grants`, `task_jobs` reused; schema version unchanged |
| Version bump | `APP_VERSION` 2.58.296 → 2.58.297; `config/settings.py` numstat is exactly `1 1`; recreating the base line from the head line with 2.58.297→2.58.296 is byte-identical (reverse substitution confirmed) |
| bot.py wiring | marked EPIC block only: registers PERSONALITY/TASK effects and passes `_personality_effect.maintain` to the one existing shop worker; no second scheduler/executor |
| prompt reason | `shop_temporary` added to `CORE_DETAIL_REASONS` |
| compileall | `py_compile` on all 12 changed runtime modules: OK |
| routes contract | `python -m tests.routes_contract --check`: both contracts OK |

## Test evidence (independently run in the worktree)

- Candidate 16 base suites + new file: **488 passed, 1 warning**.
- Base worktree `release-2-58-296-...` (`3d0c0fce0`), same 16 suites without the new file: **462 passed, 1 warning**.
- => 26 new tests, 0 new failures vs base; no base-red introduced.
- New file alone: **26 passed**.
- Prompt-core suites (`test_p0_prompts_core`, `test_p0_checkup_core_contract`, `test_asap_w1_semantics`, `test_expression_isolation_followup`): **50 passed**.
- Deploy identity: `tests/test_deploy_identity.py` = **38 passed**; the three identity files (`test_deploy_identity.py`, `_d4b.py`, `_d4c.py`) = **119 passed**. The claimed "46" selection was not reproducible from the obvious files; all identity tests I ran pass.
- `tests/test_evol018_prompt_audit.py`: **10 passed, 1 failed**. The failure is `test_grep_audit_counts_are_stable` (pin 323 vs actual 352). The same pin is already red on the base (actual 348 vs 323), so it is a pre-existing baseline drift, not introduced by product logic. `test_grep_audit_finds_no_unregistered_prompt_constants` passes, but only because of the heuristic gap in R1-F2.
- Warning: `closed N leaked aiosqlite connection(s)` in the new test module (tests do not always close the DatabaseService). Test hygiene only; no product effect.

## Requirement verification

### 1. Scope / integration
Confirmed: exact files, base, minimal marked bot wiring, no second scheduler/executor, no migration, version bump with clean reverse substitution. The candidate reuses `ShopEffectRegistry`, `ShopOrderExecuteWorker`, `task_jobs`, `action_grants`, v54 `action_directives` and the existing `DirectiveRunner`.

### 2. Personality
- **Catalog term/tier:** `ProductSpec`/`Quote.duration_seconds`/`tier_label` are used; tiers include the tested 3600 s.
- **Free text:** read verbatim from frozen `quote.terms["target"]["text"]`; `normalize_freeform_target` preserves the text and rejects a claimed chat mismatch.
- **Durable session:** one v54 directive (`source_kind=shop_order`, idempotency `shop-personality:<order>:<revision>`) + one `shop.personality` overlay document in `chat_params.overrides`.
- **Effective Core:** `prompt_composer.resolve_core_ref` returns `source="temporary"`, `origin="shop_purchase"`, `detail_reason="shop_temporary"`, full text; the normal Core is not overwritten; the overlay is outside `prompts.*`/`character.*`/`style.*` and passes `guard_edit`/`assert_prompt_write_allowed` as a non-prompt key.
- **Restore:** readers ignore expired/cleared/disabled overlays at read time; maintenance clears on expiry and chat/global emergency stop.
- **Admin cancel:** `PersonalityEffect.cancel` stops the directive and clears the overlay; tested directly. Not wired to a product/admin entry point in this lane (see R1-N4).
- **Restart idempotency:** retry returns the same directive and re-applies the same overlay; second direct call creates no second directive.
- **BLOCKING R1-F1:** expiry is computed from `quote.frozen_at`, not activation. Independent probe: an order frozen at 12:00, effect executed at 12:10 with a 3600 s term; actual overlay/directive `expires_at` = 12:00+3600 (epoch 1796389200), expected activation+term = 12:10+3600 (epoch 1796389800); shortfall 600 s. A paid invoice paid later loses the elapsed time; a payment later than the frozen term fails `invalid_term`/`SESSION_TERMINAL` and refunds. This applies to both products when a term is purchased, and the base grant expiry (`shop_grants.py`: `frozen_at + duration`) has the same anchor.
- **No-rewrite:** the purchased text is stored and used verbatim; no automatic paraphrase.

### 3. Task
- **Free text → typed v54 plan:** `shop_task_plan.compile_plan` uses the real `LLMClient.generate` (verified signature accepts `temperature/chat_id/module/step`) and `tool_schemas.active_tools_for_chat`; `parse_plan` reuses the exact v54 validators (`_validate_steps`, `_validate_trigger`, `_validate_limits`, `_bounded`). Unknown tools, malformed/past/unbounded plans are rejected before any directive/side effect.
- **No phrase/scenario tables:** only a system instruction and validated data; no keyword or scenario tables.
- **Execution:** `DirectiveRunner` handles `at`/`interval`/`event`, multi-step `tool`/`deliver`/`noop`, delayed/addressed metadata, and delivery via the existing sender. Cancel, grant revocation and emergency stop stop future steps; a restarted runner does not double-execute.
- **BLOCKING R1-F2:** the compiler system prompt is a new hidden persistent LLM instruction, not registered/versioned.
- **N3:** `targets.addressed_user_id` is stored and passed to the step context, but the real `deliver` executor does not use it for mention/targeting; `reply_to` is used. If `preview.who` is absent, the preview falls back to the raw numeric user ID (technical ID), contrary to the "no technical IDs" UX rule. Minor; UI/preview lane.
- **N2:** the free-text compiler runs inside the shop worker's global 30 s liveness timeout (`SHOP_EXECUTE_TIMEOUT_SECONDS=30.0`); neither effect declares `timeout_seconds`. A slow LLM (>30 s) yields `execution_timeout` → refund/cancel before any directive. No live LLM run proves typical latency; this is a reliability risk, not a data hazard.

### 4. Commerce
- Both products are registered in the real `ShopEffectRegistry`; the tests execute them through the real `ShopOrderExecuteWorker` + `TaskJobExecutionQueue` + `task_jobs`, and the grants are real `paid_directive` grants with the new `managed_directive` capability (verified `managed_directive` is a real `CAPABILITY_METADATA` entry with `auth_class=paid_directive`).
- Free (`0`), paid (saved non-zero), admin bypass, and missing-target-before-side-effect are tested; missing target fails `target_missing`/`task_plan_required` with no directive/overlay.
- Per-user/chat isolation is tested with two buyers/chats; same-chat one-slot is enforced by the existing `ShopContext.active_slot_orders` (paid term keeps the chat slot) after delivery.
- **N7:** NULL price = free is not implemented on this base; it is the separately approved `SHOP-PRICE-FREE-SEMANTICS-01` lane (`582e958f5a`/`b8aeda00e`), which also still anchors grants at `frozen_at`. This candidate correctly handles `0`/paid/admin, but final assembly must merge the commercial quote/target hunks with this candidate's `shop_catalog.normalize_freeform_target`/`terms["target"]` and re-verify NULL=free end to end. Do not treat this as delivered by this candidate.

### 5. Tests
26 new tests are substantive and exercise real directive/grant/shop stacks; they are not scenario tables or mocks of the pipeline. Gaps: no real `chat_params` PG write→`resolve_core_ref` round-trip (store and resolver are tested separately with fakes/monkeypatch); no real tool dispatch (tool steps use a recording executor/fake router), so the new `source_text` turn and grant/ordinary-policy path is not exercised end to end; no slow-LLM timeout case; no term-start case. These gaps are why R1-F1/R1-F2 were not caught.

### 6. Limitations (honest)
- No live Telegram E2E and no real LLM reply in «Тестовая»; effective Core is proven at `resolve_core_ref` (the exact reply source), not by a live message.
- UI preview/confirmation is a separate lane; this executor exposes `preview()` and accepts a confirmed plan, but the Telegram `/shop buy ...` path has no pre-payment plan preview and compiles at execution.
- Checkout/UI 256-char cap for non-image targets remains a UI/checkout concern; the executor and tests pass longer personality text directly.
- Emergency-stop restore of an active personality overlay happens on the existing shop-worker maintenance cycle (~30 s), not synchronously; readers stop honoring an expired/cancelled overlay immediately, tasks stop immediately via engine checks.
- The narrow crash window between directive creation and `effect_produced` is `outcome_unknown` in the base worker. Note: the assembly says this is attention/manual review, but the base path is `_fail_order("outcome_unknown")` without `refund_attention`, i.e. **refund_pending/auto-refund**, and the directive/overlay may remain active (R1-N1). This is a known base `effect_started` no-attention follow-up (workflow_state 2026-12-04 00:23), not introduced by this candidate; the evidence wording must be corrected.
- `PersonalityEffect.cancel`/`TaskEffect.cancel` + `default_effect()` exist, but no admin/product caller is wired in this lane; a generic directive cancel does not clear the overlay and `resolve_core_ref` ignores directive state, so the admin lane must call the effect seam (or maintenance must also scan non-active directives) (R1-N4).
- An overlay doc can remain after the runner completes the `at` directive at expiry because maintenance scans only `STATE_ACTIVE`; readers ignore expiry, so no behavioral effect, but the row lingers (R1-N5).

## Findings summary

| ID | Severity | Expected | Actual |
|---|---|---|---|
| R1-F1 | blocking | paid term starts at confirmed activation (§2.2, §4.1 п.7) | `shop_personality_effect._expiry` and `shop_task_plan._plan_expiry` use `quote.frozen_at`; 10-min activation delay = 600 s shortfall; delayed payment can expire immediately |
| R1-F2 | blocking | every new persistent LLM prompt declared/versioned (EVOL-016/§5) | `_COMPILER_SYSTEM` is undeclared; `all_blocks()` has no `shop_task_plan`; EVOL-018 audit misses it (value `"""`, len 3) |
| R1-N1 | non-blocking (base follow-up) | unknown outcome = attention/manual review per assembly | `_fail_order("outcome_unknown")` auto-refunds; directive may stay active; correct the evidence wording |
| R1-N2 | non-blocking | bounded handler timeout for LLM compile | 30 s worker timeout, no `timeout_seconds` hint → `execution_timeout` refund on slow LLM |
| R1-N3 | non-blocking | addressed delivery / no technical IDs | `addressed_user_id` stored but unused by deliver; preview may print raw numeric ID |
| R1-N4 | non-blocking | admin cancel restores Core via any admin path | cancel method exists; generic directive cancel leaves overlay active; wiring is a separate lane |
| R1-N5 | non-blocking | expired session row cleaned | runner-completed directive keeps overlay doc; readers ignore it |
| R1-N6 | non-blocking | evidence reproducible | deploy identity "46" not reproduced (38 / 119); EVOL-018 count pin baseline-red (348 base / 352 candidate vs 323) |
| R1-N7 | non-blocking (assembly) | NULL=free per price semantics | separate approved lane; merge/reconcile `shop_catalog.py` target/quote hunks and re-verify |

## What is independently proven
- The exact candidate/tree/base, no unrelated edits, no second scheduler, no migration, clean 2.58.297 reverse substitution.
- Personality: purchase → v54 directive → chat-scoped overlay → `resolve_core_ref` effective Core → expiry restore → admin cancel method → restart idempotency.
- Task: free text → validated v54 plan via the real LLM client/tool catalog → real worker/task_jobs directive → at/interval/event/multi-step/delivery/cancel/revocation/emergency stop/no double execution.
- Both products through the real registry/worker/grants; free/paid/admin; missing target before side effects; per-chat isolation.
- 488/0 vs 462/0 (26 new, no new failures), prompt-core 50, compileall/routes OK.

The candidate is not approved because the two blocking findings are concrete contract/project-standard violations, not subjective quality. R1-F1 is user-visible (paid term) and R1-F2 violates the mandatory prompt-versioning standard. Once corrected, a focused re-review of the term-start path, the declared prompt, and the impacted tests is sufficient; the rest of the candidate can be reused.

## Evidence
- Review run: this file, committed docs-only on the candidate branch. Product tip remains `ee19701c9`; no product/test/plan edits were made by the Reviewer.
- Independent probes: `probe_term.py` (term shortfall 600 s) and the prompt-registry audit (`all_blocks()` has no `shop_task_plan`; `_AUDIT_NAME_RE` captures `_COMPILER_SYSTEM` with the value `"""`, length 3), both executed against the exact worktree.
