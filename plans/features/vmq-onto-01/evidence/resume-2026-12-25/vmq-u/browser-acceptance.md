# U-01 / U-02 — rendered browser acceptance (local simulation)

- **Role:** Builder. **Date:** 2026-12-25.
- **Candidate:** `b7b7573343ce77cf94eeefa93285d87e48fc3588` (local branch `vmq-onto-reconcile-2026-12-25`; not pushed/deployed in this task).
- **Environment:** local Playwright Chromium driving the real `web/index.html` + `web/app.js` + `web/static/app.css`, served from the real app handlers over a disposable seeded SQLite database. `StatusService.random_source_snapshot` and the real `oversight_runs` handler produced `/api/status.random` and the analytics run data; no product mocks, no external provider calls, no QPU jobs.
- **Raw evidence:** `vmq-u/network-vs-db.json`, `vmq-u/browser_raw.json`, `vmq-u/_status_random_snapshot.json`; screenshots under `vmq-u/shots/`.
- **Honest boundary:** this is **local Playwright acceptance only**. Browser Use was not run in this environment; no live Telegram, production, external provider health or real IBM QPU observation is claimed.

## Rendered checks (32/32 true, console errors 0)

Viewports: desktop `1280x900`, mobile `390x844`, reduced-motion emulation, locale/time fixed by fixture.

| Area | What was observed | Result |
|---|---|---|
| Provider health (`Статус` + `Модули → Случайность`) | Seeded `ibm_quantum` healthy (sample age 5 s, threshold 300 s), `anu` stale (sample age 1 h, threshold 60 s), `lfdr` healthy with one prior invalid probe. Stale ANU renders warning badge/text, never green; health blocks show measured age, freshness threshold, probe latency/p95, consecutive errors and breaker state. | PASS |
| Probe log | Valid and invalid probe entries render factual labels (`валидно` / `ошибка`, payload checked/not checked, validation failure reason); no `config_fp` exposed. | PASS |
| IBM runtime split | Access confirmation, backend operational state, last QPU measurement, quota/jobs/queue and ready pool render as distinct fields with separate states; seeded connected/backend/last-QPU and quota/pool totals match DB. Unconfigured/empty view shows `не проверено` / `не настроен` / `нет данных`, never green. | PASS |
| Random funnel | `Воронка случайности · окно 30 дн`: runs 4, suggested 4, accepted 3, persisted/published 1; accepted `3/4 · 75%`, persisted `1/3 · 33.3%`; link opens `#/oversight?view=runs&pipeline_type=random.uses&days=30&chat_id=-1001234567890`. Empty view renders `no_data` and `нет знаменателя`, no fabricated percentage. | PASS |
| Analytics trace and filters | Clicking the run link opens the tracing view; `run-chat-ui` row expands to the real select→decide→deliver timeline. Server-side filters update metadata and result set (`chat_id`, `days=30` → `days=7`). Keyboard focus ring is visible (`solid 2px`). | PASS |
| Responsive / accessibility | No horizontal overflow on desktop/mobile status, module and analytics views (`scrollWidth <= innerWidth + 1`); mobile filter controls are 44px high; run rows are focusable buttons with accessible labels; reduced-motion context used. | PASS |
| Refresh safety | Refresh/tab switching after initial load issued 88 requests, none to random/provider probe/check endpoints (`forbidden_provider_requests: []`); seeded DB counts unchanged before/after browser run. | PASS |
| Empty/unconfigured state | All three provider cards muted; funnel `no_data`; no green badge on any dead/unconfigured card. | PASS |

## Evidence files

- `vmq-u/network-vs-db.json` — compact seeded network-vs-DB comparison, empty state, check summary and screenshot list (`sha256` recorded in map).
- `vmq-u/browser_raw.json` — raw Playwright run with full DOM text, request samples and check booleans.
- `vmq-u/_status_random_snapshot.json` — real `StatusService.random_source_snapshot` payload used for the seeded run (scrubbed of `config_fp`).
- `vmq-u/shots/` — eight PNG captures: `desktop_status.png`, `desktop_status_module.png`, `desktop_analytics_trace.png`, `desktop_empty_states.png`, `desktop_empty_states_module.png`, `mobile_status.png`, `mobile_status_module.png`, `mobile_analytics_trace.png`.

## Remaining limits

- Independent Reviewer acceptance is not recorded here; the row moves only to `REVIEW`.
- External real provider checks and live production observation remain unverified; this browser run uses seeded local state.
- Browser Use is not available/verified in this environment; Playwright is the rendered evidence.
