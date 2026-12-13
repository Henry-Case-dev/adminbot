# SHOP-SCHEDULE-CALENDAR-01 — r12 fixes, exact-candidate runtime and visual

- **Candidate:** `2f81cb071cb5cc0ebe0f88a28d4c0886c35b2f06`, tree
  `184d634d3ad5a9b01d7a8d41664ae629cf75eb22` (parent exact final-70
  `70a34a62d`, tree `48880cc89…`, `APP_VERSION 2.58.346`).
- **Review base (RED):** `9d5b27d3b7e1079951cf89efc965fb3b427f70a7`
  (tree `c77a960300…`).
- **Role:** Builder. Not independent review, not product acceptance, not
  deployed. No queue/DB/deploy/real Telegram/real Stars changes.
- **Scope:** `services/schedule_calendar.py`, `services/shop_service.py`,
  `services/shop_panel.py`, one focused regression file, one updated
  presentation expectation, `evidence/shop-calendar-fix/**`.

## 1. F1 — one count for card, confirmation and runtime

`services/schedule_calendar.py` now owns the canonical grid window
(`scheduled_runs`, `scheduled_run_window`, `first/last_scheduled_run`):
interval grids anchored at `starts_at`, the anchor slot included while it is
still ahead, `trigger.until` as the only hard truncation, `max_runs` as the
requested count, arithmetic fast-path for plain grids (no walk over a dense
one-second grid). `estimate_runs` delegates to it and accepts the preview
instant (`now`), so the card and the runtime use the same anchor.

Observed on the exact plan (`starts_at=T+120, every=120, until=T+360,
max_runs=3`): card «Срок: каждые 2 минуты, 3 раза» and
«Масштаб: ≈ 3 запуска», canonical count 3, runtime validator count 3.
The previous card showed «≈ 2 запуска» while promising 3.

## 2. F2 — confirmation-time reachability before any charge

- `services/shop_panel.task_plan_is_current` is reachability-aware: a cached
  plan that can no longer deliver its promised `max_runs` before its own
  `until` is stale. The existing panel confirmation path then recompiles and
  re-renders the card with «Условия поручения обновились… Звёзды не списаны»
  **before** any order/invoice exists.
- `services/shop_service.start_purchase` has the same check at the commerce
  boundary and raises `TaskScheduleUnreachable(promised, available)` before
  draft/quote/invoice/reservation. The web/Mini App checkout freezes its own
  quote, so the same guard also runs in `authorize_free` (free/admin) and
  `create_invoice` (paid) before execution or an invoice can be created. The
  message names the real counts and states that no Stars were charged. An
  unreadable schedule fails closed (available=0).
- The post-payment `materialized_schedule_problem` fail-closed + refund path
  is unchanged (r8 6/6, r11 replay/read-error probes green).

Observed (real panel handler + real order/invoice store, 7 ⭐ offer): the
delayed confirm produced 0 orders / 0 invoices; the fresh confirm produced one
invoice of 7 ⭐. The direct `start_purchase` call with a consumed slot raised
`TaskScheduleUnreachable` (promised=3, available=2) with 0 orders and 0
invoices.

## 3. F3 — the card shows the schedule's actual end

`task_plan_term` appends the actual last occurrence from the same canonical
window: `…, последний запуск 13.12 06:10 UTC`. A count-only plan is anchored
at activation and is labelled «около …» (honest about the payment instant); a
plan with a fixed `starts_at` shows the exact instant. A stored `until` far
beyond the last actual run is no longer the only user-visible end (observed:
last run 06:10 vs a stored bound at 07:10). The real `DirectiveRunner`
delivered exactly at `starts_at, +120, +240` and the last delivery equals the
shown end.

## 4. Tests — base RED and candidate GREEN

| run | result | file |
|---|---|---|
| r12 tests on base `9d5b27d3` | **8 failed, 2 passed** (the 2 are preservation checks) | `base-red/pytest-r12-on-base.txt` |
| focused (r12 + calendar + r5/r6/r7 + r8/r10/r11) | **111 passed** | `candidate/pytest-focused.txt` |
| related shop suite (acceptance virtual, durable, reverse intake/consumer, financial r9, settlement r5) | **130 passed** | `candidate/pytest-related-130.txt` |
| panel/natural/term/web/prepay/replan/personality-task/delivery-state | **388 passed** | `candidate/pytest-panel-and-terms.txt` |
| r8 charge-identity/refund suite | **6 passed** | `candidate/pytest-r8-refund.txt` |
| compileall (3 product files + new test) / `git diff --check` | exit 0 / exit 0 | `candidate/compileall.txt`, `candidate/git-diff-check.txt` |

Base RED details: the card shows «≈ 2 запуска», `task_plan_is_current` stays
`True` after a slot was lost, `start_purchase` has no pre-payment guard, the
web-style free quote executes anyway, and the term has no actual end. The two
base passes are the count-only reachability rule (already true) and the
durable 3-run grid (already correct), kept as preservation checks.

Two r7 provenance fixtures were tightened to the new pre-payment contract:
their plans now fit at the quote instant and become unreachable only at
materialization, so they still prove the effect-level `task_schedule_unreachable`
fail-closed backstop (the earlier refusal is covered by the r12 tests).

**Pre-existing failure, not introduced here:**
`tests/test_shop_task_plan_contract_2026_12_12.py::test_opposite_chatwide_task_purchase_is_refused`
fails identically on exact `70a34a62` without these changes
(`base-red/preexisting-70a34a62-chatwide-failure.txt`). It belongs to the
claims/reservation line, not this schedule scope.

## 5. F5 — runtime/replay/refund bound to the exact candidate

`probes/probe_schedule_r12.py` (`probes/probe_schedule_r12.json`) records its
own identity (commit/tree/parent/product hashes, dirty_product=[]):

- panel card count 3 == validator count 3, actual-end line present;
- delayed confirm: alert, 0 orders, 0 invoices, re-rendered card;
- fresh confirm: 1 order, 7 ⭐ invoice, frozen plan;
- real `DirectiveRunner`: 3 deliveries at `starts_at, +120, +240`,
  last delivery == card end, directive `completed`.

The r11 probes were copied byte-identically and rerun on this candidate
(`probes/r11/`, identity in `probes/r11/identity.txt`):

- parallel valid replay: one grant/job/managed action, matching
  `execution_ref` — pass;
- malformed-only delivery: no reply, no grant/job, accepted charge unchanged,
  `/paysupport` truthful, later valid replay recovers once — pass;
- read errors (missing secret / order not found / valid duplicate):
  `payment_unrecorded`, no ledger/grant/job, normal payment afterwards
  credited — pass;
- r8 real refund reconciler: 6/6.

## 6. F4 — exact-candidate rendered visual

The existing read-only virtual simulator viewer
(`tools.virtual_sim_viewer`) renders a real recorded run:
`visual/runs/vtsim-20261213T061923Z-shop-task-schedule-preview-f1-f2-f3-c0bc08/`
(built by `visual/build_run.py` from the real panel handler, catalog, order
store, invoice port and a real `DirectiveRunner`; only Telegram/Stars are
simulated).

Recorded and visible:

- participant request «Бот, напоминай каждые 2 минуты, 3 раза»;
- the product preview card with «Срок: … 3 раза, последний запуск … UTC»,
  «Масштаб: ≈ 3 запуска по расписанию», 7 ⭐ and the real inline keyboard;
- the delayed confirm refusal («Звёзды не списаны»), the updated card, the
  fresh confirmation/invoice;
- 3 delivery messages from the real runner and the final delivered state;
- 11/11 scenario checks in the viewer.

Playwright (`visual/playwright_check.py`, `playwright-facts.json`) covers
1280×900, 1024×800, 390×844, 320×720: all content checks true, no horizontal
overflow (scrollWidth == clientWidth at every width), no console errors.
Browser Use (`visual/browseruse-facts.json`) independently loaded the same run
at 1440×813 and an emulated 390×844 viewport: all content checks true,
`scrollWidth == clientWidth == innerWidth`, three deliveries, verdict PASS.

Screens: `visual/screens/` (Playwright desktop/mobile/keyboard, Browser Use
desktop/mobile/schedule/keyboard).

Environment notes (not product defects): the loopback viewer was served on
**8761** because an unrelated long-lived viewer already occupied 8760 with a
different run root; this viewer was stopped after the screenshots and no new
permanent service remains. The container Chromium has no emoji font, so emoji
glyphs render as boxes while all text is intact. The read-only viewer still
shows its own English machine labels for this product/order (`Task`,
`Awaiting payment`); that is a pre-existing label gap in the observation
surface, not in the shop card (the card text itself is the recorded product
output and is fully Russian).

## 7. Remaining gaps

- No real Telegram client, Mini App, real Stars payment/refund or deployment
  was exercised; the visual is the project simulator/viewer, not the official
  client.
- The planner plan shape is a deterministic typed fixture (the frozen plan
  under test); the semantic planner was not called.
- The pre-existing chatwide-claims test failure above is outside this scope.
- Multi-process concurrency for the payment replay is unchanged (single event
  loop / single SQLite file, as in r11).

## 8. Files and retention

- Product/tests: the five changed files in the candidate commit.
- Evidence: this directory (`IDENTITY.json`, `base-red/`, `candidate/`,
  `probes/`, `visual/`, `SHA256SUMS`). The visual run journal is small JSON;
  screenshots are the only large files. The temporary SQLite DBs used by the
  probes/runtime live under `/tmp/opencode/…` and are not part of evidence.
