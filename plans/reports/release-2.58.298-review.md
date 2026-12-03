# Release 2.58.298 — independent review

**Verdict: NEEDS_FIXES** (two concrete in-scope contract defects; see §7).
No product, test, plan or production change was made by this review. No push,
no deploy, no production/SSH, no real Stars. This file is the only change.

## 1. Exact candidate verified

| Item | Value |
|---|---|
| Product candidate | `5c3322a13` |
| Tree of candidate | `ed828bebf1bc53e2115709d36bc017827d90e854` — reproduced with `git rev-parse 5c3322a13^{tree}` |
| Worktree HEAD at review | `c10844c41` (docs-only commit on top of the candidate) |
| Docs delta above candidate | `git diff 5c3322a13 c10844c41`: 1 file, +197, `plans/reports/release-2.58.298-assembly.md` only |
| Base | `0c71bf462` = production 2.58.297, schema v57 (verified by running the base code: `user_version=57`, 57 migrations) |
| Candidate write scope | 52 files, +8562 / −519; no deleted files; no `media/**`, `.env*`, keys or secrets in the diff |

## 2. Tests actually run (this environment, Python 3.12, Node 24)

| Run | Result |
|---|---|
| Five feature suites + release seam (`test_shop_task_delivery_state`, `test_shop_panel_lifecycle_58`, `test_shop_adaptive_votes`, `test_shop_natural_purchase`, `test_shop_release_258298`) | **69 passed** |
| Broad set (`tests/test_shop_*.py` + `test_shop_web`, `test_action_grants`, `test_managed_directives`, `test_prompt_field_audit`, `test_evol018_prompt_audit`, `test_expression_isolation_followup`, `test_p0_prompts_core`, `test_direct_chat`, `test_direct_chat_handlers`) | **879 passed, 5 failed** |
| Same 5 tests on base `0c71bf462` (fresh base checkout, same interpreter) | **5 failed** — base identity reproduced, no NEW failure from the release |
| `compileall bot.py manage.py config services handlers web tests tools` | exit 0 |
| `node --check web/app.js` / `node tests/js/shop_ui_test.js` | exit 0 / `SHOP-UI-OK` |
| `python -m tests.routes_contract --check` | `CHECK OK` for both fixtures |
| `git diff --check` | exit 0 |

The 5 pre-existing failures (base and candidate, identical): 4 ×
`test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants` /
`test_shop_union_grants.py` union cases (`grant_unavailable` environment defect)
and `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface`
(`direct.base.synthesizer` has no admin surface). Not introduced by this release.

Test changes reviewed: `test_shop_panel.py`/`test_shop_release_258297.py`/
`test_shop_image_credits.py` only re-pin intentional behaviour/`>=57` (the
54→57 chain is still asserted exactly once); prompt-count pins are updated to
the measured 366/84/82; `test_shop_personality_task_effects.py` strengthens the
delivery oracle (scheduled ≠ delivered, restart no re-execution). No assertion
was weakened to obtain green.

## 3. Migration v58 (independently reproduced, real `DatabaseService`)

A **genuine v57 database** was produced by the base code (`0c71bf462`), then
copied and initialized with the candidate code:

| Check | Result |
|---|---|
| Fresh DB with candidate code | `user_version=58`; `shop_panel_drafts` + `idx_shop_panel_drafts_owner` + `idx_shop_panel_drafts_expiry`; `schema_migrations` 1..58 exactly once, 0 duplicates |
| Real v57 copy → candidate, first start | 0.4 s; `user_version=58`; new migration row exactly `(58, shop_panel_drafts_v58)`; rows 1..57 byte-identical to the v57 DB; 0 duplicates |
| Schema objects v57 → v58 | 294 → 297; **only added**: `shop_panel_drafts` + 2 indexes; nothing removed |
| Second start on the same DB | no-op (0.2 s); still 58 rows, one v58 row; an inserted draft row survived |
| Only migration added in the release | only `v58`; no other `MigrationStep`/`_SCHEMA_VERSION_*` additions in the diff |

## 4. Integration seams and money/security checks

- Natural purchase × durable draft across restart: a draft with a recognised
  description and stage `awaiting_duration` survives a new store instance on
  the same file; term selection yields a preview; confirm creates exactly one
  order; repeat is honest. (Release seam test, 2 passed.)
- Panel stage aging on the durable store: `_expire_due` includes
  `awaiting_duration`; parity with the in-memory store. Verified by the test and
  by reading the SQL list.
- Confirm idempotency: durable `claim_confirm` is a single conditional UPDATE
  (`stage IN ('preview','intake_preview') AND superseded=0`); double/concurrent
  callback creates one order/invoice; repeat after done is honest.
- Foreign/stale callbacks: ownership is checked by `(chat_id,user_id)` and token
  in both the callback guard and `by_token`; a foreign user gets an alert and no
  side effect; a superseded/expired token cannot confirm without recovery.
- Restart edits the same message: `session_message_id` is durable; confirm after
  a new store edits the registered message id (asserted).
- Task delivery with a real worker/directive runner: order stays `executing`
  after plan creation; becomes `delivered` only after the occurrence's steps are
  all `done`; skipped/failed/unknown with the default `stop_on_failure=true`
  settles through refund/attention; restart reconciliation marks delivered
  without re-executing. Free task is cancelled without refund/invoice.
- Money: admin purchase as a normal user does not enable bypass; admin bypass is
  global-admin only and creates no Stars charge; `request_refund` binds to
  `payment.charge_id`, writes the durable `requires_refund` ledger row and a
  pending `RefundRecord`, and is idempotent by key/version; the existing worker
  performs `refundStarPayment` on that charge.
- Emergency stop: only managed-action/directive/vote gates read `is_stopped`;
  ordinary chat/memory/vision do not. No test-flag bypass was added (only the
  default-enabled `SHOP_NATURAL_PURCHASE_ENABLED` operational switch).
- No new instruction/token quotas or context truncation: the only new numeric
  bounds are the classifier call's 8 s single-attempt timeout (an auxiliary
  LLM timeout, allowed) and display/size validation (base64 limit, tier price
  bounds ≥0). Existing prompt texts are unchanged; one new code prompt block is
  declared.

## 5. Preservation

| Item | Result |
|---|---|
| `media/**`, `.env.example`, keys/secrets | not in the diff |
| `config/settings.py` | one line differs: `APP_VERSION = "2.58.297"` → `"2.58.298"`; same byte length (53788), the rest of the line identical |
| Version pins | 2.58.298 in exactly 5 pin files / 9 occurrences: `config/settings.py` 1, `plans/docs/param-registry-round1025.meta.md` 1, `tests/test_q07_field_stats.py` 3, `tools/ui_mod_acl_m4b2_status_e2e.py` 3, `tools/ui_mod_acl_m4b3_status_e2e.py` 1 |
| Prompts | no existing prompt text changed; `services/shop_natural_purchase._SYSTEM_PROMPT` is a new block; `FACTORY_SET_SHA256_12` recomputed and pinned to the actual set; contract counts updated to the measured 366/84/82 |
| Schema | only additive v58; no data rewrite; v52..v57 migration names/rows preserved |
| Deleted files | none |

## 6. Visual check (both Playwright and Browser Use)

Real SPA (`web/index.html` + `web/app.js` + `web/static/*`) served over local HTTP,
Telegram initData stubbed, API responses shaped exactly like the server DTOs
(`/api/me`, `/api/shop/catalog`, `/api/shop/balance`, `/api/shop/orders`,
`/api/shop/admin/overview`, `/api/shop/admin/orders[/{id}]`).

- **Playwright** (Python/Chromium) at **1440×900** and **390×844**: storefront
  and admin products / orders + detail / active actions / finance / settings.
  `documentElement.scrollWidth == innerWidth` in every state; no element
  crossing the viewport; no page errors; no `initData=`, `hash=`, token or
  secret markers in the rendered text. (The only console error was the
  harness's generic `/api/status` mock missing `uptime_seconds` on the initial
  Status tab — unrelated to the changed shop surfaces.)
- **Browser Use** (`browser_exec`/`browser_screenshot`, independent browser) on
  the same URL at both viewports: storefront, admin products, orders and the
  order detail (buyer, financial state, refund “К возврату 150 ★”, content,
  history, ledger, refund button). Overflow 0 at both sizes; no secret markers;
  cards/tabs wrap without horizontal scroll on mobile.
- Honest gap: the visual harness uses server-shaped fixtures, not a live
  PostgreSQL/Telegram backend; the real FastAPI shop endpoints are covered by
  `tests/test_shop_web.py` in the 879-test run. Live Telegram E2E and real Stars
  are post-deploy checks (no candidate deploy was performed or allowed).

## 7. Findings

### BLK-01 — «Продолжить» dead-ends on a superseded/expired `awaiting_duration` draft
**Feature:** SHOP-INTERFACE-LIFECYCLE-01 × SHOP-NATURAL-PURCHASE-01 seam.
**Reproduced** on the exact candidate with the real handler + durable store:

1. ordinary request “бот, стань злым” → `awaiting_duration` draft + term chooser;
2. start another `/shop` product (or another request) → old draft `superseded`;
3. press «Назад» (`sp:bk:<token>`) on the old term message → superseded view;
4. press «Продолжить» (`sp:r:<token>`) → preview of a **default tariff**
   (`Срок: 1 час`, price) while the durable stage stays `awaiting_duration`;
5. press the preview's confirm → `Сначала выберите срок.`, no order/invoice;
   the term chooser is not offered again in that message.

For an **expired** draft, «Обновить» sets the stage to `preview` and confirm
creates an invoice for the default term without the user ever choosing it (the
preview does show the term/price, so no hidden charge).
**Expected:** «Продолжить»/«Обновить» re-offers the real catalog term chooser
(or a valid stage transition), and confirm works.
**Impact:** reproducible UI dead-end for the advertised recovery control and a
lost term question; recoverable via «Изменить»/reopening `/shop`, no wrong
charge, no data loss. This is the reason for NEEDS_FIXES under the stated scope
(«Продолжить»/«Обновить» is an explicit acceptance item).

### BLK-02 — unknown step with `stop_on_failure=false` auto-refunds instead of attention
**Feature:** TASK-ORDER-DELIVERY-01.
**Reproduced** with the real durable directive/order stacks: a two-step task
plan with `limits={"max_runs":1,"stop_on_failure":false}`; step 0 completes
`STEP_UNKNOWN` (`REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN`), step 1 completes
`STEP_DONE`. `complete_step` finishes the occurrence with
`delivery_confirmed=False` and `last_error=''`; settlement produces
`OrderStatus.FAILED` + `FinancialState.REFUND_PENDING` (`refund=pending`).
**Expected:** an unknown outcome (the external effect may already have happened)
must be `REFUND_ATTENTION`/attention, never an automatic full refund.
**Why it matters:** an automatic refund can pay back a task whose unknown step
actually executed; the default `stop_on_failure=true` path is correct and tested,
and the compiler prompt only documents `max_runs`, but the engine accepts
`stop_on_failure` from a model plan, so the path is reachable.
**Impact:** money-semantics defect on an edge plan shape; no double charge and
no false “delivered”. Fix: persist an unknown marker in the directive limits (or
inspect the completed occurrence's step states) and map it to attention in
`settle_directive` regardless of `stop_on_failure`.

### NB-01 — intake confirm can stay `submitting` after a crash
`_handle_intake_confirm` claims the durable draft but has no stale-claim release
(unlike `_handle_confirm`, which releases after 120 s). A crash between
`claim_confirm` and `mark_done` leaves the draft `submitting`; the next click
answers «Уже оформляю заказ» indefinitely. The created order (if any) still
executes via the worker; no money loss, UI only. Fix in the same corrective by
adding `release_stale_claim` or resuming from the intake session.

### NB-02 — admin refund does not stop an executing task
`POST /api/shop/admin/orders/{id}/refund` queues the correct Stars refund but
does not revoke the directive; a running task can continue after a refund. The
admin can cancel it separately through «Активные действия»; this is a process
decision, not a payment double-spend. Confirm whether refund should imply
cancel; otherwise document it.

### NB-03 — natural purchase classifier on every addressed direct message
`try_natural_purchase` performs one auxiliary LLM call (deadline 8 s, one
attempt, fail-open) before the normal answer. Acknowledged by the feature
report; not a hidden quota, and the emergency env switch exists. No action for
this release beyond monitoring latency/cost.

## 8. Verdict

**NEEDS_FIXES** — the candidate is otherwise well-formed (migration v58 is
additive and idempotent, the 5 failures are base-identical, the required money/
security/preservation/visual checks pass), but BLK-01 and BLK-02 are reproducible
contract defects in the released scope. After the narrow corrective, re-run the
five feature suites, the release seam and the broad set; BLK-01/BLK-02 need
regression tests (resume of `awaiting_duration`; unknown + `stop_on_failure=false`
→ attention).

No push, no deploy, no production/SSH, no real Stars were performed by this
review.
