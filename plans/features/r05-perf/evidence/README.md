# R05 · PERF · Вход и обновление статуса — доказательства

**Задача:** `R05-PERF` из `plans/ADMINBOT-R05-FACTCHECK-ROUTING-UI-SPEC.md` (§0, P-01/P-02, §6).
**База:** `090e3257dab72a0fbc6dc79f376340762538ed69` (`release/2.58.373-r04`, версия `2.58.373`; в UI ранее наблюдалась `2.58.372`).
**Ветка:** `feature/r05-perf-entry`.
**Product commit:** `de0f2ac590cd12e8a7d288a293aa82e597d3d883` (код + регрессии).
**Evidence commit / HEAD:** коммит поверх product commit, содержащий этот каталог (SHA — в ответе Builder/`git rev-parse HEAD`).
**Версия/деплой:** bump версии не выполнялся; production-деплой не выполнялся; root `evidence/`, gateway, profile и чужие данные не изменялись.

## Условия сравнения (одинаковые до/после)

- **Клиент:** emulated headless Chromium (`/usr/bin/chromium`, Playwright 1.66.0, SwiftShader/WebGL2), Linux container; **не** нативный Telegram Android/Desktop/WebView.
- **Viewport/DPR:** mobile `390×844 @ DPR 2` (`is_mobile/touch`), desktop `1440×900 @ DPR 1`.
- **Сеть:** CDP `Network.emulateNetworkConditions`: RTT `100 ms`, `10 Mbps` down / `5 Mbps` up, CPU throttling ×1.
- **Качество эффектов:** автоматический максимальный режим (`NeuralScene` `effective=full`), пользовательского селектора качества нет; системный reduced-motion не менялся.
- **Данные:** один и тот же синтетический production-shaped loopback fixture (`scripts/fixture_server.py`), одинаковые ответы API/размеры/задержки; production-БД и пользовательские данные не использовались и не публиковались. Fixture отдаёт `gzip`, content-hash `?v=&h=` и `Cache-Control`, как `web/app.py` (HTML/приватные API — `no-cache, no-store, must-revalidate`, точный `h` для JS/CSS — `immutable`).
- **Серия:** по 10 холодных (новый контекст, HTTP-кэш выключен) и 10 тёплых (тот же контекст/профиль, HTTP-кэш включён, предварительный прогрев) запусков на каждом viewport до и после. Ниже p50/p90/worst в мс от `navigationStart` (если не указано иное).
- **Внешнее ожидание навигации** измерялось отдельно: `Playwright goto(..., wait_until="commit")` — p50/p90 `114/122 мс` (mobile cold), `117/129 мс` (desktop cold), `118/131` и `133/144 мс` warm; в тайминги приложения не приписано.
- **Слабые места стенда:** headless/SwiftShader, HTTP/1.1 loopback-fixture, CPU-нагрузка общего контейнера (другие задачи соседних агентов); тайминги p90 зависят от хоста. Реальный мобильный WebView/Telegram launch, hardware GPU/touch, 20-минутный цикл — вне этого стенда.

## Подтверждённые причины (до изменений)

1. **Стартовая поверхность и блокирующий вход.** В `<head>` синхронно грузился `telegram-web-app.js`, три render-blocking CSS (≈175 КБ gzip) и только после разбора всего HTML (≈344 КБ gzip / 1.7 МБ raw) обнаруживались defer-скрипты; `app.js` (≈853 КБ gzip / 3.4 МБ raw) загружался и исполнялся поздно; заставка была однотонной (#08090b), а Telegram chrome задавался старым fallback (#090D17) и мог расходиться с темой Mini App. В baseline first paint/ghost p90 ≈532/527 мс (mobile), nav ready ≈2312/2200 мс, summary usable ≈2589/2459 мс.
2. **Тяжёлая работа до/во время первой сводки.** `/api/me`, `/api/access/*`, `/api/status/summary` стартовали только после компиляции огромного in-DOM шаблона Vue (≈0.6–0.7 с главного потока); `NeuralScene`/WebGL/шейдеры инициализировались сразу после `app-ready` и длинной задачей блокировали отрисовку сводки; атлас мозга 2.8 МБ начинал грузиться через 30 мс после poster и конкурировал с summary/full. На первом экране до сводки выполнялось ~50 API-запросов, включая скрытые разделы и дубли (`/api/oversight/*`, `/api/analytics/*`, `/api/admins`, `/api/roles`, график, журналы, `/api/oversight/experience/funnel` до 3 раз). В первом рендере `status-grid` создавал ~682 из ~843 DOM-узлов.
3. **Состояние статуса смешивало сводку, полный ответ и гонки.** При успешной сводке и сбое `/api/status` показывался текст «Подробности статуса обновятся позже: …» и дубль статуса. При сбое обновления сводки со старыми данными выводились **три** предупреждения (строка «Данные устарели … проверено 03:35:14 · последний успешный ответ 03:35:16», красная карточка и подвал), а весь `.status-grid` скрывался (`v-if="!statusError"`). Медленный full (20 с) держал `statusRefreshing=true`, блокировал кнопку «Обновить» и следующую сводку; отмена preflight-запроса сводки не прерывала нижележащий fetch при смене чата/уходе. Увеличения таймаутов не было и не вводилось.

## Что изменено (product commit `de0f2ac`)

### P-01 · ранний shell, декомпозиция загрузки
- `web/index.html`: критический splash/ghost остаётся inline (без 404/текста/полосы/минимальной задержки), цвет `#08090b` согласован с Neural Mini App; `telegram-web-app.js` — `defer` + версия; полный CSS (`tailwind/app/neural`) начинается `disabled media="print"` и не скачивается до исполнения `app.js`; `app.js`/Vue/helper-скрипты перенесены в `<head>` с `defer` (порядок сохранён); опциональные/тяжёлые модули (`dompurify`, `execution_graph`, `cognitive-map`, `cog-visual`, `neural-scene`) вынесены в fingerprinted `meta` и грузятся асинхронно после запуска shell; `boot-ghost.js` — `async` до критических бандлов.
- `web/static/boot-ghost.js`: активация CSS по требованию (`__adminbotActivateStyles`, fallback 4 с), ранняя анимация существующего ghost без зависимости от deferred-бандлов, `performance.mark('adminbot:ghost-first-frame')`.
- `web/static/telegram-init.js`: Telegram chrome и фон приведены к фактической тёмной теме Mini App (`#08090b`/`#121417`); сохранены `ready()`, safe-area/viewport и подписки.
- `web/app.js`: preflight `/api/me`, `/api/access/me`, `/api/access/chats` и `/api/status/summary` стартуют до компиляции Vue и перекрывают её; `/api/access/me`+`chats` параллельны; `app-ready`/навигация отдаются после проверки прав и области, без закрытых данных до проверки; глобальные/скрытые вкладки не грузятся на «Статусе»; вторичные загрузчики статуса (график, логи, журналы, аналитика, истории, соседние витрины) идут одной очередью после первой сводки; эффекты/сцена стартуют после первой сводки, poster мозга остаётся ранним; `status-grid` (682 узла) отрисовывается после первого кадра компактного экрана; комментарии удаляются из live-DOM перед in-DOM компиляцией; предварительные запросы отменяются вместе с `AbortController` сводки.
- `web/static/neural/neural-scene.js`: атлас мозга стартует после готовности сводки/видимости (fallback 2.6 с), poster рисуется сразу, размеры/бокс стабильны, подписка снимается в `dispose()`.

### P-02 · состояние данных, повторы, отмена
- `web/app.js`: раздельные `statusSummaryAttemptAt/Result/At`, `statusDetailAttemptAt/Result/At`; медленный full больше не блокирует новую сводку/опрос (старый full отменяется с причиной `refresh`, отмена не становится таймаутом/ошибкой; проверяются `scopeEpoch` и поколение `_statusToken`); сводка показывается сразу и не удерживает индикатор до full; ошибка деталей локализована; fallback сервера без `/status/summary` (404/405/501) сохранён; preflight сводки прерывается при смене области/уходе.
- `web/index.html`: одна строка старой сводки `Данные на HH:MM · Обновить`; локальная ошибка моделей `Не удалось обновить модели · Повторить`; тотальная ошибка только без данных (`data-status-error` + «Повторить»); сетка остаётся видимой при старых данных; предупреждения не дублируются в строке статуса/подвале; кнопка «Обновить» disabled только во время загрузки сводки.
- `web/index.html`/`web/app.js`/`web/static/neural/*`: CSP (`script-src 'self'`), версионирование `?v=&h=`, `no-store` HTML/приватных данных и существующие эффекты (ghost, VCS/VHS, Particle Scroll, Particle Select, Decrypt, heartbeat, brain poster→atlas) сохранены.

## Тайминги до/после (p50/p90/worst, мс)

### Mobile 390×844 DPR2 — холодный старт (10 запусков)
| Метка | До | После |
|---|---|---|
| HTML first byte (nav timing) | 69.9 / 81.8 / 84.0 | 61.1 / 68.0 / 72.2 |
| First paint | 520 / 532 / 540 | **144 / 148 / 268** |
| Ghost first frame | 504.5 / 527.1 / 575.1 | **224.3 / 233.8 / 300.1** |
| App/nav ready | 2227 / 2312 / 2365 | **1675 / 1726 / 1728** |
| Auth `/api/me` response | 2161 / 2238 / 2283 | 1619 / 1669 / 1671 |
| Summary response | 2378 / 2515 / 2626 | 1620 / 1669 / 1672 |
| **Summary usable data** | 2448 / 2589 / 3318 | **1675 / 1726 / 1728** |
| Full `/api/status` response | 2794 / 2920 / 3337 | 1764 / 1811 / 1815 |
| Effects init / first frame | 2320 / 2471 / 2595 | 1965 / 2005 / 2010 |
| Brain poster | 2320 / 2471 / 2595 | 1965 / 2005 / 2010 |
| Summary→full delta | 347 / 364 / 364 | 89 / 95 / 109 |

### Mobile — тёплый старт (10 запусков)
| Метка | До | После |
|---|---|---|
| First paint | 288 / 300 / 304 | 180 / 248 / 284 |
| Ghost first frame | 333 / 335 / 355 | 211 / 344 / 354 |
| App/nav ready | 1148 / 1174 / 1192 | **955 / 1018 / 1032** |
| Summary usable | 1310 / 1348 / 1356 | **955 / 1018 / 1032** |
| Full response | 1616 / 1651 / 1664 | 1035 / 1105 / 1111 |
| Effects init / first frame | 1250 / 1280 / 1296 | 1272 / 1347 / 1347 |

### Desktop 1440×900 DPR1 — холодный старт (10 запусков)
| Метка | До | После |
|---|---|---|
| HTML first byte | 63.5 / 65.9 / 66.9 | 72.6 / 81.4 / 83.1 |
| First paint | 512 / 516 / 516 | **148 / 172 / 176** |
| Ghost first frame | 497 / 566 / 567 | **222 / 235 / 239** |
| App/nav ready | 2167 / 2200 / 2205 | **1716 / 1938 / 1956** |
| Auth `/api/me` response | 2099 / 2128 / 2133 | 1654 / 1859 / 1870 |
| Summary response | 2318 / 2356 / 2420 | 1655 / 1860 / 1870 |
| **Summary usable data** | 2387 / 2459 / 2493 | **1716 / 1938 / 1956** |
| Full `/api/status` response | 2729 / 2763 / 2770 | 1813 / 2024 / 2054 |
| Effects init / first frame | 2274 / 2332 / 2393 | 2005 / 2249 / 2315 |
| Summary→full delta | 332 / 367 / 368 | 89 / 98 / 98 |

### Desktop — тёплый старт (10 запусков)
| Метка | До | После |
|---|---|---|
| First paint | 296 / 344 / 392 | 280 / 480 / 616 |
| Ghost first frame | 336 / 348 / 359 | 242 / 441 / 448 |
| App/nav ready | 1181 / 1262 / 1295 | **1180 / 1461 / 1779** |
| Summary usable | 1378 / 1600 / 1628 | **1180 / 1461 / 1779** |
| Full response | 1646 / 1860 / 2020 | 1281 / 1400 / 1546 |
| Effects init / first frame | 1305 / 1452 / 1491 | 1539 / 1853 / 2890 |

**Сверка с целями (p90):** shell ≤1 с — `148`/`172` мс cold, `248`/`480` мс warm; доступная навигация ≤2 с — `1726`/`1938` мс cold, `1018`/`1461` мс warm; данные сводки ≤3 с cold / ≤1.5 с warm — `1726`/`1938` мс и `1018`/`1461` мс. Цели выполнены; warm desktop summary p90 `1461` мс близко к границе 1500 мс (разброс хоста), cold-пик mobile/desktop определяется в первую очередь компиляцией in-DOM Vue-шаблона (~0.4–0.7 с главного потока) и загрузкой `app.js` (852 КБ gzip) — это остаточная стоимость, не устранённая без выноса/предкомпиляции шаблона.

### Waterfall, сжатие, кэш, декод, API
Полные ресурсы/API/долгие задачи — в `raw/perf_before.json`, `raw/perf_after.json` и `raw/waterfall_summary.json`.
- **Холодный mobile (первый запуск):** `app.js` 852 548 Б transfer / 3 444 326 Б decoded, `app.css` 146 892 / 598 630, `neural.css` 28 752 / 149 195, `vue` 61 415 / 167 536, `telegram-web-app` 18 738 / 116 510, `prisma-static.png` 49 215, `prisma-atlas.png` 2 915 477 (запрошен после сводки: `atlasRequestedAt≈1628`, `atlasLoadedAt≈3046` в `effects_after.json`). CSS стартует только на исполнении `app.js` (~1241 мс), опциональные модули — после запуска shell (~1246–1291 мс).
- **Тёплый mobile:** `app.js`, `vue`, `telegram-web-app`, CSS, `cognitive-map`, `neural-scene`, `dompurify` — `transferSize=0`, `cache`; `app.js` 24 мс, first paint 160 мс, summary usable 903 мс в примере.
- **Главный поток:** максимальная долгая задача cold mobile `≈0.36–0.46 с` (после удаления комментариев/отложенного grid; до — 0.6–0.8 с), desktop `≈0.38–0.50 с`; total long-task mobile ≈0.9–1.1 с. `NeuralScene`/WebGL/атлас больше не входят в путь сводки (effects init после summary usable).
- **API до сводки:** 7 запросов (`me`, `access/me`, `access/chats`, `status/summary`, `config`, `status/logs?limit=1`, `status`) вместо ~50; скрытые вкладки (`admins`, `roles`, `chat_lore/chats`, `oversight/summary`, `analytics/context-budgets`) до/после сводки не запрашиваются (`hidden_work`: early 7, all 38 — только видимые блоки «Статуса» в отложенной очереди; скрытые эндпоинты — `[]`).
- **Сервер/БД:** код `services/status_service.py` этим изменением не менялся; сохранена изоляция R04-04: `last_check_events` использует `idx_mca_events_chat_component` (план проверяется существующим `tests/test_r04_04_qrng_matrix.py::test_last_check_events_query_uses_component_index`), summary random читает отдельным read-only WAL-соединением и не трогает общую очередь, `field`/`uses` отложены (`test_summary_lightweight_isolated_and_defers_heavy`), полный `/api/status` сохраняет данные. Fixture-сценарий `db_busy` (общий DB blocked 30 с) — summary usable 1.41 с локально, full остаётся в ожидании, ошибок/таймаута сводки нет.

## Воспроизведение сбоев и восстановление

`raw/scenarios_after.json`, `raw/states_before.json`, `raw/states_after.json`, `shots/{before,after}_*.jpg` (loopback fixture, mobile 390×844 DPR2, локальная сеть; для before использован архив base `090e3257`).
- **Full >20 с:** summary видна (`partial`, 1.41 с локально), индикатор ожидания сводки снят, локальная строка загрузки деталей; через ~21.8 с — `Не удалось обновить модели · Повторить`; сетка/сводка остаются, `statusError=null`; после снятия задержки и «Повторить» — `success`, `fullAt>0`. Меню/навигация открываются во время ожидания (`nav_ok=true`). «Обновить» во время медленного full не disabled; `slow_full_refresh` показывает отмену старого `/api/status` (`aborted=true, AbortError`) и новый `/api/status/summary` 200.
- **Сбой summary (503, данных нет):** одна видимая ошибка `data-status-error` + «Повторить» (`warningCount=1`, строка статуса/подвал не дублируют), после retry — `success`.
- **Старая сводка при сбое summary:** ровно одна строка `Данные на 01:58 · Обновить` (`warningCount=1`), `.status-grid` остаётся видимой, противоречивых «проверено/последний успешный ответ» нет; после «Обновить» — `success`.
- **Сбой деталей при успешной сводке (503):** локально `Не удалось обновить модели · Повторить`, сетка/сводка/модели видны, `statusError=null`, `statusSummaryState=partial`; retry → `success`.
- **Сервер без summary (404):** fallback на полный `/api/status`, данные отображаются (`success`).
- **Смена чата / уход / возврат:** при смене области старый preflight-summary получает `aborted=true, AbortError`; при уходе со «Статуса» отложенная сводка отменяется (`aborted=true`, не timeout), ошибок нет; возврат даёт `success`; JS-тест проверяет игнор позднего ответа старого `scopeEpoch`.
- **Эффекты:** `raw/effects_after.json` — ghost остановлен после `app-ready`, `brainReady=atlas`, poster/atlas загружены, размеры стабильны, `NeuralScene effective=full`, VHS/scroll/particle-select/heartbeat активны, `failed_requests=[]`, `page_errors=[]`; `admin_ui_r2_effect_fidelity_test.js`, `admin_ui_r2_live_fix_03_test.js`, `admin_ui_r2_round2_regressions_test.js` — OK.

## Тесты и проверки

- **Новая JS-регрессия:** `node tests/js/r05_perf_entry_test.js` → `R05-PERF-ENTRY-OK` (shell/CSP/theme/deferred modules, суммарные состояния, локальные ошибки, медленный full vs новая сводка, отмена != timeout, scope guard, очередь secondary, sync experience).
- **Новый Python:** `tests/test_r05_perf_entry.py` — 2 passed (fingerprinted deferred meta/CSS, early shell, disabled CSS, status markup, CSP/no-store).
- **Существующие backend:** `tests/test_r04_04_qrng_api.py`, `tests/test_r04_04_qrng_matrix.py`, `tests/test_admin_ui_r2_corrective.py`, `tests/test_admin_ui_r2_corrective_02.py` — в целевом прогоне 37 passed вместе с новыми/обновлёнными контрактами (`raw/python_targeted.txt`).
- **JS-набор:** 147 OK / 24 FAIL; все 24 падения воспроизводятся на базе `090e3257` без изменений (проверено на отдельном архиве base; список в `raw/js_tests.txt`), новых падений нет. Новый R05-тест входит в 147 OK.
- **Обновлённые старые контракты:** `tests/test_webapp_api.py` (defer/версия Telegram SDK), `tests/test_webapp_design_tokens_round1025.py` и `tests/test_menu.py` (фактическая Neural-тема Telegram chrome `#08090b/#121417`).
- **Статика:** `raw/syntax_checks.txt` — `node --check` 5/5, `py_compile`, `git diff --check`.

## Ограничения и остаточное

- **Нативный Telegram Android/Desktop/WebView, hardware GPU/touch и реальный 20-минутный цикл не проверялись** (в контейнере доступен только headless Chromium/SwiftShader); это должна закрыть live-приёмка R05-RELEASE или зафиксировать предметным блокером. Production не деплоился и не опрашивался; реальные production-данные/14.5 ГБ БД не использовались — сравнение выполнено на одинаковом синтетическом fixture; серверная изоляция summary подтверждается существующими R04-04 тестами и fixture `db_busy`.
- **Остаточная стоимость:** cold p90 упирается в загрузку/парсинг `app.js` и in-DOM компиляцию очень большого Vue-шаблона (~0.4–0.7 с main-thread long task); warm desktop summary p90 `1461` мс близок к 1500 мс. Для дальнейшего снижения потребуется вынос/предкомпиляция шаблона или разбиение `app.js`, что выходит за рамки локального PERF-изменения и сопряжено с большим риском для существующих контрактов/разметки.
- **Production-профиль summary/БД:** код `services/status_service.py` не менялся; использованы существующие R04-04 исправления и тесты; при реальном production-стенде возможны задержки вне контракта summary (общая очередь других сервисов), подлежащие live-проверке после деплоя.
- **Не запускались:** полный pytest-набор (запускались целевые/затронутые тесты), реальные Telegram Mini App, реальные звездные платежи/провайдеры.
