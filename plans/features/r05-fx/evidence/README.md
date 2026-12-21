# R05-FX evidence — Particle Scroll и Particle Select

## Область и идентичность

- Задача: `R05-FX` по `plans/ADMINBOT-R05-FACTCHECK-ROUTING-UI-SPEC.md` (§4, FX-01 и FX-02).
- База: `090e3257dab72a0fbc6dc79f376340762538ed69`.
- Ветка: `feature/r05-fx-effects`.
- Продуктовые файлы изменения: `web/static/neural/neural-scene.js`,
  `web/static/neural/neural-console.js`, `web/static/neural/neural.css`,
  `web/static/neural/vendor/canvas-ui/src/ParticleSelectVanilla.ts`,
  `web/static/neural/vendor/canvas-ui.js`,
  `web/static/neural/vendor/canvas-ui/PROVENANCE.md`, `web/app.js`.
- Новый контрактный тест: `tests/js/r05_fx_effects_test.js`.
- Стенд: headless Chromium (Playwright 1.x, Chromium 1259 / 160.0.8195.19),
  Linux-контейнер, SwiftShader (`--use-gl=angle --use-angle=swiftshader`),
  loopback fixture `scripts/fixture_server.py` с синтетическими данными; реальные
  файлы `web/` и настоящие обработчики NeuralScene/NeuralVendor/Canvas UI.
  Это не live Telegram и не реальный Android/Desktop клиент.
- Для сравнения «до» использовано дерево `web/` базового коммита:
  `mkdir -p /tmp/opencode/r05-baseline && git archive 090e3257dab72a0fbc6dc79f376340762538ed69 web | tar -x -C /tmp/opencode/r05-baseline`.

## Как воспроизвести

```bash
# из корня рабочего дерева R05-FX
export TMPDIR=/tmp
PY=/scratch/r05-venv312/bin/python

# FX-01: before (база) и after (кандидат)
$PY plans/features/r05-fx/evidence/scripts/probe_fx_scroll.py \
  --root /tmp/opencode/r05-baseline --label before --port 9650
$PY plans/features/r05-fx/evidence/scripts/probe_fx_scroll.py \
  --root "$PWD" --label after --port 9649

# FX-02: before (база) и after (кандидат)
$PY plans/features/r05-fx/evidence/scripts/probe_fx_select.py \
  --root /tmp/opencode/r05-baseline --label before --port 9664
$PY plans/features/r05-fx/evidence/scripts/probe_fx_select.py \
  --root "$PWD" --label after --port 9667

# контрактные тесты
node tests/js/r05_fx_effects_test.js
$PY plans/features/r05-fx/evidence/scripts/verify_provenance_r05.py
```

`TMPDIR=/tmp` обязателен в этом контейнере: длинный путь временной директории
сессии превышает лимит длины unix-socket Chromium. Probe-скрипты не пишут в
production и не используют реальные ID/секреты.

## FX-01 — Particle Scroll

### Установленные причины и изменения

1. **Индекс блоков перестраивался на скролле.** `_buildScrollBlocks` ограничивал
   выборку окрестностью viewport (`margin ch*1.25`), обрезал число strip-блоков
   до 24 и sensitive-узлы до 160, а `_ensureScrollBlocksForViewport` при
   смещении больше `0.34*ch` заново обходил DOM. Теперь индекс строится один
   раз на маршрут/раскладку/изменение темы или размера (`_scrollBlocksDirty`),
   без viewport-обрезки и искусственных лимитов; scroll-кадры переиспользуют
   индекс и не перестраивают дерево.
2. **Подготовка не успевала к короткому жесту и не смотрела в обе стороны.**
   `_scrollCandidateBlocksForPrewarm` сортирует блоки по расстоянию до рабочей
   полосы (`bandTop/bandBottom`, `edgeDist*4 + centerDist`) в пределах
   `1.7*ch`, что согласовано с окном вытеснения `1.8*ch`; старт подготовки
   немедленный (`0`), повтор после готового/устаревшего снимка `8` мс (для
   устаревшего in-flight — `40` мс), settle-скрытие `560` мс; при активном
   скролле html2canvas не запускается.
3. **Кэш мог вытеснить строку в активной полосе.** При заполнении кэша (14
   блоков / 3.6M px) `_evictScrollCache` теперь удаляет дальние от рабочей
   полосы блоки первыми и не вытесняет блок в полосе, пока есть внешние;
   `_scrollCacheStore` не заменяет более близкий блок более дальним кандидатом
   и не запускает бесконечный цикл capture/evict. Это исправлено после
   воспроизведения пропажи подготовленного Status-health при заполнении кэша
   в slow-scroll probe (см. `after_fx_scroll.json`, status: кэш сохраняет
   активный блок на всех 24 шагах вниз/вверх).
4. **Маски могли скрыть текст без готовой замены и наложиться на выделение.**
   В `_updateScrollSource` маскируются только реально нарисованные в этом кадре
   снимки (`drawn`); при отсутствии 2D-контекста маски и overlay немедленно
   снимаются. Блоки с выделением (`Selection.intersectsNode`) пропускаются,
   поля ввода/секреты/логи/ошибки/ASCII/фиксированные слои и scope-попап
   исключены из целей scroll/decrypt/reveal.
5. **Инвалидация по теме/шрифту/размеру.** Добавлены наблюдатели
   `html/body` (class/style/theme/mode/font-scale/neural-ui), `document.fonts`
   (`loadingdone`, `ready`), `prefers-color-scheme`, с очисткой в
   `detachScroll`. При несовпадении размера блока во время settled-состояния
   подготовка нового снимка ставится сразу.
6. **Слабая различимость и конкуренция фона.** На время активного эффекта
   `data-scroll-effect="1"` снижает яркость фонового hatch/VHS; параметры
   движка: `size 2.0`, `fade 1.0`, `settle 0.5`, `smoothing 0.34`
   (`lagLimit 48`, `spread 26`, `stagger 0.22`); в light сохранён бюджет
   плотности `2.0`, восстановление качества возвращает полный профиль.
7. **Граничные режимы.** `prefers-reduced-motion` выключает движок и оверлей;
   `light` сохраняет сборку на подготовленных целях; повторное качество
   возвращается без перезагрузки. `NeuralAscii` теперь перерисовывается только
   при переходе в/из статического режима, чтобы авто-переход full↔light не
   перезапускал one-shot scramble и не менял высоту карточки посреди скролла.

### Before/after (рендерный probe, 1440×900, DPR 1, loopback)

| Метрика | before | after |
|---|---|---|
| Первая пригодная строка, Status | 2615 мс | 64 мс |
| Первая пригодная строка, AI | 822 мс | 27 мс |
| Первая пригодная строка, Modules | 6 мс | 10 мс |
| Fallback-снимки в AI после подготовки | 1 | 0 |
| Медленный скролл вниз / реверс (Status) | 11 / 12 кадров | 11 / 12 кадров |
| Медленный скролл вниз / реверс (AI) | 11 / 12 | 11 / 12 |
| Медленный скролл вниз / реверс (Modules) | 11 / 12 | 11 / 12 |
| Settle между шагами колеса (down/wheel) | 0 / 0 | 0 / 0 |
| Инвалидация при смене темы (Status/AI/Modules) | 13→14 / 16→18 / 8→8 | 19→20 / 22→23 / 9→12 |
| Light-эффект: кадры маски+частицы | 3 | 12 |
| Восстановление full после light | full, 10 кадров | full, 10 кадров |
| Холодный короткий wheel: кадры маски (Modules) | 0 | 1 |
| Reduced motion | off, движка нет | off, движка нет |
| Mobile touch (390×844, CDP touch) | 26 кадров эффекта | 26 кадров эффекта |
| 20 циклов settle: overlay/masks/attr | 1/0/нет | 1/0/нет |

Все 16 проверок `after_fx_scroll.json` — `true` (включая rapid cycles,
selection exclusion, late-data unmask, fixed-layer same scrollTop, theme
invalidation, reduced motion, mobile touch). У `before` единственная
проваленная проверка — `theme_change_invalidates` (Modules 8→8).
SwiftShader в этом контейнере даёт ~70–115 мс на кадр и автоматически
переводит сцену в `light`; это учтено в probe (явные замеры light/recovery),
но не является доказательством 60 fps на реальном GPU.

Файлы: `raw/{before,after}_fx_scroll.json`,
`frames/{before,after}_{status,ai,modules}_*.jpg|png`, `frames/*_light.jpg`,
`frames/*_fixed_effect.png` / `*_fixed_noeffect.png`.

## FX-02 — Particle Select в «Весь бот»

### Установленные причины и изменения

1. **Просвечивающее основание и второй слой.** Реальная панель имела
   `background-color` с alpha 0.94, а декоративный ParticleSelect рисовал свою
   CANVAS-копию панели/текста/рамки и фоновый слой. Теперь
   `html[data-neural-ui] #scope-panel` — непрозрачный `#101216`; в
   `ParticleSelectVanilla.ts` при `overlay && passive` включается
   `surfaceOnly`: не создаётся panel replica, frame/backdrop/text, не
   выполняется `drawReplica`; декоративный слой прозрачен и рисует только
   частицы над активной строкой (`focusGridBounds`, `setFocusRect`, `pulse`).
   Реальная панель владеет данными, поиском, геометрией, выбором и фокусом.
2. **Координаты и геометрия.** Портал вынесен в `document.body` с fixed
   координатами; строки сопоставляются по стабильному `data-scope-key` после
   фильтрации, а не по индексу; учтены `borderL/T`, внутренний скролл,
   `clientWidth/Height` и обрезка видимой части списка. Замеры `panelEffectDiff`
   и `maxRowDiff/maxTitleDiff` ≤0.08 CSS px на всех ширинах.
3. **Активная строка, hover, клавиатура.** Добавлены pointermove/pointerleave
   и выбор активной строки (`hover → focused .active non-selected →
   aria-selected → active → activeKey`); при смене строки — `setFocusRect` +
   `pulse`; частицы следуют активной строке, не переключая чат. Клавиатурный
   `ArrowDown` в поиске сохраняет фокус в поле и переводит частицы на активную
   строку. После выбора другого чата и повторного открытия выбранная строка
   снова активна.
4. **Слежение после 800 мс без вечного опроса.** Вместо бесконечного цикла
   используются event-driven watchers: `scroll` (capture на document и window),
   `resize`/`orientationchange`, `visualViewport` resize/scroll, scroll панели,
   `ResizeObserver`, `MutationObserver`; rAF-follow остаётся только на первые
   800 мс. Слушатели и rAF очищаются в `removeScopeWatchers`/`destroyScopeEffect`.
5. **Очистка и закрытие.** `app.js` добавляет capture `pointerdown` вне
   `.scope-wrap/#scope-panel/...` → `closeScope()`; при Esc/маршруте/быстром
   повторном открытии удаляются портал, canvas, маски, подписки и таймеры.
   `#scope-panel` исключён из `_installNeuralDialogObserver`, scroll/decrypt и
   reveal-исключений, чтобы не получать второй слой/маску. В CSS портал
   `.nc-scope-select-effect` ограничен `overflow:hidden`, popup прозрачен.
6. **Выбранный чат при reopen (блокер B1 независимой проверки).** Раньше
   `toggleScope()` на каждом открытии ставил `scopeFocus=0`, из-за чего
   глобальная строка получала `.active`, а `scopeActiveRow()` выбирала
   `.active` non-selected раньше `aria-selected`; после выбора «Мастерской» или
   «Рабочего чата 10» частицы на reopen летели к «Весь бот». Теперь
   `toggleScope()` инициализирует `scopeFocus` индексом реально выбранной
   опции, `scopeMove()` нормализует устаревший/выходящий за список индекс,
   панель отдаёт стабильный `data-scope-focus-key`, а снимок — `focusKey`.
   `scopeActiveRow()` разрешает строку по стабильному ключу: явный hover →
   явный keyboard focus (`focusKey`, отличный от выбранного) → выбранная
   `aria-selected` строка по `activeKey`/ключу → fallback; глобальная строка
   больше не перехватывает выбранный чат. `keydown` очищает устаревший hover
   при стрелках. На корне эффекта публикуется `data-scope-active-key` для
   проверки фактической цели частиц.
7. **Probe без ложного допуска.** `probe_fx_select.py` больше не использует
   `34px` margin и самоподставленный `activeRowKey`: пиксели сверяются со
   строгими границами целевой строки (`overlapTargetPx`), ближайшей строкой по
   нижней границе (`nearestRowKey`), расстоянием центра bbox до нижней границы
   (`targetBottomGapPx`), `effectActiveKey`, `aria-selected`, `.active`,
   `data-scope-focus-key` и геометрией декоративной строки. Добавлены
   детерминированные случаи: global / Мастерская / chat10 reopen, hover+leave,
   keyboard ArrowDown, filter выбранного chat10, limited role empty search и
   Android sheet reopen.
8. **Android/Mini App, DPR, zoom.** Для мобильного sheet сохраняется
   привязка к фактической нижней панели (`data-placement="sheet"`), а
   координаты портала остаются viewport-fixed; проверены 320/360/390/412/768/
   1024/1366/1440+, DPR 2, `visualViewport` zoom 125%.
9. **Palette/modal cleanup.** `openPalette()` закрывает открытый scope до
   показа command palette (включая Ctrl+K), а `openConnectionEditor()` сбрасывает
   scope перед диалогом — портал/список не остаются под оверлеем.

### Before/after (рендерный probe, loopback fixture)

| Метрика | before | after |
|---|---|---|
| `panelBgAlpha` (все ширины) | 0.94 | 1.0 |
| Хост декоративного слоя | `CANVAS` (копия панели) | `DIV` (пассивный слой) |
| Canvas в спокойном состоянии | `block` (рисует/держит копию) | `none` |
| `panelEffectDiff` / `maxRowDiff` / `maxTitleDiff` | ≤0.01 / ≤0.03 / ≤0.05 | ≤0.01 / ≤0.03 / ≤0.05 |
| Hover: пиксели в активной строке / вне | 0 / — | 4086–5058 / 0 |
| Keyboard `ArrowDown` следует активной строке | false | true |
| Выбор чата → reopen активной строки (строгая проверка B1) | false | true |
| Outside tap закрывает панель и портал | false (`panel=true, roots=1`) | true (`panel=false, roots=0`) |
| Esc / route cleanup | true / true | true / true |
| 20 быстрых open/close | 0 roots, 0 canvases | 0 roots, 0 canvases |
| Android sheet alignment | ≤0.02 | ≤0.02 |
| DPR 2 / zoom 125% alignment | ≤0.01 | ≤0.01 |

Все **30** проверок `after_fx_select.json` — `true` (включая новые
`selected_global_reopen`, `selected_master_reopen`, `selected_chat10_reopen`,
`selected_master_hover_leave`, `selected_master_keyboard`,
`selected_chat10_filter`, `limited_empty_search`,
`android_sheet_selected_reopen`). У обновлённого `before` провалились 16:
`panel_opaque`, `canvas_hidden_calm`, `frame_host_not_replica`,
`frame_no_far_panel_fill`, `hover_follows_row`, `keyboard_follows_active`,
`select_reopen_active_row`, `outside_cleanup`, а также все новые B1-проверки
выбранных строк (кроме `selection_cases_no_errors`/`no_errors`).

### B1 — фактические координаты после исправления

| Случай | Выбранная/активная строка | `.active` / focusKey / effectActiveKey | Частицы bbox (CSS px) | Строгий overlap / nearest / gap до низа |
|---|---|---|---|---|
| desktop 1440, global reopen | global `y 98.78..150.56` | global / global / global | `946.91,140.38..1312.91,164.38` | overlap 2081; nearest `global`; gap 1.82 |
| desktop 1440, Мастерская reopen | `-1001987654322` `y 184.34..218.13` | только `-1001987654322` / она же / она же | `896.91,209.38..1271.91,233.38` | overlap 2034; nearest `-1001987654322`; gap 3.26 |
| desktop 1440, hover chat1 при выбранной Мастерской | hover `-1001987654321` `y 150.56..184.34` | selected остаётся Мастерская; effectActiveKey hover | `896.91,173.38..1271.91,200.38` | overlap 1932; nearest chat1; gap 2.54 |
| desktop 1440, pointerleave после hover | снова Мастерская | only selected; effectActiveKey Мастерская | `896.91,206.38..1268.91,233.38` | overlap 2043; nearest Мастерская; gap 1.76 |
| desktop 1440, keyboard ArrowDown | focus `-1001987654401` `y 218.13..251.91` | selected Мастерская; focusKey/effectActiveKey `-1001987654401` | `908.91,239.38..1268.91,266.38` | overlap 2133; nearest `-1001987654401`; gap 0.97 |
| desktop 1440, chat10 reopen | `-1001987654410` `y 488.38..522.16` | только chat10 / chat10 / chat10 | `813.52,512.38..1188.52,539.38` | overlap 2130; nearest chat10; gap 3.72 |
| desktop 1440, filter «Рабочий чат 10» (hover выбранной) | chat10 `y 150.56..184.34` | selected/effect chat10 | `816.52,173.38..1182.52,191.38` | overlap 1803; nearest chat10; gap 1.96 |
| Android sheet 390×844, chat10 reopen | chat10 `y 641.42..696.20` | только chat10 / chat10 / chat10 | `14,683..377,713` | overlap 2810; nearest chat10; gap 1.80 |

`panelEffectDiff ≤0.01`, `maxRowDiff ≤0.03`, `maxTitleDiff ≤0.05` CSS px;
`selectedRect` и `domActiveRect` совпадают (≤2 CSS px), декоративные ключи
совпадают с реальными; limited-роль empty search: 0 строк, «Ничего не найдено»,
`panelBgAlpha=1`, canvas `none`, 1 root, без частиц; после очистки 27 строк
восстановлены. `raw/palette_modal_check.json`: Ctrl+K и программный
connection modal закрывают scope/портал до показа оверлея.
Скриншоты: `shots/{before,after}_scope_{320,390,768,1440}_calm.jpg`,
`*_filtered.jpg`, `*_android_390.jpg`, `*_dpr2_390.jpg`,
`*_zoom125_1440.jpg`; новые B1-снимки:
`{before,after}_scope_reopen_{global,master,chat10}_1440.jpg`,
`after_scope_filter_selected_chat10_1440.jpg`,
`after_scope_reopen_chat10_android_390.jpg`,
`{before,after}_scope_limited_empty.jpg`; кадры открытия —
`frames/*_scope_*_open_*.png`, `*_android_*.png`.

## Provenance Canvas UI

`scripts/verify_provenance_r05.py` → `raw/provenance_verify.txt` (PASS):

- `original/ParticleSelectVanilla.ts` SHA-256 `20535090c8df9446308da64faac67fb5715c9a2cbfff0925f6d035021440e682` — не изменён;
- `src/ParticleSelectVanilla.ts` SHA-256 `e9225a02a6b343923df2e6e35f65ba07926b0abcb680976be4229113394e20f5`;
- `vendor/canvas-ui.js` SHA-256 `9e9cbcac9669d0bb34367e6479d9616fdc96b57dff17c45eaaf711705ec3205f`;
- cumulative patch `provenance/canvas-ui-ParticleSelectVanilla.ts.r05.patch` SHA-256 `669a3e9657dc54fce4b270389237c1fdb50ce433628637a60d01375f89931bb2`;
- patch применяется в обе стороны с точным совпадением; esbuild 0.28.2 пересобирает бандл побайтно; `ParticleScrollVanilla.ts` не изменён; маркеры адаптера и `PROVENANCE.md` проверены.

## Тесты

- `tests/js/r05_fx_effects_test.js` — `R05-FX-EFFECTS-OK`, входит в полный
  набор 29/29 JS-тестов (`raw/js_tests.txt`), включая R04/UI-контракты.
- `TMPDIR=/tmp PLAYWRIGHT_BROWSERS_PATH=/tmp/opencode/pw-browsers python -m pytest -q tests/test_r04_01_scroll_regression.py`
  — 2 passed; отдельно `tests/test_r04_06_shop_scroll_regression.py` — 3 passed
  (итого 5; chromium 1260 symlink → установленный 1259, код тестов не менялся).
  Совместный прогон под высокой нагрузкой хоста (load average ~14–15) один раз
  ловил 12-секундный таймаут ожидания первого shop-снимка; это ограничение
  стенда, не изменение контракта R04 (raw/r04_pytest.txt).
- `TMPDIR=/tmp python -m pytest -q tests/test_scope_selector_round1025.py` —
  21 passed.
- `python plans/features/r05-fx/evidence/scripts/verify_provenance_r05.py` —
  `PROVENANCE_R05_FX_OK True`.
- `raw/palette_modal_check.json` — Ctrl+K и программный connection modal
  закрывают scope/портал (`ok=true`).

## Ограничения и что не проверено

- Все прогоны выполнены в headless Chromium/SwiftShader в контейнере; это не
  Telegram Web/Desktop, не реальный Android WebView/Mini App. CDP touch в
  мобильном viewport эмулирует touch-события, но не заменяет реальный Android.
- Замеры FPS/длинных задач даны для SwiftShader и показывают автоматический
  переход в `light`; 60 fps на целевом клиенте не утверждается.
- Не выполнялись production-деплой, bump версии, изменение workflow-очереди,
  root `evidence/`, gateway/profile. Live-приёмка R05 и 20-минутные переходы
  остаются для этапа R05-RELEASE.
- На Status странице периодический polling историй (12 с) перерисовывает
  Vue-компоненты и может изменить DOM/размер карточки; `_buildScrollBlocks`
  вызывается только из debounce `MutationObserver` (140 мс), не из
  scroll-обработчика, а scroll-слой снимает маску с блока при изменении его
  размера и пересобирает снимок после settle. В probe polling остановлен,
  чтобы измерять именно эффект прокрутки; дополнительный throttle не добавлен,
  поскольку независимая проверка FX-01 прошла, а лишний таймер рискует
  задержать подготовку.
- Неблокирующие пограничные пути вне текущего контракта: программное открытие
  прочих модалок/палитры закрывает scope для `openPalette`/`openConnectionEditor`;
  реальный pointer-клик снаружи и Esc закрывают всегда. Живая приёмка
  R05-RELEASE (Telegram Desktop/Android, 20 минут переходов) остаётся
  отдельным этапом.
