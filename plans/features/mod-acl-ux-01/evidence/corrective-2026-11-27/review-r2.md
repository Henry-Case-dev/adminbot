# MOD-ACL-UX-01 corrective F1–F3 — independent re-review r2 (2026-11-27)

- **Reviewer:** independent, read-only; only this review artifact was written.
- **Candidate:** `5be35bcf5453fb21e6de86a63ae34f111fe7156e` (`fix/mod-acl-corrective-2.58.258`, `origin` = same SHA), parent `13fc717c7`, base/deployed `9516c9125` (2.58.257).
- **Delta:** 5 files — `web/app.js`, `web/static/app.css`, `tests/js/mod_acl_ux_m5c_corrective_test.js`, `tests/js/mod_acl_ux_m4a_w2b_history_test.js`, new `tests/test_mod_acl_ux_m5c_corrective_e2e.py`. No `services/**`, no config/flags/tables/endpoints/version bump. D1/D4/D5/D6 were not reopened.
- **Scope of this review:** F1–F3 and regressions introduced by them.
- **Verdict: NEEDS_FIXES.** The literal F1 strings and the literal F2 geometry are corrected, and the F3 behavioral gate is genuine (RED on `13fc717c7`, GREEN on the candidate). But the F1 total is **not bound to the displayed scope** (global/previous-chat total on a chat page), and the F2 hit-area now **changes module settings when the user taps the label or status text**. Both are new, reproducible, in-scope defects.

## Blocking findings

### MODACL-F1 (r1) — still open in a new form: the total is not scope-bound

**Source / requirement:** BL-09 + AC-11 — the journal line must not present a page as the journal and must not show a false KPI; the total must describe the journal of the screen.

**Implementation:** `web/app.js:27546–27598`
- `historyEnvelopeText` prints `на странице: N` and, when `lessonsJournalTotal()` is non-null, `всего в журнале: T`;
- `lessonsJournalTotal()` reads `this.expPipeline` and takes `learning_analytics.lessons.total` or the sum of `counters.lessons` — **without any scope key/version**.
- `loadExperiencePipeline()` (`web/app.js:18082–18098`) writes `expPipeline` once; the module-enter path calls it only when `!this.expPipeline` (`31312–31316`); the Status tab calls it unconditionally (`31337–31339`). `setActiveChat` (`15848+`) increments `scopeEpoch` and resets many scope-bound fields, but **does not reset/reload `expPipeline`** (no reset/reload assignment anywhere: only init, load, view, total). `activeChatId` starts `null` and is set only after `/api/access/me` + `/api/access/chats` resolve (`15664–15695`), so a deep link/refresh enters the module before the chat is known.

**Independent evidence (candidate build on the existing e2e stand, real Chromium, `review-raw/r2-f1-scope-probe.json`):**
- enter `#/modules/experience` with the app resolving chat A: the pipeline request carries **no chat** (`calls.pipeline = [null]`, i.e. GLOBAL) and the line reads `· на странице: 100 · всего в журнале: 611` — 611 is the stub's **global** total, while chat A's total is 544;
- `window.__adminbotVm.setActiveChat(B)`: line becomes `· на странице: 3 · всего в журнале: 611`, pipeline calls still `[null]` (no reload; stale/foreign total);
- `setActiveChat(null)` (GLOBAL): `· на странице: 0 · всего в журнале: 611`.

**Production read-only numbers (`review-raw/r2-prod-api-scope.json`):**
- chat lessons: `limit=100` → count 100; `limit=500` → count 500;
- chat pipeline: `counters.lessons = {active:1, suspended:464, superseded:79}`, `learning_analytics.lessons.total = 544`;
- global pipeline (`chat_id=null`): `{active:276, suspended:3811, superseded:811, candidate:1}`, total **4899**;
- global lessons (`limit=50`): count 0.
So a chat page can display `на странице: 100 · всего в журнале: 4899` (global total) or another chat's total after a scope switch.

**Expected:** the total is shown only when it belongs to the same scope as the displayed page (or omitted), and is reset/reloaded on scope change.
**Actual:** no scope binding; default deep link uses the global pipeline; scope switch leaves the previous total.

**Test gap:** the unit test passes a pre-built `expPipeline` into the pure function and never exercises boot order or a scope switch; the e2e does not load a pipeline (the stand's `_stub_for` returns `{}` for it). A test must set chat A pipeline 544, switch to B, and assert 544 is not shown.

### MODACL-F2 (r1) — target size fixed, but the expanded hit-area performs settings writes from informational text

**Implementation:** `web/static/app.css:8029–8052` (mobile/coarse): `.module-card .module-tristate { overflow: visible }`, first/last radius, `.module-card .module-tristate-btn::after { inset: -20px 0 }` → a 62-px-tall pseudo over a 22-px button.

**Mechanical targets — as claimed (`review-raw/r2-f2-geometry-390-320-1440.json`):**
- 390/320: button h=22, wrapper h=24 with `overflow: visible`, `::after` h=62; `elementFromPoint` at ±20/±14/0 → the same `on` button; card h=162.1 (design 132–164); `scrollWidth == innerWidth`; “Открыть” center and top corners → the open button; 1440 has no rule and keeps `overflow:hidden`.

**Regression (real clicks, `review-raw/r2-f2-click-writes.json`):**
- 390: a click on the **status line** (`Включено · измерение не подтверждено`, center) sends `POST /api/config` with `{"items":[{"key":"memory.experience_learning_enabled","value":false}],...}` and `X-Chat-Id: -1001234567890` — one tap on informational text **disables learning for the chat**;
- 390: a click on the control **label** center sends `{"key":"memory.experience_learning_enabled","mode":"inherit"}` — removes the chat override;
- hit-testing on the same text: 390 state center → button `off`, 320 state center → button `on` (depends on the status text width), label center → `inherit`.

The Builder's evidence note (“тап по ним теперь переключает тот же tri-state”) understates this: the tap selects a specific option by x-position and writes; it is not a label-click on one control.

**Expected:** a hit-area fix must not trigger a settings write when the user taps the non-interactive label or status text; a 44+ px target must be provided without overlaying adjacent content.
**Actual:** the 20-px vertical expansion covers the label (2 px above the button) and the state line (5 px below) and the tap writes `off`/`inherit`.

**Test gap:** the e2e asserts only ±20 around the `on` button, the open button center and the card height; it never taps the label/state and never asserts “no POST”. It passes despite this regression.

### MODACL-F3 (r1) — behavioral gate is real, but its coverage is behind the new defects

- **Genuine RED/GREEN:** candidate `pytest tests/test_mod_acl_ux_m5c_corrective_e2e.py -q` → **2 passed**; the same test against `13fc717c7` web (temp tree with the same stand) → **2 failed** (`320px: m20 попал в {…module-control-row__label}`, same for 390) — `review-raw/r2-e2e-*.txt`.
- **Unit:** candidate **46 checks OK**; on `13fc717c7` web → **11/46** fail (page-vs-journal and ±20) — reproduced.
- The node test no longer presents CSS text as proof of hit-area (it checks invariants only) — correct.
- **Gap:** the e2e does not cover F1 (no pipeline stub/scope switch) or the F2 label/state writes; it must be extended together with the fixes. Minor: its card-height tolerance is 131–165 while the design is 132–164 (the 1-px slack is not defensible), and it skips without Chromium (honest, but environment-dependent).

## Non-blocking observations

- **B1** In GLOBAL scope the page count is global-scope lessons (prod 0) while the pipeline total is all-chats (4899); even after scope-binding, the label needs scope-aware wording (“всего в боте” vs “в чате”), otherwise `на странице: 0 · всего в журнале: 4899` reads contradictory.
- **B2** `lessonsJournalTotal()` sums every numeric key of `counters.lessons`; a future non-status numeric key would double count. A fixed key list is safer.
- **B3** The unit assertion `page100.indexOf('в журнале: 100') < 0` would false-fail for a legitimate total of 100 (fixture 544 avoids it); assert on the page segment or the total source instead.
- **B4** `index.md` still contains the old false D2/D3 conclusions; the new `corrective-f1f3-2026-11-27.md` declares supersession, but bindings must reference the new file (evidence hygiene).
- **B5** The e2e fixture starts `_start_server()` (which already starts a daemon thread) and then starts a second `serve_forever` thread; harmless here but unnecessary double loop.
- **B6** Production was checked read-only through the authenticated page; no writes were made; SSH remains unavailable (publickey), so the deployed SHA is taken from the task brief (version `2.58.257` confirmed from the served asset).

## Row-level result

| Row | Result | Basis |
|---|---|---|
| `MAC-S9-BL-03` | **still fixed** (untouched by this candidate; D1 not reopened) | r1 evidence + current template grep |
| `MAC-S9-BL-09` | **NOT FIXED** — F1 total is global/stale on a chat page | `r2-f1-scope-probe.json`, `r2-prod-api-scope.json` |
| `MAC-AC-11` | **NOT MET** — false total remains possible | same |
| `MAC-S9-BL-04` | **confirmed** (D5 untouched) | r1 evidence |
| `MAC-S10-18` | **PARTIAL / not bindable** — D4 reduced motion still correct; mobile touch has the new settings-write regression | `r2-f2-click-writes.json` |
| `MAC-S9-BL-11` | **mechanical size fixed, but not bindable** — ±20/card/no-overflow/open OK; label/state taps write config | `r2-f2-geometry-*`, `r2-f2-click-writes.json` |
| `MAC-S7-454` | **NO DEFECT** (unchanged; release line correct, master still lacks M2) | r1 evidence |
| `MAC-S17-728` | **NOT CLOSABLE** — depends on BL-09/AC-11 and BL-11 | — |

## Runs (independent, this session)

- `node tests/js/mod_acl_ux_m5c_corrective_test.js` — candidate **46 OK**; `13fc717c7` web **11/46 fail**.
- `pytest tests/test_mod_acl_ux_m5c_corrective_e2e.py -q` — candidate **2 passed**; `13fc717c7` web **2 failed**.
- `mod_acl_ux_m4_catalog_test.js` 207 OK; `mod_acl_ux_m4a_w2a_tabs_freshness_test.js` 142 OK; `round1025_f4_module_store_test.js` OK; `mod_acl_ux_m4a_w2b_history_test.js` fails only on the pre-existing `B3 не-админ…` (same on base).
- `pytest tests/test_mod_acl_ux_m5b_shared_review.py tests/test_asap8_f5_module_truth.py -q` — **30 passed**.
- Stand probes (real Chromium, candidate build): geometry/hit-area 390/320/1440; label/state clicks with POST capture; scope A→B→GLOBAL.
- Scope check: `git diff 13fc717c7..5be35bcf5` = 5 files, no backend/flags/tables/endpoints; `origin` = candidate SHA; worktree clean.

## Limitations

1. The candidate is not deployed; runtime checks used the candidate static build on the existing e2e stand (real Chromium) plus read-only production APIs.
2. The scope-timing probe used the stand with instant stubs; production latency can shift which request wins, but the scope-switch staleness is deterministic in code and in the probe.
3. Live GLOBAL OFF + CHAT ON toggling was not performed (writes); D6 is out of this review and unchanged.
4. No writes were made to production.
5. `tests/test_webapp_js_unit.py` was not run (known evidence-blob rewrite side effect).

## Raw evidence (`review-raw/`)

`r2-f1-scope-probe.json`, `r2-prod-api-scope.json`, `r2-f2-geometry-390-320-1440.json`, `r2-f2-click-writes.json`, `r2-unit-candidate-46.txt`, `r2-unit-red-13fc-11of46.txt`, `r2-e2e-candidate.txt`, `r2-e2e-red-13fc.txt`, `r2-suite-*.txt`, `r2-probe-f1-scope.py`, `r2-probe-f2-geometry.py`, `r2-probe-f2-click.py`, `r2-card-390.png`, `r2-card-320.png`.