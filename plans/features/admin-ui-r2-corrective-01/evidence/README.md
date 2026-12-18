# ADMIN-UI-R2-CORRECTIVE-01 — evidence

**Кандидат (product):** `2b0cadb51c3c73f9940207478d1e91f5e736f5fd` (ветка `feature/admin-ui-r2-corrective-01`).
**Verification/evidence commit:** `65d1275d4d79c0795feeb9fc8ec123dc183fc4c5` (этот README, probes и `tests/test_admin_ui_r2_corrective.py`); последующие правки evidence — отдельными коммитами.
**Версия приложения:** `2.58.366` (номер версии не менялся; кандидат идентифицируется SHA; bump — шаг выпуска).
**Базовое сравнение (read-only, не изменялось):**
`/workspace/adminbot/evidence/review-source-inputs-admin-ui-r2-corrective/baseline/` (`baseline.md`, `raw/`, `shots/`).
**Безопасность данных:** только синтетический loopback-фикстур `http://127.0.0.1:8895` с безопасными данными;
без production-входа, Telegram initData, ключей, переписок, HAR и приватных данных.

## 1. Среда и границы доказательства

- Linux x86_64 контейнер (WSL2 kernel 6.18.58.1), Node **v22.24.0**, Chromium **156.0.8078.129**
  (`/usr/bin/chromium`, headless, `--use-gl=swiftshader --enable-unsafe-swiftshader`).
- WebGL-путь в браузере — **SwiftShader software**, не аппаратный GPU; **реальный Telegram Desktop/WebView,
  мобильное устройство, production-host/сеть/провайдеры не проверялись**. Локальные тайминги — loopback
  фикстур на этой машине, не production-бенчмарк и не измерение FPS Telegram.
- Локальный фикстур (`scripts/fixture_server.py`) отдаёт `web/` из worktree и синтетические `/api/*`;
  добавлена только тестовая точка `/api/status/summary` и синтетическая лента `dossier_feed` для плотного
  экрана «Память». Фикстур не является продуктом и в поставку не входит.
- Python: системный `python3` не имел зависимостей; для проверки `web.app` и `StatusService` использованы
  минимальные изолированные зависимости в `/home/node/.local/opencode-pydeps` (вне репозитория).
  `python3 -m py_compile` проходит для `web/app.py`, `web/api/routes.py`, `services/status_service.py`.
  Полный `pytest` в контейнере не собирается из-за локальной несовместимости `aiogram`/`pydantic` под
  Python 3.11.2 (не продуктовый код); `tests/test_admin_ui_r2_corrective.py` проверен прямым вызовом
  функций (fingerprint, cache headers, quick summary — PASS). Это остаётся для штатного окружения CI/Reviewer.
- VHS-выход — WebGL2 canvas (`getContext('2d')` недоступен без потери контекста); пиксельное чтение через
  `readPixels` не выполнялось. Видимость слоёв доказана вычисленными стилями/атрибутами/скриншотами и
  endurance-пробой; это не заменяет визуальную приёмку Reviewer.

## 2. Итоговые показатели (локальный фикстур)

| Проверка | Базовый 2.58.366 (`baseline.md`) | Кандидат (эта ветка) | Доказательство |
|---|---|---|---|
| P01 сырой Vue-шаблон | `#app` display:block до mount, 82 `{{`, видимые модалки/контролы | 0 видимых `{{`, 0 видимых контролов до mount; splash вне `#app`, `#app` inert/none; Tab не входит в `#app` | `raw/p01_p02_probe.json`, `raw/interactions.json`, `raw/launch_bench.json` |
| P01 отказ app.js | сырой shell, без причины/повтора | «Не удалось загрузить основной файл админки…» + «Повторить»; 0 `{{` | `raw/p01_p02_probe.json` |
| P01 задержки app.js/Vue/CSS по 3 c | raw template / пустой экран | 0 `{{`, splash «Открываем админку…» до готовности; ошибок нет | `raw/p01_p02_probe.json` |
| P02 критический путь | 27 blocking scripts, 7 529 152 B HTML+JS+CSS, splash скрыт ~2.56 c | shell готов median **778 ms** cold / **648 ms** warm; splash скрыт 778/648; summary 992/888; первое действие (Модули+поиск) 1550/1667 ms; 0 `{{`; 0 ошибок | `raw/launch_bench.json` (5 cold + 5 warm, 1440×900 DPR1) |
| P02 графика позже | сцена/атлас/захваты до auth/status | при задержке canvas-ui/html2canvas/atlas на 10 c: shell 813 ms, карточки и поиск работают, затем графика подключается | `raw/p02_graphics_delay10s.json`, `raw/p01_p02_probe.json` |
| P02 кеш | все JS/CSS/HTML `no-store`; fingerprint отсутствует | HTML/JS/CSS без точного `h` — `no-cache, no-store, must-revalidate`; с точным `?v=…&h=<sha12>` — `public, max-age=31536000, immutable`; 17 hash URL в index, 4 в shop; HTML остаётся no-store; `CacheControlStaticFiles` + `/static/app.css` | `tests/test_admin_ui_r2_corrective.py` (PASS direct), `raw/provenance.json` |
| P03/P04 статус | 4 параллельных `/api/status`, красная рамка и «неизвестно/недоступен» на ожидании, нет таймаута/повтора | summary и full раздельно; 503 даёт «Статус недоступен», причину, «Повторить»; ожидание нейтрально: «Получаем состояние…» → через 3 c «Ответ задерживается» → таймаут summary 7 c; полный таймаут 20 c; один in-flight chain; hidden/leave/scope/auth отменяют и игнорируют поздние ответы | `raw/p03_p04_status.json`, `raw/interactions.json` |
| T01 планировщик | 0 рендеров за 10 c на 60/90/120/144 Гц | full **451**, light **241** на 60/90/120/144 Гц; 600 uniform → 450/240; 30 Гц → доступная частота; первый кадр сразу; пауза сбрасывает долг; фаза `sceneTime` сохраняется | `raw/t01_t02_node.json`, `raw/contracts_test.log` |
| T02 Canvas2D fallback | 228 690 ячеек, 720–757 ms/кадр (1440); 722 400, 2280–2295 ms (2560) | адаптивная сетка/буферы; 1440: 34.5→22.5→18→12.3→12.2 ms (13 950→4 984 ячеек); 2560: 26.2→19.7 ms; переиспользование буферов | `raw/t01_t02_node.json` |
| V01–V04 VHS | 2 кнопки VHS, `neural.vhs=0` отключает, слой исчезает при invalidate/мутациях; полные снимки shell/main | 0 кнопок; старый `neural.vhs=0` игнорируется/чистится; база + VHS-движок видимы 30 c покоя + 10 c DOM-мутаций каждые 150 ms; 0 снимков в покое/мутациях; маршрут даёт 1 локальный снимок; off/reduced — статическая база (opacity .78), анимации `none`, output удалён | `raw/vhs_endurance.json`, `raw/effects_vhs_brain.json`, `raw/interactions.json` |
| V04 захват | менял live style/link, захватывал shell | `onclone`-изоляция, без мутации `<head>`/`<link>`; input/price alpha 0; локальные цели (`DIV.hub-card`, `DIV.card.p-4`, заголовки); нет `.nc-main`/`.app-shell`/toolbar среди snapshot-целей | `raw/effects_vhs_brain.json`, `raw/button_scroll_transitions.json` |
| B01–B04 мозг | 32 кадра, 2560×1120, ствол-трубка, 18.2–18.5% пересвета, тёмный фон, 11.47 MiB RGBA | 64 уникальных кадра 8×8, 2560×2240, static 320×280 (47.1 KiB); без ствола; white>0.88 = 2.5%, midtones 48%; локальный холодный шум (80×70, range 114), статический fallback при отключённом атласе (22 611 px); 64 фазы без повторов, один цикл за 8 c; атлас 2716 KiB | `raw/effects_vhs_brain.json`, `raw/provenance.json`, `shots/home-1440.png`, `shots/home-390.png` |
| D01/D02 переходы | фиксированная копия + синтетические pointermove; цель — hero/toolbar | `setReveal(progress,x,y,maxRadius)` в исходном адаптере, без synthetic pointermove; цель «Модули» — `H2.module-group-title` (1140×18, y=224), toolbar (y=120..208) не перекрыт; 50 быстрых и 50 размеренных смен: maxActive=1, после остановки 0 overlays, 0 decrypt/scroll/reveal ссылок, canvases=4; ввод отменяет маску; диалог, закрытый в середине, не оставляет слой | `raw/interactions.json`, `raw/button_scroll_transitions.json`, `raw/effects_vhs_brain.json` |
| S01 Scroll | снимок `.nc-main` 1216×814, дубли заголовков/логов | только видимый локальный блок (`DIV.hub-card`/`DIV.card.p-4`); в области логов 0 overlays/0 снимков; wheel не preventDefault; смена направления/прыжок очищаются; один overlay одновременно; input focus отменяет; после остановки 0 overlays/scrollItems | `raw/button_scroll_transitions.json`, `raw/interactions.json`, `raw/effects_vhs_brain.json` |
| S02 Select/кнопки | одна копия? сложные списки не проверены | нативный log-select (7 опций): Enter/стрелки/выбор WARNING, ровно 1 `change`, 1 запрос логов; Escape, Tab/Shift+Tab, disabled не выбирается, скрытая native копия одна; группы/длинный текст/у края/вне окна/typeahead `mist`→Mistral; touch tap 390 px → WARNING; popup в viewport; кнопка Refresh: импульс 1 на pointerdown/клавиатуру, исчезает, действие 1 раз; обычные кнопки не дублируют API | `raw/interactions.json`, `raw/button_scroll_transitions.json`, `raw/select_touch.json` |
| U01–U04 ASCII | progress 11 строк, 5+5/4+4 пустых; 9 строк sparkline с 3+3 | 1/3/0 показателей: 1/3 строка, 0 внешних пустых; ноль = 0%; кириллица и узкая ширина 32 сохраняют значение; 12 рецептов подключены к реальным точкам/данным (карта ниже), статический режим отключает анимации; gauge/clock на точных значениях | `raw/u01_ascii_probe.json`, `raw/contracts_test.log`, `shots/status-clock-details-1440.png` |
| U02/U03/U05–U08 | плотные/обрезанные даты, пустые зоны, `unsupported_capability` сырым кодом | главная компактна, мозг единым блоком (order -1 < 860px), 0 горизонтального overflow на 320/390/1440; модули 5 колонок при 1140 (карточка 218), 1 колонка на 320/390, полный toolbar; полная дата в `data-full-date`/title; память с переносом, фильтр формой, запись открывается карточкой; редакторы/панели/палитра с рамкой-акцентами; `unsupported_capability` → «Модель не поддерживает эту задачу», код в `data-health-code`/title; 360/390/768/1024/1280/1440/1920 проверены в галерее/скриншотах | `raw/gallery_views.json`, `shots/*.png` |

### Замечания к локальным числам

- Warm median первого действия **1667 ms** немного выше ориентира 1.5 c; отклонение +0.17 c на локальном
  headless/SwiftShader фикстуре (включает навигацию, отрисовку и фильтрацию DOM); cold median 1550 ms < 3 c.
  Это не production- и не аппаратный замер.
- `raw/launch_bench.json` — 5 холодных и 5 тёплых запусков на одном локальном устройстве; p95 по 5 входам
  не заявляется. Сетевая трасса ограничена `resourceSummary` (число/decoded/transfer bytes); полный HAR не
  сохранялся (безопасность/объём).
- 120-секундный шов Thread light и 20–30-минутная утечка в реальном Telegram не снимались; проверены
  синтетический планировщик (600 тактов, 10 c), 30 c покоя + 10 c мутаций VHS, 50 смен маршрута и
  Canvas2D fallback. Это остаётся на независимую live-приёмку (§7.3/§7.4).

## 3. Соответствие ID → код → тест

| ID | Основной файл/функция | Тест/артефакт | Остаточный риск/примечание |
|---|---|---|---|
| P01 | `web/index.html` (critical inline CSS, splash, `#app[inert]`), `web/app.js::_markAppReady`, `web/static/boot-watchdog.js`, `web/static/telegram-init.js::sendTelegramReady` | `raw/p01_p02_probe.json`, `raw/interactions.json` (startup), `tests/js/admin_ui_r2_full_migration_test.js` | WebView/Telegram host не проверен |
| P02 | `web/index.html` (defer/lazy), `web/static/neural/neural-vendor.js::loadGraphics`, `web/app.js::_neuralStartGraphics`, `web/app.py::_fingerprint_html/CacheControlStaticFiles/_render_*`, `web/shop.html` | `raw/launch_bench.json`, `raw/p02_graphics_delay10s.json`, `tests/test_admin_ui_r2_corrective.py` | production proxy/gzip/WebView кеш не измерен; version остаётся 2.58.366 |
| P03 | `services/status_service.py::build_snapshot(quick=, use_cached=)`, `web/api/routes.py::get_status_summary`, `web/app.js::loadStatus/_abortStatusRequests/_applyStatusData/_mergeStatusLlm` | `raw/p03_p04_status.json`, `raw/contracts_test.log`, `tests/test_admin_ui_r2_corrective.py` | реальные провайдеры/серверная трасса на produção не снимались |
| P04 | `web/app.js::neuralStatusFreshness/neuralStatusState/neuralStatusLabel/neuralStatusProblem/neuralFrameState`, `web/index.html` статус-состояния, `web/static/neural/neural.css` состояния рамки | `raw/p03_p04_status.json`, `raw/contracts_test.log` | — |
| P05 | `web/static/neural/neural-console.js::processMutations` (адресный added/removed select), `neural-scene.js` (локальные снимки/цели, `_drawVhsSignal`), `neural-vendor.js::hasCapture/snapshot/onclone` | `raw/effects_vhs_brain.json`, `raw/button_scroll_transitions.json`, `raw/vhs_endurance.json`, `tests/js/admin_ui_r2_corrective_test.js` | нет полного production main-thread trace/INP на реальном GPU |
| V01–V04 | `web/index.html` (удалены `.nc-vhs-btn`/`neuralVhs`), `web/app.js::_neuralLoadPrefs`, `neural-scene.js::_applyVhs/_refreshVhs/_disposeVhs/invalidateVhs`, `neural-vendor.js::snapshot`, `neural.css` `.nc-vhs*` | `raw/vhs_endurance.json`, `raw/effects_vhs_brain.json`, `raw/contracts_test.log` | WebGL readPixels не проверялся; визуальная оценка — скриншоты/Reviewer |
| T01–T03 | `neural-scene.js::_tick/_autoTune/_resetScheduler/_render2d`, `_onPointer` на `.app-shell` | `raw/t01_t02_node.json`, `tests/js/admin_ui_r2_corrective_test.js` | Thread шов 120 c на GPU/Telegram — на живую проверку; Canvas2D на этой машине 12–35 ms (порог ориентира зависит от устройства) |
| B01–B04 | `tools/neural_brain_render.mjs`, `web/static/neural/brain/prisma-atlas.png` (v6), `prisma-static.png`, `neural-scene.js::_drawBrain/_drawBrainNoise`, `neural.css .nc-brain` | `raw/effects_vhs_brain.json`, `raw/contracts_test.log`, `raw/provenance.json`, `evidence/brain/*.png` | визуальная калибровка 1:1 на реальном дисплее — Reviewer; повторная сборка побайтово совпадает |
| D01–D02 | `web/app.js::_neuralOnRoute/_neuralRevealTarget/openStatusRecord/setTab`, `neural-scene.js::reveal/_cancelLocalTransitions/setSelectOpen`, `vendor/canvas-ui/src/DecryptRevealVanilla.ts::setReveal` | `raw/interactions.json`, `raw/button_scroll_transitions.json`, `raw/effects_vhs_brain.json`, `tests/js/admin_ui_r2_corrective_test.js` | реальное касание/клик-путь покрыт browser-пробой; production WebView — нет |
| S01 | `neural-scene.js::attachScroll/_scrollCandidates/_findScrollTarget`, `vendor/canvas-ui/src/ParticleScrollVanilla.ts` (metrics/rowTarget/poke/invalidateSource), `neural-console.js` select/button | `raw/button_scroll_transitions.json`, `raw/interactions.json`, `raw/effects_vhs_brain.json` | направление/прыжок проверены синтетической прокруткой; реальное колесо/тач — Reviewer |
| S02 | `neural-console.js::enhanceSelects/NeuralSelect/spawnButtonBurst`, `vendor/canvas-ui/src/ParticleSelectVanilla.ts` (без замены движка) | `raw/interactions.json`, `raw/select_touch.json`, `raw/button_scroll_transitions.json` | — |
| U01–U04 | `neural-ascii.js::trimBlankLines/valuesProgress/sparkline`, `vendor/ascii-rest/src/pieces/*.ts`, `neural-console.js::NeuralAscii`, `index.html` вызовы рецептов | `raw/u01_ascii_probe.json`, `raw/contracts_test.log`, `raw/gallery_views.json`, `shots/status-clock-details-1440.png` | Kotlin/wave-text/radar/heartbeat осознанно не подключены (нет продуктовой задачи/данных, см. карту) |
| U05–U08 | `web/static/neural/neural.css` (каскад corrective), `web/index.html` шаблоны, `web/app.js::healthLabel/healthTechnicalCode/moduleFreshness/_neuralProgressOpts/lockAuth` | `raw/gallery_views.json`, `shots/*.png`, `raw/contracts_test.log` | визуальная приёмка на реальном Telegram/устройствах — Reviewer; U03 контуры используют существующие SVG-рамки + structural pseudo-акценты |

**Таймкоды исходной записи §0.1:** P01/P02 00:01–00:09,15; VHS V02 00:09,40–00:10,15; B01–B04
00:11–00:12; T01–T03/P03 00:12–00:32,80; S01/U05 00:33,30–00:50,40; P03/P04 00:51,07–00:59,80;
D01/D02 01:00,30–01:03,30; U06 01:03,30–01:08,90; U07 01:09,90–01:16. В этой поставке воспроизведены
механизмы и состояния по коду/фикстуру; сама запись Bandicam и production-видео не переснимались.

## 4. Происхождение и воспроизводимая сборка

- `original/**` upstream не изменялись; изменения только в адаптерах/минимальных патчах `src/` и пересобранных
  bundle. Детали, версии, лицензии, SHA256 до/после и команды: `raw/provenance.json`.
- Повторная сборка bundle и генератора выполнена и дала **идентичные SHA256** до/после:
  - `npx --no-install esbuild web/static/neural/vendor/canvas-ui/src/index.ts --bundle --format=iife --legal-comments=none --outfile=web/static/neural/vendor/canvas-ui.js`
  - `npx --no-install esbuild web/static/neural/vendor/ascii-rest/src/index.ts --bundle --format=iife --legal-comments=none --outfile=web/static/neural/vendor/ascii-rest.js`
  - `node tools/neural_brain_render.mjs` (64 кадра 8×8, 2560×2240, static 320×280; frame0 white>0.88 2.5%, midtones 48%).
- Карта 12 рецептов ascii.rest (реальные вызовы/данные/статика):
  `spinners` — ожидание статуса/кнопок/модулей/палитры/логов/сервера; `skeleton` — статус/AI/модули/палитра/карта/сервер;
  `progress-bar` — контекст/ресурсы главной (реальные значения, ноль=0%, внешние пустые строки удалены);
  `digital-clock` — раскрытие «Время проверки на часах» из реального `uptime.generated_at`;
  `scramble` — однократный проход даты проверки; `gauge` — фиксированное реальное значение CPU сервера;
  `sparkline` — история доступности ключей; `not-found` — 404 первоисточника с «Повторить»/закрытием;
  `kotlin`/`wave-text`/`radar`/`heartbeat` осознанно не подключены (нет своего знака/продуктовой задачи/реальных
  пространственных контактов/BPM-серии; существующий ECG-canvas по реальной телеметрии сохранён).

## 5. Индекс evidence (относительные ссылки)

- `raw/launch_bench.json` — 5 cold + 5 warm запусков, медианы/худшие, ресурсы.
- `raw/p01_p02_probe.json` — задержки/отказ app.js, vue, neural.css, графики; splash/скрытие/повтор.
- `raw/p02_graphics_delay10s.json` — задержка графики 10 c и работа форм/навигации до неё.
- `raw/p03_p04_status.json` — summary/full, slow/timeout/503/retry, leave/return/scope.
- `raw/effects_vhs_brain.json` — VHS/off/reduced, snapshot-изоляция, brain/atlas/fallback, scroll/decrypt/select.
- `raw/interactions.json` — startup inert, clock, native select keyboard/Tab/Escape, injected группы/край/disabled,
  button impulse, 50 переходов, scroll/logs/wheel/input, resize/bfcache/WebGL loss/restore, hidden.
- `raw/button_scroll_transitions.json` — отдельные чистые пробы Scroll (логи/ввод), typeahead, touch-кнопка,
  50 медленных переходов с подсчётом созданных/оставшихся слоёв.
- `raw/select_touch.json` — касание 390 px.
- `raw/vhs_endurance.json` — 30 c покоя + 10 c мутаций, слои VHS.
- `raw/gallery_views.json` — overflow/колонки/память/диалоги/поповеры 1440/390/320.
- `raw/responsive_checks.json` — 320/360/390/430/768/1024/1280/1440/1920: главная/модули/память/магазин, 0 общего/внутреннего overflow, колонки 1/2/3/3/5/5, прогресс 1+3 строки.
- `raw/t01_t02_node.json`, `raw/u01_ascii_probe.json`, `raw/contracts_test.log` — Node VM пробы и тест контрактов.
- `raw/provenance.json` — SHA256 файлов, upstream, команды/повторяемость, среда, карта рецептов.
- `shots/` — `home-1440.png`, `home-390.png`, `home-320.png`, `modules-1440.png`, `modules-320.png`,
  `memory-1440.png`, `memory-record-1440.png`, `status-map-1440.png`, `status-logs-1440.png`,
  `status-clock-details-1440.png`, `model-editor-1440.png`, `shop-editor-1440.png`, `palette-1440.png`,
  `scope-panel-1440.png`, `select-edge-1440.png`, `home-768.png`, `home-1024.png`, `home-1920.png`.
- `scripts/t01_t02_probe.js`, `scripts/u01_ascii_probe.js`, `scripts/probes/*.js`, `scripts/fixture_server.py` —
  воспроизводимые пробы (пути рассчитаны на этот worktree; фикстур — временный, не продукт).
- `brain/brain-frame-{00,16,32,48}.png` — превью крайних/промежуточных ракурсов нового атласа.

## 6. Как повторить основные проверки

```bash
cd <worktree>
node tests/js/admin_ui_r2_full_migration_test.js       # ADMIN-UI-R2-FULL-MIGRATION-OK
node tests/js/admin_ui_r2_corrective_test.js           # ADMIN-UI-R2-CORRECTIVE-OK
node tests/js/evol_glass_seam_test.js \
  tests/js/glass_probe_test.js tests/js/glass_refraction_test.js \
  tests/js/round1025_design_tokens_test.js \
  tests/js/round1025_hotfix6_lens_heartbeat_shell_test.js \
  tests/js/round1026_polygon_background_test.js
python3 -m py_compile web/app.py web/api/routes.py services/status_service.py
# изолированно, если у python3 есть зависимости проекта:
pytest -q tests/test_admin_ui_r2_corrective.py
# локальный фикстур (временный):
python3 plans/features/admin-ui-r2-corrective-01/evidence/scripts/fixture_server.py --port 8895
# примеры browser-проб (NODE_PATH — установленный playwright):
NODE_PATH=/workspace/vanilla-dream/frontend/node_modules \
  node plans/features/admin-ui-r2-corrective-01/evidence/scripts/probes/vhs_endurance.js
```

## 7. Неподтверждённые/остаточные пункты (честно)

1. **Реальный Telegram Desktop/WebView/Mini App, мобильный Telegram, аппаратный GPU, production VPS/прокси/сжатие**
   не проверялись; live-доставка, кеш при обновлении/откате на VPS, реальные провайдеры/`/api/status` тайминги
   и `wa.ready()` на реальном клиенте остаются на независимую live-приёмку/DevOps.
2. **Производственная приёмка §7.3** (полный пользовательский путь владельца, длительная 20–30-минутная сессия,
   120-секундный шов Thread, реальные страницы с плотными production-данными, запись Mini App до/после,
   реальные 320/360/390/430/768/1024/1280/1440/1920 + DPR2/3 + 200% zoom + split view в Telegram) не закрыта;
   локальные пробы покрывают заявленные механизмы и репрезентативные размеры на синтетическом фикстуре.
3. **Полный pytest** в этом контейнере не запускается из-за локальной несовместимости зависимостей
   `aiogram`/`pydantic` (Python 3.11.2); новые Python-контракты проверены прямым вызовом; существующий
   набор Python-тестов, ссылающийся на старые legacy-скрипты в `index.html`, требует штатного прогона/актуализации
   в окружении проекта (JS-эквиваленты для затронутых glass/polygon/design-token тестов обновлены).
4. **Визуальная доводка U03/U08 и B01–B04** оценена по скриншотам 1440/390/320 и замерам; 1:1 сравнение с
   референсом Prisma/Thread и окончательная оценка контраста/типографики — за независимым Reviewer.
5. **Тайминги запуска/действий** — локальный loopback + SwiftShader; warm median действия 1667 ms немного выше
   ориентира 1.5 c; production-замеры и аппаратный профиль должны быть сняты отдельно.
6. **`/api/status/summary`** не проверен на реальном FastAPI-приложении с авторизацией/TMA в этом контейнере
   (проверены `StatusService` quick-projection и fingerprint/cache headers изолированно); нужна штатная
   интеграционная проверка маршрута в среде проекта.
