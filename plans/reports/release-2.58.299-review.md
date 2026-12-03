# Release 2.58.299 ? independent release review

Status: **NEEDS_FIXES** (1 blocking finding: 2 new test failures).
Read-only product review; no product/test edits, no push, no deploy, no SSH,
no real Stars.

## 1. Candidate identity (verified directly)

| Item | Value |
|---|---|
| Review worktree | `...\worktrees\c742e4de9e92c489\RELEASE-2-58-299-82337f3481eb-cf911718` |
| Branch | `release-2-58-299` |
| Product candidate | `fd0e8465a9ef738fee97a909a9187e3b9797e593` |
| Candidate tree | `62210e374f82ccde57dd205192678e2047cff017` |
| Base (production 2.58.298) | `33c3bff536fa560e5c22d3148d83e8ee4bdc23a9` |
| Base tree | `22b72a574722b18e9601bd8f7193307ccd04e651` |
| Evidence HEAD | `e71a57d2282479ff2538c7725217464f6af5e851` |
| HEAD delta vs candidate | docs-only: `plans/reports/release-2.58.299-assembly.md` (1 file, +193) |

Merge train is a real 3-way merge sequence, each input is an ancestor of the
candidate:

- `aba14c517` = 2.58.298 base + A `fb6b47c0`
- `3d6c3d0cf` = `aba14c517` + B `acefe132`
- `4eb621e95` = `3d6c3d0cf` + docs only
- `fc8cb0c47` = `4eb621e95` + panel r5 product `7569c092`
- `36ce77b74` = `fc8cb0c47` + panel r5 review evidence `4f6fa8bf`
- `fd0e8465a` = `36ce77b74` + version bump

No conflict markers anywhere in the tree. No files deleted or renamed
(`--diff-filter=D/R` empty).

## 2. Behaviour covered by the candidate (traced, not just prose)

- **Integration seams present in the auto-merged files:**
  - `handlers/shop_panel.py`: intake path untouched, stale-price confirm guard
    (`price_xtr` in callback, server re-read), `_handle_stop_active_session`,
    live-effect order-id cancel, private surface refresh, `_send_private`
    returns `Message|None` (truthiness safe).
  - `services/shop_execution.py`: `outcome_unknown`/`delivery_unknown` ?
    `refund_attention` independent of `stop_on_failure`; `_claim_held` before
    effect; `_on_effect_applied` + `_settle_replacements`; post-effect
    `_terminal_after_effect`/`_fenced_result`/`_cancel_orphan_effect` with
    honest ACTION REQUIRED; bounded `reconcile_replacements`.
  - `services/shop_service.py`: `assert_order_claims` before invoice,
    pre-checkout and inside the payment `BEGIN IMMEDIATE`; claim swap in the
    same transaction as credit+`mark_paid`; composable checkout preflights.
  - `services/shop_personality_effect.py`: `list_by_order` order-id lookup,
    post-apply/post-checkpoint fencing, overlay clear by order id, honest
    failed-clear result, `supersede_replaced`.
  - `services/shop_task_effect.py`: frozen `terms["plan"]` reuse, order-id
    lookup, pre/post-create/post-checkpoint fencing, `session_live`.
  - `services/managed_directives.py`: `outcome_unknown` preserved +
    `list_by_order` (WHERE order_id, newest-first, optional limit).
  - `bot.py`: claim/conflict ports wired, personality/task `cancel=` seams
    registered, `order_reader`, `supersede_handler`, avatar `shop_store`.
  - `services/shop_claims.py` / `shop_auction.py` / `shop_store.py`: single
    connection claim/replacement DAO, CAS transitions, partial unique index,
    deterministic replacement id, snapshot restore.
  - `web/api/shop.py`: `/checkout` builds the context with the **selected**
    duration (`context_for_offer(..., duration_seconds=...)`), conflict/auction
    payloads, admin auction settings.

- **Migration v59:** additive only. `_SCHEMA_VERSION_SHOP_PANEL_DRAFTS`
  stays 58; `_SCHEMA_VERSION_SHOP_CLAIMS = 59`; DDL lives in
  `services.shop_claims`; no other DDL added (`CREATE TABLE` additions = 2,
  both v59).

## 3. Independent evidence (all run on the exact candidate tree)

### Test matrix

| Set | Result |
|---|---|
| `test_shop_claims_conflict.py` + `test_shop_auction.py` | **39 passed** (18+21) |
| `test_shop_panel.py` + `test_shop_personality_task_effects.py` + `test_managed_directives.py` | **131 passed** (42+48+41) |
| Combined targeted (focused + panel lifecycle 58 + adaptive votes + natural purchase + task delivery + release_258298 + version pins) | **334 passed** |
| Broad set (same selection as 2.58.298) | **946 passed, 5 failed** |
| The same 5 node IDs on a detached `33c3bff53` worktree | **5 failed, same node IDs** |
| Version-pin / registry / aliases / prompt-versioning / soul1 | **210 passed** |
| `test_database` + `test_config_cache` + `test_bot_main_flow` + `test_shop_release_258297` | **132 passed** |

The 5 base-identical failures reproduced exactly:

- `test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`
- `test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute`
- `test_shop_union_grants.py::test_union_emergency_stop_blocks_effect_and_refunds`
- `test_shop_union_grants.py::test_union_revoked_grant_blocks_effect_and_refunds`
- `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface`

### Independent boundary probes I ran

1. **Real v58 database upgrade.** Created a DB with the *base* checkout code
   (`33c3bff53`): `user_version=58`, v52..v58 migration rows exactly 1 each,
   no v59 tables. Opened the same file with the candidate `DatabaseService`:
   `user_version=59`; `shop_service_claims`/`shop_replacements` created;
   v52..v58 tables and `schema_migrations v58` intact; a second
   `initialize()` kept `schema_migrations v59 = 1` (no-op). Index SQL is the
   real partial index:
   `CREATE UNIQUE INDEX idx_shop_claim_exclusive_holder ON
   shop_service_claims(resource_key) WHERE mode = 'exclusive' AND state IN
   ('pending','held')`.
2. **Claim arbiter boundary (real store):** second live exclusive claim is
   rejected with `ExclusiveClaimHeld`; after a CAS release the new holder is
   accepted; two `shared` rows coexist; an expired `held` row still blocks a
   new exclusive insert until `release_expired_claims` runs, then the insert
   succeeds. This independently confirms the race arbiter and the expiry
   release path.

### Static/contract checks

- `python -m compileall -q bot.py manage.py config services handlers web tests tools` ? exit 0
- `node --check web/app.js` ? exit 0
- `python -m tests.routes_contract --check` ? `CHECK OK` for both fixtures
- `git diff --check 33c3bff53..HEAD -- . ':!plans/**'` ? exit 0
- Whole-diff check ? only the inherited approved B evidence trailing blank line at EOF

## 4. Version / preservation

- Version bump commit `fd0e8465a` is exactly **5 files / 9 occurrences**:
  `config/settings.py` 1, `param-registry-round1025.meta.md` 1,
  `test_q07_field_stats.py` 3, `ui_mod_acl_m4b2_status_e2e.py` 3,
  `ui_mod_acl_m4b3_status_e2e.py` 1.
- `config/settings.py`: byte-identical to base except the `APP_VERSION` line
  (line 3623; the 78,860-byte comment tail is identical).
- Changed-file set vs base contains **no** `media/**`, no prompt-content
  changes, no `config/api_keys*`.
- Only the 3 declared auction keys were added:
  `shop.auction.enabled` / `.factor_millis` / `.products` (default ON).
  Catalogue `REGISTRY` 700?703, delta 299?302; artifacts/TSV/meta/screen-map/
  fixtures were regenerated consistently, and the f8 registry test was updated.
- v58 schema constant unchanged; no other DDL; no test removed.

## 5. BLOCKING finding

### REL-299-BLK-01 ? two new test failures introduced by the registry pin change

The release changes the parameter registry from 700/299 to 703/302 (a declared
part of the candidate). Two unchanged tests still hard-code the old pins and
therefore **pass on base `33c3bff53` and fail on the candidate**:

1. `tests/test_mca19_block_f_round1043.py::test_screen_map_and_registry_artifacts_regenerated`
   - `tests/test_mca19_block_f_round1043.py:146`
   - Expected: `"700" in meta and "411" in meta and "299" in meta`
   - Actual candidate meta: 703 / 411 / 302 ? assertion fails on `700`/`299`.
   - Base: **passed**.
2. `tests/test_mca10b_random_applications_block_d_round1041.py::test_blockE_f8_check_green_and_baselines`
   - `tests/test_mca10b_random_applications_block_d_round1041.py:337`
   - Expected: `fx["counts"]["delta"] == 299`
   - Actual candidate fixture: 302 ? `assert 302 == 299`.
   - Base: **passed**.

Reproduction (exact candidate):

```
py -3 -m pytest -q tests/test_mca19_block_f_round1043.py::test_screen_map_and_registry_artifacts_regenerated tests/test_mca10b_random_applications_block_d_round1041.py::test_blockE_f8_check_green_and_baselines
# 2 failed
```

Base `33c3bff53` in a detached, registered temporary worktree:
`2 passed`. The two candidate-only failures are therefore genuinely new, not
base-identical. The assembly report's claim "No new failure; no base-passing
test broken" (and ?8.1) is **not true release-wide**; the Builder's broad
selection did not include these files.

Impact: the release candidate leaves a red suite outside the declared broad
selection, and two registry-consistency oracles are now stale. This is a
release-hygiene/regression block, not a product-logic defect. The repair is the
same class of update already applied to `tests/test_round1025_f8_registry.py`
and the fixtures: update the two hard-coded pins/comments to 703/302 (and keep
411/123/121/23), then rerun both files on the exact candidate.

## 6. Non-blocking observations (backlog, not veto)

1. **Evidence vs code on protected vote claims.** `plans/features/shop-auction-01/evidence/implementation.md:214`
   says vote/moderation `pending` claims are "still created by the vote
   lifecycle"; no writer exists in this codebase (`insert_claim` /
   `shop_service_claims` appear only in `shop_claims`, `shop_store`,
   `shop_service`, `shop_auction`, `shop_avatar_effect`; the vote lifecycle has
   none). The protected-claim branch is therefore exercised by synthetic rows
   only. This is not a regression vs 2.58.298 (no claims existed) and no
   current test requires vote-claim creation; record it as an evidence/backlog
   item for when the vote lane starts writing protected claims.
2. **Auction admin factor input bound.** `AuctionUpdateRequest.factor_millis`
   has Pydantic `le=1_000_000` while the endpoint says "no cap". This is an
   input sanity bound, not a revenue/feature cap; harmless, but the wording is
   imprecise.
3. **Stopped delivered session keeps its claim until natural expiry.**
   `PersonalityEffect.cancel`/`TaskEffect.cancel` clear the directive/overlay
   but do not release the `shop_service_claims` row; a delivered-then-stopped
   session therefore stays a live holder until `active_until`, and a later
   buyer sees it as an outbiddable holder. No requirement/test found that
   forbids this; flag for product backlog.
4. **Theoretical partial-schema path.** `_swap_claims_for_order` returns 0 on
   `ClaimStoreUnavailable` if `shop_replacements` is missing while
   `shop_service_claims` exists. v59 creates both in one migration, so this is
   not reachable from a normally migrated DB; no action needed now.

## 7. Verdict

**NEEDS_FIXES** ? fix `REL-299-BLK-01` (two stale registry pins), rerun the two
node IDs and the 334 targeted set on the exact corrected candidate, then
re-review.

No push, no deploy, no SSH, no real Stars were used.
