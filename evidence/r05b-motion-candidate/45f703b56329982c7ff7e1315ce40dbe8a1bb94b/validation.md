# R05B MOTION/QRNG acceptance — integrated candidate 45f703b

## Identity and verdict

- **Candidate worktree:** `/scratch/worktrees/b09e23f3a1543f6e/R05B-RELEASE-cfa0faf2c4a3-c6bea84d`
- **Branch:** `release/2.58.377-r05b`
- **Integrated candidate HEAD:** `45f703b56329982c7ff7e1315ce40dbe8a1bb94b` (product merge commit `50654b1520bef4449b2b789325ff0ba53aa4a0db`)
- **Base used for before/after comparison:** `5d97fe2082bb327985b518dfdc71a491b6fec9f8` (release/2.58.375-r05)
- **Reviewer worktree/branch:** `/scratch/worktrees/b09e23f3a1543f6e/R05B-MOTION-3b820e2abba3-98f53c67`, `feature/r05b-motion`
- **Candidate read-only check:** `git -C <candidate> status --short` empty before and after; product files were not modified. No production, Telegram, IBM QPU, paid API, or external network was used; only loopback fixture servers and disposable `/tmp/opencode` stores. No own processes remain.
- **Verdict: FAIL — 2 concrete release-acceptance findings; not ready for release until resolved:**
  1. **Status QRNG technical details omit per-provider reserves** (`[data-random-status-provider-reserves]` absent/empty; addendum §3.3 item 4 synchronization). Everything else in Q1–Q11/rendered QRNG passed.
  2. **Performance regression >10% on paired headless SwiftShader probe** (frame interval p95 +66.7% and input latency p95 +99.6%, long tasks 20 vs 1; original §7.3 U03 threshold; shortened 3×/10-wheel probe, full 20-min/10× campaign not run). Requires optimization or evidence on target/owner hardware.
- All other S1–S6 motion, Select, BG, Layout, selector and QRNG server/rendered checks passed.

## Commands run (actual)

```bash
# candidate selector fast regression
(cd <candidate> && node <motion>/tests/r05b/select-landing.mjs)
# candidate rendered motion/select/QRNG harness
python tests/r05b/capture_motion.py --root <candidate> --out <candidate-evidence> --suite scope|selectors|background|layout|performance
python tests/r05b/candidate_acceptance.py --candidate <candidate> --out <candidate-evidence> --section scroll|s1|s2|s3|s4|s5|s6|performance|qrng|select
# independent QRNG server chain Q1-Q9
PYTHONDONTWRITEBYTECODE=1 python tests/r05b/candidate_qrng_server.py --candidate <candidate> --out <ev>/qrng_server_candidate.json
# focused candidate QRNG pytest (supplementary; reviewer checks above are primary)
(cd <candidate> && PYTHONDONTWRITEBYTECODE=1 TMPDIR=/tmp/opencode python -m pytest -q -p no:cacheprovider \
  tests/test_r04_04_qrng_api.py tests/test_r05b_qrng_consumers.py tests/test_qrng_p5_ibm_adapter.py \
  -k 'q10 or q11 or R05BIbm or random')
```
All harness commands exited 0 and logged `errors_count: 0` unless a check below is explicitly marked failed. Candidate focused pytest: 8 passed, 84 deselected.

## Baseline → candidate comparison

| Area | Old base 5d97fe208 | Candidate 45f703b |
|---|---|---|
| §7.1 select-landing | FAIL: 8051 particles, 2/5 bands, MAE 85.75/85.06 | **PASS**: 8051, 5 bands, MAE 0 both sides (`raw/select_landing_candidate.txt`) |
| Scroll coverage Status | 6 failed targets (status cells/actions) | **PASS** 21/21; 0 stale masks (`coverage_candidate.json`) |
| Scroll coverage Modules | 23 failed (filters/actions/states/titles) | **PASS** 50/50; 0 stale masks |
| Scroll coverage AI tasks | 10 failed (all `Настроить`) | **PASS** 53/53; 0 stale masks |
| Scope menu opening (5 rows) | rows 2–4 zero frames | **PASS**: all 5 rows; hits 28/24/21/20/18 of 30; peaks 0.85/0.77/0.74/0.78/0.73; search diff 0.001 (`scope_select_candidate.json`) |
| S1–S6 | n/a (defects reproduced) | S1–S6 product PASS; reviewer mutations red as required (`s1_product.json` … `s6_mutations.json`) |
| BG | VHS redraw boxes, −12.25% brightness jump, 128px CSS grain/periodic flags | **PASS**: 0 periodic flags WebGL/fallback, brightness 0.0, VHS geometry items 0, generated full-screen data-URL fallback, tile control flagged/empty control fails (`background.json`) |
| Layout | 5th module alone/+52px width delta; status gap 291.8/170.4; heartbeat clipped; 4× unconfirmed text | **PASS**: width delta 0 all sizes; rows 3+2 (1600/1366, allowed within unified 1440 cap), 1-col mobile; desktop gap 114.6; heartbeat fully visible; unconfirmed 0 (`layout.json`) |
| Selectors | 110 template selects; 12 mounted; custom groups no registry | **PASS** registry present; 8 enhanced selects marker; 4 non-enhanced are zero-size hidden; 25 custom groups matched by candidate CHOICES registry; only multiple/size>1 fixture gap (`selectors.json`) |
| QRNG Q1–Q9 server | legacy `[]` skipped reserves | **PASS** independent server-chain checks all 9 (`qrng_server_candidate.json`) |
| QRNG rendered UI | chain/auto-order/reserves/IBM/next-due defects | **PASS except Status per-provider reserve block** (`qrng_ui.json`) |
| Performance (paired headless) | p50 66.7ms / p95 200.0ms; 1 long task; input p95 190.4ms | **FAIL >10%**: p50 166.6ms / p95 333.3ms; 20 long tasks/3463ms; input p95 380.0ms (`performance_candidate.json`, `raw/performance_old_paired.json`) |

## Motion acceptance details (S1–S6)

### S1 rapid reverse on Status — PASS
`run_s1` swept 29 consecutive scroll steps (4350→5246 px, 32px/step) then jumped to top 300 and reversed through 5000/4500/5060; compared two adjacent cards (`Доступность ключей`, `Источник случайности`) plus `Активность по часам`/`Квантовая недетерминистика`.

- 48 independent DOM text/card targets, all passed `roi_gate`; 0 insufficient frames.
- Native anchoring: overlay and card moved exactly same delta (600px) on synchronous `scrollTop` change; overlay is `position:absolute` child of `main.scroll-area`; `scrollHeightBefore=6405`.
- Geometry mismatch frames 0; stale mask frames 0; A/B pairs same scroll/layout.
- Foreign/duplicate template check: 6 frames with native ink template from keys card searched inside adjacent random card; max correlation 0.271 (threshold 0.45); no duplicate/foreign readable line observed.
- Evidence: `s1_product.json`, selected A/B and adjacent crops under `raw/frames/s1/`, `raw/crops/s1_adjacent_*.jpg`.

### S2 no-letters graphics in both zones — PASS
Letters hidden only via test-only CSS on real candidate Modules page (icons `.msr` kept); injected test-only geometry group at top and bottom of the real `.module-catalog`: line, solid fill, gradient, radial, toggle track, heat cell, SVG circle fill/path stroke, safe canvas (`data-fx-safe-canvas`), private canvas, hidden-letters text.

- All 18 graphics targets across both zones passed ROI gate (line/fill/grad/radial/toggle/cell/svg_circle/svg_path/canvas × 2); 7/7 frames hit for each target per group.
- Hidden text target and arbitrary private canvas produced no effect residue; DOM mask attrs exactly line/fill/graphic as expected; zero attr failures.
- Evidence: `s2_product.json`, `raw/frames/s2/product_{top,bottom}_{A,B_control}.jpg`.

### S3 cold cache / delayed snapshot / reverse / section switch / touch swipe — PASS
- Cold first wheel (virtual clock, no prewarm wait): scrollTop 420, masks 53, overlay visible, 9/9 eligible targets hit, cache 0 (fast path worked without html2canvas); after 900ms virtual settle masks 0, overlay hidden/effect off.
- Warm first wheel: scrollTop 420, 9/9 eligible hit, masks 55, cache 3, settled masks 0/overlay hidden.
- Delayed snapshot: 2 snapshot calls intercepted, held unresolved (1 released only at/after route switch); scroll 700 and reverse -1000 stayed active (`delayed_active` masks 40, 12/12 hits; `delayed_reverse` masks 40, 9/9 hits) while old snapshot pending; section switch to `#/modules` before resolving returned `oldInCache:false, oldCount:0, masks:0, overlay:hidden`, effect off; new route settled clean masks 0/overlay hidden.
- Mobile touch swipe (390×844, CDP touchStart/Move/End): scrollTop 0→335, masks 21, overlay visible, 5/5 hits during active, settled masks 0/overlay hidden.
- Evidence: `s3_cold_delay_switch.json`.

### S4 live update — PASS
- Real wheel on Modules (scrollTop 190): masks 46, overlay visible, prepared top/revision match current 190/5; coverage 33/33 hits.
- Live filter via real Vue input event while active: 7→1 card (rev 5→8), block index rebuilt 106→33; removed cards carry no masks (`maskedDetached:0`); after wheel to scrollTop 279, masks 8, overlay visible, prepared top/rev match 279/8, coverage 5/5 hits; restoring filter settles clean (rev 11, masks 0, overlay hidden).
- Viewport resize 1366→980 while effect active: layoutRevision 11→17, masks 33, overlay visible, prepared 980×590 matches client, overlay buffer 980×1191, no horizontal overflow; coverage 21/21 hits with masks 33; after settle rev 19, masks 0, overlay hidden.
- Font-scale attribute change (1.2×): layoutRevision 19→21; real wheel reconfirms masks 37/overlay visible with prepared top/rev 69/21 and coverage 23/25 hits (masks 37), no stale masks.
- DPR2 context: `prepDpr=2`, `outBufW=2112` for `prepW=1056`, masks 50/overlay visible.
- Real scope change Status global→«Тестовая»: trigger updated, post-switch masks 0/overlay hidden, data refreshed; real wheel after switch yields masks 38/overlay visible with post-change coverage 13/15 hits, settle clean masks 0/overlay hidden.
- Evidence: `s4_live_update.json`.

### S5 errors / privacy / focus / selection / reduced motion — PASS
- Privacy: test input inserted in a real Status card while effect active; typed secret `R05B_SECRET_DO_NOT_LEAK_7f3a`; source canvas hash identical before/after typing (same pixels, 0 alpha in input rect); secret absent from DOM text/attributes; input remained focused/visible with computed fill `rgb(233,235,239)`.
- Focus/typing/click: module search kept focus/value while filter click worked.
- Selector while active: scope panel topmost over scroll overlay (elementFromPoint inside panel/effect), 5 rows, search «Тест» filtered to 2 rows including «Тестовая»; unique no-match query did not appear in effect DOM text; Escape closed panel.
- Selection: real mouse drag selected module group title; selected text remained non-collapsed and readable (mask cleared/settled).
- Snapshot reject (`NeuralVendor.snapshot` rejecting): fast raster still active (masks>0/overlay visible/hits), settled clean masks 0/overlay hidden.
- Context loss (`WEBGL_lose_context`): masks cleared, overlay hidden, focused input/value preserved, button click worked. **Restore path attempted but `restoreContext()` did not restore under SwiftShader (`lostFlag` remained true) — restore NOT_VERIFIED, consistent with builder residual.**
- Reduced motion context: `reduced=true`, no masks/overlay, cards readable, scope selector usable.
- Evidence: `s5_errors_privacy.json`.

### S6 reviewer self-check — PASS
Disposable in-memory candidate JS patch via page route (candidate worktree untouched):
- `no_graphics` (non-text roles dropped): S2 harness FAILED 18/18 graphics targets as required.
- `stale_frame` (`_updateScrollSource`/`sameScrollFrame` reuse old frame): S1 harness FAILED 48 targets, 64 geometry-mismatch frames as required.
- Product candidate passed S1/S2 checks. Evidence: `s6_mutations.json`, `s2_mutant_no_graphics.json`, `s1_mutant_stale_frame.json`.

## Select acceptance — PASS
- Opening 5-row scope menu: all 5 rows pass ROI gate over 30 samples; search input control max diff 0.001; effect canvas 260×258, panel 260×257.7.
- Real selection: clicking «Тестовая» changed trigger to `Т Тестовая ЧАТ ▾`, closed panel, one click change; returning to «Весь бот» restored trigger; effect root count ≤1.
- Native single select: Status activity window select hidden native + enhanced trigger; selecting «30 дн» changed native value 14→30 with exactly one `change` event.
- `select-landing.mjs` PASS 8051/5 bands/MAE0 both sides.
- Residual: P04/P05/P06 broader selector route/fixture matrix (multiple/size>1, all modals) not mounted in this fixture; candidate `CHOICES` registry matched all 25 visible custom groups in scan and focused candidate JS/Python select tests passed in builder evidence, not re-run as independent pass here.

## Background acceptance — PASS
- WebGL engine: `threadOk=true`, `threadBackend=webgl2`, `vhsExists=true`, `.nc-vhs.has-engine`; Thread-only 12 phases: no periodic flags (rows focus 96/128 ratios 1.17/1.01, cols 0.91/0.99); `data-scroll-effect` background-only luma delta **0.0** (opacity .68/filter contrast1.06/VHS .24 unchanged).
- VHS geometry redraw removed: `_vhsEls` items 0, stale geometry []; no panel/stroke redraw.
- Canvas2D/no-WebGL fallback: `has-engine=false`, fallback generated data URL `background-size:100% 100%`, opacity .12; 12 phases periodic flags **0**; no tile/seam flags on fallback.
- Analyzer controls: injected 128px tile flagged period 128 on rows and cols (plus col period-256 alias); flat empty control failed motion/contrast as required; decrypt route transition observed and saved.
- Evidence: `background.json`, `raw/layers/` frames.

## Layout acceptance — PASS
- Modules: `.module-list` `data-count` present; toolbar/list/header widths identical (delta 0) at 1600/1366/390/360; 1600/1366 5-card group rows **[3,2]** (3 columns fit 1440 unified cap; spec allows 3+2 fallback), mobile rows [1,1,1,1,1]; no horizontal overflow.
- Status: desktop summary→models gap **114.6px** (old 291.8/170.4); quick links directly under summary (14px); brain aligned to combined left column; mobile single-column order summary→quick links→brain→models; no overflow.
- Heartbeat: opened near viewport bottom at all 4 sizes; `fullyVisible:true` (old false); tooltip present and readable. (Our generic `clippedBy` string still notes an overflow ancestor exists, but measured rect is fully inside viewport/scroller on candidate; actual clipping was not observed.)
- Module work text: `Измерение не подтверждено` count **0**; `Нет данных о работе` count 6; `Измерение`/old repeated unconfirmed removed.
- Evidence: `layout.json`, `raw/shots/layout_*/`.

## QRNG acceptance — Q1–Q11

### Server chain (independent script, real candidate service + disposable SQLite, managed adapters, no network)
All Q1–Q9 passed:
- Q1 legacy saved `[]` + fallback ON + IBM empty: real draw from ANU, journal quantum/anu/`reserve_empty`, LfDR untouched (3), status effective order IBM→ANU→LfDR, mode automatic.
- Q2 absent order: auto order; IBM/ANU empty uses LfDR; journal lfdr/quantum.
- Q3 manual LfDR→ANU: first LfDR; changing to [`anu`] uses ANU and excluded LfDR reserve unchanged 2; effective order IBM→ANU.
- Q4 explicit fallback OFF: PRNG allowed→local pseudorandom, forbidden→deferred; ANU/LFDR pools 3/3 intact; mode primary_only; raw order preserved `[]`.
- Q5 all empty: refill fail→deferred/PRNG, later refill success→automatic quantum LfDR draw without restart; reserve 3.
- Q6 IBM access success: clears blocker, persisted/config_match true, deposited false, no batch created, ANU reserve intact; separate refill completed IBM with 3 values without ANU spend; next draw IBM; ANU still 3.
- Q7 key change during check: stale persisted false/config_matches false; draft ignored; corrupt `not-json`→requires_resolution/invalid_normalized/effective only IBM, no foreign spend; partial `["anu","lizaonair","anu"]`→effective IBM→ANU, LfDR untouched.
- Q8 concurrent two draws on last IBM value: unique draws providers ANU+IBM, 2 distinct draw IDs, reserves IBM 0/ANU 2.
- Q9 large excluded LfDR (1500) + low ANU (10): effective chain ANU→IBM, total 1510/reachable 10, `_maybe_schedule_refill` scheduled despite foreign stock; StatusService returns split fields and ibm_diagnosis.
- Evidence: `qrng_server_candidate.json`.

### Q10/Q11 + IBM rendered UI (real candidate bundle/router, loopback fixture with server-shaped status/config)
- **Q1 auto chain UI — PASS:** summary line 1 `Выбран IBM Quantum. Резерв: ANU Quantum Numbers → LfDR QRNG (автоматически).`; line 2 last ANU request with reserve_empty; forecast ANU (IBM reserve empty); actual chain `IBM Quantum → ANU Quantum Numbers → LfDR QRNG`; provider rows IBM 0/ANU 2/LfDR 3 with limit only in provider rows; IBM diagnosis current `resource` with refill history/corrective action, no tokens/CRN/body.
- **Q10 primary preview/cancel/save/error, fallback draft/auto/OFF/persist/roles — PASS** (`qrng_ui.json` sections):
  - Changing primary via real ParticleSelect trigger to ANU shows draft `Будет: ANU Quantum Numbers → LfDR QRNG` before any POST; Cancel sends nothing and returns IBM.
  - Save sends exactly one POST key `random.primary_provider=anu` (no keys change); chain becomes `ANU Quantum Numbers → LfDR QRNG`, persists after reload.
  - Forced save failure retains draft and changes nothing; Cancel restores IBM.
  - Manual fallback LfDR→ANU, unchecking both shows warning returning to automatic + preview chain; Cancel no POST; Save posts only `random.fallback_order=[]`, UI shows `автоматический порядок` and `(автоматически)`.
  - Toggle OFF posts fallback_enabled false, UI shows reserve disabled note; persists after reload.
  - Limited-role context correctly redirects to Status (no editable Random controls); no bypass.
  - Evidence: `qrng_ui.json`, `qrng_q1_modules.png`.
- **Q11 Status source/summary/next-due — core PASS:** badge quantum, header `фактически: ANU Quantum Numbers · запас всего: 5 · по цепочке: 5`; Status mechanisms nostalgia/initiative scheduled show `следующая: ... (через 1 ч)` and `квантовый · ANU Quantum Numbers`; overdue scenario shows `проверка просрочена: ... (назад)` (no `через 0 с`), disabled shows `расписание отключено`; last use shows ANU Quantum Numbers + time; IBM diagnosis current resource + action. Memory consumer draw/no-draw journal and nostalgia/initiative schedule draw/provider checks are covered by the candidate isolated simulation pytest (`test_q11_nostalgia_initiative_schedule_draw_journal_provider_ui`, `test_q11_memory_consumer_draw_and_no_draw_journal_provider`; both PASS; verbose names in `raw/qrng_focused_pytest_verbose.txt`).
- **IBM access button — PASS:** clicking «Проверить IBM» sends POST `/api/random/test`; after success current headline becomes `Доступ подтверждён, текущих проблем нет`, old refill history remains labeled as history, no current «Причина:»/action; no QPU/refill claim.
- **Q9 Status split — PASS:** `запас всего: 1510 · по цепочке: 10`, no `1510/2048` ratio.
- **Focused candidate QRNG pytest (supplementary, 8 passed / 84 deselected):** Q10 API fallback semantics/permissions, status summary light path, Q11 nostalgia/initiative + memory consumer, R05B IBM access diagnosis/safe evidence/classification/config-change checks; `raw/qrng_focused_pytest.txt`, `raw/qrng_focused_pytest_verbose.txt`.
- **DEFECT — Status per-provider reserves missing:** on `#/` Status → `[data-random-source]` → open `[data-random-details]`, `[data-random-status-reserve-breakdown]` shows total/reachable, but `[data-random-status-provider-reserves]` is absent/empty (expected `ANU Quantum Numbers: 2`, `LfDR QRNG: 3`). Root cause visible in candidate source: `web/app.js:21161` returns `providersList: providers`, while `web/index.html:22907` checks `randomSource.providers` (and passes `randomSource.providersList` through `randomActivityView` but not through `randomSource`). Modules→Random provider summary does show per-provider reserves, so data exists; Status technical details violates addendum §3.3 item 4 synchronization/split-reserve requirement. Evidence: `qrng_ui.json -> checks.Status_per_provider_reserves_ui`, `qrng_q11_scheduled_status.png`.

## Performance acceptance — FAIL (paired threshold)

Same harness (`run_candidate_performance`), same host, headless Chromium/SwiftShader 1366×768 DPR1, 10 wheels ×110px, 3 cold/3 warm starts; candidate vs old 5d97 base run consecutively (old repeated twice: 66.7ms p50 both). **U03's full 10 cold/10 warm + 20-minute navigation/repeated-gesture campaign was not run; this is a shortened paired probe with identical method.**

| Metric | Old 5d97 (paired) | Candidate 45f703b | Delta |
|---|---|---|---|
| Cold app-ready median | 607.6 ms | 627.7 ms | +3.3% |
| Warm app-ready median | 610.8 ms | 657.9 ms | +7.7% |
| Frame interval p50 | 66.7 ms | 166.6 ms | **+150%** |
| Frame interval p95 | 200.0 ms | 333.3 ms | **+66.7%** |
| Frame interval p99 | 216.7 ms | 383.4 ms | +77% |
| Long tasks (count / total / max) | 1 / 195 / 195 ms | 20 / 3463 / 383 ms | **+1680% total** |
| Input wheel→rAF p50 / p95 | 13.8 / 190.4 ms | 153.2 / 380.0 ms | **+1010% / +99.6%** |
| Scroll blocks | 19 | 663 | candidate granular targets |

Candidate fxMetrics: 1844 hits / 0 misses / 41 exact / 1803 fast; 31 masks active. Candidate startup is within 10%; frame p95 (+66.7%) and input latency p95 (+99.6%) exceed the original §7.3 U03 >10% threshold on this shortened paired probe. This is a **measured regression on this headless SwiftShader environment**; it may be lower on owner GPU, but no owner-hardware/Android evidence exists proving it is noise. Requires performance fix or target-hardware evidence before release. Evidence: `performance_candidate.json`, `raw/performance_old_paired.json`.

## Residual / NOT_VERIFIED (honest)

- **NOT_VERIFIED — real Android Telegram WebView/device** and real Telegram Desktop client: unavailable in this isolated container; only headless Chromium/SwiftShader at 360×800/390×844/1366×768/1600×1000 DPR1/2 (not full 768×1024/DPR3/125% matrix).
- **NOT_VERIFIED — live IBM Cloud access/refill/QPU job** and production 2.58.377 delivery: no production deploy, Telegram, or IBM credentials/network used; IBM diagnosis/refill/Q6/Q7 are proven on real candidate service with controlled adapters/fixtures; external account/instance access remains an owner/stand action.
- **NOT_VERIFIED — WebGL context restore** after loss: loss path cleared masks/hid overlay/preserved controls; `WEBGL_lose_context.restoreContext()` did not fire restore under SwiftShader (`lostFlag` stayed true).
- **NOT_VERIFIED — broader selector P04/P05/P06 matrix** beyond mounted fixture (multiple/size>1 selects, all modals, palette/memory/analytics custom groups) not exhaustively rendered; registry scan had 110 template selects, 12 mounted, 8 enhanced + 4 zero-size hidden; candidate CHOICES registry matched 25 visible custom groups.
- **NOT_VERIFIED — performance on owner hardware and full U03 20-minute/10× campaign**; paired headless probe shows regression under U03 threshold on this environment, but target-device numbers and full campaign are absent.
- No product edits, no deploy, no Telegram/production/IBM/QPU calls; candidate worktree remains clean at `45f703b56329982c7ff7e1315ce40dbe8a1bb94b`.

## Artifacts in this directory

- `baseline.md`-equivalent comparison is above; raw candidate artifacts: `coverage_candidate.json`, `scope_select_candidate.json`, `s1_product.json`, `s2_product.json`, `s3_cold_delay_switch.json`, `s4_live_update.json`, `s5_errors_privacy.json`, `s6_mutations.json`, `s1_mutant_stale_frame.json`, `s2_mutant_no_graphics.json`, `background.json`, `layout.json`, `selectors.json`, `performance_candidate.json`, `raw/performance_old_paired.json`, `qrng_server_candidate.json`, `qrng_ui.json`, `raw/select_landing_candidate.txt`, `raw/qrng_focused_pytest.txt`, `raw/qrng_focused_pytest_verbose.txt`, `raw/frames/`, `raw/crops/`, `raw/layers/`, `raw/shots/`, screenshots `qrng_*.png`.
- Harness added under motion worktree: `tests/r05b/candidate_acceptance.py`, `candidate_qrng_server.py`, `candidate_qrng_fixture.py`, `candidate_qrng_ui.py` (plus `capture_motion.py` reusable sections).
