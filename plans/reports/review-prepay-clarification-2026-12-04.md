# Independent review — LP-CLARIFY-PREPAY-01

- Candidate: `38a0e8f1cf518b940481b1d2cc1b3864204342d0` (`feat(shop): ask and re-run the task plan before payment`)
- Branch / base: `feat/shop-prepay-clarify-2026-12-04` / `ff99881993443a6fd991b46288d702be6979a7c4`
- Reviewed worktree: `...\WorkspaceData\worktrees\c742e4de9e92c489\SHOP-PREPAY-CLARIFY-01-aec74b8b8eba-c703af26` (read-only; probes in `%TEMP%\opencode`)
- Reviewer: independent Reviewer subagent, 2026-12-04
- Task row: `LP-CLARIFY-PREPAY-01`, parent `LP-ARCH-CORRECTIVE-01` (read-only from `plans/workflow.db`)

## Verdict

**NEEDS_FIXES** — the Telegram panel and legacy `/shop buy` path are correct, side-effect free before
payment and independently proven, including the frozen-plan reuse by `TaskEffect`. There is **one
blocking gap**: the web/Mini App checkout (`web/api/shop.py`) is also a real paid task surface and it
still creates an order + Stars invoice for a task with a missing parameter, leaving the post-payment
`task_parameters_required` → refund safety net. That directly violates the task acceptance
(“A missing parameter produces a question before any payment … no refund occurs for a merely
incomplete request”), which is not restricted to the Telegram panel.

## Blocker

### PREPAY-F1 — web/Mini App task checkout still charges an incomplete request and refunds it

**Expected.** The task acceptance is unconditional: a missing parameter produces a question **before
any payment**, and **no refund occurs for a merely incomplete request**. The owner source says the same
without a surface restriction: “Недостающие обязательные параметры уточняются до оплаты или запуска
действия” (`plans/owner_inputs/2026-12-04-epic-executors-and-stars.md`, Дополнение 2 §4; Дополнение 3
§5–§6: “При необходимости бот запрашивает уточнение непосредственно в конфе”; the Mini App is an
explicit purchase surface in §6/§12).

**Actual.** `web/api/shop.py::shop_checkout` (line 1179) → `_create_order_quote` (`create_draft` line
1053, `freeze_quote` line 1088) → `_checkout_response` (line 1104) creates a real order and a Stars
invoice for `product_key="task"` **without ever calling the planner**. `quote.terms["target"]` contains
only `{"text": …}` and no `plan`. After payment `TaskEffect._resolve_plan`
(`services/shop_task_effect.py:267`) sees no frozen plan, calls the compiler, and a `needs` outcome is
turned into `ShopEffectFailed("task_parameters_required:<parameter>")` (line 284); settlement then
fails the paid order and leaves `REFUND_PENDING` — the exact defect this task exists to remove.

**Independent evidence (candidate code, real web checkout route).** Probe through the existing
`tests/test_shop_web.py` harness (TestClient, real `ShopPaymentService`/`OrderService`, real catalog;
only the provider is the test provider):

```text
POST /api/shop/checkout
{"product_key":"task","target":{"text":"передай это Лёше"},"duration_seconds":0}

status        = invoice_created
amount_xtr    = 50
order_id      = 299441a0616b49989134bda7954c913a
terms keys    = [... 'payload','target', ...]          # no 'plan'
target        = {'text': 'передай это Лёше'}           # no plan, no question
```

No `clarification`/question appears in the response, and an invoice is created. On this base the
post-payment failure/refund path is already proven by the replan review and by test 4 of the new file
(real worker: FAILED + REFUND_PENDING, 0 directives), so the two halves connect on the same real
`TaskEffect` seam.

**Impact.** A buyer using the Mini App/web surface is charged for a merely incomplete request and then
refunded; the Telegram fix does not cover the same product on a live payment path. This is a product
/ financial contract failure, not a cosmetic gap.

**Minimal correct fix (reuse the existing seam, no new pipeline).**
1. In `shop_checkout`, for `ProductKey.TASK` with a live planner, call the already-public
   `service.compile_task_plan(...)` **before** `_create_order_quote`; on
   `PlanClarificationRequired` return a typed `clarification_required` response with the question and
   **create no draft/quote/invoice**. The client merges the answer into the target text and re-submits;
   the re-submit recompiles and only a real plan reaches the quote/invoice. This mirrors the panel
   behaviour and reuses `TaskPlanRequest` through `ShopPaymentService`.
2. If the Mini App UI cannot be extended in this task, close the web task checkout with a clear
   “уточните параметры в чате” response and **no order/invoice** until the clarification response is
   wired. Do not hold the payment and rely on the refund net.

**Required proof after the fix.** A web checkout of an incomplete task returns the question with zero
`shop_orders` rows and zero invoices; the answer recompiles and only then invoices; and a paid web
task with a `needs` outcome no longer produces `task_parameters_required`/`REFUND_PENDING`.

## Per-item evidence (Telegram path)

### 1. Pre-payment compile has no side effects — all seven `needs` kinds and an impossible plan

Independent probe (not the Builder test) instrumented `create_draft`, `freeze_quote`,
`create_invoice` and `authorize_free` and ran the real panel handlers for
`sorted(CLARIFICATION_PARAMETERS)` = `addressee, content, duration, other, target_message, time,
timezone`:

```text
for each kind: orders == [] ; invoices == [] ;
counters == {"draft":0,"quote":0,"invoice":0,"free":0}
card shows the model question; buttons = [Назад, Изменить, Отмена] (no Подтвердить/Оплатить)
```

A truly impossible plan was also probed with the **real compiler**
(`build_llm_compiler` + an LLM returning `"{not a json plan"`), not the scripted `None`: it made two
bounded calls, raised `TaskPlanUnavailable`, produced no draft/quote/invoice/authorization, and the card
showed “Не удалось собрать поручение”. `_task_target` (`services/shop_service.py:377`) runs before
`create_draft` (line 726) and only mutates a local target dict. No order row exists before the answer
for any kind.

### 2. Frozen plan is genuinely reused by the paid `TaskEffect`; no second compile

Probe on a panel-created order: `quote.terms["target"]["plan"]` contains the exact plan returned at
confirm; `TaskEffect._resolve_plan(order, text)` with a compiler that raises on any call returned that
frozen plan and made **0** compiler calls (the panel planner was called exactly once, at confirm).
Control: an order without a frozen plan **does** consult the compiler (and fails closed as
`task_compiler_failed`). `_target`/`_plan_from_target` (`services/shop_task_effect.py:76/98`) read the
frozen mapping; the stored order survives the SQLite JSON round-trip (the probe reads `list_by_user`,
not the in-memory object). `start_purchase` receives `task_plan` and `_task_target` short-circuits on
`precompiled`, so there is no plan/price drift between the frozen quote and execution.

### 3. Durable `awaiting_clarification` behaviour

- The stage is persisted and recoverable: `ACTIVE_STAGES`/`RECOVERABLE_STAGES` and the stale-expiry
  update include `awaiting_clarification` (`services/shop_panel_store.py:72`, `:394`).
- The question card keeps the original description/term and the real price when the catalog can
  evaluate it; it shows **no confirm button** (`clarification_view` → `preview_view(...,
  allow_confirm=False)`), only Back/Edit/Cancel.
- Answer handling (`_consume_pending_session` → `_recompile_clarified_task`,
  `handlers/shop_panel.py:936`) merges the answer into the original description
  (`f"{base}\n\nУточнение: {extra}"`) and recompiles through the **same** planner; a still-missing
  parameter is asked again; a complete plan returns to `preview`, and **no order/invoice exists after
  the answer** — an explicit confirm is still required (independent probe and test 1).
- Cancel (`sp:x`) cancels the durable session, edits the card to “отменено”, leaves no question and no
  order; a stale confirm can no longer claim it. Back (`sp:bk`) pops/cancels the session, re-renders
  the product card and leaves no active question; probed independently for both.
- Re-entry: `claim_confirm` is a CAS restricted to `preview`/`intake_preview`
  (`services/shop_panel_store.py:508`); a done/cancelled/clarification session cannot create a second
  order (test 6: one order, one invoice, planner called once).
- The legacy `/shop buy task …` path resumes in the same durable card (`open_task_clarification`),
  and an answer reaches `preview` before any charge (test 9; handler probe).

### 4. No lexical mechanism, no invented ids, no new limits, no prompt changes, no weakened guards

- No keyword/synonym/phrase matching: the missing parameter is a closed model-produced enum
  (`CLARIFICATION_PARAMETERS`) and the question text is model output; `_task_text` only reads
  structured payload aliases (same list as `normalize_product_payload`), and `_merge_clarification`
  only appends text. `TaskPlanRequest.order_id = "prepay"` is a log-only stand-in, never persisted or
  used as an identity; it grants nothing.
- No new limits/budgets: the only planner bound is the pre-existing `L1_MAX_CALLS_PER_LEG` contour;
  no new caps or truncation were added.
- No prompt/pin edits: the diff touches 8 files; `services/shop_task_plan.py` adds constants/classes
  outside `SHOP_TASK_PLAN_SYSTEM_PROMPT`, and the prompt string/registry/seal/pins are unchanged. No
  existing test was modified/deleted/skipped; the only test change is the new file.
- No weakened guards: the existing scope/execution/price/conflict/avatar/ACL checks are intact; the
  panel `preview_view` defaults keep the old behaviour, and `awaiting_clarification` is conservatively
  refused by `_handle_confirm` until the answer is processed.

### 5. Web/Mini App decision

**(a) Blocking gap inside this task.** The task scope sentence names the implementation surface (“the
existing chat/shop session”), but the acceptance sentence is a product/financial contract and the owner
source does not limit it to Telegram. The Mini App is an explicit purchase surface and must ask in the
chat for missing parameters. Therefore the correct outcome is not to call the web path out of scope and
claim the task DONE; it is PREPAY-F1 above. If the orchestrator insists on a separate task, this task's
acceptance must be explicitly narrowed and the web path registered before any DONE — but the reviewer's
verdict against the current task row remains NEEDS_FIXES.

### 6. Tests (how they passed)

- New file: **15 passed** on the candidate.
- Base `ff9988199` + new file: **14 failed, 1 passed** (the one pass is the pre-existing paid-refund
  guard, test 4). The failures are the new API/behaviour, not a weakened assertion.
- Targeted set (`new file + test_shop_panel + test_shop_panel_lifecycle_58 + test_shop_replan_recovery
  + test_shop_personality_task_effects + test_shop_task_delivery_state + test_shop_web`): **193
  passed**.
- Broad `pytest tests -k shop`: **685 passed, 4 failed**. The four are
  `test_shop_durable::test_shop_moderation_grant_union_with_real_action_grants`,
  `test_shop_union_grants::test_union_real_grants_issue_consume_and_execute`,
  `test_union_emergency_stop_blocks_effect_and_refunds`,
  `test_union_revoked_grant_blocks_effect_and_refunds` — reproduced identically on the base
  (`grant_unavailable` from the wall-clock fixture), so they are the known union-durable baseline
  failures, not candidate regressions.
- The new tests are honest: test 1 asserts the question text, the absence of confirm buttons, the
  original description surviving, zero orders/invoices, the merged recompile, and the explicit confirm;
  the scripted planner has exactly three answers, so a hidden second compile inside `start_purchase`
  would raise and fail the test. Test 4 uses the real worker/TaskEffect and asserts
  `FAILED`/`REFUND_PENDING`/0 directives. No assertion was weakened or deleted.

## Non-blocking residuals

- **N1 — addressee merge dependency.** This base has no `services/addressee_resolution.py`, so a real
  addressed task (“передай это Лёше”) can ask again after the answer because the roster seam returns
  `None`; it never charges. The candidate must not be released standalone as complete clause 12: merge
  the approved LP-ADDRESSEE-01 slice so the answer resolves. The seam itself is correct and the
  scripted seven-kind test is a valid seam test.
- **N2 — paid-term anchor.** The frozen plan's `expires_at` is computed at confirm/pre-payment
  (`_plan_expiry`), so an interval plan’s paid term starts at compilation, not activation; the
  shortfall is bounded by the 15-minute reservation `reservation_until` (a later payment is refused
  and no money is captured) and is disclosed in the docstring. It is a small, bounded under-delivery;
  re-anchor at activation if the owner’s term contract is strict.
- **N3 — `core_text` alias inconsistency.** `services/shop_service._TASK_TEXT_KEYS` includes
  `core_text`, but the `/shop buy` handler’s alias list (`handlers/shop.py`, PlanClarificationRequired
  branch) omits it. A task reaching clarification through a target that carries only `core_text` would
  show an empty original description and merge the answer into empty base text. Low impact (the
  documented legacy form is `prompt=`), one-line fix.
- **N4 — plan provenance on the web (pre-existing).** `normalize_product_payload` accepts a
  client-supplied `plan` and `build_quote` freezes `terms["plan"]`; `TaskEffect` already trusted it on
  this base. The candidate does not introduce this, but the pre-payment freeze would be more auditable
  with a server-side plan-origin marker. Not a regression of this commit.
- **N5 — preview detail (pre-existing).** After the answer the card shows the description/price, not the
  compiled action/addressee/term; the plan is only frozen at confirm. This is outside the task
  acceptance, but the owner’s “предварительное описание действия, адресата, срока” is still not fully
  visible in the card.

## Gaps / unverified

- No live Telegram E2E was run: the changed surface is a Telegram inline-card and the deterministic
  text/button/state behaviour is covered by the handler tests and independent probes above; a live paid
  purchase would require real Stars and is not appropriate for review. The live visual/interaction
  check remains a post-deploy/controlled check if the release proceeds after PREPAY-F1.
- No deployment, production identity or health verification was performed or is claimed.
- The web probe used the existing TestClient harness with the test provider; it proves the route and
  order/invoice side effects, not a real Mini App render.

---

## r2 verdict — PREPAY-F1 web checkout (2026-12-04)

- Candidate: `2614b366e77f5e2274a4e02c3a948ba4e510967a` (`fix(shop-web): compile the task plan before any web invoice`)
- Branch / base: `feat/shop-prepay-clarify-2026-12-04` / `ff99881993443a6fd991b46288d702be6979a7c4`; previous candidate `38a0e8f1c`
- Worktree: the existing `...SHOP-PREPAY-CLARIFY-01-aec74b8b8eba-c703af26` (read-only; probes in `%TEMP%\opencode`)
- Reviewer: independent Reviewer subagent, 2026-12-04 (bounded re-review; Telegram path proof reused)

### Verdict

**APPROVED_FOR_RELEASE_PREPARATION** — PREPAY-F1 is closed. The web/Mini App TASK checkout now
compiles through the same public `ShopPaymentService.compile_task_plan` seam the Telegram panel
uses, **before** any draft/quote/invoice. A missing parameter yields a typed
`clarification_required` with zero financial rows; the answer recompiles and only then quotes;
the successful plan is frozen into `quote.terms["target"]["plan"]` and reused by `TaskEffect`
without a second compile. No new material defect was found in the changed surface.

### What changed

- `web/api/shop.py`: `_prepare_task_plan()` runs before `_create_order_quote()`; typed
  `_clarification_response` / `_plan_unavailable`; the compiled plan is injected into the
  normalized target only for `ProductKey.TASK`; `shop_checkout` returns the typed response
  without creating anything.
- `bot.py`: the existing compiler instance is passed as `task_planner=_task_compiler` to the
  single `ShopPaymentService` installed by `setup_shop` — the same singleton `get_shop_service()`
  serves the web route, so production has the planner on the web path.
- `handlers/shop.py`: the legacy `/shop buy` clarification alias list now also reads `core_text`
  and `request` (previous N3).

### Independent evidence (own instrumented probe, not the Builder tests)

Real FastAPI route, real `ShopPaymentService`/`OrderService`/catalog, test provider, plus
class-level counters on `create_draft`, `freeze_quote`, `create_invoice`, `authorize_free`:

```text
7 needs kinds -> status=clarification_required, parameter=<kind>, question from planner stub,
                 orders=[], invoices=[], counters={draft:0, quote:0, invoice:0, free:0},
                 exactly 1 planner call
planner missing / TaskPlanUnavailable / generic exception / empty plan
              -> status=plan_unavailable, same zero counters, no order_id/invoice_link
complete request -> invoice_created, amount_xtr=50, 1 order, 1 invoice, 1 planner call,
                 frozen plan == server plan; a client-supplied target.plan is overwritten
answer path    -> first: clarification_required, 0 orders/invoices;
                 second: planner called with the exact merged text -> invoice_created;
                 payment credited+enqueued; stored order's `_resolve_plan` returns the frozen
                 plan with a compiler that raises -> 0 compiler calls; not FAILED/REFUND_PENDING
control        -> same order with target.plan stripped -> compiler is consulted and the needs
                 outcome reproduces `task_parameters_required` (the refund reason), so the
                 oracle would fail a wrong implementation
free task      -> price 0: authorized_unpaid, no invoice, ZERO_PRICE, frozen plan
base RED       -> same request on ff9988199: invoice_created, amount_xtr=50, 1 order, 1 invoice,
                 no plan in terms (the original PREPAY-F1 defect)
```

### Tests (how they passed)

- New web file + Telegram prepay file + `tests/test_shop_web.py`: **66 passed**.
- Candidate `pytest tests -k shop`: **696 passed, 4 failed**.
- Base `ff9988199` `pytest tests -k shop` (read-only worktree): **670 passed, the same 4 failed**.
  The four are the known union-durable baseline:
  `test_shop_durable::test_shop_moderation_grant_union_with_real_action_grants`,
  `test_union_real_grants_issue_consume_and_execute`,
  `test_union_emergency_stop_blocks_effect_and_refunds`,
  `test_union_revoked_grant_blocks_effect_and_refunds` — identical on base, no new failure.
- Delta **+26 passes = 11 new web + 15 Telegram prepay** tests (collect confirms 26).
- New web tests (11) are honest: the question text comes from the scripted planner (a hardcoded
  wording would fail), the exhausted stub would fail any hidden second compile, and the zero
  order/invoice assertions read the real store/fake bot.
- Modified existing web tests: **5 functions** touched (not four) — `test_missing_price_product_is_free...`,
  `test_payload_keys_accept_shared_and_legacy_forms`, `test_admin_bypass_missing_price...`,
  `test_admin_orders_journal_filters_and_detail`, `test_admin_refund_queues...`. Every change adds
  a planner stub and/or the now-required description; assertions are kept or strengthened (the
  refund test adds `assert free["status"] == "authorized_unpaid"`). No charge/refund assertion was
  weakened or deleted; free/admin semantics (authorized_unpaid, no invoice) remain asserted.

### The four stated limits, judged

1. **Mini App fallback message** — legitimate bounded answer, not a gap. The server returns
   `clarification_required` / `plan_unavailable` with a user-facing `message`; the existing
   `web/app.js` `shopStartCheckout` else-branch renders `resp.message`, keeps the checkout modal
   open and creates nothing. The user edits the description and resubmits, which re-runs the same
   compile. A dedicated answer field is optional UX, not a financial gap.
2. **No planner / planner failure closes the web TASK checkout** (`plan_unavailable`, “уточните в
   чате”) — honest, zero order/invoice. Production installs the same compiler in `bot.py`
   startup, so the normal path is unaffected; the close path is a failure fallback.
3. **Compile before the offer/price availability check** — an unavailable product can cost one
   model call before the existing refusal. No financial side effect; bounded by the pre-existing
   model/timeout contour. Non-blocking.
4. **No live paid Stars / Mini App render E2E** — honest gap. The route, order, invoice, frozen
   plan and `TaskEffect` seam are proven with the test provider; a real Stars purchase is not an
   appropriate review action.

### Residuals carried forward (non-blocking)

- **N1 addressee merge dependency (release note):** this base has no `services/addressee_resolution.py`;
  merge the approved addressee slice before calling clause 12 complete standalone. The web fix does
  not change this.
- **N2 paid-term anchor** and **N5 preview detail** are unchanged from the original report.
- Previous **N3** (core_text alias) is fixed; **N4** (client-supplied plan) is improved on the web
  task path: the server-compiled plan overwrites any client `plan`.

### Gaps / unverified

- No live Telegram/Mini App E2E and no deployment, production identity or health verification was
  performed or is claimed here.
- The base run used the read-only `ff9988199` worktree; both worktrees remain clean (no edits,
  caches disabled).
