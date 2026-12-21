# R05 · PERF · Вход и обновление статуса — доказательства

**Задача:** `R05-PERF` из `plans/ADMINBOT-R05-FACTCHECK-ROUTING-UI-SPEC.md` (§0, P-01/P-02, §6).
**База:** `090e3257dab72a0fbc6dc79f376340762538ed69` (`release/2.58.373-r04`, версия `2.58.373`; в UI ранее наблюдалась `2.58.372`).
**Ветка:** `feature/r05-perf-entry`.
**Product commits:**
- `de0f2ac590cd12e8a7d288a293aa82e597d3d883` — исходная реализация R05-PERF (первый раунд).
- `2acc2ba1a781bf150047445589af70d42e65e8cc` — исправление блокеров независимой проверки B1/B2 и non-blocking замечаний (этот раунд).
**Evidence commit / HEAD:** коммит поверх `2acc2ba1a` с этим каталогом (SHA — в ответе Builder / `git rev-parse HEAD`).
**Независимая проверка до исправлений:** `/workspace/adminbot/evidence/review-source-inputs-adminbot-r05/perf-verify/validation.md` — FAIL по B1 (утечка отложенной очереди Status после ухода на «Модули») и B2 (скачок бокса мозга 66 px). Оба блокера воспроизведены и исправлены в `2acc2ba1a`; независимый каталог `perf-verify/` не изменялся.
**Версия/деплой:** bump версии не выполнялся; production-деплой не выполнялся; root `evidence/`, gateway, profile и чужие данные не изменялись.

## Условия сравнения (одинаковые до/после)

- **Клиент:** emulated headless Chromium (`/usr/bin/chromium`, Playwright 1.66.0, SwiftShader/WebGL2), Linux container; **не** нативный Telegram Android/Desktop/WebView.
- **Viewport/DPR:** mobile `390×844 @ DPR 2` (`is_mobile/touch`), desktop `1440×900 @ DPR 1`.
- **Сеть:** CDP `Network.emulateNetworkConditions`: RTT `100 ms`, `10 Mbps` down / `5 Mbps` up, CPU throttling ×1.
- **Качество эффектов:** автоматический максимальный режим (`NeuralScene` `effective=full`), пользовательского селектора качества нет; системный reduced-motion не менялся.
- **Данные:** один и тот же синтетический production-shaped loopback fixture (`scripts/fixture_server.py`), одинаковые ответы API/размеры/задержки; production-БД и пользовательские данные не использовались и не публиковались. Fixture отдаёт `gzip`, content-hash `?v=&h=` и `Cache-Control`, как `web/app.py` (HTML/приватные API — `no-cache, no-store, must-revalidate`, точный `h` для JS/CSS — `immutable`).
- **Серия:** по 10 холодных (новый контекст, HTTP-кэш выключен) и 10 тёплых запусков на каждом viewport до (архив базы) и после (рабочий worktree). Тёплый метод исправлен: один контекст прогревается один раз, warmup-страница закрывается до измерений, каждая измеряемая страница закрывается после прогона, init-скрипт добавляется один раз (без прежнего двойного watcher и висящей warmup-страницы). В `raw/perf_before.json`/`raw/perf_after.json` записаны `warm_methodology`, `root` и `web_hashes`.
- **Хост:** общий контейнер, нагрузка менялась между сериями: `host_start/host_end` в raw — before `23.01/23.32` (loadavg 24 CPU), after `30.00/14.48`; p90 зависит от хоста (независимый прогон при loadavg≈40 дал cold p90 2039.6/2142.9 мс, см. validation.md). Это не код-регрессия; финальный повторный прогон после исправлений даёт mobile/desktop cold p90 `1857.3`/`1700.0` мс.
- **Слабые места стенда:** headless/SwiftShader, HTTP/1.1 loopback-fixture, CPU-нагрузка общего контейнера; реальный мобильный WebView/Telegram launch, hardware GPU/touch, 20-минутный цикл — вне этого стенда.

## Подтверждённые причины (до изменений)

1. **Стартовая поверхность и блокирующий вход.** В `<head>` синхронно грузился `telegram-web-app.js`, три render-blocking CSS (≈175 КБ gzip) и только после разбора всего HTML (≈344 КБ gzip / 1.7 МБ raw) обнаруживались defer-скрипты; `app.js` (≈853 КБ gzip / 3.4 МБ raw) загружался и исполнялся поздно; заставка была однотонной (#08090b), а Telegram chrome задавался старым fallback (#090D17) и мог расходиться с темой Mini App. В baseline first paint/ghost p90 ≈536/527 мс (mobile), nav ready ≈2438/2430 мс, summary usable ≈2778/2776 мс.
2. **Тяжёлая работа до/во время первой сводки.** `/api/me`, `/api/access/*`, `/api/status/summary` стартовали только после компиляции огромного in-DOM шаблона Vue; `NeuralScene`/WebGL/шейдеры инициализировались сразу после `app-ready` и длинной задачей блокировали отрисовку сводки; атлас мозга 2.8 МБ начинал грузиться через 30 мс после poster и конкурировал с summary/full. На первом экране до сводки выполнялось ~50 API-запросов, включая скрытые разделы и дубли (`/api/oversight/*`, `/api/analytics/*`, `/api/admins`, `/api/roles`, график, журналы, `/api/oversight/experience/funnel` до 3 раз). В первом рендере `status-grid` создавал ~682 из ~843 DOM-узлов.
3. **Состояние статуса смешивало сводку, полный ответ и гонки.** При успешной сводке и сбое `/api/status` показывался текст «Подробности статуса обновятся позже: …» и дубль статуса. При сбое обновления сводки со старыми данными выводились **три** предупреждения, а весь `.status-grid` скрывался (`v-if="!statusError"`). Медленный full (20 с) держал `statusRefreshing=true`, блокировал кнопку «Обновить» и следующую сводку; отмена preflight-запроса сводки не прерывала нижележащий fetch при смене чата/уходе.
4. **B1 (найдено независимой проверкой в `de0f2ac`):** очередь secondary-загрузчиков Status (`_statusSecondaryQueue`/7.5 с fallback timer) не очищалась в `_abortStatusRequests('leave')`; `_flushStatusSecondary` выполнял задачи без проверки активной вкладки/маршрута/области/поколения/токена. Уход на «Модули» до завершения задержанной сводки запускал `/api/status/logs`, `/api/memory/cognition/status`, `/api/experience/pipeline`, `/api/analytics/viz/activity`, `/api/oversight/dossier_feed`, `/api/stories/*` и др., рестартовал cognition-polling и `NeuralScene` на «Модулях». Кроме того, уже начатая последовательная цепочка `loadCognition` продолжала запускать дочерние загрузчики после ухода со вкладки (обнаружено при 20 циклах).
5. **B2 (найдено независимой проверкой в `de0f2ac`):** `<canvas data-neural-brain>` не имел intrinsic `width/height` (по умолчанию 300×150 = 2:1), а `_initBrain` выставлял `canvas.width=320; canvas.height=280` уже после показа сводки. CSS `width:min(100%,430px); height:auto` и `max-height:calc(100% - 8px)` у poster давали скачок host/poster/canvas при старте сцены (на 390 px: host `210→276`, poster `202→268`, canvas `153→268`; то же в разной степени на 320/768/1280/1440).

## Что изменено

### P-01 · ранний shell, декомпозиция загрузки (раунд `de0f2ac` + фиксы `2acc2ba1a`)
- `web/index.html`: критический splash/ghost inline (без 404/текста/полосы/минимальной задержки), цвет `#08090b` согласован с Neural Mini App; `telegram-web-app.js` — `defer` + версия; полный CSS (`tailwind/app/neural`) начинается `disabled media="print"` и не скачивается до исполнения `app.js`; `app.js`/Vue/helper-скрипты — `defer` в `<head>`; опциональные/тяжёлые модули (`dompurify`, `execution_graph`, `cognitive-map`, `cog-visual`, `neural-scene`) вынесены в fingerprinted `meta` и грузятся асинхронно после запуска shell; `boot-ghost.js` — `async`.
- `web/static/boot-ghost.js`: активация CSS по требованию (`__adminbotActivateStyles`, fallback 4 с), ранняя анимация ghost без deferred-бандлов, `performance.mark('adminbot:ghost-first-frame')`.
- `web/static/telegram-init.js`: Telegram chrome и фон приведены к фактической тёмной теме (`#08090b`/`#121417`).
- `web/app.js`: preflight `/api/me`, `/api/access/me`, `/api/access/chats`, `/api/status/summary` стартуют до компиляции Vue; `/api/access/me`+`chats` параллельны; `app-ready`/навигация после проверки прав и области; скрытые вкладки не грузятся на «Статусе»; вторичные загрузчики статуса идут одной очередью после первой сводки; эффекты/сцена стартуют после сводки, poster остаётся ранним; `status-grid` (682 узла) отрисовывается после первого кадра; комментарии удаляются из live-DOM перед in-DOM компиляцией; `loadExperiencePipeline` возвращён в secondary-очередь Status (как в базе), с single-flight/scope guard.
- `web/static/neural/neural-scene.js`: атлас мозга стартует после готовности сводки/видимости, poster рисуется сразу; подписка снимается в `dispose()`.
- **B2 fix (`2acc2ba1a`):** `web/index.html` задаёт `<canvas data-neural-brain width="320" height="280">`; `web/static/neural/neural.css` задаёт общий `aspect-ratio: 320 / 280` для poster/canvas, poster шириной `min(calc(100% - 8px), 430px)` (и `340px` в `@media (max-width:900px)`) внутри сохранённого `padding:4px`, `max-height:none`. Poster и canvas с первого кадра занимают одинаковый бокс, `NeuralScene` при инициализации не меняет размеры; soft-edge/noise/poster handoff и анимация сохранены.

### P-02 · состояние данных, повторы, отмена
- `web/app.js`: раздельные `statusSummaryAttemptAt/Result/At`, `statusDetailAttemptAt/Result/At`; медленный full не блокирует новую сводку/опрос (старый full отменяется с причиной `refresh`, отмена не становится таймаутом/ошибкой; проверяются `scopeEpoch` и поколение `_statusToken`); сводка показывается сразу и не удерживает индикатор до full; ошибка деталей локализована; fallback сервера без `/status/summary` (404/405/501) сохранён; preflight сводки прерывается при смене области/уходе.
- **B1 fix (`2acc2ba1a`):** `_statusSecondaryViewContext`, `_statusSecondaryContextValid`, `_clearStatusSecondary`; очередь хранит `{fn, ctx}` и проверяет `activeTab === 'status'`, `authLocked`, route, `scopeEpoch`, `activeChatId`, generation (`_statusSecondaryGen`), `_statusViewToken`, а при flush/каждой задаче — также текущий `_statusToken`. `_abortStatusRequests` очищает очередь/таймер/flushing для `leave/scope/auth/hidden/unmount` (для `hidden` ожидающие задачи сохраняются в `_statusSecondarySuspended` и возвращаются при видимости; для `refresh/mode` очередь текущего видимого Status сохраняется). `statusSecondary` запоминается как `_statusSecondaryViewTask` и перезапускается при повторном входе/возврате видимости/смене области; в `loadCognition` добавлен guard `alive()` (scope/route/activeTab/viewToken) между всеми await и перед дочерними загрузчиками, поэтому уже начатая цепочка не продолжает запросы после ухода. `_scheduleBootDeferred` сохраняет прежнее поведение.
- **Non-blocking (`2acc2ba1a`):** preflight-сводка сохраняет `startedAt`/`receivedAt` в outcome и использует их для `statusSummaryAttemptAt`/`statusSummaryAt`/`statusLastOkAt` при отложенном consume (а не `Date.now()` в момент consume); ожидание CSS в `_markAppReady` имеет bounded fallback 4000 мс (раньше 12 с watchdog) и помечает `__adminbotBootStylesSettled`, чтобы не зациклиться; нормальные load/error пути сохранены.
- `web/index.html`/`web/static/neural/*`: CSP (`script-src 'self'`), версионирование `?v=&h=`, `no-store` HTML/приватных данных и существующие эффекты (ghost, VCS/VHS, Particle Scroll, Particle Select, Decrypt, heartbeat, brain poster→atlas) сохранены.

## Тайминги до/после (p50/p90/worst, мс)

Финальный повторный прогон `raw/perf_before.json` (архив базы `090e3257`) и `raw/perf_after.json` (worktree после `2acc2ba1a`) на одном fixture; `web_hashes` в raw: before `web/app.js` `bf6c3e05c5d1…` / index `905aa9ab947a…` / neural.css `4b218d49d1a8…`; after `web/app.js` `6060f2510eb6…` / index `2cfec4fdaaf7…` / neural.css `c0539d76054b…`.

### Mobile 390×844 DPR2 — холодный старт (10 запусков)
| Метка | До (p50/p90/worst) | После (p50/p90/worst) |
|---|---|---|
| HTML first byte | 70.9 / 81.2 / 82.5 | 78.9 / 86.7 / 89.5 |
| First paint | 528 / 536 / 548 | **144 / 184 / 468** |
| Ghost first frame | 511.7 / 526.8 / 531.2 | **226.6 / 236.6 / 326.3** |
| App/nav ready | 2303.7 / 2438.1 / 2474.8 | **1799.5 / 1857.3 / 2012.9** |
| Auth `/api/me` response | 2220.9 / 2349.1 / 2372.9 | 1730.4 / 1789.9 / 1918.7 |
| Summary response | 2451.4 / 2634.4 / 2762.6 | 1731.2 / 1790.4 / 1919.3 |
| **Summary usable data** | 2519.3 / 2778 / 2927.7 | **1799.5 / 1857.5 / 2013** |
| Full `/api/status` response | 2861.1 / 3019.9 / 3966.5 | 1887.4 / 1948.2 / 2097.9 |
| Effects init / first frame | 2414.8 / 2606.9 / 2724.7 | 2084 / 2155.1 / 2502 |
| Brain poster | 2414.8 / 2606.9 / 2724.7 | 2084 / 2155.1 / 2502.1 |
| Summary→full delta | 346.5 / 363.5 / 1038.8 | **89.9 / 93.8 / 96.4** |

### Mobile — тёплый старт (10 запусков)
| Метка | До | После |
|---|---|---|
| First paint | 300 / 328 / 332 | 152 / 156 / 172 |
| Ghost first frame | 345 / 370.6 / 381.6 | 147.3 / 200.9 / 229.9 |
| App/nav ready | 1272.4 / 1403 / 1448.4 | **967 / 1007.7 / 1011.2** |
| Summary usable | 1426.9 / 1669.8 / 1720.9 | **967.1 / 1007.8 / 1011.3** |
| Full response | 1740.8 / 1859.5 / 1938.4 | 1057.1 / 1094.1 / 1101.7 |
| Effects init / first frame | 1357.1 / 1546.3 / 1578.6 | 1285.7 / 1301.5 / 1319.6 |
| Summary→full delta | 264.6 / 329.7 / 330.6 | 88.8 / 97.4 / 98.5 |

### Desktop 1440×900 DPR1 — холодный старт (10 запусков)
| Метка | До | После |
|---|---|---|
| HTML first byte | 71.7 / 88.4 / 88.5 | 64.8 / 66.9 / 77.4 |
| First paint | 516 / 536 / 540 | **136 / 148 / 156** |
| Ghost first frame | 503.9 / 519.1 / 519.8 | **217.7 / 220.6 / 237.2** |
| App/nav ready | 2314.2 / 2430.1 / 2495.6 | **1656.1 / 1700 / 1784.7** |
| Auth `/api/me` response | 2230 / 2310.3 / 2382.3 | 1593.8 / 1641.9 / 1711.3 |
| Summary response | 2542.4 / 2602.7 / 2706.7 | 1594.8 / 1642.6 / 1712 |
| **Summary usable data** | 2685.3 / 2775.5 / 2878.9 | **1656.1 / 1700 / 1784.8** |
| Full `/api/status` response | 2885.2 / 3047.4 / 3627.3 | 1744.5 / 1791.8 / 1872.2 |
| Effects init / first frame | 2516.1 / 2568.4 / 2672.2 | 1940.2 / 1987.8 / 2134.4 |
| Brain poster | 2516.1 / 2568.4 / 2672.2 | 1940.2 / 1987.8 / 2134.4 |
| Summary→full delta | 243.3 / 326.2 / 852.7 | **90.1 / 92.2 / 93.5** |

### Desktop — тёплый старт (10 запусков)
| Метка | До | После |
|---|---|---|
| First paint | 284 / 292 / 292 | 140 / 148 / 152 |
| Ghost first frame | 327.2 / 333.8 / 337.3 | 193 / 203 / 205.7 |
| App/nav ready | 1141.4 / 1225.3 / 1244.1 | **861.5 / 913.8 / 962.7** |
| Summary usable | 1347.5 / 1481.7 / 1483.6 | **861.6 / 913.9 / 962.7** |
| Full response | 1611.9 / 1704.4 / 1711 | 956.2 / 987.4 / 1048.6 |
| Effects init / first frame | 1250.5 / 1338.6 / 1343.7 | 1138.9 / 1187.7 / 1243.9 |
| Summary→full delta | 253.5 / 300.6 / 315.2 | 85.8 / 94.6 / 95.8 |

**Сверка с целями (p90):** shell ≤1 с — `184`/`148` мс cold и `156`/`148` мс warm; доступная навигация ≤2 с — `1857.3`/`1700.0` мс cold и `1007.7`/`913.8` мс warm; данные сводки ≤3 с cold / ≤1.5 с warm — `1857.5`/`1700.0` мс и `1007.8`/`913.9` мс. В этом прогоне все цели выполнены; независимый прогон при loadavg≈40 дал cold p90 2039.6/2142.9 мс (пограничный порог, см. validation.md N1); это хост-зависимый риск, а не кодовая регрессия. Остаточная стоимость cold — загрузка `app.js` (854 176 Б transfer / 3 452 969 Б decoded) и in-DOM компиляция Vue (~0.4–0.6 с long task).

### Waterfall, сжатие, кэш, декод, API
Полные ресурсы/API/долгие задачи — в `raw/perf_before.json`, `raw/perf_after.json`, `raw/waterfall_summary.json` (медианы 10 прогонов и representative run 0).
- **Холодный mobile (representative run 0):** `app.js` 854 176 Б transfer / 3 452 969 Б decoded, `app.css` 146 892 / 598 630, `neural.css` 28 780 / 149 308, `vue` 61 415 / 167 536, `telegram-web-app` 18 738 / 116 510, `prisma-static.png` 49 215; CSS-запросы стартуют с 1333.6 мс (после исполнения `app.js`, старт 128 мс), опциональные модули — после shell (~1341–1344 мс), API preflight — с 1335.2 мс. `raw/effects_after.json` (отдельный локальный прогон): `posterRequestedAt=1715.2`, `atlasRequestedAt=1834.3`, `atlasLoadedAt=2401.7`, `firstAtlasFrameAt=2401.7`; poster/atlas ресурсы — `prisma-static.png` 49 215 Б, `prisma-atlas.png` 2 915 477 Б; `brainHostRect`/`posterRect`/`canvasRect` 314×276 / 306×268 / 306×268. Ранее указанные в README 1628/3046 не соответствовали raw; исправлено на фактические значения текущего raw.
- **Тёплый mobile:** статика (`app.js`, `vue`, `telegram-web-app`, CSS, deferred-модули) отдаётся из cache (`transferSize=0`); `summary usable` p50/p90 `967/1008` мс.
- **Главный поток:** максимальная долгая задача (медиана) cold mobile `482.5` мс (before `479`), cold desktop `410` мс (before `561`); total long-task median cold mobile `1115` мс (before `2216`), desktop `606` мс (before `2425`). `NeuralScene`/WebGL/атлас не входят в путь сводки (effects init после summary usable).
- **API до сводки:** 7 запросов (`me`, `access/me`, `access/chats`, `status/summary`, `config`, `status/logs?limit=1`, `status`) вместо ~50; скрытые вкладки (`admins`, `roles`, `chat_lore/chats`, `oversight/summary`, `analytics/context-budgets`) до/после сводки не запрашиваются (`hidden_work`: early 7, all 38 — только видимые блоки «Статуса» в отложенной очереди; hidden endpoints `[]`).
- **Сервер/БД:** `services/status_service.py` не менялся; сохранена изоляция R04-04 (`idx_mca_events_chat_component`, read-only WAL summary, отложенные `field`/`uses`); `db_busy` fixture даёт summary usable `883.9` мс, `statusError=null`, full ждёт.

## B1/B2 — исправление блокеров (raw/fix_before.json vs raw/fix_after.json)

Метод: `scripts/probe_fixes.py`, Playwright, loopback fixture, mobile 390×844 DPR2; before — архив `0f2d233f8` (product `de0f2ac59`; `web/app.js` `a8c97d18e0f6…`, neural.css `4b218d49d1a8…`), after — worktree `2acc2ba1a` (`web/app.js` `6060f2510eb6…`, neural.css `c0539d76054b…`). Для B2 summary искусственно задержан на 1800 мс, чтобы снять фазы loading → summary → scene → animation на ширинах 320/390/768/1280/1440; для B1 — `summary_delay_ms=6000` и уход на «Модули» через 1 с и 2 с после app-ready, затем возврат в Status; 20 циклов Status↔Modules.

### B1 — очередь/таймеры/поздние загрузчики после ухода
| Проверка | Before (`0f2d233f8`) | After (`2acc2ba1a`) |
|---|---|---|
| leave 1 с: queue/timer в момент ухода | 4 / timer=true | 4 / timer=true |
| leave 1 с: queue/timer сразу после ухода | 4 / timer=true | **0 / false** |
| leave 1 с: API-запросов после ухода | **26** | **0** |
| leave 1 с: на «Модулях» через 9.5 с | `cognitionTimer=true`, `neuralStarted=true`, frames=10, canvases=3, intervals `{15000,45000,12000,900}` | `cognitionTimer=false`, `statusTimer=false`, `neuralStarted=false`, frames=0, canvases=1, intervals `{}` |
| leave 2 с | 26 API, `cognitionTimer=true`, `neuralStarted=true`, frames=9 | **0 API**, `cognitionTimer=false`, `statusTimer=false`, `neuralStarted=false`, frames=0, intervals `{}` |
| повторный вход в Status | success/grid/cognition+neural запрошены | **success/grid=true**, cognitionTimer=true, neuralStarted=true, frames=16/11, graph/logs/experience requested, errors=[] |
| 20 циклов | — | initial: canvases 10, intervals 5, DOM 909; status final: canvases 8, intervals 5, DOM 1030, queue=0/timer=false/flushing=false/statusPromise=false, errors=[]; после ухода на Modules: queue=0/timer=false/cognitionTimer=false/statusTimer=false, intervals only heartbeat 900, **lateApi=[]** |

Дополнительно детерминированные JS-тесты (`tests/js/r05_perf_entry_test.js`) проверяют отмену очереди/таймера на leave, отсутствие запуска на не-status вкладке, route/scope/chat/generation/token guards, остановку уже начатой цепочки `loadCognition` после ухода, повторный вход, а также preflight timestamp consume.

### B2 — стабильный бокс мозга poster → animation
Бокс в формате `host; poster; canvas` (ширина×высота, px). Before — loading/summary и scene/animation; after — одинаково на всех фазах.

| Width | Before loading/summary | Before scene/animation | After loading/summary/scene/animation |
|---|---|---|---|
| 320 | 244×210; 244×202; 236×118 | 244×215; 244×207; 236×207 | **244×215; 236×207; 236×207** |
| 390 | 314×210; 314×202; 306×153 | 314×276; 314×268; 306×268 | **314×276; 306×268; 306×268** |
| 768 | 672×210; 340×202; 340×170 | 672×306; 340×298; 340×298 | **672×306; 340×298; 340×298** |
| 1280 | 293×250; 293×242; 285×143 | 293×258; 293×250; 285×250 | **293×258; 285×250; 285×250** |
| 1440 | 348×250; 348×242; 340×170 | 348×305; 348×297; 340×297 | **348×305; 340×297; 340×297** |

- `box_size_stable=true` и `poster_canvas_match=true` на всех фазах/ширинах после исправления; дельты ширины/высоты host/poster/canvas между loading → summary → scene → animation равны **0**; на 390 px устранён исходный скачок host 210→276 / poster 202→268 / canvas 153→268.
- Содержимое сводки над мозгом (данные статуса/график) по-прежнему может менять высоту summary и сдвигать мозг по вертикали на mobile/tablet — это page-level reflow контента, отмеченный независимой проверкой отдельно, а не изменение размеров бокса мозга; `fix_after.json` сохраняет полные layout-shift записи (`brain_layout_shift_sources` 1 на 390/768 — движение poster при загрузке контента выше; 0 на 320/1280/1440). Размерный скачок мозга при старте сцены отсутствует.
- Кадры: `shots/fix_{before,after}_brain_{320,390,768,1280,1440}_{summary,animation}.jpg`; `scripts/probe_fixes.py`; JS/Python контракты на intrinsic `320×280`, `aspect-ratio`, ширину poster/canvas и `padding:4px`.

## Воспроизведение сбоев и восстановление (raw/scenarios_after.json, raw/states_before.json, raw/states_after.json)

Fixture loopback, mobile 390×844 DPR2, локальная сеть; для before использован архив base `090e3257`.
- **Full >20 с:** summary видна (`partial`, ~988 мс локально), индикатор ожидания снят, локальная строка загрузки деталей; через ~21.3 с (`timeoutAtMs=21337.8`) — `Не удалось обновить модели · Повторить`; сетка/сводка остаются, `statusError=null`; retry → `success`. Меню/навигация открываются (`nav_ok=true`). «Обновить» во время медленного full не disabled; `slow_full_refresh` показывает отмену старого `/api/status` (`AbortError`, `aborted=true`) и новый `/api/status/summary` 200.
- **Сбой summary (503, данных нет):** одна видимая ошибка `data-status-error` + «Повторить», stale/строка статуса/подвал не дублируют; retry → `success`.
- **Старая сводка при сбое summary:** ровно одна строка `Данные на HH:MM · Обновить` (`staleVisible=true`, `statusLineVisible=false`, `problemVisible=false`), `.status-grid` остаётся видимой; retry → `success`.
- **Сбой деталей при успешной сводке (503):** локально `Не удалось обновить модели · Повторить`, сетка/сводка/модели видны, `statusError=null`, `statusSummaryState=partial`; retry → `success`.
- **Сервер без summary (404):** fallback на полный `/api/status`, `summaryState=success`.
- **Смена чата / уход / возврат:** при смене области старый preflight-summary `aborted=true/AbortError`, новый summary с новым X-Chat-Id 200; при уходе со «Статуса» отложенная сводка/очередь отменяются, ошибок нет; возврат даёт `success`; `scope_leave` после чужого scope показывает success.
- **CSS hang:** `raw/css_hang_after.json` — три CSS-запроса удерживаются незавершёнными; `app-ready` наступает через `appReadyMark=5101.6` мс (wall 5111.1 мс, fallback 4 с) вместо 12 с watchdog, `summaryState=success`, `stylesSettled=true`, стили включены; скриншот `shots/css_hang_after.jpg`.
- **Эффекты:** `raw/effects_after.json` — ghost остановлен после `app-ready`, `brainReady=atlas`, poster/atlas загружены, `NeuralScene effective=full`, VHS/scroll/particle-select/heartbeat активны (decrypt-канвас материализуется по действию, как в base), `failed_requests=[]`, `page_errors=[]`; `admin_ui_r2_effect_fidelity_test.js`, `admin_ui_r2_live_fix_03_test.js`, `admin_ui_r2_round2_regressions_test.js` — OK.

## Тесты и проверки

- **Новая JS-регрессия:** `node tests/js/r05_perf_entry_test.js` → `R05-PERF-ENTRY-OK` (shell/CSP/theme/deferred modules, canvas 320×280/aspect/poster box, статус-состояния, slow-full, cancel != timeout, scope guard, очередь secondary, отмена/guard токенов, loadCognition guard, preflight timestamps, CSS fallback).
- **Новый Python:** `tests/test_r05_perf_entry.py` — 2 passed (fingerprinted deferred meta/CSS, early shell, disabled CSS, status markup + canvas intrinsic box, CSP/no-store).
- **Целевые backend:** `tests/test_r04_04_qrng_api.py`, `tests/test_r04_04_qrng_matrix.py`, `tests/test_admin_ui_r2_corrective.py`, `tests/test_admin_ui_r2_corrective_02.py` вместе с новыми — **29 passed** (`raw/python_targeted.txt`).
- **Обновлённые контракты:** `tests/test_webapp_api.py`, `tests/test_webapp_design_tokens_round1025.py`, `tests/test_menu.py` — **230 passed, 1 failed** (`test_menu.py::TestMenuCommand::test_command_filter_matches_mention` — известная среда aiogram MagicMock, идентично base; `raw/python_updated_contracts.txt`).
- **JS-набор:** после — **171 total, 147 OK, 24 FAIL**; база `090e3257` с git-метаданными — **170 total, 146 OK, 24 FAIL**; множества 24 падений идентичны (`raw/js_suite_after.json`, `raw/js_suite_before.json`, `raw/js_tests.txt`). Новый R05-тест входит в OK. Примечание: независимый прогон получил 145/26 на копиях архивов без `.git`; два дополнительных падения (`evol032_health_glass_test.js`, `evol_glass_seam_test.js`) вызывают `git show HEAD:web/static/glass.js` и падают одинаково вне git-репозитория; в рабочем worktree они проходят, регрессий нет.
- **Статика:** `raw/syntax_checks.txt` — `node --check` 5/5, `py_compile` scripts, `git diff --check` — OK.
- **Rendered proof:** `raw/fix_before.json`, `raw/fix_after.json`, `raw/scenarios_after.json`, `raw/effects_after.json`, `raw/css_hang_after.json`, `raw/states_after.json`, `shots/`.

## Ограничения и остаточное

- **Нативный Telegram Android/Desktop/WebView, hardware GPU/touch и реальный 20-минутный цикл не проверялись** (в контейнере доступен только headless Chromium/SwiftShader); это должна закрыть live-приёмка R05-RELEASE или зафиксировать предметным блокером. Production не деплоился и не опрашивался; реальные production-данные/14.5 ГБ БД не использовались — сравнение выполнено на одинаковом синтетическом fixture; серверная изоляция summary подтверждается существующими R04-04 тестами и fixture `db_busy`.
- **Хост-зависимость cold p90:** при нагрузке контейнера loadavg≈40 независимый прогон получил cold p90 mobile/desktop `2039.6`/`2142.9` мс (чуть выше цели 2000 мс), тогда как финальный прогон при loadavg≈23–30/14 — `1857.3`/`1700.0` мс; warm desktop комфортно (`913.8` мс p90). Это не код-регрессия; порог cold p90 требует подтверждения на целевом live-стенде R05-RELEASE.
- **Остаточная стоимость:** cold p90 упирается в загрузку/парсинг `app.js` (~854 КБ gzip / 3.45 МБ decoded) и in-DOM компиляцию очень большого Vue-шаблона (~0.4–0.6 с main-thread long task); для дальнейшего снижения потребуется вынос/предкомпиляция шаблона или разбиение `app.js`, что выходит за рамки локального PERF-изменения и сопряжено с большим риском для существующих контрактов/разметки.
- **Page-level reflow:** содержимое сводки (данные статуса/график доступности) при загрузке меняет высоту summary и может сдвигать мозг по вертикали на mobile; бокс мозга при этом стабилен (0 px изменения размеров на всех фазах), но глобальный CLS не равен нулю — как и в base/независимом отчёте (hero content reflow отмечен отдельно).
- **Production-профиль summary/БД:** код `services/status_service.py` не менялся; использованы существующие R04-04 исправления и тесты; при реальном production-стенде возможны задержки вне контракта summary (общая очередь других сервисов), подлежащие live-проверке после деплоя.
- **Не запускались:** полный pytest-набор (запускались целевые/затронутые тесты), реальные Telegram Mini App, реальные звёздные платежи/провайдеры.
