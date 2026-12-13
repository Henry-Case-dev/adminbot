# BASELINE — Adminbot 2.58.346 (base `70a34a62`, tree `48880cc8`)

Recorded 13.12.2026 against the real worktree before the Neural Console
prototype. This is the design baseline, not a new requirements document.

## 1. Product and stack

- Product version `2.58.346`, base commit `70a34a62d`, base tree `48880cc8`.
- Frontend is the existing Vue 3 **global build** (`web/static/vendor/vue.global.prod.min.js`)
  with a zero-build, in-DOM template in `web/index.html` (~23.7k lines),
  `web/app.js` (~58.6k lines, Options API), and `web/static/app.css` (~10.7k
  lines). Routing is hash-only; no vue-router, no separate SPA.
- Static assets are self-hosted. Prebuilt Tailwind, pinned Vue/Chart.js/
  DOMPurify/OGL/Liquid Glass are served from `web/static/vendor`.
- FastAPI (`web/app.py`) serves `/web/`, `/static/`, `/api/*` and substitutes
  `__APP_VERSION__`. The old UI is still the production surface.

## 2. Routes and navigation (real)

Sources: `web/app.js` `ROUTE_TO_TAB` / `TAB_TO_ROUTE` / `applyRoute`,
`web/index.html` sidebar/header.

| Area | Real routes |
|---|---|
| Работа | `#/` (Статус), `#/status/graph`, `#/oversight` (Аналитика) |
| Справка | `#/how` |
| ИИ | `#/ai` (hub), `#/ai/llm`, `#/ai/prompts`, `#/ai/names`, `#/ai/speech`, `#/ai/persona` (alias) |
| Память | `#/memory`, `#/memory/rag`, `#/memory/lore`, `#/memory/relations` |
| Модули | `#/modules`, `#/modules/budgets`, `#/modules/images`, `#/modules/vision`, `#/modules/random`, `#/modules/time` |
| Доступ | `#/access`, `#/access/roles`, `#/access/local`, `#/access/admins`, `#/permsoc` |
| Магазин | `#/shop` |

Shell (`web/index.html`):
- `.app-shell` + `.app-sidebar[data-nav-sidebar]` at ≥1200 CSS px;
  drawer between 768–1199; bottom mobile navigation below 768.
- Header carries breadcrumb, unified chat scope selector, search/command
  palette, fullscreen. The active route is `activeNav` from hash.
- Chat scope is root state `activeChatId` (`null` = «Весь бот»/global,
  negative id = chat, positive = DM), persisted in localStorage and sent as
  `X-Chat-Id`.
- `Teleport to="body"` is used for modals/palettes; theme must not depend on
  transforms/filters on their ancestors.

## 3. Home / Статус

- Template branch `activeTab === 'status'` (`web/index.html` ~line 18999).
- Real data from `GET /api/status`: `bot {state, version, uptime_seconds,
  errors_total, started_at}`, `server {cpu_percent, memory, disk, loadavg,
  process}`, `llm[] {module_title, provider, model, key, health}`,
  `uptime.buckets[]`, `intents`, `context`, `experience`, `quantum`.
- Real counts from `GET /api/status/logs?level=…&limit=…`
  (`logs`, `count`, `counts.ERROR/WARNING`), key availability from
  `GET /api/status/key-history` (`providers[].samples[{ts,ok,http_status}]`).
- Existing visual language: dark glass cards, gradients, aurora/polygon
  background, Liquid Glass accents; status health block recolors red on real
  problems.
- Baseline screenshots: `baseline/baseline-home-1440.png`,
  `baseline/baseline-home-390.png`; current old UI after the prototype:
  `screenshots/legacy-ui-1440.webp`.

## 4. Dense settings screen (baseline)

- Existing config screens are tabs of the same `#app` (e.g. `#/ai/llm`
  → `llm_providers`, `#/ai/prompts`, `#/access`, …), rendered from
  `GET /api/config` items and the existing `kv-editor`, `list-editor`,
  `sticky-save`, `secret-field` components.
- Item shape: `{key, category, group, title, description, type, value,
  widget, stage, per_chat, can_edit, …}`; writes go through
  `persistItems()` → `POST /api/config` with per-chat `updated_at`, operation
  id, conflict/`409` handling, and hot reload. `saveConfigItem()` is the
  single-key wrapper.
- The prototype uses `#/ai/llm` as the placeholder for one dense settings
  screen. The old `llm_providers` screen remains reachable by removing
  `?ui=neural`; in the prototype the same route renders the new form.

## 5. Renderer lifecycle in the current UI

- Background owner: `app.js::_syncBgLayer()` toggles exactly one of
  `__PolygonBackground` (Canvas2D polygon, default), legacy
  `__AuroraFlowLegacy`, or CSS page-wash; `setBgPaused()` stops it when the
  document is hidden.
- Glass: `_syncGlassLib()`, `reconcileLiquidGlass()`,
  `_initLiquidGlassObserver()`, `glass-probe.js`, `glass-refraction.js`,
  vendored `liquidglass.core.0.5.3`; aliases `data-glass`, `shell-glass-*`.
- Viewport: existing `visualViewport`/Telegram inset handling
  (`telegram-init.js`, `--app-usable-height`, `--tg-*`), one scroll area,
  header height measurement.
- Visibility: `onVisibilityChange()` pauses background and heartbeat/canvas
  scenes; route changes go through `applyRoute()`.
- Old tests/pins for glass/aurora are not a contract for the new theme; the
  prototype keeps the old UI untouched and does not start old renderers while
  its scene is active.

## 6. APIs and permissions used by the prototype

Read-only: `GET /api/me`, `/api/access/me`, `/api/access/chats`,
`/api/config`, `/api/status`, `/api/status/logs`, `/api/status/key-history`.
Write: existing `POST /api/config` through `persistItems` (batch, typed
values, per-chat scope). No new endpoint, no backend change.

The prototype is gated by `?ui=neural` and only activates on `#/` and
`#/ai/llm` (and `#/ai`). Every other route keeps the current UI; removing the
query param returns to it. `?ui=neural` is not a product rollout switch.

## 7. Local preview baseline

Because the container has no production database/bot session, the evidence
preview (`preview/server.py`) serves the **real** `web/` files and a
representative read-only fixture of the same API shapes. It is not the
product backend and is never deployed. Baseline and prototype screenshots
both use this boundary, so visual comparisons are like-for-like.
