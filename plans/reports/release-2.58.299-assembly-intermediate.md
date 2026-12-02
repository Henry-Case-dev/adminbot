# Release 2.58.299 — assembly evidence (INTERMEDIATE)

Status: **INTERMEDIATE CANDIDATE — not a release.**
PANEL-ACTIVE-CANCEL-01 r5 is still under review and is **not** merged here.
No version bump, no push, no deploy, no production/SSH, no real Stars.

- Assembly worktree:
  `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\RELEASE-2-58-299-82337f3481eb-cf911718`
- Branch: `release-2-58-299`
- Base: `33c3bff536fa560e5c22d3148d83e8ee4bdc23a9` — production 2.58.298,
  schema v58 (`APP_VERSION` still `"2.58.298"` after this merge)
- Candidate commit: `3d6c3d0cf7aa3d60c2f5cca4c408af7ead99da6b`
- Candidate tree: `5c12c9bcd98648d4ba336e788df56bd9164cee5f`

## Inputs

| Order | Candidate | Commit | Tree | Content |
|---|---|---|---|---|
| 1 | SHOP-CONFLICT-MODEL-01 A | `fb6b47c0cc62fa09f3d37ddb9e2d83b5e08cb3b1` | `2c49dce288ef76601cf00abf16d4ff36ccfce7c0` | typed claim/conflict model, `services/shop_claims.py`, migration v59, partial unique exclusive-holder index, `shop_replacements` token table |
| 2 | SHOP-AUCTION-01 B | `acefe132d086dc6f619986d4fe9c75b415054061` | `e1a8059d6fa931fd9b8fa2d8c3c13fad6d70ac87` | `services/shop_auction.py`, atomic outbid swap, refund-after-effect, personality/avatar supersede, bid card, web payload, 3 auction settings |
| — | PANEL-ACTIVE-CANCEL-01 r5 | not approved | — | **NOT merged in this pass** |

A was branched from `5c3322a13` (frozen 2.58.298 product candidate). The last five
2.58.298 commits (`c10844c41` … `33c3bff53`: panel resume fix, unknown-step
attention, intake-lane fix, review/evidence docs) are only on the release side,
so the merge is a real 3-way merge of A+B against production 2.58.298, not a
fast-forward.

## Merge order and conflicts

1. `aba14c517` — `merge(release-2.58.299): SHOP-CONFLICT-MODEL-01 A (fb6b47c0)
   into production 2.58.298 base`
2. `3d6c3d0cf` — `merge(release-2.58.299): SHOP-AUCTION-01 B (acefe132) on top
   of A`

Both merges completed **without conflict markers**; no manual hunk resolution
was needed.

Git auto-merged two files on the B merge because both sides changed them:

| File | Release side (2.58.298) | Input side (B) | Result |
|---|---|---|---|
| `handlers/shop_panel.py` | `_intake_owns_term` / `_duration_choice_needed` / superseded-expired resume at real term chooser (a4a4c8fa5, b71c33b0b) | confirm `price_xtr` re-check + `expected_conflict` / `expected_price_xtr` pass-through | both kept; resume path calls `_duration_choice_needed`, confirm path still guards a stale price |
| `services/shop_execution.py` | durable `outcome_unknown` attention marker in terminal-without-delivery path (a4a4c8fa5) | `supersede_handler`, `_claim_held` guard before effect, `_on_effect_applied`, replacement reconciliation | both kept; terminal branch still uses `directives.outcome_unknown(directive)`, pre-effect branch still refuses a lost claim |

A's files did not overlap the five 2.58.298 corrective commits, so side A merged
with no auto-merge notes.

### Semantic preservation checks (not only textual)

- 2.58.298 corrective behaviours confirmed present in the merged tree:
  - `handlers/shop_panel.py:1095 _intake_owns_term`, `:1118`, `:1161` — intake
    products keep the intake lane; superseded/expired `awaiting_duration`
    resumes the real catalog chooser.
  - `services/shop_execution.py:1229` — `directives.outcome_unknown(directive)
    or last_error in (...)` ⇒ `refund_attention=True` regardless of
    `stop_on_failure`.
- A+B behaviours confirmed present:
  - `services/shop_claims.py` v59 DDL/model; `services/database.py:3400`
    migration step `shop_claims_v59` after v58; `:4348` migration body that
    asserts the partial index is really partial and fails startup otherwise.
  - `services/shop_store.py:888 claims_for_order`, `:934 transition_claim`,
    `:1117 replacements_for_new` — all three DAO methods coexist (no duplicate
    definitions, single existing SQLite connection).
  - `services/shop_auction.py` full module; `services/shop_service.py:458`
    atomic swap plan inside the payment transaction + `_assert_expected_bid`.
  - `bot.py:1368 supersede_handler=_shop_supersede`, claim slot port wiring;
    `services/shop_personality_effect.py:361 supersede_replaced`;
    `services/shop_avatar_effect.py` avatar supersede; `services/shop_panel.py`
    bid card; `web/api/shop.py` conflict payload + tiered auction quote.
- 2.58.298 task-delivery / panel-drafts / adaptive-votes / admin-control /
  natural-purchase tests are unchanged and pass on the merged tree (below).

## Migration v59 proof (real runs on the merged candidate)

Exactly one new migration in this release: **v59 (A)**. v58 stays `58`
(`_SCHEMA_VERSION_SHOP_PANEL_DRAFTS = 58`, `_SCHEMA_VERSION_SHOP_CLAIMS = 59`);
B adds no migration.

Direct run (`DatabaseService`, fresh DB → reconstructed real v58 → upgrade →
second start) on the merged tree:

```
PRE user_version: 58
PRE v52..v58 tables: ['action_directives', 'action_grants',
  'image_credit_lots', 'shop_avatar_sessions', 'shop_orders',
  'shop_panel_drafts', 'shop_votes']
PRE v59 tables present: []
POST user_version: 59
POST book59 rows: 1
POST book58 rows: 1
POST v52..v58 still present: True
POST partial index: CREATE UNIQUE INDEX idx_shop_claim_exclusive_holder
  ON shop_service_claims(resource_key)
  WHERE mode = 'exclusive' AND state IN ('pending','held')
SECOND START user_version: 59
SECOND START book59 rows: 1
```

Tests in `tests/test_shop_claims_conflict.py` (all passed):
`test_fresh_db_reaches_v59_and_second_start_is_noop`,
`test_v58_copy_upgrades_once_and_keeps_v52_v58`,
`test_code_only_rollback_to_v58_runner_is_runnable`,
`test_partial_unique_index_rejects_second_exclusive_held_claim`.

## Test matrix (real runs, merged candidate)

| Set | Result |
|---|---|
| New candidate tests: `tests/test_shop_claims_conflict.py` (18) + `tests/test_shop_auction.py` (21) | **39 passed** (20.3 s) |
| Release seams: `test_shop_panel_lifecycle_58`, `test_shop_adaptive_votes`, `test_shop_natural_purchase`, `test_shop_task_delivery_state`, `test_shop_release_258298`, `test_shop_personality_task_effects`, `test_managed_directives` | **150 passed** (26.4 s; one `closed 33 leaked aiosqlite connection(s)` teardown warning, test-infra noise) |
| Broad set (identical selection to 2.58.298 assembly): all `tests/test_shop_*.py` + `test_action_grants`, `test_managed_directives`, `test_prompt_field_audit`, `test_evol018_prompt_audit`, `test_expression_isolation_followup`, `test_p0_prompts_core`, `test_direct_chat`, `test_direct_chat_handlers` | **925 passed, 5 failed** (95 s) |
| Base-identical check for those 5 on detached `33c3bff53` worktree | **5 failed, 1 warning** — same 5 node IDs |

The 5 failures are exactly the pre-existing set documented in
`plans/reports/release-2.58.298-assembly.md` §8 and reproduce identically on the
untouched production base:

- `test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`
- `test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute`
- `test_shop_union_grants.py::test_union_emergency_stop_blocks_effect_and_refunds`
- `test_shop_union_grants.py::test_union_revoked_grant_blocks_effect_and_refunds`
- `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface`
  (`direct.base.synthesizer`)

No new failure, no base-passing test broken.

### Money / security scenarios covered by the 39 candidate tests

- Two real SQLite connections racing a stale bid:
  `test_two_real_connections_racing_a_stale_bid` (one held claim, one
  replacement), `test_replacement_rows_are_exactly_once_per_order_and_resource`.
- Credit/refund exactly once and only after the effect:
  `test_replacement_swap_credits_once_and_refunds_only_after_effect`,
  `test_fail_order_after_displacement_refund_is_idempotent`,
  `test_failed_new_order_restores_old_claim_without_refund`.
- Protected claims: `test_admin_seizure_replaces_paid_claim_but_never_protected`,
  `test_admin_seizure_cannot_displace_protected_claim`,
  `test_admin_execute_cannot_displace_protected_claim`,
  `test_old_v58_quote_without_claim_terms_still_cannot_bypass_protected`.
- Admin seizure of a normal paid claim is allowed:
  `test_admin_seizure_replaces_paid_claim_but_never_protected`.
- Stale web price refused before money:
  `test_stale_confirm_is_refused_before_any_order_or_money`,
  `test_web_tiered_quote_uses_selected_duration_and_precheckout`,
  `test_invoice_and_precheckout_refuse_stale_bid_without_charge`.
- Free/admin paths: `test_zero_price_replacement_is_free_and_creates_no_refund`,
  `test_free_replacement_creates_no_fictional_financial_event`.
- No test-flag bypass: the protected/admin and free paths above run through the
  production entrypoints (`shop_service`/`shop_execution`/panel/web), not a
  test-only switch.

## Static checks

| Check | Result |
|---|---|
| `python -m compileall -q bot.py manage.py config services handlers web tests tools` | exit 0 |
| `node --check web/app.js` | exit 0 |
| `python -m tests.routes_contract --check` | `CHECK OK` for `routes_contract.json` and `shop_routes_contract.json`, exit 0 |
| `git diff --check` (working tree) | exit 0 |
| `git diff --check 33c3bff53..HEAD -- ':!plans/**'` | exit 0 |
| `git diff --check 33c3bff53..HEAD` | one inherited nit only: `plans/features/shop-auction-01/evidence/review-r1.md:204: new blank line at EOF` — approved B input evidence, not code |

## Preservation audit

- Changed-file set vs base contains no `media/**`, no `config/prompts*`, no
  `config/api_keys*`, and **no `config/settings.py` change**.
- Settings added: only the three declared auction keys
  `shop.auction.enabled` / `shop.auction.factor_millis` /
  `shop.auction.products` (default ON per PET_PROJECT); A adds no settings.
  Registry pin moves 700 → 703 and delta 299 → 302 accordingly.
- Prompt file-count pin: 366 → 368 (`services/shop_claims.py`,
  `services/shop_auction.py` added, no prompt constants); `test_evol018_prompt_audit`
  and `docs/prompt-versioning-contract.md` updated consistently and pass.
- v58 tables (`shop_panel_drafts`, `shop_votes`, `action_grants`,
  `action_directives`, `image_credit_lots`, `shop_avatar_sessions`,
  `shop_orders`) remain present after the v59 upgrade (above).
- No new quota/truncation/instruction cap introduced; auction price is
  multiplicative (`factor_millis`, > 1000) and never below the catalog tariff.

## Remaining step (not done here)

1. Merge PANEL-ACTIVE-CANCEL-01 r5 on this same `release-2-58-299` worktree
   after its review approval, re-resolving against this intermediate tree and
   re-running this matrix plus the panel-cancel targeted tests.
2. Only then bump `APP_VERSION`/version pins to 2.58.299 and write the final
   release evidence.
3. Candidate is frozen here at `3d6c3d0cf` / tree `5c12c9bcd`; no push, no
   deploy.

INTERMEDIATE: panel r5 pending, no version bump, no push/no deploy.
