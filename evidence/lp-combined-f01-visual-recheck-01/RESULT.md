# Result — LP-COMBINED-F01-VISUAL-RECHECK-01

- **Fixed product candidate:** `d04d56a435767df12dfc498ef97bf93f7f748251`
  (tree `b199fae45ac18f1dfc5a1cadf2341784647e5932`, APP_VERSION `2.58.352`,
  schema v65/shop56, prompt fingerprint `1ade908a92cc`)
- **Branch:** `evidence/lp-combined-f01-visual-recheck`
- **Base evidence HEAD:** `831a098c507d46acdee2a2367a01e97c7d89fdea`
- **Stand:** local isolated real candidate app; external PostgreSQL/Telegram/
  Stars/LLM boundaries simulated; **not official Telegram, not production**.

| Suite | Checks | PASS | FAIL | PNG |
|---|---:|---:|---:|---:|
| Playwright Chromium (1440/1280/390/320, Web + MiniApp + admin) | 922 | 921 | 1 | 63 |
| Independent MCP Browser Use `browser_exec` own Chromium (4 widths) | 241 | 241 | 0 | 30 |
| All supported per-chat prompt keys over real HTTP | 270 (27 keys) | 270 | 0 | — |
| F-01 server contract probe | 6 | 6 | 0 | — |
| **Total** | **1439** | **1438** | **1** | **93** |

**F-01: FIXED and independently re-verified in rendered UI and server
contract** — save V1 → reload → edit V2 → save applies V2 (len 205) and creates
new revision with V1 retained; page nonce makes operation ids distinct across
reloads (`op-<nonce>-1`); same-payload retry idempotent; mismatched reused
operation_id returns 409 `operation_id_conflict`, surfaces explicit UI error
with draft preserved/no false success. **O-01:** confirmed unchanged LOW
pre-existing residual (320px sleep-history active tab partially offscreen in
scrollable tab strip), nonblocking, not fixed. **No new findings / material
regressions found.** 0 page/console errors in Playwright; Browser Use console
observations empty. No final approval; workflow task not marked.
