# Result — LP-COMBINED-VISUAL-ACCEPT-01

- **Candidate:** `ddf0d602426cec6d2bb9775478c6ab9d6f2a12ab`
  (tree `9d50edf66abdd96ae37e10f91f348de6c2400a32`, APP_VERSION `2.58.352`)
- **Branch:** `evidence/lp-combined-visual-accept-01`
- **Base evidence head:** `f1d0d07d0df9f3d9406e91385a1535d82d8003dc`
- **Stand:** local isolated real candidate app; external PostgreSQL/Telegram/
  Stars/LLM boundaries simulated; **not official Telegram, not production**.

## Totals

| Suite | Checks | PASS | FAIL | PNG |
|---|---:|---:|---:|---:|
| Playwright Chromium (1440×900, 1280×900, 390×844, 320×640) | 909 | 907 | 2 | 61 |
| Independent MCP Browser Use `browser_exec` own Chromium (same four viewports) | 208 | 208 | 0 | 26 |
| Real HTTP all supported per-chat prompt keys | 270 | 270 | 0 | — |
| **Total** | **1387** | **1385** | **2** | **87** |

Playwright page_errors=0, console_errors=0, findings=1 (F-01).
Browser Use console observations empty; 208/208 pass.

## Verdict

Combined surfaces render and behave on the exact candidate across all four
viewports in both drivers: shop/MiniApp (explainers, generation pack no prompt
field CTA, active services bound cancel/stop, truthful purchases statuses, vote
countdown `closes_at`, timezone/chat labels, stale preview, participant
independence, loading/error/empty), prompt library/admin (inheritance, immediate
card refresh, history/inherit/restore, 409 inline alert/draft/dismiss, all 27
keys, checkup prompt bytes, global no-inherit), PERMsoc catalog with new param
and empty search, admin task-scope global/chat inherit-override-reset/critical
locks/member 403 no-leak/API 422/403 draft, dream `gate_disabled`/`budget_skip`
labels + diagnostics panel, and combined route switching/reload/scope switch.

**Open finding F-01 (HIGH, pre-existing on base and present on candidate):**
prompt save immediately after a page reload can silently replay cached
`operation_id="op-1"` result and skip persistence. **Residual O-01 (LOW):**
320px active sleep-history tab partially offscreen in scrollable tab strip.
No final approval; workflow task not marked.
