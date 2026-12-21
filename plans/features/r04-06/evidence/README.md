# R04-06 — live-fix интеграция 2.58.374 и комбинированная проверка

**Ветка:** `release/2.58.374-r04`
**База/предыдущий релиз:** deployed production 2.58.373 `090e3257dab72a0fbc6dc79f376340762538ed69` (release lineage `966acf9943d2cb34ea7e175b2cf79bc8b5001aa8`); canonical master `382df005505f8198b5255a1c8a0d6b2a32d0d422`
**Product integration merge commit:** `2bea4f9051de69735543663415f766371ecfd5a6` (tree `83492580dc0acfec6e4791c154f5b56f5b891007`) — merge `feature/r04-05-cognitive-map` HEAD/product `83884936925b6a403534a9ae6e7572a7263e3494`
**Release metadata commit:** `65b86d78f28f01335b747ff16f5f948834d515a4` (tree `f3d98497ed9ef5de38014ebb5e21bd1d8bcd1b1a`) — APP_VERSION **2.58.374**; runtime `web/`, `services/` identical to product integration; version/pin/meta/harness delta
**Evidence commit:** HEAD `release/2.58.374-r04` после коммита этого каталога (evidence/docs/provenance-only delta поверх `65b86d78f`)
**Предыдущие откаты:** 2.58.373 `090e3257d`; 2.58.372 `5db1a45e0`; 2.58.371 `cc53e3ebc`; 2.58.370 `591674872`; 2.58.369 `b47fe8682`; 2.58.368 `c90859206`
**Спецификация:** `plans/ADMINBOT-UI-R2-CORRECTIVE-SPEC-04.md` (R04-01…R04-06)

## Что интегрировано (2.58.374 live-fix R04-05 preload)

| ID | Ветка / HEAD | Product commit | Merge commit | Результат |
|---|---|---|---|---|
| R04-05 | `feature/r04-05-cognitive-map` / `83884936925b6a403534a9ae6e7572a7263e3494` | `83884936925b6a403534a9ae6e7572a7263e3494` | `2bea4f905` | После live 2.58.373 FAIL (холодная готовность map core 14.2–20.1 с > 8 с из-за задержки ленивого unversioned/no-store vis-network на 12–19 с позади ~20 с полного `/api/status`): early `<link rel="preload" as="script" href="/static/vendor/vis-network/vis-network.min.js?v=__APP_VERSION__" data-cog-vis-preload>` в `<head>` до CSS/`app.js`, существующий `_fingerprint_html`/`CacheControlStaticFiles` pipeline даёт `?v=2.58.374&h=f53f833ddb9b` immutable-кэш; `ensureVisNetwork` берёт точный preload href и переиспользует `_visPromise` без дублирующего запроса; сбой vis даёт честный `renderer_failed`/0 canvas/видимое сообщение при сохранённых данных. Map core/full strict subset/load-more, R04-04 summary isolation/deferred, R04-01..03/R04-06 сохранены. |
| R04-04 | `feature/r04-04-qrng` / `202b7e699` | `ee97be393` | `7192c845b` (в 2.58.373) | Сохранено: summary random через изолированное read-only WAL-соединение, `last_check_events` по индексу, deferred field/uses в summary при реальных full field/uses, immediate LfDR. |
| R04-01..03 | prior accepted branches | — | — | Particle Scroll, Heartbeat, Particle Select сохранены без изменений. |
| R04-06 | integration/release | merge `2bea4f905`, metadata `65b86d78f` | — | Версия 2.58.374, combined probe/harness (preload static/hash/cache, cold map delayed full status + vis delay, core/full subset, vis failure), provenance/evidence. |

Предыдущие исправления 2.58.371/2.58.372/2.58.373 и ранее сохранены; vendor bundles/patches не менялись (canvas-ui `9cfcc7a8…`, ascii-rest `10d71218…`); release evidence 2.58.371/2.58.372/2.58.373 не изменялись.

## Комбинированная rendered-проба (финальный кандидат)

`scripts/probe_combined.py` + `scripts/fixture_server.py` (реальные `web/`, синтетический loopback-фикстур; fixture зеркалит `_fingerprint_html`, exact immutable / wrong/plain no-store cache headers, vis preload log/`vis_delay_after_status_ms`/`vis_http`, сохраняет summary deferred/full, core/full subset и live-like 800/2400 карту):

- **Итог:** **196/196 PASS**, `raw/combined_probe.json` (`base_commit=65b86d78f…`, `product_version=2.58.374`), unique loopback port.
- **R04-05 preload-fix статика:** HTML 200 `no-cache, no-store, must-revalidate`, без `__APP_VERSION__`; preload offset 1104 до `/web/app.js` (1691740); URL `/static/vendor/vis-network/vis-network.min.js?v=2.58.374&h=f53f833ddb9b` (hash = SHA-256[:12] файла 688 911 Б); exact asset 200 `public, max-age=31536000, immutable`; plain/wrong-`h` 200 `no-cache, no-store, must-revalidate`; `web/app.js?v=2.58.374&h=97fedda9272d` immutable.
- **Холодный Status при full `/api/status`, задержанном на 20 с, и vis delay 15 с после старта status:** map core ready **0.68 с wall / 2.08 с performance.now** (≤8 с); preload/один `<script>` тот же versioned URL; ровно один vis-resource (start 48.9 мс, end 71.1 мс) до full status (start 859.2 мс, ещё pending); сервер `vis_log` — одна versioned-заявка `v=2.58.374&h=…`, `status_already_started=false`, `delay_ms=0`; core 24/25, один `detail=core`, маркер/«Показать больше», summary partial/без statusError/toast/overflow; Show More — ровно один `detail=full` → 48/52, missing 0/0, +24/+27, маркер/кнопка исчезли, vis script/request всё ещё 1, mapCalls 2; 0 ошибок страницы.
- **Сбой vis (HTTP 500):** `renderer_failed`, 0 canvas, `cognitionMapVisMissing=true`, видимое «визуализация недоступна — данные и счётчики сохранены», данные 24/25 сохранены, один `detail=core`, без toast/overflow.
- **Сохранённые проверки:** ширины 320/360/390/412/640/768/1024/1366/1432/1440/1600 + transition pairs 599/600/639/640/641/1023/1024/1025/1431/1432/1433; Scroll/Heartbeat/Select/Map/Random; R04-04 summary-fix (deferred/full API/UI, blocked shared DB 5/5 reloads 1.19–2.12 с и 6/6 scope switches 0.93–1.86 с, immediate LfDR); R04-05 live-like 420/900→800/2400 (0 missing, +380/+1500, totals 128323/111565); 20 lifecycle циклов (после: live canvases 3, ctx 3, listeners 50, rAF 4, таймеры 2/1, mapCalls 2 из-за 30 с TTL, roots/toasts 0) и 20 scope циклов.
- **Скриншоты:** `shots/combined_r0405_preload_cold_{core,full}_1440.jpg`, `combined_r0405_vis_failure_1440.jpg` + существующие `combined_*`; исторические shots/frames сохранены.

## Индексы доказательств

- **R04-05 preload-fix:** `plans/features/r04-05/evidence/` (README, `live373_fix/` before/after, `production_like_after/`, `POSTDEPLOY-R04-06.md`, scripts); независимо: `/workspace/adminbot/evidence/review-source-inputs-admin-ui-r2-corrective-04/r04-05-preloadfix/validation.md` — **PASS** (preload/version/hash/immutable, cold map 2.43 с при delayed full status 20 с + vis delay 15 с, core 420/900 ⊂ full 800/2400, vis failure honest, JS 13, vis test 2, group 130, graph 19/1 и widget 34/7 base-known; production live pending 2.58.374).
- **Live 2.58.373 FAIL/context:** `/workspace/adminbot/evidence/review-source-inputs-admin-ui-r2-corrective-04/live-373/validation.md` (R04-01..04/06 PASS, real LfDR pools invariant, map data/subset/load-more PASS; R04-05 cold core 14.2–20.1 с FAIL). Root evidence не изменялся.
- **R04-04:** `plans/features/r04-04/evidence/` и независимый `.../r04-04-summaryfix/validation.md` PASS (2.58.373 live подтвердил cold Random/scope и LfDR).
- **R04-06:** этот каталог (`scripts/`, `raw/`, `shots/`, `frames/`, `provenance/`) + `evidence/release-2.58.374-admin-ui-r2-corrective-04/README.md`; предыдущие релизы 2.58.371–2.58.373 сохранены.

## Тесты и статика (финальный кандидат `65b86d78f`)

- **JS:** **28/28 PASS** (`raw/js_tests.txt`), включая новые preload/preload-href-reuse проверки cogmap, R04-01..05, R03, QRNG и dup-keys guard.
- **R04-05:** `tests/test_r04_05_vis_preload_live.py` **2 passed** (`raw/python_vis_preload.txt`); группа 9 файлов (cognitive_map + vis_preload + admin_ui_r2_corrective 04/03 + f5 + graph/search) **130 passed** (`raw/python_r0405_group130.txt`); extras **53 passed / 8 failed** (`raw/python_r0405_extra.txt`: graph scoring 19/1 base-known, widget 34/7 base-known).
- **R04-04 + combined Python:** R04-04 targeted **25 passed** (`raw/python_r0404_targeted.txt`); expanded 21-file **459 passed, 5 failed** (`raw/python_r0404_expanded21.txt`; +1 новый preload test в `test_admin_ui_r2_corrective.py`, те же 5 base-known); combined targeted **204 passed, 3 failed** (`raw/python_targeted.txt`; только base-known asap_ui02_delta z-index + 2 evol_w7_nav; включает Shop scroll 3, R04-01 scroll 2, vis preload 2, heartbeat, map, F8).
- **Static:** `raw/syntax_checks.txt` — node `--check` 13/13, compileall, git diff --check, `VERSION_CONTRACT_OK 2.58.374`, param registry `--check`, оба routes contract OK, `PRELOAD_URL_OK True /static/vendor/vis-network/vis-network.min.js?v=2.58.374&h=f53f833ddb9b`.
- **Provenance:** `raw/provenance.json`, `raw/provenance_verify.txt`, `provenance/SHA256SUMS.txt` — `PROVENANCE_R0406_OK` **37/37**; runtime `web/services` matches product integration; metadata commit/tree/version/meta HEAD (`2bea4f905`) и version-pin дельта; vendor rebuilds byte-identical; vis template preload before app.js и sha12 `f53f833ddb9b` verified. Ключевые хэши: `web/app.js 97fedda9272d…`, `web/index.html 017983c5504f…`, `vis-network.min.js f53f833ddb9b…`, `web/static/app.css 4a5a76bd…`, `services/status_service.py 18007fc6…`, `services/mca_random_source.py e88f17ee…`, `config/settings.py ff3ff536…`.

## Честные ограничения

- Локальные пробы/тесты — headless Chromium/SwiftShader и синтетические фикстуры; fixture `vis_delay_after_status_ms`/`status_delay_ms` моделирует production-подобную задержку, реальный HTML/JS/CSS/vis ассет и cache pipeline проверяются локально; production live 2.58.374, официальный Telegram Web K/Mini App, native Android/Desktop/WebView, hardware GPU/touch остаются `NOT_VERIFIED` до авторизованного деплоя и postdeploy-проверок.
- Полная latency `/api/status` (20–60 с) — отдельный предмет R05-PERF, этим релизом не исправляется; preload убирает зависимость холодной карты от поздней загрузки vis.
- R04-04: production IBM `permission_denied`/осознанно пустой резерв сохранены; реальная выдача через потребителя/движение запаса и postdeploy profile остаются за Orchestrator/Reviewer/DevOps.
- R04-05 production filter UI отсутствует в payload и остаётся `NOT_VERIFIED`; vis preload скачивает 688 911 Б при каждом HTML boot (обычный preload tradeoff, регрессии boot не измерено).
- Pre-existing base failures сохранены честно (combined 3, expanded21 5, extras 8); full repository pytest не запускался. Деплой не выполнялся; workflow не завершался.
