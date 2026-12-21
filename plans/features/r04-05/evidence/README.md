# R04-05 — Когнитивная карта и краткая сводка: диагностика и исправление

- База: `382df005505f8198b5255a1c8a0d6b2a32d0d422` (product = deployed 2.58.370
  `5916748721ed0b97a3010896b46de8d5be0dce48`, evidence-only delta).
- Ветка: `feature/r04-05-cognitive-map` (без bump версии, без deploy/force-push).
- Live production-приёмка: **NOT_VERIFIED** (кандидат не выкатывался; см.
  `POSTDEPLOY-R04-06.md`). Автоматический read-only SSH recon получил
  `Permission denied (publickey,password)`; по AGENTS §7 повторы не делались и
  работа продолжена на изолированном представительном объёме.

## Подтверждённая причина таймаута (измерения)

Изолированная синтетическая БД (без production-данных и переписки) со схемой
реального `DatabaseService`; замеры — реальные `build_cognitive_map`,
`graph_snapshot`, `memory_cognitive_map` и JSON-сериализация
(`benchmarks/*.json`, скрипты `scripts/bench_cogmap.py`, `scripts/bench_endpoint.py`).

Объём scale5: 100 000 узлов, 408 500 фактов (включая убеждения/парадигмы),
54 000 наблюдений, 29 000 циклов сна, 515 000 рёбер, файл 242.9 МБ.

| Что | До | После |
|---|---:|---:|
| `build_cognitive_map(global)` холодный/повторный, scale5 | 7525.9 / 7600.1 мс | 1726.6 / 1764.2 мс |
| `build_cognitive_map(chat -1001)` холодный/повторный, scale5 | 3798.2 / 3923.2 мс | 1345.4 / 1446.7 мс |
| `build_cognitive_map(global)` scale1 (103k рёбер) | 1355.2 / 1355.1 мс | 323.3 / 334.2 мс |
| `build_cognitive_map(chat)` scale1 | 794.7 / 825.7 мс | 282.0 / 261.4 мс |
| Реальный handler endpoint, cold/fresh false scale5 global | ≈7526 мс (кеша нет) | 2080.6 мс |
| Реальный handler endpoint, warm (тот же пользователь+область) | ≈7526 мс (кеша нет) | 0.02 мс |
| Реальный handler endpoint, cold/fresh false scale5 chat | ≈3798 мс (кеша нет) | 1627.8 мс |
| JSON сериализация ответа (491–557 КБ) | 2.2–2.8 мс | 2.2–2.7 мс |

Подтверждённые узкие места до исправления:
1. `DatabaseService.graph_snapshot`: SQL скоринга трижды проходил `edges`
   (два направления + отдельный `imp` CTE + join по `eid`); SQL окрестности
   заново строил CTE по ВСЕМ рёбрам и группировал все узлы ради 150 сидов.
   Дополнительно Python-цикл `_belief_name_participates` для многословных имён
   делал `phrase in padded` по belief-блобам ~1 МБ на каждый узел — секунды
   синхронной работы в event loop (scale5: из 7.53 с `build` 2.40 с SQL и
   ~5.1 с Python-цикл).
2. Повторный запрос не ускорялся: серверного кеша не было (cold ≈ warm).
   Масштаб 242.9 МБ давал 7.53 с только серверной сборки; с сериализацией,
   передачей и рендером клиент не укладывался в действующий бюджет 8000 мс
   (`COG_MAP_TIMEOUT_MS` не увеличивался — остался 8000).
3. Клиент запускал карту только в конце последовательной цепочки
   `loadCognition()` (8+ запросов статуса/памяти); в rendered-пробе запрос
   карты был **49-м** API-вызовом страницы (**7-м** после исправления, сразу
   после `/api/status/summary`). Полные детали `/api/status` конкурировали за
   внимание пользователя: счётчики журнала ждали их окончания.
4. Ошибка карты показывалась глобальным тостом (координаты тоста на 1440:
   `[1084,16,340,65]`, поверх шапки; на 390: `[34,16,340,65]`) и оставляла
   пустое полотно 414 px / 388 px. Уход со «Статуса» не отменял запрос:
   поздний 503 показывал тост уже на «Модулях». В `finally` старого запроса не
   было токена владельца (`reqSeq`), поэтому старый запрос мог снять
   `busy/loading` нового. Повтор не передавал `fresh=1` серверу.
5. При проверке фильтров найден воспроизводимый дефект `_cogApplyData`:
   `ds.clear(); ds.add(...)` синхронно эмитит `remove`; обработчик кадра
   (`_cogPaintFx` → `_cogApplyLodVisibility`) успевал `update`-нуть новые 139
   узлов до `add` → `duplicate id` → `renderer_failed` вместо фильтра. До:
   `renderer_failed`; после: `ready`, 139 узлов, 108 связей.

## Что изменено

- `services/database.py`: `graph_snapshot` — один JOIN `graph_facts` на
  направление в скоринге; окрестность/степень только от сидов и кандидатов по
  `idx_edges_source`/`idx_edges_target` (детерминированно, с `INDEXED BY`);
  многословные belief-совпадения через token-window set вместо поиска по
  giant-строке (семантика границ токенов сохранена; golden-эквивалентность
  узлов/рёбер/truncated подтверждена `benchmarks/graph_snapshot_equivalence.json`).
- `web/api/cognitive_map.py`: freshness-TTL 15 с кеш успешной проекции (не
  `degraded`), ключ (db identity, пользователь/права после `_require_global_admin`,
  chat_id), ограничение 16 записей, `fresh=1` обходит кеш и обновляет запись.
- `web/app.js`:
  - карта стартует сразу при входе в «Статус» и не привязана к цепочке
    `loadCognition`; polling/возврат из фона обновляют её отдельно;
  - уход со «Статуса» вызывает `_abortCognitionGraphLoad`: abort +
    инвалидация `reqSeq`; поздние успех/ошибка игнорируются; владение
    `busy/loading` привязано к `reqSeq`; `activeTab`-guard не грузит карту вне
    «Статуса»;
  - ошибка карты — без глобального тоста; `fresh=1` при повторе; один
    актуальный запрос при повторных кликах (single-flight);
  - `cogNoDataError`/`cog-state--error`: красная компактная строка с причиной и
    «Повторить», пустое полотно и неработающие фильтры/легенда скрываются;
  - сводка: `statusSummaryState` (`loading/success/partial/error`), счётчики
    журнала запускаются сразу после `/api/status/summary` (не ждут полный
    `/api/status`), ошибка счётчиков — локальная строка с retry, подписи
    различают «Ошибок с момента старта» и «Ошибки в журнале · за период журнала»;
  - `_cogApplyData`: upsert + удаление устаревших id вместо `clear()+add()`
    (устраняет `renderer_failed` при смене фильтра).
- `web/index.html`, `web/static/app.css`: разметка/стили состояний, скрытие
  пустого полотна (`error`) в embedded/fullscreen, компактная красная строка,
  маркеры `data-summary-state`, `data-log-counts-error/-retry`,
  `data-bot-errors-total`.
- Тесты: `tests/test_r04_05_cognitive_map.py`,
  `tests/js/admin_ui_r2_corrective_04_cogmap_test.js`; обновлены два старых
  контрактных теста, закреплявших глобальный тост карты
  (`admin_ui_r2_round2_regressions_test.js`, `evol_cmv_d_fullscreen_test.js`).

## Rendered-проба до/после

`scripts/probe_r0405.py` запускает реальный `web/` (baseline = архив
`382df0055`, candidate = рабочее дерево) через локальный fixture (`scripts/
fixture_server.py`) с payload, собранным реальным `build_cognitive_map` на
изолированной БД (`global`/`chat_-1001`/`chat_-1002`; fixture обновляет только
`generated_at` для свежести ответа). Отчёты: `before/report.json`,
`after/report.json`; скриншоты `before/shots`, `after/shots`.

| Проверка | До | После |
|---|---|---|
| Карта: индекс запроса / запросов до старта | 49 / 49 | 7 / 7 (сразу после summary) |
| Карта: готовность от app-ready (739 узлов, 557 КБ) | 1920.7 мс (старт 2787 мс) | 1085.2 мс (старт 485 мс) |
| Карта: fetch / render≈ | 29.2 мс / 460 мс | 74.6 мс / 1543 мс |
| Карта: успех/ошибка | ready, 739 узлов; canvas 414 px при ошибке | ready; при 503/500/timeout/offline canvas 0 px, hidden |
| Ошибка 503: тост / локальная строка / retry | тост `[1084,16,340,65]`; строка + Повторить; retry 1→2 | тоста нет; одна строка + Повторить; retry 1→2, ready |
| Таймаут 1440/390 | 9689.6/9816.5 мс; canvas 414/388; тост | 8755.8/8671.6 мс; canvas 0/0; тоста нет |
| 500 / offline | canvas 414/388; тост | canvas 0; тоста нет; offline retry → ready (1 новый запрос) |
| Уход на «Модули» с поздним 503 | тост на «Модулях», `cogLoadError` 503, запрос не aborted | тоста нет, `cogLoadError=null`, запрос aborted, active=modules |
| Сводка: частичный ответ (полный `/api/status` задержан 20 с) | счётчики «—» через 2.6 с после summary; retry счётчиков нет; ошибка не локализована | `partial`; «Ошибки в журнале 0 за период журнала» через 217.5 мс после summary; локальный retry счётчиков |
| Сводка: ошибка summary 503 → retry | карточка + Повторить | `error` + Повторить → `success` |
| Ошибка счётчиков журнала | «—», локального retry нет | «—», локальная строка `журнал недоступен (HTTP 503)` + Повторить → `success` |
| Поиск/omnibox | локальные 6 → серверные 1, выбор работает | так же |
| Фильтры типов | `renderer_failed` (0 canvas) | `ready`, 139 узлов, 108 связей |
| Полный экран | открыт/закрыт | открыт/закрыт |
| Быстрый повтор retry | 1 запрос, ready, тост остаётся | 1 запрос (`fresh=1`), ready, тоста нет |
| 20 циклов Status↔Modules | 2 map-запроса всего, без накопления | 2 map-запроса всего (cache reuse), busy/loading=false |
| Chat scope | ready, 739 узлов | ready, 739 узлов |
| 320/390/768/1024/1440 | overflowX=false (success/error/partial) | overflowX=false (success/error/partial) |

Примечание: браузерные тайминги зависят от общей нагрузки хоста (во время
прогонов параллельно работали другие R04-пробы); серверные замеры из
`benchmarks/*.json` являются детерминированным подтверждением бюджета, а
rendered-проба — подтверждением поведения UI, состояний и отсутствия
накопления. Скриншоты: `success_map_{320,390,768,1024,1440}.jpg`,
`error503_map_*.jpg`, `partial_summary_*.jpg`, плюс
`timeout1440_map.jpg`, `timeout390_map.jpg`, `offline390_map.jpg`,
`summary_error_390.jpg`, `log_counts_error_1024.jpg`,
`leave_modules_no_toast.jpg`.

## Follow-up: live 2.58.371 — production-профиль и стартовая core-детализация

Live-проверка развёрнутой 2.58.371 (`cc53e3ebc222`, release/2.58.371-r04)
зафиксировала: global warm 2478 мс / UI 4982 мс, chat aborted на 8000.3 мс,
возврат global 8011 мс, прямой `?fresh=1` > 30323 мс; payload 1 611 863 Б,
770 узлов / 2400 рёбер. По разрешению владельца выполнен **read-only** профиль
production через SSH alias `vanilla-dream-vps` (без записи, секретов и текста
чатов; только counts/timings/планы/хеши; production chat id передаётся через
env и в raw не сохраняется): `scripts/profile_production_readonly.py`,
`benchmarks/production_before.json`, `benchmarks/production_after.json`,
`benchmarks/production_full_equivalence.json`,
`scripts/reproduce_full_equivalence.py` (same-time сравнение base/current на
read-only БД).

Production-объём: БД 14.5 ГБ, `user_version=65`, WAL; 50 888 узлов, 111 565
рёбер, 71 982 `graph_facts`, 808 наблюдений, 4 645 снов, 4 887 community-build.
Измерения текущего кода на БД (mode=ro, без конкуренции) показывают, что сама
сборка быстрая: global full cold/warm 484.7/485.4 мс (JSON ≈10 мс,
1 739 568 Б, 770/2400), chat 5.6/3.3 мс (136 833 Б, 155/6); fresh endpoint
472.9 мс global / 5.0 мс chat, warm из 15-с кеша 0.01/0.0 мс. В live-момент
2.58.371 падение совпало с production-wide stall общего DB/event-loop
(в read-only наблюдении 20.12 виделись stall-соседи shop-vote/vision/
goodmorning/nostalgia; эти конкретные journal-строки не архивированы в ветке —
воспроизводимая часть доказательства это uncontended production JSON ниже и
live-371 отчёт): карта ждала общую очередь `DatabaseService` и большой
payload/рендер. Query plans сохранены в `production_before.json`/`after.json`
(global score: два SCAN edges + join graph_facts PK; chat использует
`idx_edges_chat_weight`).

Что изменено в follow-up:
- `web/api/cognitive_map.py`: сборка карты идёт через отдельное **read-only**
  SQLite-соединение (`mode=ro`, WAL-читатель; для `:memory:`/стабов возврат
  исходной БД), single-flight по ключу запроса (параллельные одинаковые
  запросы ждут одну сборку), ключ 15-с кеша включает detail; при ошибке
  изолированного соединения — штатный fallback. Добавлен аддитивный
  `detail=core`: полная проекция всегда собирается с каноническими
  seed/caps/семантикой, затем core выводится **строгим подмножеством** уже
  выбранных/упорядоченных узлов и рёбер (60 на класс, ≤420 узлов, ≤900 рёбер,
  entity — префикс полного snapshot); «Показать больше» только добавляет,
  ничего не удаляет. Totals/truncated/`full_available` честные, в том числе
  на малом synthetic graph. `detail=full` (по умолчанию) сохраняет прежний
  контракт ключей и семантику: same-time read-only SHA base/current совпал для
  global (`42a395c8…`) и chat (`43f85cc2…`); прежний chat-хеш `e3713802…`
  отличался из-за изменения live-данных между замерами, поэтому скрипт
  сравнивает base/current в одном прогоне.
- `web/app.js`, `web/index.html`: стартовый запрос `detail=core`; честная
  пометка «основная часть карты» (`data-cog-core-map`, не пересекается с
  запрещённым старым `data-cog-detail`) и кнопка «Показать больше» (embedded
  и fullscreen) запрашивают `detail=full`; клиентский кеш/возврат учитывает
  detail, смена чата сбрасывает к core; поиск/фильтры/полный экран/ошибки
  сохранены.
- Production read-only после изменений: global core 766 416 Б / 410 узлов /
  900 рёбер (на 55.9 % меньше полного payload), build 502.2 мс (JSON 3.7 мс;
  внутри та же полная сборка + честный префикс); chat core 58 734 Б / 65/6,
  build 3.2 мс; fresh endpoint global core 560.0 мс, full 502.8 мс; warm
  0.01 мс; полная сборка/хеш не изменились.

Rendered-проба на независимой синтетической БД production-объёма (50 888
узлов / 111 565 рёбер / 71 982 факта; не production-данные):
`scripts/build_production_like_payloads.py`, отчёт
`production_like_after/report.json`, сырой subset-инвариант
`benchmarks/production_like_subset.json`, скриншоты `success_core_1440.jpg`,
`success_core_390.jpg`. Subset-инвариант: global core 420/900 ⊂ full 800/2400
(было 4 узла/33 ребра вне full), chat -1002 420/900 ⊂ 800/2400, chat -1001
65/6 ⊂ 155/6; missing nodes/edges = 0/0, counters/totals равны, `all_subset_ok:
true`, load-more только добавляет. Initial core (420/900, 572 КБ ответа) готов
через 2 186 мс от старта навигации (964 мс после app-ready), full 1.25 МБ
fixture; клик «Показать больше» → full 800/2400 ready за 543.7 мс, ровно 2
map-запроса (`detail=core`, затем `detail=full`); все 15 сценариев `ok`
(включая slow_status и vis_failure), overflowX=false на 320/390/768/1024/1440,
поиск/фильтры/fullscreen работают.

## Live 2.58.373 fix — ранний fingerprint preload vis-network

Независимая live-проверка production 2.58.373 (`090e3257d`, official Telegram
Web K Mini App) показала: cold Status→map core ready **14.2–20.1 с** на 4
холодных загрузках и 2 timing-пробах (`17740/14758/17744/20125/17617/17758 мс`)
при том, что сам map API отвечал `0.33–1.9 с`, запросов `detail=core` было
ровно 1, subset `0` missing. Причина: ленивый **unversioned/no-store**
`/static/vendor/vis-network/vis-network.min.js` запрашивался через ~4.4–4.8 с
после старта полного `/api/status` (~3.9 с, ~20 с timeout/failure), и его ответ
задерживался на **12–19 с**; прямой fetch позже — 556 мс. Это отчёт
`validation.md` в live-373 (root evidence, не изменялся); R04-05 данные/UX
(1 core/full, subset 0 missing, search/filter/fullscreen, warm/chat) проходили.

Исправление:
- `web/index.html`: в `<head>` до CSS/app.js добавлен
  `<link rel="preload" as="script"
  href="/static/vendor/vis-network/vis-network.min.js?v=__APP_VERSION__"
  data-cog-vis-preload>`. Браузер начинает fetch на этапе разбора HTML (до
  app.js и полного `/api/status`); preload не блокирует boot (в отличие от
  defer-скрипта). Существующий `_fingerprint_html` превращает URL в
  `?v=<APP_VERSION>&h=<12hex>`; `CacheControlStaticFiles` отдаёт его
  `public, max-age=31536000, immutable`, без h/неверный h — `no-store`.
  Внешних CDN нет, CSP остаётся `script-src 'self'`.
- `web/app.js` (`ensureVisNetwork`): ленивое подключение `<script>` берёт
  **тот же href** из preload-link (версия+hash, без дубля/нового URL),
  повторные вызовы переиспользуют `_visPromise`; fallback остаётся self-host
  путём. При ошибке загрузки vis честно `renderer_failed`/`cognitionMapVisMissing`
  без canvas и с видимым сообщением «визуализация недоступна — данные и
  счётчики сохранены», без фиктивной карты.
- Тесты: `test_admin_ui_r2_corrective.py::test_vis_network_preloaded_versioned_and_immutable`
  (preload до app.js, hash, immutable/no-store), JS
  `admin_ui_r2_corrective_04_cogmap_test.js` (reuse preload href + promise,
  onerror=false), новый `tests/test_r04_05_vis_preload_live.py` — реальный
  Chromium: fixture задерживает полный `/api/status` на 20 с и vis-ответ на
  15 с, если он запрошен уже после старта full status; карта должна быть
  ready ≤8000 мс, vis preload versioned+h и стартует до full status; отдельный
  сценарий vis_http=500 → `renderer_failed`, canvas 0, видимый текст. Оба
  теста проходят.

Локальная production-like before/after (одинаковый fixture-window, независимая
синтетическая БД 50 888 узлов/111 565 рёбер; `live373_fix/{before,after}/report.json`,
`live373_fix/summary.json`, скриншоты `slow_status_cold_1440.jpg`,
`vis_failure_1440.jpg`):
- до (baseline web из `git archive e2127d5… web`): vis запрошен **после** старта full status
  (`status_already_started=true`), unversioned URL, серверная задержка 15 с →
  map ready timeout >9000 мс, state `not_loaded`, canvas 0 (при данных 420/900);
- после: preload versioned+h стартует ~49–60 мс (до full status), ответ
  ~10–43 мс, map core ready **2 292 мс** (fixture) / **3 398 мс** (live373_fix),
  state `ready`, 420/900, ровно 1 `detail=core`; full Show More 543.7 мс;
  vis failure → `renderer_failed`, canvas 0, сообщение видно.
- initial boot/perf не ухудшился: `production_like_after` success `app_ready
  1 222 мс` (предыдущий e2127-прогон 1 399 мс на том же стенде, разброс хоста),
  map ready 2 186 мс (ранее 2 879 мс), все 15 сценариев `ok`, overflowX=false
  на 320–1440, поиск/фильтры/fullscreen/ошибки/leave/20 cycles сохранены.
- Live production after этого кандидата остаётся **NOT_VERIFIED** до деплоя
  и R04-06; полная latency `/api/status` — отдельный предмет R05-PERF.

## Проверки (актуальный кандидат)

- Python: `tests/test_r04_05_cognitive_map.py` — 10 passed (core/full,
  production-like subset invariant для global и chat -1002, single-flight,
  read-only изолированное соединение).
  `tests/test_r04_05_vis_preload_live.py` — 2 passed (реальный Chromium:
  preload/hash/immutable, map ready при задержанном full status, vis failure).
  Группа `tests/test_r04_05_cognitive_map.py tests/test_r04_05_vis_preload_live.py
  tests/test_admin_ui_r2_corrective.py tests/test_admin_ui_r2_corrective_02.py
  tests/test_webapp_round1013_f5_ui.py tests/test_evol_cog_map_api.py
  tests/test_mem08_search_read_model.py tests/test_webapp_round1015_graph.py
  tests/test_smoke_round1016_graph.py` — 130 passed.
  `tests/test_graph_scoring_round1018.py` — 19 passed / 1 pre-existing failed
  (`test_memorize_writes_fact_id_on_edge`: TypeError `role` в старом моке,
  воспроизводится на базе).
  `tests/test_evol_cog_map_widget.py` — 34 passed / 7 pre-existing failed
  (устаревшие строковые проверки старой разметки; тот же набор на базе;
  `test_card_is_one_shared_layer` проходит после переименования маркера).
- JS: `admin_ui_r2_corrective_04_cogmap_test.js` (новый),
  `admin_ui_r2_round2_regressions_test.js`, `evol_cmv_d_fullscreen_test.js`,
  `admin_ui_r2_full_migration_test.js`, `admin_ui_r2_corrective_03_test.js`,
  `round1025_f11_log_counts_test.js`, `admin_ui_r2_effect_fidelity_test.js`,
  `evol_cognitive_map_test.js`, `evol_cog_visual_test.js`,
  `evol_cog_map_card_focus_test.js`, `admin_ui_r2_live_fix_03_test.js`,
  `round1025_f11_status_grid_test.js`, `asap_ui02_status_ribbons_test.js` — OK.
  Предсуществующий `evol_cog_scene_test.js` падает на отсутствующем в моке
  `_prefersReducedMotion` (тот же вызов есть в базовом app.js).
- `git diff --check` — чисто. Временные scratch-БД/материалы вне репозитория.

## Остаточные риски / live

- Production-профиль выполнен read-only на БД production без деплоя
  кандидата; фактический deployed-замер после выката (включая vis preload
  cache headers и cold map ≤8 с при медленном full status) и Telegram
  Android/Desktop остаются NOT_VERIFIED до деплоя; чек-лист и read-only
  HTTP-скрипт (full+core, warm/cold, <8000 мс, preload/hash/immutable) — в
  `POSTDEPLOY-R04-06.md` и `scripts/postdeploy_r0405_http_check.py`.
  Полная latency `/api/status` (до ~60 с) не входит в этот фикс и относится к
  R05-PERF.
- TTL кеша 15 с означает возможную задержку отражения самых свежих изменений
  памяти до 15 с (в пределах клиентского 30-секундного кеша и `fresh=1` на
  ручном повторе); отдельной сложной инвалидации не вводилось.
- `graph_snapshot` использует `INDEXED BY idx_edges_source/idx_edges_target`,
  которые создаются базовой схемой `_SCHEMA_SQL`; на production-БД после
  деплоя подтвердить их наличие/план запроса read-only (входит в R04-06).
