# SHOP-CHECKOUT-UX-LIFECYCLE-01 — abandoned checkout lifecycle, late results and shop UX clarity

Basis: `a763df868eec9debe2c34aefe7c921d3be7d0616`.
Product candidate: `03a96c7668faac93c9f19e7712f8e3fdf9e83ad5`
(tree `69e0e0ccde165f225ffebafa24241d4a2dfa1117`) on
`feat/shop-checkout-ux-lifecycle-2026-12-15`; evidence commit is the child of
this candidate commit. No deploy, version/manifest bump, workflow/AGENTS edit
or production write was performed. No new tables/columns: existing
panel/intake lifecycle storage, existing scoped setting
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
   call is covered by deterministic tests and the prior real-model run.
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
   expired/stopped/replaced obligations are not shown as active; cancel/stop
   buttons include obligation identity and are distinguishable for multiple
   similar services; history and purchases show the same detail; chat timezone
   is used for Telegram timestamps (explicit UTC fallback only), browser-local
   time for Web.

## Follow-up fixes from independent visual re-verification (`afa9ec352`, `03a96c766`)

The independent visual executor's findings on `9e0fd9e8` are fixed in the
final candidate; each has deterministic plus rendered/simulated evidence:

1. **Image package prompt contradiction (High).** `ProductSpec.requires_prompt`
   is now explicit product metadata (default `False`; image package `False`).
   Web/Mini App prompt field/payload and server checkout validation both use
   `spec.requires_prompt` instead of a product-key special case. The package
   modal renders no prompt field, CTA is enabled, the real checkout request has
   `target: null`, and `test_prompt_required_metadata_controls_web_validation`
   overrides metadata to `True` to prove the shared metadata path still
   validates a real prompt-required product.
2. **Web/Mini App Active missing cancel/stop controls (High).** The shared
   order payload exposes `can_cancel`/`cancel_kind`/`cancel_label`; every live
   stoppable obligation renders an obligation-bound button that confirms, shows
   busy state, calls `POST /api/shop/orders/{order_id}/cancel`, surfaces
   errors/conflicts and reloads. The endpoint checks ownership (foreign 404),
   refuses paid orders honestly (409), and uses the same canonical
   `buyer_cancel_or_stop` effect seam as Telegram (`actor_source="shop_web"`,
   `cancel_active_session` record). Rendered click stops only the chosen
   personality, leaves other obligations intact, and records one effect cancel.
3. **Purchases status labels (Medium).** `presentation_status` combines the
   canonical order/payment/replacement facts with confirmed live effect state:
   active obligations show «Действует…»/«Идёт голосование», stopped show
   «Отменено», displaced show «Заменена новой услугой», and only genuinely
   completed rows show «Выполнено». Telegram `active_view` also excludes
   formally replaced obligations from Active while history/purchases retain the
   replaced label.
4. **Vote countdown (Medium).** Web/Mini App `active_until` for an open vote is
   resolved from the real `shop_votes` row `closes_at` (falling back only when
   the vote record is unavailable), not from the role quote duration; the
   rendered countdown shows ~10 minutes while the role TTL is 24h, and
   `test_vote_active_until_uses_real_vote_closes_at` asserts the exact
   `closes_at` value.
5. **Telegram chat scope / duplicate identity (Medium).** Active rows, main
   menu and buttons carry the chat scope/title (compact middle truncation,
   canonical order-bound callback data); identical personalities in different
   chats have distinct readable labels, and the active list excludes replaced
   rows using durable replacement facts.
6. **UTC vs chat timezone (Medium).** `_format_moment` renders the canonical
   chat timezone chain and labels a genuine fallback with `UTC`; active,
   purchases, status alert and status card all receive the same explicit
   `_now()` / `chat_id` so the absolute deadline and countdown share one
   canonical moment. `purchases_text`/`order_card_view` accept `now` for this
   shared contract.
7. **Purchases obligation identity / moderation grammar (Low/Medium).**
   `purchases_text` includes `order_detail` for every category; moderation
   detail uses «действие — имя» (e.g. «мут — Лёха») without inventing a
   Russian declension of arbitrary names.
8. **Builder evidence packaging.** `real-model` output is always round-tripped
   through JSON and recursively sanitized as quoted values (attempts 1–3 and
   the main file are valid JSON); the runner captures card/message text and
   keyboard rows; `render_shop_web.py` now runs the real FastAPI app/SQLite
   stand instead of synthetic API payloads/impossible global-personality
   fixtures; `README.md`/`identity.json`/`SHA256SUMS` are rebound to the exact
   final candidate and honest evidence verdicts.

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
- New shared contracts: `ProductSpec.requires_prompt`; Web order
  `can_cancel`/`cancel_kind`/`cancel_label` + `POST /api/shop/orders/{id}/cancel`;
  `presentation_status`, `buyer_cancel_or_stop`, `replacement_moments_for`;
  optional canonical `now` on `purchases_text`/`order_card_view`.
- Root README shop bullet updated; no changelog/evidence text placed in README
  main narrative.

## Deterministic and simulated verification

Evidence logs under `checks/` (all on final candidate `03a96c766`):

- `checks/new-lifecycle.txt` — `tests/test_shop_checkout_lifecycle_ux_2026_12_15.py`:
  **23 passed**; new JS `tests/js/shop_checkout_lifecycle_ux_test.js`:
  **SHOP-CHECKOUT-LIFECYCLE-UX-OK** and **SHOP-CHECKOUT-LIFECYCLE-CANCEL-OK**.
  Covers terminal expiry for all six products through the existing sweep,
  linked intake cancellation, 180s default/existing setting, bot-save vs
  buyer-activity renewals, ordinary chat/other participant non-renewal, stale
  callbacks/new explicit start, restart waiting/after expiry, late results
  after cancel/new checkout, real Direct model-call protection/cancel-during-
  call with lease, parallel buyers/topics, all product metadata, active display
  single deadline/distinct buttons, canonical now/timezone across purchases and
  card, Telegram active excludes replaced while purchases keeps the replaced
  label, Web API active/detail/cancel/stop and vote `closes_at`.
- `checks/targeted-lifecycle.txt` — existing panel/lifecycle/interface/release/
  natural-group/intake/pending suites: **287 passed, 1 failed**; the one failure
  `test_moderation_interaction_live_01.py::test_bot_mention_with_reply_target_uses_named_participant`
  is base-identical (documented in prior base evidence).
- `checks/web-ui.txt` — `test_shop_web.py`, web prepay clarify, visual-now, UI
  backend: **141 passed** (includes metadata-driven prompt, Web stop/cancel,
  truthful purchases labels, vote `closes_at`).
- `checks/js.txt` — all `tests/js/shop*.js`: **all passed** (including package
  prompt metadata, per-order cancel/stop loading/errors); `node --check
  web/app.js` OK.
- `checks/prompts.txt` — prompt baseline/audit/migrations/direct prompts/factory/
  registry/versioning: **171 passed, 1 failed**;
  `test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines`
  is an unrelated pre-existing lore_worker line-pointer failure (same one
  recorded as base-identical in prior evidence).
- `checks/import-compile.txt` — compileall + import smoke OK.
- `checks/base-comparison.txt` — baseline `a763df` lacks the new
  `resolve_panel_session_ttl` seam (and therefore cannot collect the new
  lifecycle test file; base behavior is also evidenced by prior base-identical
  failure records). Base-identical failures previously documented in
  `evidence/shop-natural-purchase-01/checks/base-identical-failures.txt`
  include `test_bot_mention_with_reply_target_uses_named_participant` and the
  two `moderation_interaction_live_230` no-progress tests; all reproduce
  identically on base.
- `checks/shop-broad.txt` — broad `tests/test_shop*.py`: **2301 passed**
  (0 failed; 332.41s, exact final product candidate).
- `checks/candidate-vs-prior-real-model.txt` — lifecycle-core modules are
  byte-identical between the prior real-model PASS candidate `9e0fd9e8` and
  final candidate `03a96c766`; changed files are checkout/display/UX/canonical-
  moment/Web-MiniApp/Telegram-active-replacement-filter only.
- `checks/real-model-provider-outage.txt` — final-candidate real-model run
  blocked by external provider balances/quotas (details below).

No tests were weakened/removed; intentional old-contract assertions updated for
terminal expiry (`test_shop_panel_lifecycle_58.py`, `test_shop_release_258298.py`,
etc.), new active button labels (`test_shop_panel.py`), and 2h idle-window
survival wording (`test_shop_interface_lifecycle_rev14.py`,
`test_shop_window_lifecycle_02.py`).

## Simulated Telegram panel checks (exact candidate)

`run_telegram_panel_checks.py` drives the real panel handlers, real SQLite
order store/catalog and fake Telegram transport boundary (no network, no
production). Result: `json/telegram-panel-checks.json` — **17/17 passed** on
`03a96c766`: duplicate identical personalities from two chats show both chat
titles and distinct order-bound buttons; active list excludes replaced
obligation; main menu shows chat scope; active/purchases/status alert all use
chat timezone (`Asia/Yekaterinburg`, `17:00` for `12:00 UTC`); purchases show
detail, stopped/replaced labels and active obligations not «Выполнено»;
moderation detail is «мут — Лёха». This is a deterministic simulated Telegram
surface, not the official Telegram client.

## Real-model populated-group simulator

Runner: `scripts/run_shop_checkout_lifecycle_semantic.py` (real product
Dispatcher/handlers/Direct L1/Writer/durable SQLite/virtual populated Telegram
and virtual clock; only Telegram transport, persona override storage and
external model boundary are simulated; production env loaded read-only inside
the process, no production DB/runtime writes, no secrets printed; report is
round-tripped through JSON and owner IDs are emitted as quoted
`owner-redacted`; captured card/message text and keyboards are included in
new attempts).

Prior exact lifecycle run on candidate `9e0fd9e8` (`attempt6-pre-followup-fix.json`):
**PASS**, all 4 scenarios (42 checks total: expiry/restart 16,
answer-before-expiry 6, parallel/unusable 14, cancel-during-model-call 6;
model host `nano-gpt.com` / `deepseek/deepseek-v4.1-flash-1017-uncensored`;
timestamp 2026-12-15T17:30:51 UTC). That runner version did not yet capture
card text/keyboards; captured surfaces are now produced by the current runner
and by the simulated panel evidence above.

Final exact candidate `03a96c766` run at 2026-12-15T19:54 UTC:
**FAIL — external provider outage, not a product assertion failure**
(`checks/real-model-provider-outage.txt`). No real semantic model response was
received: nano-gpt.com `/api/v1/chat/completions` returned HTTP 429 then HTTP
402 `insufficient_balance` (Available USD 0.006214, required USD 0.089963;
estimate includes up to 65536 output tokens), and fallback apinet.cloud
returned HTTP 403 `insufficient_user_quota`. The script's deterministic
fallback ran; scenarios requiring semantic classification therefore failed.
Retained as `real-model/attempts/attempt9-final-candidate-provider-outage.json`
and reflected honestly in `real-model/real-model-checkout-lifecycle.json`
(valid JSON, exact candidate identity, captured start-card surfaces where the
scenario reached them). Attempts 7 (`afa9ec35`) and 8 (`7ec710ee`) record the
same external outage; attempt 1–5 retain earlier failed/refined attempts.
Because the lifecycle-core modules are unchanged since the `9e0fd9e8` PASS
(equivalence evidence in `checks/candidate-vs-prior-real-model.txt`) and all
new UX/display/control changes are covered by deterministic, JS, simulated
panel and real-FastAPI rendered checks on the exact final candidate, the
real-model exact-candidate gap is recorded as an external blocker rather than
reported as PASS.

Actual paths exercised by the prior real-model PASS: abandoned checkout +
other participant chat + sweep expiry + restart + ordinary chat does not
resume + explicit fresh `/shop` start; answer before expiry after restart; two
parallel buyers with staggered expiry; semantically unusable answers (real L1
chose `service_action="unusable"`, durable guard 1→2, checkout stayed open and
uncorrupted, no order/invoice; deterministic tests cover third-consecutive
unusable terminal close); cancel during an in-flight real L1 response (late
result ignored, no revive/order/Writer). All scenarios respect virtual time
(no real waits).

## Rendered local UI evidence (real FastAPI/SQLite stand, non-official client)

`render_shop_web.py` runs the real product FastAPI app (`web.app.create_app`),
real shop routers, `ShopPaymentService`, `ShopConfigResolver`, `OrderService`,
`SQLiteShopStore`, `ShopModerationIntake`, `ShopVoteStore`/`ShopVoteLifecycle`,
real `web/shop.html` (shared `web/index.html` fragments), real `web/app.js`
and real `web/static` assets with `PRODUCT_SPECS` metadata. Only external
boundaries are simulated in the throw-away isolated process: synthetic
Telegram initData/Bot API/membership, isolated Stars success, fixed semantic
intent JSON, controllable external effect-liveness map, and in-memory
bot_settings/chat_params cache. Order/store/catalog/API/UI/SQLite are real; no
production storage/network is used. It captures local Chromium screenshots at
desktop 1280×900, mobile 390×844 and both `/web/shop` and `/web/#/shop`.

Result: `rendered/rendered-checks.json` on `03a96c766`, **0 page errors**;
12 PNGs: `storefront-desktop.png`, `storefront-mobile-390.png`,
`checkout-personality-desktop.png`, `checkout-image-package-desktop.png`,
`checkout-image-package-mobile-390.png`, `active-services-desktop.png`,
`active-services-mobile-390.png`, `active-after-cancel-desktop.png`,
`orders-desktop.png`, `orders-mobile-390.png`,
`web-admin-active-desktop.png`, `web-admin-orders-desktop.png` (plus
`rendered-checks.json`).

Checks from actual rendered DOM/API:
- storefront intro, product card explainer, personality modal how-to/examples;
- image package modal: zero prompt fields/labels, pack note 5, CTA enabled,
  real `POST /api/shop/checkout` body `product_key=image_generation`,
  `target=null` creates one real `awaiting_payment` order;
- Active: 7 rows match the real API active set; details/scope/chat names,
  moderation «мут — Лёха», vote countdown ~10 min using real
  `closes_at` (not the 86400s role TTL), no «Выполнено» in active; 5 live
  obligations have per-row «Остановить» buttons, avatar/vote do not; clicking
  the chosen personality button records one `shop_web` effect cancel, removes
  only that row, updates the notice and leaves other obligations intact;
- Purchases: 12 real orders with «Отменено» for stopped, «Заменена новой
  услугой» for displaced, «Выполнено» only for completed, active rows
  «Действует до…»/«Идёт голосование», new pending pack «Ожидаю оплату»;
- mobile overflow = 0px; `/web/#/shop` admin shell shares metadata, active
  count/buttons and truthful purchase labels.
This is an isolated local stand, not an official Telegram client; Telegram
menu/checkout/active copy/keyboards are additionally covered by deterministic
fake-bot tests and the simulated panel JSON (plus prior real-model cards).

## Visual/UX scope and gaps

- `visual_scope` applied: Telegram main menu/nested product cards/checkout
  cards/active services/history/purchases/status; Web/Mini App storefront
  product cards, checkout modal explanations/next-step, active/purchases lists,
  per-obligation stop/cancel controls. Copy follows existing product
  vocabulary, no new decoration/badges/numbering, essential consequences
  visible at decision time; no commercial terms hardcoded.
- Not performed by Builder: live Telegram «Тестовая» E2E (no authorized
  Telegram Web profile in this context), independent Reviewer acceptance,
  deployment/version bump, real Stars payment. These remain for the
  authorized Reviewer/DevOps flow after this candidate; no self-approval.
- Exact-candidate real-model run is externally blocked by provider balances
  (attempt9); prior PASS and lifecycle-code equivalence are documented above,
  and all new UX/display/control behavior is covered by deterministic,
  simulated and rendered checks on the exact candidate.
- Real-model simulator did not exercise priced Stars payment or auction
  (covered deterministically by existing suites).

## Retained evidence paths

- `README.md`, `identity.json`, `changed-files.txt`, `SHA256SUMS`
- `checks/` — production-root-cause, new-lifecycle, targeted-lifecycle,
  web-ui, js, prompts, import-compile, base-comparison, broad result,
  `real-model-provider-outage.txt`,
  `candidate-vs-prior-real-model.txt`
- `json/telegram-panel-checks.json`, `run_telegram_panel_checks.py`
- `real-model/real-model-checkout-lifecycle.json`,
  `real-model/attempts/attempt1.json` … `attempt9-final-candidate-provider-outage.json`
  (including `attempt6-pre-followup-fix.json` prior PASS)
- `render_shop_web.py`, `rendered/*.png`, `rendered/rendered-checks.json`
- `checks/base-comparison.txt`

Temporary local/browser/VPS work directories and the temporary candidate
tarball were created only for the run and are removed after copying compact
reports; retained evidence is compact JSON/logs/screenshots referenced above.
