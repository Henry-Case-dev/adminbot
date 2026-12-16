# Findings — LP-COMBINED-F01-VISUAL-RECHECK-01

Exact fixed product candidate `d04d56a435767df12dfc498ef97bf93f7f748251`
(tree `b199fae45ac18f1dfc5a1cadf2341784647e5932`, APP_VERSION `2.58.352`,
schema v65/shop56, prompt fingerprint `1ade908a92cc`). Local isolated
real-candidate stand; external PG/Telegram/Stars/LLM boundaries simulated.
Not official Telegram, not production. Evidence only; no final approval.

## F-01 — FIXED (confirmed in rendered UI and server contract)

Prior finding:
`evidence/lp-combined-visual-accept-01/FINDINGS.md` (commit `c2dfdef8`).

**Playwright rendered UI (1280x900, chat C):**
`first_save_applied` (V1 len 175, rev `rev:bd0696d175dd`), full page reload,
edit same prompt, save V2 → server value V2 len 205, card text V2 len 205,
state «Действует собственная версия чата», dirty=false, new revision
`rev:069fee5ae9e8` (`rev1` retained in history), operation ids
`op-1537a6b9a4e44f53b7092b26d1c959fb-1` and
`op-7c85f61c0205412da36e3a8d7e31eae6-1` (different page nonces, seq 1).
Captured in `json/playwright_checks.json` `captured.f01_reload_save`; screenshot
`png/pw-combined-reload-save-probe.png`; checks `f01.*` PASS.

**Independent MCP Browser Use rendered UI (all four widths 1440/1280/390/320):**
for each viewport save V1 → full document reload → edit same prompt → save V2:
server V2, card V2, new revision with V1 retained, and two distinct
`op-<nonce>-1` ids with different nonces; all `bu.f01.<vp>.*` checks PASS
(24 checks). Screenshots `png/bu-f01-reload-save-1440x900.png` and
`png/bu-f01-reload-save-390x844.png`.

**Server contract probe (`f01_server_probe.py`, 6/6 PASS):**
`checks/f01-server-probe.txt`, `raw/f01-server-probe.json` — same
operation_id + same payload/token retry returns identical cached 200 response
with no new revision/event; same operation_id + changed payload returns
explicit HTTP 409 `{"code":"operation_id_conflict", ..., "applied":[]}` with
no write and unchanged token/revisions; a new page-style operation id applies
V2 and creates a new revision preserving V1; global prompt untouched.

**409 `operation_id_conflict` existing persistItems UI handling (rendered):**
Playwright at 1440/390 and Browser Use at 1440/390 (boundary simulated
409 response): UI shows explicit toast «Не сохранено: Системный промпт
чекапа» (no false «Сохранено» toast/state), draft preserved and dirty,
server unchanged, no CAS version-conflict banner (`data-prompt-conflict`
absent), no panel; checks `opid409.*` and `bu.opid409.*` PASS. Playwright
screenshots `png/pw-opid409.1440x900-operation_id_conflict.png` and
`png/pw-opid409.390x844-operation_id_conflict.png`; Browser Use
`png/bu-opid409-1440x900.png`, `png/bu-opid409-390x844.png`.

## O-01 — UNCHANGED LOW residual (confirmed nonblocking, not fixed)

Playwright at `320x640` `#/modules/sleep/history` still reports the active
`История` tab partially offscreen (`left=274`, `right=362` vs 320px viewport)
inside horizontally scrollable `.workspace-tabs--scroll`
(`overflowX=auto`, `scrollWidth=337`, `clientWidth=270`, `scrollLeft=0`);
page itself has no horizontal overflow (`docOverflow=0`). Browser Use
independently measured the same geometry at 320 and `bu.o01.320x640.residual_unchanged`
PASS (residual documented, not a regression of F-01). No CSS/workspace-tab
files were changed; decision matches `evidence/lp-combined-f01-fix-01/O-01-decision.md`.

## Combined regression re-check — no regression

- Prompt library all **27** visible supported keys real HTTP
  local→inherit(history)→restore→new-own-save: **270/270** PASS
  (`json/backend_all_keys.json`, `checks/backend-all-keys.txt`).
- Prompt save/reopen/reload/inherit/restore/409 CAS UI and inline alert F-2:
  PASS at all four widths (Playwright) and desktop/mobile (Browser Use);
  checkup editor prompt bytes unchanged (len 3462, sha256
  `3140bb36404467973eb4d34afccb5409add55262d251d6d7a60b8df333980052`).
- Shop Web/MiniApp representative pages/modals (generation pack no prompt
  field, active services bound cancel/stop, truthful purchases, vote
  countdown, timezone/chat labels, stale/participant/error/empty), PERMsoc
  catalog/empty search, task-scope global/chat inherit-override-reset,
  critical locks, member 403/no-leak, API 422, dream `gate_disabled`/
  `budget_skip` labels + diagnostics panel, combined seam route transitions:
  PASS (Playwright and independent Browser Use).
- Playwright `page_errors=0`, `console_errors=0`, findings=0; Browser Use
  console observations empty.
- Only failed check in the package is the known O-01 residual above; no new
  product findings or material regressions observed.
