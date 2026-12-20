> Sanitized read-only copy of the live Telegram Web K failure report for production 2.58.369 (original: `/workspace/adminbot/evidence/review-source-inputs-admin-ui-r2-corrective-03/live-telegram/validation.md`; raw 25 MB evidence and screenshots are not copied into the repository). Account/chat/peer IDs, profile name and process PIDs are redacted; no secrets, initData values, cookies, QR codes, CDP URLs or session/profile values are present.

# Live Telegram Mini App acceptance — ADMIN-UI-R2-CORRECTIVE-03 (production 2.58.369)

**Date:** 2026-12-20 (UTC, checks 01:42–02:12Z)
**Deployed product checked:** production `2.58.369`, HTML `2.58.369` from `/healthz` and UI; approved lineage report `56c5e99d7` / product `79ba04253`, deployed `b47fe8682`.
**Client surface:** official Telegram Web K (`https://web.telegram.org/k/`), real WebApp launched from private bot chat `@PERMsoc_bot` (numeric peer `<bot_peer_id>`, DOM header `Базовичок bot`) via `/menu` reply inline button `🛠 Меню бота` and Web K `LAUNCH` confirmation; actual Mini App URL is Telegram iframe `https://admin-bot.duckdns.org/web/` with real Telegram `initData` (only booleans/length bucket persisted, never values).
**Account / role / scope:** test account `<test_user_id>` (verified in WebApp `initDataUnsafe.user`, `is_bot=false`, not gateway bot identity), UI `LightBaller · admin`, `isGlobalAdmin=true`, scope `Весь бот` / `GLOBAL`.
**Mode:** read-only product/workflow. Evidence only under `evidence/review-source-inputs-admin-ui-r2-corrective-03/live-telegram/`. No product/gateway code edits, no profile/auth reset, no secrets/initData/cookies/QR/raw CDP URLs printed or stored. In-browser GET 503 fault for red-error check was local route interception only (server untouched) and retried to recovery.
**Evidence layout:** `raw/` JSON (37 files), `shots/` screenshots (45), `frames/` sequential frames (35), `scripts/`, `logs/`.

---

## Verdict

| Item | Status | Result |
|---|---|---|
| **R03-06 live Telegram Mini App / matrix 11** | **FAIL** | Authorized official Web K launch, real `initData`, version `2.58.369`, identity/role/scope, assets/CSP and most live scenarios reproduced; **live product defects found**: Help page horizontal overflow/clipping + 11.9px text, `320px` Oversight token bar truncation, and confirmed intermittent scrolled-navigation Decrypt cancellation race. |
| **Matrix 12 production smoke** | **FAIL** (deploy/asset/health PASS; visual smoke FAIL) | `/healthz` 200 `{"status":"ok","version":"2.58.369"}`; `/web/` 200, CSP same-origin + Telegram `frame-ancestors`, 21/21 referenced local assets 200 (18 versioned/hashed `v=2.58.369`, 0 foreign). Live visual scenarios fail at Help overflow and narrow Oversight bar as above. |
| R03-01 Heartbeat live | **PASS** (one narrow-layout caveat) | Full 72×15 live ECG at 860px: 91.3% coverage, peaks/troughs/baseline every frame, continuous phase, real CPU values; 480 compact 85.7%; mobile 390/320 compact fit layout values/peaks; 390 has 3px internal `pre` scrollWidth excess due 15px desktop iframe scrollbar (document/main no overflow). |
| R03-02 Bars live | **FAIL** | Default 480/860 and 390 bars fit with real values (`75/200`, `45105/500000`), legacy DOM 0, gauge 0, one style; **live 320 Oversight** token bar visibly truncates value `45105/500000` → `45105/5000` (last digit lost), while aria keeps full value. |
| R03-03 Particle Scroll live | **PASS** (live Status; hardware/touch limits) | Slow/fast/up wheel sequences on live Status: content-shaped clipped frontier canvas visible during movement, one overlay, settles hidden; z31 above VHS z30 below header z45; cache max 708,757 px/7 blocks, no horizontal overflow. |
| R03-04 Decrypt live | **FAIL (intermittent)** | Normal route/tab transitions (Status/Modules/AI/Memory/Oversight/Access/PERMsoc and Help from top, Oversight tabs, palettes, rapid A→B→C, async Memory) produce cipher frames and clean final DOM; **confirmed race**: from a scrolled Status, Help/Shop navigation produced an engine canceled ~5ms later by internal route scroll reset firing `Scene._onScroll` (stack in `raw/live_destroy_diag.json`); reruns sometimes show normal 300–500ms overlay, so inconsistent live behavior. |
| R03-05 Composition/lifecycle/adaptive live | **FAIL** | Composition/VHS/red error/reduced motion/lifecycle PASS; **Help live page overflows horizontally and clips content at 480 default Web K, 390 and 320**, with 11.9px blockquote text; other routes have no overflow/12px violations. |
| Local round-1..3 evidence | Preserved/unchanged | Local visual round 3 remains PASS on fixture; live R03-06/matrix11–12 were previously NOT_VERIFIED and are now assessed above. |

---

## 1. Live launch / identity / version / assets (R03-06, matrix 11–12)

- Gateway baseline: attach mode, authenticated, one Telegram Web K tab, profile `<durable-test-profile>` untouched; Chromium PID `<chromium_pid>`, gateway PID `<gateway_pid>` remained running.
- Opened actual private bot chat by visible chat-list row `.chatlist-chat[data-peer-id="<bot_peer_id>"]`; header `Базовичок bot`, profile username row `PERMsoc_bot`; no other private chat inspected (`raw/live_open_bot_click.json`, `raw/bot_header_probe.json`, `shots/live_bot_private_chat_open.png`).
- Sent `/menu` as real keyboard input: outgoing `mid=10`, bot reply `mid=11` with `🛠 Меню бота` WebApp inline button (`raw/live_step2_menu_webapp.json`, `shots/live_telegram_chat_menu_reply.png`).
- Clicked WebApp button → Web K confirmation dialog `LAUNCH`/`CANCEL`; clicked real pointer at `LAUNCH` (`raw/live_step2b_launch.json`). Mini App opened inside existing Telegram Web K page as 480×640 iframe `https://admin-bot.duckdns.org/web/` (`raw/frame_probe.json`, `shots/live_miniapp_full_telegram_webk.png`, `shots/live_miniapp_view.png`).
- Inside Mini App (`raw/live_basic.json`):
  - origin `https://admin-bot.duckdns.org`, path `/web/`, title `AdminBot — Админка`, `app-ready=true`;
  - `hasInitData=true` (bucket `>100`), `initDataUnsafe.user.id=<test_user_id>`, `is_bot=false`, `Telegram.WebApp.version=9.6`, platform `web`, color scheme `light`;
  - no `authLocked`, no QR/login; `meUserTitle="LightBaller · admin"`, `isGlobalAdmin=true`, `scopeKind=global`, trigger `Весь бот` (`raw/live_drawer_probe.json`, `shots/live_drawer_open.png`);
  - version visible `2.58.369`; 15/15 script refs and 3/3 CSS refs carry `v=2.58.369&h=[hash]`; 148 resources first load, foreign 0, HTTP ≥400 resources 0;
  - latency: nav timing `domContentLoaded=3342.8ms`, `load=21476.8ms` (atlas requested 3890ms/loaded 21476.6ms); HTTP GET `/web/` 2826ms, `/healthz` 1392ms;
  - CSP response header at `/web/`: `default-src 'self'; script-src 'self' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; frame-ancestors https://web.telegram.org https://*.telegram.org; ...` (`raw/production_http_smoke.json`).

---

## 2. R03-01 Heartbeat live

**Default 480×640 compact (`raw/live_r0301_status.json`, `raw/live_stageD_heartbeat_mobile.json`):**
- 20 samples / 20 distinct frames over ~11s: coverage `0.857` constant, 36/42 trace columns, left-half trace columns 16–20, peaks/troughs/heart all 20/20, phase moved continuously `1.39→10.776` (+9.386), real CPU `54.7%`, series length 10, container `375/375` fit, `doc/mainOverflow=false`.
- Bars in same Status view: CPU/RAM/Disk ASCII `54.7/36/38` (real values), daily background bars `Фон 75/200`, `Сон 53178/300000`; legacy bars DOM 0, CPU gauge 0, no `Шкала процессора`.

**Full-width live 860×640 (`raw/live_stageD_heartbeat_mobile.json`, `shots/live_desktop_r0301_heartbeat*.png`):**
- `compact=false`, `cols=72`, 15 lines × 72 cols; 16 samples / 16 distinct frames; coverage `0.913`; peaks/troughs/baseline/divider/CPU%/heart 16/16; natural gap 0–1 cols (max 4); phase `177.936→182.703` (+4.767 over ~4s); real CPU `54.6→55.0%`, series 21→22; `pre` `718/718` fits; right CPU block/number + `%` present.
- Tooltip hover (`raw/live_tooltip_oversight480.json`, `shots/live_r0301_tooltip_hover.png`): visible text `норма — нагрузка в норме 55% · CPU: 56% · RAM: 36% · Диск: 38% · Статус: polling · Обновлено: …`, `z=55`, no trace overlap; mouse leave closes. Hover opens and mouse leave closes; click while hover-open toggles closed via `toggleHeartbeatTip`; no stuck overlay.
- Refresh/poll: click `Обновить` disabled button/`aria-busy=true`; no duplicate `.nc-wait`/spinner (0/0), no decrypt overlay on poll; completion `20841ms` live (heavy production status/atlas/API latency), values `54.7→55.1`, series `26→27`, no error box; after scrolling heartbeat back into view phase continued (`185.662→186.949` over 1.5s, distinct frames, coverage 0.913) — no reset/reload. Note: button remained disabled ~20s because production refresh was slow; UI showed single busy state, no triple loaders.

**Mobile in-place iframe resize (`shots/live_mobile*_r0301_heartbeat*.png`):**
- 390×844: compact 41 cols, 10/10 distinct, coverage 0.854, peaks/troughs/baseline 10/10, phase +2.176, value 54.6; **`pre` scrollWidth 296 > clientWidth 293 (3px)** with `overflow:hidden`; document/body/main horizontal overflow false. Desktop iframe retains a 15px classic scrollbar (`documentElement.clientWidth` vs `innerWidth`), so 41 columns calculated from `innerWidth` exceed the 293px container; real native mobile overlay-scroll behavior was not available in this client.
- 320×700: compact 31 cols, 9/10 distinct, coverage 0.806, peaks/troughs/baseline 10/10, phase +2.146, value 54.7; `pre` 224/223 within +1px tolerance, document/main overflow false.

**Status:** **PASS** for heartbeat behavior at live 480/860/320 and 390 semantics; note 3px internal narrow 390 scrollbar artifact above (non-congenital to trace itself but part of matrix-09 clipping review).

---

## 3. R03-02 Bars / loading live

- Default live 480×640 entire Status/Oversight (`raw/live_tooltip_oversight480.json`, `raw/live_stageD_heartbeat_mobile.json`, `raw/live_stageD2_fixes.json`):
  - Status server: `CPU ████░ 54.7% | RAM ███░ 36% | Диск ███░ 38%`, 12px, fits (`cw==sw`), inside card.
  - Status budgets: `Фон █… 75/200`, `Сон █░… 53178/300000`; all fit; legacy `.progress/.ctl-progress__track` = 0; `.nc-gauge-details` = 0; no `Шкала процессора`; one glyph/style set (`█░`, 12px/14.64px).
  - Oversight overview loaded: `Фон █████… 75/200`, `Токены ░░… 45105/500000`; `legacy=0`, `gauges=0`, `barsOver=0`, `fit.main=327`.
- 390×844 Oversight loaded: both bars full `75/200`, `45105/500000`, `cw=sw=265`, `barFitAttrs=2`, legacy 0, `barsOver=0`, doc/body/main no overflow (`shots/live_mobile390_r0302_oversight_bars_loaded.png`).
- **320×700 Oversight loaded (FAIL):** live real values `calls=75/200`, `tokens=45105/500000`; visible bar text is **`Токены ░ ░ ░ ░  45105/5000`** — final zero dropped; aria remains full `45105 токенов из 500000 токенов` (`raw/live_stageD2_fixes.json`, screenshot `shots/live_mobile320_r0302_oversight_bars_loaded.png`). Container `cw=sw=195`, `fit.main=195`, 12px; `barsOver=0` only because the formatter already sliced the generated string to 26 columns after computing barW min 8 (26−7−1−12=6 → clamp 8 → 28 > 26). This is a real narrow-width readability/truthfulness defect in the live app. (The 15px desktop iframe scrollbar reduces content width to 195; on actual mobile overlay-scrollbar at 320 the width would be ~210/28 cols and local fixture passed, but this actual Web K narrow-window rendering did not.)
- Loading (refresh): single disabled `Обновить` + `aria-busy=true`, no duplicate `.nc-wait`/spinners, status line unchanged; red error retry state below also shows one error card/retry.

**Status:** **FAIL** (320px Oversight token value truncation; other default/390 widths and single-style/no-legacy semantics pass).

---

## 4. R03-03 Particle Scroll live

`raw/live_r0303_scroll.json`, frames `live_r0303_scroll_{slow,fast,up}*.png` — live 480×640 Status inside Web K iframe, mouse wheel on actual viewport:
- Stacking: scroll overlay fixed `z=31`, `pointer-events:none`, rect `[0,59,480,555]`; VHS `z=30`; header/statusbar `z=45`; background z0; VHS output `.24 screen`; one overlay canvas at all times; no horizontal overflow.
- Slow down 6×160: scrollTop `0→960`; 13 samples, overlay visible 8, 1 visibility transition, clip `inset(422px 0px 0px)`, cached blocks max 7 / 431,377 px, settles hidden.
- Fast down 4×700: scrollTop `1660→3760`; overlay visible 4/5, one transition, cache max 6/708,757 px, settles hidden.
- Up 4×−380: scrollTop `3380→2240`; visible 4/5, one transition, cache max 6/708,757 px, settles hidden.
- Frames show content-shaped particle frontier over cards/text, no ghost/black rectangle; auto budget `{thread:2,vhs:2,scroll:2,decrypt:2}`, effective light.
- Limits: live test used desktop Web K mouse wheel in software/SwiftShader; touch, scrollbar drag, hardware GPU smoothness/recovery not verified live (local round3 covers touch/reduced on fixture; SwiftShader timings remain software-only).

**Status:** **PASS** (live Status slow/fast/reverse + active background; limits noted).

---

## 5. R03-04 Decrypt live

**Normal live transitions (all actual sidebar/dialog pointer clicks or route contract; frames in `frames/`, raw in `raw/live_stageE_decrypt_nav.json`):**
- Sidebar routes after initial navigation: `how` from top (`raw/live_stageF2_all.json`, frame `shots/live_r0304_help_from_top_overlay_94ms.png`, overlay 94–590ms, 1 target); Modules (`live_r0304_modules_110/230ms`, overlay 1, targetCount 2, blocks 3/3 covered frac 1.0); AI (`live_r0304_ai_230ms`, 2 targets, 3/3); Memory (`live_r0304_memory_230ms`, 3 targets, 3/3, async loaded then 1800ms+1600ms poll wait overlay/items 0); Oversight (`live_r0304_oversight_110/230ms`, 2 targets, 2/2); Access (`live_r0304_access_110/230ms`, 2 targets, 3/3); PERMsoc (`live_r0304_permsoc_230ms`, 3 targets, 2/2); Status return (`live_r0304_status_return_230ms`, 1 target, 2/2). All cleaned to overlay 0/reveal items 0; final DOM no masks; frames show dense cipher/frontier.
- Oversight internal mobile tabs: `Память и интеллект`, `Модели и расходы`, `Обзор` each produced overlay + 2–3 targets + 2–3/3 covered blocks then clean; frames `live_r0304_tab_{memory,models,overview}_{120,260}ms.png`.
- Shop: live storefront entry opened `#/shop` (`live_r0304_shop_clean.png` cards 6, balance card); rerun from scrolled Status (`raw/live_stageF2_all.json`) overlay 5 targets, visible 37–368ms, clean. Shop card click opens modal `shop-modal`; Escape closes (`raw/live_stageE2_delayed.json`); local round3 covers full 10-target storefront + connection modal top-layer cipher; live production Shop cards unavailable/services so full storefront cipher was not reproduced on first early click (see race below) and was reproduced in rerun with 5 targets.
- Palette: `Ctrl+K` opens `.palette-panel`, focus `INPUT.palette-input`, typing `мод` preserves value, results `Модули…` etc., Escape closes/focus returns (`raw/live_stageE_decrypt_nav.json`, `raw/live_palette_diag.json`, `shots/live_r0304_palette_open.png`). No 480 decrypt mask: palette is full-viewport and section target collector rejects >99% viewport widths; input remains fully usable (no stale mask/input block). Desktop cipher palette behavior was verified locally.
- Rapid A→B→C via `location.hash` sequence (`#/how,#/modules,#/ai,#/memory,#/oversight,#/access,#/permsoc,#/ai/prompts…` every ~55ms): mid state overlay 1, targets 2, blocks 5/5; settles in 524ms to overlay 0/items 0, final `#/ai/prompts`, subsequent route works (`raw/live_stageE_decrypt_nav.json`).

**Confirmed live defect — scrolled-navigation cancellation race (`raw/live_destroy_diag.json`, `raw/live_stageE2_delayed.json`):**
- With `main.scrollTop=900` on Status then real sidebar `Справка` click: decrypt engine created at `t=5954.6ms`, internal `scroll-area` event `top=0` at `5958.9ms`, `Scene._onScroll → _clearRevealItem` at `5959.3ms`, engine destroyed at `5959.6ms` (~5ms lifetime). Stack: `HTMLElement.onScroll (neural-scene.js:3143) → Scene._onScroll (3317) → _clearRevealItem (1255) → destroy`.
- Same failure for Status→Shop after scrolling to `data-shop-entry` (`scrollTop=1328`): engine `11156.8`, scroll top0 event `11160.9`, `_onScroll` clear `11161.1`, destroy `11161.2` (~4ms).
- Cause: `setTab()` schedules `this.$nextTick(... scrollTop=0)`; scroll event delivered asynchronously after the route reveal engine starts; `NeuralScene._onScroll` clears all active decrypt items by design (scroll takes ownership). If scroll reset fires before engine creation it survives; timing race explains why reruns (`raw/live_stageF2_all.json`) showed Help/Modules/Shop overlays surviving 300–500ms. This is intermittent but confirmed in live Telegram Web K with actual UI clicks, violating consistent whole-section transition on route navigation from scrolled content.

**Status:** **FAIL** (composition/cleanup/tabs/rapid/palette safety mostly pass; confirmed intermittent scrolled-navigation cancellation race remains).

---

## 6. R03-05 Composition / VHS / red error / adaptive / reduced / lifecycle live

**Composition/VHS (`raw/live_stageF_composition_lifecycle.json`, `shots/live_r0305_status_composition.png`):**
- Tokens: `--ui-bg #08090b`, `--ui-panel #121417`, `--ui-text #e9ebef`, `--ui-border #2d3138`, `--ui-danger #f08088`, `--nc-bg-opacity .68`.
- Layers: `.nc-bg` z0 opacity1; VHS z30, output opacity `.24`, `mix-blend-screen`; scroll overlay z31 hidden at rest, `pointer-events:none`; header/statusbar z45; `.card` background `rgba(14,16,20,0.94)`; no old low-contrast wash.

**Red error live:** local-only page.route 503 on GET `/api/status/summary` (server not contacted; 1 intercepted) + click `Обновить` produced `statusError="Не удалось получить статус сервера (HTTP 503)."`, `[data-status-error]` present, computed `background rgba(42, 24, 27, 0.78)`, `border rgb(240, 128, 136)`, retry button; screenshot `shots/live_r0305_red_error.png` shows stale/error summary; after unroute retry recovered (`err=false`, `box=false`, busy false) (`raw/live_stageF2_red.json`).

**Help page live horizontal overflow / 12px failure (`raw/live_stageF2_all.json`, `raw/live_stageF_composition_lifecycle.json`; screenshots `shots/live_help_480_overflow.png`, `shots/live_help_320_overflow.png`):**
- Live route `#/how` at default **480×640**: viewport 480, `main.scrollWidth=645` vs `clientWidth=465` (`mainOverflow=true`), `.help-layout` width409/scrollW617, computed `grid-template-columns: 617.297px`, `.help-toc` width617 inside 409 box → TOC and guide content clipped/pushed right (screenshot clearly cuts all lines at right edge); 28 text elements computed `11.9px` including `blockquote`, `b`, `i` example text under 12px floor.
- 390×844: `main 641 vs 375` overflow266; layout width327, track617; 3+ 11.9px elements.
- 320×700: `main 641 vs 305` overflow336; layout257, track617; 11.9px elements; screenshot shows truncated TOC lines. Document/body themselves `docOverflow=false` because overflow is inside `main.scroll-area`.
- This was not caught by local fixture because fixture Help data did not include same intrinsic-width content; it is deterministic on production data at default official Web K width and narrow viewports. **FAIL matrix-09 / R03-05 / R03-06.**

**Overflow/12px other routes:** 480: Status/Modules/AI/Memory/Oversight/Access/PERMsoc/Shop all `doc/body/mainOverflow=false`, `badFontsCount=0`, `legacyBars=0`, `gauges=0`; 390/320 selected Status/Modules/Memory/Oversight/Shop same clean. Only Help fails overflow/12px.

**Reduced motion (`raw/live_stageF_composition_lifecycle.json`, `shots/live_r0305_reduced_motion.png`):**
- `matchMedia(reduce)=true`; `NeuralScene.stats.effective=off`, `reduced=true`, `static=true`; heartbeat text unchanged across 700ms; VHS canvas count 0, VHS output absent; route `#/modules` overlays 0; scroll to 300 → scroll/decrypt overlays 0; restore `no-preference` → media false, effective light, VHS/engine active, heartbeat/brain resume. PASS.

**Lifecycle 30 route switches (`raw/live_stageF_composition_lifecycle.json`, `shots/live_r0305_after_lifecycle.png`):**
- Baseline → after 30 switches then Status: canvases 9→9, scroll overlays 1→1, decrypt overlays 0, reveal items 0, pending rAF 2→2, DOM elements 1921→1922 (+1), ASCII entries 2, window/document net tracked listeners 0 at final (adds/removes balanced; negative intermediate values reflect pre-existing shell listeners removed on route change), tracked WebGL contexts created31/lost31/active0/detached0 (started after baseline; existing 3 shell GL contexts not in tracked wrapper). No accumulation/leak observed. PASS.

---

## 7. Residual limits / non-blocking observations

1. **Client surface is official Telegram Web K only** (`web.telegram.org/k/`, iframe 480×640, WebApp 9.6/platform web). Native Telegram mobile clients (iOS/Android), Telegram Desktop with real GPU, touch/coarse pointer, keyboard/fullscreen Mini App, and actual mobile overlay scrollbars were not available; 390×844 / 320×700 and 860×640 were exercised by resizing the actual Web K iframe in place. Desktop classic 15px scrollbars contribute to the 390 heartbeat internal 3px and 320 Oversight 195px container findings; actual mobile 320 may fit differently, but live Web K narrow windows are a real supported desktop surface.
2. **Performance:** SwiftShader software WebGL, auto budget level2 (`thread/vhs/scroll/decrypt=2`), startup `load=21.5s` (brain atlas loaded 21.5s), manual refresh completion `20.8s`, HTTP `/web/` 2.8s. Hardware GPU smoothness/recovery and real mobile-perf remain NOT_VERIFIED.
3. **Single live account/scope only:** account `<test_user_id>` / global admin `Весь бот`; non-admin/RBAC denial, chat-scoped switching, real Stars/payment, moderation, and destructive states were not exercised live (read-only scope; local functional evidence covers fixtures).
4. **Local fixture vs live data:** Help overflow and 320 Oversight value truncation are production-data/size findings absent from local fixture; an independent live follow-up should reproduce them after any fix. Earlier Stage-D capture `raw/live_stageD_heartbeat_mobile.json` was taken before Oversight overview finished async load (empty bars); corrected captures `raw/live_stageD2_fixes.json` / `raw/live_tooltip_oversight480.json` are authoritative for Oversight bars. Similarly `raw/live_destroy_diag.json` captures the intermittent race stack; rerun `raw/live_stageF2_all.json` shows normal timing.
5. **Gateway `bot_identity.verified=false`** remains expected/unrelated (gateway user identity verified `<test_user_id>`; bot chat was opened by trusted numeric peer row and username evidence in Mini App flow), same as baseline.

---

## 8. Cleanup / restore verification

- Closed Mini App via real Web K browser-header close button (`btn _BrowserHeaderButton` at 428,58; not CANCEL); iframe gone (`raw/live_cleanup_restore.json`).
- Clicked canonical test chat row «Тестовая»: final header title `Тестовая`, composer visible, no iframe, no login/QR, Web K hash now equivalent public-link form resolving to canonical `TEST_CHAT_ID=<canonical_test_chat_id>` (not raw numeric string); screenshot `shots/live_telegram_canonical_restored.png`.
- Gateway read-only (`raw/gateway_final_sanitized.json`, CDP endpoint redacted): `status` authenticated, mode attach, `telegram_tab_count=1`, identity `<test_user_id>` verified true, canonical_chat `<canonical_test_chat_id>/Тестовая`, composer_visible; `auth-status` authorized true / next_action ready; `diagnose` `chat_title=Тестовая`, `has_composer=true`, `failure=null`; `messages --limit 4` returned canonical test-chat messages (HTTP-ready).
- Processes (`raw/cleanup_processes.json`): Chromium PID `<chromium_pid>` alive, gateway PID `<gateway_pid>` alive, one root <durable-test-profile> Chromium (same profile), no owned live script processes left. No profile reset/copy, no second Chromium, no auth/session exposure.

---

## 9. Key evidence map

- Launch/identity/chat: `raw/live_open_bot_click.json`, `raw/bot_header_probe.json`, `raw/live_step2_menu_webapp.json`, `raw/live_step2b_launch.json`, `raw/frame_probe.json`, `raw/live_basic.json`, `raw/live_drawer_probe.json`; `shots/live_miniapp_full_telegram_webk.png`, `shots/live_drawer_open.png`, `shots/live_bot_private_chat_open.png`, `shots/live_telegram_chat_menu_reply.png`.
- Heartbeat/bars: `raw/live_r0301_status.json`, `raw/live_stageD_heartbeat_mobile.json`, `raw/live_stageD2_fixes.json`, `raw/live_tooltip_oversight480.json`; `shots/live_desktop_r0301_heartbeat*.png`, `shots/live_desktop_r0301_tooltip.png`, `shots/live_r0301_tooltip_hover.png`, `shots/live_mobile390_r0301_heartbeat.png`, `shots/live_mobile320_r0301_heartbeat.png`, `shots/live_mobile390_r0302_oversight_bars_loaded.png`, `shots/live_mobile320_r0302_oversight_bars_loaded.png`, `shots/live_480_r0302_oversight_bars.png`.
- Scroll: `raw/live_r0303_scroll.json`, frames `frames/live_r0303_scroll_*.png`, shots `live_r0303_scroll_*.png`.
- Decrypt/nav: `raw/live_stageE_decrypt_nav.json` (+ partial routes/tabs_shop), `raw/live_stageE2_delayed.json`, `raw/live_stageE2_how.json`, `raw/live_stageE2_shop.json`, `raw/live_destroy_diag.json` (race stack), `raw/live_stageF2_all.json`, `raw/live_palette_diag.json`; frames `live_r0304_*`, shots `live_r0304_*`, `live_r0305_*`.
- Composition/red/reduced/lifecycle/adaptive: `raw/live_stageF_composition_lifecycle.json`, `raw/live_stageF2_red.json`, `raw/live_stageF2_help_metrics.json`; `shots/live_r0305_status_composition.png`, `shots/live_r0305_red_error.png`, `shots/live_r0305_reduced_motion.png`, `shots/live_r0305_after_lifecycle.png`, `shots/live_help_480_overflow.png`, `shots/live_help_320_overflow.png`.
- Production HTTP/cleanup: `raw/production_http_smoke.json`, `raw/live_cleanup_restore.json`, `raw/cleanup_processes.json`, `raw/gateway_final_sanitized.json`, `shots/live_telegram_canonical_restored.png`.
- Re-runnable scripts: `scripts/live_helpers.py`, `live_inspect_common.py`, `live_stageA_basic.py`, `live_stageB_status.py`, `live_stageC_scroll.py`, `live_stageD_heartbeat_mobile.py`, `live_stageD2_fixes.py`, `live_stageE_decrypt_nav.py`, `live_stageE2_delayed.py`, `live_stageF_composition_lifecycle.py`, `live_stageF2_red_help_defect.py`, `live_cleanup_restore.py`; logs under `logs/`.
