# ADMIN-UI-R2-CORRECTIVE-01 — evidence

**Кандидат (product):** `4114477a967cde330a547f82981a58509c384094` (ветка `feature/admin-ui-r2-corrective-01`).
**Verification/evidence commit:** `bbb7c88e13a140467f1be3860d1134faed0b313d`.
**Версия приложения:** `2.58.367` (release-метаданные поверх кандидата `473a718ad`; на момент проверок версия кода оставалась `2.58.366`, bump — шаг выпуска, поведение кода не менялось).
**Базовое сравнение (read-only, не изменялось):**
`/workspace/adminbot/evidence/review-source-inputs-admin-ui-r2-corrective/baseline/` (`baseline.md`, `raw/`, `shots/`).
**Безопасность данных:** только синтетический loopback-фикстур (`127.0.0.1:8895/8897`) с безопасными данными;
без production-входа, Telegram initData, ключей, переписок, HAR и приватных данных.

## 1. Среда и границы доказательства

- Linux x86_64 контейнер (WSL2 kernel 6.18.58.1), Node **v22.24.0**, Chromium **156.0.8078.129**
  (`/usr/bin/chromium`, headless, `--use-gl=swiftshader --enable-unsafe-swiftshader --disable-dev-shm-usage`).
- WebGL-путь в браузере — **SwiftShader software**, не аппаратный GPU; **реальный Telegram Desktop/WebView,
  мобильное устройство, production-host/сеть/провайдеры не проверялись**. Локальные тайминги — loopback
  фикстур на этой машине, не production-бенчмарк и не измерение FPS Telegram.
- Локальный фикстур (`scripts/fixture_server.py`) отдаёт `web/` из worktree и синтетические `/api/*`.
  `/api/status/summary` воспроизводит **реальную быструю проекцию** `StatusService.build_snapshot(quick=True)`:
  `uptime.buckets=[]`, `permsoc.pending=true`, глобальный `context`, тяжёлые секции `null`, кэшированные карточки
  LLM; `summary_http` и `status_http` задаются раздельно. В раунде-5 фикстур дополнен репрезентативными
  синтетическими строками для табличных экранов (key-history, lessons/stories, матрица доступов, магазинные
  голосования/история/заказы/таймеры, промпты, processes/runs/incidents/funnel) — только для проверки вёрстки
  и типографики; reviewer-фикстуры во входных каталогах не изменялись. Фикстур не является продуктом и в
  поставку не входит.
- Python: проектное окружение — `/home/node/.venvs/adminbot/bin/python` (Python 3.12 venv). В нём проходят
  `pytest` и рабочие контракты; системный `python3` без зависимостей проекта использовался только для
  `py_compile`/фикстура. Прогон критических наборов в venv: **360 passed** (`raw/round2_pytest_summary.json`):
  `tests/test_admin_ui_r2_corrective.py`, `tests/test_status_service.py`, `tests/test_webapp_status_control.py`,
  `tests/test_routes_contract_barriers.py`, `tests/test_webapp_design_tokens_round1025.py`,
  `tests/test_webapp_api.py`, `tests/test_webapp_hotfix6_round1025.py`. Ранее красные 8 тестов кандидата
  (strict `/api/status`, route manifest `/status/summary`, два legacy-контракта P02) теперь зелёные; устаревшие
  legacy-проверки обновлены на фактический контракт (фильтр `#lg-lens` — на изолированном стенде, Chart.js —
  ленивый self-host). Полный `pytest` всего репозитория в этом проходе не гонялся — честная граница.
- JS-контракты (`raw/round2_js_tests.json`): 17 затронутых тестов, 17/17 PASS — `admin_ui_r2_corrective_test.js`
  (включая пиксельную уникальность 64 кадров атласа), `admin_ui_r2_full_migration_test.js`, `round1025_design_tokens_test.js`,
  `round1025_hotfix6_lens_heartbeat_shell_test.js`, `evol032_health_glass_test.js`, `asap_ui02_status_ribbons_test.js`,
  `asap8_v63_w3_status_logs_test.js`, `round1025_f11_status_grid_test.js`, `round1025_f11_log_counts_test.js`,
  `m4b3_experience_feed_test.js`, `evol_glass_seam_test.js`, `glass_probe_test.js`, `glass_refraction_test.js`,
  `round1026_polygon_background_test.js`, `evol_w7_nav_test.js`, `cfg04_forms_contract_test.js`,
  `asap42_step2c2_layout_test.js`. Предсуществующий `routing_test.js` по-прежнему падает на старой проверке
  `providerGrouped` (то же поведение на базе); новый `TypeError` в `setTab` устранён.
- VHS-выход — WebGL2 canvas (`getContext('2d')` недоступен без потери контекста); пиксельное чтение через
  `readPixels` не выполнялось. Видимость слоёв доказана вычисленными стилями/атрибутами/скриншотами и
  endurance-пробой; это не заменяет визуальную приёмку Reviewer.

## 2. Итоговые показатели (локальный фикстур, раунд исправлений 1)

| Проверка | Базовый 2.58.366 / замечания раунда 1 | Кандидат (эта ветка) | Доказательство |
|---|---|---|---|
| P01/P02 запуск, splash, ready | `/web/shop` вызывал `tg.ready()` на splash; `aria-busy=false`/`data-vue-ready=1` ставились сразу после mount | 0 видимых `{{`/контролов; splash вне `#app`; `#app` `inert`/`aria-busy=true` до `_markAppReady`; `data-vue-ready` и `aria-busy=false` — только в `_markAppReady`; `/web/shop` и main: ровно 1 вызов `ready()` после `app-ready=true` и скрытого splash (задержка `/api/me` 0.8–1.2 c); `/web/shop` тоже `inert`/`aria-busy=true` до готовности | `raw/round2_checks.json` (`ready`, `mainReady`), `raw/p01_p02_probe.json`, `tests/js/admin_ui_r2_corrective_test.js` |
| P02 критический путь и графика | 27 blocking scripts, 7.5 MB до mount; поздняя графика блокировала? | 17 внешних скриптов: 16 с `defer` и 1 синхронный Telegram SDK (`telegram-web-app.js`); при задержке `canvas-ui.js`/`html2canvas`/атласа на 10 c: shell `app-ready` 1350 ms, навигация в «Модули» + поиск «саммар» работают при `canvasUI=false`, `capture=false`, `atlasReady=false`; после задержки все три `true`, на главной 4 enhanced-селекта; 0 ошибок | `raw/p02_graphics_delay10s.json`, `raw/launch_bench.json` |
| P02 кеш и контракты API | HTML `/web/shop.html?h=...` получал `immutable`; `/api/status` получил лишний ключ `projection`; `/api/status/summary` отсутствовал в manifest | HTML (`/web/`, `/web/index.html`, `/web/shop`, `/web/shop.html`) всегда `no-cache, no-store, must-revalidate`, даже с точным `h`; immutable только для точного `?h=` у `.js/.css`; приватные `/api/*` — `no-store`; `/api/status` сохраняет прежний строгий набор ключей, `projection` только в `/api/status/summary`; manifest 85 маршрутов включает `/status/summary`; 17/5 fingerprinted URL; auth 401, маскирование ключей администратор/модератор/пользователь проверено | `raw/round2_cache_edges.json`, `raw/round2_server_contracts.json`, `raw/round2_pytest_summary.json` |
| P03/P04 статус | summary затирал подтверждённые `random/experience/intents/permsoc/uptime.buckets/context`; hidden abort оставлял `statusPartial/statusDetailBusy`; 503/таймаут показывал «Загружаем состояние…»; stale красил красным «Статус недоступен»; 401 не останавливал poll | summary merge сохраняет все подтверждённые поля реальной быстрой формы при повторных refresh и полном 503 (heavy/288 buckets/PERMsoc/чат-context/LLM-health живы; ошибка деталей одна строка, без «ещё загружаются»); hidden abort снимает `detailBusy/refreshing/timer`, partial остаётся честным, возврат видимости перезапускает запросы и приводит к 503-ошибке деталей; 401 → `authLocked=true`, `statusTimer=false`; первый wait — один ASCII-индикатор (`.nc-wait .nc-ascii-recipe = 1`), нейтральная рамка, «Получаем состояние…» → 3 c «Ответ задерживается…»; summary timeout 7 c / full 20 c; 503 — причина + «Повторить», Models «Состояние моделей недоступно» без загрузки; stale (`status_stale`/возраст) → `warning`, «Данные устарели» + возраст, без красного «Статус недоступен» | `raw/round2_status.json`, `raw/round2_server_contracts.json`, `raw/p03_p04_status.json`, `tests/js/admin_ui_r2_full_migration_test.js` |
| P05/T02 скрытая/off-вкладка | hidden оставлял 2 RAF SFeed; off — 4 RAF (SFeed×2, heartbeat, cognitive map); SFeed двигал scrollTop | hidden: SFeed RAF 2→0, heartbeat off, cognitive off, scene off, `scrollTop` неподвижен; visible — возобновление всех; `quality=off`: все 4 RAF остановлены, `scrollTop` неподвижен; повторный вход в normal возобновляет; профиль `off` с загрузки — 0 RAF; сохранён один listener `visibilitychange` (SFeed синхронизируется из существующего обработчика) | `raw/round2_checks.json` (`raf`, `initialOff`), `raw/t01_t02_node.json`, `tests/js/round1025_design_tokens_test.js` |
| T01/T02 планировщик/Canvas2D | 0 рендеров на 60/90/120/144 Гц; 228 690/722 400 ячеек | Без изменений относительно проверенного кандидата: full 451 / light 241, первый кадр сразу, сброс долга, фаза сохраняется; адаптивная сетка 4 984 ячеек, буферы переиспользуются | `raw/t01_t02_node.json`, `tests/js/admin_ui_r2_corrective_test.js` |
| V01–V04 VHS/capture | мёртвые `.nc-vhs-btn` CSS; полные снимки shell/main; захват диалога падал на ancestor `[role=dialog]` | `.nc-vhs-btn` в DOM/CSS отсутствует (0 правил); старый `neural.vhs=0` игнорируется; постоянная база+движок 30 c покоя + 10 c мутаций; `snapshot` защищает цепочку предков локальной цели (заголовки внутри `modal-backdrop`/`[role=dialog]` захватываются, а не отклоняются), input/price отверстия сохраняются; off/reduced — статическая фактура | `raw/round2_checks.json`, `raw/vhs_endurance.json`, `raw/round2_d01_dialogs.json`, `tests/js/admin_ui_r2_corrective_test.js` |
| B01–B04 Prisma Brain | 64 кадра давали только 33 уникальных изображения (симметрия pitch cos(2φ)); 21.88 MiB при дублях | Генератор: `poseForFrame(i)` с `pitch=-2°+1.2°·cos(phase)`; декодирование всех 64 ячеек PNG подтверждает **64/64 пиксельно уникальных**, 0 соседних дублей, static = frame 0; 8×8 320×280, 2560×2240, 2 791 348 B; декодированный RGBA 22 937 600 B (21.88 MiB); без ствола, white>0.88 2.5%, midtones 48%; холодный шум 160×140 с мелким зерном, ограничен окном мозга; статический fallback при отключённом атласе; версия URL `v=7` | `raw/b03_atlas_analysis.json`, `evidence/scripts/b03_atlas_uniqueness.js`, `raw/effects_vhs_brain.json`, `raw/provenance.json`, `tests/js/admin_ui_r2_corrective_test.js` |
| D01/D02 переходы | memory/status record, shop editor не давали Decrypt; model-task drawer захватывал 1440×900; speech/workspace/oversight вкладки не имели локальной цели; pending snapshot не отменялся скроллом; затем раунд-2: memory/status `.modal-title` reveal отменялся/смещался анимацией входа `.sfeed-modal` | Локальные цели: memory/status record → `.modal-title`, shop editor → `.shop-modal__title`, model-task drawer → `.model-task-drawer__title` внутри панели, speech → `.speech-row`, workspace tab → `[data-workspace-stage]`, oversight tab → локальный блок; ни одного полноэкранного/1440×900 overlay; **раунд-3:** для анимированного локального контейнера overlay монтируется в его локальных координатах и наследует transform (`host`), плюс по-кадровое сопровождение `styleRectFor`; memory/status follow y-ход 11.3 px с max rect delta 0.1 px, lifetime 281–376 ms (номинал 280 ms + finish timer 320 ms), progress монотонен; pending scroll/input/focus/copy/route/resize/close отменяют без поздних масок; 20/50 быстрых переходов без утечек | `raw/round3_d01.json`, `shots/round3_d01_*_mid.png`, `raw/round2_d01_probe.json`, `raw/round2_d01_dialogs.json`, `raw/round2_d01_extra.json`, `tests/js/admin_ui_r2_corrective_test.js` |
| S01 Particle Scroll | снимок `.nc-main`; оседание 1450–2000 ms; дубли/призраки | Только локальный видимый блок (`.hub-card`/`.card.p-4`), логи/карта/графики/поля исключены; wheel/touch не перехватываются; смена направления/прыжок сбрасывают цель; один overlay одновременно; таймеры оседания уменьшены до 140+300=440 ms (nominal), в чистом прогоне к 550 ms 0 overlays/0 scrollItems, maxOverlays=1; дублей строк/заголовков нет | `raw/round2_s01_probe.json`, `raw/button_scroll_transitions.json` |
| U02/U05/U06/U08 | U02 узкий sparkline `scrollWidth 477 > clientWidth`; U05 повтор строки «Норма 2026-…» и разъехавшиеся заголовки/данные, растянутые селекты; U06 no-toggle терял причину; U08 padding 12 px, touch <44, шрифты 11 px; затем раунд-2: видимый текст <12 px в статусе/лентах/ASCII/кнопках, stale `.nc-problem` красный, heartbeat reason обрезан | U02: 320 px — 33 колонки/окно 12, `scrollWidth=clientWidth=246`, 390 px — 43/22/316, шрифт 12 px, без горизонтального скролла; U05: заголовки Бот/Сердцебиение/Сервер синхронизированы 48/48/48 px, данные стартуют на одной y=467 (1440) / y=927 (checks), heartbeat reason «нагрузка в норме 61%» полностью видим (259×14, `sw=cw`, `sh=ch`), фильтры графа 112/144 px, heat/log 128 px; U06: карточка «Напоминания» показывает «Не работает: нет провайдера», тумблера нет; U08: `.nc-page-frame` padding `40px 16px 22px` на 320/390, coarse touch min-height 44 (0 элементов <44), **раунд-3:** видимый минимум шрифта 12 px и 0 элементов <12 px на всех проверенных маршрутах/диалогах при 320/390/1440 (и в probe reviewer 320–1920), 0 overflow, stale `.nc-problem[data-state="warning"]` использует warning-рамку/фон/текст и восстанавливается; **раунд-4:** W12-токены подняты до 12 px, палитра (input 16, row title 14, meta/sub 13, group/key/scope/close 12) и `.module-master-note` 13 px; 0 узлов <12 px на 13 маршрутах (вкл. `#/modules/summary`), палитре (open/typed/empty), 4 диалогах и overlay (scope/select/pv-menu) при 1440/390/320, page/panel overflow 0; **раунд-5:** `thead th`/`.avail-list th` подняты с 11 до 12 px (key-history и все таблицы), grid-контейнер с широкой таблицей больше не расширяет `.nc-main` на 390/320, узкие колонки key-history перераспределены так что заголовки 12 px остаются в одну строку; 209 состояний на 1440/390/320 (все Oversight/Shop/Access/module tabs, память, промпты, логи, таблицы, `#/oversight?tab=models`): `below12Total=0`, `minFontPx=12`, overflow 0 | `raw/round3_ui.json`, `raw/round4_ui.json`, `raw/round5_ui.json`, `shots/round4_palette_*.png`, `shots/round4_modules_summary_*.png`, `shots/round5_oversight_models_*.png`, `shots/round3_ui_health_strip.png`, `shots/round3_ui_stale_warning.png`, `raw/round2_checks.json`, `raw/round2_ui_extra.json`, `raw/round2_ui_audit.json`, `raw/round2_ui_ai_memory_frames.json` |
| U01/U03/U04/U07 | U01 пустые строки; U03/U07 проходят; U04 12 рецептов | Сохранено: `valuesProgress` 1/3/0 строк без внешних пустых, 0% = 0%; 12 рецептов, 8 реально смонтированы, 4 условных честно не подключены; `unsupported_capability` → «Модель не поддерживает эту задачу», код в `data-health-code`/title; память/поиск/фильтр/запись без регрессий | `raw/u01_ascii_probe.json`, `raw/round2_ui_ai_memory_frames.json`, `shots/*.png` |

### 2.1. Раунд-3: устранение двух блокеров независимой проверки раунда-2

- **D01 — устойчивый локальный reveal в диалогах.** Источник дефекта: `.sfeed-modal` имеет
  enter-анимацию `sfeed-modal-in` (`translateY(8px) scale(.99)`, .22s), из-за которой
  `.modal-title` смещался на ~11 px; старый guard отменял overlay при сдвиге >2 px, а
  фиксированный overlay оставался на устаревшем rect. Исправление в
  `neural-scene.js`: overlay для цели внутри активного transformed/анимированного
  локального контейнера монтируется в этот контейнер (`host`) в его локальных координатах
  (`styleRectFor` учитывает transform-scale и border/padding), поэтому overlay наследует
  ту же анимацию между кадрами; дополнительно sweep по-кадрово сверяет/обновляет локальный
  rect и origin, а reveal ограничен 280 ms + finish timer 320 ms (в пределах 180–400 ms).
  `raw/round3_d01.json`: memory record — 323.5 ms, motion y 11.3 px, max rect delta 0.1 px;
  status record — 311.1 ms, y 11.3 px, delta 0.1 px; shop editor — 297.0 ms, delta 0.5 px,
  overlay не пересекает input/price/error (`overlapAny=false`); model-task drawer —
  369.7 ms, delta 0 px, локально внутри панели; speech — 357.7 ms, delta 0.22 px;
  workspace tab — 280.8 ms, delta 0.05 px; oversight tab — 304.2 ms, delta 0 px;
  modules route — 359.0 ms, delta 0.4 px; `fullScreen=false` во всех случаях; progress
  монотонен; copy/input/route/scroll/close/rapid-переходы оставляют 0 overlay и `owner=null`
  без устаревших масок. Mid-phase скриншоты: `shots/round3_d01_memory_mid.png`,
  `round3_d01_status_mid.png`, `round3_d01_shop_mid.png`, `round3_d01_model_mid.png`.
  Повторный прогон reviewer-скриптов `r2_d01_dialog_life.js`/`r2_d01.js` (копия в temp):
  memory 307.7 ms, status 344.3 ms, shop 336.9 ms, model 344.3 ms, rect-match true,
  `full=false`, 0 ошибок.
- **U08 — типографический порог ≥12 px.** Добавлены итоговые правила в
  `neural.css`: `Опрос Telegram`/small статуса, вертикальные `.nc-frame__title` («МОЗГ»),
  ASCII-скелетоны/рецепты и spinner (12 px), `ribbon-title`/`ribbon-empty__*`, бейджи/даты
  ленты, `.graph-search .btn-ghost` («Найти»/«Сбросить вид»), а также остальные видимые
  подписи плотных экранов (status/shop/speech/analytics/roles/prompts/memory/observer).
  `raw/round3_ui.json` (обновлён в раунде-4): `below12Total=0`, `minFontPx=12` на 13 маршрутах
  (вкл. `#/modules/summary`), палитре open/typed `мод` × 1440/390/320 и 4 диалогах;
  0 overflow (`doc/body/main=0`) на всех маршрутах; coarse touch 390:
  `minH=44`, `small=[]` на `/`, `/modules`, `/memory`; 12px-полоса heatmap получила
  внутренний min-width 480 px (скролл внутри `.viz-heat`, без page overflow).
  Повторный reviewer probe `r2_ui.js`: `typography.low=[]`, min 12 px на 320–1920,
  U06 attention card и U08 touch/overflow сохранены.
- **Non-blocking U05/P04.** Stale-состояние: `.nc-problem` получил
  `:data-state="neuralStatusState"` и warning-палитру (`border rgb(229,184,107)`,
  `background rgba(229,184,107,0.08)`, `color rgb(246,223,183)`), совпадает с рамкой/
  статус-строкой warning и восстанавливается в `ok` после снятия stale. Heartbeat inline
  reason: статус-строка перенесена на отдельную строку заголовка, все три заголовка
  синхронизированы (48 px), данные начинаются на одной высоте, reason «нагрузка в норме
  61%» показан целиком без ellipsis (`sw=cw=259`, `sh=ch=14`).
- **Регрессии/тесты.** `admin_ui_r2_corrective_test.js` расширен контрактами D01/U08/P04/U05;
  JS: 17/17 затронутых тестов PASS (включая `ADMIN-UI-R2-FULL-MIGRATION-OK`);
  Python venv: **360 passed**; обновлённые `round2_checks.js`, `round2_status.js`,
  `p02_graphics10.js` и reviewer `r2_ui.js`/`r2_d01*.js`/`r2_dialog_close.js`/
  `r2_status_smoke.js` — exit 0, 0 ошибок.

### 2.2. Раунд-4: устранение остаточного блокера U08 (`palette` + `#/modules/summary`)

- **Причина.** В `app.css` W12 объявлял `body { --w12-fs-micro:10px; --w12-fs-small:11px }` без
  neural-переопределения. Эти токены использовали `.palette-meta`, `.palette-group-title`,
  `.palette-row-sub`, `.palette-row-key` (порт в `body`, поэтому палитра не попадала в прежний обход
  маршрутов/диалогов) и `.module-master-note` на `#/modules/summary`. Reviewer раунда-3 закономерно
  нашёл 10–11 px в палитре (open/typed `мод`) и 11 px в примечании мастер-модуля.
- **Исправление.** В конец `web/static/neural/neural.css` добавлен раунд-4 блок U08:
  `html[data-neural-ui] body { --w12-fs-micro:12px; --w12-fs-small:12px; }` (поднимает все W12-токены),
  явная иерархия палитры — `.palette-input` 16 px, `.palette-row-title` 14 px, `.palette-meta` и
  `.palette-row-sub` 13 px, `.palette-group-title`/`.palette-row-key`/`.palette-scope`/`.palette-close` 12 px,
  `.palette-empty` 13 px, `.module-master-note` 13 px; также 12 px для остальных W12-подписей
  (`inspector-honest-note`, `inspector-not-sent`, `prompt-editor-meta`, `conn-check-meta`,
  `initiative-flag-group__note`, `initiative-flag-row__hint`, `fs-safe-overlay__label`) и legacy neural
  `.nc-select__label`/`.nc-select-menu__hint`/`.nc-scope__badge`/`.nc-cat-list em`/`.nc-readonly`/`.nc-field__state`.
  `palette-meta` получил `flex-wrap: wrap`/`overflow-wrap: anywhere` — на 320 px мета переносится на две строки
  без горизонтального overflow и без потери компактности/полноэкранного листа.
- **Доказательство (`raw/round4_ui.json`, `shots/round4_*=1440/390/320`).** Полный TreeWalker-аудит видимых
  текстовых узлов (с учётом overlay/portal, скрытых/sr-only исключений) на 1440/390/320:
  **13 маршрутов** (`#/`, `#/modules`, `#/modules/summary`, `#/memory`, `#/ai`, `#/ai/llm`, `#/ai/prompts`,
  `#/ai/speech`, `#/analytics`, `#/oversight`, `#/access`, `#/shop`, `#/permsoc`), **палитра** (open hint,
  typed `мод` — 20 строк/5 групп, пустой результат), **4 диалога** (memory record, status record,
  model-task drawer, shop editor) и **динамические overlay** (scope panel, enhanced select popup, pv menu) —
  `below12Total=0`, `minFontPx=12`; overflow `doc/body/main/root=0` везде. Палитра: input 16, title 14,
  meta/sub 13, group/key/scope/close 12 px; `Esc` закрывает, ArrowDown двигает курсор, при `мод` 20 строк;
  `round4_palette_{open,typed,empty}_{1440,390,320}.png`; `round4_modules_summary_{1440,390,320}.png`
  (`.module-master-note` 13 px, `overflowX=0`, высота/переносы без поломки); `round4_scope_panel_{390,320}.png`,
  `round4_select_popup_{390,320}.png`.
- **Пробники и регрессии.** `round3_ui.js` расширен маршрутом `#/modules/summary`, открытием/вводом
  `мод` в палитре на каждом 1440/390/320 и корректным исключением внутренних горизонтально-скроллируемых
  таб-полос из overflow-проверки (page/body/main overflow по-прежнему проверяется); повторный прогон
  `raw/round3_ui.json`: `minFontPx=12`, `below12Total=0`, palette open/typed `lowCount=0`, modules/summary
  `lowCount=0`, health strip 48 px / `61%` и stale warning/recovery сохранены. Новый
  `probes/round4_ui.js` — воспроизводимый полный прогон. `admin_ui_r2_corrective_test.js` дополнен
  контрактом U08 round-4 (W12-токены, палитра, module-master-note). JS: **17/17 PASS**; Python venv:
  **360 passed**; 0 ошибок в браузерных пробах.

### 2.3. Раунд-5: устранение остаточного блокера U08 (`thead th` 11px в Oversight → «Модели и расходы»)

- **Причина.** Глобальное правило `html[data-neural-ui] thead th { font: 500 11px/1.3 … }`
  (`web/static/neural/neural.css`, прежние строки 2268–2274) не было поднято ни одним из итоговых
  12px-блоков. На `#/oversight?tab=models` таблица истории доступности ключей (`table.avail-list`)
  показывала видимые заголовки `МОДУЛЬ`, `ПРОВАЙДЕР`, `МОДЕЛЬ`, `КОД`, `СТАТУС` размером 11 px на
  1440/390/320. Дополнительно широкий аудит табличных экранов с репрезентативными строками выявил:
  grid-контейнер `.col-span-full.grid` с таблицей в `overflow-x-auto` расширял `.nc-main` на 390/320
  (655/725 px у memory tables), а фиксированные узкие колонки `КОД`/`СТАТУС` key-history при 12 px
  переносили заголовки по одной букве на 320/390.
- **Исправление (`web/static/neural/neural.css`).** `thead th` поднят до `500 12px/1.3`;
  итоговый раунд-5 floor `thead th, .avail-list th { font-size: 12px; line-height: 1.3; }`;
  `.nc-frame__content > .grid { grid-auto-columns: minmax(0, 1fr); }` — широкая таблица скроллится
  внутри своего `overflow-x-auto`, а не растягивает страницу; для `.keys-avail .avail-list` на
  ≤760 px перераспределены ширины колонок (27/18/27/11/17%), на ≤479 px (скрытый «Провайдер»)
  — 27/34/14/25% и padding 4 px, чтобы 12px-заголовки оставались однострочными (20 px) на 390/320;
  на 1440 px базовые пропорции `app.css` не меняются. Typography-иерархия, палитра, modules/summary,
  D01, health/stale/touch не затронуты.
- **Доказательство (`raw/round5_ui.json`, `shots/round5_oversight_models_*.png`).** Новый широкий
  `probes/round5_ui.js` на 1440/390/320 прошёл **209 состояний**: 27 маршрутов (вкл.
  `#/oversight?tab=models`, `#/status/graph`, `#/how`, все доступные `#/modules/*`, `#/memory/rag`,
  `#/ai/prompts`, `#/access/roles`, `#/shop`, `#/permsoc`), все 7 вкладок Oversight через реальные
  элементы управления (desktop-таб-панель / mobile-dropdown) + подпредставления `learning`, `runs`,
  `incidents`, статус-логи с 3 реальными строками, таблицы памяти (2 урока, 2 истории), 3 вкладки
  Access + раскрытая матрица параметров (3 строки), библиотека/каталог/редактор промптов (3 промпта),
  7 вкладок управления магазином (голосования, история, заказы, таймеры — 2 строки), все вкладки
  workspace модулей. Итог: `minFontPx=12`, `below12Total=0`, `badOverflow=0` (doc/body/main
  overflow 0, элементов за viewport нет); видимые `thead th` — все 12 px на 1440/390/320
  (`МОДУЛЬ/ПРОВАЙДЕР/МОДЕЛЬ/КОД/СТАТУС` на 1440; `МОДУЛЬ/МОДЕЛЬ/КОД/СТАТУС` на 390/320),
  заголовки key-history однострочные 20 px, строки 2; lessons/stories и matrix-заголовки 12 px;
  скриншоты таблицы: `round5_oversight_models_{1440,390,320}.png` (прокручено к key-history),
  `round5_shop_admin_settings_390.png`. Для key-history на 320/390 использован чистый mount
  вкладки (как у пользователя): canvas графика 236×120 внутри карточки; синтетическое изменение
  viewport при скрытой вкладке давало probe-артефакт 300px canvas и в evidence не учитывается.
- **Пробники и регрессии.** `round3_ui.js` и `round4_ui.js` повторены на текущем кандидате
  (`raw/round3_ui.json`, `raw/round4_ui.json`): `minFontPx=12`, `below12Total=0`, overflow 0,
  палитра (open/typed/empty), modules/summary, 4 диалога, overlay, health strip 48 px / `61%`,
  stale warning/recovery и coarse-touch 44 px сохранены. `probes/round4_ui.js` дополнен маршрутом
  `#/oversight?tab=models`; `tests/js/admin_ui_r2_corrective_test.js` — контрактом round-5
  (`thead th`/`.avail-list th` 12 px и grid overflow guard). JS: **17/17 PASS**; Python venv:
  **360 passed** (34.29s); ошибок/console-ошибок в браузерных пробах 0.

### Замечания к локальным числам и §7

- `raw/launch_bench.json` — 10 запусков (5 cold + 5 warm, 1440×900 DPR1) в headless Chromium/SwiftShader:
  медианы cold: shell/splash 767 ms, summary 1017 ms, действие 1566 ms; warm: shell 642 ms, summary 884 ms,
  действие 1623 ms; худшие: cold shell 799 ms / summary 1062 ms, warm shell 876 ms / summary 1135 ms;
  0 ошибок, 0 `{{`. Warm-действие 1623 ms немного выше ориентира 1.5 c (+0.12 c) на локальном программном
  рендере; это не production/аппаратный замер. p95 по 5 входам не заявляется, HAR/сжатый сетевой профиль
  не снимались.
- S01: номинальный таймер оседания 440 ms (140 ms + 300 ms) укладывается в ориентир 250–500 ms; под сильной
  нагрузкой таймеры event loop могут задерживаться (наблюдалось максимум ~1.45 s при параллельном pytest),
  поэтому итог фиксируется по чистому прогону (`raw/round2_s01_probe.json`).
- B03: декодированный RGBA-буфер 64×320×280×4 = 22 937 600 B (21.88 MiB) — измеренный расход; он больше
  базовых 10.94 MiB из-за 64 уникальных кадров; статический fallback 48 144 B. Генератор/атлас/static
  пересобраны, URL версия `v=7`; повторная сборка побайтово совпадает.
- 120-секундный шов Thread light, 20–30-минутная утечка и 20–30-минутный FPS-профиль в реальном Telegram/GPU
  не снимались; проверены синтетический планировщик (600 тактов/10 c), 30 c покоя + 10 c мутаций VHS,
  50 смен маршрута, hidden/off RAF-инвентарь и Canvas2D fallback.
- `round2_d01_*.json` / `round2_s01_probe.json` получены повторным запуском независимого probe-набора
  (копия reviewer harness во временной папке) против кандидата и локального фикстура; `round2_checks.json`,
  `round2_status.json`, `p02_graphics_delay10s.json` — собственные воспроизводимые скрипты evidence.

## 3. Соответствие ID → код → тест

| ID | Основной файл/функция | Тест/артефакт | Остаточный риск/примечание |
|---|---|---|---|
| P01 | `web/index.html` (critical CSS, splash, `#app[inert]`), `web/shop.html` (`inert`/`aria-busy`/`data-vue-ready`), `web/app.js::_markAppReady`, `web/static/boot-watchdog.js`, `web/static/telegram-init.js::sendTelegramReady` | `raw/round2_checks.json`, `raw/p01_p02_probe.json`, `tests/js/admin_ui_r2_corrective_test.js` | реальный Telegram WebView не проверен |
| P02 | `web/index.html` (defer/lazy), `web/static/neural/neural-vendor.js::loadGraphics`, `web/app.js::_neuralStartGraphics/startCompactShop`, `web/app.py::CacheControlStaticFiles/_fingerprint_html/_render_*`, `web/shop.html` | `raw/round2_checks.json`, `raw/p02_graphics_delay10s.json`, `raw/round2_cache_edges.json`, `raw/round2_server_contracts.json`, `raw/round2_pytest_summary.json` | production proxy/gzip/WebView кеш не измерен; на проверенном кандидате version 2.58.366 (release 2.58.367 — bump метаданных) |
| P03 | `services/status_service.py::build_snapshot(quick=, use_cached=)`, `web/api/routes.py::get_status_summary`, `web/app.js::loadStatus/_abortStatusRequests/_applyStatusData/_mergeStatusLlm/_handleStatusError/lockAuth/onVisibilityChange` | `raw/round2_status.json`, `raw/round2_server_contracts.json`, `tests/js/admin_ui_r2_full_migration_test.js` | реальные провайдеры/серверная трасса на production не снимались |
| P04 | `web/app.js::neuralStatusFreshness/neuralStatusState/neuralStatusLabel/neuralStatusDetail/neuralProblemText`, `web/index.html` статус-состояния, `web/static/neural/neural.css` состояния рамки/селектов/типографики | `raw/round2_status.json`, `raw/round2_checks.json` | — |
| P05 | `web/static/neural/neural-console.js::processMutations`, `neural-scene.js` (локальные цели/reveal/scroll, `_drawVhsSignal`, `_onAnyScroll`), `neural-vendor.js::hasCapture/snapshot`, `web/app.js` SFeed/heartbeat/cognitive visibility/off | `raw/round2_checks.json`, `raw/round2_d01_*.json`, `raw/round2_s01_probe.json`, `tests/js/admin_ui_r2_corrective_test.js` | нет полного production main-thread trace/INP на реальном GPU |
| V01–V04 | `web/index.html` (удалены `.nc-vhs-btn`/`neuralVhs`), `web/app.js::_neuralLoadPrefs`, `neural-scene.js::_applyVhs/_refreshVhs/_disposeVhs/invalidateVhs`, `neural-vendor.js::snapshot`, `neural.css` `.nc-vhs*` | `raw/round2_checks.json`, `raw/vhs_endurance.json`, `raw/effects_vhs_brain.json` | WebGL readPixels не проверялся; визуальная оценка — скриншоты/Reviewer |
| T01–T03 | `neural-scene.js::_tick/_autoTune/_resetScheduler/_render2d`, `_onPointer` на `.app-shell` | `raw/t01_t02_node.json`, `tests/js/admin_ui_r2_corrective_test.js` | Thread шов 120 c на GPU/Telegram — на живую проверку |
| B01–B04 | `tools/neural_brain_render.mjs`, `web/static/neural/brain/prisma-atlas.png` (v7), `prisma-static.png`, `neural-scene.js::_drawBrain/_drawBrainNoise`, `neural.css .nc-brain` | `raw/b03_atlas_analysis.json`, `raw/effects_vhs_brain.json`, `raw/provenance.json`, `evidence/brain/*.png` | визуальная калибровка 1:1 на реальном дисплее — Reviewer |
| D01–D02 | `web/app.js::_neuralOnRoute/_neuralRevealTarget/openStatusRecord/openSpeechSection/openWorkspaceTab/oversightSetTab/setTab`, `neural-scene.js::reveal/_pickRevealElement/_cancelRevealTransitions/_cancelLocalTransitions/setSelectOpen` (host/local rect tracking + finish timer), `vendor/canvas-ui/src/DecryptRevealVanilla.ts::setReveal` | `raw/round3_d01.json`, `raw/round2_d01_probe.json`, `raw/round2_d01_dialogs.json`, `raw/round2_d01_extra.json`, `tests/js/admin_ui_r2_corrective_test.js` | реальное касание/клик-путь покрыт browser-пробой; production WebView — нет |
| S01 | `neural-scene.js::attachScroll/_scrollCandidates/_findScrollTarget/_armScrollSettle`, `vendor/canvas-ui/src/ParticleScrollVanilla.ts` (metrics/rowTarget/poke/invalidateSource), `neural-console.js` select/button | `raw/round2_s01_probe.json`, `raw/button_scroll_transitions.json` | направление/прыжок проверены синтетической прокруткой; реальное колесо/тач — Reviewer |
| S02 | `neural-console.js::enhanceSelects/NeuralSelect/spawnButtonBurst`, `vendor/canvas-ui/src/ParticleSelectVanilla.ts` (без замены движка), `neural.css` compact root widths | `raw/interactions.json`, `raw/select_touch.json`, `raw/round2_checks.json` | — |
| U01–U04 | `neural-ascii.js::trimBlankLines/valuesProgress/sparklineGeometry/sparkline`, `vendor/ascii-rest/src/pieces/sparkline.ts` (cols/labelWidth/valueWidth/rangeWidth), `neural-console.js::NeuralAscii`, `index.html` вызовы рецептов | `raw/u01_ascii_probe.json`, `raw/round2_ui_extra.json`, `raw/round2_checks.json`, `shots/status-clock-details-1440.png` | Kotlin/wave-text/radar/heartbeat осознанно не подключены (нет продуктовой задачи/данных, см. карту) |
| U05–U08 | `web/static/neural/neural.css` (каскад corrective, итоговый 12px floor, W12-токены/палитра/module-master-note раунда-4, `thead th`/`table`-заголовки и grid-overflow guard раунда-5, warning/health-строки), `web/index.html` шаблоны (`.nc-problem :data-state`), `web/app.js::healthLabel/healthTechnicalCode/moduleStateText/moduleFreshness/_neuralProgressOpts/_neuralSparkOpts/lockAuth` | `raw/round3_ui.json`, `raw/round4_ui.json`, `raw/round5_ui.json`, `raw/round2_checks.json`, `raw/round2_ui_audit.json`, `raw/round2_ui_extra.json`, `raw/round2_ui_ai_memory_frames.json`, `shots/round3_ui_*.png`, `shots/round4_*.png`, `shots/round5_oversight_models_*.png`, `shots/*.png` | визуальная приёмка на реальном Telegram/устройствах — Reviewer |

**Таймкоды исходной записи §0.1:** P01/P02 00:01–00:09,15; VHS V02 00:09,40–00:10,15; B01–B04
00:11–00:12; T01–T03/P03 00:12–00:32,80; S01/U05 00:33,30–00:50,40; P03/P04 00:51,07–00:59,80;
D01/D02 01:00,30–01:03,30; U06 01:03,30–01:08,90; U07 01:09,90–01:16. В этой поставке воспроизведены
механизмы и состояния по коду/фикстуру; сама запись Bandicam и production-видео не переснимались.

## 4. Происхождение и воспроизводимая сборка

- `original/**` upstream не изменялись; изменения только в адаптерах/минимальных патчах `src/` и пересобранных
  bundle. Детали, версии, лицензии, SHA256 и команды: `raw/provenance.json`.
- Минимальные патчи `src/`:
  - `canvas-ui/src/DecryptRevealVanilla.ts` — `setReveal` (явный локальный прогресс);
  - `canvas-ui/src/ParticleScrollVanilla.ts` — metrics/rowTarget/poke/invalidateSource;
  - `canvas-ui/src/ParticleSelectVanilla.ts` — существующий адаптер;
  - `ascii-rest/src/pieces/progress-bar.ts`, `digital-clock.ts`, `gauge.ts` — значения/ширина/локаль;
  - `ascii-rest/src/pieces/sparkline.ts` — явные `cols/labelWidth/valueWidth/rangeWidth` (по умолчанию
    исходные 72/10/7/5, компактный узкий режим без изменения алгоритма столбиков/оси).
- Пересборка и повторяемость (текущий кандидат):
  - `npx --no-install esbuild web/static/neural/vendor/canvas-ui/src/index.ts --bundle --format=iife --legal-comments=none --outfile=web/static/neural/vendor/canvas-ui.js`
  - `npx --no-install esbuild web/static/neural/vendor/ascii-rest/src/index.ts --bundle --format=iife --legal-comments=none --outfile=web/static/neural/vendor/ascii-rest.js`
  - `node tools/neural_brain_render.mjs` (64 уникальных пиксельных кадра 8×8, 2560×2240, static 320×280;
    frame0 white>0.88 2.5%, midtones 48%; `v=7`).
- Карта 12 рецептов ascii.rest:
  `spinners` — ожидание статуса/кнопок/модулей/палитры/логов/сервера; `skeleton` — AI/модули/палитра/карта/резерв;
  `progress-bar` — контекст/ресурсы главной (реальные значения, ноль=0%, внешние пустые строки удалены);
  `digital-clock` — раскрытие «Время проверки на часах» из реального `uptime.generated_at`;
  `scramble` — однократный проход даты проверки; `gauge` — фиксированное реальное значение CPU сервера;
  `sparkline` — история доступности ключей (адаптивное окно на узком экране); `not-found` — 404 первоисточника
  с «Повторить»/закрытием; `kotlin`/`wave-text`/`radar`/`heartbeat` осознанно не подключены (нет своего
  знака/продуктовой задачи/реальных пространственных контактов/BPM-серии; существующий ECG-canvas сохранён).

## 5. Индекс evidence (относительные ссылки)

- `raw/round3_d01.json` — раунд-3 D01: жизненный цикл/rect-match/progress local reveal в memory/status
  record, shop editor, model-task drawer, speech/workspace/oversight и modules route; отмены copy/input/
  route/scroll/close/rapid; mid-phase скриншоты `shots/round3_d01_*_mid.png`.
- `raw/round3_ui.json` — раунд-3/4 U08/U05/P04: typography floor ≥12 px (`below12Total=0`), overflow
  320/390/1440 по 13 маршрутам (вкл. `#/modules/summary`), палитре open/typed `мод` и диалогам,
  health strip 48 px и полный reason «61%», stale warning-цвета и recovery, coarse touch 44 px;
  скриншоты `shots/round3_ui_health_strip.png`, `round3_ui_stale_warning.png`.
- `raw/round4_ui.json` — раунд-4 U08 (повторён на кандидате раунда-5): полный видимый typography-аудит
  1440/390/320 по 14 маршрутам (вкл. `#/oversight?tab=models`), палитре (open hint / typed `мод` — группы,
  описания, ключи / пустой результат), 4 диалогам и динамическим overlay (scope panel, enhanced select
  popup, pv menu): `below12Total=0`, `minFontPx=12`, overflow 0;
  `shots/round4_palette_{open,typed,empty}_{1440,390,320}.png`, `round4_modules_summary_{1440,390,320}.png`,
  `round4_scope_panel_{390,320}.png`, `round4_select_popup_{390,320}.png`.
- `raw/round5_ui.json` — раунд-5 широкий U08-аудит таблиц/экранов: 209 состояний на 1440/390/320
  (27 маршрутов, все 7 Oversight вкладок через реальные контролы + learning/runs/incidents, логи,
  lessons/stories, Access roles+matrix, prompts library/catalog/editor, 7 shop admin вкладок,
  все доступные module workspace вкладки): `minFontPx=12`, `below12Total=0`, `badOverflow=0`,
  `thead th` key-history 12 px (5 колонок на 1440, 4 на 390/320), таблицы lessons/stories/matrix 12 px;
  `shots/round5_oversight_models_{1440,390,320}.png`, `round5_shop_admin_settings_390.png`.
- `raw/round2_checks.json` — boot/ready shop+main, aria-busy/data-vue-ready, health strip alignment, compact
  selects, narrow sparkline/padding/overflow, U06 reminder card, touch/typography, hidden/off/reduced RAF
  (обновлён на кандидате раунда-3).
- `raw/round2_status.json` — merge реальной быстрой формы + повторный full 503, hidden abort/resume, 503 error
  states, stale warning, 401 poll timer, first wait single indicator.
- `raw/round2_server_contracts.json`, `raw/round2_cache_edges.json` — `/api/status` vs `/api/status/summary`,
  быстрая проекция без probe, маскирование/ACL/401, HTML no-store и точный immutable JS/CSS, private API no-store.
- `raw/round2_pytest_summary.json` — venv `pytest` 360 passed и список ранее красных тестов; `raw/round2_js_tests.json`
  — 17/17 JS-контрактов.
- `raw/p02_graphics_delay10s.json` — 10 c задержка canvas-ui/html2canvas/атласа: shell+действия, затем atlasReady и
  4 enhanced-селекта.
- `raw/b03_atlas_analysis.json` — декодирование PNG: 64/64 уникальных кадров, 0 дублей/соседних повторов,
  размеры, decoded RGBA 21.88 MiB, static == frame 0.
- `raw/round2_d01_probe.json`, `raw/round2_d01_dialogs.json`, `raw/round2_d01_extra.json` — D01: memory/status
  record, shop editor, model-task drawer, speech, workspace/oversight tabs, pending scroll/input/route cancel,
  50 быстрых переходов.
- `raw/round2_s01_probe.json` — S01: локальные цели, исключение логов/карты/графика, settle, без дублей.
- `raw/round2_ui_audit.json`, `raw/round2_ui_extra.json`, `raw/round2_ui_ai_memory_frames.json` — U02/U05/U06/U08
  и U07 аудит/скриншоты-замеры на независимом фикстуре (копия harness).
- `raw/launch_bench.json` — 5 cold + 5 warm запусков, медианы/худшие, ресурсы; `raw/p01_p02_probe.json`,
  `raw/p03_p04_status.json`, `raw/effects_vhs_brain.json`, `raw/interactions.json`, `raw/button_scroll_transitions.json`,
  `raw/select_touch.json`, `raw/vhs_endurance.json`, `raw/gallery_views.json`, `raw/responsive_checks.json`,
  `raw/t01_t02_node.json`, `raw/u01_ascii_probe.json` — подтверждённые ранее механики без изменений
  (для атласа/кадра мозга актуальны `b03_atlas_analysis.json` и текущие `shots`/`brain/`).
- `raw/provenance.json` — SHA256 файлов, upstream, команды/повторяемость, среда, карта рецептов.
- Часть прежних `raw/*.json` (`interactions`, `gallery_views`, `p03_p04_status`, `effects_vhs_brain` до пересборки и т.п.)
  сохранена как история предыдущего прохода; актуальные факты этого раунда — `round2_*`, `p02_graphics_delay10s.json`,
  `b03_atlas_analysis.json`, пересобранные `effects_vhs_brain.json`/`launch_bench.json` и тесты.
- `shots/` — скриншоты 1440/390/320: главная, модули, память/запись, карта/логи/статус, редакторы, магазин,
  палитра, select-edge и др.; `brain/brain-frame-{00,16,32,48}.png` — превью нового атласа (64 уникальных кадра).
- `scripts/` — `fixture_server.py`, `probes/round3_d01.js`, `probes/round3_ui.js`, `probes/round4_ui.js`,
  `probes/round5_ui.js`, `probes/round2_checks.js`, `probes/round2_status.js`, `probes/p02_graphics10.js`,
  `scripts/b03_atlas_uniqueness.js`, а также существующие воспроизводимые пробы.

## 6. Как повторить основные проверки

```bash
cd <worktree>
node tests/js/admin_ui_r2_corrective_test.js           # ADMIN-UI-R2-CORRECTIVE-OK (вкл. 64 уникальных кадра)
node tests/js/admin_ui_r2_full_migration_test.js       # ADMIN-UI-R2-FULL-MIGRATION-OK
node tests/js/round1025_design_tokens_test.js \
  tests/js/round1025_hotfix6_lens_heartbeat_shell_test.js \
  tests/js/evol_glass_seam_test.js tests/js/glass_probe_test.js \
  tests/js/glass_refraction_test.js tests/js/round1026_polygon_background_test.js
node plans/features/admin-ui-r2-corrective-01/evidence/scripts/b03_atlas_uniqueness.js \
  > /tmp/opencode/b03.json
/home/node/.venvs/adminbot/bin/python -m py_compile web/app.py web/api/routes.py services/status_service.py
/home/node/.venvs/adminbot/bin/python -m pytest -q -p no:cacheprovider \
  tests/test_admin_ui_r2_corrective.py tests/test_status_service.py \
  tests/test_webapp_status_control.py tests/test_routes_contract_barriers.py \
  tests/test_webapp_design_tokens_round1025.py tests/test_webapp_api.py \
  tests/test_webapp_hotfix6_round1025.py
# локальный фикстур (временный, loopback):
FIXTURE_BASE=http://127.0.0.1:8895 python3 plans/features/admin-ui-r2-corrective-01/evidence/scripts/fixture_server.py --port 8895 &
FIXTURE_BASE=http://127.0.0.1:8895 NODE_PATH=/workspace/vanilla-dream/frontend/node_modules \
  node plans/features/admin-ui-r2-corrective-01/evidence/scripts/probes/round3_d01.js
FIXTURE_BASE=http://127.0.0.1:8895 NODE_PATH=/workspace/vanilla-dream/frontend/node_modules \
  node plans/features/admin-ui-r2-corrective-01/evidence/scripts/probes/round3_ui.js
FIXTURE_BASE=http://127.0.0.1:8895 NODE_PATH=/workspace/vanilla-dream/frontend/node_modules \
  node plans/features/admin-ui-r2-corrective-01/evidence/scripts/probes/round4_ui.js
FIXTURE_BASE=http://127.0.0.1:8895 NODE_PATH=/workspace/vanilla-dream/frontend/node_modules \
  node plans/features/admin-ui-r2-corrective-01/evidence/scripts/probes/round5_ui.js
FIXTURE_BASE=http://127.0.0.1:8895 NODE_PATH=/workspace/vanilla-dream/frontend/node_modules \
  node plans/features/admin-ui-r2-corrective-01/evidence/scripts/probes/round2_checks.js
FIXTURE_BASE=http://127.0.0.1:8895 NODE_PATH=/workspace/vanilla-dream/frontend/node_modules \
  node plans/features/admin-ui-r2-corrective-01/evidence/scripts/probes/round2_status.js
FIXTURE_BASE=http://127.0.0.1:8895 NODE_PATH=/workspace/vanilla-dream/frontend/node_modules \
  node plans/features/admin-ui-r2-corrective-01/evidence/scripts/probes/p02_graphics10.js
```

## 7. Неподтверждённые/остаточные пункты (честно)

1. **Реальный Telegram Desktop/WebView/Mini App, мобильный Telegram, аппаратный GPU, production VPS/прокси/сжатие**
   не проверялись; live-доставка, кеш при обновлении/откате на VPS, реальные провайдеры/`/api/status` тайминги
   и `wa.ready()` на реальном клиенте остаются на независимую live-приёмку/DevOps. Порядок `ready()` проверен
   на локальном стенде с подменённым Telegram WebApp SDK.
2. **Производственная приёмка §7.3** (полный пользовательский путь владельца, длительная 20–30-минутная сессия,
   120-секундный шов Thread, реальные страницы с плотными production-данными, запись Mini App до/после,
   реальные 320/360/390/430/768/1024/1280/1440/1920 + DPR2/3 + 200% zoom + split view в Telegram) не закрыта;
   локальные пробы покрывают заявленные механизмы и репрезентативные размеры на синтетическом фикстуре.
3. **Полный pytest всего репозитория** в этом проходе не запускался (время/шум CPU); 360 тестов затронутых
   критических наборов проходят в проектном venv. Предсуществующий JS `routing_test.js` остаётся красным на
   старой проверке, не связанной с этим изменением.
4. **Визуальная доводка U03/U08 и B01–B04** оценена по скриншотам 1440/390/320 и замерам; 1:1 сравнение с
   референсом Prisma/Thread и окончательная оценка контраста/типографики — за независимым Reviewer.
   Холодный шум мозга (160×140) стал мельче/зернистее; его субъективное соответствие референсу — на визуальную приёмку.
   D01-тайминги сняты в headless Chromium/SwiftShader (rAF там может идти редко, поэтому измеренные
   lifetime 281–376 ms и progress первого/последнего кадра зависят от частоты кадров; номинал reveal 280 ms
   и завершение по таймеру 320 ms); реальный Telegram/GPU-плавность — на живую проверку.
   U05-заголовки health-полосы стали 48 px вместо 30 px, чтобы heartbeat reason помещался целиком при
   шрифте ≥12 px; высота и начало данных у Бот/Сердцебиение/Сервер синхронизированы (проверено в
   `round3_ui.json` и `round2_checks.json`).
5. **Тайминги запуска/действий** — локальный loopback + SwiftShader; production-замеры и аппаратный профиль
   должны быть сняты отдельно; `raw/launch_bench.json` отражает локальный прогон и не является GPU-бенчмарком.
   S01 под сильной конкуренцией CPU может задерживать таймеры (номинал 440 ms).
6. **`/api/status/summary`** проверен на изолированном FastAPI TestClient с in-memory cache/role fakes, а также
   в браузерных пробах на loopback-фикстуре; реальный production FastAPI/TMA-стек и живые провайдеры — на DevOps/Reviewer.
