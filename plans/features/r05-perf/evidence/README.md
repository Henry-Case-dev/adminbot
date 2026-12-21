# R05 · PERF · Вход и обновление статуса — доказательства

**Задача:** `R05-PERF` из `plans/ADMINBOT-R05-FACTCHECK-ROUTING-UI-SPEC.md` (§0, P-01/P-02, §6).
**База:** `090e3257dab72a0fbc6dc79f376340762538ed69` (`release/2.58.373-r04`, версия `2.58.373`; в UI ранее наблюдалась `2.58.372`).
**Ветка:** `feature/r05-perf-entry`.
**Product commits:**
- `de0f2ac590cd12e8a7d288a293aa82e597d3d883` — исходная реализация R05-PERF (первый раунд).
- `2acc2ba1a781bf150047445589af70d42e65e8cc` — исправление блокеров независимой проверки раунда 1 (B1 утечка очереди Status, B2 скачок бокса мозга) и non-blocking замечаний.
- `d741b4152b106f43a3032f04d6bae541bb1f3172` — исправление блокера F1 раунда 2 (ручной refresh во время отложенной secondary-очереди терял view-initialization task) и дублей hidden→visible restore.
**Evidence commit / HEAD:** коммит поверх `d741b4152` с этим каталогом (SHA — в ответе Builder / `git rev-parse HEAD`).
**Независимые проверки до исправлений:**
- `/workspace/adminbot/evidence/review-source-inputs-adminbot-r05/perf-verify/validation.md` — FAIL по B1/B2; исправлено в `2acc2ba1a`.
- `/workspace/adminbot/evidence/review-source-inputs-adminbot-r05/perf-round2/validation.md` — B1/B2 подтверждены исправленными, FAIL по F1; исправлено в `d741b4152`. Независимые каталоги `perf-verify/` и `perf-round2/` не изменялись.
**Версия/деплой:** bump версии не выполнялся; production-деплой не выполнялся; root `evidence/`, gateway, profile и чужие данные не изменялись.

## Условия сравнения (одинаковые до/после)

- **Клиент:** emulated headless Chromium (`/usr/bin/chromium`, Playwright 1.66.0, SwiftShader/WebGL2), Linux container; **не** нативный Telegram Android/Desktop/WebView.
- **Viewport/DPR:** mobile `390×844 @ DPR 2` (`is_mobile/touch`), desktop `1440×900 @ DPR 1`.
- **Сеть:** CDP `Network.emulateNetworkConditions`: RTT `100 ms`, `10 Mbps` down / `5 Mbps` up, CPU throttling ×1.
- **Качество эффектов:** автоматический максимальный режим (`NeuralScene` `effective=full`), пользовательского селектора качества нет; системный reduced-motion не менялся.
- **Данные:** один и тот же синтетический production-shaped loopback fixture (`scripts/fixture_server.py`), одинаковые ответы API/размеры/задержки; production-БД и пользовательские данные не использовались и не публиковались. Fixture отдаёт `gzip`, content-hash `?v=&h=` и `Cache-Control`, как `web/app.py` (HTML/приватные API — `no-cache, no-store, must-revalidate`, точный `h` для JS/CSS — `immutable`).
- **Серия:** по 10 холодных (новый контекст, HTTP-кэш выключен) и 10 тёплых запусков на каждом viewport до (архив базы) и после (рабочий worktree). Тёплый метод: один контекст прогревается один раз, warmup-страница закрывается до измерений, каждая измеряемая страница закрывается после прогона, init-скрипт добавляется один раз. В `raw/perf_before.json`/`raw/perf_after.json` записаны `warm_methodology`, `root` и `web_hashes`.
- **Хост:** общий контейнер; `host_start/host_end` в raw: before `23.01/23.32` (loadavg, 24 CPU), after `16.34/12.76`. В независимом раунде 2 при loadavg≈19–40 desktop cold p90 доходил до `2043.7–2142.9` мс; это хост-зависимый порог, не код-регрессия (см. validation.md).
- **Слабые места стенда:** headless/SwiftShader, HTTP/1.1 loopback-fixture, CPU-нагрузка общего контейнера; реальный мобильный WebView/Telegram launch, hardware GPU/touch, 20-минутный цикл — вне этого стенда.

## Подтверждённые причины (до изменений)

1. **Стартовая поверхность и блокирующий вход.** В `<head>` синхронно грузился `telegram-web-app.js`, три render-blocking CSS (≈175 КБ gzip), а `app.js` (≈853 КБ gzip / 3.4 МБ raw) загружался и исполнялся поздно; заставка была однотонной (#08090b), Telegram chrome — старым fallback (#090D17). В baseline first paint/ghost p90 ≈536/527 мс (mobile), nav ready ≈2438/2430 мс, summary usable ≈2778/2776 мс.
2. **Тяжёлая работа до/во время первой сводки.** `/api/me`, `/api/access/*`, `/api/status/summary` стартовали только после компиляции огромного in-DOM шаблона Vue; `NeuralScene`/WebGL/шейдеры и атлас мозга 2.8 МБ конкурировали со сводкой; на первом экране до сводки выполнялось ~50 API-запросов, включая скрытые разделы и дубли; `status-grid` создавал ~682 из ~843 DOM-узлов.
3. **Состояние статуса смешивало сводку, полный ответ и гонки.** Дубли предупреждений/подвала, скрытие сетки при ошибке обновления, блокировка refresh медленным full, отмена preflight без прерывания fetch, отсутствие раздельных attempt/result/timestamp.
4. **B1 (раунд 1, исправлено в `2acc2ba1a`):** очередь secondary-загрузчиков Status не очищалась при уходе; flush выполнялся без проверки активной вкладки/маршрута/области/поколения; уход на «Модули» до сводки запускал ~26 API и эффекты/поллинг. Начатая цепочка `loadCognition` также продолжала дочерние запросы после ухода.
5. **B2 (раунд 1, исправлено в `2acc2ba1a`):** `<canvas data-neural-brain>` без intrinsic `width/height` (300×150) менял CSS-высоту при `_initBrain` (320×280) уже после сводки: на 390 px host `210→276`, poster `202→268`, canvas `153→268`.
6. **F1 (раунд 2, исправлено в `d741b4152`):** `_flushStatusSecondary` захватывал `_statusToken` в `flushToken` и при ручном refresh во время ожидания idle-callback очищал очередь/`_clearStatusSecondary('flush-invalid')`; view-initialization task (`_statusSecondaryViewTask`), уже извлечённый из очереди, терялся навсегда. После этого NeuralScene/эффекты, cognition polling, graph, lessons/cognition не запускались до повторного входа в Status (детерминированно при задержанном idle и естественно в 2/5 попыток ~100 мс у независимого проверяющего). Причина — смешение data-fetch поколения и жизненного цикла view-задачи.
7. **Non-blocking (раунд 2):** hidden→visible restore до сводки напрямую запускал `loadCognition`/graph/polling и одновременно перезапускал suspended `statusSecondary`, давая дубли (cognition/status 2, stats 2, timeline 2, beliefs 4, deep-sleep 2, persona 2, logs 2, funnel 5).

## Что изменено

### P-01 · ранний shell, декомпозиция загрузки
- `web/index.html`: критический splash/ghost inline, цвет `#08090b` согласован с Neural Mini App; `telegram-web-app.js` — `defer` + версия; полный CSS (`tailwind/app/neural`) начинается `disabled media="print"` и не скачивается до исполнения `app.js`; `app.js`/Vue/helper-скрипты — `defer`; опциональные/тяжёлые модули (`dompurify`, `execution_graph`, `cognitive-map`, `cog-visual`, `neural-scene`) вынесены в fingerprinted `meta` и грузятся асинхронно после shell; `boot-ghost.js` — `async`.
- `web/static/boot-ghost.js`: активация CSS по требованию (`__adminbotActivateStyles`, fallback 4 с), ранняя анимация ghost без deferred-бандлов, `performance.mark('adminbot:ghost-first-frame')`.
- `web/static/telegram-init.js`: Telegram chrome и фон приведены к фактической тёмной теме (`#08090b`/`#121417`).
- `web/app.js`: preflight `/api/me`, `/api/access/me`, `/api/access/chats`, `/api/status/summary` до компиляции Vue; `/api/access/me`+`chats` параллельны; `app-ready` после проверки прав; скрытые вкладки не грузятся на «Статусе»; вторичные загрузчики статуса идут одной очередью после первой сводки; эффекты/сцена после сводки, poster остаётся ранним; `status-grid` после первого кадра; комментарии удаляются из live-DOM перед компиляцией; `loadExperiencePipeline` в secondary-очереди Status с single-flight/scope guard.
- `web/static/neural/neural-scene.js`: атлас мозга стартует после готовности сводки/видимости, poster рисуется сразу; подписка снимается в `dispose()`.
- **B2 fix (`2acc2ba1a`):** `<canvas data-neural-brain width="320" height="280">`; общий `aspect-ratio: 320 / 280`, poster шириной `min(calc(100% - 8px), 430px)` (и `340px` в `@media (max-width:900px)`) внутри `padding:4px`, `max-height:none`. Poster и canvas с первого кадра занимают одинаковый бокс; soft-edge/noise/poster handoff и анимация сохранены.

### P-02 · состояние данных, повторы, отмена
- `web/app.js`: раздельные `statusSummaryAttemptAt/Result/At`, `statusDetailAttemptAt/Result/At`; медленный full не блокирует новую сводку/опрос (старый full отменяется с причиной `refresh`, отмена не становится таймаутом/ошибкой; проверяются `scopeEpoch` и `_statusToken` только для ответов fetch); сводка показывается сразу; локальная ошибка деталей; fallback без `/status/summary` (404/405/501); preflight сводки прерывается при смене области/уходе.
- **B1 fix (`2acc2ba1a`):** контекст secondary-очереди `{tab, route, scopeEpoch, chatId, gen, viewToken}` и проверка активной вкладки/auth/route/scope/chat/generation/viewToken перед flush и каждой задачей. `_abortStatusRequests` очищает очередь/таймер/flushing для `leave/scope/auth/unmount`, для `hidden` сохраняет ожидающие задачи в `_statusSecondarySuspended`, для `refresh/mode` очередь видимого Status сохраняется. `statusSecondary` запоминается как `_statusSecondaryViewTask`, перезапускается при повторном входе/возврате/смене области. В `loadCognition` добавлен guard `alive()` (scope/route/activeTab/viewToken) между await и перед дочерними загрузчиками.
- **F1 fix (`d741b4152`):** `_statusToken` теперь явно только поколение data-fetch ответов (используется в `loadStatus`); deferred view-работа управляется только view-контекстом (`_statusSecondaryGen`/`_statusViewToken`/tab/route/scope/chat/auth). Проверка `flushToken` удалена: refresh во время ожидания idle-callback сохраняет `valid`/view-task, выполняет его один раз и не теряет эффекты/cognition/graph; повторный refresh после выполнения view-task не запускает его заново. При hidden→visible restore, если view-task ещё не выполнялся, он перезапускается один раз и сам запускает cognition/graph/polling после сводки; прямые параллельные вызовы `loadCognition`/`loadCognitionGraph`/`startCognitionPolling` в этом случае не выполняются (после уже выполненного view-task restore по-прежнему напрямую освежает данные).
- **Non-blocking (`2acc2ba1a` + `d741b4152`):** preflight-сводка сохраняет `startedAt`/`receivedAt` и использует их для `statusSummaryAttemptAt`/`statusSummaryAt`/`statusLastOkAt` при отложенном consume; ожидание CSS в `_markAppReady` имеет bounded fallback 4000 мс (вместо 12 с watchdog) и помечает `__adminbotBootStylesSettled`.
- `web/index.html`/`web/static/neural/*`: CSP (`script-src 'self'`), версионирование `?v=&h=`, `no-store` HTML/приватных данных и существующие эффекты сохранены.

## Тайминги до/после (p50/p90/worst, мс)

Финальный повторный прогон `raw/perf_before.json` (архив базы `090e3257`) и `raw/perf_after.json` (worktree после `d741b4152`) на одном fixture; `web_hashes` в raw: before `web/app.js` `bf6c3e05c5d1…` / index `905aa9ab947a…` / neural.css `4b218d49d1a8…`; after `web/app.js` `aa22e51d11b7…` / index `2cfec4fdaaf7…` / neural.css `c0539d76054b…`.

### Mobile 390×844 DPR2 — холодный старт (10 запусков)
| Метка | До (p50/p90/worst) | После (p50/p90/worst) |
|---|---|---|
| HTML first byte | 70.9 / 81.2 / 82.5 | 59 / 61.4 / 62.1 |
| First paint | 528 / 536 / 548 | **140 / 148 / 248** |
| Ghost first frame | 511.7 / 526.8 / 531.2 | **220.7 / 222.4 / 224.1** |
| App/nav ready | 2303.7 / 2438.1 / 2474.8 | **1640.9 / 1653.3 / 1674.4** |
| Auth `/api/me` response | 2220.9 / 2349.1 / 2372.9 | 1587.3 / 1607.4 / 1609.6 |
| Summary response | 2451.4 / 2634.4 / 2762.6 | 1588 / 1607.9 / 1610.4 |
| **Summary usable data** | 2519.3 / 2778 / 2927.7 | **1640.9 / 1653.3 / 1674.4** |
| Full `/api/status` response | 2861.1 / 3019.9 / 3966.5 | 1734.1 / 1750.1 / 1763.7 |
| Effects init / first frame | 2414.8 / 2606.9 / 2724.7 | 1919.8 / 1952.7 / 1969.7 |
| Brain poster | 2414.8 / 2606.9 / 2724.7 | 1919.8 / 1952.7 / 1969.7 |
| Summary→full delta | 346.5 / 363.5 / 1038.8 | **92.3 / 107.4 / 108.7** |

### Mobile — тёплый старт (10 запусков)
| Метка | До | После |
|---|---|---|
| First paint | 300 / 328 / 332 | 144 / 152 / 156 |
| Ghost first frame | 345 / 370.6 / 381.6 | 185 / 208.3 / 214.4 |
| App/nav ready | 1272.4 / 1403 / 1448.4 | **869.3 / 914.2 / 920.1** |
| Summary usable | 1426.9 / 1669.8 / 1720.9 | **869.3 / 914.2 / 920.2** |
| Full response | 1740.8 / 1859.5 / 1938.4 | 952.6 / 990.1 / 1010.2 |
| Effects init / first frame | 1357.1 / 1546.3 / 1578.6 | 1150 / 1185.4 / 1201.4 |
| Summary→full delta | 264.6 / 329.7 / 330.6 | 83.3 / 85.8 / 90.0 |

### Desktop 1440×900 DPR1 — холодный старт (10 запусков)
| Метка | До | После |
|---|---|---|
| HTML first byte | 71.7 / 88.4 / 88.5 | 62.6 / 70 / 77.9 |
| First paint | 516 / 536 / 540 | **144 / 148 / 152** |
| Ghost first frame | 503.9 / 519.1 / 519.8 | **219.4 / 221.3 / 227.1** |
| App/nav ready | 2314.2 / 2430.1 / 2495.6 | **1651.1 / 1749.7 / 1761.8** |
| Auth `/api/me` response | 2230 / 2310.3 / 2382.3 | 1597 / 1682.3 / 1692.2 |
| Summary response | 2542.4 / 2602.7 / 2706.7 | 1597.4 / 1683.1 / 1693.4 |
| **Summary usable data** | 2685.3 / 2775.5 / 2878.9 | **1651.1 / 1749.7 / 1761.9** |
| Full `/api/status` response | 2885.2 / 3047.4 / 3627.3 | 1738.6 / 1838.6 / 1847.9 |
| Effects init / first frame | 2516.1 / 2568.4 / 2672.2 | 1929.7 / 2068.9 / 2101.4 |
| Brain poster | 2516.1 / 2568.4 / 2672.2 | 1929.7 / 2068.9 / 2101.4 |
| Summary→full delta | 243.3 / 326.2 / 852.7 | **92.0 / 95.6 / 101.2** |

### Desktop — тёплый старт (10 запусков)
| Метка | До | После |
|---|---|---|
| First paint | 284 / 292 / 292 | 136 / 140 / 152 |
| Ghost first frame | 327.2 / 333.8 / 337.3 | 129.6 / 191.8 / 200.2 |
| App/nav ready | 1141.4 / 1225.3 / 1244.1 | **862.7 / 912.6 / 970.4** |
| Summary usable | 1347.5 / 1481.7 / 1483.6 | **862.7 / 912.7 / 970.5** |
| Full response | 1611.9 / 1704.4 / 1711 | 932.6 / 978.3 / 1052.9 |
| Effects init / first frame | 1250.5 / 1338.6 / 1343.7 | 1126.3 / 1177.3 / 1254.2 |
| Summary→full delta | 253.5 / 300.6 / 315.2 | 82.4 / 90.0 / 92.8 |

**Сверка с целями (p90):** shell ≤1 с — `148`/`148` мс cold и `152`/`140` мс warm; доступная навигация ≤2 с — `1653.3`/`1749.7` мс cold и `914.2`/`912.6` мс warm; данные сводки ≤3 с cold / ≤1.5 с warm — `1653.3`/`1749.7` мс и `914.2`/`912.7` мс. В этом прогоне все цели выполнены; при нагрузке общего хоста независимый раунд 2 получал desktop cold p90 `2043.7` мс (и `2142.9` при loadavg≈40) — хост-зависимый риск, не код-регрессия (validation.md). Остаточная стоимость cold — загрузка `app.js` (854 438 Б transfer / 3 453 330 Б decoded) и in-DOM компиляция Vue (~0.36–0.44 с long task median).

### Waterfall, сжатие, кэш, декод, API
Полные ресурсы/API/долгие задачи — в `raw/perf_before.json`, `raw/perf_after.json`, `raw/waterfall_summary.json` (медианы 10 прогонов и representative run 0).
- **Холодный mobile (representative run 0):** `app.js` 854 438 Б transfer / 3 453 330 Б decoded, `app.css` 146 892 / 598 630, `neural.css` 28 780 / 149 308, `vue` 61 415 / 167 536, `telegram-web-app` 18 738 / 116 510, `prisma-static.png` 49 215; CSS-запросы стартуют с 1261.5–1261.9 мс (после исполнения `app.js`, старт 114.6 мс), опциональные модули — после shell (~1265 мс). `raw/effects_after.json` (отдельный локальный прогон): `posterRequestedAt=1008.7`, `atlasRequestedAt=1071.7`, `atlasLoadedAt=1447.2`, `firstAtlasFrameAt=1447.3`; ресурсы — `prisma-static.png` 49 215 Б, `prisma-atlas.png` 2 915 477 Б; `brainHostRect`/`posterRect`/`canvasRect` 314×276 / 306×268 / 306×268.
- **Тёплый mobile:** статика отдаётся из cache (`transferSize=0`); `summary usable` p50/p90 `869/914` мс.
- **Главный поток:** максимальная долгая задача (медиана) cold mobile `362` мс (before `479`), cold desktop `436.5` мс (before `561`); total long-task median cold mobile `850.5` мс (before `2216`), desktop `979` мс (before `2425`). `NeuralScene`/WebGL/атлас не входят в путь сводки.
- **API до сводки:** 7 запросов (`me`, `access/me`, `access/chats`, `status/summary`, `config`, `status/logs?limit=1`, `status`) вместо ~50; скрытые вкладки (`admins`, `roles`, `chat_lore/chats`, `oversight/summary`, `analytics/context-budgets`) до/после сводки не запрашиваются (`hidden_work`: early 7, all 38 — только видимые блоки «Статуса»; hidden endpoints `[]`).
- **Сервер/БД:** `services/status_service.py` не менялся; сохранена изоляция R04-04 (`idx_mca_events_chat_component`, read-only WAL summary, отложенные `field`/`uses`); `db_busy` fixture даёт summary usable `751.7` мс, `statusError=null`.

## B1/B2 — исправление блокеров раунда 1 (raw/fix_before.json vs raw/fix_after.json)

Метод: `scripts/probe_fixes.py`, Playwright, loopback fixture, mobile 390×844 DPR2; before — архив `0f2d233f8` (product `de0f2ac59`; `web/app.js` `a8c97d18e0f6…`), after — worktree `d741b4152` (`web/app.js` `aa22e51d11b7…`). Для B2 summary задержан на 1800 мс (loading → summary → scene → animation) на ширинах 320/390/768/1280/1440; для B1 — `summary_delay_ms=6000`, уход на «Модули» через 1 с/2 с после app-ready, затем возврат; 20 циклов Status↔Modules.

### B1 — очередь/таймеры/поздние загрузчики после ухода
| Проверка | Before (`0f2d233f8`) | After (`d741b4152`) |
|---|---|---|
| leave 1 с: queue/timer в момент ухода | 4 / timer=true | 4 / timer=true |
| leave 1 с: queue/timer сразу после ухода | 4 / timer=true | **0 / false** |
| leave 1 с: API-запросов после ухода | **26** | **0** |
| leave 1 с: на «Модулях» через 9.5 с | `cognitionTimer=true`, `neuralStarted=true`, frames=10, canvases=3, intervals `{15000,45000,12000,900}` | `cognitionTimer=false`, `statusTimer=false`, `neuralStarted=false`, frames=0, canvases=1, intervals `{}` |
| leave 2 с | 26 API, `cognitionTimer=true`, `neuralStarted=true`, frames=9 | **0 API**, `cognitionTimer=false`, `statusTimer=false`, `neuralStarted=false`, frames=0, intervals `{}` |
| повторный вход в Status | success/grid/cognition+neural запрошены | **success/grid=true**, cognitionTimer=true, neuralStarted=true, frames=16/16, graph/logs/experience requested, errors=[] |
| 20 циклов | — | initial: canvases 10, intervals 5, DOM 1032; status final: canvases 8, intervals 5, DOM 1031, queue=0/timer=false/flushing=false/statusPromise=false, neuralFrames=509, errors=[]; после ухода на Modules: queue=0/timer=false/cognitionTimer=false/statusTimer=false, intervals only heartbeat 900, **lateApi=[]** |

Детерминированные JS-тесты проверяют отмену очереди/таймера на leave, отсутствие запуска на не-status вкладке, route/scope/chat/generation guards, остановку уже начатой цепочки `loadCognition`, повторный вход, а также refresh во время/после отложенного flush.

### B2 — стабильный бокс мозга poster → animation
Бокс в формате `host; poster; canvas` (ширина×высота, px). Before — loading/summary и scene/animation; after — одинаково на всех фазах.

| Width | Before loading/summary | Before scene/animation | After loading/summary/scene/animation |
|---|---|---|---|
| 320 | 244×210; 244×202; 236×118 | 244×215; 244×207; 236×207 | **244×215; 236×207; 236×207** |
| 390 | 314×210; 314×202; 306×153 | 314×276; 314×268; 306×268 | **314×276; 306×268; 306×268** |
| 768 | 672×210; 340×202; 340×170 | 672×306; 340×298; 340×298 | **672×306; 340×298; 340×298** |
| 1280 | 293×250; 293×242; 285×143 | 293×258; 293×250; 285×250 | **293×258; 285×250; 285×250** |
| 1440 | 348×250; 348×242; 340×170 | 348×305; 348×297; 340×297 | **348×305; 340×297; 340×297** |

- `box_size_stable=true` и `poster_canvas_match=true` на всех фазах/ширинах; дельты ширины/высоты host/poster/canvas между loading → summary → scene → animation равны **0**; на 390 px устранён скачок host 210→276 / poster 202→268 / canvas 153→268.
- Содержимое сводки над мозгом (данные статуса/график) может менять высоту summary и сдвигать мозг по вертикали на mobile/tablet — это page-level reflow контента (отмечено независимой проверкой отдельно), а не изменение размеров бокса мозга; `fix_after.json` сохраняет layout-shift записи (`brain_layout_shift_sources` 1 на 390/768 — движение poster при загрузке контента выше; 0 на 320/1280/1440). Размерный скачок мозга при старте сцены отсутствует.
- Кадры: `shots/fix_{before,after}_brain_{320,390,768,1280,1440}_{summary,animation}.jpg`; `scripts/probe_fixes.py`; JS/Python контракты на intrinsic `320×280`, `aspect-ratio`, ширину poster/canvas и `padding:4px`.

## F1 — refresh во время deferred secondary и hidden restore (raw/f1_before.json vs raw/f1_after.json)

Метод: `scripts/probe_f1.py`, Playwright, loopback fixture, mobile 390×844 DPR2; before — архив `3c1b1d58c` (product `2acc2ba1a`; `web/app.js` `6060f2510eb6…`), after — worktree `d741b4152` (`web/app.js` `aa22e51d11b7…`).

| Сценарий | Before (`3c1b1d58c`) | After (`d741b4152`) |
|---|---|---|
| `refresh_during_idle` (rIC задержан на 1200 мс; реальный клик `[data-status-refresh]` в окне pending idle) | **FAIL**: `neuralStarted=false`, frames=0, `cognitionTimer=false`, graph/lessons/cognition не запрошены, `viewTask=true`, `viewRan=false`, `clearReason=flush-invalid`; очередь/`secGen=1`/`viewToken=1` | **PASS**: `summaryState=success`, grid=true, `neuralStarted=true`, frames=24, `cognitionTimer=true`, `statusTimer=true`, graph/logs/lessons/cognition requested, `viewTask=true`, `viewRan=true`, errors=[] |
| `refresh_during_summary` (refresh во время загрузки сводки, `summary_delay_ms=1800`) | PASS: один запрос summary, frames=23, effect/cognition/graph запущены | **PASS**: один запрос summary, frames=38, effect/cognition/graph запущены, `viewRan=true` |
| `refresh_during_detail` (реальный клик при медленном `/api/status`, `status_delay_ms=2500`) | PASS: старый full `aborted=true`, новый summary 200, effects/cognition работают | **PASS**: старый full `aborted=true`, новый summary 200, `summaryState=success`, frames=64, graph/cognition есть, errors=[] |
| `refresh_after_effects` (клик после запуска NeuralScene/cognition) | PASS: frames 3→48, viewRan=true, core intervals `[900,12000,15000,30000,45000]` без дублей | **PASS**: frames 3→44, viewRan=true, те же core intervals без дублей, errors=[] |
| `refresh_natural_trials` (реальные клики через 100/120/150 мс после summary, 8 попыток) | 8/8 PASS в этом прогоне (гонка timing-dependent; независимый раунд 2 воспроизвёл 2/5 при ~100 мс) | **8/8 PASS** (neuralStarted, frames>0, cognitionTimer, viewRan, errors=[]) |
| `hidden_before_summary` (hidden на 500 мс до сводки → restore) | **FAIL (дубли)**: hidden API=0, после restore `cognition/status=2`, stats=2, timeline=2, beliefs=4, deep-sleep=2, persona=2, logs=2, experience/funnel=5; summary success, grid/neural/polling работают | **PASS**: hidden API=0, restore success/grid/neuralStarted frames=22/cognitionTimer/statusTimer, queue=0/timer=false/flushing=false, errors=[]; counts `cognition/status=1`, stats=1, timeline=1, beliefs=2, deep-sleep=1, persona=1, logs=2, funnel=3 (без дублей) |
| `hidden_after_summary` | PASS: hidden API=0, restore success, neural/polling работают | **PASS**: counts cognition/status=1, stats=1, timeline=1, beliefs=2, deep-sleep=1, persona=1, logs=0, funnel=2, errors=[] |

Детерминированный JS-тест `tests/js/r05_perf_entry_test.js` проверяет, что `_abortStatusRequests('refresh')` при ожидающем idle-callback и после выполнения view-task сохраняет `_statusSecondaryViewTask`, не сбрасывает `_statusSecondaryFlushing`, выполняет view-task ровно один раз и не перезапускает его после эффектов; отдельная проверка исходников подтверждает отсутствие `flushToken`-ошибки вторичной очереди.

## Воспроизведение сбоев и восстановление (raw/scenarios_after.json, raw/states_before.json, raw/states_after.json)

Fixture loopback, mobile 390×844 DPR2, локальная сеть; для before использован архив base `090e3257`.
- **Full >20 с:** summary видна (`partial`, ~783 мс локально), индикатор ожидания снят, локальная строка загрузки деталей; через ~20.9 с (`timeoutAtMs=20926.3`) — `Не удалось обновить модели · Повторить`; сетка/сводка остаются, `statusError=null`; retry → `success`. Меню/навигация открываются (`nav_ok=true`). «Обновить» во время медленного full не disabled; `slow_full_refresh` показывает отмену старого `/api/status` (`AbortError`, `aborted=true`) и новый `/api/status/summary` 200.
- **Сбой summary (503, данных нет):** одна видимая ошибка `data-status-error` + «Повторить», stale/строка статуса/подвал не дублируют; retry → `success`.
- **Старая сводка при сбое summary:** ровно одна строка `Данные на HH:MM · Обновить`, `.status-grid` остаётся видимой; retry → `success`.
- **Сбой деталей при успешной сводке (503):** локально `Не удалось обновить модели · Повторить`, сетка/сводка/модели видны, `statusError=null`, `statusSummaryState=partial`; retry → `success`.
- **Сервер без summary (404):** fallback на полный `/api/status`, `summaryState=success`.
- **Смена чата / уход / возврат:** при смене области старый preflight-summary `aborted=true/AbortError`, новый summary с новым X-Chat-Id 200; при уходе со «Статуса» отложенная сводка/очередь отменяются, ошибок нет; возврат даёт `success`.
- **CSS hang:** `raw/css_hang_after.json` — три CSS-запроса удерживаются незавершёнными; `app-ready` наступает через `appReadyMark=4717.1` мс (wall `4721.7` мс, fallback 4 с) вместо 12 с watchdog, `summaryState=success`, `stylesSettled=true`, стили включены; скриншот `shots/css_hang_after.jpg`. (Предыдущие 5101.6/5111.1 были устаревшими числами; исправлено по текущему raw.)
- **Эффекты:** `raw/effects_after.json` — ghost остановлен после `app-ready`, `brainReady=atlas`, poster/atlas загружены, `NeuralScene effective=full`, VHS/scroll/particle-select/heartbeat активны (decrypt-канвас материализуется по действию, как в base), `failed_requests=[]`, `page_errors=[]`; `admin_ui_r2_effect_fidelity_test.js`, `admin_ui_r2_live_fix_03_test.js`, `admin_ui_r2_round2_regressions_test.js` — OK.

## Тесты и проверки

- **Новая JS-регрессия:** `node tests/js/r05_perf_entry_test.js` → `R05-PERF-ENTRY-OK` (shell/CSP/theme/deferred modules, canvas 320×280/aspect/poster box, статус-состояния, slow-full, cancel != timeout, scope guard, очередь secondary, отмена на leave/route/scope, `loadCognition` guard, preflight timestamps, CSS fallback, refresh во время idle/после эффектов сохраняет view-task и не запускает его повторно).
- **Новый Python:** `tests/test_r05_perf_entry.py` — 2 passed (fingerprinted deferred meta/CSS, early shell, disabled CSS, status markup + canvas intrinsic box, CSP/no-store).
- **Целевые backend:** `tests/test_r04_04_qrng_api.py`, `tests/test_r04_04_qrng_matrix.py`, `tests/test_admin_ui_r2_corrective.py`, `tests/test_admin_ui_r2_corrective_02.py` вместе с новыми — **29 passed** (`raw/python_targeted.txt`).
- **Обновлённые контракты:** `tests/test_webapp_api.py`, `tests/test_webapp_design_tokens_round1025.py`, `tests/test_menu.py` — **230 passed, 1 failed** (`test_menu.py::TestMenuCommand::test_command_filter_matches_mention` — известная среда aiogram MagicMock, идентично base; `raw/python_updated_contracts.txt`).
- **JS-набор:** после — **171 total, 147 OK, 24 FAIL**; база `090e3257` с git-метаданными — **170 total, 146 OK, 24 FAIL**; множества 24 падений идентичны (`raw/js_suite_after.json`, `raw/js_suite_before.json`, `raw/js_tests.txt`). Новый R05-тест входит в OK. Примечание: независимый прогон получил 145/26 на копиях архивов без `.git`; два дополнительных падения (`evol032_health_glass_test.js`, `evol_glass_seam_test.js`) вызывают `git show HEAD:web/static/glass.js` и падают одинаково вне git-репозитория; в рабочем worktree они проходят, регрессий нет.
- **Статика:** `raw/syntax_checks.txt` — `node --check` 5/5, `py_compile` scripts, `git diff --check` и `git diff --check 090e3257..HEAD -- web tests` — OK; trailing whitespace в evidence подчищен.
- **Rendered proof:** `raw/f1_before.json`, `raw/f1_after.json`, `raw/fix_before.json`, `raw/fix_after.json`, `raw/scenarios_after.json`, `raw/effects_after.json`, `raw/css_hang_after.json`, `raw/states_after.json`, `shots/`.

## Ограничения и остаточное

- **Нативный Telegram Android/Desktop/WebView, hardware GPU/touch и реальный 20-минутный цикл не проверялись** (в контейнере доступен только headless Chromium/SwiftShader); это должна закрыть live-приёмка R05-RELEASE или зафиксировать предметным блокером. Production не деплоился и не опрашивался; реальные production-данные/14.5 ГБ БД не использовались — сравнение выполнено на одинаковом синтетическом fixture; серверная изоляция summary подтверждается существующими R04-04 тестами и fixture `db_busy`.
- **Хост-зависимость cold p90:** при нагрузке общего контейнера независимые прогоны получали desktop cold p90 `2043.7`/`2142.9` мс (чуть выше цели 2000 мс), тогда как финальный Builder-прогон при loadavg≈16→13 — `1749.7` мс (mobile `1653.3`), warm — `912.6`/`914.2` мс. Это не код-регрессия; порог cold p90 требует подтверждения на целевом live-стенде R05-RELEASE.
- **Остаточная стоимость:** cold p90 упирается в загрузку/парсинг `app.js` (~854 КБ gzip / 3.45 МБ decoded) и in-DOM компиляцию очень большого Vue-шаблона (~0.36–0.44 с main-thread long task); для дальнейшего снижения потребуется вынос/предкомпиляция шаблона или разбиение `app.js`, что выходит за рамки локального PERF-изменения и сопряжено с большим риском для существующих контрактов/разметки.
- **Page-level reflow:** содержимое сводки (данные статуса/график доступности) при загрузке меняет высоту summary и может сдвигать мозг по вертикали на mobile; бокс мозга при этом стабилен (0 px изменения размеров на всех фазах), но глобальный CLS не равен нулю — как и в base/независимом отчёте (hero content reflow отмечен отдельно).
- **Timing-зависимость refresh:** детерминированная задержка `requestIdleCallback` воспроизводила F1 до исправления и проходит после; естественные клики 100–150 мс после summary в данном окружении проходят 8/8 как до, так и после (у независимого проверяющего гонка до исправления воспроизводилась в 2/5 при ~100 мс); исправление устраняет саму причину независимо от тайминга.
- **Production-профиль summary/БД:** код `services/status_service.py` не менялся; использованы существующие R04-04 исправления и тесты; при реальном production-стенде возможны задержки вне контракта summary (общая очередь других сервисов), подлежащие live-проверке после деплоя.
- **Не запускались:** полный pytest-набор (запускались целевые/затронутые тесты), реальные Telegram Mini App, реальные звёздные платежи/провайдеры.
