# SHOP-CHECKOUT-UX-LIFECYCLE-01 — abandoned checkout lifecycle, late results and shop UX clarity

Basis: `a763df868eec9debe2c34aefe7c921d3be7d0616`.
Product candidate: `d5628f6b0ebc306094109199136f79ae434773ff`
(`feat/shop-checkout-ux-lifecycle-2026-12-15`; evidence commit is the child of
this commit). No deploy, version/manifest bump, workflow/AGENTS edit or
production write was performed. No new tables/columns: existing panel/intake
lifecycle storage, existing scoped setting
`shop.votes.session_ttl_seconds`, existing sweep and existing UX seams are
used.

## Production root cause (read-only inspection)

See `checks/production-root-cause.txt`. Sanitized facts: a group personality
draft opened 2026-12-14 20:57 UTC with description length 8, stayed active
8h40m across the 00:43 deploy/restart because the durable panel draft TTL was
24h, then an ordinary owner message at 05:36 UTC reached L1 with the stale
draft still reported as pending input. The old row was cancelled at 05:37 and
a fresh checkout succeeded at 05:39. The visible 2-minute window cleanup did
not govern the durable checkout wait or pending input.

## Fix (root causes)

1. **One short wait, terminal expiry** — `DEFAULT_SESSION_TTL_SECONDS` and
   `PANEL_SESSION_TTL` are 180s (3 minutes); the panel store reads the existing
   scoped `shop.votes.session_ttl_seconds` setting with the same valid range as
   `ShopVotePolicy` (`resolve_panel_session_ttl`). Ordinary/bot saves never
   renew `expires_at`; effective legacy deadline is `min(expires_at,
   updated_at + ttl)`. Only real buyer activity (`touch_activity`/explicit
   `touch_activity=True`) renews the wait. Expiry is terminal (`stage=expired`,
   revision bump, old window edited to a non-interactive card and detached);
   expired rows cannot be activated, cancelled or resumed. The existing
   `sweep_shop_windows` maintenance pass performs the durable expiry; no new
   scheduler/timer family was created.
2. **Complete checkout lifecycle** — `expire_sessions` only expires
   collecting/preview waits and never `purchasing`; `expire_due_drafts` skips
   `submitting`, `tier_resolving`, `checkout_choice_applying` and protected
   in-flight calls; expired intake sessions cannot be described/edited/restored
   (`_expired_outcome`, filtered `latest_open_session`/`session_by_prompt`,
   guarded snapshot restore); expiry sweep cancels linked collecting intake
   (never a real purchasing/purchased one) and leaves payments/orders intact.
   `SessionStore`/SQLite logical reads honour expiry; superseded overdue rows
   are terminal too.
3. **Late results and in-flight calls** — a process-local active-call lease
   (`begin_checkout_processing`/`finish_checkout_processing`) protects the
   checkout from logical timeout/sweep/window retirement while a model or
   external call is really running, then releases it; crash/restart clears it
   and does not revive expired state. Direct L1 tokens are attached only when
   the service branch will consume them and always cleared in `finally`.
   `execute_service_request` checks the session token + revision binding:
   cancelled/expired/replaced sessions silently ignore a stale model result
   (no preview/order/invoice/stale refusal). Cancellation during a real model
   call is covered by both deterministic and real-model scenarios.
4. **Semantic unusable answers** — model-decided `service_action="unusable"`
   (normalized in the existing closed service-action set and explained in the
   existing L1 service addendum + open-checkout context) re-asks the same
   question with a durable `clarify_guard`; after 3 consecutive no-progress
   unusable answers to the same question, the checkout is cancelled gracefully
   (nothing charged/launched). Meaningful progress or a changed question resets
   the guard. No phrase dictionaries/regexes were added. Ordinary/independent
   messages remain on the normal Direct/Writer path (existing 2.58.350 behavior
   preserved).
5. **Participant/topic isolation** — live pending context and expiry stay
   scoped by buyer/chat/topic; other participants, ordinary chat, bot saves and
   other checkouts neither extend nor mutate the buyer's checkout; two buyers
   and forum-topic/private scopes remain independent.
6. **Shop UX clarity (Telegram + Web/Mini App)** — one product metadata source
   `ProductSpec.explainer/how_to/examples` rendered by Telegram product cards,
   home intro and Web/Mini App catalog/checkout modal; no hardcoded prices or
   commercial conditions; personality choice distinguishes immediate vs vote;
   moderation vote conditions/server prices remain server-driven; image
   generation balance/free limit described from server; checkout shows what
   the next click does (server preview/confirm vs invoice/free) and the
   existing step/price/back/cancel actions.
7. **Active services display (Telegram + Web/Mini App)** — `order_detail`
   gives a compact human identity for personality, task, moderation, avatar,
   vote; active lines carry one canonical deadline + countdown from the same
   `active_until`, scope and actual live state; duplicate dates removed;
   expired/stopped obligations are not shown as active; cancel/stop buttons
   include obligation identity and are distinguishable for multiple similar
   services; history shows the same detail; chat timezone is used for Telegram
   timestamps (explicit UTC fallback only), browser-local time for Web.

## Contracts / integration notes

- Touched `services/direct_l1.py` minimally (add `SERVICE_ACTION_UNUSABLE` to
  the closed service-action set/export); a parallel
  `SHOP-UNIVERSAL-SELF-CODE-READ-01` lane also edits this file — reconcile the
  one-line set/export addition on merge.
- `services/chat_prompts.py` adds the unusable explanation to the existing
  dynamic `DIRECT_L1_SERVICE_ACTION_ADDENDUM` (not Personality Core/Style or
  owner-authored prompt bytes).
- No schema migration; existing `reply_target_json` blob carries
  `clarify_guard`, existing `shop_panel_drafts` stage `expired` is used.
- `resolve_panel_session_ttl` and the intake policy share the same setting key
  and valid range (60s..7d, default 180s); no independent limit entity.
- README shop bullet updated; no changelog/evidence text placed in README main
  narrative.

## Deterministic verification

Evidence logs under `checks/`:

- `checks/new-lifecycle.txt` — new `tests/test_shop_checkout_lifecycle_ux_2026_12_15.py`: **19 passed**; new JS `tests/js/shop_checkout_lifecycle_ux_test.js`: **SHOP-CHECKOUT-LIFECYCLE-UX-OK**. Covers all six products' terminal expiry through the existing sweep, linked intake cancellation, 180s default/existing setting, bot-save vs buyer-activity renewals, ordinary chat/other participant non-renewal, stale callbacks/new explicit start, restart waiting/after expiry, late results after cancel/new checkout, real Direct model-call protection/cancel-during-call with lease, parallel buyers/topics, all product metadata, active display single deadline/distinct buttons, Web API payload active/detail fields.
- `checks/targeted-lifecycle.txt` — existing panel/lifecycle/interface/release/natural-group/intake/pending suites: **287 passed, 1 failed**; the one failure
  `test_moderation_interaction_live_01.py::test_bot_mention_with_reply_target_uses_named_participant` is base-identical (documented in prior base evidence).
- `checks/web-ui.txt` — `test_shop_web.py`, web prepay clarify, visual-now, UI backend: **136 passed**.
- `checks/js.txt` — all `tests/js/shop*.js`: **all passed** (including new lifecycle UX JS); `node --check web/app.js` OK.
- `checks/prompts.txt` — prompt baseline/audit/migrations/direct prompts/factory/registry/versioning: **171 passed, 1 failed**; `test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines` is an unrelated pre-existing lore_worker line-pointer failure (same one recorded as base-identical in prior `shop-universal-params-integration-01` evidence).
- `checks/import-compile.txt` — compileall + import smoke OK.
- `checks/base-comparison.txt` — baseline `a763df` lacks the new `resolve_panel_session_ttl` seam (and therefore cannot collect the new lifecycle test file; base behavior is also evidenced by prior base-identical failure records). Base-identical failures previously documented in `evidence/shop-natural-purchase-01/checks/base-identical-failures.txt` include `test_bot_mention_with_reply_target_uses_named_participant` and the two `moderation_interaction_live_230` no-progress tests; all reproduce identically on base.
- Broad `tests/test_shop*.py` result: 2292 passed in `checks/shop-broad.txt` (0 failed; 646s, exact final product candidate).

No tests were weakened/removed; intentional old-contract assertions updated for terminal expiry (`test_shop_panel_lifecycle_58.py`, `test_shop_release_258298.py`, etc.), new active button labels (`test_shop_panel.py`), and 2h idle-window survival wording (`test_shop_interface_lifecycle_rev14.py`, `test_shop_window_lifecycle_02.py`).

## Real-model populated-group simulator

Runner: `scripts/run_shop_checkout_lifecycle_semantic.py` (real product
Dispatcher/handlers/Direct L1/Writer/durable SQLite/virtual populated Telegram
and virtual clock; only Telegram transport, persona override storage and
external model boundary are simulated; production env loaded read-only inside
the process, no production DB/runtime writes, no secrets printed).

Final exact candidate run on the product host effective model config
(`nano-gpt.com` / `deepseek/deepseek-v4.1-flash-1017-uncensored`):
**PASS** on exact candidate `9e0fd9e82cefc6e3d744b0394c688c74d185c334`: all 4 scenarios PASS (42 checks total: expiry/restart 16, answer-before-expiry-after-restart 6, parallel/unusable 14, cancel-during-model-call 6).

Report: `real-model/real-model-checkout-lifecycle.json` (timestamp
2026-12-15T17:30:51 UTC; model host `nano-gpt.com`, model
`deepseek/deepseek-v4.1-flash-1017-uncensored`). Earlier failed attempts are
retained under `real-model/attempts/`: attempt1 (harness expiry assumption + L1
guidance missing explicit unusable rule), attempt2 (3 scenarios PASS, cancel
scenario harness did not hold the dedicated L1 `_post` response; fixed in
`d5628f6b0`), attempt3 (50/50 semantic variance: real L1 accepted one ambiguous
creative phrase as description; guidance strengthened to reject nonsense
without inventing meaning in `49fc01537`, plus model-declared
`needs_clarification` on a checkout answer is now handled through the same
bounded guard in `ac9113bdc` and the scenario accepts permitted ordinary-chat
classifications), attempt4/attempt5 focused diagnostics retained for the
guidance/clarification refinement; only the final exact-candidate run is
reported as PASS, nothing was hidden or retried until luck without product
change.

Actual paths exercised with the real model: abandoned checkout + other
participant chat + sweep expiry + restart + ordinary chat does not resume +
explicit fresh `/shop` start; answer before expiry after restart; two parallel
buyers with staggered expiry; semantically unusable answers (real L1 chose
`service_action="unusable"`, durable guard 1→2, checkout stayed open and
uncorrupted, no order/invoice; the third message was handled without
corruption/order; deterministic tests cover third-consecutive-unusable terminal
close); cancel during an in-flight real L1 response (late result ignored, no
revive/order/Writer). All scenarios respect virtual time (no real waits).

## Rendered local UI evidence (non-official stand)

`render_shop_web.py` served the real `web/shop.html` (shared `web/index.html`
fragments), real `web/app.js` and real `web/static` CSS with deterministic
synthetic API payloads/metadata from real `PRODUCT_SPECS` and captured local
Chromium (Playwright) screenshots at desktop 1280×900 and mobile 390×844:
`rendered/storefront-*.png`, `rendered/checkout-personality-desktop.png`,
`rendered/active-services-*.png`, `rendered/rendered-checks.json`.

Checks from actual rendered DOM: storefront intro, product card explainer,
modal how-to/examples/next-step note present; active desktop/mobile rows show
two distinct personalities with detail/scope, exactly one "Действует до" and
one "осталось" per row (no duplicated date), human status "Действует";
mobile horizontal overflow = 0px. This is a fixture stand, not an official
Telegram client; Telegram menu/checkout/active copy/keyboards are covered by
deterministic rendered fake-bot tests and real-model simulator cards.

## Visual/UX scope and gaps

- `visual_scope` applied: Telegram main menu/nested product cards/checkout
  cards/active services/history; Web/Mini App storefront product cards,
  checkout modal explanations/next-step, active/purchases list. Copy follows
  existing product vocabulary, no new decoration/badges/numbering, essential
  consequences visible at decision time; no commercial terms hardcoded.
- Not performed by Builder: live Telegram «Тестовая» E2E (no authorized
  Telegram Web profile in this context), independent Reviewer acceptance,
  deployment/version bump, real Stars payment. These remain for the
  authorized Reviewer/DevOps flow after this candidate; no self-approval.
- Real-model simulator did not exercise priced Stars payment or auction
  (covered deterministically by existing suites); it exercised owner-free
  checkout lifecycle semantics and real semantic decisions.

## Retained evidence paths

- `README.md`, `identity.json`, `changed-files.txt`, `SHA256SUMS`
- `checks/` — production-root-cause, new-lifecycle, targeted-lifecycle,
  web-ui, js, prompts, import-compile, base-comparison, broad result
- `real-model/real-model-checkout-lifecycle.json`,
  `real-model/attempts/attempt1.json` … `attempt5-clarify-fix-focus.json`
- `render_shop_web.py`, `rendered/*.png`, `rendered/rendered-checks.json`

Temporary local/browser/VPS work directories and the temporary candidate
tarball were created only for the run and are removed after copying compact
reports; retained evidence is compact JSON/logs/screenshots referenced above.
