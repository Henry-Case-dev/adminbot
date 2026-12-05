# SHOP-AUCTION-01 + SHOP-CONFLICT-MODEL-01 + SHOP-SCHEDULE-CALENDAR-01 — architecture decision

Status: **planning artifact only.** No product code, no queue/checkpoint edits, no release action.
Prepared: 2026-12-03. Architect decision for `EPIC-LIVING-PERSONALITY`.

Owner source: `plans/owner_inputs/2026-12-04-dynamic-shop-lifecycle-auction.md` §13–§21,
`plans/owner_inputs/2026-12-04-action-runtime-capability-acceptance.md` §7–§9, §24–§27,
`plans/features/epic-living-personality/action-runtime-composition-plan.md`,
`plans/current_task.md` §EPIC-LIVING-PERSONALITY.
Project rules that bind this design: PET_PROJECT standing consent, "no artificial limits"
(global AGENTS.md, ADDENDUM #3 §2.10), bounded acceptance (2026-11-25), agent-owned QA.

Code baseline read-only: release worktree `…\worktrees\c742e4de9e92c489\release-2-58-298-675cd77931f8-7f133722`,
merge tip `a2ee4091d` + version bump `18a6eb4b7`. Production is 2.58.297 (schema v57).
That worktree adds **exactly one** migration, **v58** (`shop_panel_drafts`,
`services/database.py:3380-3383`). Every line reference below was verified in that tree.

---

## 1. Baseline that this design extends (no new orchestrator)

| Concern | Existing canonical component | Anchor |
|---|---|---|
| Money facts, idempotency, outbox | `shop_orders` / `shop_order_events` / `shop_ledger` / `shop_idempotency` / `shop_refund_tx_bindings`, one SQLite connection, `BEGIN IMMEDIATE` | `services/shop_store.py:89-194`, `:367`, `:387-408` |
| Order lifecycle | `OrderStatus` + `ALLOWED_TRANSITIONS` + optimistic `version` CAS | `services/shop_orders.py:128-174`, `_commit :655` |
| Financial state | `FinancialState` (none/awaiting/stars_paid/zero_price/admin_bypass/refund_pending/refunded/refund_attention) | `services/shop_orders.py:177-185` |
| Full refund, exactly once | durable `requires_refund` entry + `record_refund_pending`, worker calls `refundStarPayment` (full amount only, bound to the charge) | `services/shop_service.py:1015-1087`, `services/shop_store.py:878-933` |
| Payment path | `create_invoice` → `validate_pre_checkout` → `handle_successful_payment` (one `store.atomic()` block) | `services/shop_service.py:462,530,574`, `services/stars_payments.py:236` |
| Availability model | `OfferContext` + `ShopCatalog.evaluate` + `ShopContextProvider` ports; single `_validate_offer_context` re-check at invoice/pre-checkout | `services/shop_context.py:103-194`, `services/shop_catalog.py:934`, `services/shop_service.py:338` |
| Occupancy today | derived from orders (`StoreSlotPort`), boolean `slot_available` + `slot_free_at`, `SLOT_OCCUPIED` | `services/shop_context.py:378-425`, `services/shop_catalog.py:189,990-993` |
| Effects | `ShopEffectRegistry` product→handler, `pending:` refs are not delivery, task settlement from occurrence facts | `services/shop_execution.py:194-267,839,1141-1209` |
| Personality overlay | `chat_params.overrides["shop.personality"]`, read-time expiry, `clear(order_id=…)` refuses to clear a newer purchase | `services/shop_personality_session.py:60-100`, `services/shop_personality_effect.py:132-143` |
| Avatar session | durable session with captured baseline, `SUPERSEDED` status already declared, restore-conflict logic | `services/shop_avatar_effect.py:351-440,1283-1354`, `services/shop_avatar.py:123` |
| Schedules | `managed_directives` at/interval/event, durable per-step lease, occurrence index | `services/managed_directives.py:60-153,623-803,1444,1791` |
| Canonical time | `chat_clock` (IANA chain, `local_wall_to_utc` with gap/fold) | `services/chat_clock.py:346-392,212,432` |
| Missed-slot precedent | `slot_claims` — claim inside a due window, else `missed_slot_expired` skip, no burst | `services/slot_claims.py` module contract |
| Task plan compiler | free text → validated v54 plan, one model call, honest `None` | `services/shop_task_plan.py:213-321` |

**D1 — No second executor, scheduler, money path, claim registry or payment pipeline.**
Everything lands inside the five components above. New modules are *libraries*, not services:
`services/shop_claims.py` (claim/conflict model) and `services/schedule_calendar.py` (pure calendar math).

**D2 — One additive migration, v59.** Claims + replacements only. Calendar needs **no DDL**
(trigger shape and misfire policy live in the existing `trigger_json` blob). v59 is strictly
`CREATE … IF NOT EXISTS`, nothing is read by 2.58.298 code, no existing table/column changes.

**D3 — The claim row is the arbitration primitive and the accepted bid.**
There is no separate "auction" table and no reserved slot while browsing. The single active
exclusive claim equals the current holder *and* the current price (`bid_xtr`). A partial unique
index makes a second concurrent exclusive claim physically impossible; the loser is resolved by
money (refund), never by a second effect.

---

## 2. Exact schema (v59)

Owner modules: DDL lives in `services/shop_claims.py`, applied verbatim by one
`MigrationStep` in `services/database.py` (precedent: v52 grants, v54 directives, v58 drafts).

```sql
CREATE TABLE IF NOT EXISTS shop_service_claims (
    resource_key     TEXT    NOT NULL,     -- typed namespace:dimension:scope (see §3.1)
    holder_order_id  TEXT    NOT NULL,     -- '' never used; order_id is the holder identity
    holder_user_id   INTEGER NOT NULL,
    mode             TEXT    NOT NULL CHECK (mode IN ('exclusive','shared')),
    state            TEXT    NOT NULL CHECK (state IN ('pending','held','released')),
    protected        INTEGER NOT NULL DEFAULT 0,   -- 1 = never displaceable by a paid bid
    holder_ref       TEXT    NOT NULL DEFAULT '',  -- directive id / avatar session / overlay rev
    value_json       TEXT    NOT NULL DEFAULT '{}',-- typed effect value (conflict comparison)
    bid_xtr          INTEGER NOT NULL DEFAULT 0,   -- accepted price of THIS active effect
    bid_source       TEXT    NOT NULL DEFAULT 'stars', -- stars | zero | admin
    revision         INTEGER NOT NULL DEFAULT 1,   -- bumped on every holder change
    active_until     INTEGER NOT NULL,             -- epoch; natural end of the claim
    release_reason   TEXT    NOT NULL DEFAULT '',
    created_at       INTEGER NOT NULL,
    updated_at       INTEGER NOT NULL,
    PRIMARY KEY (resource_key, holder_order_id)
);

-- At most ONE live exclusive holder per resource. This is the race arbiter.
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
    replaced_revision INTEGER NOT NULL,            -- expected claim revision at swap time
    factor_millis     INTEGER NOT NULL DEFAULT 0,  -- 2000 = 2.0; 0 = tariff / admin
    refund_required   INTEGER NOT NULL DEFAULT 0,
    refund_queued     INTEGER NOT NULL DEFAULT 0,
    state             TEXT    NOT NULL CHECK (state IN ('swapped','applied','restored','failed')),
    snapshot_json     TEXT    NOT NULL DEFAULT '{}', -- old claim row for restore
    reason            TEXT    NOT NULL DEFAULT '',
    created_at        INTEGER NOT NULL,
    updated_at        INTEGER NOT NULL,
    UNIQUE (new_order_id, resource_key),
    UNIQUE (replaced_order_id, resource_key)
);
CREATE INDEX IF NOT EXISTS idx_shop_replacements_state
    ON shop_replacements(state, created_at);
```

Why each part is necessary:

- `UNIQUE(replaced_order_id, resource_key)` — an order can be displaced **once per resource**.
  That, plus `UNIQUE(new_order_id, resource_key)`, makes the replacement row the exactly-once
  token for the refund of the displaced purchase. `(new_order_id)` alone would break multi-claim
  task plans.
- Partial unique index on `state IN ('pending','held')` — `pending` covers an open vote that has
  not produced an effect yet; it must block bidding without occupying the effect slot.
- `snapshot_json` — holds `{active_until,bid_xtr,bid_source,holder_ref,mode,value_json}` of the
  displaced claim, which is exactly what "safely restore the previous service" needs.
- No `refund_state` column: the displaced order's `FinancialState` is the money truth
  (`refund_pending` / `refunded` / `refund_attention`). Duplicating it would drift.

Migration entry (sorted after v58 automatically; no guard needed because v59 does not depend on
v58 tables — it only must not be applied on a v57 DB by 2.58.298 code, which never references it):

```python
_SCHEMA_VERSION_SHOP_CLAIMS = 59
MigrationStep(59, shop_claims.SHOP_CLAIMS_MIGRATION_STEP_NAME,
              lambda svc: svc._migrate_shop_claims_v59())
```

---

## 3. SHOP-CONFLICT-MODEL-01 — one server-side model

### 3.1 Resource keys (typed, closed grammar, validated server-side)

```
personality.core:chat:<chat_id>                    exclusive
avatar.photo:global                                exclusive
behavior.rule:chat:<chat_id>:user:<uid>:<dimension> shared   (dimension from allow-list)
moderation.decision:chat:<chat_id>:target:<uid>     exclusive, protected
```

`<dimension>` is a closed token set owned by the server (`answer_language`, `reply_length`,
`formality`, `topic_filter`, `address_style`, …) — the planner may only *select* a dimension,
never invent one. `image_generation` produces a per-user pack and declares **no** claims:
generations never compete (`plan §15`).

### 3.2 Static product → claim mapping (`shop_claims.static_claims`)

| Product | Claims | mode | protected | biddable |
|---|---|---|---|---|
| `personality` | `personality.core:chat:<chat>` | exclusive | no | yes |
| `personality_vote` | `personality.core:chat:<chat>` (`pending` while voting) | exclusive | **yes** while pending | after the outcome only, as a normal personality claim |
| `avatar` | `avatar.photo:global` | exclusive | no | yes |
| `moderation` | `moderation.decision:chat:<chat>:target:<uid>` (`pending` while voting) | exclusive | **yes** | never |
| `task` | claims from the frozen plan (§3.3); default `[]` | shared/exclusive | per claim | only exclusive ones |
| `image_generation` | — | — | — | — |

### 3.3 Claims for free-text tasks

The compiler emits `claims: [{resource, dimension, value}]`; the server maps them to resource
keys (`claims_from_plan`), rejects unknown dimensions/scopes, and never lets the model pick a
chat/user/price/grant. Two tasks with no claims are **independent** and run in parallel — buying
the same product twice does not create a conflict (`plan §13`).

**D4 — The plan is frozen before payment.** Today the plan is compiled *inside* the effect
(`services/shop_task_effect.py:259`), i.e. after the money moved, so a conflict could only be
discovered post-payment. The composite checkout preflight (already an existing hook,
`services/shop_service.py:274`) compiles/validates the plan once and freezes
`quote.terms["plan"]` + `quote.terms["claims"]`; the effect reuses the frozen plan
(restart-safe, no second model call, no plan drift after payment). Cost: one model call at
preview instead of after payment; identical planner, identical validation.

### 3.4 Classification (`shop_claims.classify`)

```
INDEPENDENT   no shared resource_key
COMPATIBLE    shared resource, both `shared`, equal value_json
EXCLUSIVE     shared resource, any exclusive side, or shared+same dimension+different value
BLOCKED       any side `protected`, or a `pending` vote holds the resource
```

### 3.5 Resolution (`shop_claims.resolve`) — single decision function

Order matters and is server-only (LLM output is data, never authority):

1. `BLOCKED` → deny, reason `protected_claim` / `vote_in_progress`. A bid can never bypass a
   moderation vote, ACL, owner authority, or a system stop (`plan §15`).
2. `INDEPENDENT`/`COMPATIBLE` → allow; no cancellation of anything.
3. Holder is the same buyer → `EXCLUSIVE` allowed at **tariff price** (not the auction formula);
   the displaced order still gets a full refund (§4.3). No special "extend" path.
4. Global admin / owner authority → allowed, `bid_source='admin'`, price 0, audit row; the
   displaced buyer is still fully refunded. Admin cannot displace a `protected` claim.
5. Biddable + `expected_holder`/`expected_revision`/`required_xtr` match → allow replacement.
6. Otherwise deny with a typed reason: `bid_price_stale`, `claim_revision_stale`, `not_biddable`.

### 3.6 Surface before payment (single model, four call sites)

`Offer` gains `conflict: ConflictView|None`
(`state`, `holder_user_id`, `holder_label`, `active_until`, `current_bid_xtr`,
`required_xtr`, `factor_millis`, `biddable`, `protected_reason`).
`OfferContext` gains `conflict`; `slot_available`/`slot_free_at` stay as derived properties so
existing handlers/tests keep working (`tests/test_shop_core.py:351`, `tests/test_shop_ui_backend.py:327`).

`evaluate` no longer appends `SLOT_OCCUPIED` when a valid replacement exists — it returns
`can_purchase=True` plus `conflict`. `assert_quote_scope` (already called from
`_validate_offer_context` and `stars_payments.validate_pre_checkout:302`) additionally asserts
the frozen `terms["replace"]` agreement against live state, so **invoice, pre-checkout and
successful_payment all use the same check**. The panel renders the card from `conflict`.

---

## 4. SHOP-AUCTION-01 — bidding for an active paid effect

### 4.1 Price

Settings (owner/admin editable, no code change, defaults enabled per PET_PROJECT):

```
shop.auction.enabled          bool   default True
shop.auction.factor_millis    int    default 2000   (2.0×, must be > 1000)
shop.auction.products         json   default ["personality","avatar"]
```

```
required_xtr =
     0                                    if admin/owner seizure
     tier_price(duration)                 if holder_user_id == buyer      (self replacement)
     tier_price(duration)                 if active bid == 0 and tier > 0 (§17)
     0                                    if active bid == 0 and tier == 0 (free, explicit confirm)
     max(tier_price(duration), ceil(active_bid * factor_millis / 1000))  otherwise
```

Integer math only (`math.ceil(a*b/1000)`), factor stored in millis so no float comparison ever
decides money. No cap on price or number of bids (`plan §14`). The price returns to the tariff
automatically because the claim is released at natural expiry.

### 4.2 Claim lifecycle

```
                 (payment confirmed, tx)                    (effect applied)
   none ─────────────────────────────► held ──────────────────────────────► held(holder_ref set)
                                          │                                   │
                                          │ new order swap                    │ natural expiry / cancel / fail
                                          ▼                                   ▼
                                       released ◄────────────────────────── released
   vote opened ──────────────────────► pending ──(outcome applied)──► held
                                             └──(vote lost/cancelled)──► released
```

Transitions are `UPDATE … WHERE resource_key=? AND holder_order_id=? AND revision=? AND state=?`
and must affect exactly one row, otherwise the whole payment transaction aborts (CAS, not
read-then-write). `pending` for votes is created by the existing vote lifecycle
(`services/shop_vote_lifecycle.py`), so a running vote blocks bidding before any money moves.

### 4.3 Replacement transaction (exactly-once, no double charge/refund)

Executed **inside** the single `store.atomic()` block that already surrounds
`verify_successful_payment` + `mark_paid` (`services/shop_service.py:667-684`). The DAO lives on
`SQLiteShopStore` so it shares the same connection/transaction — **a second sqlite connection
would silently break atomicity** (top implementation risk, see §9).

1. `verify_successful_payment` (unchanged) — the new charge is credited once.
2. For each claim of the new order:
   - `UPDATE … state='released', release_reason='superseded', revision=revision+1`
     on the expected `(resource_key, holder_order_id, revision)`; `rowcount == 1` or abort.
   - `INSERT INTO shop_service_claims (…) VALUES (new holder, state='held', revision=1)` —
     the partial unique index rejects a third concurrent exclusive holder.
   - `INSERT INTO shop_replacements (… state='swapped', refund_required = replaced.has_payment_fact
     and amount>0, snapshot_json = old row, refund_queued=0)`.
3. `mark_paid(new_order)`.
4. **No refund call here.** The displaced refund is queued only after the new effect is really
   applied (§4.5) — this removes the "refund the old buyer, then fail the new effect" window.

Owner's race example (`plan §19`): two buyers hold a 100★ offer. `BEGIN IMMEDIATE` serializes
them. The first swaps and holds; the second's `terms["replace"]` still expects the old holder →
`assert_quote_scope`/success path rejects → the confirmed charge follows the existing
`_record_confirmed_unmatched` path (durable fact + full refund), and the user is offered the new
price for fresh confirmation. Nobody receives a live effect at a stale price, and no difference
is charged without consent (`plan §19`).

### 4.4 Effect application (post-transaction, idempotent, checkpointed)

Executed by the existing `ShopOrderExecuteWorker` (`services/shop_execution.py`), so restart
resumes it:

1. Re-read the claim; if `holder_order_id != order_id` or `state != 'held'` → `ShopEffectFailed("claim_lost")`
   → order FAILED → full refund of the new order (existing path). No effect is applied.
2. Apply the new effect (personality overlay / avatar photo / directive plan). The personality
   overlay write is last-writer-wins on one `chat_params` key, so applying a new overlay while
   the old directive still runs is safe; the old directive's `clear(order_id=old)` is already
   refused (`services/shop_personality_effect.py:138-139`).
3. Mark the displaced service terminal: `cancel_directive(old, reason='superseded')` for
   personality, `AvatarSessionStatus.SUPERSEDED` + asset cleanup for avatar. This step is
   idempotent and tolerant of an already-terminal state.
4. **Avatar baseline inheritance** (owner §20, must not resurrect a displaced purchase):
   `build_session_from_quote` (`services/shop_avatar_effect.py:351-440`) copies the *displaced
   session's* baseline asset/`file_unique_id` instead of `profile.current_photo()`. If that
   baseline is gone, the new session is created with `baseline_asset_id=''` and on expiry goes to
   `RESTORE_ATTENTION` (`baseline_missing`) — it never restores the displaced temporary avatar.
5. Set `claim.holder_ref`, correct `active_until` to the real activation instant (CAS on
   holder+revision).
6. Queue the displaced refund: CAS `refund_queued 0→1`, then the existing
   `request_refund`-equivalent (`ledger requires_refund` + `record_refund_pending`,
   reason `superseded_by_bid`); replacement → `state='applied'`.

### 4.5 Replacement state machine + reconciliation

```
swapped ──(new effect applied, old refund queued)──► applied
   │
   ├──(new order FAILED/REFUNDED/CANCELLED)──► restored   (old claim re-inserted from snapshot,
   │                                                        old service untouched, old refund never queued)
   └──(restore impossible: claim re-taken)──► failed      (old order refunded, attention)
```

Reconciliation runs in the existing shop maintenance sweep (same loop as the avatar/refund
workers, no new scheduler): `swapped` older than one tick is resolved by reading the new order's
durable status. `refund_required=0` (free/zero/admin displaced) sets `refund_queued=1`
immediately so no fake financial event is created (`plan §18`).

### 4.6 Cancel / seizure / free semantics

- Buyers cannot cancel an active paid effect (existing `cancellable()` is unchanged,
  `services/shop_panel.py:914`); admin cancel keeps working and queues a full refund.
- Admin seizure = `admin_execute` on the same product: price 0, `bid_source='admin'`, replacement
  `kind='admin'`, displaced buyer still fully refunded, audit keeps the admin flag so it is not
  counted as revenue.
- Free replacement (`tier=0`, active bid `0`) is allowed after explicit confirmation and creates
  no ledger entry; `bid_source='zero'`.
- Money is never moved by the auction itself: only `payment_credit` (existing) and the existing
  full-refund outbox. No partial refund is attempted (`services/shop_store.py:925`).

---

## 5. SHOP-SCHEDULE-CALENDAR-01 — calendar on the same scheduler

### 5.1 Trigger (additive inside existing `trigger_json`, no DDL)

```json
{"kind":"calendar","tz":"Europe/Moscow","freq":"daily|weekly|monthly|yearly",
 "at":"08:00","weekday":0,"monthday":1,"anchor_date":"2026-12-05",
 "until":1735689600,"misfire":"run_late|merge|skip|catch_up"}
```

`tz` is always the resolved chat zone from `chat_clock.resolve_chat_timezone`
(`services/chat_clock.py:212`), injected into the planner prompt; the model may never choose a
zone (`action-runtime §8`). `weekday` required for `weekly`, `monthday` for `monthly`
(clamped by `calendar.monthrange`), `anchor_date` is the local first-occurrence date.

`_validate_trigger` (`services/managed_directives.py:623`) gains a `calendar` branch with the
same strictness as the existing branches. Per ARCHITECTURAL LAW §0.6 (2026-12-06), an authorized
calendar schedule may be indefinite: `_bounded` (`:703`) must accept a first-class indefinite
term with durable authority, persistence, cancellation and recovery, not require
`until`/`expires_at`/`max_runs`. Finite schedules arise only from the user's own bound or an
explicitly finite product semantic.

### 5.2 Occurrence computation (`services/schedule_calendar.py`, pure)

`next_occurrence(trigger, after_epoch) -> int|None` computes the candidate local date directly
per `freq` (no scanning, therefore no invented iteration cap) and converts it through
`chat_clock.local_wall_to_utc(zone, day=…, hour=…, minute=…)` — gap → first valid instant after
the gap, ambiguous → `fold=0`. A calendar month is not 30 days; Feb 29 clamps to Feb 28.

Hooks, all inside existing functions:

- `_initial_next_due` (`:714`) → first occurrence at/after `starts_at`/`anchor_date`.
- `_next_due_after_run` (`:778`) → `next_occurrence(trigger, now)`; beyond `until` → `COMPLETED`.
- **Interval drift fix**: interval `next_due` becomes grid-anchored
  (`anchor = starts_at or created_at`, `next = anchor + ceil((now-anchor)/every)*every`) instead
  of `now + every` (`:799`). Owner requirement: a restart must not shift a permanent schedule.
  Intentional contract change with its own test; no schema change (both columns exist).

### 5.3 Missed-run policy (per plan semantics, no single hard rule)

An occurrence is *missed* when the following slot has already arrived — structurally defined,
no magic threshold, consistent with the `slot_claims` due-window precedent:

- `interval`: `now >= next_due_at + every`
- `calendar`: `now >= next_occurrence(trigger, next_due_at)`
- `at`: never "missed" while `now < expires_at`; the plan's own `expires_at` is the relevance bound.

| `misfire` | Behaviour | Default for |
|---|---|---|
| `run_late` | one run now, then next future slot | `at` (important one-off result) |
| `merge` | one run now, `missed_count` in the audit/step context, then next future slot | `interval` (hourly feeds) |
| `skip` | no run, audit `misfire/skipped`, next future slot, `run_count` unchanged | `calendar` (alarms) |
| `catch_up` | run the missed slot now, `next_due` = the following missed slot, one per tick until current | explicit "must process every occurrence" |
| *(event)* | unchanged: existing durable `action_directive_events` pending queue | `event` |

`skip` writes no step rows, so the `(directive, revision, occurrence, step_index)` PK cannot
collide; `catch_up` reuses the same occurrence machinery. No bursts: the existing
`run_due(limit=20)` batch bounds each tick, and no missed occurrence is silently marked
successful — the honest terminal state remains `EXPIRED` when the plan expires before running,
which the shop settlement already converts into a refund (`services/shop_execution.py:1196-1208`).

### 5.4 Scale estimate (presentation, not a limit)

`estimate_runs(trigger, starts_at, expires_at) -> dict` returns `{count, label}` — e.g. hourly for
a non-leap year: `8760` / «раз в час в течение года ≈ 8760 запусков». Rendered in preview and on
the panel before purchase. It is computed from the actual frozen schedule and term; it never
blocks a purchase, never adds a cap, and never changes the confirmed price.

### 5.5 Existing artificial cap that must go

`ProductKey.TASK.max_duration_seconds = 90*86400` (`services/shop_catalog.py:244`) plus the
duplicated `90*86400` guards in `shop_panel.parse_callback` (`:1187`, `:1211`) contradict
"months, years; no maximum term". Owner input: the TASK bound becomes
`shop.products.task.max_duration_seconds` (absent = no upper bound), the callback guards delegate
to catalog validation, and monthly/yearly terms derive `expires_at` from calendar arithmetic, not
from `duration_seconds`. This *removes* a limit and adds none.

---

## 6. Migration plan (ordered, additive, rollback-safe)

| Step | Version | Content | Precondition |
|---|---|---|---|
| 1 | v58 (already in 2.58.298) | `shop_panel_drafts` | — |
| 2 | **v59** | `shop_service_claims` + `shop_replacements` + indexes | must ship ≥ 2.58.298; sorted after v58 by the runner (`database.py:3477`) |
| 3 | — | calendar: **no DDL** (trigger/misfire in `trigger_json`) | v54 directives already exist |

- `_run_migrations` applies ascending versions and records each step in `schema_migrations`
  (`services/database.py:3458-3520`); the existing backup-guard runs before any new step.
- **Code-only rollback to 2.58.298 is safe after v59**: those modules never read the new tables,
  `user_version=59` only skips pending steps (no "schema ahead" failure exists in the runner).
  Old code cannot write v59 rows either (no call sites).
- Rollback of the *feature* (disable): `shop.auction.enabled=false` (products keep selling at
  tariff, `SLOT_OCCUPIED` semantics return), and the calendar trigger stays inert for existing
  plans while `at/interval/event` continue. This is a kill-switch, not a quality workaround.
- No `ALTER TABLE`, no backfill, no data rewrite, no PG mirror (shop is SQLite operational).

---

## 7. File ownership and build order

### 7.1 Ownership map (single writer per file per wave)

| File | Owner | What |
|---|---|---|
| `services/shop_claims.py` **(new)** | A | resource keys, `Claim`, `ConflictView`, `classify`, `resolve`, `static_claims`, `claims_from_plan`, DDL constant, migration step name |
| `services/shop_store.py` | A → B (append-only, sequential) | A: claim DAO on `SQLiteShopStore` + `ClaimStore` port; B: replacement DAO |
| `services/database.py` | A | v59 step + constant |
| `services/shop_catalog.py` | A | `Offer.conflict`, `OfferContext.conflict`, `evaluate`, `build_quote` (`terms["replace"]`), `assert_quote_scope`, TASK duration bound |
| `services/shop_context.py` | A | `ClaimContextPort` (implements `SlotPort`, derives legacy `slot_available`) |
| `services/shop_service.py` | A (preflight compose) → B (payment arbiter) | A: composite `_run_checkout_preflight`; B: swap inside `_atomic`, free/admin paths |
| `services/shop_task_effect.py` | A → C | A: consume frozen `terms["plan"]`; C: schedule label + estimate in `preview` |
| `bot.py` | A | wire claim port + composite preflight (single rename of `slot_port`) |
| `services/shop_auction.py` **(new)** | B | price formula, factor/param readers, swap plan builder, replacement lifecycle helpers |
| `services/shop_personality_effect.py` | B | supersede old directive on replacement |
| `services/shop_avatar_effect.py`, `services/shop_avatar.py` | B | baseline inheritance, `SUPERSEDED` marking, restore guard |
| `services/shop_panel.py`, `handlers/shop_panel.py` | B → C (sequential) | B: bid card/callback `sb`; C: schedule line + estimate |
| `web/api/shop.py` | B | `conflict`/bid payload, auction + protected settings, admin seizure audit |
| `services/param_catalog.py`, `services/config_cache.py` | A → B (declared keys) → C (task bound) | settings keys, defaults ON |
| `services/shop_execution.py` | B | claim check before effect, replacement sweep hook |
| `services/schedule_calendar.py` **(new)** | C | `next_occurrence`, `estimate_runs`, calendar validation helpers |
| `services/managed_directives.py` | C | calendar trigger, initial/next due, grid anchor, misfire |
| `services/shop_task_plan.py` | C | calendar/misfire/claims in the plan prompt + `parse_plan` + local time injection |

### 7.2 Order

```
Wave 1 (parallel, no shared file):
  A  SHOP-CONFLICT-MODEL-01   (v59 + claims + conflict + frozen plan + preflight)
  C1 SHOP-SCHEDULE-CALENDAR-01 core
     (schedule_calendar.py, managed_directives.py, shop_task_plan.py — no overlap with A)

Wave 2 (serial, depends on A):
  B  SHOP-AUCTION-01          (needs claims + arbiter surface + store DAO)

Wave 3 (serial, small):
  C2 calendar UI/effect tail  (shop_task_effect.preview after A, shop_panel after B)
```

Hard serialization reasons: `shop_store.py` transaction boundary (A→B), `shop_panel.py` (B→C),
`shop_task_effect.py` (A→C), `shop_service.py` (A→B), and **outside this epic**
`managed_directives.py` / `shop_task_plan.py` must serialize behind SHOP-AGENTIC-EXECUTION-01
(its `$ref`/`behavior`/`loop` changes touch `_STEP_ALLOWED_KEYS` and the planner prompt). Calendar
never touches `_STEP_ALLOWED_KEYS`, so a rebase is mechanical.

---

## 8. Acceptance oracles (finite, agent-run; owner is not QA)

1. **Arbitration** — two `SQLiteShopStore` connections on one file (existing pattern,
   `tests/test_shop_durable.py:1367`): arm A and B both paying a stale 100★ offer → exactly one
   claim row `held`, one `applied` replacement, exactly one `payment_credit` per order, exactly one
   refund row for the loser, old order `refund_pending`→`refunded`, no second effect call.
2. **Price** — table test on the formula incl. 0-bid/0-tariff, self-replacement, admin, factor
   rounding (`ceil`), and "tariff higher than bid×factor".
3. **Stale offer** — save a quote, swap the holder, then invoice/pre-checkout → refused with a
   typed reason and *no* charge; if the charge already landed, one full refund and no effect.
4. **Restore** — force `ShopEffectFailed` after the swap → new order refunded, old claim restored
   from snapshot, old order still `DELIVERED` with no refund row.
5. **Protected** — bid against a running vote / moderation decision → `BLOCKED`, no invoice.
6. **No resurrection** — hybrid: personality replacement then old directive expiry → overlay of
   the new holder intact; avatar replacement then old session expiry → new photo stays, true base
   returns after the new term (baseline inherited).
7. **Calendar math** — controlled clock: daily across a spring gap and a fall fold, monthly 31st
   clamping, Feb 29, weekly, yearly; `next_occurrence` monotonic and never zero-progress.
8. **Missed runs** — stop the scheduler, advance the clock: `skip` (alarm) produces no message and
   no false success; `merge` produces exactly one message with `missed_count`; `catch_up` produces
   each missed occurrence exactly once and no duplicates on restart.
9. **Restart** — kill between payment and effect: one effect application, one refund, no double
   delivery; restart with an already-applied effect: zero replays.
10. **Estimate** — hourly/year renders `8760`; it appears before purchase and changes no price.
11. **Live** — Telegram «Тестовая» (`config/test_environment.py::TEST_CHAT_ID`): real replacement
    by a second test actor (personality + avatar), real hourly feed with a minutes-frequency
    equivalent, real restart recovery; all test artifacts cleaned; **no real Stars** — free/zero
    tier for live, money paths proven on fixtures.

---

## 9. Open risks

1. **Transaction boundary.** Claims/replacement writes must go through the same
   `SQLiteShopStore` connection. A DAO on `DatabaseService` (aiosqlite) would be a second
   connection and would break exactly-once. This is the first thing to verify in review.
2. **Partial index support.** `sqlite3` in prod must support partial indexes (3.8+); assert in the
   migration and in a startup check, and keep an explicit `SELECT … WHERE mode='exclusive' AND
   state IN ('pending','held')` guard if it ever degrades.
3. **Quote/`pricing_revision` churn.** Lifting the TASK duration bound changes `_revision`
   (`services/shop_catalog.py:512`) once, so open quotes become stale at release. Acceptable (open
   paid quotes are short-lived reservations) — but announce it and cover it with a test.
4. **Frozen plan moves the model call earlier.** Preflight now calls the planner before payment;
   a compiler failure must be an honest pre-payment refusal (`task_compiler_failed`), not a
   post-payment refund. Timeout budget of the existing effect (240 s) must be respected at preview.
5. **Avatar baseline inheritance** depends on the displaced session's baseline asset still being on
   disk. The `baseline_missing → RESTORE_ATTENTION` path is honest but needs an admin lane; verify
   the asset-retention rule does not delete it while the claim is held.
6. **Panel/edit collisions.** `shop_panel.py` and `bot.py` are single-writer; a parallel slice
   touching them must be rebased, not merged blind.
7. **Interval re-anchoring** changes when existing long directives fire (grid instead of
   `now+every`). It is the owner-required behaviour, but it is a visible timing change for live
   paid directives — release notes and a migration test are mandatory.
8. **`misfire` is planner-chosen.** A wrong choice (e.g. `catch_up` for a noisy feed) is a
   quality problem, not an architectural one; it is fixed by planner prompt/schema revision, never
   by disabling the capability.

---

## 10. Decisions recorded (no owner gate)

- **D1** no second executor/scheduler/queue/money path; two new library modules only.
- **D2** one additive migration **v59** (claims + replacements); calendar needs no DDL.
- **D3** the claim row is both the lock and the accepted bid; the partial unique index is the race
  arbiter; the loser is resolved by refund, never by a second effect.
- **D4** the task plan (and therefore its claims and calendar trigger) is frozen **before** payment
  through the existing checkout preflight; the effect consumes the frozen plan.
- **D5** self-replacement is a normal replacement at tariff price with a full refund — no special
  "extend" code path, no overlay/directive mutation.
- **D6** the displaced refund is queued only after the new effect is actually applied; failure
  restores the old claim and never refunds the old buyer.
- **D7** protected claims (moderation, running votes, owner/system) are never displaceable by
  money; admin seizure cannot bypass them.
- **D8** calendar lives in `managed_directives` (new trigger kind + pure math module); missed-run
  policy is per-plan, structurally defined, without invented thresholds.
- **D9** the TASK duration cap is removed (settings-driven bound) — this design adds no new
  token/money/time limit and no hidden cap.

A genuine owner gate would only appear for real Stars in live checks (not needed: free tier) or a
third consenting participant for a vote scenario (not needed: fixtures cover it).
