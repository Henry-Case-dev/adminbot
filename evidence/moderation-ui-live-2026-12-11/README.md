# MODERATION-PREVIEW-SELECTOR-01 — independent rendered UI verification

**Verdict: Approved** (with two non-blocking, pre-existing observations listed at the end).

- Task: `MODERATION-PREVIEW-SELECTOR-01`
- Candidate: `292f86314`
- Verified HEAD: `5bac6423f879da505095711d4a7803856e67d779`
- UI identity: `git diff 292f86314..HEAD -- web/ tests/js/moderation_preview_selector_test.js`
  reports only `web/api/shop.py`; `web/index.html`, `web/app.js` and the JS
  test are byte-identical to the reviewed candidate.
- Independent executor: non-authoring (no product code, prompt, config or
  data changed).
- Tools: Playwright MCP (Chromium) **and** Browser Use
  (`browseruse_browser_exec`, separate Chromium/temp profile).

## What was rendered

A small static harness served the **real** `web/index.html`, `web/app.js`,
`web/static/app.css`, `web/static/vendor/**` (including Vue 3) and
`web/static/telegram-init.js`. Only `/api/**` was mocked with controlled
fixtures; the UI code, Vue renderer, CSS, event handlers and DOM are the real
application. The harness injected one fake `sessionStorage['adminbot.initData']`
value so the app boots outside Telegram. That is the only document change.

Reproduction harness (copy in `harness/server.py`):

```bash
cd /workspace/adminbot/evidence/moderation-ui-live-2026-12-11/harness
setsid python3 server.py > /tmp/mod-ui-harness.log 2>&1 < /dev/null &
curl -s http://127.0.0.1:8899/api/me        # fixture user (global admin)
curl -s 'http://127.0.0.1:8899/__reset'
curl -s 'http://127.0.0.1:8899/__scenario?name=normal'
```

Scenario names used: `normal`, `stale`, `network`, `timeout`, `preview422`,
`empty`, `save_422`, `save_ok`, `store_normal`, `store_legacy_free`,
`store_empty`. `harness/last-server-log.json` contains the final clean
request log (threshold run).

### Playwright

MCP Playwright was driven on `http://127.0.0.1:8899/?<cache-buster>#/shop`:
`Управление` → `Настроить` (moderation) → `Цены для участников`. Viewports:
`1280x1000`, `1024x768`, `390x844`, `360x640`, `844x390`. New page per
scenario with a `console`/`pageerror` listener; screenshots written directly
to this directory.

### Browser Use

`browseruse_browser_exec` on the same harness/scenarios, with coordinate
clicks (`click_at_xy`), real keyboard typing (`type_text`) and CDP screenshots.
Important detail: mobile layout requires
`cdp("Emulation.setDeviceMetricsOverride", width=390, height=844,
deviceScaleFactor=1, mobile=True, screenWidth=390, screenHeight=844)`;
without `mobile=True` the tab stayed `1440x813` and was discarded (the stale
screenshot was removed, not used as evidence).

## Results (actual values)

### 1. Standalone bottom preview removed — PASS

- `data-shop-admin-effective-preview`, `data-shop-admin-preview-action`,
  `data-shop-admin-preview-toggle`: **absent from DOM and source** (0 hits).
- «Показать цены», suffixes «— срок» / «— разово», technical server-calculation
  note: **absent**.
- Exactly **one** `[data-shop-admin-action-preview]` block, inside the `Мут`
  long action whose mode is `Бесплатно до…`; other long actions (tiers/free/
  disabled) have none.
- «Цены для участников» is a `<details>` directly under `Мут`, after its mode
  select and free-window input.

Screenshots: `desktop-inline-preview.png`, `browseruse-desktop-preview.png`.

### 2. Live recalculation, no stale values — PASS

Initial server rows: `1 ч — Бесплатно`, `6 ч — Бесплатно`, `Сутки — 500 ★`,
`Неделя — 1000 ★`, `Бессрочно — 5000 ★`, `Архив 30 дней — недоступно`.

- Price edit `Неделя 1000 → 777`: immediately after input the old rows are
  gone (`0` rows, body `Считаем…`), then the server response shows `777 ★`.
  Server log receives a new POST with the edited tier grid.
- Threshold edit `6 ч → 1 ч`: immediately `0` rows / `Считаем…`, then
  `1 ч — Бесплатно`, `6 ч — 300 ★`, rest unchanged.
- Stale race (`stale` fixture): first request is delayed 1.6 s and would
  return `1111 ★`; the edited request returns `777 ★` in 100 ms. The slow
  response is discarded: final UI `777 ★` and no `611/888/1111/5111` text.
  Log: `call1 body week=1000 resp=1111 (discarded)`, `call2 body week=777
  resp=777 (rendered)`.

Screenshots: `desktop-after-price-change.png`,
`desktop-threshold-recalculated.png`,
`desktop-stale-after-slow-response.png`, `browseruse-desktop-stale.png`.

### 3. Human-readable preview errors — PASS

| State | Rendered text | Raw tokens |
|---|---|---|
| network abort (status 0) | `Не удалось получить цены. Проверьте соединение и повторите.` | none |
| 15 s timeout (client 15 000 ms) | same text, after 15 056 ms | none |
| HTTP 422 `{"detail":{"code":"invalid_tiers"}}` | `Проверьте тарифы: сохранённые значения некорректны.` | none |
| HTTP 200 empty shared grid | `В сетке пока нет тарифов.` | none |

No `network`, `[object Object]`, `HTTP <code>` or raw issue code is rendered.
Both Playwright and Browser Use produced the same strings.

Screenshots: `mobile-preview-network-error.png`,
`mobile-preview-timeout-error.png`, `mobile-preview-422-error.png`,
`mobile-preview-empty-grid.png`, `browseruse-mobile-network-error.png`.

### 4. Disabled tier and «Бессрочно» — PASS (inline preview)

- Disabled tier renders `Архив 30 дней · 30 дн · недоступно`; it is **not**
  shown as `Бесплатно` and no `700 ★` price leaks into the preview.
- Indefinite tier renders `Бессрочно · 5000 ★` — the duration cell is empty,
  so the word «Бессрочно» occurs once in the row.
- Same result in Browser Use mobile/desktop.

Screenshots: `preview-disabled-tier.png` (element), `mobile-390-layout.png`,
`browseruse-mobile-390-preview.png`.

### 5. Composition and responsive layout — PASS

Four blocks in order: **Тарифы → Длительные действия → Разовые действия →
Полномочия**. Threshold input lives inside its own `Мут` block below the mode
select. All five one-shot actions are one row each (40 px desktop / 44 px
mobile). `Полномочия` block is present; in global scope it states
`Настройка задаётся отдельно для каждого чата.`

Measured (Playwright):

| Viewport | document overflow | editor-body overflow | footer overlap | body bottom == footer top |
|---|---|---|---|---|
| 1280×1000 | 0 | 0 | no | 812 = 812 |
| 1024×768 | 0 | 0 | no | 654 = 654 |
| 390×844 | 0 | 0 | no | 774 = 774 |
| 360×640 | 0 | 0 | no | 570 = 570 |
| 844×390 | 0 | 0 | no | 299 = 299 |

Desktop long actions keep label + mode select on one line. At 390/360 the
label moves above its control (responsive stacking), still one action block,
with no clipping or horizontal scroll. Browser Use independently confirmed
390 px: overflow `0`, footer gap `0`, one-shot heights `44 px`, threshold
below its own select.

Screenshots: `desktop-1280-full-editor.png`,
`desktop-1280-editor-bottom.png` (one-shots + permissions),
`desktop-1280-layout.png`, `desktop-1024-layout.png`,
`mobile-390-layout.png`, `mobile-360-layout.png`,
`landscape-844x390-layout.png`, `browseruse-mobile-390-preview.png`.

### 6. Save: 422 keeps the editor/input/focus; success only after response — PASS

- Before a server call, a missing one-shot price is blocked client-side with
  the existing hint; typing `0` hides the hint.
- Server 422 `tier_invalid` on `t-week/price`:
  editor stays open, `9999999` retained, error rendered under `Неделя`:
  `Максимальная цена — 1 000 000 Stars.`, focus is on that price input,
  `saving=false`, no generic editor error.
- Success: at 180 ms the editor is still open with `saving=true` and button
  `Сохранение…`; it closes only after the delayed 200 response (1.69 s), then
  shows `Настройки сохранены.` Reopening shows `Неделя = 750` and `Мут =
  Бесплатно до… 6 ч` — the posted server state.
- Browser Use reproduced the same 422 and success timings (closed after
  1.44 s).

Screenshots: `mobile-save-422.png`, `browseruse-mobile-save-422.png`,
`desktop-save-success-reopened.png`, `browseruse-save-success-reopened.png`.

### 7. Storefront / checkout — PASS

- Normal fixture: card `от 100 ★` + five tier rows, badge `Оплата доступна`.
  Checkout with selected `Неделя`: `Цена тарифа 1000 ★`, `Стоимость 1000 ★`
  (owner line `Для вас Бесплатно — привилегия владельца`), CTA `Продолжить`.
- Legacy product-level `pricing_mode=free` with
  `moderation.shared_tiers` present: card shows **`Тарифы`**, five real tier
  rows, and **no** `Бесплатно`.
- Empty `shared_tiers: []`: card shows **`Недоступно`**, zero tier rows.
- Browser Use independently reproduced `от 100 ★`, `1000 ★`, `Тарифы`,
  `Недоступно`.

Screenshots: `store-tiers-card.png`, `store-checkout-week-1000.png`,
`store-legacy-free-card.png`, `store-empty-grid-mobile.png`,
`browseruse-store-checkout.png`, `browseruse-store-empty.png`,
`browseruse-store-empty-mobile.png`.

### Console health

Clean-run page: **0 console errors, 0 page errors** across the normal,
preview, recalculation and save flows. `playwright-console-errors.txt` is a
cumulative log from an earlier harness bug (the first server version
JSON-encoded the HTML); it is kept only to avoid hiding a failed attempt and
is **not** a product finding.

## JS contract tests on this HEAD

```
node --check web/app.js                               -> OK
node tests/js/moderation_preview_selector_test.js     -> MODERATION-PREVIEW-SELECTOR-OK
node tests/js/shop_ui_test.js                         -> SHOP-UI-OK
node tests/js/shop_chat_config_web_test.js            -> SHOP-CHAT-CONFIG-WEB-OK
```

## Non-blocking observations (pre-existing, outside the candidate diff)

1. **Storefront/checkout indefinite duplication.** When the server tier name
   is literally `Бессрочно`, the public card and checkout grid render
   `Бессрочно Бессрочно 5000 ★` (name + duration label). Candidate
   `292f86314` deduped this only in the admin inline preview, which is the
   explicit checklist item and passes. The storefront duplication exists in
   the base too; it is a cosmetic copy issue for the queue, not a regression
   of this change.
2. **Checkout disabled tier shows its price.** In the checkout grid the
   owner-disabled `Архив 30 дней` appears as a disabled button with `700 ★`
   (non-selectable, hidden from the storefront card). The explicit
   “disabled tier → недоступно” criterion passes in the inline preview; this
   checkout presentation is pre-existing and does not offer the tier.

## Honest gaps

- No real FastAPI/`web/api/shop.py`: every `/api/**` response is a controlled
  fixture. Server-side pricing resolution, validation, migrations and DB are
  not exercised here.
- No real Telegram Mini App context, TMA signature validation, Telegram
  client or Stars payment. `initData` is fake and only satisfies the client
  boot gate; `/api/me` and access data are fixtures.
- Browser Use used its own Chromium (temp profile), not the owner's Telegram
  desktop/mobile client; TMA safe-area/fullscreen/keyboard behavior is not
  proven by this run.
- The harness fixtures use realistic but synthetic tier names/prices and an
  empty global access context; the chat-scoped editor (checkbox for
  «Модерация администраторов», CAS `expected_updated_at`) was not part of
  this rendered check.

## Evidence index

`metrics.json` — machine-readable values; `harness/server.py` — fixture
server; `harness/last-server-log.json` — clean request log; `*.png` — the
screenshots listed above. No secrets, production data or deployment actions
were involved.
