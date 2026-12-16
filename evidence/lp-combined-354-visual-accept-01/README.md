# LP-COMBINED-354-VISUAL-ACCEPT-01 — combined rendered visual acceptance

Non-author combined rendered visual acceptance for exact final product candidate
**`fc7e8a0dc0d3cd88e33092bc01a28fb0c8255ad2`**
(tree `d2823f0f9575b642a9328a985ec8ecabbf85b587`, APP_VERSION **2.58.354**,
schema global `user_version 65` / additive shop schema `56`, prompt fingerprint
`1ade908a92cc`).

Worktree: `/scratch/worktrees/b09e23f3a1543f6e/LP-COMBINED-354-VISUAL-ACCEPT-01`,
branch `evidence/lp-combined-354-visual-accept-01`, base/evidence HEAD
`272a3bf9bb6b95d2b297cd9f1b824ca219b0a267`
(tree `2be75db8451c9883c5a5b0c9e677688b3fa9b864`). Evidence only under
`evidence/lp-combined-354-visual-accept-01/**`; product/test/version/workflow/
production/AGENTS files were not modified; prior evidence packages were not
modified. **No final approval; workflow task not marked.**

**Surface notice:** all checks ran on isolated local real-candidate stands
(`scripts/stand.py` for real FastAPI `/api/*`, `web/index.html`, `web/app.js`,
`web/app.css`, `web/shop.html`, prompt/config/task-scope/memory/SQLite services;
and `scripts/telegram_*.py` for real aiogram Dispatcher/handlers/services/SQLite
with `tests/support/virtual_telegram_sim.py` and the existing read-only
`tools/virtual_sim_viewer`). Only external boundaries are simulated
(PostgreSQL/in-memory journal boundary, Telegram transport/initData/Stars,
model/L1/Writer/checkup provider, external effect/reader boundaries, virtual
clock). **These are local simulations and a local read-only viewer, not the
official Telegram client and not production; live Telegram was unavailable and
is not claimed.**

## Results

| Scope / surface | Driver | Checks | PASS | FAIL | PNG |
|---|---|---:|---:|---:|---:|
| Web/MiniApp/admin combined (shop/T01/checkout/status/timezone, prompt inherit/save/reload/F01 409, PERMsoc/task-scope, dream diagnostics/status) | Playwright Chromium headless, 1440×900 / 1280×900 / 390×844 / 320×640 | 922 | 921 | 1 | 63 |
| Same combined Web surfaces independently | MCP Browser Use `browser_exec` own Chromium, same 4 widths | 241 | 241 | 0 | 30 |
| F-01 server operation_id/payload idempotency + 409 probe | isolated stand API probe | 6 | 6 | 0 | — |
| All 27 supported per-chat prompt keys local→inherit→restore→own | isolated stand API probe | 270 | 270 | 0 | — |
| Telegram populated-group combined scenarios | simulator (8 runs) | 230 | 230 | 0 | 32 |
| Telegram shop/active/T01/moderation hotfix lifecycle | simulator (13 runs) | 389 | 387 | 2 | 26 |
| Telegram prompt inheritance + checkup message | simulator (1 run) | 36 | 36 | 0 | — |
| Telegram Law 14 authorial fallback/equal-choice/dedup | simulator (3 runs) | 67 | 67 | 0 | — |
| Telegram rendered viewer (25 HTML) | Playwright Chromium, 1280×900 + 360×1024 | 796 | 796 | 0 | 50 |
| Telegram rendered viewer (25 HTML) | independent MCP Browser Use own Chromium, 1440×900 + 390×844 | 846 | 846 | 0 | 40 |
| **Total** | | **3803** | **3800** | **3** | **241** |

Playwright/Browser Use page_errors=0, console_errors=0 in both viewer drivers;
Web Playwright page_errors=0, console_errors=0; Browser Use Web console_errors
empty. Keyboard labels/titles/readable sizes and touch geometry verified in the
local viewer. Three failed checks are the two findings below, not hidden or
waived.

## Scope #1 — Web / MiniApp / admin combined

- **Shop / active services / T-01:** storefront and MiniApp at 4 widths;
  active services rows and bound cancel/stop controls (confirmation, error,
  busy, one obligation changed, others preserved), purchases/history/status
  truthful labels, vote countdown tied to `shop_votes.closes_at` (T-01 verified
  again on 2.58.354: `15.12 15:00 · осталось 1 ч`, not quote TTL), timezone
  `Asia/Yekaterinburg`, image pack without prompt field/request with real
  `awaiting_payment` order `pack_size=5` 750 ⭐, participant isolation, empty/
  loading/error states, no internal tokens.
- **Prompt library / F-01 / 409:** inherited vs own state, inherit-global,
  history/inherit/restore entries, immediate card refresh, 409 conflict
  banner/draft/inline alert, all 27 supported per-chat prompt keys through
  real HTTP (270/270), checkup prompt exact module bytes (len 3462, sha256
  `3140bb36404467973eb4d34afccb5409add55262d251d6d7a60b8df333980052`).
  Save → full reload → edit → save V2 applies new server value/new revision
  with distinct operation nonces in Playwright and Browser Use at all four
  widths; retry same op+payload is idempotent; reused op+changed payload gives
  409 `operation_id_conflict` with no write; rendered operation-id 409 UI keeps
  draft/no false success.
- **PERMsoc / task-scope:** catalog item «Славик: ответ «пошёл нахуй»»,
  description/details, search, accessible empty search; admin task-scope
  global/chat inherit/override/reset, critical param/module locks, member 403
  no-leak, API 422 safe, invalid server state, draft preservation on 422/403;
  saved/reopened/reloaded.
- **Dream diagnostics/status:** real SQLite `memory_dream_log` `gate_disabled`
  and `budget_skip`; sleep history labels/filters (including 320×640 O-01
  residual), memory diagnostics panel and status page; no fake counts.
- **Seams:** shared SPA navigation shop → prompts → PERMsoc → sleep history →
  memory → status → shop; no blocking overlay; reload/reopen; scope switch
  chat A → P1 preserving own prompt; desktop/mobile.
- **Finding O-01 [Low, known residual]:** at 320×640 the sleep-history active
  tab «История» is partially offscreen inside the horizontal scrollable
  `.workspace-tabs--scroll` (button left 274/right 362 vs viewport 320).
  Playwright `dream.320x640.history.no_offscreen_controls` FAIL; Browser Use
  `bu.o01.320x640.residual_unchanged` confirms same geometry, docOverflow=0 and
  parentScrollable=true. Not fixed.

## Scope #2 — Telegram populated simulator/viewer combined

- **Shop / active services / T-01:** 8 populated-group scenarios (230/230) and
  13 shop/moderation lifecycle runs (389 checks, 387 PASS / 2 FAIL M-01; the 10
  shop/T-01 runs all PASS, new moderation runs 35/37): main menu,
  checkout confirm/term/preview/cancel, expiry/stale callbacks, owner-free vs
  member payable, image pack, late result cancellation, participant/forum
  isolation, active services with timezone/cancel controls, purchases/history
  truthfulness, vote closes_at (T-01 PASS), refresh/edge vote states honest.
- **Prompt inheritance + checkup:** 36/36 — real prompt registry/journal +
  `CheckupService` + `handlers.checkup`: chat own → inherit global → global
  edit → restore chat; provider system bytes start with expected layer;
  delivered Telegram messages in all 4 states without raw tools/JSON/enums;
  `prompt_readback` exact; factory bytes unchanged; memory.health dream
  diagnostics counts in tool result and human final message.
- **Law 14 authorial fallback (P0D):** 67/67 — real `DirectChatService`/
  Dispatcher on populated virtual chat with provider auth failure at external
  boundary: two participants get authorial `CHAT_ERROR_PHRASES` verbatim
  («внутренняя ошибка базы, иди нахуй» in this run), reply to own message, no
  keyboard, no false Writer success; duplicate update idempotent; active vote
  unchanged; fallback event has tg_message_id/digest/chars but no raw text;
  recovery Writer reply; controlled equal random choice delivers the same
  authorial phrase «мои мозги расплавились от твоего бреда» to two independent
  turns (repeat allowed, no filter/rotation/cooldown), neutral-pool calls=0;
  concurrent update dedup and post-send failure add no duplicate. Roughness or
  authorial phrase content is not treated as a defect (Law 14).
- **New moderation durable hotfix flows:**
  - `moderation-deferred` PASS: approved absent-target ban (`BanChatMember`
    rejected with USER_NOT_PARTICIPANT on simulated Telegram boundary)
    persists durable `moderation_deferred` directive, order delivered pending
    enforcement, no false ban; one truthful public result («Участник сейчас
    отсутствует; действие применится сразу после его возвращения»); `/shop`
    home shows active service; `sp:active` row `Модерация — бан — Лёха —
    действует бессрочно · чат: Тестовая` with bound `Остановить: Модерация —
    бан — Лёха` `sp:oc:<order_id>`; pressing stop shows one callback toast
    «Действие остановлено.», cancels directive, in-place refresh shows
    «Активных услуг пока нет», no new message/duplicate clarification.
  - `moderation-restore-applied` PASS: legacy failed/cancelled order with an
    already-sent stale result «Действие ожидает применения.»; before restore
    `/shop`, active/purchases/status truthfully show «Отменено» and no stale
    waiting; restoration of already-applied ban edits that exact message in
    place to truthful «Действие выполнено», sends exactly ONE clarification
    («Telegram показывает участника заблокированным; бот сохраняет активную
    проверку ограничения.»), no second ban/new order, guard active, repeat
    restore `already_restored` with no new message/edit; active services shows
    restored row with bound stop control.
  - `moderation-restore-deferred` **2 FAIL = finding M-01**: restoration of a
    legacy failed/cancelled order while target is absent creates deferred
    obligation and sends exactly ONE truthful clarification
    («Участник сейчас отсутствует, поэтому бан применится сразу после его
    возвращения.»), repeat is idempotent/no duplicate, later join applies the
    ban once and marks vote effect_state=applied; **however the already-sent
    public result message stays «Голосование прошло. Действие ожидает
    применения.» both after deferred restoration and after the later join.**
    This violates truthful result/no stale waiting execution. See `FINDINGS.md`.
- **Rendered viewer:** 25 runs (8 combined + 13 shop/moderation + 1 checkup +
  3 Law14), 25 HTML, Playwright 796/796 + Browser Use 846/846, 0 page/console
  errors, no overflow/clipped controls, simulation/verdict badges truthful
  (including FAIL badge for `moderation-restore-deferred`).

## Findings and gaps

- **M-01 [High]** — deferred moderation restoration leaves stale public result
  «Действие ожидает применения.» after `restored_deferred` and after join
  execution; one clarification is correct, applied path is correct. Not fixed.
- **O-01 [Low]** — known 320×640 sleep-history tab offscreen residual; not fixed.
- Live Telegram unavailable/honest gap: no official client/WebView, real
  Telegram/Stars, live LLM or production checks. External model/fallback/
  Telegram boundaries are simulated; checkup rich Markdown falls back to plain
  in local transport; official client touch-target sizes are not client
  guarantees. Evidence-only visual acceptance did not rerun product pytest
  suites.

## Evidence map

- `identity.json`, `checks/identity.txt`, `raw/head-refs.txt` — candidate
  `fc7e8a0d`/tree `d2823f0f`, base `272a3bf9`, product diff empty, version/
  schema/prompt identity.
- `checks/SUMMARY.txt`, `checks/commands.txt`, `json/summary.json` — counts,
  commands, findings and gaps.
- `checks/playwright.txt`, `json/playwright_checks.json`, `raw/playwright-network.jsonl`
  — Web Playwright 922 checks, 63 PNG, 0 page/console errors, O-01 failure.
- `checks/browseruse.txt`, `json/browseruse_checks.json`, `raw/browseruse-log.txt`
  — Web Browser Use 241 checks, 30 PNG, O-01 observation.
- `checks/f01-server-probe.txt`, `raw/f01-server-probe.json`,
  `checks/backend-all-keys.txt`, `json/backend_all_keys.json` — 6/6 and 270/270.
- `checks/telegram-combined.txt`, `json/telegram_combined_checks.json` — 230/230.
- `checks/telegram-shop-lifecycle.txt`, `json/telegram_shop_lifecycle.json` —
  389 checks (387 PASS/2 FAIL M-01), 13 runs.
- `checks/telegram-checkup.txt`, `json/telegram_checkup_checks.json` — 36/36.
- `checks/telegram-law14.txt`, `json/telegram_fallback_*.json`,
  `json/telegram_law14_equal_choice.json` — Law 14 67/67.
- `checks/playwright-viewer.txt`, `json/playwright_viewer_checks.json` —
  796/796; `checks/browseruse-viewer.txt`, `checks/browseruse-viewer.json` —
  846/846; `json/rendered_runs.json`, `raw/render/*.html`,
  `raw/telegram-sim-runs/` — 25 runs/rendered HTML.
- `png/` — 241 screenshots: 63 Web Playwright + 30 Web Browser Use + 32 combined
  simulator + 26 shop/moderation simulator + 50 Playwright viewer + 40 Browser
  Use viewer (desktop/mobile).
- `scripts/` — reproducible evidence scripts (not product code); `SHA256SUMS` —
  package checksums.
