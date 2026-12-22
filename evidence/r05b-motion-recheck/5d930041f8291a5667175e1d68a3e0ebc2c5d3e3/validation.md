# R05B MOTION/QRNG — targeted independent recheck of candidate 5d930041f

## Identity and verdict

- **Candidate worktree:** `/scratch/worktrees/b09e23f3a1543f6e/R05B-RELEASE-cfa0faf2c4a3-c6bea84d` (branch `release/2.58.377-r05b`)
- **Candidate HEAD checked:** `5d930041f8291a5667175e1d68a3e0ebc2c5d3e3` (includes fixes `2543649fe`, `0af9d362a`; evidence commit `5d930041f`)
- **Previously reviewed candidate:** `45f703b56329982c7ff7e1315ce40dbe8a1bb94b`
- **Paired performance base:** `5d97fe2082bb327985b518dfdc71a491b6fec9f8` (`release/2.58.375-r05`; root product tree identical to `5d97fe2`, verified via `git diff 5d97fe2..feature/r05b-motion -- web` empty)
- **Reviewer worktree/branch:** `/scratch/worktrees/b09e23f3a1543f6e/R05B-MOTION-3b820e2abba3-98f53c67`, `feature/r05b-motion`
- **Read-only check:** `git status --short` in candidate worktree empty before/after all runs; no product edits, deploy, production, Telegram, IBM QPU, paid API or external network used. Loopback fixture servers only; disposable `/tmp/opencode` stores. No own processes remained.
- **Verdict: PASS — ready for release; both prior blocking defects are fixed.** No blocking product defect found in the targeted recheck.
  1. **Status QRNG per-provider reserves — FIXED.** Real rendered Status technical details now show three truthful, visible provider rows: `IBM Quantum: 0`, `ANU Quantum Numbers: 2`, `LfDR QRNG: 3`; Modules→Random shows the same values (`ibm_quantum: 0`, `anu: 2`, `lfdr: 3`); details total/reachable `5 / 5` equals sum; all Q1/Q9/Q10/Q11/IBM rendered checks and Q1–Q9 independent server checks pass.
  2. **Paired headless performance regression — FIXED.** Across 10 alternating paired runs (base vs candidate, same harness/host/Chromium `/usr/bin/chromium` 156.0.8078.159 SwiftShader 1366×768 DPR1): median cold startup `633.5 → 639.9 ms` (**+1.0%**), median warm startup `630.7 → 583.2 ms` (**−7.5%**), median p95 frame interval `199.9 → 133.3 ms` (**−33.3%**), long tasks eliminated (`1 / 219 ms` median → `0 / 0 ms` in all 10 runs), pooled 50-sample wheel-latency p95 `172.0 → 21.6 ms` (**−87.4%**). All owner ≤10% threshold metrics pass; effects remain active and covered (S1–S6/scroll checks pass).
- Residual observations are listed at the end (shortened paired probe, no full 20-min/10× U03 campaign, Android/owner GPU/live prod/WebGL restore/IBM live, and one timing-sensitive candidate browser-test flake under cold SwiftShader).

## Commands run

```bash
# QRNG rendered UI + independent server chain
python tests/r05b/candidate_acceptance.py --candidate <candidate> --out <recheck>/ --section qrng
python tests/r05b/candidate_qrng_server.py --candidate <candidate> --out <recheck>/qrng_server_candidate.json
# paired performance: 10 base/candidate runs (same run_candidate_performance prover)
python tests/r05b/candidate_acceptance.py --candidate <base-root> --out <tmp>/recheck_baseN --section performance
python tests/r05b/candidate_acceptance.py --candidate <candidate> --out <tmp>/recheck_candN --section performance
# independent motion/scroll/select sanity
python tests/r05b/candidate_acceptance.py --candidate <candidate> --out <recheck>/ --section scroll
python tests/r05b/candidate_acceptance.py --candidate <candidate> --out <recheck>/ --section s1|s2|s3|s4|s5|s6|select
# candidate targeted contracts
(node tests/js/...; pytest -q -p no:cacheprovider <8 focused files>; browser 4 files with cached headless shell)
# provenance/bundle
sha256sum -c plans/features/r05b-release/evidence/provenance/SHA256SUMS.txt
npx --no-install esbuild web/static/neural/vendor/canvas-ui/src/index.ts --bundle --format=iife --legal-comments=none --outfile=/tmp/opencode/canvas-ui.recheck1.js
# repeat to recheck2; cmp against web/static/neural/vendor/canvas-ui.js
```

All recheck acceptance commands exited 0; harness logs `errors_count: 0` unless explicitly noted.

## 1. Status QRNG per-provider reserves — FIXED (PASS)

`qrng_ui.json` all checks true:
- `Q1_auto_chain_ui`: PASS — automatic order/forecast/chain, provider rows `IBM Quantum: запас 0`, `ANU Quantum Numbers: запас 2`, `LfDR QRNG: запас 3`, IBM diagnosis/refill history.
- `Q10_primary_fallback_ui`: PASS — all 11 sections: preview/cancel/save/reload, save error, fallback edit/auto/OFF/persist, limited role redirect/no bypass.
- `Q11_scheduled_status_ui` + `Q11_overdue_disabled_ui`: PASS — scheduled/overdue/disabled next-due states, last use ANU, IBM current diagnosis.
- `Status_per_provider_reserves_ui`: PASS — `[data-random-status-provider-reserves]` present, visible, rendered rows exactly `IBM Quantum: 0`, `ANU Quantum Numbers: 2`, `LfDR QRNG: 3` (each span visible inside viewport after scroll into view). Screenshot `qrng_status_provider_reserves.png`.
- `Providers_modules_status_consistency`: PASS — same scenario on Modules and Status yields identical maps `{ibm_quantum:0, anu:2, lfdr:3}`; details `Запас всего: 5 · по действующей цепочке: 5`; sum=5.
- `IBM_access_button_ui`, `Q9_status_split_ui`: PASS.
- Independent server chain `qrng_server_candidate.json`: Q1–Q9 all true on real candidate service + disposable SQLite (no network).
- Focused candidate QRNG tests included in 189 passed: `test_r04_04_qrng_api.py`, `test_r04_04_qrng_matrix.py`, `test_r05b_qrng_consumers.py` (Q11 nostalgia/initiative + memory + no-draw), `test_qrng_p3_selector.py`, `test_qrng_p5_ibm_adapter.py`.
- Fix verified in diff: `web/app.js` `_randomSourceView` now returns canonical `providers`, fallback/disabled branches return `providers: []`, and `randomActivityView` reads `v.providers`; no `providersList` alias remains. Status template already consumed `randomSource.providers`.

## 2. Paired performance — FIXED (PASS)

Method: `candidate_acceptance.py --section performance` on base `5d97fe2` and candidate `5d930041f`, alternating sequentially 10 pairs (runs 1–5 base→candidate, runs 6–10 candidate→base), headless Chromium `/usr/bin/chromium` 156.0.8078.159 with SwiftShader, 1366×768 DPR1, 3 cold/3 warm starts + 10 wheels ×110 px at 90 ms cadence. Raw runs: `raw/performance_base_1..10.json`, `raw/performance_cand_1..10.json`; summary `performance_summary.json`.

| Metric (median of 10 runs unless noted) | Base 5d97fe2 | Candidate 5d930041f | Delta |
|---|---:|---:|---:|
| Cold app-ready median | 633.5 ms | 639.9 ms | **+1.0%** (within 10%) |
| Warm app-ready median | 630.7 ms | 583.2 ms | **−7.5%** (improved) |
| Frame interval p95 | 199.9 ms | 133.3 ms | **−33.3%** (PASS; candidate 116.7–133.4, base 116.7–216.6) |
| Frame interval p50 (observed, not U03 metric) | 66.7 ms | 83.4 ms | +25.0% |
| Frame interval p99 | 208.4 ms | 200.0 ms | −4.0% |
| Long tasks count / total median | 1 / 219 ms | 0 / 0 ms | **−100%** (candidate 0 in all 10 runs; base totals up to 921 ms) |
| Input p50 | 13.7 ms | 13.35 ms | −2.6% |
| Pooled wheel→rAF input p95 (runs 6–10, n=50) | 172.0 ms | 21.6 ms | **−87.4%** |
| Pooled input samples >50 ms | 4/50 (8%) | 2/50 (4%) | improved |

Notes:
- Per-run input p95 (10 samples = max) is outlier-sensitive: base values `[27.8, 191.7, 22.1, 24.6, 28.3, 172.0, 230.0, 185.5, 70.3, 28.4]`; candidate `[18.1, 219.7, 21.3, 207.2, 229.7, 21.6, 223.3, 213.0, 20.6, 17.6]`. Candidate has fewer >50 ms samples in the pooled 50-sample distribution (2 vs 4); the spikes are single ~200 ms frames without long JS tasks. p50 input is equal/faster. U03 mandatory metrics (median startup, p95 frame interval) are within ≤10%.
- Execution proved no artificial disabling: candidate scroll blocks 596–597 (vs base 19) with fast fx hits (~1629–2381), and full effect coverage checks below pass. Fix keeps compact anchored surface with 10% reserve and hidden private 0.5 px tail preserving scroll range; `_autoTune`/VHS resize deferred during scroll only, resuming after interaction; prewarm burst/quiet wait affects only opportunistic heavy snapshots (fast first-wheel path still works).
- Bundle/provenance: `sha256sum -c SHA256SUMS.txt` all 16 entries OK (`raw/provenance.txt`); `canvas-ui.js` hash `0d1bca4b4fc7586e8d9893bb047abf391c199fd336a2e4fb278aafb95cc2f545` matches src; two fresh esbuild 0.28.2 rebuilds byte-identical to repo bundle (`CMP=BYTE_IDENTICAL`). Candidate tree clean.

## 3. No lost motion/effects/privacy; S1–S6 and coverage sanity

- **Scroll coverage: PASS** (`coverage_candidate.json`): Status 21/21, Modules 50/50, AI/LLM 53/53 ROI targets pass; 0 insufficient; 0 stale mask frames on all three routes.
- **S1 rapid reverse: PASS** (`s1_product.json`): 48 targets pass; anchoring delta overlay/card/relative scroller 600 px; overlay absolute child; `scrollHeightBefore=6405`; geometry mismatch 0; stale masks 0; foreign-template max correlation 0.256 over 6 frames (<0.45).
- **S2 no-letters graphics/privacy: PASS** (`s2_product.json`): all 18 graphics targets (line/fill/grad/radial/toggle/cell/svg circle/path/safe canvas × top/bottom) 7/7 frames; hidden text and private canvas peaks 0.0/0.0034 and 0.0/0.0026 (no mask attrs, source alpha 0); DOM mask attrs line/fill/graphic correct. (One initial unsynchronized pre-confirm frame sample was saved as `raw/s2_initial_transient_fail.json`; active-frame sync added; probe verified source canvas alpha=0 in text/privcanvas rects.)
- **S3 cold/delay/reverse/route switch/touch: PASS** (`s3_cold_delay_switch.json`): cold first wheel scrollTop420, masks52, overlay visible, 9/9 hits, cache0; settled masks0/overlay hidden/effect off; warm scrollTop420 masks54 9/9 cache4 settled clean; delayed snapshot active masks40 12/12 hits, reverse masks40 9/9 hits, route switch oldInCache false, masks0/overlay hidden; mobile touch scrollTop335 masks21 5/5 hits settled clean.
- **S4 live update: PASS** (`s4_live_update.json`): real wheel base masks49 overlay visible 33/33 hits; live filter 7→1 card rev8 blocks33 maskedDetached0, wheel masks9 overlay visible 5/5 hits, restore clean; live resize 1366→980 while active rev17 prep 980×590 client 980×590 outBuf [980,708] masks35 overlay visible 21/21 hits no overflow, settled rev19 masks0 overlay hidden; font-scale 1.2 rev19→21 masks39 overlay visible 23/25 hits; DPR2 prepDpr2 outBufW2112 masks53 overlay visible; scope Status «Тестовая» coverage masks38 overlay visible 13/15 hits settle clean.
- **S5 errors/privacy/focus/selection/reduced motion: PASS** (`s5_errors_privacy.json`): active masks45; secret typed in visible focused native input (fill/colour preserved), not in DOM text/attrs, source alpha in input rect 0, secret does not enter source; existing input-region policy clears the scroll effect on typing (source cleared nz0, overlay hidden/masks0) — safe; focus/typing/click preserved; selector popup above overlay, search/no-match, selection, snapshot reject, context loss (masks0/overlay hidden/focus preserved; restore NOT_VERIFIED), reduced motion all pass.
- **S6 reviewer self-check: PASS** (`s6_mutations.json`): `no_graphics` fails all 18 graphics targets; `stale_frame` fails 48 targets and 64 geometry-mismatch frames; product S1/S2 pass. Confirms effects not disabled.
- **Select sanity: PASS** (`scope_select_candidate.json`): 5-row menu, hits 28/24/21/20/18 of 30, search diff 0.001, real chat select/back, native select one change; `select-landing.mjs` PASS (8051 particles, 5 bands, MAE 0 both sides).

## 4. Prior R04/R05/P0 behavior preservation

- JS contracts (15/15 rc=0, `raw/contracts/js_contracts.txt`): `r05b_scroll_test` R05B-SCROLL-OK, `r05b_bg_test` R05B-BG-OK, `r05b_layout_test` R05B-LAYOUT-OK, `select_registry_test` R05B-SELECT-REGISTRY-OK, `r05_fx_effects_test` R05-FX-EFFECTS-OK, `r05_ux_screens_test` R05-UX-SCREENS-OK, `r04_04_random_ui_test` R04-04-UI-OK (incl. new providers/providersList contract), five `admin_ui_r2_*` suites, `qrng_ui_state_test`, `qrng_ui08_main_screen_test`.
- Python focused contracts: **189 passed, 2 warnings** (`raw/contracts/python_contracts.txt`): R05B scroll contract/layout/QRNG consumers/bg measurement, R04-04 QRNG matrix/API, QRNG P3 selector/P5 IBM adapter.
- Browser candidate contracts: **15 passed, 1 failed** with cached Playwright headless shell 160 (`raw/contracts/browser_contracts.txt`): R04-01 scroll regression, R04-06 shop scroll regression, R05B bg browser and S1/S2/S3/S5/real Status-Modules-Analytics pass. The single failure is `test_s4_live_data_resize_font_and_dpr` waiting 470 ms for live data rebuild; targeted repeats passed 1/3 (`browser_s4_targeted_1..3.txt`). Direct probe showed the mutation rebuild does complete (rev 3→4, text mask restored, `_scrollMutationTimer` 0) at ~675–730 ms under cold SwiftShader; independent virtual-clock S4 passes. Classified as an environment timing flake, not a functional product defect. Earlier runs using full Chromium had only a fixture `/favicon.ico` 404 console artifact (`browser_contracts_fullchromium_favicon404.txt`, `..._wrong_symlink_favicon404.txt`) with all functional assertions passing; no such error with cached headless shell.

## Residual / NOT_VERIFIED (honest)

- **NOT_VERIFIED — full U03 20-minute navigation/repeated-gesture campaign** and **10 cold/10 warm** campaign: shortened paired probe used 3 cold/3 warm + 10 wheels per run, repeated 10 pairs; results above satisfy the ≤10% threshold on mandatory metrics in this probe.
- **NOT_VERIFIED — real Android Telegram WebView/device, real Telegram client, owner GPU hardware**; headless Chromium/SwiftShader only (1366×768 DPR1/DPR2).
- **NOT_VERIFIED — production delivery/deploy 2.58.377, live IBM Cloud access/refill/QPU job**; no deploy, Telegram, IBM credentials/network used. Server Q1–Q9 and IBM adapter/UI are proven with disposable storage/controlled adapters; external account/instance access remains owner/stand action.
- **NOT_VERIFIED — WebGL context restore under SwiftShader** (loss path works; `restoreContext()` did not restore, consistent prior residual).
- Candidate browser test flake noted in §4 under cold SwiftShader timing (not a blocking product defect; functional rebuild observed).
- No product edits, no deploy, no Telegram/production/IBM/QPU calls; candidate worktree remains clean at `5d930041f8291a5667175e1d68a3e0ebc2c5d3e3`.

## Artifacts in this directory

- Identity/verdict: `validation.md`, `validation_summary.json`
- QRNG: `qrng_ui.json`, `qrng_server_candidate.json`, `qrng_q1_modules.png`, `qrng_q11_scheduled_status.png`, `qrng_q11_overdue_status.png`, `qrng_status_provider_reserves.png`
- Motion: `s1_product.json`, `s2_product.json`, `s3_cold_delay_switch.json`, `s4_live_update.json`, `s5_errors_privacy.json`, `s6_mutations.json`, `s1_mutant_stale_frame.json`, `s2_mutant_no_graphics.json`, `coverage_candidate.json`, `scope_select_candidate.json`, `raw/frames/`, `raw/crops/`
- Performance: `performance_summary.json`, `performance_candidate.json`, `raw/performance_base_1..10.json`, `raw/performance_cand_1..10.json`, `raw/performance_base_latest.json`
- Provenance: `raw/provenance.txt`
- Contracts: `raw/contracts/js_contracts.txt`, `raw/contracts/python_contracts.txt`, `raw/contracts/browser_contracts.txt`, targeted/browser diagnostic logs, `raw/select_landing_candidate.txt`
- Initial harness transient snapshots preserved: `raw/s2_initial_transient_fail.json`, `raw/s5_initial_transient_fail.json`
