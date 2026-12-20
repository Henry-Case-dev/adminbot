# R04-02 — Сердцебиение: геометрия, фаза и смысл (ADMIN-UI-R2-CORRECTIVE-04)

## Идентичность и границы

- Ветка: `feature/r04-02-heartbeat`
- База: `382df005505f8198b5255a1c8a0d6b2a32d0d422` (master = развёрнутая 2.58.370 `591674872` + evidence-only delta; продукт 2.58.370)
- Product commit: `a0449ec56356f77e743110d767586b80b8489b28` (`fix(web): R04-02 heartbeat geometry, pulse sync and font metrics`)
- Evidence commit: HEAD этого каталога (см. `git log -1 -- plans/features/r04-02/evidence`), без изменения версии/деплоя.
- В изолированном loopback fixture и headless Chromium/SwiftShader; production, Telegram, Stars, gateway/profile и `/workspace/adminbot/evidence/review-source-inputs-*` не затрагивались. Секретов/PII нет.
- Фикстура переиспользована существующая: `plans/features/admin-ui-r2-corrective-03/evidence/scripts/fixture_server.py --root <worktree>` (SHA-256 зафиксирован в `raw/probe_r04_02.json`).

## Сценарий, подтверждённые причины и исправление

| Дефект (сценарий из ТЗ) | Подтверждённая причина | Изменение | Наблюдаемый результат до → после |
|---|---|---|---|
| Android/узкая колонка: крупное число касается сердца, общего силуэта; CPU и % разнесены | `heartbeat.ts`: compact digits `topR+2…+6`, heart `topR+7`, `totalRows = rows+1+10` без нижнего отступа; label `CPU` и `%` по краям панели | Compact: `heart` ≥ `topR+8` (фактически `24..26` при `topR=16`), добавлена полностью пустая строка `23`, `totalRows = topR+12 = 28` с нижним отступом `27`; label `"CPU %"` центрирован; график на всю ширину `0..cols-1`, тонкий разделитель — одна строка на всю ширину | `390`: строки 26→28, digits 18–22, пустая 23, heart 24–26, отступ 27; за 201 фазу × 9 значений (0,7,10,44,51,88,99,100,missing) пересечений/обрезки нет |
| Широкий экран: пустота справа от виджета, разделитель/панель, «CPU … %» по разным краям | Жёсткие 72 колонки не учитывали реальную ширину; `x=2`, `CPU` слева в панели, `%` справа; на 860px контейнер 733px, текст занимал 520px → 212.8px пустоты | `heartbeatAsciiOpts`: раскладка и число колонок из измеренных `neuralHbFitPx`/`neuralHbChPx` (загруженный шрифт), wide при ≥72 колонках, compact ниже; wide: график слева, вертикальный разделитель, справа центрированная единая группа `CPU %` / число / сердце; `X0=1`, без хвостовой пустой колонки; график расширяется на доступную ширину | 860: cols 72→101, пустота справа 212.8px→2.3px; 768: 101→88 wide; 1440: 72; label `CPU %` одной группой; 1600: 84 колонки |
| Повтор «норма» / «Норма» / «нагрузка в норме 43%», ниже 51, в Сервере 51,1% | В заголовке одновременно badge и `health-status-line`; big number/tooltip из округлённого CPU/старой серии; tooltip терял точное значение | Один `.badge` у заголовка; в healthy строка `health-status-line` скрыта (`v-if="heartbeat.state !== 'healthy'"`); tooltip: точный CPU `51.1%`, время `20.12.2026, …`, `Общая нагрузка: 61% — сглаженная оценка по CPU, RAM и диску`, `ЭКГ декоративна · не история CPU`; big number и Сервер используют один и тот же `statusData.server.cpu_percent` (0 — реальный ноль, `null` — нет образца; удалён loadavg-подхим и `Number(null)===0`) | healthy не повторяет причину; 0/7/10/44/51/88/99/100 дают соответствующие block-цифры; missing → `—`; 51.1% в Сервере и `51` block-цифрой |
| Сердце билось отдельным `t % 1.4`, не совпадая с пиком ЭКГ | Отдельный цикл `const c = t % 1.4` в рендере | `pulseFrame(H)` использует штатный генератор: контрольная точка — write-head трассы, пик проходит её при `H = rAt(n)`; фаза от `t`/координатора, не от значения; при обновлении числа/смене раскладки `a.t` сохраняется | Интервалы максимума сердца ~0.80–0.88с (как 72 bpm генератора), onset каждого максимума совпадает с `╷` в head-колонке; update 51→88 не сбрасывает `t`; wide/compact имеют одну фазу |
| Потеря данных/критично/выключено: ложная здоровая пульсация; причины не различались | `activeState` не учитывал все причины; HTTP-ошибка давала общий `missing` | Причины: отсутствие образца (`нет данных`/`нет состояния бота`/`нет данных телеметрии`/`метрик нет`), устаревание (`телеметрия устарела`/`нет отметки времени`), недоступность (`статус недоступен` при HTTP/сетевой ошибке), критическая нагрузка (`критическая нагрузка N%`/`бот не работает`), отключение (`бот остановлен (не авария)`); для unknown/disabled/critical/offline/unavailable/missing нет волны и здоровая пульсация остановлена (статичная сетка + rest-heart) | 0/7/10/44/51 healthy; 88 warning (`внимание` + reason); 99/100 critical; missing/stale/unavailable/disabled — no waveInk, dash/значение по смыслу, причина в header; после восстановления — healthy |
| Android WebView: разная ширина линий/блоков/пробелов, лигатуры/эмодзи, стыки при дробном масштабе, сжатие карточки | Системный fallback-шрифт мог подставлять символы другой ширины; дробный line-height; опасность transform-scale | Self-hosted subset `heartbeat-mono.woff2` (DejaVu Sans Mono, Bitstream Vera license, family `Adminbot Heartbeat Mono`, ~14.8KB) только с ASCII/·/—/box/block; `white-space:pre`, `overflow-wrap:normal`, `word-break:normal`, `font-variant-ligatures:none`, `font-feature-settings:"liga" 0,"calt" 0,"clig" 0`, `font-kerning:none`, `font-variant-emoji:text`, `transform:none`; целочисленный `line-height:13px`; 12px кегль; метрики меряются по загруженному шрифту и пересчитываются на `document.fonts.ready`/resize/ResizeObserver | В Chromium ширина `│ ─ █ ▄ ▀ ╭╮╰╯ ╷┴ · — space 0 %` одинакова (spread 0.00px); при DPR 1.5 длинные вертикальные прогоны без швов: 157px (8 строк пика) и 100px (5 строк block-цифр) |

## Изменённые файлы

- `web/static/neural/vendor/ascii-rest/src/pieces/heartbeat.ts` — адаптация real-mode (геометрия обеих раскладок, общий генератор пиков/сердца, контрольная точка write-head); `original/heartbeat.ts` не изменён.
- `web/static/neural/vendor/ascii-rest.js` — пересобранный esbuild-бандл (байт-идентичный rebuild).
- `web/static/neural/vendor/ascii-rest/PROVENANCE.md` — R04-02 патч/хеши/шрифт, исторический R03 отмечен.
- `web/static/fonts/heartbeat-mono.woff2`, `web/static/fonts/LICENSE-dejavu-sans-mono.txt` — субсет и лицензия.
- `web/static/neural/neural.css` — `@font-face`, запрет переносов/лигатур/подмены, клеточная геометрия, без transform-scale.
- `web/app.js` — измерение фактической ширины/метрик шрифта, переходы 72 колонки, ResizeObserver/document.fonts, точный CPU из того же образца, причины состояний, tooltip.
- `web/index.html` — один badge, скрытие дублирующей строки в normal, пояснение сглаженной нагрузки/декоративности ЭКГ в tooltip.
- `tests/js/admin_ui_r2_corrective_04_heartbeat_test.js`, `tests/test_admin_ui_r2_corrective_04_heartbeat.py` — автоматическая регрессия.
- `plans/features/r04-02/evidence/**` — скрипты, raw, до/после кадры, frame-серии, provenance.

## Проверки и результаты

- `node tests/js/admin_ui_r2_corrective_04_heartbeat_test.js` → `ADMIN-UI-R2-CORRECTIVE-04-HEARTBEAT-OK`: занятые строки каждой фазы (201 кадр = 8.04с, >3 проходов) × 9 значений в wide и compact; ширина строк; отсутствие пересечений; пустая строка/нижний отступ; связность всех пиков/ступенек кроме движущегося зазора; синхронизация сердца с `rAt`/head; состояния/причины; app-функции `heartbeatSample`/`_heartbeatTransition`/`_applyHeartbeatSample`/`_handleStatusError`/`heartbeatAsciiOpts`/`heartbeatTip`/`heartbeatAria`; HTML/CSS/копирайт.
- `pytest -q tests/test_admin_ui_r2_corrective_04_heartbeat.py` → passed.
- Релевантные существующие: `admin_ui_r2_ascii_addendum_test.js` OK, `admin_ui_r2_corrective_03_test.js` OK, `admin_ui_r2_live_fix_03_test.js` OK, `round1025_hotfix6_lens_heartbeat_shell_test.js` OK, `evol032_health_glass_test.js` OK, `admin_ui_r2_full_migration_test.js` OK, `round1025_f11_status_grid_test.js` OK; `pytest` `test_admin_ui_r2_corrective*.py`, `test_webapp_hotfix6_round1025.py::TestAreaC`, heartbeat-тесты `w10`/`w13`/`w14` passed. Ранее замеченные несвязанные падения (`round1025_hotfix7` version pin 2.58.255, `routing_test` providerGrouped, старые `w10`/`w14` проверки загрузки/чекбоксов) не относятся к diff (не трогались).
- `node --check web/app.js`, `node --check web/static/neural/vendor/ascii-rest.js`, `python -m py_compile` скриптов/теста; `git diff --check` чист.
- Provenance: `diff -u --label ...` → `ascii-rest-heartbeat.ts.r04.patch`; reverse/forward `patch -p0` на копии `src/` воспроизводит exact original/src; `npx --no-install esbuild ...` → byte-identical `ascii-rest.js`; SHA-256 в `PROVENANCE.md` и `evidence/provenance/SHA256SUMS.txt`.
- Rendered probe: `python .../probe_r04_02.py --port 9561` → **188/188 checks PASS**, `raw/probe_r04_02.json`; запуск на чистом product commit `a0449ec56` (`worktree_status_at_start: []`).
  - Ширины 320/360/390/412/768/860/1024/1366/1440/1600 + 600/639/640/641/650/1023/1025/1431/1432/1433: все `fits`, нет `doc/main overflow`, `cols == floor((hbPx-1)/hbCh)` (точность ±1), `compact == (cols < 72)`.
  - Переходы: около 640 — 600 compact (70) → 639/640 wide (75); около 1024 — 1023 wide (123, одноколоночный CSS) → 1024 compact (54); около 1432 — 1431/1432 compact (71) → 1433 wide (72). Порог следует фактической ширине/метрикам шрифта, поэтому около 640 он сдвинут к реальной вместимости 72 колонок.
  - Resize без перезагрузки: `window.__probeToken` один и тот же на всех 20 ширинах, `coordinator.t` монотонно растёт без сброса.
  - Tooltip: mouse hover/leave, Enter/Escape; touch tap на 390/Dpr1.5 открывает/закрывает вне; текст `CPU: 51.1%`, `Общая нагрузка: 61% — сглаженная оценка…`, `ЭКГ декоративна`, дата/время; z=55, не перекрывает трассу, в границах viewport.
  - Возврат из фона (эмуляция `document.hidden` + `visibilitychange`, не реальный сон ОС): `t` на паузе не растёт (2.1189→2.1189), после возврата +0.883с без скачка фона, state healthy/51.1, layout валиден.
  - Значения 0/7/10/44/51/88/99/100/missing + stale/unavailable/disabled: реальные DOM-состояния, причины, badge/health-line, dash при отсутствии, остановка волны; HTTP 503 показывает существующее error-окно с причиной/«Повторить», затем восстановление; disabled/ warning/ critical/warning протестированы.
  - Последовательные кадры: 8 wide (7с, >3 проходов 48 колонок/25cps) и 9 compact (5.6с, >3 проходов 42/25) — `frames/r0402_*_seq_*.jpg`, в `raw` хэши/сердца/отсутствие ошибок геометрии; есть 3/2 различных состояния сердца.
  - Дробный DPR 1.5: `shots/r0402_dpr15_390_heartbeat.png`, непрерывные вертикальные прогоны 157px/100px, без 1px-швов.
  - До/после: `python .../probe_before_r04_02.py --port 9562` на base `382df005` → `raw/before_baseline.json`, `shots/r0402_before_heartbeat_{1440,860,390,320}.jpg` (26 строк compact, digits 18–22, heart 23–25 без пустой строки/отступа, `CPU … %` по краям, 860 unused right 212.8px, tooltip CPU округлён `23%`).

## Честные ограничения / остатки

- Реальный Android WebView и Telegram Desktop/Mini App в этом прогоне недоступны: проверено в headless Chromium/SwiftShader (эмуляция, не устройство). Равная ширина глифов гарантирована self-hosted субсетом и измерена в Chromium; фактическую отрисовку Android WebView и живую Telegram-приёмку должен независимо подтвердить Reviewer/живой прогон после доставки.
- «Возврат из фона» эмулирован через `document.hidden`+`visibilitychange`; реальный OS-sleep/Telegram сворачивание не проверялись.
- Headless SwiftShader FPS/производительность не являются обещанием железа; в этом изменении новых таймеров/rAF/режимов качества не добавлено.
- Версия не повышалась, production-деплой не выполнялся (вне задачи этого исполнителя); product SHA и evidence SHA фиксируются в Git.
