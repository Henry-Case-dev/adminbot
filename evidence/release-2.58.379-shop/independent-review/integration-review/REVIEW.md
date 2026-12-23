# Independent integration review — shop merge into 2.58.378 R06 base

**Verdict: PASS for engineering release readiness of the integrated candidate.**

No product/integration blocker found. Nonblocking evidence/flake caveats and remaining external residuals are listed below.

- Branch: `release/2.58.379-shop`
- Candidate: `4f4681e10866e96722d4fe2eedc99a6e8f23ce49`
- Tree: `4f7a28088a17220b979563b9cfd1558936dfca09`
- Parents: R06 base `607474712601bcf9208727fae4e7fcc2077e234b`; reviewed shop `fa98a45dd86a07bbce0d31e643aa4d51e4a6a998`
- Both parents are ancestors of HEAD; `HEAD == origin/release/2.58.379-shop`; worktree clean (`git status --porcelain` empty; branch has no local upstream configured, remote ref matches exactly).
- Read-only review: no product edits, deploy, real Telegram/Stars, secrets, paid calls, or fixes. Only this report and raw logs under `evidence/review-source-inputs-shop/integration-review/` were written.

## 1. Merge/diff and conflict-resolution inspection

Merge-specific files (content differing from both parents): `bot.py`, `handlers/shop_service_cancel.py`, `services/direct_chat_service.py`, `tests/support/vote_simulation.py`, `tests/support/r06_personality_scenarios.py`, `tests/support/r06_real_world.py`, `tests/test_shop_live_corrective_01.py`, `tests/test_shop_task_event_context_01.py`, and `plans/features/shop-integrate-2.58.379/evidence/README.md`. All nine were inspected directly.

- **`handlers/shop_service_cancel.py`**: R06 `authorial_template`/`ProtectedText`/`/paysupport` preservation is retained before delivery; the update-failed status is wrapped in `ProtectedText`; real messages go through shop personal delivery (`_personal_reply`), not public `message.answer`. The only bypass is the documented transport-less test-double branch (`from_user`/bot absent) that still calls the already-voiced exact text; production messages with user/bot use personal delivery. Own real-route probe confirmed exact `/paysupport` text, private/ephemeral-only delivery, no group public message, and active role A in the provider call.
- **`tests/support/vote_simulation.py`**: combined `SendMessage` preserves R06 `current_delivery_meta` for normal and ephemeral sends, adds `ephemeral_messages`/`seq`, keeps ephemeral edit/delete methods and R06 SendPhoto/rich/edit metadata. Whitespace-ignoring diff vs base is additive (94 insertions, 3 re-added lines); the large diff is a CRLF→LF line-ending conversion (nonblocking hygiene note, no lost code).
- **`bot.py`**: R06 `set_default_chat_llm` startup/shutdown lines remain (lines 666–667, 1924–1925); shop startup legacy public-window close and `full_identity=True` roster argument are added; `build_addressee_roster` accepts `full_identity`.
- **`services/direct_chat_service.py`**: differs from base only by shop service-text cleanup phrases; R06 authorial/initiative code is preserved. Independent AST comparison vs base found `handle_initiative` and `DirectChatService.plan_initiative_decision` identical; initiative files (`initiative_observer.py`, `mca_intents.py`, `direct_l1.py`, `publication_coordination.py`) are byte-identical to base.
- **`services/prompt_registry.py`**: only shop `shop.task_plan`/`shop.moderation.intent` labels/seals and factory pin changed. All 31 prompt-ish service files and explicit owner prompt files (`chat_prompts`, `checkup_prompts`, `dream_prompts`, `factcheck_prompts`, `lore_prompts`, `mca_expression`, `nostalgia_prompts`, `prompt_style_blocks`, `summary_prompts`, `youtube_prompts`) are byte-identical to base.
- **`services/managed_directives.py`**: byte-identical to base R06 (Speech_Base and free-task authorial commentary preserved); shop event-context test was adapted to inspect the Speech_Base system message plus event content, without removing assertions.
- **AGENTS/PERMsoc**: `AGENTS.md` diff vs base is empty; no PERMsoc/plugin files are changed vs base.
- **R06 test adaptations**: `r06_real_world.py`/`r06_personality_scenarios.py` add ephemeral shop delivery/callback support and clear ephemeral state on reset; no scenario checks were removed or weakened; full 231-run matrix passes.
- **Test adaptations**: `test_shop_live_corrective_01.py` wraps the two cache-mutating tests in `try/finally` restoring the previous cache with assertions intact; `test_shop_task_event_context_01.py` checks Speech_Base presence and event content; `test_lp_combined_integration_01.py` asserts v65+v66 migration steps. No hardcoded name/handle lists or fitted expected answers were added in integration changes; B1 unseen-name probes behave generically.
- **Schema/migration**: base constants 65/global, shop 56, votes 55; additive global v66 migration is appended after v65 with no duplicate version/name (`shop_window_deliveries_v66`). No DDL conflict.

## 2. Combined semantics — own probes

- **`probe_real_world_combined.log` — 20/20 PASS** through the real Dispatcher/routes with simulated external Telegram/model boundary:
  - Paid role A activated via real shop; ordinary direct reply carries role A once, no foreign role;
  - `/shop` delivered only personal ephemeral to buyer; no group public message with shop/private content; admin observer copy read-only, no buttons/`sp:` callback data;
  - Personal image preview shows exact `20 ★` and confirm/cancel; foreign user denied with no order/invoice;
  - Buyer confirm creates exactly one private invoice (`chat_id=7103`), no public card; payment + worker completes order; outcome reaction in role A;
  - Service-cancel exact status with `/paysupport` delivered personal/ephemeral only, no public/answer fallback, role A call present; malicious model extra status rejected;
  - Free-task cancel exact text + role A; deterministic status exact text + role A;
  - Cross-chat roles A (X) and B (Y) isolated, each once;
  - `DeliveryText` provenance meta preserved on public, private, and ephemeral `send_text` records; factcheck `deliver_factcheck` HTML→plain fallback preserves verdict/authorial/source provenance segments and exact visible chunks.
- **`probe_schema_migration.log` — 5/5 PASS**: rewound production-like v65 DB with old order (incl. frozen terms), preview draft (panel/session ids), and old public window; `DatabaseService.initialize()` created v66 tables, recorded exactly `(65, incident_job_evidence_v65)` and `(66, shop_window_deliveries_v66)`, set `user_version=66`, preserved order/terms/draft/IDs/window; startup `close_legacy_public_windows()` closed both old public surfaces (`closed=2, skipped=0`), set `window_revoked=True`, rejected old `sp:c:...` with no new order/invoice, preserved old order; second initialize idempotent.
- **Integrated regression probes (own variants, all EXIT 0)**:
  - B1 (`int_r3_probe_b1_edge.log`, `int_r4_probe_b1_extra.log`, `int_r4_probe_b1_more.log`): `@ghost_9911 Первого` / `@second_user Первого` clarify with no preview/order/invoice and preserved action/duration; matching valid handle resolves only verified member; unseen names/handles generic; conflict ref/mention/username/reply clarify; reason clauses preserved.
  - B3/B11 (`int_r3_probe_b3_edge.log`, `int_r4_probe_b3_live.log`, `int_r3_probe_b3.log`, `int_r3_probe_b3_more.log`): old public draft/window with live private delivery closes (`skipped=0`), revokes/deletes old card, rejects old callback (0 orders/invoices), live private confirm still creates order/invoice; SQLite/in-memory, main/legacy, cancelled/replaced/revoked cases.
  - B4 (`int_r3_probe_b4.log`, `int_r3_probe_b4_extra.log`): real Dispatcher fresh-DM continuation with `panel`+`private` windows, topic context, duplicate update idempotency, unrelated L1 isolation, cross-buyer isolation, photo continuation.
  - B1/B2 controls (`int_r3_probe_b1b2.log`): sync completeness/strict handle/universal ambiguity and task-plan unseen/incomplete cases preserved.

## 3. Tests, evidence and claims

- **Full shop suite** (`pytest_shop_full.log`): **2436 passed, 2 failed** — exactly the two documented historical names: `test_shop_live_corrective_01::test_moderation_tier_plan_writes_shared_grid_and_rejects_indefinite_only`, `test_shop_pending_input_plain_2026_12_12::test_edit_stage_plain_correction_keeps_the_same_checkout`.
- **Integrated targeted** (`pytest_integration_targeted.log`): **130 passed** (private windows, lp combined migration, task event context, shop cancel, float acceptance, lifecycle).
- **Combined claim** (`pytest_combined_93.log`): **93 passed**.
- **R06** (`pytest_r06.log`): **26 passed**; `r06_sim.log`: **73 IDs / 231 runs / 231 PASS / 0 FAIL**.
- **Baseline/invariance** (`baseline_compare.log`, `collect_invariance.log`, `evidence_compare.log`):
  - baseline probes **7/7 fixed, 0 candidate failures**;
  - only `services/prompt_registry.py` changed among prompt-file list (shop-only labels/seals); owner prompts unchanged; initiative files unchanged; `handle_initiative`/`plan_initiative_decision` 0 changed lines; no modified prompt constants in modified code files.
- **Owner audit probe** (`owner_audit_probe.log`, `evidence_compare.log`): semantically matches reviewed JSON; only measured timing float differs (`settings_read.checked_hang_bounded_seconds` 0.051 vs 0.052). README wording “JSON идентичен” is therefore slightly overstated but not a product issue.
- **Behavioral harness** (`behavioral_eval.log`): honest `blocked_no_product_llm`, 72 samples, no fake PASS.
- **P0/R05B smoke** (`pytest_p0_r05b_smoke.log`, `pytest_p0_r05b_smoke_with_prompts.log`): **242 passed, 2 skipped** for explicitly listed globs; **251 passed, 2 skipped** when `tests/test_p0_prompts_core.py` (9 tests) is included — matching README's 251/2 count; README label omits that file (minor doc note).
- **Release-tools suite** (`pytest_release_tools.log`, `pytest_release_tools_rerun.log`, `release_manifest_failure.log`): **76 passed, 1 failed** on two full runs; single test rerun **4 passed / 1 failed**. Failing test: `tests/test_release_manifest.py::test_moved_checkout_after_manifest_is_mismatch_with_both_shas` (expected `mismatch`, got `verified_running_checkout`). The test, `tools/release_manifest.py`, and `services/deploy_identity.py` are byte-identical to base `607474712`; the failure is a pre-existing timestamp/commit-second timing flake in `manifest_stale` logic, not caused by this integration. Nonblocking, but README's deterministic “77 passed” claim is not reproducible and should note this baseline flake.
- **Registry/compile/diff/UI**: `param_registry.log` CHECK OK (768); changed Python files compile/AST clean; `node --check web/app.js` OK; all 12 JS shop/selector contract suites plus `r05_perf_entry_test.js` OK; `git diff --check 607474712..HEAD` clean; Chromium fixed/tier-grid desktop+mobile render (`render_ui_fixed_check.log`) `ok=true`, 4 scenarios, no errors/overflow/disabled CTA, fixed has no blocked/tiers, tiered shows 2 real tiers, 0 orders from opening card.
- **README review**: `plans/features/shop-integrate-2.58.379/evidence/README.md` overall accurately describes merge boundaries, conflict resolutions, schema/migration, R06/shop results and residuals. Minor evidence wording caveats noted above (owner-audit timing float, release-tools flake, P0 label missing `test_p0_prompts_core.py`). `APP_VERSION` remains `2.58.378` as explicitly stated pending separate release finalization; not an integration blocker.

## 4. External residuals (unchanged, honest non-PASS)

- Live Telegram with three real accounts, official-client ephemeral delivery/disappearance observations, real Stars/payments, and real product-LLM 72-sample behavioral acceptance remain `NOT_VERIFIED` / `blocked_no_product_llm`; no live Telegram/Stars/paid calls were made.
- Release finalization/version bump and deploy were not performed (and not requested for this read-only integration review).
