# MOD-ACL-UX-01 corrective F1/F2 — independent re-review r3 (2026-11-28)

- **Reviewer:** independent, read-only; only this review artifact was written.
- **Candidate:** `9c327dab2860c2e25aef052d05736b77465c25bd` (`fix/mod-acl-corrective-2.58.258`, `origin` = same SHA), parent `5be35bcf5`, base/deployed `9516c9125` (2.58.257).
- **Delta:** 5 files — `web/app.js`, `web/static/app.css`, `tests/js/mod_acl_ux_m5c_corrective_test.js`, `tests/test_mod_acl_ux_m5c_corrective_e2e.py`, **`tools/ui_mod_acl_m4_catalog_e2e.py`** (shared M4A acceptance harness). No `services/**`, no config/flags/tables/endpoints/version bump.
- **Scope of this review:** the new F1/F2 corrections and their regressions; D1/D4/D5/D6 and the old base were not reopened.
- **Verdict: NEEDS_FIXES.** F1 (scope-locked journal total) and F2 (real 44-px control, no text overlay, no accidental writes) are **functionally correct and independently reproduced**. The blocker is a visual-contract regression: the mobile module card grows to **182.1 px** against the frozen **132–164 px** contract, and the shared M4A harness and the new e2e were edited to accept (and even require) the out-of-contract height. D1/D4/D5/D6 are unchanged.

## Blocking finding — card height / acceptance self-amendment

**Facts (independent measurement, candidate build, `review-raw/r3-f2-geometry-390-320-1440.json`):**
- 390×844 and 320×568: `article.module-card` = **182.1 px**; desktop 1440 = 162.1 px.
- The 44-px button and 24-px pill are the cause: the real control row is 44 px, the card grows by ~20 px.

**Frozen contract (not a reviewer invention):**
- `design-m3-2026-11-16.md:88` D7 — `высота 132–164 px`; `:205`, `:401–402` (Visual Preservation Map: `height 132–164`), `:460`, `:1021–1022`.
- `evidence/m4a/wave1-brief.md:161` — `natural height 132–164 (проверяется измерением, не max-height)`; `:183`, `:222`, `:237`.
- `requirements-map.json` acceptance `карточка 132–164 px` (line 2581) and deployed observation `132–162.06 px` (line 1696).
- Previous correction r2 measured 162.1 px and was explicitly kept in range (r2 review).

**What the candidate did to the gates (`review-raw/r3-m4a-tool-threshold-diff.txt`):**
- `tools/ui_mod_acl_m4_catalog_e2e.py`: the mobile card check changed from `131…165` to **`131…200`**, and a new check requires `mod_experience` card **`>= 178`**; the R1 badge, D2 conflict and W2a card checks were widened to `<= 200`.
- `tests/test_mod_acl_ux_m5c_corrective_e2e.py:203–204,227–229`: `CARD_MIN_H = 170`, `CARD_MAX_H = 215` — a compliant 164-px card would now **fail** the corrective test.

This is an after-the-fact acceptance change, not a product fix: the shared epic harness now accepts (and the corrective test requires) a card outside the frozen 132–164 contract. The Builder's “пороги обновлены осознанно” note does not authorize a contract change; the Architect/owner must decide it, and the design/requirements-map/M4A acceptance must be amended explicitly — not only the tests. The `tools/` edit is also outside the stated “web/** and tests” scope (it is a shared acceptance harness used by M4A/W2a flows).

**Expected:** card 132–164 px on mobile (or an explicitly approved new contract), with the M4A tool and e2e still enforcing the contract.
**Actual:** 182.1 px, M4A tool accepts 131–200 and requires >=178 for the experience card, e2e accepts 170–215.

**Possible resolutions (Builder/Architect decision):**
1. preserve 132–164 by reclaiming ~18 px of vertical space in the card without overlaying the label/status (the 44-px control may need a denser surrounding layout), and restore the M4A/e2e thresholds; or
2. obtain an explicit Architect/owner-approved card-height amendment (design + requirements map + M4A acceptance), then align the tool/e2e to the new value. Until then the candidate cannot be approved for release preparation.

## Functional verification — F1/F2/F3 PASS

### F1 — journal total is scope-locked (resolved)

- `web/app.js`: `expPipelineScope` (`global` / `chat:<id>`), `expPipelineIsCurrent()`, `lessonsJournalTotal()` returns `null` on scope mismatch, `loadExperiencePipeline` applies a response only if the scope at response time equals the requested scope, busy calls remember `_expPipelineWantScope`, and `setActiveChat`/`loadAccessCtx` reset/reload via `_resetExperiencePipeline`/`_syncExperiencePipelineScope`.
- **Independent delayed-response probe** (`review-raw/r3-f1-scope-delayed.json`, real Chromium, chat total 548, global total 4920, 2 s chat delay / 0.4 s global delay):
  - entry chat: at 300 ms and 2200 ms — `· на странице: 100`, **no total** (pipeline pending);
  - chat response: `· на странице: 100 · всего в журнале: 548`;
  - switch to “Весь бот”: +100 ms `· на странице: 0 · записей нет`; +600 ms `· на странице: 0 · всего в журнале: 4920`; the late chat response is dropped (548 never appears in global);
  - back to chat: +100 ms no total; +2200 ms `· на странице: 100 · всего в журнале: 548`; 4920 never appears in chat.
  - Pipeline calls: `[null? (boot), chat:… , null (global), chat:…]`; no foreign total.
- The new e2e `test_journal_total_follows_scope` passes (stubs 544/4899); the unit scope cases pass. The live totals drift (`review-raw/r3-prod-api-scope.json`: chat **551**, global **4968** at 2026-11-28 vs the builder’s 548/4920 snapshot); this is expected for a live journal metric, not a defect. The e2e constants 544/4899 are stub-only and stale relative to prod; acceptable for a deterministic stub, but should be labelled as such.

### F2 — real 44-px control, no text overlay, no accidental writes (resolved)

- 390/320 (`review-raw/r3-f2-geometry-390-320-1440.json`): button **44 px**; container pill pseudo **24 px**; `elementFromPoint` at ±20/±14/0 → the same `on` button; label center/bottom and state center/top → `SPAN` (not the button); “Открыть” center/top → the open button; `scrollWidth == innerWidth`; 320/390 errors 0.
- Real clicks (`review-raw/r3-f2-click-writes.json`): pill center → **1 POST** (`memory.experience_learning_enabled` value true; positive control); label center/bottom → **0 POST**; state center/top → **0 POST**. The r2 accidental-write defect is gone.
- Visual: the pill is drawn by pseudo-elements; the card is 182.1 px (the blocking issue above). Non-blocking polish: the active segment’s fill covers the group border on its top/bottom/outer edge (`review-raw/r3-pill.png`); the previous pill kept the outline around the active segment. Fix by insetting the active fill by 1 px or painting the border above it; not a veto by itself.

### F3 — behavioral gate is real

- `node tests/js/mod_acl_ux_m5c_corrective_test.js`: candidate **54 checks OK**; on the `5be35bcf5` web **8/53 fail** (foreign total 4899/544, no reset, button not 44, pseudo over text) — `review-raw/r3-unit-*.txt`.
- `pytest tests/test_mod_acl_ux_m5c_corrective_e2e.py -q`: candidate **5 passed**; on `5be35bcf5` web **5 failed** (`390/320: высота кнопки 22 < 44`; `тап по подписи отправил POST` on both; `chat scope: ожидался total 544, получено …4899`) — `review-raw/r3-e2e-*.txt`.
- The e2e genuinely covers hit-area (±20), non-interactive text (positive control + 0 POST) and scope (chat→global→chat with pipeline URL assertions). It does not cover the late-response race (my async probe does) and it encodes the out-of-contract card range (`170–215`) — the latter is part of the blocking finding.

## Non-blocking observations

- **B1** GLOBAL scope shows `на странице: 0 · всего в журнале: 4920`: the page count is global-scope lessons while the total is all-chats. This is the r2 wording nuance; the task expects the global 4920 total, so not a veto, but the label could say “всего в боте” for clarity.
- **B2** The new e2e constants (544/4899) and the builder’s live snapshot (548/4920) differ from the current prod (551/4968); the test is stub-based, so only the prose should label the values as snapshots.
- **B3** The e2e starts `_start_server()` (which already starts a daemon thread) and then a second `serve_forever` thread; harmless but unnecessary.
- **B4** The active-fill pill border (above) and the `tools/` scope deviation are noted; the latter is part of the blocking acceptance change.

## Row-level result

| Row | Result | Basis |
|---|---|---|
| `MAC-S9-BL-03` | unchanged fixed (D1 not reopened) | r1/r2 evidence |
| `MAC-S9-BL-09` | **functionally fixed** — scope-locked total; delayed foreign response dropped; before-response no total | `r3-f1-scope-delayed.json`, e2e scope test; bind after deploy |
| `MAC-AC-11` | **functionally fixed** for the journal KPI (no false total in the tested paths) | same; bind after deploy |
| `MAC-S9-BL-04` | unchanged confirmed (D5 not reopened) | r1/r2 evidence |
| `MAC-S10-18` | hit-area (44 px, ±20, no overlay) and reduced-motion spinner pass; **not bindable in this candidate as a whole** because of the card-height contract blocker | `r3-f2-*`, `r3-pill.png` |
| `MAC-S9-BL-11` | **functionally fixed** — real 44 px, no text overlay, label/state 0 POST, positive control POST, open unaffected, overflow 0; the release is blocked by the separate card-height contract, not by BL-11 itself | `r3-f2-geometry-*`, `r3-f2-click-writes.json` |
| `MAC-S7-454` | no defect (unchanged) | r1/r2 evidence |
| `MAC-S17-728` | not closable until deploy and until the card-height contract is resolved | — |

**Cross-cutting blocker:** the mobile card height 182.1 vs the frozen 132–164, and the self-amended M4A/e2e thresholds. Resolve by a compliant layout or an explicit Architect/owner-approved contract amendment; then restore the tests to the contract.

## Runs (independent, this session)

- `node tests/js/mod_acl_ux_m5c_corrective_test.js`: candidate **54 OK**; `5be35bcf5` web **8/53 fail**.
- `pytest tests/test_mod_acl_ux_m5c_corrective_e2e.py -q`: candidate **5 passed**; `5be35bcf5` web **5 failed**.
- `mod_acl_ux_m4_catalog_test.js` 207 OK; `mod_acl_ux_m4a_w2a_tabs_freshness_test.js` 142 OK; `round1025_f4_module_store_test.js` OK; `mod_acl_ux_m4a_w2b_history_test.js` fails only on the pre-existing `B3 не-админ…` (same id on the base).
- `pytest tests/test_mod_acl_ux_m5b_shared_review.py tests/test_asap8_f5_module_truth.py -q` — **30 passed**.
- `pytest tests/test_mod_acl_ux_01_m4_catalog.py tests/test_mod_acl_ux_01_m3_module_routes.py tests/test_mod_acl_ux_01_m4_module_params.py -q` — **18 passed, 1 pre-existing fail** (`test_js_fixture_matches_live_contract`, reproduced on `9516c9125`).
- Scope: `git diff 5be35bcf5..9c327dab2` = 5 files; no `services/**`, no config/flags/tables/endpoints/version bump; `origin` = candidate SHA; worktree clean. `tools/ui_mod_acl_m4_catalog_e2e.py` is outside `web/**`/`tests/**` and changes shared acceptance thresholds.

## Limitations

1. The candidate is not deployed; the runtime checks use the candidate static build on the existing M4A stand (real Chromium) and read-only production APIs.
2. The F1 delayed-response probe uses deterministic stubs (548/4920); live prod was read-only at 2026-11-28 and shows 551/4968 (journal drift). No writes were made to production.
3. The card-height measurement is at 390×844 and 320×568 with the real candidate CSS; 1440 stays 162.1. The design contract applies to mobile (1 column) as well as desktop.
4. Chromium/Playwright is available; the new e2e would honestly skip without it.

## Raw evidence (`review-raw/`)

`r3-unit-candidate-54.txt`, `r3-unit-red-5be-8of53.txt`, `r3-e2e-candidate.txt`, `r3-e2e-red-5be.txt`, `r3-suite-catalog.txt`, `r3-suite-w2a.txt`, `r3-suite-store.txt`, `r3-suite-w2b-preexisting.txt`, `r3-suite-m5b-f5.txt`, `r3-suite-m4.txt`, `r3-f2-geometry-390-320-1440.json`, `r3-f2-click-writes.json`, `r3-f1-scope-delayed.json`, `r3-prod-api-scope.json`, `r3-m4a-tool-threshold-diff.txt`, `r3-card-390.png`, `r3-card-320.png`, `r3-pill.png`.