# LP-COMBINED-VISUAL-ACCEPT-01 — combined rendered visual acceptance

Non-author combined rendered visual acceptance executor evidence for exact
product candidate `ddf0d602426cec6d2bb9775478c6ab9d6f2a12ab`
(tree `9d50edf66abdd96ae37e10f91f348de6c2400a32`, APP_VERSION **2.58.352**).

Worktree: `/scratch/worktrees/b09e23f3a1543f6e/LP-COMBINED-VISUAL-ACCEPT-01`,
branch `evidence/lp-combined-visual-accept-01`, base evidence HEAD
`f1d0d07d0df9f3d9406e91385a1535d82d8003dc`. This executor added evidence only
under `evidence/lp-combined-visual-accept-01/**`; product/test/workflow/
production/version/AGENTS files were not modified. **No final approval; workflow
task was not marked.**

**Surface notice:** all rendering ran on a local isolated real-candidate app
stand (`scripts/stand.py`) that runs the real candidate FastAPI app, real
`web/index.html`/`web/app.js`/`web/app.css`/`web/shop.html`, real shop/prompt/
config/task-scope/memory services and SQLite storage. Only external boundaries
are simulated: in-memory PostgreSQL boundary (`StandConn`, prompt journal
binding), Telegram initData/Bot API/Stars/effect queue/grants, semantic intent
LLM fixed boundary, task planner stub, effect-liveness map, labelled
member access-directory shim for display/context (server RBAC remains real),
and transport fail/delay controls. **This is local simulation, not the official
Telegram client and not production.**

## Drivers and results

| Surface | Driver | Checks | PASS | FAIL | PNG |
|---|---|---:|---:|---:|---:|
| Web admin + MiniApp + prompt library + PERMsoc + task-scope + dream/memory + seam | Playwright Chromium headless `/usr/bin/chromium`, 1440×900 / 1280×900 / 390×844 / 320×640 | 909 | 907 | 2 | 61 |
| Same combined surfaces independently | MCP Browser Use `browser_exec` (own Chromium, not Playwright), same four viewports | 208 | 208 | 0 | 26 |
| All supported per-chat prompt keys over real HTTP | isolated stand API probe | 270 (27 keys) | 270 | 0 | — |
| Focused reload-idempotency reproduction | isolated stand API probe | 1 finding reproduced (F-01) | — | — | — |
| **Total checks** | | **1387** | **1385** | **2** | **87** |

Playwright: `page_errors=0`, `console_errors=0`, findings=1 (F-01).
Browser Use final run: no page/console errors observed.

## Covered combined surfaces

- **Shop / Web / MiniApp** (buyer and other participants, `/web/#/shop` and `/web/shop`):
  main intro/nested explainers for all six products, stale moderation preview
  without order, participant independence (buyer draft preserved while other
  participant opens shop/active tab; foreign cancel 404), generations package
  with **no prompt field** and enabled 5-for-40★ CTA creating a real
  `awaiting_payment` order with `pack_size=5`, active services rows and
  bound cancel/stop controls (confirm, 503 error, busy, one obligation changed,
  others preserved, paid avatar 409), purchases truthful statuses
  active/stopped/replaced/completed, vote countdown tied to `shop_votes.closes_at`
  (600 s), timezone labels `Asia/Yekaterinburg`, chat/scope/obligation
  identity, single date/countdown per row, empty/loading/error states, no
  internal token leaks, layout/overflow checks all four widths.
- **Prompt library / admin**: chat inherited vs own statuses, inherit-global
  button and no global reset/inherit button, history/inherit/restore entries
  and labels, immediate card refresh after own save without reload, history
  detail bytes, 409 conflict save banner/draft + inherit-conflict inline
  `role=alert`/draft/dismiss, global scope exact bytes, all **27** supported
  visible per-chat prompt keys through local→inherit→restore→own-again real HTTP
  (270/270), checkup editor prompt bytes equal candidate
  `CHECKUP_SYSTEM_PROMPT` (len 3462, sha256
  `3140bb36404467973eb4d34afccb5409add55262d251d6d7a60b8df333980052`),
  version card desktop/mobile.
- **Settings / task-scope / system**: PERMsoc catalog new param «Славик: ответ
  «пошёл нахуй»» visible, description readable via Details, no raw key primary,
  search finds it, empty search accessible (`role=status`/`aria-live=polite`,
  shells hidden); admin task-scope global/chat inherit-override-reset, global
  and chat policy saved/reopened/reloaded, global-only group/param truthful
  notes, critical param/module locks, member 403 no-leak, API 422 safe,
  invalid `scope_invalid` server state, 422/403 draft preserved in editor;
  dream `gate_disabled` → «сон выключен для этого чата», `budget_skip` →
  «пропущено: дневной лимит»/«пропущено по бюджету», filter labels, memory
  diagnostics panel (`data-memory-diagnostics`), with real SQLite memory log
  fixture rows.
- **Combined seam**: switching shop → prompt hub/editor → PERMsoc → sleep
  history → memory → status → shop via shared `web/app.js`, no leftover modals/
  panels/overlay blocking, reload/reopen, scope switching chat A → chat P1
  preserving own prompt, no page/console errors.

## Findings

- **F-01 (HIGH, open, not fixed):** prompt save immediately after page reload
  can be silently dropped (`operation_id="op-1"` reused after `_opSeq` reset,
  server `_PROMPT_OP_RESULTS` returns cached result for same chat/scope without
  checking payload/key/revision). Present on base and combined candidate.
  Evidence: `FINDINGS.md`, `checks/reload-idempotency-repro.txt`,
  `raw/reload-idempotency-repro.json`, `png/pw-combined-reload-save-probe.png`.
- **O-01 (LOW residual observation):** at 320×640 sleep history active tab
  «История» partially extends beyond viewport inside horizontally scrollable
  `.workspace-tabs--scroll` strip; page has no horizontal overflow.
- Prior slice findings: all previously closed shop/prompt/scope/dream items
  re-verified without regression; prior prompt F-3 and sys-dream 320 filter
  select remain pre-existing shared/base residuals (sys-dream select re-measured
  unchanged 352 vs 304 px). See `FINDINGS.md`.

## Evidence map

- `identity.json`, `checks/identity.txt`, `raw/head-refs.txt` — candidate/tree/
  HEAD binding; product files identical to candidate; evidence-only change.
- `checks/playwright.txt`, `json/playwright_checks.json` — Playwright 909 checks,
  61 PNG, 0 page/console errors, F-01 finding.
- `checks/browseruse.txt`, `json/browseruse_checks.json`,
  `raw/browseruse-log.txt` — independent Browser Use 208/208, 26 PNG.
- `checks/backend-all-keys.txt`, `json/backend_all_keys.json` — 27 keys/270 checks.
- `checks/reload-idempotency-repro.txt`, `raw/reload-idempotency-repro.json` —
  focused F-01 reproduction.
- `checks/commands.txt`, `checks/SUMMARY.txt`, `json/summary.json`.
- `raw/stand-meta-*.json` (synthetic initData redacted), `raw/stand-*.log`,
  `raw/playwright-network.jsonl` — labelled stand/network raw logs.
- `png/` — 87 fresh candidate-bound screenshots (`pw-*` 61, `bu-*` 26).
- `scripts/` — reproducible evidence-only stand and check scripts.
- `SHA256SUMS` — checksums for this package.

## Honest gaps / non-claims

- Local isolated stand only; no official Telegram client/WebView, real
  Telegram/Stars, production DB/deploy, live LLM/provider call, or production
  acceptance. No production or workflow state touched.
- F-01 and O-01 are reported, not fixed (non-author executor, evidence only).
- Prior F-3 long-title history header and sys-dream 320 filter select were not
  redesigned (pre-existing shared debt); Browser Use offscreen gate excluded
  the known horizontally scrollable workspace tab strip while Playwright
  flagged O-01 directly.
