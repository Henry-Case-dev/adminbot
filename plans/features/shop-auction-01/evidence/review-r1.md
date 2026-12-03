# SHOP-AUCTION-01 (Wave 2 B) - independent review R1

Status: **NEEDS_FIXES** (one blocking price defect on the web/Mini App path; the
Telegram/panel path is correct). Read-only product review; this file is the only
change. No push, no deploy, no SSH, no real Stars.

## Exact identity (verified in the review worktree)

- Worktree: `...\worktrees\c742e4de9e92c489\SHOP-AUCTION-01-a1fad2709358-cd5b90db`,
  branch `shop-auction-01`, clean before this file.
- Base: `fb6b47c0cc62fa09f3d37ddb9e2d83b5e08cb3b1` (approved SHOP-CONFLICT-MODEL-01 A,
  schema v59). Confirmed ancestor of both the product candidate and HEAD.
- Product-code candidate: `24ffc26f5ac461d3347fd357a19fa8734a472719`,
  tree `458833803eea2d1375591aa8dec006ea7fc1b27b` (27 files, +3573/-239 vs base).
- Final HEAD: `c9958761a6c8da014d0d0f442f32c979de221bab`,
  tree `fcb15c2315d715af5476861ed71d139882bf39cf`.
  `git diff --stat 24ffc26f5 HEAD` = `plans/features/shop-auction-01/evidence/implementation.md`
  only (13 insertions, 2 deletions) - docs-only, as declared.
- Schema: no `services/database.py` change, no DDL change in `services/shop_claims.py`;
  v59 claim/replacement tables and partial unique index are consumed from A unchanged.

## Verdict summary

Price, claim swap atomicity, refund ordering, restore, protected claims, admin
seizure, natural expiry and the Telegram panel callback are implemented correctly
and were reproduced. One in-scope money/price defect remains on the web path for
**tiered** products (B1): the web quote/card compute the replacement price from the
default tier instead of the selected term, and the pre-checkout then refuses the
invoice. Telegram/panel uses the selected duration and is correct. B2-B9 are
non-blocking findings recorded for the backlog / next iteration.

## Independently reproduced evidence

### Tests and static checks (this worktree, `py -3.12`)

| Check | Result |
|---|---|
| `tests/test_shop_auction.py` | 17 passed |
| `tests/test_shop_claims_conflict.py` | 18 passed |
| 23 `test_shop*.py` (all except the two release pins) | 566 passed, 4 failed |
| all 25 `test_shop*.py` (580 collected) | 576 passed, 4 failed |
| `tests/test_database.py` | 98 passed |
| `tests/test_evol018_prompt_audit.py tests/test_round1025_f8_registry.py` | 40 passed |
| `python tools/gen_param_registry_round1025.py --check` | `CHECK OK: 703 == REGISTRY` |
| `python -m tests.routes_contract --check` | both manifests OK |
| `python -m compileall -q services handlers web bot.py` | exit 0 |
| `git diff --check fb6b47c0 24ffc26f5` | exit 0 |
| JS/CSS/HTML diff | none (`node --check` not applicable) |

The 4 failures are the declared ones and are **base-identical**: I created a
temporary detached worktree at `fb6b47c0` under `WorkspaceData/worktrees/`, ran the
same 4 tests (4 failed, 2 passed), and removed it with `git worktree remove`
(no `--force`, no branch deleted). Cause is the frozen `NOW`/grant expiry fixture
(`grant_unavailable`), unrelated to claims/auction. No new failure was introduced.

Note on the evidence count: `implementation.md` says "22 shop files, 575 passed,
4 failed". The tree has 25 `test_shop*.py` / 580 collected; the honest numbers are
576/4 (25 files) or 566/4 (23 non-release files). The failure set is identical.

### Independent behavioural probes (scratch scripts, not committed)

1. **Two real connections race a stale bid** (test) - one held claim, one
   `swapped` replacement, one `payment_credit`, loser `late_payment` + one full
   refund row, status `awaiting_payment`. Confirmed the swap runs on the single
   `SQLiteShopStore` connection inside `store.atomic()` (`BEGIN IMMEDIATE`); no
   second connection and no partial commit (`_write()` nests into the open tx).
2. **Refund only after effect** (test + probe) - before settlement the displaced
   order has 0 `requires_refund` rows; after `_on_effect_applied` exactly one full
   outbox row and `refund_pending`; replay and a second reconciliation add none.
3. **Restart between payment and effect** (probe): a `swapped` row aged past the
   120 s cutoff with the new order `delivered` -> `reconcile_replacements` marks
   `applied`, queues exactly one old refund, second sweep no-op. With the new order
   still unpaid -> stays `swapped`, no refund, winner keeps the claim (normal
   worker path).
4. **Failure restore** (test + probe): after the swap, `_fail_order(new)` restores
   the old claim from `snapshot_json` (same bid), old order remains `PAID` with no
   refund row, new order `failed` with exactly one refund; replay adds none.
5. **Restore impossible** (probe): a third holder takes the resource after the
   swap; `_fail_order(new)` records `failed/restore_impossible`, third claim
   intact, new order refunded once, old buyer **not** refunded (still `PAID`) -
   the declared deviation is real and does not lose money.
6. **Natural expiry resets the price** (probe): an expired held claim is released
   `expired`, the new purchase is inserted at the tariff (no escalation), no
   replacement row, no refund.
7. **Protected / admin** (test + live-port probe): a protected/pending claim
   blocks admin and paid bids; admin seizure of a normal paid claim is price 0,
   `bid_source=admin`, `kind=admin`, displaced refund required.
8. **Live read path R1-F1/F2** (probe on `ClaimContextPort.conflict_for`):
   a self-held personality plus a protected pending rule on another resource ->
   `blocked/protected_claim`; two equal shared holders -> `compatible`; equal +
   different -> `exclusive`, not biddable. The `resolve_conflict` unit tests and
   the live port agree on the read side.

## Blocking findings

### B1 (blocking, price - web/Mini App tiered products)

- Expected: replacement price `max(tier_price(selected_duration),
  ceil(active_bid*factor/1000))`; the web, Mini App and Telegram must use the same
  server price for the same confirmed term (owner 14, 16, 22).
- Actual: the web checkout builds the `ConflictView` from a quote-less draft
  (`web/api/shop.py::_provider_context(service, draft)` ->
  `ShopContextProvider.context_for_order` -> `conflict_for(duration_seconds=None)`),
  and `_catalog_conflict` also omits the duration. `ShopCatalog.evaluate` then
  sells at `conflict.required_xtr` computed for the **default** tier, and the
  frozen `terms["replace"]["tier_price_xtr"/"required_xtr"]` carry that default
  tier. `freeze_quote(duration_seconds=selected)` does not recompute it.
- Reproduction (scratch): personality tiers 1h=50, 6h=150; live holder bid 0;
  web-like context (no duration) + `freeze_quote(21600)` -> `actual_price_xtr=50`
  (expected 150). Invoice = 50. `handle_pre_checkout` rebuilds the context from
  the order quote (6h -> required 150) and rejects with `ReplaceStale`
  (`approved=False`). Correct panel quote for the same state is 150.
- Impact: for a configured-tier personality or avatar, the web card/invoice
  advertises the wrong replacement price and the purchase can never complete
  (pre-checkout refuses). No Stars are lost (Telegram does not charge after a
  failed pre-checkout) and Telegram/panel is correct, but this is an in-scope
  pricing/functional defect and a regression from the previous clean
  `SLOT_OCCUPIED` refusal.
- Fix direction: pass the requested `duration_seconds` when building the web
  conflict/context (and use the same duration for the storefront card), so the
  offer, the invoice and the pre-checkout agree.

## Non-blocking findings

- **B2 (robustness)** - if the winning replacement settles (queues the old
  refund) before the displaced order's execution job runs, `_fail_order` calls
  `start_execution` on an order whose `financial_state` is already
  `refund_pending` and raises `PaymentStateError(authorization_missing)`.
  `_run_job` records `execution_error` and `_fail_order_safe` logs a warning;
  the refund is already durable and the outbox worker moves the order
  `PAID -> REFUNDED`, so money is safe, but the job is noisy and the order stays
  `PAID` until the refund confirms. Repro: pay D, pay N, settle N, then
  `_fail_order(D)`.
- **B3 (latent write path vs R1-F2)** - `build_swap_plan` requires a `replace`
  agreement for *any* live claim on a claimed resource, so a second **equal
  shared** claim (which the live read path correctly classifies `compatible`)
  is refused at payment with `ClaimConflict(holder_present)`. Reachable only if
  a task plan carries `claims`; the web drops `plan`
  (`normalize_product_payload`) and `shop_task_plan.py` emits no claims today,
  so it is latent. Also `resolve_conflict` (where R1-F1/F2 were changed) is not
  called by production code; the live read path is independently correct, but
  the evidence wording overstates the write path.
- **B4 (production hygiene)** - `AvatarPurchaseService.prepare` calls
  `_inherited_baseline` once with `order_id="pending"` before the draft and again
  with the real order id; the first call persists an orphan baseline asset
  (`avatar:baseline:pending`) whose value is discarded (and is not cleaned on
  the failure path). One orphan image per avatar replacement preview.
- **B5 (base defect, not introduced by B)** - `ShopCatalog.build_quote`'s
  `except shop_claims.ShopClaimError` block calls `logger.warning`, but
  `shop_catalog.py` defines no `logger`, so a claim-mapping rejection raises
  `NameError` instead of `OfferUnavailable`. Present on `fb6b47c0`; B's frozen
  claims path relies on this handler.
- **B6 (declared deviations, checked)** - vote/moderation pending claims are not
  created by any code in this tree (the vote lifecycle is outside this branch),
  so "a running vote blocks bidding" is structural (the read/decision path) and
  tested with an injected row; the declared gap is genuine. The live Telegram
  outbid check was not run (this candidate is not deployed; deploy/SSH/real
  Stars are outside this review) - a genuine gap, not a pass.
- **B7 (minor)** - `AuctionUpdateRequest.factor_millis` has `le=1_000_000`
  (1000x). It is an input bound on the coefficient, not a per-buyer price or bid
  cap, but it is an undeclared ceiling relative to the design ("must be > 1000").
- **B8 (UI text)** - the preview/card promise "prev buyer gets a full Stars
  refund" for every biddable displacement, including free/zero/admin displaced
  claims where no refund exists. Owner 16 asks for the applicable refund rule;
  the text is inaccurate for those cases.
- **B9 (residual race, design-accepted)** - a displaced personality effect that
  already passed `_claim_held` but has not yet written its overlay can write it
  after the new holder's overlay (last-writer-wins); the new buyer's effect is
  not re-applied. The approved design accepts last-writer-wins and the claim
  check narrows the window; noted as a residual risk, not a proven test failure.

## What was verified as correct

- Integer price table (50->100->200->400, tariff floor, `ceil(101*1500/1000)=152`,
  self replacement = tariff, bid 0 = tariff, free 0/0 = 0, admin = 0), factor
  millis, no float money, no price/bid-count cap in the formula.
- Settings: exactly the 3 declared keys, factory default ON (enabled True,
  factor 2000, `["personality","avatar"]`), invalid factor falls back to 2000
  (never undercharges), owner value preserved in the settings store.
- Claim release + new held claim + replacement token + payment credit +
  `mark_paid` in one `store.atomic()` on the one `SQLiteShopStore` connection;
  a stale/foreign bid raises before the effect and the existing
  confirmed-unmatched path writes one full refund and never activates.
- Displaced refund queued only after the effect, exactly once (shared ledger
  idempotency key `shop-exec-refund:<order>:<charge>` with the failure path),
  replay/restart idempotent.
- Failure restore from snapshot, old buyer not refunded, new refund once;
  restore-impossible marks `failed` with attention as declared.
- Protected claims (including admin) blocked; admin seizure of a normal paid
  claim is allowed, price 0, audited, refund required; vote purchases create no
  held claim.
- Panel card (holder, current bid, computed replacement price, protected vote
  text), confirm callback carries the displayed price, handler and
  `start_purchase` re-validate the live holder/bid/price; no foreign token.
- No new migration/DDL, no calendar/Wave-3 scope, no instruction/token quota.

## Limits of this review

No live Telegram outbid was run: the candidate is not deployed and this review
is forbidden to deploy, SSH or use real Stars. The web defect was reproduced on
controlled fixtures with the real services and a real SQLite database. All
scratch files were created under the approved temp root and are not part of the
candidate; the temporary base worktree was removed.

