# LP-COMBINED-354-FINAL-VISUAL-ACCEPT-01 — final combined rendered visual acceptance

Non-author final combined rendered visual acceptance for exact product
candidate **`c14067c2da9160f0bd863d94dc60af9224dfd406`**
(tree `ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d`, APP_VERSION **2.58.354**,
schema global `user_version 65` / additive shop schema `56`, prompt fingerprint
`1ade908a92cc`). This candidate includes the systemic moderation/membership
merge and the M-01 deferred public-result reconciliation fix.

Worktree: `/scratch/worktrees/b09e23f3a1543f6e/LP-COMBINED-354-FINAL-VISUAL-ACCEPT-01`,
branch `evidence/lp-combined-354-final-visual-20261216`, base/evidence HEAD
`e4713aff23b5ea382460b84fa07763a20e7efeb6`
(tree `2d35f7c7537c8b588ae7e839312b06994c0d9cc2`). Evidence only under
`evidence/lp-combined-354-final-visual-accept-01/**`; product/test/version/
workflow/production/AGENTS files were not modified; prior evidence packages
were not modified. **No final approval; workflow task not marked.**

**Surface notice:** all checks ran on isolated local real-candidate stands
(`scripts/stand.py` for real FastAPI `/api/*`, real `web/index.html`,
`web/app.js`, `web/app.css`, `web/shop.html`, shop/prompt/config/task-scope/
memory/SQLite services; and `scripts/telegram_*.py` for real aiogram
Dispatcher/handlers/services/SQLite with `tests/support/virtual_telegram_sim.py`
and existing read-only `tools/virtual_sim_viewer`). Only external boundaries are
simulated (PostgreSQL/in-memory journal boundary, Telegram transport/initData/
Stars, model/L1/Writer/checkup provider, external effects/readers, virtual
clock). **Local simulation and local read-only viewer only, not the official
Telegram client and not production; live Telegram was unavailable and is not
claimed.**

## Results

| Scope / surface | Driver | Checks | PASS | FAIL | PNG |
|---|---|---:|---:|---:|---:|
| Web/MiniApp/admin combined (shop/T01/checkout/status/timezone, prompt inherit/save/reload/F01 409, PERMsoc/task-scope, dream diagnostics/status) | Playwright Chromium headless, 1440×900 / 1280×900 / 390×844 / 320×640 | 922 | 921 | 1 | 63 |
| Same combined Web surfaces independently | MCP Browser Use `browser_exec` own Chromium, same 4 widths | 241 | 241 | 0 | 30 |
| F-01 server operation_id/payload idempotency + 409 probe | isolated stand API probe | 6 | 6 | 0 | — |
| All 27 supported per-chat prompt keys local→inherit→restore→own | isolated stand API probe | 270 | 270 | 0 | — |
| Telegram populated-group combined scenarios | simulator (8 runs) | 230 | 230 | 0 | 32 |
| Telegram shop/active/T01/moderation hotfix lifecycle | simulator (13 runs) | 392 | 392 | 0 | 26 |
| Telegram prompt inheritance + checkup message | simulator (1 run) | 36 | 36 | 0 | — |
| Telegram Law 14 authorial fallback/equal-choice/dedup | simulator (3 runs) | 67 | 67 | 0 | — |
| Telegram rendered viewer (25 HTML) | Playwright Chromium, 1280×900 + 360×1024 | 796 | 796 | 0 | 50 |
| Telegram rendered viewer (25 HTML) | independent MCP Browser Use own Chromium, 1440×900 + 390×844 | 846 | 846 | 0 | 40 |
| **Total** | | **3806** | **3805** | **1** | **241** |

Playwright page_errors=0, console_errors=0; Browser Use Web no page errors and
empty console errors; both Telegram viewer drivers 0 page/console errors;
keyboard labels/titles/readable sizes and touch geometry verified in the local
viewer. The single failed check is the known documented Web O-01 residual
below. M-01 is confirmed fixed and all new moderation flow checks PASS.

## Scope #1 — Web / MiniApp / admin combined

- **Shop / active services / T-01:** storefront and MiniApp at 4 widths;
  active services rows and bound cancel/stop controls (confirmation, error,
  busy, one obligation changed, others preserved), purchases/history/status
  truthful labels, vote countdown tied to `shop_votes.closes_at` (T-01 verified
  again on 2.58.354: `15.12 15:00 · осталось 1 ч`), timezone
  `Asia/Yekaterinburg`, image pack without prompt field/request with real
  `awaiting_payment` order `pack_size=5` 750 ⭐, participant isolation, empty/
  loading/error states, no internal tokens.
- **Prompt library / F-01 / 409:** inherited vs own state, inherit-global,
  history/inherit/restore entries, immediate card refresh, 409 conflict
  banner/draft/inline alert, all 27 supported per-chat prompt keys through
  real HTTP (270/270), checkup prompt exact module bytes (len 3462, sha256
  `3140bb36404467973eb4d34afccb5409add55262d251d6d7a60b8df333980052`).
  Save → full reload → edit → save V2 applies new value/new revision with
  distinct operation nonces in Playwright and Browser Use at all four widths;
  retry same op+payload idempotent; reused op+changed payload 409
  `operation_id_conflict` no write; rendered operation-id 409 UI keeps draft/no
  false success.
- **PERMsoc / task-scope:** catalog «Славик: ответ «пошёл нахуй»»,
  description/details, search, accessible empty search; admin task-scope
  global/chat inherit/override/reset, critical locks, member 403 no-leak, API
  422 safe, invalid server state, draft preservation on 422/403; save/reopen/
  reload.
- **Dream diagnostics/status:** real SQLite `memory_dream_log` `gate_disabled`
  and `budget_skip`; sleep history labels/filters, memory diagnostics panel
  and status page; no fake counts.
- **Seams:** shared SPA navigation shop → prompts → PERMsoc → sleep history →
  memory → status → shop; no blocking overlay; reload/reopen; scope switch
  chat A → P1 preserving own prompt; desktop/mobile.
- **O-01 [Low, known Web residual, documented/allowed]:** at 320×640 the
  sleep-history active tab «История» is partially offscreen inside horizontal
  scrollable `.workspace-tabs--scroll` (button left 274/right 362 vs viewport
  320). Playwright `dream.320x640.history.no_offscreen_controls` FAIL; Browser
  Use `bu.o01.320x640.residual_unchanged` confirms same geometry,
  docOverflow=0 and parentScrollable=true. Not fixed; allowed documented
  residual.

## Scope #2 — Telegram populated simulator/viewer combined

- **Shop / active services / T-01:** 8 populated-group scenarios (230/230) and
  13 shop/moderation lifecycle runs (392/392): main menu, checkout confirm/
  term/preview/cancel, expiry/stale callbacks, owner-free vs member payable,
  image pack, late result cancellation, participant/forum isolation, active
  services with timezone/cancel controls, purchases/history truthfulness, vote
  `closes_at` (T-01 PASS), refresh/edge vote states honest.
- **Prompt inheritance + checkup:** 36/36 — real prompt registry/journal +
  `CheckupService` + `handlers.checkup`: chat own → inherit global → global
  edit → restore chat; provider system bytes start with expected layer;
  delivered Telegram messages in all 4 states without raw tools/JSON/enums;
  `prompt_readback` exact; factory bytes unchanged; memory.health dream
  diagnostics counts in tool result and human final message.
- **Law 14 authorial fallback (P0D):** 67/67 — real `DirectChatService`/
  Dispatcher on populated virtual chat with provider auth failure at external
  boundary: two participants receive authorial `CHAT_ERROR_PHRASES` verbatim
  («внутренняя ошибка базы, иди нахуй» and «мои мозги расплавились от твоего
  бреда» in this run), reply to own message, no keyboard, no false Writer
  success; duplicate update idempotent; active vote unchanged; fallback event
  has tg_message_id/digest/chars but no raw text; recovery Writer reply;
  controlled equal random choice delivers the same authorial phrase «мои мозги
  расплавились от твоего бреда» to two independent turns (repeat allowed, no
  filter/rotation/cooldown), neutral-pool calls=0; concurrent update dedup and
  post-send failure add no duplicate. Roughness/authorial phrase content is not
  treated as a defect (Law 14).
- **New moderation durable hotfix flows (including M-01 fix):**
  - `moderation-deferred` PASS (16/16): approved absent-target ban (simulated
    Telegram `BanChatMember` rejects USER_NOT_PARTICIPANT) persists durable
    `moderation_deferred` directive, order delivered pending enforcement, no
    false ban; one truthful public result («Участник сейчас отсутствует;
    действие применится сразу после его возвращения»); `/shop` home shows
    active service; `sp:active` row `Модерация — бан — Лёха — действует
    бессрочно · чат: Тестовая` with bound `Остановить: Модерация — бан — Лёха`
    `sp:oc:<order_id>`; stop shows one callback toast «Действие остановлено.»,
    cancels directive, in-place refresh «Активных услуг пока нет», no new
    message/duplicate clarification.
  - `moderation-restore-applied` PASS (13/13): legacy failed/cancelled order with
    sent stale result «Действие ожидает применения.»; before restore
    `/shop`/active/purchases/status truthfully show «Отменено»; restoration of
    already-applied ban edits that exact message in place to «Действие
    выполнено», sends exactly ONE clarification («Telegram показывает
    участника заблокированным; бот сохраняет активную проверку ограничения.»),
    no second ban/new order, guard active, repeat `already_restored` no
    message/edit; active services restored row with bound stop control.
  - `moderation-restore-deferred` **PASS (11/11) — M-01 FIXED:** legacy
    failed/cancelled order with sent stale result «Голосование прошло. Действие
    ожидает применения.», target absent: restoration returns
    `restored_deferred`, sends exactly ONE truthful clarification
    («Участник сейчас отсутствует, поэтому бан применится сразу после его
    возвращения.») and **edits message 1003 in place once** to truthful
    absent-target text (`presented_effect_state="deferred"`, no «ожидает
    применения»). Repeat restoration is `already_restored` with no extra edit/
    message/clarification (1 edit). On return, real join handler applies the ban
    once, marks vote `effect_state="applied"`, and **edits the same message
    again** to «Голосование прошло: 2 за, 0 против. Действие выполнено. …»
    (`presented_effect_state="applied"`, 2 edits total). Duplicate join +
    `recover_stale` add no edit/message/clarification; events are exactly
    `public_result_edited=2`, `deferred_applied=1`; banned list has one target.
- **Rendered viewer:** 25 runs (8 combined + 13 shop/moderation + 1 checkup +
  3 Law14), 25 HTML, Playwright 796/796 + Browser Use 846/846, 0 page/console
  errors, no overflow/clipped controls, simulation/verdict badges truthful.

## Findings and gaps

- **M-01 [Fixed on c14067c2, confirmed]:** deferred restoration stale pending
  message reconciliation now works after restore and after join-applied ban;
  no stale «ожидает применения» remains, clarification single/no duplicates.
- **O-01 [Low, known Web residual, allowed documented]:** 320×640 sleep-history
  «История» tab partially offscreen inside `.workspace-tabs--scroll`; only
  failed check; geometry unchanged/documented; not fixed.
- **Systemic merge core:** no new regressions found in rechecked shop/active/
  prompt/checkup/Law14/moderation rendered flows on the final candidate.
- Live Telegram unavailable/honest gap: no official client/WebView, real
  Telegram/Stars, live LLM or production checks. External model/fallback/
  Telegram boundaries simulated; checkup rich Markdown plain fallback in local
  transport; official client touch-target sizes not measured. Evidence-only
  visual acceptance did not rerun product pytest suites.

## Evidence map

- `identity.json`, `checks/identity.txt`, `raw/head-refs.txt` — candidate
  `c14067c2`/tree `ef4c8a4b`, base `e4713aff`, product diff empty.
- `checks/SUMMARY.txt`, `checks/commands.txt`, `json/summary.json` — counts,
  commands, M-01 result, findings and gaps.
- `checks/playwright.txt`, `json/playwright_checks.json`, `raw/playwright-network.jsonl`
  — Web Playwright 922 checks, 63 PNG, 0 page/console errors, O-01 failure.
- `checks/browseruse.txt`, `json/browseruse_checks.json`, `raw/browseruse-log.txt`
  — Web Browser Use 241 checks, 30 PNG, O-01 observation.
- `checks/f01-server-probe.txt`, `raw/f01-server-probe.json`,
  `checks/backend-all-keys.txt`, `json/backend_all_keys.json` — 6/6 and 270/270.
- `checks/telegram-combined.txt`, `json/telegram_combined_checks.json` — 230/230.
- `checks/telegram-shop-lifecycle.txt`, `json/telegram_shop_lifecycle.json` —
  392/392, 13 runs, M-01 and moderation flows.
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
- `scripts/` — reproducible evidence scripts; `SHA256SUMS` — package checksums.
