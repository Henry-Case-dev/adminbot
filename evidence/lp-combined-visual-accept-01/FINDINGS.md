# Findings — LP-COMBINED-VISUAL-ACCEPT-01

Exact product candidate `ddf0d602426cec6d2bb9775478c6ab9d6f2a12ab`
(tree `9d50edf66abdd96ae37e10f91f348de6c2400a32`, APP_VERSION `2.58.352`).
Local isolated real-candidate stand; external PG/Telegram/Stars/LLM boundaries
simulated. Not official Telegram, not production. No product/test/workflow
edits; no final approval.

## F-01 — HIGH (open, candidate/base; not fixed here): prompt save after reload can be silently dropped

**Observed in rendered UI (Playwright, 1280x900):**
`prompt` library editor on chat C was saved once (LOCAL_PROMPT), page reloaded,
same prompt edited to LOCAL_PROMPT + `\nПОВТОРНАЯ ПРАВКА ПОСЛЕ RELOAD`, Save
clicked. UI showed `role=status` toast `Сохранено: Системный промпт чекапа`
and the card returned to «Действует собственная версия чата», but the server
value remained the first revision (len 175 vs expected 205); no new revision
was created.

**Focused reproduction (API):** `checks/reload-idempotency-repro.txt` and
`raw/reload-idempotency-repro.json` — POST #1 with `operation_id="op-1"`
applies V1; POST #2 after a simulated reload also sends `operation_id="op-1"`
(value V2), returns HTTP 200 with the *same* cached revision/updated_at and
server value still V1. POST #3 with a unique operation id applies V2.

**Root cause:** `web/app.js` keeps `_opSeq: 0` in the Vue instance, so every
page load/reload starts again at `op-1`; `persistItems` sends that as
`operation_id`. `web/api/routes.py` stores successful prompt results in the
process-global `_PROMPT_OP_RESULTS` keyed only by `(operation_id, scope,
chat_id)` for 900 s and returns the cached result without comparing the
requested key/value/revision or payload hash. The same `op-1` on the same
chat within the TTL therefore replays the previous response and skips the new
write. Present in base `03cfcb3cd0fccd06d196f52e3150c2ed5e264f48` as well
(not introduced by the combined merge), but directly hit by the combined
prompt-library reload/reopen acceptance requirement.

**Evidence:** `checks/playwright.txt`, `json/playwright_checks.json`
(`reload_save.second_save_applied_after_reload` FAIL, finding F-01),
`png/pw-combined-reload-save-probe.png`, `checks/reload-idempotency-repro.txt`.

## O-01 — LOW (residual visual observation, pre-existing/shared component): 320px active module tab partially offscreen

At `320x640` on `#/modules/sleep/history`, the active `История` tab button
(`left=274`, `right=362`) extends past the 320px viewport inside the
horizontally scrollable `.workspace-tabs--scroll` strip (`scrollWidth=337`,
`clientWidth=270`, `scrollLeft=0`). Page itself has no horizontal overflow
(`docOverflow=0`) and the strip is scrollable. Flagged by Playwright
(`dream.320x640.history.no_offscreen_controls` FAIL); Browser Use rendered the
same page at all four widths without page errors. This is a shared
workspace-tabs affordance issue, not specific to the combined merge.

## Prior slice findings — no regression observed

- Shop checkout UX lifecycle findings (modal explainers, generation package
  without prompt, stale moderation preview no-order, active services bound
  cancel/stop controls, purchases truthful statuses, vote countdown
  `closes_at`, timezone/labels, error/loading/empty): re-verified PASS in
  Playwright and Browser Use on combined candidate.
- Prompt library F-1 (immediate own-save card refresh, inherit button, global
  no-inherit) and F-2 (409 inline `role=alert`, draft preserved, dismiss):
  re-verified PASS in Playwright at 1440/1280/390/320 and Browser Use at
  desktop/mobile; F-01 above is a separate save-after-reload defect.
- F-3 long-scope history-panel header and SYS-DREAM F-01 320px history filter
  select (`352px` vs `304px` card) remain pre-existing base/shared residuals;
  the latter was re-measured unchanged on the combined stand (`checks` probe),
  not a regression. `SYS-DREAM-BUDGETS-OFF-01` labels and diagnostics panel
  passed on combined candidate (all four widths, both drivers).
- SHOP-UNIVERSAL-SCOPE-01 F1 (global-only group/param notes, reset/inherit,
  critical locks) and PERMsoc catalog/empty-search: re-verified PASS.
- No page errors / console errors on normal paths in Playwright (0/0) or
  Browser Use (0 observed) final runs.
