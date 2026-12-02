# SHOP-AUCTION-01 (Wave 2 B) — implementation evidence

Status: **candidate built, independent review pending.** No push, no deploy,
no production/SSH access, no real Stars. Worktree:
`…\worktrees\c742e4de9e92c489\SHOP-AUCTION-01-a1fad2709358-cd5b90db`,
branch `shop-auction-01`.

- Base: `fb6b47c0cc62fa09f3d37ddb9e2d83b5e08cb3b1` (approved
  SHOP-CONFLICT-MODEL-01 A, schema v59) — same commit as this worktree's base.
- Product-code candidate: `24ffc26f5ac461d3347fd357a19fa8734a472719`
  (tree `458833803eea2d1375591aa8dec006ea7fc1b27b`).
- This evidence file is committed as a docs-only follow-up on top of it; the
  exact final HEAD/tree are frozen in the Builder handoff reply (no later
  product-code edits).
- No new migration, no `ALTER TABLE`, no DDL change. v59 (A) is consumed as is;
  calendar (C) and dynamic panel history (Wave 3) are untouched.

## Changed files

```
services/shop_auction.py            (NEW: price/settings/swap-plan/replacement lifecycle)
services/shop_store.py              (replacement DAO on the ONE existing connection,
                                     release_expired_claims, clear_release_reason)
services/shop_service.py            (claim insert/swap inside store.atomic for
                                     paid + free/admin, stale-confirm refusal)
services/shop_claims.py             (multi-holder resolve/view/guard R1-F1/F2,
                                     frozen required price check, tier snapshot)
services/shop_catalog.py            (auction price as the offer price, replace
                                     terms with required/factor/tier, freshness)
services/shop_context.py            (duration/admin-aware conflict view with the
                                     server-computed replacement price)
services/shop_execution.py          (claim check before effect, settlement,
                                     restore/release on failure, reconciliation)
services/shop_personality_effect.py (supersede a displaced directive + overlay)
services/shop_avatar_effect.py      (baseline inheritance, SUPERSEDED, expected
                                     displaced photo, RESTORE_ATTENTION path)
services/shop_panel.py              (bid card, confirm button carries price)
handlers/shop_panel.py              (callback re-validates live price/offer)
web/api/shop.py                     (conflict/bid payload, auction settings,
                                     replacement history + admin seizure audit)
services/param_catalog.py           (3 declared auction keys, default ON)
services/config_cache.py            (factory defaults ON: 2000 millis, [personality, avatar])
bot.py                              (allow_replacement + catalog + supersede hook
                                     + shop store for the avatar replacement)
docs/prompt-versioning-contract.md  (audited file count 367 -> 368, no prompt const)
plans/docs/param-registry-round1025.*, tests/fixtures/round1025/*  (703/302)
tests/fixtures/shop_routes_contract.json (one new admin route)
tests/test_shop_auction.py          (NEW: 17 tests)
tests/test_shop_claims_conflict.py  (A's obsolete "required != tariff is refused"
                                     assertion replaced by the B contract: sold at
                                     required; missing required still refused;
                                     held_claim helper gains bid_source)
tests/test_evol018_prompt_audit.py, tests/test_round1025_f8_registry.py (pins)
```

No JS file was touched, so `node --check` is not applicable (no `*.js` diff).

## Price formula (integer millis, no float money, no cap)

```
required = 0                                            admin/owner seizure
         = tier_price(duration)                         self replacement
         = tier_price(duration)                         active bid == 0
         = max(tier_price, ceil(bid * factor_millis/1000))  otherwise
```

Examples proven by `test_price_formula_table` (tier 50, 2.0×):
`50 -> 100 -> 200 -> 400`; tariff floor `tier 500 / bid 100 -> 500`;
`ceil(101*1500/1000)=152`; `tier 0 / bid 0 -> 0`; admin -> 0.

Settings: `shop.auction.enabled` (default **True**),
`shop.auction.factor_millis` (default **2000**, below 1001 falls back to the
factory 2.0× — safe, never an undercharge), `shop.auction.products`
(default `["personality","avatar"]`). Declared in `param_catalog`/`SHOP_SETTING_KEYS`
and exposed read-only in the catalog payload + writable through
`POST /api/shop/admin/settings/auction` (admin ACL). No instruction/token quota,
no hidden price/bid count cap.

## Swap + money (same transaction, exactly once)

`ShopPaymentService.handle_successful_payment` (CREDITED branch) now runs, inside
the existing `store.atomic()` `BEGIN IMMEDIATE`:

1. `_assert_order_claims` (holder/revision/bid + recomputed frozen price);
2. `_swap_claims_for_order`: release the displaced row with CAS
   (`rowcount == 1` or abort), insert the new `held` claim, insert the
   `shop_replacements` token (`UNIQUE(new_order_id, resource_key)` and
   `UNIQUE(replaced_order_id, resource_key)`);
3. existing `verify_successful_payment` + `mark_paid`.

A stale/holder-changed bid raises and the existing confirmed-unmatched path
writes one durable late-payment fact + one full refund; no effect, no second
credit. Free/admin (`authorize_free`) uses the same swap inside `atomic()`.

Expired `held/pending` rows are released first (`release_expired_claims`):
the partial unique index ignores `active_until`, so an expired row would
otherwise permanently block a new exclusive holder. Natural expiry never
refunds (owner §18).

Refund ordering: **no refund in the payment transaction**. The displaced refund
is queued by the effect worker only after the new effect is applied
(`swapped -> applied`). Failure before application restores the old claim from
`snapshot_json` and never refunds the old buyer.

## Proofs (real runs)

`tests/test_shop_auction.py` — **17 passed**.

1. **Two real SQLite connections racing a stale bid**
   (`test_two_real_connections_racing_a_stale_bid`): DB v59 via
   `DatabaseService.initialize()`, three independent `SQLiteShopStore`
   connections; two threads pay two quotes that both expect holder A at 200 ★.
   Result: exactly one `held` claim, one `swapped` replacement, exactly one
   `payment_credit`, the loser gets `late_payment` + exactly one
   `requires_refund` row, `awaiting_payment` (never activated). No silent
   upcharge.
2. **Refund only after effect**
   (`test_replacement_swap_credits_once_and_refunds_only_after_effect`):
   after payment the displaced buyer has **0** `requires_refund` rows and is
   not `refund_pending`; after `_on_effect_applied` the replacement is
   `applied`, `refund_queued=1`, the old order is `refund_pending` with one
   full-amount outbox row; a second settle + reconciliation adds no second
   refund/credit.
3. **Failure restore**
   (`test_failed_new_order_restores_old_claim_without_refund`): after the swap,
   `_fail_order(new)` restores the old claim to `held` (same bid), replacement
   `restored`, old order still `PAID` with no refund row, new order `failed`
   with exactly one refund; replay adds none.
4. **Restart/idempotency**: settlement is CAS (`swapped -> applied`) and the
   ledger/outbox key is shared with the failure path
   (`shop-exec-refund:<order>:<charge>`), so a crash between payment and effect
   is retried by `reconcile_replacements` (same maintenance loop, no new
   scheduler) without a second charge/refund. Payment atomicity itself is the
   pre-existing v59 single-connection proof (A's suite).
5. **Protected** (`test_admin_seizure_replaces_paid_claim_but_never_protected`):
   admin seizure of a normal paid claim works (price 0, `bid_source=admin`,
   `kind=admin`, displaced full refund); a protected `pending` vote on the same
   resource refuses the admin run (`OfferUnavailable`) and the pending/protected
   row is intact.
6. **Multi-claim R1-F1/F2**
   (`test_multi_claim_scans_protected_and_all_shared_holders`): a self-held
   personality no longer short-circuits before a different shared behavior rule
   (denied), protected is scanned first (protected reason), shared claims are
   compared across *all* live holders (two equal -> compatible; one different ->
   exclusive), and two distinct exclusive resources are refused rather than
   silently covered by one frozen agreement.
7. **Free/zero** (`test_zero_price_replacement_is_free_and_creates_no_refund`,
   `test_free_replacement_creates_no_fictional_financial_event`): 0 ★ + 0 bid
   replaces after confirmation, `bid_source=zero`, no ledger entry, no refund.
8. **Vote lifecycle untouched**
   (`test_vote_purchase_never_creates_a_held_claim`): a `personality_vote`
   payment creates no `held` claim; the vote lifecycle keeps owning `pending`.
9. **Stale confirm**
   (`test_stale_confirm_is_refused_before_any_order_or_money`): a confirm that
   carried 200 ★ is refused with `OfferChanged` after the holder changed; no
   order for the buyer, no charge. The panel serializes the displayed price in
   the callback (`sp:c:<token>:<price>`), and the handler compares it with the
   freshly computed offer before calling `start_purchase`, which re-checks the
   live holder/bid/price again.
10. **Panel/web read model**
    (`test_panel_product_card_shows_holder_bid_and_replacement_price`,
    `test_web_payload_exposes_conflict_and_auction_settings`): card shows the
    current holder, current bid, computed replacement price; protected state
    renders as a vote; confirm callback price parses; web `conflict` payload,
    `auction` settings and replacement history (`admin_seizure`, refund flags)
    are present.
11. **Avatar baseline (owner §20)**: `build_session_from_quote`/
    `AvatarPurchaseService.prepare` copy the displaced session's **true**
    baseline (never the temp avatar), create the replacement session under a
    per-order slot key so opening the form does not terminate the old purchase,
    accept the displaced applied photo as the expected current photo, and go to
    `RESTORE_ATTENTION(baseline_missing)` at expiry when that baseline is gone.
    Existing avatar suite: 44 passed.

## Tests run (real numbers)

- New `tests/test_shop_auction.py` — **17 passed**.
- `tests/test_shop_claims_conflict.py` — **18 passed** (A's seam kept; one
  obsolete price assertion updated to the B contract with the missing-price
  refusal retained).
- Broad shop suite (22 `test_shop*.py` files) — **575 passed, 4 failed**.
- Combined shop + prompt-audit + database + config_cache + routes barriers —
  **772 passed, 4 failed** (same 4).
- `tests/test_database.py tests/test_config_cache.py tests/test_bot_main_flow.py
  tests/test_shop_release_258297.py tests/test_shop_release_258298.py` — 134 passed.
- `tests/test_evol018_prompt_audit.py` — 11 passed (file pin 367 -> 368; no
  prompt constants added by `shop_auction.py`).
- Param registry: `python tools/gen_param_registry_round1025.py --check` ->
  `CHECK OK: реестр 703 == REGISTRY ...` (delta 411 -> 703 = 302).
- `python -m tests.routes_contract --check` -> both manifests OK.
- `python -m compileall -q services handlers web bot.py …` -> exit 0.
- `git diff --check` -> exit 0.
- No JS changed (`node --check` not applicable).

### The 4 failures are base-identical (proven)

A throwaway detached worktree at base `fb6b47c0c`
(`…\SHOP-AUCTION-01-a1fad2709358-59f2f037`, created with `git worktree add`)
fails the same 4 tests with unchanged frozen test time (`grant_expired`,
NOW=2026-12-02):

`test_shop_durable::test_shop_moderation_grant_union_with_real_action_grants`,
`test_shop_union_grants::{test_union_real_grants_issue_consume_and_execute,
test_union_emergency_stop_blocks_effect_and_refunds,
test_union_revoked_grant_blocks_effect_and_refunds}`.

Unrelated pre-existing failures also reproduced on base (not touched by this
candidate): `test_cfg03_param_audit` consumer snippets, `test_ia_inventory_round1025`
orphan-tab parse, `test_frontend_tab_mapping` JS mirror. New tests/counters do
not increase that set.

## Known non-blocking items

1. **Vote/moderation pending claims** are still created by the vote lifecycle
   (not in this lane). The payment path deliberately skips them so it cannot
   fabricate a displacing holder; the model classifies/protects pending rows.
2. **Live Telegram check** of a real outbid was not run: this builder task has
   no authorized live target and the contract is fully covered by controlled
   fixtures (real SQLite connections, real services). No real Stars were used.
3. **Task plans that own two different exclusive resources** are refused
   (`not_biddable`) because one frozen `terms["replace"]` agreement covers one
   resource; they must be purchased as independent claims. Documented in the
   test and in `resolve_conflict`.
4. **Restore impossible** (resource re-taken by a third holder) marks the
   replacement `failed` with a warning and does **not** auto-refund the still
   running old service; a manual refund/attention decision is safer than
   refunding a live effect. This is the only deliberate deviation from the
   design's parenthetical and is recorded for review.
5. **`_on_effect_applied` runs for a `pending:` (vote) result** too; with no
   claim row for vote products it is a no-op. A displacing task plan settles
   before its pending delivery; out of default auction scope.

## Explicitly out of scope / unchanged

Calendar (C), dynamic panel history (Wave 3), A's v59 DDL, `shop_task_plan.py`,
`managed_directives.py`, prompt/media/prices. No push, no deploy, no
production/SSH, no real Stars.

## Cleanup

The temporary detached base-verification worktree
(`…\SHOP-AUCTION-01-a1fad2709358-59f2f037`, base `fb6b47c0c`) was clean and was
removed with `git worktree remove` (no `--force`, no branch deleted); its only
purpose was the base-identical failure proof recorded above. No temp DB copies,
no production files, no other worktrees created or removed.
