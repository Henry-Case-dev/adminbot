# Results — LP-COMBINED-354-FINAL-VISUAL-ACCEPT-01

- **Exact product candidate:** `c14067c2da9160f0bd863d94dc60af9224dfd406`
  (tree `ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d`, APP_VERSION `2.58.354`,
  schema global `user_version 65` / shop `56`, prompt fingerprint `1ade908a92cc`).
- **Base/evidence HEAD:** `e4713aff23b5ea382460b84fa07763a20e7efeb6`
  (tree `2d35f7c7537c8b588ae7e839312b06994c0d9cc2`), branch
  `evidence/lp-combined-354-final-visual-20261216`.
- **Surface:** local isolated real-candidate Web/MiniApp/admin stand + populated
  Telegram simulator + existing read-only `virtual_sim_viewer`; external
  PostgreSQL/Telegram/Stars/model boundaries simulated; **not official Telegram,
  not production; live Telegram unavailable and not claimed**.
- **Product diff vs `c14067c2` excluding evidence:** empty.

| Scope / suite | Checks | PASS | FAIL | Runs | PNG |
|---|---:|---:|---:|---:|---:|
| Web Playwright (4 viewports) | 922 | 921 | 1 | — | 63 |
| Web independent Browser Use | 241 | 241 | 0 | — | 30 |
| F-01 server probe | 6 | 6 | 0 | — | — |
| All 27 prompt keys real HTTP | 270 | 270 | 0 | — | — |
| Telegram combined populated group | 230 | 230 | 0 | 8 | 32 |
| Telegram shop/active/T01/moderation hotfix | 392 | 392 | 0 | 13 | 26 |
| Telegram checkup/prompt inheritance | 36 | 36 | 0 | 1 | — |
| Telegram Law 14 authorial fallback/dedup | 67 | 67 | 0 | 3 | — |
| Telegram Playwright viewer | 796 | 796 | 0 | 25 HTML | 50 |
| Telegram Browser Use viewer | 846 | 846 | 0 | 25 HTML | 40 |
| **Total** | **3806** | **3805** | **1** | **25** | **241** |

**M-01 result: FIXED and confirmed on `c14067c2`.** The previously failing
`moderation-restore-deferred` path now edits the already-sent stale pending
result in place once when restoring to deferred (truthful absent-target text,
`presented_effect_state=deferred`) and edits the same message again when the
later join applies the ban (truthful «Действие выполнено»,
`presented_effect_state=applied`, 2 edits total). One clarification only; repeat
restoration/duplicate join/recovery create no extra edits, messages,
clarifications or applied events (`public_result_edited=2`,
`deferred_applied=1`). All 11 checks in that scenario PASS; all 392
shop/moderation lifecycle checks PASS.

**Only remaining failed check / finding — O-01 [Low, known Web residual,
documented/allowed]:** 320×640 sleep-history active tab «История» partially
offscreen inside horizontal scrollable `.workspace-tabs--scroll` (button left
274/right 362 vs viewport 320); Playwright FAIL and independent Browser Use
`bu.o01.320x640.residual_unchanged` confirms same geometry (`docOverflow=0`,
`parentScrollable=true`). Not fixed.

**Verified:** T-01 closes_at active/refresh/edge PASS; Web shop/checkout/status/
timezone, prompt inherit/save/reload/F01 409 UI+server, PERMsoc/task-scope,
dream diagnostics PASS (apart from documented O-01); Telegram shop/active/
checkup/Law 14 authorial `CHAT_ERROR_PHRASES` (roughness not a failure; neutral
pool calls=0; equal repeat allowed) PASS; moderation deferred active/cancel and
restored-applied flows PASS; M-01 fixed; 25-run rendered viewer PASS (0
page/console errors, 0 overflow/clipping beyond O-01). No new regressions from
systemic merge found in rechecked core flows. No final approval; workflow task
not marked; product/tests/version/workflow/production/AGENTS untouched.
