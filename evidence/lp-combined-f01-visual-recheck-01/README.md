# LP-COMBINED-F01-VISUAL-RECHECK-01 — F-01 fix rendered acceptance recheck

Non-author visual acceptance recheck for exact fixed product candidate
`d04d56a435767df12dfc498ef97bf93f7f748251`
(tree `b199fae45ac18f1dfc5a1cadf2341784647e5932`, APP_VERSION **2.58.352**,
schema v65/shop56, prompt fingerprint `1ade908a92cc`).

Worktree `/scratch/worktrees/b09e23f3a1543f6e/LP-COMBINED-F01-VISUAL-RECHECK`,
branch `evidence/lp-combined-f01-visual-recheck`, base HEAD
`831a098c507d46acdee2a2367a01e97c7d89fdea`. Only evidence under
`evidence/lp-combined-f01-visual-recheck-01/**` added; product/test/version/
workflow/production/AGENTS untouched. **No final approval; workflow task was
not marked.**

**Surface notice:** all rendering ran on a local isolated real-candidate app
stand (`scripts/stand.py`) with real candidate FastAPI app, real
`web/index.html`/`web/app.js`/`web/app.css`/`web/shop.html`, real shop/prompt/
config/task-scope/memory services and SQLite. Only external boundaries are
simulated (in-memory PostgreSQL/prompt journal boundary, Telegram initData/Bot
API/Stars/effect map/grants, semantic intent LLM fixed boundary, planner stub,
labelled member access-directory shim, transport fail/delay controls). **Not
official Telegram, not production.**

## Results

| Surface | Driver | Checks | PASS | FAIL | PNG |
|---|---|---:|---:|---:|---:|
| Combined UI (shop/MiniApp/prompt/PERMsoc/task-scope/dream/memory/seam + F-01 + 409 UI) | Playwright Chromium headless `/usr/bin/chromium`, 1440×900 / 1280×900 / 390×844 / 320×640 | 922 | 921 | 1 | 63 |
| Same combined surfaces + F-01 reload save all 4 widths + 409 UI | Independent MCP Browser Use `browser_exec` (own Chromium, not Playwright), same 4 widths | 241 | 241 | 0 | 30 |
| All 27 supported per-chat prompt keys (local→inherit→restore→own) real HTTP | stand API probe | 270 | 270 | 0 | — |
| F-01 server idempotency / 409 `operation_id_conflict` probe | stand API probe | 6 | 6 | 0 | — |
| **Total** | | **1439** | **1438** | **1** | **93** |

Playwright `page_errors=0`, `console_errors=0`, findings=0. Only failed check
is known O-01 residual geometry. Browser Use final run 241/241, no page errors,
console observations empty.

## F-01 rendered + server proof

- Playwright 1280×900: save V1 → full reload → edit same prompt → save V2
  applied server value len 205 (card text 205, own state, dirty=false), new
  revision `rev:069fee5ae9e8` preserving `rev:bd0696d175dd`; operation ids
  `op-1537...-1` and `op-7c85...-1` (different page nonces). Evidence:
  `json/playwright_checks.json` (`captured.f01_reload_save`),
  `png/pw-combined-reload-save-probe.png`, `checks/playwright.txt`.
- Independent Browser Use at 1440/1280/390/320: same save→reload→edit→save flow
  passes all `bu.f01.<vp>.*` checks (V2, new revision, nonce differs across
  reloads); screenshots `png/bu-f01-reload-save-1440x900.png`,
  `png/bu-f01-reload-save-390x844.png`.
- Server probe `scripts/f01_server_probe.py`: same op+payload retry returns
  identical 200 and no new revision/event; same op+changed payload → 409
  `operation_id_conflict` no write; new page op applies V2 new revision; global
  untouched. `checks/f01-server-probe.txt`, `raw/f01-server-probe.json`.
- Existing `persistItems` 409 handling rendered at 1440/390 in both drivers
  (simulated boundary 409): toast «Не сохранено: Системный промпт чекапа»,
  no false success, draft preserved/dirty, server unchanged, not treated as
  CAS version conflict. Screenshots `png/pw-opid409.*`,
  `png/bu-opid409-*`.

## Representative combined regression

- Prompt library all 27 keys: 270/270 (`json/backend_all_keys.json`); save/
  reopen/reload/inherit/restore/409 CAS UI and F-2 inline alert/draft/dismiss;
  checkup prompt bytes len 3462 sha256
  `3140bb36404467973eb4d34afccb5409add55262d251d6d7a60b8df333980052`.
- Shop/MiniApp representative storefront/modals (generation pack no prompt
  field and 5/40★ CTA), active services cancel/stop bindings, purchases truthful
  statuses, vote countdown `closes_at`, labels, error/empty/loading; PERMsoc
  catalog new param/empty search; task-scope global/chat inherit-override-
  reset/critical locks/member 403/API 422; dream `gate_disabled`/`budget_skip`
  labels + diagnostics panel; combined seam route switching/reload/scope.
- **O-01:** confirmed unchanged LOW residual — at 320×640 sleep-history active
  tab «История» partially offscreen inside scrollable `.workspace-tabs--scroll`
  (Playwright failure retained honestly; Browser Use `bu.o01.320x640.residual_unchanged`
  confirms same geometry; no fix applied). Nonblocking per fix decision.

## Evidence map

- `identity.json`, `checks/identity.txt`, `raw/head-refs.txt` — candidate d04d56a4/
  tree b199fae4 binding; product diff candidate→HEAD empty; evidence-only change.
- `checks/playwright.txt`, `json/playwright_checks.json` — 922 checks, 63 PNG,
  1 known O-01 fail, 0 page/console errors, 0 findings.
- `checks/browseruse.txt`, `json/browseruse_checks.json`, `raw/browseruse-log.txt` —
  241/241 checks, 30 PNG.
- `checks/backend-all-keys.txt`, `json/backend_all_keys.json` — 27 keys/270 checks.
- `checks/f01-server-probe.txt`, `raw/f01-server-probe.json` — 6/6 F-01 probe.
- `checks/SUMMARY.txt`, `checks/commands.txt`, `json/summary.json`.
- `raw/stand-meta-*.json` (synthetic initData redacted), `raw/stand-*.log`,
  `raw/playwright-network.jsonl` — labelled stand/network raw logs.
- `png/` — 93 candidate-bound screenshots (`pw-*` 63, `bu-*` 30).
- `scripts/` — evidence-only stand and check scripts.
- `SHA256SUMS` — checksums of package files.

## Honest gaps / non-claims

- Local isolated stand only; no official Telegram client/WebView, real
  Telegram/Stars, production DB/deploy, live LLM/provider, or workflow mutation.
- O-01 confirmed residual not fixed by design; F-01 fix was rechecked on exact
  candidate, not re-reviewed as product author; no final approval.
- The 409 `operation_id_conflict` UI tests use a boundary-simulated 409
  response (real server 409 contract separately verified by
  `f01_server_probe.py`); existing persistItems handling shown as toast, not
  inline editor notice, matching its real behavior.
- Earlier attempts in this recheck (harness navigation without full document
  reload in Browser Use; extra wording expectation in Playwright) were corrected
  in evidence tooling; final harness outputs are the files listed above.
