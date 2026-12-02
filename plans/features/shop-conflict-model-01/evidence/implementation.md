# SHOP-CONFLICT-MODEL-01 (Wave 1 A) — implementation evidence

Status: **candidate built, independent review pending.** No push, no deploy,
no production/SSH access. Worktree:
`…\worktrees\c742e4de9e92c489\SHOP-CONFLICT-MODEL-01-8869f2c3d59d-5896bd4e`
branch `shop-conflict-model-01`.

- Base commit: `5c3322a1358d09b0bb0f1416c2aa3b8ea52ce83e`
  (frozen product candidate of release 2.58.298, schema v58).
- Candidate code commit: `d280596ee8ae40c59c4c95097488184ff8e1f173`
  (tree `eee25727022cabec0ed77f8cbd85a99ca7a28d24`).
- Follow-up price-integrity commit: `765326e4eb1865f575dccff5f534ffe4515a7254`.
- Final candidate HEAD/tree: the evidence commit on top of the two code
  commits; exact values are in the Builder handoff reply.

Base identity check: existing release worktree
`release-2-58-298-675cd77931f8-7f133722` is at `c10844c4` which is
`5c3322a13` + one docs-only commit; `git diff --name-only 5c3322a13 c10844c4`
returns only `plans/reports/release-2.58.298-assembly.md`. Product code at the
base is identical, so that worktree was used only to prove base failures.

## Changed files (12)

```
bot.py
docs/prompt-versioning-contract.md          (audit file-count pin 366 -> 367)
services/database.py                        (v59 step + constant)
services/shop_catalog.py                    (Offer/OfferContext.conflict, evaluate, build_quote, assert_quote_scope)
services/shop_claims.py                     (new: model + DDL + guards)
services/shop_context.py                    (ClaimContextPort, conflict wiring)
services/shop_service.py                    (composite preflight, claim guard on invoice/pre-checkout/success/free)
services/shop_store.py                      (claim DAO on the ONE existing SQLite connection)
services/shop_task_effect.py                (consume frozen terms["plan"] seam)
tests/test_evol018_prompt_audit.py          (file-count pin)
tests/test_shop_claims_conflict.py          (new: 18 tests)
tests/test_shop_panel_lifecycle_58.py       (obsolete v57->v58 final-version assertion updated)
```

No change to `managed_directives.py`, `shop_task_plan.py`, `web/api/shop.py`,
`services/shop_panel.py`, prompts, media, prices, or existing v58 DDL.

## Migration v59 (additive, after v58; v58 never renumbered)

Applied verbatim from `services.shop_claims.SHOP_CLAIMS_DDL`:

```sql
CREATE TABLE IF NOT EXISTS shop_service_claims (
    resource_key     TEXT    NOT NULL,
    holder_order_id  TEXT    NOT NULL,
    holder_user_id   INTEGER NOT NULL,
    mode             TEXT    NOT NULL CHECK (mode IN ('exclusive','shared')),
    state            TEXT    NOT NULL CHECK (state IN ('pending','held','released')),
    protected        INTEGER NOT NULL DEFAULT 0,
    holder_ref       TEXT    NOT NULL DEFAULT '',
    value_json       TEXT    NOT NULL DEFAULT '{}',
    bid_xtr          INTEGER NOT NULL DEFAULT 0,
    bid_source       TEXT    NOT NULL DEFAULT 'stars',
    revision         INTEGER NOT NULL DEFAULT 1,
    active_until     INTEGER NOT NULL,
    release_reason   TEXT    NOT NULL DEFAULT '',
    created_at       INTEGER NOT NULL,
    updated_at       INTEGER NOT NULL,
    PRIMARY KEY (resource_key, holder_order_id)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_shop_claim_exclusive_holder
    ON shop_service_claims(resource_key)
    WHERE mode = 'exclusive' AND state IN ('pending','held');
CREATE INDEX IF NOT EXISTS idx_shop_claim_order
    ON shop_service_claims(holder_order_id);
CREATE INDEX IF NOT EXISTS idx_shop_claim_state_until
    ON shop_service_claims(state, active_until);

CREATE TABLE IF NOT EXISTS shop_replacements (
    replacement_id    TEXT    PRIMARY KEY,
    resource_key      TEXT    NOT NULL,
    kind              TEXT    NOT NULL CHECK (kind IN ('replace','admin')),
    new_order_id      TEXT    NOT NULL,
    new_user_id       INTEGER NOT NULL,
    new_bid_xtr       INTEGER NOT NULL,
    replaced_order_id TEXT    NOT NULL,
    replaced_user_id  INTEGER NOT NULL,
    replaced_bid_xtr  INTEGER NOT NULL,
    replaced_revision INTEGER NOT NULL,
    factor_millis     INTEGER NOT NULL DEFAULT 0,
    refund_required   INTEGER NOT NULL DEFAULT 0,
    refund_queued     INTEGER NOT NULL DEFAULT 0,
    state             TEXT    NOT NULL CHECK (state IN ('swapped','applied','restored','failed')),
    snapshot_json     TEXT    NOT NULL DEFAULT '{}',
    reason            TEXT    NOT NULL DEFAULT '',
    created_at        INTEGER NOT NULL,
    updated_at        INTEGER NOT NULL,
    UNIQUE (new_order_id, resource_key),
    UNIQUE (replaced_order_id, resource_key)
);
CREATE INDEX IF NOT EXISTS idx_shop_replacements_state
    ON shop_replacements(state, created_at);
```

The step asserts the partial index exists and is really partial (design risk
#2) and fails startup if a degraded SQLite build cannot provide it.

### Migration proof (real runs)

- Fresh DB: `PRAGMA user_version = 59`; both tables present; one
  `schema_migrations` row for 59 named `shop_claims_v59`; second
  `initialize()` leaves exactly one row (no-op).
- v58 copy (drop v59 tables + v59 book row, `user_version=58`, marker row):
  one upgrade lands on 59, marker remains, v52..v58 tables remain
  (`action_grants`, `action_directives`, `shop_votes`, `image_credit_lots`,
  `shop_avatar_sessions`, `shop_panel_drafts`, `shop_orders`), v58 still has
  exactly one book row, v59 has exactly one.
- Code-only rollback simulation: a runner restricted to steps <= 58 opens a
  v59 DB without error and leaves `user_version = 59` (no "schema ahead"
  failure; old code never reads the tables).
- Concurrency RED -> GREEN on the physical race arbiter (two real SQLite
  connections, `BEGIN IMMEDIATE`, same exclusive resource):
  - RED (table without the partial index): both inserts succeed —
    `(ok=2, failed=0, rows=2)`.
  - GREEN (exact v59 DDL): one insert wins, one raises
    `ExclusiveClaimHeld` — `(ok=1, failed=1, rows=1)`.
  The committed test `test_partial_unique_index_rejects_second_exclusive_held_claim`
  reproduces the GREEN half with two `SQLiteShopStore` instances and threads.
- One-connection requirement: within `store.atomic()`, an inserted claim is
  visible on the same connection but not to a second real connection; rollback
  leaves no row; commit makes it visible; nested success-path use shares the
  same `BEGIN IMMEDIATE` block. CAS transitions affect exactly one row and
  raise `ClaimRevisionConflict` on a stale revision.

## Conflict model

Closed resource grammar (server-owned): `personality.core:chat:<chat>`,
`avatar.photo:global`, `behavior.rule:chat:<chat>:user:<uid>:<dimension>`,
`moderation.decision:chat:<chat>:target:<uid>`, plus reserved protected
`system.stop:global` / `owner.authority:global`. Dimensions are a closed
allow-list (`answer_language`, `reply_length`, `formality`, `topic_filter`,
`address_style`).

Classification is by actual effect/scope/value, not product name:
`INDEPENDENT` (no shared resource) → `COMPATIBLE` (both shared, equal value) →
`EXCLUSIVE` (any exclusive side or shared with a different value) →
`BLOCKED` (protected/pending vote). Scoped conflicts are different resource
keys (same dimension for a different participant is independent); temporary
exclusives carry `active_until`.

| Product | Claim | Mode | Protected | Result |
|---|---|---|---|---|
| personality | `personality.core:chat:<chat>` | exclusive | no | live holder blocks / replacement seam |
| personality_vote | same core resource | exclusive | while pending | running vote blocks money |
| avatar | `avatar.photo:global` | exclusive | no | live holder blocks / replacement seam |
| moderation | `moderation.decision:chat:<chat>:target:<uid>` | exclusive | yes | never displaceable, admin included |
| task (no claims) | — | — | — | independent; two purchases of the same product do not conflict |
| task (`behavior`) | `behavior.rule:chat:…:user:<trusted uid>:<dim>` | shared | no | same value compatible; different value exclusive |
| image_generation | — | — | — | independent per-user pack |

`resolve_conflict` enforces: protected/vote deny → independent/compatible
allow → self replacement at tariff → admin (non-protected) → paid replacement
only with matching holder/revision/bid → typed denials
(`holder_changed`, `claim_revision_stale`, `bid_price_stale`,
`not_biddable`). Admin is denied by a protected claim. LLM plan claims may
only select a resource/dimension/value; chat/user/price are taken from the
trusted order/target.

## Quote / payment guards (no double charge/refund)

- `build_quote` freezes `terms["claims"]` and, only when a replacement is
  explicitly allowed and live, the exact `terms["replace"]`
  (resource/holder/revision/bid). Protected/blocked claims raise before a
  quote exists. A biddable replacement is refused (`INVALID_PRICE`) unless
  the server-supplied `required_xtr` exactly equals the offer price — A never
  sells an exclusive effect at a stale tariff price.
- `assert_quote_scope` now re-asserts the frozen replace/claim agreement;
  invoice and pre-checkout refuse a stale holder/revision/bid with typed
  errors and no order transition.
- `handle_successful_payment` runs the same claim guard **inside** the
  existing `store.atomic()` block before `verify_successful_payment`; a
  mismatch rolls back and follows the existing confirmed-unmatched path:
  one durable late-payment fact + one full refund, no `payment_credit`, no
  effect enqueue. A replay of the same charge adds no second refund.
- `authorize_free`/admin path re-asserts live claims before authorization;
  a protected claim refuses even admin seizure.
- Legacy quotes frozen before v59 (no claim terms) derive their static effect
  scope at guard time, so an in-flight 2.58.298 personality/avatar quote cannot
  bypass a protected/exclusive claim created later.

## Tests run (real numbers)

New focused suite: `tests/test_shop_claims_conflict.py` — **18 passed**.

Broad shop suite (22 files: core/durable/context/panel/avatar/personality/
task/image/votes/natural/web/ui/releases) — **537 passed, 4 failed**.
All four failures also fail on base `5c3322a13` (release worktree `c10844c4`,
docs-only delta), caused by frozen test time `NOW=2026-12-02` vs current date
(`grant_expired`):
`test_shop_durable::test_shop_moderation_grant_union_with_real_action_grants`
and three `test_shop_union_grants` cases. No new failure was introduced.

Database / grants / prompt-audit / new suite — **155 passed**. Prompt audit
pin was legitimately updated 366 -> 367 because `services/shop_claims.py` is a
new audited file (no prompt constants added); `docs/prompt-versioning-contract.md`
§5 updated with it.

`compileall` on `services/`, `bot.py` and touched tests: exit 0.
`git diff --check`: exit 0. No JS/routes changes (`node --check` / route
contract not applicable). Param-catalog count failures (`limits 301 vs 296`)
also reproduce on base and are unrelated to this candidate.

## Known non-blocking items / explicit handoff to Wave 2 B

1. **Bidding price + replacement execution are not implemented here** (by
   assignment). `services/shop_auction.py`, swap inside payment, refund
   queueing, restore state machine, admin seizure execution, and the
   `shop.auction.*` settings belong to SHOP-AUCTION-01. `resolve_conflict` and
   `ConflictView` are the ready seams.
2. The bot wires `ClaimContextPort(..., allow_replacement=False)` until a real
   swap executor exists, so an occupied effect still refuses exactly like the
   legacy slot. This is an internal capability gate, not a product feature
   flag; B flips it when its arbiter is present.
3. **D4 pre-payment plan compilation is not completed in A**: `shop_task_plan.py`
   is outside this lane's write scope. A freezes/consumes an already supplied
   `terms["plan"]` and maps `claims_from_plan`; the plan-owning lane must emit
   `claims` and compile at the existing preflight. Until then task conflicts
   are only known when a plan is supplied; two no-claim tasks remain
   independent (correct by design).
4. Pending vote claims are not written by A (`shop_vote_lifecycle.py` is not
   in this lane); the model classifies/protects `pending` rows and the legacy
   order slot still blocks `personality_vote`. The vote/auction lane wires
   claim creation.
5. `Offer.conflict` is exposed through `list_offers`/`evaluate`; native panel
   and `web/api/shop.py` rendering is B's file ownership (B adds the card/bid
   payload).
6. Admin seizure of a **non-protected** held claim is conservatively blocked
   in A's money guard because the swap/refund executor does not exist yet;
   protected seizure is correctly refused. B must allow admin swap in its
   arbiter and then this guard is extended.
7. v58 final-version test was updated because a natural v57 copy now reaches
   head 59; v58's DDL/table/rows are untouched and still asserted.

## Cleanup

The temporary RED/GREEN probe file under
`C:\Users\main\AppData\Local\Temp\opencode\` was deleted after the run. No
production files, no DB copies, no new worktrees, no push, no deploy.
