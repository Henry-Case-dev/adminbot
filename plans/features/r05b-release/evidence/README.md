# R05B-RELEASE integration evidence (2.58.377 base, not yet version-bumped/deployed)

## Identity

- **Base (2.58.376 P0 deployed):** `c9d4e8de6870d04990ebcfa8bb2dfa395e22947e`
  (`release/2.58.376` P0 factcheck release).
- **Branch:** `release/2.58.377-r05b`.
- **Integrated candidate HEAD:** `50654b1520bef4449b2b789325ff0ba53aa4a0db`
  (merge HEAD before evidence commit).
- **Scope:** merge verified R05B feature implementations onto P0 base only; no
  version bump, deploy, Telegram/gateway/production action, R06 merge or
  unrelated branch merge.
- **Specs:** `plans/ADMINBOT-R05B-FX-CORRECTIVE-SPEC.md` and
  `plans/ADMINBOT-R05B-SCROLL-QRNG-ADDENDUM.md` (addendum already present on
  base, byte-identical to `/workspace/adminbot/plans/...`, no copy needed).

## Sequential merge status

| Feature branch | Tip merged | Merge commit | Conflicts / resolution |
|---|---|---|---|
| `feature/r05b-scroll` | `b8a49625f9b7698b99aa96a117f44902c2b10a81` | `22ac8bd1ec522884ac207af79c38ad3a031b8490` | clean textual merge |
| `feature/r05b-select` | `4f1117b783d0fc5412606c80a1f8139a9f2d7b8b` | `94fd2676f02f44286a46197225f1f13edd16bac3` | `canvas-ui.js` auto-merge rejected as invalid generated output; rebuilt from merged TS sources with esbuild 0.28.2, repeat byte-identical; PROVENANCE updated |
| `feature/r05b-bg` | `339c8a21b79ead18b738f5d3ffc8898245b14d1d` | `22a806b55948a122790e27b4bada79e23c7bee10` | `canvas-ui/PROVENANCE.md` conflict: combined new VHS live-field bullet + R05B-SCROLL Particle Scroll bullet |
| `feature/r05b-layout` | `a4e56c79a5b456e7511c73c930dd624e67eb3650` | `dfbabd2513e6d676508453b43f7cf6a6e3711891` | `neural-scene.js` conflicts: union selectors (`canvas` removed by SCROLL for safe-canvas allowlist; added `.hb-tip`, `iframe/object/video`), combined SCROLL duplicate-delta guard with LAYOUT pending-reveal ownership cancellation |
| `feature/r05b-qrng` | `9171fdbad9bdf357ce5b1b364c54b969f5fa56e8` | `6d2d93395ec6d7d8eb2b005c4aa80ff3abdb2717` | `plans/docs/param-registry-round1025.meta.md` version-header conflict: preserved 2.58.376 P0 header; QRNG TSV description delta merged cleanly |
| integration fix | — | `50654b1520bef4449b2b789325ff0ba53aa4a0db` | integration regression: stale `tests/test_r05_ux_screens.py` exact label literal updated for SCROLL `data-fx-part="ink"`; selector blank-line cleanup; PROVENANCE canonical combined-build note |

All listed branch tips are ancestors of candidate HEAD (`git merge-base
--is-ancestor` verified). P0 files (`AGENTS.md`, `services/factcheck*`,
`config/settings.py` 2.58.376 version/metadata) are unchanged relative to base
`c9d4e8de6`; no R06/unrelated branch was merged.

## Bundle provenance / reproducibility

- Generated bundle `web/static/neural/vendor/canvas-ui.js` was never
  hand-edited or hand-merged. Rebuilt from merged `src/index.ts` command in
  `web/static/neural/vendor/canvas-ui/PROVENANCE.md`.
- Combined SHA-256:
  `7e0ffe79154439323acd7fa6180a81c05b166b770f9c237d8912df889fe01003`.
- Repeat rebuild from merged `src/` is byte-identical
  (`provenance/build_reproducibility.txt`).
- Merged source hashes: ParticleScroll `fb2c4136...` (R05B-SCROLL),
  ParticleSelect `fff2da7d...` (R05B-SELECT); see
  `provenance/SHA256SUMS.txt`.

## Verification summary (actual candidate)

See `checks/` for commands and results:

- `checks/js_contracts.txt`: R05B scroll/bg/layout/select JS + R04/R05
  UI/motion + QRNG UI contracts all rc=0.
- `checks/python_contracts.txt`: 189 passed + 272 passed + select adapters OK
  + final targeted 55 passed (`test_r05_ux_screens`, `test_r05_perf_entry`,
  `test_release_manifest`, `test_p0_fc_release_contract`).
- `checks/browser_contracts.txt`: BG browser 4 passed; R04 scroll regressions
  5 passed; R05B scroll addendum 7 passed; layout rendered probe rc=0 with
  `errors=[]`, `pageerrors=[]`.
- `checks/syntax_diff.txt`: `compileall`, `node --check`, parameter registry
  check, `git diff --check` clean.

## Residual / unverified live items

- No production deploy, Telegram live/device acceptance, gateway/browser
  profile, or real IBM QRNG refill/QPU job was performed. Android WebView /
  real device visual-motion review, real IBM Cloud account access
  verification/refill, and production health remain independent reviewer/live
  items.
- Version remains 2.58.376; release metadata bump/review/predeploy/deploy are
  intentionally not done in this task.
- Full unrelated JS/Python baseline suites were not rerun; historical known
  baseline failures documented in branch evidence remain as recorded there.
