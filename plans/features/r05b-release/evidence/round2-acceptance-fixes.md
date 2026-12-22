# R05B-RELEASE round 2 — acceptance defect fixes (2.58.377 branch)

## Identity

- **Branch:** `release/2.58.377-r05b`.
- **Final candidate commit:** `0af9d362aea538960afd56ced421c3f9808eca16`
  (round-2 source/test fix `2543649fe00dd999ad444748d22f9413f594f379` plus
  scroll surface/budget follow-up `0af9d362aea538960afd56ced421c3f9808eca16`).
- **Comparison base:** `5d97fe2082bb327985b518dfdc71a491b6fec9f8`
  (`release/2.58.375-r05`, the paired performance base used by the reviewer).
- **Reviewer input:** `/workspace/adminbot/evidence/review-source-inputs-r05b/motion/validation.md`
  (two FAIL findings: Status per-provider QRNG reserves missing; paired
  headless SwiftShader performance regression >10%).
- No version bump, deploy, production, Telegram, IBM/QPU or external network
  action was performed. Candidate remained loopback-fixture/deterministic tests only.

## Defect 1 — Status QRNG per-provider reserves

**Cause.** `web/app.js` exposed provider rows as `providersList` from
`_randomSourceView` and `randomActivityView`, while the Status technical
details template (`web/index.html`) renders `randomSource.providers`; the
per-provider block was therefore absent/empty.

**Fix.** Canonicalized the view contract in `web/app.js`: `_randomSourceView`
returns `providers` (server rows), fallback/disabled branches return
`providers: []`, and `randomActivityView` reads `v.providers`. The existing
Status template and Modules view now consume the same provider rows; no
server data or limit semantics changed.

**Regression.** `tests/js/r04_04_random_ui_test.js` now asserts no
`providersList` contract, checks `randomSource.providers` preserves the
server rows (`ibm_quantum: 0`, `anu: 1053`, `lfdr: 1023`), checks activity
rows match, and checks the Status template uses `randomSource.providers`.
`node tests/js/r04_04_random_ui_test.js` -> `R04-04-UI-OK`.

**Rendered harness.** `candidate_acceptance.py --section qrng` at final
commit `0af9d362a` -> `ok: true`, no failed checks;
`Status_per_provider_reserves_ui` observed
`IBM Quantum: 0 · ANU Quantum Numbers: 2 · LfDR QRNG: 3` on the loopback
fixture (`checks/round2_qrng_ui_summary.json`, `round2_qrng_acceptance.json`).

## Defect 2 — paired headless performance regression

**Diagnosed causes (root causes, not effect disabling):**

1. Every fast scroll raster capture called `getImageData` for coverage,
   forcing a GPU readback/sync on the scroll path. Fast captures now record
   analytic ink/coverage hints (`__ncAnalyticCoverage`/`__ncInkHint`) and use
   CPU-backed 2D canvases; html2canvas `scrollParts` snapshots also receive a
   CPU-backed canvas sized to the capture.
2. `MutationObserver` treated decorative ASCII/heartbeat/tooltip updates and
   form-control/hole attribute changes as relevant, repeatedly invalidating
   blocks and rebuilding/reindexing during interaction. Those excluded layers
   are ignored before relevance; partial subtree rebuilds now refresh all
   record document-space bounds (`_fxRefreshIndexPositions`) so stale spatial
   indices cannot hide valid blocks (e.g. the Analytics chart) after layout
   changes.
3. Heavy html2canvas prewarm could run during settling/input or chain without
   bound, and heavy snapshots could be starved or fail cache admission. Heavy
   prewarm now waits for a quiet window after scroll input, runs in a bounded
   burst (4 captures), starts only after settle completion, and cache trimming
   cooperatively trims/recovers fast vs heavy entries while keeping fast
   rasters available for masks.
4. VHS backing-store resize and automatic budget changes (`_autoTune`) could
   reallocate/repaint effect layers mid-scroll. VHS resize is deferred while
   scroll interaction is active (220ms polling), and `_autoTune` does not
   switch budgets while scroll motion/settle owns frames (resumes after idle).
5. The vendored ParticleScroll raster content texture generated mipmaps on
   every upload despite sampling a same-size raster surface; it now uses
   `LINEAR` minification without per-upload `generateMipmap` (shader and
   particle behavior unchanged). `canvas-ui.js` was rebuilt reproducibly from
   merged TS with esbuild 0.28.2 (repeat byte-identical; see PROVENANCE.md).
6. The anchored output surface used a full extra viewport of GPU pixels around
   the viewport (surface height 3× viewport at desktop), dominating fragment
   and compositor cost. It now keeps a compact 10% viewport reserve above/below
   the viewport; a hidden private 0.5px tail preserves the previously accepted
   short-route scroll range (same effective scrollHeight behavior as the old
   full-height surface; not captured, masked, focused or announced). Overlay
   style writes happen only after rectangle reads, with size/top writes
   coalesced and confirmed-row timers guarding premature settle hides.

**Paired performance result (same harness/host, 1366×768 DPR1
Chromium/SwiftShader, 10 wheels ×110px, 3 cold/3 warm starts):**

| Metric | Base 5d97 | Final candidate 0af9d36 | Delta |
|---|---|---|---|
| Cold app-ready median | 623.4 ms | 626.4 ms | +0.5% |
| Warm app-ready median | 603.6 ms | 590.6 ms | -2.2% |
| Frame interval p50 | 66.7 ms | 83.4 ms | +25.0% (observed; not the U03 threshold metric) |
| Frame interval p95 | 199.9 ms | 133.4 ms | **-33.3%** |
| Frame interval p99 | 199.9 ms | 216.6 ms | +8.4% |
| Long tasks count/total/max | 1 / 190 / 190 ms | 0 / 0 / 0 ms | eliminated |
| Input wheel→rAF p95 | 20.7 ms | 21.2 ms | +2.4% |
| Scroll blocks / masks / cache | 19 / 1 / 2 | 597 / 29 / 4 | full coverage retained |

Both U03 threshold metrics (paired startup median and frame interval p95)
are within the >10% limit; input p95 is also within 10%. Raw paired artifacts:
`checks/round2_perf_base.json`, `checks/round2_perf_cand.json`,
`checks/round2_perf_paired_summary.json`. Shortened paired headless probe only;
the full U03 20-minute/10× campaign and owner/Android hardware remain
independent residual items.

## Verification run on final code (unless noted same functional tree prior to comments)

- JS contracts (15 focused scripts, node v22.24.0): all rc=0, including
  `r05b_scroll_test`, `r05b_bg_test`, `r05b_layout_test`,
  `select_registry_test`, `r05_fx_effects_test`, `r05_ux_screens_test`,
  `r04_04_random_ui_test` (`R04-04-UI-OK`), all `admin_ui_r2_*` checks and
  QRNG UI scripts (`checks/round2_js_contracts.txt`).
- Python focused contracts: `189 passed, 2 warnings` across scroll contract,
  layout, QRNG consumers, background measurement, R04-04 QRNG matrix/API,
  QRNG P3 selector and P5 IBM adapter (`checks/round2_python_contracts.txt`).
- Browser/fixture contracts: `16 passed` across
  `tests/test_r05b_scroll_addendum.py` (S1–S5 + real Status/Modules/Analytics,
  includes real short-route chart reach), `tests/test_r04_01_scroll_regression.py`,
  `tests/test_r04_06_shop_scroll_regression.py`, `tests/r05b/test_bg_browser.py`
  (`checks/round2_browser_contracts.txt`).
- Rendered motion/scroll coverage: `candidate_acceptance.py --section scroll`
  -> `scroll_status/modules/ai_llm ok: true`, failed[], insufficient[],
  stale_mask_frames 0 on the same final functional tree
  (`checks/round2_scroll_acceptance.json`).
- Rendered QRNG/Status harness at final commit: `ok: true`, no failed checks
  (`checks/round2_qrng_ui_summary.json`).
- Syntax/diff: `compileall` OK, `node --check` on app/scene/vendor/bundle OK,
  `git diff --check` clean.
- Bundle rebuild: `canvas-ui.js` SHA-256
  `0d1bca4b4fc7586e8d9893bb047abf391c199fd336a2e4fb278aafb95cc2f545`
  from `ParticleScrollVanilla.ts`
  `5d0fcf10a53cbe7a9c95180788f9e4438845b3f85df9081887670b91388129f1` and unchanged
  `ParticleSelectVanilla.ts` `fff2da7d...`; esbuild 0.28.2 repeat byte-identical.

## Residuals / honest gaps

- Full U03 20-minute navigation/repeated-gesture campaign, real Android
  Telegram WebView/device and owner GPU measurements were not executed; the
  paired shortened SwiftShader probe passes the threshold.
- No production deploy, version bump, Telegram live, real IBM Cloud/QPU or
  refill test was performed; those remain independent reviewer/owner items.
- WebGL context restore under SwiftShader and broader selector modals remain
  prior documented NOT_VERIFIED items; no R06/unrelated branch was touched.
