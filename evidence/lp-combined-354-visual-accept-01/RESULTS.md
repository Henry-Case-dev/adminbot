# Results — LP-COMBINED-354-VISUAL-ACCEPT-01

- **Exact product candidate:** `fc7e8a0dc0d3cd88e33092bc01a28fb0c8255ad2`
  (tree `d2823f0f9575b642a9328a985ec8ecabbf85b587`, APP_VERSION `2.58.354`,
  schema global `user_version 65` / shop `56`, prompt fingerprint `1ade908a92cc`).
- **Base/evidence HEAD:** `272a3bf9bb6b95d2b297cd9f1b824ca219b0a267`
  (tree `2be75db8451c9883c5a5b0c9e677688b3fa9b864`), branch
  `evidence/lp-combined-354-visual-accept-01`.
- **Surface:** local isolated real-candidate Web/MiniApp/admin stand + populated
  Telegram simulator + existing read-only `virtual_sim_viewer`; external
  PostgreSQL/Telegram/Stars/model boundaries simulated; **not official Telegram,
  not production; live Telegram unavailable and not claimed**.
- **Product diff vs `fc7e8a0d` excluding evidence:** empty.

| Scope / suite | Checks | PASS | FAIL | Runs | PNG |
|---|---:|---:|---:|---:|---:|
| Web Playwright (4 viewports) | 922 | 921 | 1 | — | 63 |
| Web independent Browser Use | 241 | 241 | 0 | — | 30 |
| F-01 server probe | 6 | 6 | 0 | — | — |
| All 27 prompt keys real HTTP | 270 | 270 | 0 | — | — |
| Telegram combined populated group | 230 | 230 | 0 | 8 | 32 |
| Telegram shop/active/T01/moderation hotfix | 389 | 387 | 2 | 13 | 26 |
| Telegram checkup/prompt inheritance | 36 | 36 | 0 | 1 | — |
| Telegram Law 14 authorial fallback/dedup | 67 | 67 | 0 | 3 | — |
| Telegram Playwright viewer | 796 | 796 | 0 | 25 HTML | 50 |
| Telegram Browser Use viewer | 846 | 846 | 0 | 25 HTML | 40 |
| **Total** | **3803** | **3800** | **3** | **25** | **241** |

**Findings (not fixed):**
1. **M-01 [High]:** Telegram moderation durable hotfix deferred restoration
   (`restored_deferred`) of an existing failed/cancelled approved order with an
   already-sent stale public result leaves
   `Голосование прошло. Действие ожидает применения.` unchanged after restoration
   and after the later join applies the ban (`effect_state=applied`). One
   truthful clarification is sent (no duplicate) and the already-applied
   restoration path edits the stale message in place; initial absent-target
   deferred approval and active/control flows pass. Failed checks:
   `moderation-restore-deferred.stale_pending_result_not_left_waiting`,
   `moderation-restore-deferred.public_result_no_stale_waiting_after_join_executed`.
2. **O-01 [Low, known Web residual]:** 320×640 sleep-history «История» tab
   offscreen inside `.workspace-tabs--scroll` (Playwright failure; Browser Use
   confirms same geometry). Not fixed.

**Verified:** T-01 `closes_at` active/refresh/edge states PASS; Web shop/
checkout/status/timezone/prompt inheritance/save/reload/F01 409/PERMsoc/
task-scope/dream diagnostics PASS (apart from O-01); Telegram shop/active/
checkup/Law 14 authorial `CHAT_ERROR_PHRASES` (roughness not a failure; neutral
pool calls=0) PASS; new moderation deferred active/cancel and restored-applied
flows PASS; 25-run rendered viewer PASS (0 page/console errors) with M-01 FAIL
badge truthful. No final approval; workflow task not marked; product/tests/
version/workflow/production/AGENTS untouched.
