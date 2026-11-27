# MOD-ACL-UX-01 corrective — independent review r1 (2026-11-27)

- **Reviewer:** independent, read-only (no product/test/map edits; only this review artifact).
- **Candidate:** `13fc717c78cd4918e50be816b2c8ad5e05b0fe0e` (`fix/mod-acl-corrective-2.58.258`, `origin` = same SHA).
- **Base / deployed:** `9516c912554bb1062f62a63b6689f418c1cb5425` (2.58.257; `?v=2.58.257` confirmed on the served asset).
- **Scope of the candidate:** exactly 8 files — `web/app.js`, `web/index.html`, `web/static/app.css`, 5 JS test files. No `services/**`, no new flags/tables/endpoints, no version bump (see `review-raw/scope-diff.txt`).
- **Verdict: NEEDS_FIXES.** D1/D4 are correct; D5 is materially correct; D6 is a false-positive in the acceptance (the release line is right, `master` is behind); **D2 and D3 are not fixed** — the evidence's two "proven / not reproducible" conclusions are falsified below.

## Covered rows

`MAC-S9-BL-03` (D1), `MAC-S9-BL-09` + `MAC-AC-11` (D2), `MAC-S9-BL-04` (D5), `MAC-S10-18` (D4 + mobile touch), `MAC-S9-BL-11` (D3), `MAC-S7-454` + `MAC-S17-728` (D6).

## Blocking findings (IN_SCOPE)

### F1 — D2 / BL-09 / AC-11: "записей в журнале: N" prints the page size as the journal total (still a false KPI)

- **Candidate code:** `web/app.js::historyEnvelopeText` (27553–27575) returns `'записей в журнале: ' + count + ' (' + stateText + ')'`; the template adds `· ` (index.html:1476–1479).
- **What `count` is:** `GET /api/memory/lessons` returns `count = len(out)` — the number of rows in this response, page-limited by `limit` (default 100, max 500; `web/api/memory_agi.py:1819–1868`). In chat scope the UI requests `?chat_id=…` **without** a limit; in GLOBAL scope it requests `?limit=50` and then filters to global rows.
- **Independent production evidence (read-only, authenticated page, `review-raw/d2-prod-api-readonly.json`):**
  - `GET /api/memory/lessons?chat_id=-1004482340693&limit=100` → 200, `count=100`, 100 rows, statuses `{active:1, suspended:81, superseded:18}`.
  - Same query with `limit=500` → 200, `count=500`, 500 rows, `{active:1, suspended:425, superseded:74}` (the cap was hit → total > 500).
  - `GET /api/experience/pipeline?chat_id=…` → `counters.lessons = {active:1, suspended:464, superseded:79}` → **544** journal records, `applications_total=0`.
- **Expected:** no claim of a journal total from a page-limited response (e.g. "показано записей: 100" / "записей на странице", or a real total from a source that has one).
- **Actual:** with ≥544 records the UI will render `· записей в журнале: 100 (есть записи)`. This is the same class of false KPI as the rejected "активен уроков: 100", just re-worded; AC-11 ("нет ложных показателей") remains unmet.
- **Test cements the defect:** `tests/js/mod_acl_ux_m5c_corrective_test.js:142–146` asserts the exact false string for 1 and 100.

### F2 — D3 / BL-11 / S10-18: the catalog tri-state is still a 22-px target; the `::after` 44-px claim is false (clipped)

- **Candidate CSS:** `web/static/app.css:8029–8045` adds `content:''; position:absolute; inset:-11px 0` to `.module-card .module-tristate-btn::after` (and to the footer ghost button), but that pseudoelement is inside `.module-tristate { … overflow: hidden; }` (line 8069–8072), which clips the vertical extension.
- **Independent production evidence (real deployed page in the user's Chrome at 390 px, `review-raw/d3-prod-390.json`):** button box `h=22`; wrapper `overflow:hidden`, `h=23.3`; `::after` computed `h=44px`, `top/bottom=-11px`; `elementFromPoint` from the button center hits the button only at `±0…±10 px` (**inside** the 22-px box); at `±12…±22 px` it hits `.module-tristate` / `.module-card-body` / labels.
- **Candidate build:** the same geometry in a composition with the candidate `app.css` (`review-raw/d3-candidate-composition-390.json`): 22 px, `±10` button, `±12+` wrapper/card.
- **The footer "Открыть" button is genuinely mitigated:** 24 px box, hits at `±22 px` → effective ≈46 px (not clipped) — so only that half of BL-11 is fixed.
- **The evidence's "±10 px → on" is not proof:** ±10 px lies within a 22-px-high control; the claimed effective 44 px would require hits at ≈±22 px.
- **Expected:** effective touch target ≥44 px for the 22-px tri-state (real layout change or a non-clipped hit-area), verified by hit-testing, not by CSS text.
- **Actual:** effective vertical target stays 22 px on the deployed and candidate CSS; BL-11 remains a real defect.

### F3 — test governance (IN_SCOPE, tied to F1/F2): the new test cannot catch either defect

- `m5c` D3 checks only that the CSS text contains `.module-tristate-btn::after` / `inset: -11px 0` — they **pass on the defective base** (RED run: 18/43 failures are only D1/D2/D4/D5; `review-raw/red-base-9516c9125-18of43.txt`). The "invariant" does not protect the 44-px contract and allowed the false "not reproducible" conclusion.
- The D2 check asserts the false journal total (F1).
- **Expected:** a hit-test/geometry assertion for D3 and an assertion that the counter is not presented as a journal total for a truncated page; the test must fail on the base for the actual user-visible defect.

## Non-blocking findings (BACKLOG_ONLY; visible, not vetoes)

- **B1** `web/static/app.css:8099` `.workspace-phrase` is now dead CSS (the only element using it was removed). Candidate-caused.
- **B2** `plans/features/mod-acl-ux-01/copy-inventory.md:122` still prescribes `Включено · работа ещё не подтверждена`, while the accepted UI now says `Включено · измерение не подтверждено`; the planning source needs a PM/Orchestrator sync (not a code defect).
- **B3** The same header shows the same fact twice: state line `Включено · измерение не подтверждено` + chip `Измерение не подтверждено` (composition screenshots). Previously the wording differed; now it is an exact duplicate.
- **B4** Empty-state duplication: `Сейчас: записей пока нет · записей в журнале: 0 (записей нет)` (Builder's `after-experience-1440.png` and the composition).
- **B5** The chain cards still say `Работает: есть свежие результаты цепочки` next to `измерение не подтверждено`. They are different axes and the wording follows the copy-inventory, but a user can still read tension; observation for the product owner, not a new blocker.
- **B6** `tests/js/mod_acl_ux_m4a_w2b_history_test.js` message "off показывает сырое состояние конверта" is stale (the state is now translated to RU).
- **B7** Lineage: `master` (`672bb8f92`) does **not** contain `429184f39` (M2) and still has `if not _learning_enabled(): return False` (line 563) and `review_enabled() → _learning_enabled()` (line 600); the release line contains M2. The acceptance's D6 references master, not the deployed line. Real risk if master is merged back later — Orchestrator decision, not a candidate veto.
- **B8** Production SSH was unavailable (`Permission denied (publickey)`, one attempt only, no retry per fail2ban policy); the exact deployed SHA is taken from the task brief, while `2.58.257` was confirmed from the served asset. Production API checks were done read-only through the authenticated Mini App session.
- **B9** `S10-18` reduced-motion also mentioned "23 элемента с переходами" in the acceptance; this corrective only stops `.spinner`. The row stays open regardless because of BL-11.
- **B10** The Builder's `index.md` attributes the RED counts as D2 (7) / D5 (8); the actual run is D2 8 / D5 7 (total 18 is correct).

## Row-level result

| Row | Result | Basis |
|---|---|---|
| `MAC-S9-BL-03` | **CONFIRMED FIXED on candidate** — header renders no subtitle; catalog keeps exactly one `module-card-phrase`; candidate composition 1440/390/320 has 0 `[data-workspace-phrase]` and 0 horizontal overflow. | `web/index.html:1174–1175, 8895, 9388`; `review-raw/*.png`; m5c D1 checks. Bind after deploy. |
| `MAC-S9-BL-09` | **NOT FIXED** — F1 (page size presented as journal total; prod total ≥544). | `review-raw/d2-prod-api-readonly.json`. |
| `MAC-AC-11` | **NOT MET** — F1 keeps a false indicator. | same. |
| `MAC-S9-BL-04` | **CONFIRMED (materially)** — no `X: X…` duplicates, no `implemented`, no "работа ещё не подтверждена"; chips are standalone, state uses the observed-axis wording. Remaining duplicates B3/B4/B5 are non-blocking. | m5c D5, w2a (142 OK), screenshots. Bind after deploy with the backlog notes. |
| `MAC-S10-18` | **PARTIAL / FAIL** — reduced motion for `.spinner` verified (`animationName=none`, `0s`, still visible); mobile touch fails via BL-11. Row cannot be bound. | `review-raw/d4-reduced-motion.json`, F2. |
| `MAC-S9-BL-11` | **NOT FIXED** — F2 (22-px effective target; pseudoelement clipped); "Открыть" half is effectively ~46 px. | `review-raw/d3-prod-390.json`. |
| `MAC-S7-454` | **CONFIRMED NO DEFECT on the deployed line** — `learning_state()` → `resolve_param_capability` gives GLOBAL OFF + CHAT ON = effective true (source chat); GLOBAL OFF + INHERIT = false; GLOBAL ON + CHAT OFF = false; `review_enabled()` depends only on env K1/K3; the shared worker ticks and per-chat gates run through `learning_enabled_for_chat` at capture/detector/semantic/lesson/retrieval (calls at 2412/2470/2527/4099/4628/4792/4840/4905/4989/5246/5692). 30 pytest passed. The acceptance's :563/:600 points are `master`'s code (B7). Can be closed now with this evidence; no release action. | `review-raw/d6-resolver-probe.txt`, `review-raw/green-m5b-f5-review.txt` (30 passed). |
| `MAC-S17-728` | **NOT CLOSABLE** — depends on BL-09/AC-11 (F1) and BL-11 (F2). | — |

## Checks executed (numbers)

- `node tests/js/mod_acl_ux_m5c_corrective_test.js`: candidate **40 checks OK**; base `9516c9125` **18/43 FAIL** (D1 2, D2 8, D5 7, D4 1; D3/D6 "invariants" pass on the defective base).
- `mod_acl_ux_m4_catalog_test.js` 207 OK; `mod_acl_ux_m4a_w2a_tabs_freshness_test.js` 142 OK; `round1025_f4_module_store_test.js` MODULE-STORE-OK; `mod_acl_ux_m4a_w2b_history_test.js` fails only on the pre-existing `B3 не-админ…` (same on base).
- `pytest tests/test_mod_acl_ux_m5b_shared_review.py tests/test_asap8_f5_module_truth.py -q` → **30 passed**.
- Playwright: real candidate `app.css`, `.spinner` `animationName` `spin/0.8s` → `none/0s` under `prefers-reduced-motion: reduce`, still visible.
- Browser Use (real Chrome): production page at 390 px hit-testing (F2), read-only API numbers (F1), baseline texts; candidate composition 1440/390/320 screenshots and overflow checks (0 horizontal overflow).
- Scope: `git diff 9516c9125..13fc717c7` = 8 files, no backend/flags/tables/endpoints.

## Evidence limitations

1. The candidate is not deployed; the D1/D2/D5 visual check of the candidate was done on a static composition with the candidate CSS (and the Builder's screenshots as corroboration), not on the deployed build.
2. Live toggling of GLOBAL OFF + CHAT ON on production was not executed (it requires writes); D6 is proven by the resolver/job-path code and tests on the deployed-line code.
3. Production SSH was unavailable (B8); the exact deployed SHA is from the task brief.
4. No `tests/test_webapp_js_unit.py` run: the batch rewrites tracked W10–W12 evidence blobs (known side effect); targeted node suites were used instead.
5. Icon font is absent in the local composition (glyph names render as text); geometry/typography conclusions are unaffected.

## Raw evidence

`review-raw/`: `d2-prod-api-readonly.json`, `d3-prod-390.json`, `d3-candidate-composition-390.json`, `d4-reduced-motion.json`, `d6-resolver-probe.txt`, `red-base-9516c9125-18of43.txt`, `w2b-base-preexisting-b3.txt`, `w2b-candidate-preexisting-b3.txt`, `green-*.txt`, `scope-diff.txt`, `modacl_after_{1440,390,320}.png`.