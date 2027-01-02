# U-01 / U-02 — rendered browser acceptance (local simulation)

- **Role:** Builder. **Date:** 2026-12-25.
- **Candidate:** `516b6227e81c3213fca29ff70b55f1bda6398091` (branch `vmq-onto-reconcile-2026-12-25`; evidence/map commits are published to `origin/vmq-onto-reconcile-2026-12-25` for review; no production deploy in this task).
- **Environment:** local Playwright Chromium driving the real `web/index.html` + `web/app.js` + `web/static/app.css` + `web/static/neural/neural.css`, served from the real app handlers over a disposable seeded SQLite database. `StatusService.random_source_snapshot` and the real `oversight_runs` handler produced `/api/status.random` and the analytics run data; no product mocks, no external provider calls, no QPU jobs.
- **Raw evidence:** `vmq-u/network-vs-db.json`, `vmq-u/browser_raw.json`, `vmq-u/_status_random_snapshot.json`; screenshots under `vmq-u/shots/`.
- **Honest boundary:** this is **local Playwright acceptance only**. Browser Use was not run in this environment; no live Telegram, production, external provider health or real IBM QPU observation is claimed.

## Rendered checks (44/44 true, console errors 0)

Viewports: desktop `1280x900`, mobile `390x844`, reduced-motion emulation, locale/time fixed by fixture.

| Area | What was observed | Result |
|---|---|---|
| Provider health (`Статус` + `Модули → Случайность`) | Seeded `ibm_quantum` healthy (sample age 5 s, threshold 300 s), `anu` stale (sample age 1 h, threshold 60 s), `lfdr` healthy with a prior invalid probe. Stale ANU renders warning badge/text, never green. Healthy LFDR shows the prior failure as historical `последняя ошибка: ответ не прошёл проверку (25.12.2026, 03:46:42)`, not as an active `· ошибка:`; active failures appear only when `active_failure=true` and are covered by the backend/JS regression tests. Health blocks show measured age, freshness threshold, probe latency/p95, consecutive errors from probe evidence, and circuit state only when a configured client reports it. | PASS |
| Unconfigured / unknown providers | All three provider cards muted (`не настроен` / `нет данных`); no fabricated consecutive-error count or breaker/circuit state is rendered (`ошибок подряд` and `предохранитель` absent); no green badge on any dead/unconfigured card. | PASS |
| Probe log | Valid and invalid probe entries render factual labels (`валидно` / `ошибка`, payload checked/not checked, validation failure reason); no `config_fp` exposed. | PASS |
| IBM runtime split | Access confirmation, backend operational state, last QPU measurement, quota/jobs/queue and ready pool render as distinct fields with separate states; seeded connected/backend/last-QPU and quota/pool totals match DB. The IBM health block has no duplicate ready-pool/bytes line; runtime renders one unit consistently (`ready pool: 32 бит (0 занято)` seeded, `ready pool: нет данных` unconfigured) and timestamp rows include spacing (`не проверено —`). | PASS |
| Random funnel | `Воронка случайности · окно 30 дн`: runs 4, suggested 4, accepted 3, persisted/published 1; accepted `3/4 · 75%`, persisted `1/3 · 33.3%`; link opens `#/oversight?view=runs&pipeline_type=random.uses&days=30&chat_id=-1001234567890`. Empty view renders `no_data` and `нет знаменателя`, no fabricated percentage. | PASS |
| Analytics trace and filters | Clicking the run link opens the tracing view. Desktop: clearing the preset chat filter shows both seeded rows (`run-chat-ui`, `run-chat-other`), then applying `chat_id=-1001234567890` actually updates the server result set — `run-chat-other` disappears, `run-chat-ui` remains, metadata shows the active chat filter. Mobile: the initial view without chat filter shows both rows, and applying `chat_id=-1001234567890` leaves only `run-chat-ui`. `days=30` → `days=7` updates metadata/result. `run-chat-ui` expands to the real select→decide→deliver timeline. Keyboard focus on a run row renders the CSS `:focus-visible` ring (`solid 2px`) on desktop and mobile, and Enter opens the timeline. | PASS |
| Responsive / accessibility | No horizontal overflow on desktop/mobile status, module and analytics views (`scrollWidth <= innerWidth + 1`); mobile visible period combobox trigger `.cui-ps-trigger` is measured at `96x44` px and the chat filter input at `306x44` px; run rows remain `DIV role=button tabindex=0` with `aria-label` and Enter/Space handlers (documented honestly, not native buttons); reduced-motion context used. | PASS |
| Refresh safety | Refresh/tab switching after initial load issued 88 requests, none to random/provider probe/check endpoints (`forbidden_provider_requests: []`); seeded DB counts unchanged before/after browser run. | PASS |

## Evidence files

- `vmq-u/network-vs-db.json` — compact seeded network-vs-DB comparison, empty-state facts, check summary, rendered F1/F2/F3/F5/F6 observations and screenshot list (`sha256` recorded in map).
- `vmq-u/browser_raw.json` — raw Playwright run with full DOM text, request samples and check booleans (44/44).
- `vmq-u/_status_random_snapshot.json` — real `StatusService.random_source_snapshot` payload used for the seeded run (legacy `providers[*].last_check.config_fp` scrubbed; `health`, `probe_log` and `ibm_runtime` contain no `config_fp`).
- `vmq-u/shots/` — eight PNG captures: `desktop_status.png`, `desktop_status_module.png`, `desktop_analytics_trace.png`, `desktop_empty_states.png`, `desktop_empty_states_module.png`, `mobile_status.png`, `mobile_status_module.png`, `mobile_analytics_trace.png`.

## Remaining limits

- Independent Reviewer acceptance is not recorded here; the rows remain `REVIEW`.
- External real provider checks and live production observation remain unverified; this browser run uses seeded local state.
- Browser Use is not available/verified in this environment; Playwright is the rendered evidence.
- The run rows are intentionally not native `<button>` elements; keyboard/focus behavior is implemented with `role=button`, `tabindex=0`, `aria-label`, Enter/Space handlers and CSS `:focus-visible`.
