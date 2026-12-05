# Independent review — SHOP-DURATION-LIMITS-01

- Candidate: `45e3a4e4a2772acd8fe6f2a2827cb88ef7e2c81c` (branch `fix/shop-duration-limits-2026-12-04`)
- Base: `f892c0358`
- Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\SHOP-DURATION-LIMITS-01-0d2fab9193f1-53418798`
- Date: 2026-12-04
- R1 verdict: **NEEDS_FIXES** (superseded by the R2 verdict at the end of this report)

## What the candidate actually changes

The 30-day personality, 90-day task, 7-day community-vote and 30-day avatar
catalog ceilings are removed (`max_duration_seconds=None`). Moderation changes
from `60 s .. 7 d` to `30 s .. 366 d`. The panel natural-purchase helper stops
clamping a stated term. Owner tiers still require an exact configured tier and
`_validate_tiers` still enforces a product bound when one exists. No owner
price/grid setting is rewritten.

## Verdict by limit

| Product | Claimed basis after change | Independent finding | Verdict |
|---|---|---|---|
| personality | no owner max, no platform max; grant/directive/overlay use `expires_at` | Verified: no owner max key exists; grant, durable directive and overlay receive the full activation-anchored term (`test_personality_accepts_a_forty_five_day_term`) | PASS |
| task | no owner max, no platform max; scheduler stores unix expiry | Verified for normal multi-month terms: `_plan_expiry` returns `now + duration` (91-day test). A >90-day **owner tier** is nevertheless unreachable from the Telegram tariff buttons (see R-SHOP-DUR-03) | PARTIAL |
| moderation | Telegram `until_date` window 30 s .. 366 days | 366-day maximum is correct per Telegram `restrictChatMember` docs and `MAX_RESTRICTION_SECONDS`. The new 30 s minimum is unsafe (R-SHOP-DUR-01), the user-facing reason still says 7 days / 1 minute (R-SHOP-DUR-02), and one execution fallback still hardcodes 7 days (R-SHOP-DUR-05) | FAIL |
| personality_vote | no owner max, no platform max; vote grant term covers paid duration | Verified: `vote_grant_term_seconds` is duration + bounded poll + margin; no cap is applied to the paid term | PASS |
| avatar | no owner max, no platform max; avatar session/sweep use duration | Verified by inspection: session stores `duration_seconds`; apply/sweep compute `now + duration`; no cap in the path | PASS |
| image_generation | zero-duration package | Unchanged (`max=0`) | N/A / PASS |

Owner tier exactness: `EffectiveProduct.tier_for()` still returns only an exact
duration and `_validate_tiers` still rejects a tier outside the product bound;
`test_owner_tier_grid_still_requires_an_exact_tier` covers this. Owner settings
are not rewritten. PASS.

## Blocking findings

### R-SHOP-DUR-01 — 30 s moderation minimum can become a permanent restriction

- Expected: a paid 30-second mute/ban must last 30 seconds, or the minimum must
  include a stated safety margin for platform processing time.
- Actual: `ProductSpec.MODERATION.min_duration_seconds=30`
  (`services/shop_catalog.py:289`) and `MIN_RESTRICTION_SECONDS=30`
  (`services/shop_moderation_intent.py:46`) accept exactly 30 s.
  `_duration_until` computes `until_ts = int(now) + duration`
  (`services/shop_vote_lifecycle.py:236-243`) immediately before
  `execute_capability` calls Telegram (`:1014-1017`). Telegram documents that
  `until_date` **less than 30 seconds from the current time** is treated as
  forever. By the time the request reaches Telegram, a 30-second term is
  already less than 30 seconds away (integer time + network/processing delay),
  so a normal 30-second purchase can produce a permanent restriction.
- Impact: a paid moderation action can permanently mute/ban a third party.
  This is a serious regression from the previous 60 s minimum, which provided a
  margin.
- Test gap: `test_moderation_keeps_telegram_platform_window` checks 29 s
  rejected and 300/366 days accepted, but never checks 30 s end-to-end. Green
  tests do not cover this boundary. The old `duration_too_short` text still
  says "1 минута", which is the safe value.

### R-SHOP-DUR-02 — rejection messages still state the removed limits

- Expected: invalid-duration feedback must be honest for the new window.
- Actual: `services/shop_moderation_intake.py:70-71` still says
  "Минимум — 1 минута" and "Максимум — 7 дней". A 400-day request is therefore
  told the maximum is 7 days while 300 days is accepted; a 20-second request is
  told the minimum is 1 minute while 30 seconds is accepted (and unsafe).
- Impact: user-facing false limit; contradicts the claim that invalid terms are
  refused honestly. The new test named
  `test_moderation_intake_reports_platform_boundary_honestly` asserts the
  spec/intent values but not this message.

### R-SHOP-DUR-03 — the documented duplicated 90-day panel guard was not removed

- Expected: the prior review/evidence explicitly names this slice as the place
  to remove `services/shop_panel.parse_callback` guards:
  `plans/features/epic-living-personality/evidence/shop-schedule-calendar-01.md`
  lines 100-102 and 210-216 ("duplicated `shop_panel.parse_callback` guards
  remain ... existing artificial cap that must go"). With `max=None`, a
  91+ day owner tier is now accepted by `_validate_tiers`.
- Actual: `services/shop_panel.py:2030` (`start`) and `:2064` (`nd` duration
  choice) still reject any callback-embedded duration above `90 * 86400`.
  Product-card buttons embed `offer.duration_seconds`; a >90-day tier therefore
  renders a button that `parse_callback` returns `None` for. The click is
  silently ignored. `web/api/shop.py:2520-2554` accepts such tiers, and
  `web/app.js` has no 90-day cap.
- Impact: an owner-configured >90-day tier is shown but unusable from the
  Telegram panel; the remaining cap has no stated basis. A 45-day tier works,
  which is why the new test passes; the documented >90-day case is untested.

### R-SHOP-DUR-04 — absurdly large durations are accepted before payment

- Expected: a nonsensical/overflowing term is rejected at preview with an
  honest message and no charge; an absurdly large integer must not be silently
  truncated.
- Actual: `_validate_duration` (`services/shop_catalog.py:837-848`) accepts any
  integer `>= min` when `max_duration_seconds is None`; the web request only
  has `ge=0` (`web/api/shop.py:145`). I verified with the real catalog that
  `10**19`, `10**20` and `2**63` are accepted and `build_quote` freezes them
  (JSON round-trip preserves the value). `ShopPanelDrafts.duration_seconds` and
  `action_grants.expires_at` are SQLite `INTEGER`; a probe of SQLite binding
  `10**20` raises `OverflowError: Python int too large to convert to SQLite
  INTEGER`. `shop_grants.issue_for_order()` catches grant failures broadly, so
  the order can end in failure/refund after payment; the panel session store
  can fail even earlier. A real `Stack.order(...)` probe with `10**19` reached
  `ActionGrantsPort.issue_for_order` and failed at the `action_grants` INSERT
  with `OverflowError: Python int too large to convert to SQLite INTEGER`; the
  45-day control term passed the same path.
- Impact: a user can be charged and then receive no effect, or at best a
  refund/attention path; the claim "reject before payment with no charge" is
  unmet. No test covers this boundary. A technical representability check
  (e.g. `now + duration` fits the stored int and Python datetime range) has a
  real basis and is not an invented product cap.

### R-SHOP-DUR-05 — residual 7-day moderation cap in the vote-effect fallback

- Expected: all moderation paths use the same 366-day platform maximum.
- Actual: `services/shop_vote_effects.py:131` still passes
  `max_seconds=7 * 86400` when `_intent_for_order` has no frozen `capability`.
  New intake orders freeze `params["capability"]` and use
  `validate_frozen_intent` (MAX 366 days), so the normal new path is correct;
  any capability-less/legacy order is still capped/rejected at 7 days after the
  vote. The new tests do not exercise this branch.
- Impact: incomplete alignment of the claimed "moderation 7 days -> 366 days";
  legacy/alternate orders can still fail after payment. Non-blocking only if
  the team confirms no capability-less moderation orders can exist.

## Non-blocking observations

- **Quote staleness:** `_revision()` includes `min`/`max`
  (`services/shop_catalog.py:562-563`). The five affected products change
  revision (personality, task, moderation, personality_vote, avatar;
  `image_generation` unchanged). Unpaid quotes created before deploy become
  `QuoteStaleError("configuration_changed")` at invoice/pre-checkout
  (`services/stars_payments.py:290-300`) and the panel says "Условия
  изменились ... Звёзды не списаны". The reservation window is 15 minutes
  (`services/shop_orders.py:817`), so the impact is a short one-time
  invalidation with no charge. Acceptable for this deploy, but the message
  says "price changed" even when only the limit revision changed.
- The owner tier grid is still exact and saved settings are not rewritten.
- `test_shop_core.py` duration validation and old 0/invalid checks still pass.

## Test evidence

- Candidate targeted run (`tests/test_shop_duration_limits.py` +
  `tests/test_shop_personality_task_effects.py`): **65 passed** (16 new tests
  green).
- Baseline with only the new tests copied: **13 failed, 52 passed**; the 13
  failures are exactly the new-capability assertions, the 3 other new tests
  pass (RED 13/3 as claimed).
- `pytest -k shop` on the candidate: **673 passed, 4 failed** (matches the
  claimed 673/4; failures are in `test_shop_durable` / `test_shop_union_grants`).
  Baseline with the two new test files removed: **657 passed, 4 failed**, with
  exactly the same four failure names. The 16-test difference is the candidate
  addition; the comparable set has no new failure. The candidate diff does not
  touch those grant modules.
- Full broad suite (claimed 1081/14 vs 1065/14) was not independently rerun
  because the material findings above already require a correction; the
  candidate adds exactly 16 tests and the comparable `-k shop` set shows no new
  failure names. This is an honest evidence gap, not a claim of a green broad
  suite.
- No tests were deleted; only additions (`tests/test_shop_duration_limits.py`,
  15 tests; `tests/test_shop_personality_task_effects.py`, 1 test).

## Sources checked

- `services/shop_catalog.py` (specs, `_validate_duration`, `_revision`)
- `handlers/shop_panel.py` (natural duration, confirm re-evaluation)
- `services/shop_panel.py` (callback parsing, preview, labels)
- `services/shop_moderation_intake.py` (intake, reason text)
- `services/shop_moderation_intent.py` (30 s/366 d constants, `build_intent`,
  `validate_frozen_intent`, `execute_capability`)
- `services/shop_vote_lifecycle.py` (`_duration_until`, execution)
- `services/shop_vote_effects.py` (7-day fallback)
- `services/shop_grants.py`, `services/action_grants.py` (expiry storage)
- `services/shop_task_plan.py`, `services/shop_personality_effect.py`,
  `services/shop_avatar_effect.py`, `services/shop_votes.py`
- `web/api/shop.py`, `web/app.js` (checkout/model/UI limits)
- Telegram `restrictChatMember` documentation (30 s / 366 days)
- Prior evidence: `plans/features/epic-living-personality/evidence/shop-schedule-calendar-01.md`,
  `plans/features/epic-living-personality/evidence/review-calendar-r1.md`




---

## R2 verdict — corrected candidate `a4f8a2dfbad6f72ef75045b89fce75106a724091`

**APPROVED_FOR_RELEASE_PREPARATION** (base `f892c0358`; 2 commits on the same branch).

### Re-check of the former blockers

| Former blocker | Independent result |
|---|---|
| R-SHOP-DUR-01 unsafe 30 s minimum | **FIXED.** Catalog and effective product minimum are 60 s (`MODERATION_MIN_DURATION_SECONDS`); `_apply_moderation` recomputes `until_ts` from a fresh `send_now` after `verify_target`, then rejects any frozen term `< 60 s` with `duration_too_short` and refund instead of sending. Tests: legacy 30 s intent -> `VOTE_FAILED` + refund outbox + no Telegram restriction; 60 s -> executes full term; 45 s verification latency -> `until_date == send_now + 60` (no `661 != 706` stale-anchor). |
| R-SHOP-DUR-02 stale refusal texts | **FIXED.** `duration_bounds_text(spec, code)` renders the live `ProductSpec` range. Tests: 20/30 s -> "Минимум — 1 мин"; 400 days -> "Максимум — 366 дн."; no order created. |
| R-SHOP-DUR-03 duplicate 90-day panel caps | **FIXED.** Both `parse_callback` guards now reject only negative/zero shape, not >90 days. 91-day owner tier is selectable, and independently purchased through the real callback path: invoice 120 XTR, quote duration `7 862 400 s`, order created. The stale negative `999999999` assertion was removed; independent check: `parse_callback` returns a `start` action for it, while `-1` and unknown product still return `None`. |
| R-SHOP-DUR-04 absurd duration before payment | **FIXED.** `duration_is_representable()` rejects terms beyond year 9999 / signed-integer storage; `_validate_duration` raises `InvalidDuration` before quote. Real `Stack.order(..., 10**19)` raises `OfferUnavailable(INVALID_DURATION)` and queues no execution; 45-day control passes. Web tier save of `10**19` returns 422. |
| R-SHOP-DUR-05 residual 7-day vote-effect cap | **FIXED.** Capability-less fallback uses `MODERATION_MAX_DURATION_SECONDS` (366 days); test proves a 100-day legacy intent survives. |

### Verification counts

- Targeted: **77 passed** (`test_shop_duration_limits.py` 19 + `test_shop_moderation_intake.py` 19 + `test_shop_vote_lifecycle.py` 37 + 2 selected `test_shop_personality_task_effects.py`).
- Panel/web/intent/natural: **120 passed** (`test_shop_panel.py`, `test_shop_web.py`, `test_shop_moderation_intent.py`, `test_shop_natural_purchase.py`).
- `pytest -k shop`: **685 passed, 4 failed**; same four known names as the 657/4 baseline:
  `test_shop_durable::test_shop_moderation_grant_union_with_real_action_grants`,
  `test_shop_union_grants::test_union_real_grants_issue_consume_and_execute`,
  `test_shop_union_grants::test_union_emergency_stop_blocks_effect_and_refunds`,
  `test_shop_union_grants::test_union_revoked_grant_blocks_effect_and_refunds`.
- `git diff --check f892c0358..a4f8a2df...`: exit 0.
- Changed-file `py_compile` (all changed `.py` files): exit 0. Full-tree `compileall` was attempted but the review environment restarted during it; changed files and imported test paths are covered, so this is an environment gap, not a product failure.
- No product/test files were edited by the reviewer; candidate worktree remained clean.

### Owner-rule check

The remaining duration limits on these products are only:
1. Telegram's `until_date` window 366 days (documented; server-side cut-off is inherent), with
2. a 60 s minimum that includes a stated 30 s safety margin above Telegram's "<30 s becomes permanent" band, and
3. technical representability (signed integer storage and `datetime` rendering through year 9999, stated and enforced at the boundary).

No developer-invented product cap remains for personality, task, personality_vote or avatar; image generation is unchanged. Owner tier grids remain exact and saved settings are not rewritten.

### Residual non-blocking observations

- The corrected panel test no longer asserts `999999999` is invalid (correct) but does not explicitly assert it parses; the 91-day positive test covers the cap removal and the independent probe confirms `999999999` parses. Not a product defect.
- `services/shop_moderation_intent.MIN_RESTRICTION_SECONDS = 30` remains the platform absolute floor for parsing; every product execution path applies the 60 s catalog minimum and fails closed below it.

