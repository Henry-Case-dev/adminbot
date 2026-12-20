# R04-03 — Particle Select привязан к фактическому списку выбора области

**База:** `382df005505f8198b5255a1c8a0d6b2a32d0d422` (master = deployed 2.58.370 `591674872` + evidence-only delta; продукт 2.58.370, без bump версии).
**Ветка:** `feature/r04-03-select-effect`.
**Product commit:** `87c6b635f654c01862852cdbe43bb43a166be2e6` (`fix(ui): keep R04-03 closing effect anchored in fixed portal`; включает предыдущий `c162be0636e0b7d986083ff90d03869be52ce9e2`).
**Evidence:** этот каталог (`README.md`, `scripts/`, `raw/`, `shots/`, `frames/`, `provenance/`); без секретов/персональных данных.

## Подтверждённая причина (baseline `382df0055`)

`web/static/neural/neural-console.js::syncScopeEffect` создавал отдельный
`ParticleSelect` в `.scope-wrap` и позиционировал его по
`trig.offsetLeft/Top/offsetWidth/Height`, то есть по кнопке в шапке. Наличие
`#scope-panel` только запускало `open()`, а `setOptions({ value: '0' })` и
единственный начальный пункт «Весь бот» фиксировали выбор. В итоге:

- на Android снизу открывался лист `#scope-panel`, а отдельное облако частиц
  рисовалось у кнопки в шапке (в `frames/before_390_open.jpg` видны два списка:
  копия у шапки и настоящий лист); геометрия эффекта расходилась с панелью на
  574.27 CSS px (мобильный 390) / 182.91 px (desktop);
- контрольные точки/строки декоративной копии не совпадали со строками
  списка (max diff 612.83 px на 390; 55.91 px на desktop);
- поиск не обновлял опции эффекта (`filtered_dec_count=4` при 2 реальных),
  а выбранным всегда оставался «Весь бот» даже после выбора «Мастерская»;
- декоративная копия сохраняла роль listbox/combobox, фокус и свои
  обработчики (visible listboxes=2, decorative roles=6);
- не было пересчёта геометрии при прокрутке списка, клавиатуре/изменении
  высоты, повороте и смене позиции нижней панели;
- `ParticleSelect` общих нативных селектов не пересчитывал позицию при
  scroll/visualViewport/orientation/height, усекал широкий popup у правого
  края вместо сдвига внутрь вьюпорта;
- смена раздела через hash оставляла панель области и эффект открытыми.

## Что изменено

- `web/index.html`: у опций `#scope-panel` появился устойчивый `data-scope-key`
  (`global` / chat id), у панели и `.scope-wrap` — `data-scope-active-key`.
  Интерактивный список остался один: реальные поиск, `aria-selected`,
  `role=listbox/option`, фокус и действия.
- `web/static/neural/neural-console.js`: `syncScopeEffect` переписан как
  пассивное зеркало панели. Источник геометрии — фактический
  `#scope-panel.getBoundingClientRect()`; корень эффекта вынесен в
  fixed-портал на `document.body` (viewport CSS-координаты, вне
  reflow-контейнера `.scope-wrap`, без offset/DPR/visualViewport-дублей).
  Поэтому смена ширины подписи триггера (`Весь бот` → `Мастерская`) при
  выборе чата не сдвигает открытый или закрывающийся эффект: при закрытии
  сохраняется последний rect панели. После
  готовности `data-placement`/размеров измеряются панель и видимые строки,
  декоративные строки/текст позиционируются по реальным rect (включая
  `scrollTop` и смену высоты). Эффект получает `overlay/passive`, не имеет
  ролей/фокуса/слушателей событий и input-ов; поиск не захватывается.
  Пересчёт идёт на поиск/фильтр (без перезапуска открытия), resize/
  visualViewport/orientation, ResizeObserver панели/обёртки/триггера, scroll
  панели и rAF-сопровождение первых кадров листа. Выбор передаётся по устойчивому ID,
  поэтому после фильтрации/очистки выделение восстанавливается. Закрытие,
  Back, быстрый reopen и hashchange/смена раздела отменяют старую анимацию и
  отключают наблюдатели/слушатели (закрывающая анимация остаётся на месте
  панели и освобождается по завершении).
- `web/app.js`: смена раздела (`hashchange`) и смена `activeTab` закрывают
  открытый список области (`scopeOpen=false`).
- `web/static/neural/neural.css`: fixed-слой эффекта над панелью
  (`position:fixed; z-index:calc(var(--overlay-z,50)+1)`),
  `pointer-events:none` для всех детей,
  popup — общий координатный бокс панели (`position:relative`, без padding,
  скрытый overflow), без интерактивной роли.
- `web/static/neural/vendor/canvas-ui/src/ParticleSelectVanilla.ts` (+
  пересобранный `canvas-ui.js`): минимальные adapter-hooks `overlay` (меню
  ровно по rect поверхности, без occlude-маски триггера), `passive` (без
  событий/фокуса/ролей), `relayout()` и пересчёт на `scroll`/`visualViewport`/
  `orientation`/изменение высоты триггера, сдвиг широкого popup от края
  вьюпорта внутрь, корректировка highlight при смене динамических опций.
  Исходный upstream-движок/шейдеры/морф сохранены. Провенанс:
  `provenance/canvas-ui-ParticleSelectVanilla.ts.r0403.patch`,
  `provenance/SHA256SUMS.txt`, `web/static/neural/vendor/canvas-ui/PROVENANCE.md`;
  `scripts/verify_provenance.py` подтверждает forward/reverse patch и
  byte-identical rebuild esbuild 0.28.2.
- Общие исправления `ParticleSelect` применяются и к нативным селектам
  (период активности, фильтры карты, провайдер, выбор модели): `relayout` на
  scroll/visualViewport/orientation, наблюдение ширины+высоты триггера,
  edge-shift, обновление динамических опций (`label` в observer).

## Как воспроизведено

- Изолированный loopback fixture `plans/features/admin-ui-r2-corrective-03/evidence/scripts/fixture_server.py`
  (реальные `web/` файлы worktree/базы, синтетические данные; production,
  Telegram и внешняя сеть не затрагивались).
- Headless Chromium `160.0.8195.19`, WebGL2 SwiftShader (программный рендер
  без GPU), DPR 1; ширины `320×700`, `390×844` (touch/mobile), `768×1024`,
  `1024×768`, `1440×900`.
- Before-дерево для основного probe: `git archive 382df005505f8198b5255a1c8a0d6b2a32d0d422 web`
  во временный `/tmp/opencode/r0403-baseline`. Для закрывающего probe
  «до» — предыдущий кандидат `58f06dac2aea6cf3503118dad79a7f780b6cf165`
  (`/tmp/opencode/r0403-prev`), непосредственно воспроизводящий дефект
  reflow `.scope-wrap`.
- Команды:
  ```bash
  python plans/features/r04-03/evidence/scripts/probe_r0403.py \
    --tag before --root /tmp/opencode/r0403-baseline --port 9518
  python plans/features/r04-03/evidence/scripts/probe_r0403.py \
    --tag after --root "$PWD" --port 9517
  python plans/features/r04-03/evidence/scripts/probe_android_r0403.py \
    --tag after --root "$PWD" --port 9519
  python plans/features/r04-03/evidence/scripts/probe_closing_r0403.py \
    --tag before --root /tmp/opencode/r0403-prev --port 9520
  python plans/features/r04-03/evidence/scripts/probe_closing_r0403.py \
    --tag after --root "$PWD" --port 9520
  python plans/features/r04-03/evidence/scripts/attach_frame_regions.py before after
  python plans/features/r04-03/evidence/scripts/evaluate_r0403.py
  python plans/features/r04-03/evidence/scripts/verify_provenance.py
  ```
- `probe_*.json`: фактические измерения DOM/геометрии/выбора/фокуса/жизненного
  цикла и кадры; закрывающий probe — `raw/closing_{before,after}.json`.
  Регионы `inPanel/inTrigger` в `raw/probe_*.json` пересчитаны
  из сохранённых PNG-кадров активного rAF (`frames/*_open_canvas.png`, `frames/closing_*_canvas.png`,
  `attach_frame_regions.py`, полное разрешение кадра, порог alpha>10); скрипт
  probe обновлён для прямого измерения регионов DOMRect при повторном запуске.
- `scripts/evaluate_r0403.py` → `raw/summary.json`: **309/309 проверок
  кандидата PASS** (227 базовых + 82 закрывающих: 8 ширин, Android-эмуляция,
  reduced motion).

## До / после (фактические замеры)

### Геометрия, строки, один список (открытый эффект, первый видимый rAF)

| Ширина | До: panel↔effect max | До: строки max | До: пиксели у кнопки / в панели | После: panel↔effect max | После: строки max | После: пиксели у кнопки / в панели |
|---:|---:|---:|---:|---:|---:|---:|
| 320 | 430.27 px | 449.94 px | 33 / 0 | **0.01 px** | **0.03 px** | **0 / 1842** |
| 390 | 574.27 px | 612.83 px | 48 / 0 | **0.01 px** | **0.03 px** | **0 / 2244** |
| 768 | 182.91 px | 55.91 px | 66 / 462 | **0.01 px** | **0.05 px** | **0 / 1656** |
| 1024 | 182.91 px | 55.91 px | 66 / 462 | **0.01 px** | **0.05 px** | **0 / 1656** |
| 1440 | 182.91 px | 55.91 px | 66 / 528 | **0.01 px** | **0.05 px** | **0 / 1104** |

- До: видимых `role=listbox` — 2, декоративных ролей — 6; после: **1** и **0**,
  кнопка/попап эффекта `aria-hidden`, `inert`, `tabindex=-1`,
  `pointer-events:none`, input-ов внутри эффекта 0.
- Эффект видим в каждом прогоне после: `open_frame.visibleFrames` > 0,
  `maxAny` = 39928/40250/21401/21401/18906 (до: 10/10/1/3/4, 22681/23280/
  416/20671/18143). На мобильном 320/390 в области кнопки шапки — **0**
  пикселей эффекта; кнопка остаётся только триггером действия.
- Сценарий приёмки (390 touch и 1440 desktop): выбрать «Мастерскую» → reopen →
  фильтр «Тест» (2 реальные / 2 декоративные строки, `sameRoot=true`, без
  перезапуска открытия) → очистка (выделение «Мастерская» восстановлено по
  `-1001987654322`) → фокус в поиске + уменьшение высоты (клавиатура) на
  390 → поворот 390×844 ↔ 844×390 → Escape (фокус возвращён на
  `.scope-trigger`) → Back через `goBack()` (закрытие + фокус) → Enter
  выбирает «Тестовая» → 10 быстрых reopen/close (макс. 1 корень эффекта,
  после 0 корней/0 canvas, активных GL-контекстов без прироста) → смена
  раздела `#/ai` (панель и эффект закрыты, roots=0). Во всех 5 ширинах
  `panelEffectDiff <= 0.01`, `maxAbsDiff` строк `<= 0.05 px`.

### Закрытие после выбора другого чата: фиксированный портал и reflow подписи

`probe_closing_r0403.py`: выбор «Мастерская» из открытого списка, затем
rAF-замеры закрывающего слоя против pre-selection rect панели/строк; ширина
подписи триггера меняется (reflow: `dx` -23.84 на 320/360/412, -16.78 на
390, -41.01 на 1366/1440), но корень эффекта остаётся на месте панели.
Корень-родитель: до `DIV` (.scope-wrap), после `BODY` (fixed portal).

| Ширина | До: max Δ геометрии закрытия | До: строки max | До: видимые пиксели закрытия (в панели) | После: max Δ геометрии | После: строки max | После: видимые пиксели (в панели) | После: кадров / roots после |
|---:|---:|---:|---:|---:|---:|---:|---|
| 320 | 23.83 px | 23.84 px | 21909 | **0.01 px** | **0.02 px** | **23560** | 9 / 0 |
| 360 | 23.83 px | 23.84 px | 22298 | **0.01 px** | **0.02 px** | **23871** | 10 / 0 |
| 390 | 16.77 px | 16.78 px | 22929 | **0.01 px** | **0.02 px** | **23862** | 9 / 0 |
| 412 | 23.83 px | 23.84 px | 22527 | **0.01 px** | **0.02 px** | **23808** | 7 / 0 |
| 768 | 0.01 px | 0.04 px | 12502 | **0.01 px** | **0.04 px** | **12502** | 8 / 0 |
| 1024 | 0.01 px | 0.04 px | 12502 | **0.01 px** | **0.04 px** | **12502** | 8 / 0 |
| 1366 | 41.01 px | 41.03 px | 9450 | **0.02 px** | **0.04 px** | **11130** | 6 / 0 |
| 1440 | 41.01 px | 41.03 px | 9450 | **0.02 px** | **0.04 px** | **11130** | 1 / 0 |
| Android 390 | 16.77 px | 16.78 px | 22632 | **0.01 px** | **0.02 px** | **23616** | 2 / 0 |

До — предыдущий кандидат `58f06dac2` (root внутри `.scope-wrap`); после —
`87c6b635f` (root fixed на `body`). В закрывающем кадре canvas виден внутри
pre-selection области панели; `afterRoots=0`, `afterPanel=false`, выбранная
область «Мастерская» (`-1001987654322`). Кадры:
`frames/closing_{before,after}_{width}_canvas.png`, скриншоты
`shots/closing_*`; сырые rAF-сэмплы — `raw/closing_{before,after}.json`.

### Android WebView-эмуляция (UA Android 14, DPR 2.625, не-нативный `DIV` host)

| | panel↔effect | строки | пиксели у кнопки / в панели | выбор после tap/reopen | фильтр | Escape |
|---|---:|---:|---:|---|---|---|
| До | 574.27 px | 612.83 px | 41 / 0 | реально «Мастерская», эффект «Весь бот» | 2 / 4 | root остаётся |
| После | **0.01 px** | **0.03 px** | **0 / 750** | «Мастерская» в обоих | **2 / 2** | закрыт, фокус на кнопке, roots=0 |

### Reduced motion

После: `data-scope-active-key`/панель работают (4 опции), декоративный слой не
создаётся (`rootCount=0`); до: `rootCount=1`. Реальный список остаётся
интерактивным.

## Изменённые файлы

`web/app.js`, `web/index.html`, `web/static/neural/neural-console.js`,
`web/static/neural/neural.css`,
`web/static/neural/vendor/canvas-ui/src/ParticleSelectVanilla.ts`,
`web/static/neural/vendor/canvas-ui.js`,
`web/static/neural/vendor/canvas-ui/PROVENANCE.md`,
`tests/js/admin_ui_r2_corrective_04_r0403_test.js`.
Evidence: `plans/features/r04-03/evidence/**`.

## Регрессия и проверки

- `node --check` `neural-console.js` / `app.js` — OK.
- `node tests/js/admin_ui_r2_corrective_04_r0403_test.js` — OK; также зелёные:
  `admin_ui_r2_corrective_03_test`, `admin_ui_r2_full_migration_test`,
  `admin_ui_r2_effect_fidelity_test`, `admin_ui_r2_corrective_test`,
  `admin_ui_r2_round2_regressions_test`, `asap_ui02_delta_test`,
  `round1025_scope_selector_test`, `evol_w7_nav_test` (9/9).
- `git diff --check` (полный диапазон `382df0055..HEAD`) — clean; в
  `raw/provenance_verify.txt` и генераторе обрезаны trailing whitespace,
  устаревший corrective-03 bundle hash удалён из `PROVENANCE.md` (current
  bundle hash `0c8c1bbd…` остался в corrective-04 таблице).
- `scripts/verify_provenance.py` — `raw/provenance_verify.txt`: patch
  forward/reverse OK, esbuild 0.28.2 rebuild byte-identical
  (`canvas-ui.js` `0c8c1bbd…`), SHA256SUMS/PROVENANCE совпадают.
- Python targeted (`test_admin_ui_r2_corrective.py`,
  `test_admin_ui_r2_corrective_02.py`, `test_webapp_asap_ui02_delta.py`,
  `test_webapp_evol_w7_nav.py`, `test_scope_selector_round1025.py`):
  74 passed, 3 failed — только pre-existing устаревшие проверки base:
  `z-index:40/60/80` в неизменённом `web/static/app.css` (строки 2071/8745/
  10644 present и в base `382df0055`), отсутствующий старый маркер
  «Пока нечего показать…» и `<div class="hub-title">Модули</div>` в base
  index (подробности в `raw/tests_summary.txt`).

## Остатки / ограничения

- Headless SwiftShader (программный WebGL) — аппаратная плавность и реальный
  GPU не измерялись; `open_frame` фиксирует несколько первых видимых rAF, на
  медленном программном рендере первый кадр может быть единственным.
- Реальный Telegram Android WebView / Telegram Desktop и живые жесты не
  проверялись в этой сессии Builder (нет авторизованного устройства/сессии;
  production и Telegram не затрагивались); Android WebView проверен
  эмуляцией не-нативного пути (`DIV` host, UA Android, DPR 2.625).
- Декоративная копия намеренно не захватывает содержимое поля поиска и не
  содержит input/ролей; она следует геометрии панели/строк и очищается после
  открытия/закрытия. Исторический corrective-03 patch ParticleSelect помечен
  historical в `PROVENANCE.md`; действующий cumulative patch —
  `provenance/canvas-ui-ParticleSelectVanilla.ts.r0403.patch`.
