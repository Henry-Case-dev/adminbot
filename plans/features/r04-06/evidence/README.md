# R04-06 — интеграция, релиз 2.58.371 и комбинированная проверка

**Ветка:** `release/2.58.371-r04`
**База:** `382df005505f8198b5255a1c8a0d6b2a32d0d422` (master = deployed 2.58.370 `591674872` + evidence delta)
**Product integration fix:** `42e705ea7b1fd86aa37060bc4a79b92d861344e6` (tree `5f9d402e27dd8bd402ed70481d063245615f6e51`)
**Release metadata commit:** `28234557dbd2ef56a1e6cf87e9a3f8b4e449d129` (tree `90c762819b02d3dc0150e96861bf34da3f3b8397`) — APP_VERSION **2.58.371**
**Evidence commit:** HEAD `release/2.58.371-r04` после коммита этого каталога (только evidence/docs/provenance delta поверх `28234557d`; runtime/web/services/config/tests идентичны)
**Предыдущие откаты:** production 2.58.370 `5916748721ed0b97a3010896b46de8d5be0dce48`; 2.58.369 `b47fe8682790d2224d04da2c8050e35205934cde`; 2.58.368 `c908592066de96800288947552d0ad5fdc09914e`
**Спецификация:** `plans/ADMINBOT-UI-R2-CORRECTIVE-SPEC-04.md`

## Что интегрировано

Все пять принятых ветвей слиты в `release/2.58.371-r04` merge-коммитами без потери исправлений и evidence:

| ID | Ветка / HEAD | Product commit | Merge commit | Краткий результат |
|---|---|---|---|---|
| R04-01 | `feature/r04-01-scroll-shape` / `f175a6e54973ed836b252b1c4fcb2ece942780db` | `793a1f9a69f5936a35b6819fbdec52fc32b7919c` | `2e6b6f331` | Particle Scroll: прозрачная форма контента без прямоугольной подложки/отсечки, сохранение нативных controls/inputs, защита от устаревших in-flight снимков |
| R04-02 | `feature/r04-02-heartbeat` / `3d01a50b8de8c4edfa8b7beca313bde211a5d462` | `a0449ec56356f77e743110d767586b80b8489b28` | `bb17e5344` | Сердцебиение: адаптивная wide/compact геометрия, self-hosted моно-субсет, раздельные число/сердце/пустая строка, единый бейдж, синхронизация пульса с генератором, честные состояния/подсказка |
| R04-03 | `feature/r04-03-select-effect` / `4ef0ef29e90f3cf84e4b0b43e5ff87616ea08469` | `87c6b635f654c01862852cdbe43bb43a166be2e6` | `63d8e7761` | Particle Select: пассивное зеркало фактической панели/строк в fixed-портале, один интерактивный список, стабильные ID, relayout на поиск/клавиатуру/поворот/скролл; общие исправления нативных селектов |
| R04-04 | `feature/r04-04-qrng` / `f2dbdba5fa2f4bf971d8aba1b90ffe4b2f2e167a` | `ba61d5e00f5038d53632bd32de317bb0ce65a731` | `90fbe85bc` | QRNG: рабочие проверки LfDR через `/api/random/test`, диагностика/выбор режима и цепочки, причины переходов по фактическим провайдерам, fingerprint-bound проверки, `mode=inherit`, адаптивные карточки |
| R04-05 | `feature/r04-05-cognitive-map` / `a93e29ecc123f7a3f92d21eadfc74debe1092e66` | `a93e29ecc123f7a3f92d21eadfc74debe1092e66` | `918c198f4` | Когнитивная карта: SQL `graph_snapshot` + scoped 15s cache, независимый запуск, abort при уходе, локальная ошибка/повтор без глобального тоста, независимая сводка/счётчики, фильтр без `renderer_failed` |
| R04-06 | интеграция | `42e705ea7b1fd86aa37060bc4a79b92d861344e6` | — | Слияние, совместимость метрик шрифта (`text-rendering`/`font-variant-emoji`), версия 2.58.371, provenance, комбинированная rendered-проба, release evidence |

Конфликт слияния был только в `web/static/neural/vendor/canvas-ui/PROVENANCE.md`: объединены R04-01 и R04-03 записи; `web/static/neural/vendor/canvas-ui.js` пересобран из общего `src/` (содержит оба патча ParticleScroll + ParticleSelect, SHA-256 `9cfcc7a8ab048d70d7ea6ff9cb3c2f76def060886845e76e77b2a6d3014bd782`). `ascii-rest.js` (heartbeat R04-02) — `10d712183cca175418cc48084338c09d88dd867d4295870747a34c111d8aa186`.

## Интеграционное исправление совместимости (R04-06)

- **Сценарий/причина:** при финальной комбинированной пробе в Chromium 160 `_measureHeartbeatCell` измерял ширину глифа без `text-rendering`, а реальный `.hb-ascii` рендерился с `text-rendering: geometricPrecision`: 7px против 7.234375px на глиф. В результате `cols` завышались на 2–3, `scrollWidth > clientWidth` (до 15px) и правый край мог обрезаться. Принятая R04-02 evidence снималась на Chromium 156, где расхождение не проявлялось.
- **Исправление:** в `web/app.js` проба метрик (`_measureHeartbeatCell` и вспомогательный `measureChPx`) копирует `text-rendering` и `font-variant-emoji` вычисленного стиля; поведение/раскладка R04-02 сохранены. `tests/js/admin_ui_r2_corrective_04_heartbeat_test.js` дополнен проверкой переноса этих свойств.
- **Проверка:** на Chromium 160 `hbCh=7.234375`, `cols` снова совпадают с принятыми R04-02 значениями (320→32, 360→38, 390→42, 412→45, 640→75, 768→88, 1024→54, 1366→65, 1432→71, 1440→72, 1600→84), `fits=true` на всех ширинах.

## Комбинированная rendered-проба

Финальный кандидат (`28234557d`, runtime идентичен) проверен собственной пробой `scripts/probe_combined.py` с собственным loopback-фикстуром `scripts/fixture_server.py` (синтетические данные, без production/Telegram/секретов/CRN/случайных значений/переписки) на реальных `web/`:

- **Итог:** **122/122 проверок PASS**, `raw/combined_probe.json` (`base_commit=28234557d...`, `product_version=2.58.371`, `fixture_sha256` зафиксирован).
- **Ширины/переходы:** 320, 360, 390, 412, 640, 768, 1024, 1366, 1432, 1440, 1600 CSS px. На всех: нет горизонтального переполнения, heartbeat `fits` и валидная геометрия (15/28 строк, единый `CPU %`, пустые строки, без пересечения чисел/сердца, один badge), карта `ready` (48 узлов/52 ребра, canvas), Particle Select `panel↔effect ≤0.02px`, строки `≤0.03px`, один видимый `listbox`, 0 декоративных ролей/input-ов, корректное закрытие; Random `ready`, 3 строки сводки, карточки IBM/ANU/LfDR без обрезки, LfDR-кнопка активна.
- **R04-01 Scroll:** 1440/390/320 — только content-shaped snapshots (без legacy/прямоугольной заливки), `clipPath=none`, `fullWidthOpaqueRowsPct=0`, `nonzeroPct 0.44/6.10/6.35`, маски только на активной фазе, native inputs не маскируются, settle очищает overlay/маски.
- **R04-04 QRNG:** LfDR-проверка `доступ проверен` согласована в badge/строке/карточке/результате; явный локальный режим обновляет сводку/цепочку без ложной аварии IBM; ошибок страницы нет.
- **R04-05 Когнитивная карта/сводка:** success, фильтр без `renderer_failed`, fullscreen open/close; 503 карты — компактная локальная строка + повтор, канвас 0, без тоста, summary остаётся success; повтор — ровно 1 новый запрос; summary 503 — error+retry; уход со «Статуса» отменяет запрос и игнорирует поздний ответ; 20 циклов Status↔Modules + scroll — live canvas/context/listeners/rAF/timers/map cache стабильны; 20 циклов open/close Particle Select — roots 0 после закрытия, утечек нет.
- **Скриншоты/кадры:** `shots/combined_*.jpg` (13), `frames/combined_scroll_*_frame.jpg` (3).
- **Синтаксис/статика:** `raw/syntax_checks.txt` — `node --check` 13/13, `compileall`, `git diff --check`, `VERSION_CONTRACT_OK 2.58.371`, `gen_param_registry --check` OK.
- **Provenance:** `raw/provenance.json`, `raw/provenance_verify.txt`, `provenance/SHA256SUMS.txt` — `PROVENANCE_R0406_OK`; оба vendor-патча forward/reverse/trimmed-diff exact, обе пересборки esbuild 0.28.2 byte-identical, originals/licenses неизменны, canvas-ui содержит оба патча.

## Тесты и prior-регрессии

- **JS targeted:** **27/27 PASS** (`raw/js_tests.txt`) — все 5 R04-наборов, все R03/R02 major suites и QRNG UI/round1037/experience/fullscreen.
- **Python targeted:** **232 passed, 6 failed** (`raw/python_targeted.txt`) — все R04-01/02/04/05 тесты, route-contract/F8 `test_blockE_f8_check_green_and_baselines`, R03 critical, R04-03 prior. 6 падений — документированные pre-existing базы (3 в `test_webapp_evol_w11_controls.py`: token/100vh/obsolete live selector; 3 в `test_webapp_asap_ui02_delta.py`/`test_webapp_evol_w7_nav.py`: z-index 40/60/80 и старые маркеры `index.html`), идентичные записи в `plans/features/r04-03/evidence/raw/tests_summary.txt` и `plans/features/admin-ui-r2-corrective-03/evidence/raw/tests_summary.txt`.
- **Python random/QRNG broad (19 файлов):** **403 passed, 5 failed** (`raw/python_qrng_broad.txt`) — 5 pre-existing базы (user_version 65 vs 48 ×2, pre-existing `map_fingerprint`, Settings defaults count, unmapped reason codes; подтверждено base-логом `r04-04-functional`).
- **Provenance R04-01/R04-03 scripts:** обновлены и проходят на combined bundle (`9cfcc7a8…`); `web/static/neural/vendor/canvas-ui/PROVENANCE.md` хранит исторические R04-01 standalone/c03 записи и актуальные combined hashes.

## Индекс доказательств по дефектам

- **R04-01:** `plans/features/r04-01/evidence/README.md` (сценарий/причина/носители/layers/frames/provenance), независимо: `/workspace/adminbot/evidence/review-source-inputs-admin-ui-r2-corrective-04/r04-01-round2/validation.md` — **PASS** (round-1 B-1/B-2 исправлены; hardware GPU/native Telegram pending).
- **R04-02:** `plans/features/r04-02/evidence/README.md` (до/после, widths/transitions/frames/font/provenance), независимо: `.../r04-02-fresh/validation.md` — **PASS** 289/289 (Chromium 156; на Chromium 160 добавлено интеграционное исправление метрик выше и перепроверено combined-пробой).
- **R04-03:** `plans/features/r04-03/evidence/README.md` (геометрия/строки/закрытие/Android-эмуляция/provenance), независимо: `.../r04-03-round2/validation.md` — **PASS**.
- **R04-04:** `plans/features/r04-04/evidence/README.md` + `diagnostics.md` + `raw/production_diagnostics.json` (обезличенная трасса, матрица 10 сценариев, rendered before/after/interactions), независимо: `.../r04-04-round3/validation.md` — **PASS** (81/81 + 19/19; live production pending).
- **R04-05:** `plans/features/r04-05/evidence/README.md` + `benchmarks/*.json` + `before/after/report.json` + `POSTDEPLOY-R04-06.md`, независимо: `.../r04-05-fresh/validation.md` — **PASS** (timings/equivalence/cache/RBAC/rendered; production live pending).
- **R04-06:** этот каталог (`scripts/`, `raw/`, `shots/`, `frames/`, `provenance/`) + `evidence/release-2.58.371-admin-ui-r2-corrective-04/README.md`.

## Честные ограничения

- Локальные пробы — headless Chromium/SwiftShader (программный WebGL2), не аппаратный GPU и не реальный Telegram Android/Desktop/Mini App; hardware smoothness, реальная touch-инерция/клавиатура/Back/поворот, Android WebView glyphs и живой production остаются на postdeploy live-проверку Orchestrator/Reviewer/DevOps.
- R04-04: production IBM остаётся недоступен по доступу ключа к экземпляру, пустой резерв `[]` оставлен осознанно; реальный production LfDR endpoint и подтверждение рабочей выдачи через потребителя не выполнялись в этой задаче.
- R04-05: production cold/warm timing и кеш требуют postdeploy-проверки; ранее SSH recon получил `Permission denied (publickey,password)` — повторы не выполнялись.
- Деплой не выполнялся; workflow не завершался.
