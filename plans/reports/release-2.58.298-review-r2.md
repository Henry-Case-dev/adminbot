# Release 2.58.298 - independent re-review (r2, corrective a4a4c8fa5)

**Verdict: NEEDS_FIXES** - one new in-scope regression in the corrective's
expired-draft routing (BLK-03). The two original blocking findings (BLK-01,
BLK-02) and NB-01 are fixed and independently reproduced. No product, test,
plan or production change was made by this review; this file is the only
addition. No push, no deploy, no SSH, no real Stars, no live Telegram send.

## 1. Exact candidate identity

| Item | Value |
|---|---|
| Candidate commit | `a4a4c8fa530f5bfbc00614a00c72971a9126c054` |
| Actual tree of `a4a4c8fa5^{tree}` | `4dcbcd408ce92ee68ec30e1907b227d8b97730f6` |
| Parent commit (contains prior review docs) | `e0f73bf85e8bcff4d09f5a6f876841bde51ab508` |
| Worktree HEAD at review | `84c0ac37f55ed7f88213a12a56103f1087077b8b` |
| Docs delta above candidate | `git diff a4a4c8fa5 84c0ac37f`: 1 file, +118, `plans/reports/release-2.58.298-corrective-r1.md` only |
| Previous product candidate | `5c3322a13` (tree `ed828bebf1bc53e2115709d36bc017827d90e854`) |
| Base used for baseline failures | `0c71bf46262d3e2528a7f4eeb1a1cca530e1bb35` (clean `release-2-58-297` worktree) |
| Delta `e0f73bf85..a4a4c8fa5` | exactly 5 files, +301 / -10: `handlers/shop_panel.py`, `services/managed_directives.py`, `services/shop_execution.py`, `tests/test_shop_release_258298.py`, `tests/test_shop_task_delivery_state.py` |
| Delta `5c3322a13..a4a4c8fa5` | the same 5 files + the two prior review/assembly reports; no migration, settings, prompt, media, key or `.env` file |

**Identity note (non-blocking):** the corrective report
`release-2.58.298-corrective-r1.md` (and the assignment text) lists the
candidate tree as `e0f73bf85...`. That value is the **parent commit**; the real
tree of `a4a4c8fa5` is `4dcbcd408...`. The product candidate is unambiguous by
commit SHA and the declared 5-file delta matches exactly; the product/tests
tested here are byte-identical to `a4a4c8fa5` (HEAD adds only the evidence
document). This is a proof-table error, not a product change; see NB-01.

## 2. What was run (this environment, Python 3.12, Node 24)

| Run | Result |
|---|---|
| Five feature suites + release seam (task_delivery_state, panel_lifecycle_58, natural_purchase, release_258298, adaptive_votes, personality_task_effects) | **108 passed** |
| New corrective tests only (release file: superseded, expired, intake stale, aging) | **4 passed** |
| Broad set as in the prior review (`tests/test_shop_*.py` + action_grants, managed_directives, prompt_field_audit, evol018_prompt_audit, expression_isolation_followup, p0_prompts_core, direct_chat, direct_chat_handlers) | **883 passed, 5 failed** |
| The 5 broad failures on base `0c71bf462` (existing clean worktree) | **5 failed - base-identical** (4x `grant_unavailable` union cases + `direct.base.synthesizer` prompt surface; unrelated to this delta) |
| v58 migration tests (fresh + real v57 copy) | **2 passed**; v58 code untouched |
| `python -m compileall -q bot.py manage.py config services handlers web tests tools` | exit 0 |
| `node --check web/app.js` | exit 0 |
| `python -m tests.routes_contract --check` | `CHECK OK` for both fixtures |
| `git diff --check` | exit 0 |

The 5 broad failures fail identically on the base commit with the same
interpreter; they are not introduced by this release/corrective.

## 3. BLK-01 - independently reproduced on candidate (real handler + real SQLite store)

Probes were run outside the repository against the exact candidate tree. All
three cases below are the real `handlers.shop_panel` callback path with
`SQLitePanelDraftStore` and the real catalog/`ShopPaymentService` stack.

**(a) Superseded `awaiting_duration` -> «Продолжить»**
Natural request "make me bold" (personality, no term) -> `awaiting_duration`;
another product supersedes it; foreign user resume is rejected
("другого участника", alert); owner `sp:r:<token>` -> stage stays
`awaiting_duration`, view is the **real catalog chooser** with
`sp:nd:<token>:3600`; premature `sp:c:<token>` -> **0 invoices, 0 orders**;
`sp:nd:<token>:3600` -> preview "Срок: 1 час"; two concurrent `sp:c` ->
**1 invoice, 1 order, quote.duration_seconds=3600**. PASS.

**(b) Expired `awaiting_duration` -> «Обновить»**
Same draft aged past `PANEL_SESSION_TTL` -> stage `expired`, duration `None`;
`sp:rf:<token>` -> stage `awaiting_duration`, real chooser
(`sp:nd:...:3600` and `sp:nd:...:21600`), 0 invoices; premature confirm ->
0 invoices; `sp:nd:...:21600` -> preview "Срок: 6 часов"; confirm ->
**1 invoice, 1 order, duration=21600**. PASS.

**(c) Normal expired preview must stay normal**
Personality draft that already committed `duration_seconds=3600` expired;
`sp:rf` -> stage `preview`, view "Срок: 1 час", **no "Выбери срок" chooser**;
confirm -> 1 invoice / 1 order / duration 3600. PASS (the new predicate does
not hijack a draft that already has its term).

Existing CAS/ownership semantics hold: `claim_confirm` is still a conditional
UPDATE (`stage IN ('preview','intake_preview') AND superseded=0`), foreign
tokens are rejected, concurrent confirms create at most one order. PASS.

## 4. BLK-02 - independently reproduced through the real runner path

The corrective test drives `claim_step`/`complete_step` directly. An independent
probe used the **real `DirectiveRunner`** and forced the actual unknown path
(`consume.already_consumed` -> `STEP_UNKNOWN`), with the exact plan shape
(two steps, `limits={"max_runs":1,"stop_on_failure":false}`):

- pre-consumed the exact `md1:<id>:<rev>:0:0` action key; runner resolves step 0
  `unknown`, continues to step 1 because `stop_on_failure=false` (executor
  called only for `deliver`), occurrence completes (`run_count=1`,
  `last_error=''`, `STATE_COMPLETED`);
- durable marker `outcome_unknown(directive) == True`,
  `delivery_confirmed == False`;
- `settle_task_orders()` -> order `FAILED`, `FinancialState.REFUND_ATTENTION`,
  `refund.status == "attention"`. PASS.
- Control: the same two-step plan without the pre-consumed key runs both steps,
  `delivery_confirmed == True`, order `DELIVERED`, no marker. PASS.
- RED counterexample: monkeypatching `managed_directives.outcome_unknown` to
  `False` on the identical terminal directive settles as
  `FAILED/REFUND_PENDING`, `refund=pending` (the exact old BLK-02 behaviour).
  This proves the new marker is the deciding mechanism and the oracle would
  fail a marker-less implementation.

The marker is stored in the existing `limits_json` blob, excluded by
`_public_limits`/`ManagedDirective.limits` (`"_outcome_unknown" not in
directive.limits` is asserted), and the default `stop_on_failure=true` path
still maps unknown -> `last_error` -> attention (existing tests pass).

## 5. NB-01 - intake stale claim (fixed, independently exercised)

With a real SQLite draft in `submitting` (simulated crash after
`claim_confirm`) and a fake intake that returns `PURCHASED(order_id)`:

- fresh click before 120 s -> "Уже оформляю заказ", intake not called;
- at 121 s -> `release_stale_claim` fires, intake.confirm called **once**, draft
  becomes `done` with the created `order_id`, no order is lost;
- a subsequent click takes the `done` path and never calls intake.confirm again.

The real `ShopModerationIntake.confirm` independently guards the same shape:
`SESSION_PURCHASED` returns the stored order id; `SESSION_PURCHASING` returns
"already processing" for `PURCHASE_CLAIM_SECONDS=120` and only resets a stale
claim when no order exists; order creation is inside `PURCHASING` CAS. No
normal-path double-create or lost created order was found.

## 6. Findings

### BLK-03 (blocking, new in this corrective) - expired INTAKE draft is routed to an unavailable term chooser when an intake product has tiers

**Feature:** SHOP-INTERFACE-LIFECYCLE-01 x SHOP-NATURAL-PURCHASE-01 recovery,
the same `_handle_recover` path changed by this corrective.

**Reproduced end-to-end with the real handler + real SQLite store**
(settings include `shop.products.moderation.tiers =
[{duration_seconds:3600, price_xtr:75}]`; detector returns
`moderation`, `duration=None`):

1. "mute the spammer" -> natural purchase -> `intake_preview`, draft
   `duration_seconds=None`, `intake_session_id` set;
2. age past `PANEL_SESSION_TTL` (24 h) -> stage `expired`;
3. press «Обновить» (`sp:rf:<token>`) ->
   `_duration_choice_needed()` is true (non-image, `duration=None`, catalog
   has tiers), so the new expired branch sets `awaiting_duration` and calls
   `_send_duration_choice()`;
4. result: stage `awaiting_duration`, view
   `"⚖️ Модерация\nУслуга временно недоступна: не хватает описания."`
   (buttons only `sp:home`/`sp:close`), **no `sp:nd:` term buttons**,
   `intake.session_view` is never called, and the callback answers
   `"Выберите срок — тарифы показаны заново."` even though no terms are shown;
5. pressing confirm now answers "Сначала выберите срок."; repeated «Обновить»
   stays in the same unavailable screen. The only escape is «Назад»/reopening
   `/shop`.

**Expected (pre-corrective `5c3322a13` path):** expired semantics -> `preview`
(description is present) -> the existing intake branch (the draft has
`intake_session_id`) calls `intake.session_view`; a live `INTAKE_PREVIEW` is
shown, otherwise the user is asked to describe the action again. Both are
functional; the term of an intake product is owned by the intake session
(its intent), not by the panel draft.

**Cause:** `_duration_choice_needed()` does not exclude `INTAKE_PRODUCTS`
(`MODERATION`, `PERSONALITY_VOTE`) or drafts with `intake_session_id`.
Intake drafts keep `duration_seconds=None` (the natural-purchase intake branch
creates the panel draft with the detector's duration and never resolves a
catalog term), so an owner-configured `shop.products.<intake>.tiers` makes the
new branch fire. The panel cannot render the chooser for these products: the
typed reply/target lives in the intake session, and the panel's
`session_target()` for intake products only carries `action`, so
`_load_views()` returns target-unavailable offers and
`duration_choice_view()` falls back to `unavailable_session_view()`.

**Impact:** a recovery control explicitly covered by this release dead-ends
for a supported catalog configuration (moderation/personality_vote tiers are
visible, owner-editable config; a test fixture already exercises moderation
tiers). No money or data is lost and no wrong charge occurs, but the draft is
not recoverable through «Обновить» until the user reopens the shop. The new
tests do not cover intake products, so the suite stays green.

**Smallest safe correction:** make `_duration_choice_needed()` return `False`
for `INTAKE_PRODUCTS` / `session.intake_session_id` (the intake lane owns the
term), or handle the intake branch before the duration branch on expiry; add a
regression test with `moderation.tiers` + an expired `intake_preview` draft
asserting the intake preview/description restart is shown and `session_view`
is consulted.

### NB-01 (non-blocking) - corrective evidence tree row is wrong
The corrective report lists the candidate tree as `e0f73bf85...`, which is the
parent commit; the actual tree is `4dcbcd408...`. Candidate SHA and the 5-file
delta are correct. Fix the evidence table in the next revision; no product
impact.

### NB-02 (non-blocking) - BLK-01 regression tests assert only one tier button
The superseded test asserts `sp:nd:<token>:3600` is present; the expired test
presses `sp:nd:<token>:21600` directly without asserting that button was in the
chooser. A wrong chooser that rendered only the first tier would still pass both.
The implementation uses the real `duration_choice_view`, so this is an oracle
strength gap, not a product defect. Add assertions for both catalog tiers in at
least one view.

### NB-03 (non-blocking, latent) - `_outcome_unknown` is not preserved by `update_directive`
`_DELIVERY_CONFIRMED_KEY` is explicitly preserved on an explicit limits edit
(`update_directive`, lines ~1111-1113), but the new `_OUTCOME_UNKNOWN_KEY` is
not. Today `update_directive` has no production callers (only the definition and
tests), so the marker cannot be dropped in a live shop flow; if plan editing is
wired later, an edit after an unknown step would lose the attention signal.
Either preserve it like `_DELIVERY_CONFIRMED_KEY` or document the invariant.

### NB-04 (non-blocking, residual) - NB-01 >120 s in-flight race
`release_stale_claim(seconds=120)` now lets a user retry an intake confirm while
the first intake `start_purchase` is still in flight (>120 s). The intake's own
`PURCHASE_CLAIM_SECONDS=120` reset only runs when no order exists, and its CAS
protects the normal path; the very slow in-flight overlap remains a pre-existing
intake limitation. Not observed; no double-create on the normal path. Keep on
the existing intake reliability backlog.

NB-02 from the prior review (admin refund does not stop an executing task) is
intentionally deferred by the corrective and is outside this delta; it remains
unchanged and is not re-litigated here.

## 7. Scope/quality checks

- No migration added; v58 is still the only new schema and its code is
  byte-identical to the prior candidate. v58 tests pass.
- No settings/prompt/media/key/.env changes in the delta; no deleted files; no
  test assertions weakened (the test diff is purely additive).
- Marker is internal-only: `_public_limits` filters it and the new test asserts
  it never appears in `directive.limits`.
- No new quotas/truncation; no instruction-budget changes.
- No SPA change in this delta. The changed Telegram views are verified in the
  deterministic handler harness (FakeBot message text/buttons); no live
  Telegram/browser render was performed in this bounded re-review, and no real
  send or payment was made. That is an honest coverage limit, not a claim of
  live visual success.

## 8. Verdict

**NEEDS_FIXES.** The two original BLK findings and NB-01 are correctly fixed
and independently reproduced, with the required regression tests; the five
suites and broad set show no new failures vs. base. However, the new
`_duration_choice_needed()` branch introduces BLK-03: an expired intake draft
(moderation/personality_vote) whose term was never set is routed to an
unavailable term chooser when the product has owner-configured tiers, instead of
the existing intake recovery. This is a reproducible regression in the recovery
control changed by the corrective. After excluding intake drafts from the new
predicate (or consulting the intake lane first), re-run the BLK-01 probes, the
five suites, the release seam and the broad set; add the intake-tier expiry
regression.

No push, no deploy, no production/SSH, no real Stars were performed.

