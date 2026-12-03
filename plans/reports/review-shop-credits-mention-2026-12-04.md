# Review — F2 (paid image credits in legacy mode) + F3 (own @mention image command)

- Candidate: `478c9b9134f8efb69149c6225ff7f68036831bb9` (branch `fix/shop-credits-mention-2026-12-04`)
- Base: `f892c0358` (release 2.58.305)
- Worktree reviewed: `WorkspaceData/worktrees/.../epic-living-personality-87cdd6f210cf-fef17a7f` (read-only)
- Diff: 4 files, +554/−45 — `services/image_credits.py`, `services/image_generation.py`, `services/direct_chat_service.py`, `tests/test_shop_live_fixes_20261204.py`
- Live defects source: `plans/features/epic-living-personality/evidence/shop-acceptance-2.58.305.md` (commit `23220641a`)

## Verdict: APPROVED_FOR_RELEASE_PREPARATION

No blocking finding. Exactly-once paid-credit semantics hold on the actual reserve → produce → deliver / fail / cancel paths; legacy mode now uses the purchased lot without touching the free daily quota; the own-@mention normalization is formal address syntax reusing the existing command parser (not a new lexical intent contour); no limits or test-only bypasses were added.

## 1. Exactly-once entitlement (F2)

Read the real paths: `produce_artifact` → `_reserve_user_entitlement` → `image_credits.reserve_credit` → `generate` → `deliver_artifact` → `_commit_or_release` (`commit_credit` / `release_credit`), plus `reconcile_stale_reservations`.

- reserve: one atomic `write_transaction`; existing `idem_key` in `reserved|committed` → `already` (no second unit); paid lot claimed with a conditional `UPDATE ... WHERE (quantity-consumed-reserved-revoked-frozen) > 0`.
- commit: guarded `UPDATE ... WHERE status='reserved'`; double commit is a no-op (`committed` → True).
- release: guarded `UPDATE ... WHERE status='reserved'`; release after commit returns False and never decrements; lot `reserved` is decremented, free usage decremented only for free sources.
- failure/cancel: generation failure releases before returning; `asyncio.CancelledError` during generation and during delivery now releases and re-raises; delivery exception releases with `delivery_failed=True`.
- worker_budget is not double-debited: in legacy paid-only the explicit `reserve_image` is skipped, and `commit_image`/`release_image` are plain `UPDATE`s on `image_reservation`, so no phantom row is inserted (verified SQL: `RESERVATION_DELIVERY_SQL` is UPDATE-only; `release_image` returns early without a row).
- stale reservation (crash between reserve and deliver) is covered by `reconcile_stale_reservations` (1 h), which releases the lot unit.

Independent probe (real SQLite ledger, no mocks around the ledger):

- legacy, no lot → `action='none'`, 0 reservation rows, 0 free-usage rows;
- legacy with a 3-unit lot → `reserve` paid, `lot.reserved=1`, free usage 0;
- same `idem_key` again → `already` (`status=reserved`), lot counters unchanged;
- 5 concurrent reserves on a lot with 2 free units → exactly 2 `reserve`, 3 `none`, `lot.reserved=3` total (no overspend, no negative);
- budgets-ON unchanged: genre `free_limit=1` → first `reserve free`, second `deny quota_exhausted`.

Lot exhausted under legacy: `action='none'` → ordinary legacy turn, no charge, no phantom paid row (covered by `test_legacy_exhaustion_never_overspends_or_fabricates_a_debit`). Free quota is byte-for-byte unchanged in non-legacy mode (`paid_only=False` path untouched).

## 2. F3 — own @mention

- `image_address_text(query, bot_username)` matches only `^\s*@<own_username>(?![0-9A-Za-z_])`, strips punctuation, and rewrites to `"бот, <rest>"` only if the EXISTING `is_image_keyword` accepts the candidate. Otherwise the original text is returned.
- Applied at both real gates (`_image_capability_gate`, `_image_pre_gate_block`) before the command check; the rewritten text is what reaches `maybe_handle_keyword`/`extract_prompt`, so `@bot Нарисуй изображение: закат` yields prompt `закат`.
- Another user's mention, ordinary text after own mention, and non-imperative forms (`@bot сгенерируй отчёт`) stay ordinary (tests + independent reasoning). Empty mention/empty rest is a no-op.
- Mechanism check against the owner rule: this is formal protocol/address syntax (username token + anchor + negative lookahead) delegating all meaning to the single existing command parser. No keyword/synonym list, no phrase→tool map, no new semantic contour. The `_IMAGE_CMD_HEAD_RE` colon/dash extension stays inside the same explicit-command grammar.
- The rewritten query is used only for the image gate; the user turn itself keeps the original text.

## 3. Regression evidence (actual runs, candidate worktree, main `.venv`)

| Set | Result |
|---|---|
| `tests/test_shop_live_fixes_20261204.py` (new) | 11 passed |
| `test_shop_*.py` (28 files) | 667 passed, 4 failed |
| image-related (`*image*.py` + `test_soul1_capability_intent.py` + `test_anticliche_round1023.py` + `test_addtr_tools_minifix.py`) | 634 passed, 1 failed, 1 deselected |
| `test_direct*.py` + `*agentic*.py` + `test_asap8_f5_module_truth.py` | 625 passed, 7 failed |
| `py_compile` changed modules + new test | OK |
| `git diff --check f892c0358..478c9b913` | clean |

All 12 distinct failures reproduce identically in a detached worktree at base `f892c0358` (12 failed / 4 passed), so they are pre-existing baseline, unrelated to this diff:

- `test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`
- `test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute`, `::test_union_emergency_stop_blocks_effect_and_refunds`, `::test_union_revoked_grant_blocks_effect_and_refunds`
- `test_addtr_tools_minifix.py::test_l1_seam_announce_then_execute_once`
- `test_direct_context_scenarios_asap3.py::TestStaleSummary::test_lag400_middle_topk_under_pressure`
- 4× `test_direct_fallback_recompose_asap32.py` (recompose/diagnostics), `test_direct_l1_corrective_r1.py::test_build_l1_context_bot_replies_caps_and_limit`

Honest gap: `test_image_generation_round1023.py::...::test_no_plaintext_image_key_in_repo` (repo-wide `read_text` scan) hangs in this worktree and was deselected; full-repo collection is not usable here (known environment limitation, not this candidate). No UI change → no Playwright/Browser Use run required.

## 4. Tests quality

New tests drive the real `produce_artifact`/`deliver_artifact`/`image_credits`/`DirectChatService._image_pre_gate_block`; only the provider, Telegram send and effective budget mode are substituted, which is the correct seam. A wrong implementation would fail: the assertions check lot `consumed/reserved`, committed/released reservation rows, paid balance, prompt text, and the real gate return value. No test deletion, no hardcoded test-only branch, no artificial limit.

## 5. Non-blocking observations (not a veto)

- OBS-1: with `IMAGE_DAILY_LIMIT_ENABLED=OFF` while `flags.budgets_enabled=ON` (rare emergency config), a paid-credit generation now skips `worker_budget.reserve_image` entirely, so that call is not counted against the shared/global provider budget. Exposure is bounded by the number of purchased units; in the actual production config (`budgets_enabled=false`) worker_budget is a no-op anyway. No charge or authorization bypass.
- OBS-2: `action_policy.is_explicit_command` and `direct_capabilities._is_explicit_image_command` still classify `@bot нарисуй …` as ordinary, while the image pre-gate executes it. No current behavioral impact (both origins satisfy `REQUIRE_USER_TURN`), but the address normalization is not applied at those secondary consumers.
- OBS-3: `extract_prompt("Бот, нарисуй мем.")` returns `"мем."` (trailing period kept by design) — cosmetic prompt detail, documented in the new test.

## Remaining verification boundary

Deployment identity/effective config were not verified (local review only). Live Telegram E2E of the exact mention form and post-deploy check that the lot `consumed` increments for a real generation remain DevOps post-deploy checks; the deterministic handler path and ledger semantics are covered by the runs above.