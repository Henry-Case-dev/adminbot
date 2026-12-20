# R04-06 — интеграция, релиз 2.58.371 и комбинированная проверка

**Ветка:** `release/2.58.371-r04`
**База:** `382df005505f8198b5255a1c8a0d6b2a32d0d422` (master = deployed 2.58.370 `591674872` + evidence delta)
**Product integration fixes:** `42e705ea7b1fd86aa37060bc4a79b92d861344e6` (tree `5f9d402e27dd8bd402ed70481d063245615f6e51`, heartbeat metrics) и **`66e9ee96c1f8cbf8426107863789d7bef0270632`** (tree `cc38eecce5a0f03fdd6f6b3d4a7a20218aa7ff59`, Shop Particle Scroll N1)
**Release metadata commit:** `28234557dbd2ef56a1e6cf87e9a3f8b4e449d129` (tree `90c762819b02d3dc0150e96861bf34da3f3b8397`) — APP_VERSION **2.58.371**
**Evidence commit:** HEAD `release/2.58.371-r04` после коммита этого каталога (только evidence/docs/provenance/meta delta поверх `66e9ee96c`; runtime/web/services/config/tests идентичны `66e9ee96c`)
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
| R04-06 | интеграция | `42e705ea7b1fd86aa37060bc4a79b92d861344e6`, `66e9ee96c1f8cbf8426107863789d7bef0270632` | — | Слияние, совместимость метрик шрифта (`text-rendering`/`font-variant-emoji`), исправление Shop Particle Scroll N1 (карточки/заголовок/баланс как контентные блоки; long no-bg не пропускается), версия 2.58.371, provenance, комбинированная rendered-проба + Shop before/after, release evidence |

Конфликт слияния был только в `web/static/neural/vendor/canvas-ui/PROVENANCE.md`: объединены R04-01 и R04-03 записи; `web/static/neural/vendor/canvas-ui.js` пересобран из общего `src/` (содержит оба патча ParticleScroll + ParticleSelect, SHA-256 `9cfcc7a8ab048d70d7ea6ff9cb3c2f76def060886845e76e77b2a6d3014bd782`). `ascii-rest.js` (heartbeat R04-02) — `10d712183cca175418cc48084338c09d88dd867d4295870747a34c111d8aa186`.

## Интеграционное исправление совместимости (R04-06)

- **Сценарий/причина:** при финальной комбинированной пробе в Chromium 160 `_measureHeartbeatCell` измерял ширину глифа без `text-rendering`, а реальный `.hb-ascii` рендерился с `text-rendering: geometricPrecision`: 7px против 7.234375px на глиф. В результате `cols` завышались на 2–3, `scrollWidth > clientWidth` (до 15px) и правый край мог обрезаться. Принятая R04-02 evidence снималась на Chromium 156, где расхождение не проявлялось.
- **Исправление:** в `web/app.js` проба метрик (`_measureHeartbeatCell` и вспомогательный `measureChPx`) копирует `text-rendering` и `font-variant-emoji` вычисленного стиля; поведение/раскладка R04-02 сохранены. `tests/js/admin_ui_r2_corrective_04_heartbeat_test.js` дополнен проверкой переноса этих свойств.
- **Проверка:** на Chromium 160 `hbCh=7.234375`, `cols` снова совпадают с принятыми R04-02 значениями (320→32, 360→38, 390→42, 412→45, 640→75, 768→88, 1024→54, 1366→65, 1432→71, 1440→72, 1600→84), `fits=true` на всех ширинах; transition pairs 599/600/639/640/641/1023/1024/1025/1431/1432/1433 проверены той же combined-пробой (`vmCell=measuredCell=7.234375`, one element).

### Shop Particle Scroll N1 (independent visual blocker) — `66e9ee96c`

- **Сценарий/подтверждённая причина:** на `#/shop` 390px оверлей виден и `.shop-grid` замаскирован, но source alpha пуст (`nonzeroPct=0, opaquePct=0, maxAlphaRunPx=0`) active/cold/recovery и всех quality 0/1/2/0; на 320px `masks=0`, `cacheShapes={}`. Причины: (1) `.shop-grid` — длинный блок без собственного фона, `_buildScrollBlocks` (`stripOnly`) пропускал его целиком; (2) на 390/1440 `.shop-card` — вложенные `<button>`, которые `stripContentOnlyClone` скрывает для сохранения нативных контролов, поэтому снимок `.shop-grid` прозрачен. Нативный текст оставался читаемым (не было прямоугольной подложки/двойного текста), но частицы/форма контента на Shop отсутствовали.
- **Исправление:** `SCROLL_BLOCK_SELECTOR` использует реальные контентные блоки `.shop-head`, `.shop-balance`, `.shop-card` вместо обёртки `.shop-grid` (корневая кнопка карточки участвует как контентный блок, вложенные controls остаются native/excluded); `stripOnly` больше не пропускает длинные контейнеры без surface background — они делятся на content-only strips (или fallback-блок целиком). R04-01 clone/mask/invalidation/settle поведение сохранено.
- **До/после (`raw/shop_scroll_before.json` commit dc30846b8: 9/33; `raw/shop_scroll_after.json` commit 66e9ee96c: 121/121):** after 320/360/390/412/640/768/1024/1366/1432/1440/1600 — warm snapshots карточек/шапки/баланса (320: 4 видимых карточки+head/balance=6; 390/1440: 6 карточек+head/balance=8), active source `nonzeroPct 2.436 (320) / 2.602 (390) / 2.785 (1440)`, `opaquePct 0`, `fullWidthOpaqueRowsPct 0`, `maxAlphaRunPx 12–17`, маски на `.shop-card`, masked card text `rgba(0,0,0,0)`, нативные кнопки header/balance fill==color и raster hole alpha 0 (4050/3649 px), title/price snapshot alpha >0 (224/218 px), cold `masks=0/nonzero=0` + live fill `rgb(233,235,239)`, recovery snapshot 8 + nonzero >0, quality 0/1/2/0: 320 `2.436/2.990/2.828/2.436`, 390 `2.602/3.210/3.064/2.602`, 1440 `2.362/2.732/2.785/2.362` masks≥1/full0; mutation инвалидирует stale слой, новый текст читаем.
- **Регрессия/evidence:** `tests/test_r04_06_shop_scroll_regression.py` — 3 passed (320/390/1440); `scripts/probe_shop_scroll.py`; `frames/shop_{before,after}_{320,390,1440}_frame_{1..3}.jpg`; `shots/shop_{before,after}_*`; combined probe Shop section (`shots/combined_shop_*`).

## Комбинированная rendered-проба

Финальный кандидат (`28234557d`, runtime идентичен) проверен собственной пробой `scripts/probe_combined.py` с собственным loopback-фикстуром `scripts/fixture_server.py` (синтетические данные, без production/Telegram/секретов/CRN/случайных значений/переписки) на реальных `web/`:

- **Итог:** **164/164 проверок PASS**, `raw/combined_probe.json` (`base_commit=66e9ee96c1f8cbf8426107863789d7bef0270632`, `product_version=2.58.371`, `fixture_sha256` зафиксирован).
- **Ширины/переходы:** 320, 360, 390, 412, 640, 768, 1024, 1366, 1432, 1440, 1600 CSS px + transition pairs 599/600/639/640/641/1023/1024/1025/1431/1432/1433 (принятые колонки 70/70/75/75/76/123/54/54/71/71/72, один `.hb-ascii`, `fits=true`, `vmCell=measuredCell=7.234375`, `text-rendering=geometricprecision`). На всех: нет горизонтального переполнения, heartbeat валиден, карта ready (48/52), Particle Select `panel↔effect ≤0.02px`, строки `≤0.03px`, один listbox/0 ролей, Random ready/3 строки/карточки/LfDR; **Shop section 320/390/1440** — warm snapshots, active content-shape, cold live, recovery, quality 0/1/2/0.
- **R04-01 Scroll:** 1440/390/320 — content-shaped snapshots, `clipPath=none`, `fullWidthOpaqueRowsPct=0`, маски только активные, native inputs не маскируются, settle очищает; **Shop N1** дополнительно проверен отдельной before/after пробой и combined Shop section.
- **R04-04 QRNG:** LfDR-проверка `доступ проверен` согласована в badge/строке/карточке/результате; явный локальный режим обновляет сводку/цепочку без ложной аварии IBM; ошибок страницы нет.
- **R04-05 Когнитивная карта/сводка:** success, фильтр без `renderer_failed`, fullscreen open/close; 503 карты — компактная локальная строка + повтор, канвас 0, без тоста, summary остаётся success; повтор — ровно 1 новый запрос; summary 503 — error+retry; уход со «Статуса» отменяет запрос и игнорирует поздний ответ; 20 циклов Status↔Modules + scroll — live canvas/context/listeners/rAF/timers/map cache стабильны; 20 циклов open/close Particle Select — roots 0 после закрытия, утечек нет.
- **Скриншоты/кадры:** `shots/combined_*.jpg` (16, включая `combined_shop_*`), `frames/combined_scroll_*_frame.jpg` (3), `frames/shop_*` (18), `shots/shop_*` (24).
- **Синтаксис/статика:** `raw/syntax_checks.txt` — `node --check` 13/13, `compileall`, `git diff --check`, `VERSION_CONTRACT_OK 2.58.371`, `gen_param_registry --check` OK.
- **Provenance:** `raw/provenance.json`, `raw/provenance_verify.txt`, `provenance/SHA256SUMS.txt` — `PROVENANCE_R0406_OK` (26/26 checks); оба vendor-патча forward/reverse/trimmed-diff exact, обе пересборки esbuild 0.28.2 byte-identical, originals/licenses неизменны, canvas-ui содержит оба патча, runtime совпадает с product fix `66e9ee96c`.

## Тесты и prior-регрессии

- **JS targeted:** **27/27 PASS** (`raw/js_tests.txt`) — все 5 R04-наборов, все R03/R02 major suites и QRNG UI/round1037/experience/fullscreen.
- **Python targeted:** **235 passed, 6 failed** (`raw/python_targeted.txt`) — включая новый `test_r04_06_shop_scroll_regression.py` (3 passed), route-contract/F8, R03 critical, R04-01/02/04/05 и R04-03 prior. 6 падений — документированные pre-existing базы (3 в `test_webapp_evol_w11_controls.py`, 3 в `test_webapp_asap_ui02_delta.py`/`test_webapp_evol_w7_nav.py`).
- **Python random/QRNG broad (19 файлов):** **403 passed, 5 failed** (`raw/python_qrng_broad.txt`) — 5 pre-existing базы (user_version 65 vs 48 ×2, pre-existing `map_fingerprint`, Settings defaults count, unmapped reason codes; подтверждено base-логом `r04-04-functional`).
- **Provenance R04-01/R04-03 scripts:** обновлены и проходят на combined bundle (`9cfcc7a8…`); `web/static/neural/vendor/canvas-ui/PROVENANCE.md` хранит исторические R04-01 standalone/c03 записи и актуальные combined hashes.

## Индекс доказательств по дефектам

- **R04-01:** `plans/features/r04-01/evidence/README.md` (сценарий/причина/носители/layers/frames/provenance), независимо: `/workspace/adminbot/evidence/review-source-inputs-admin-ui-r2-corrective-04/r04-01-round2/validation.md` — **PASS** (round-1 B-1/B-2 исправлены; hardware GPU/native Telegram pending).
- **R04-02:** `plans/features/r04-02/evidence/README.md` (до/после, widths/transitions/frames/font/provenance), независимо: `.../r04-02-fresh/validation.md` — **PASS** 289/289 (Chromium 156; на Chromium 160 добавлено интеграционное исправление метрик выше и перепроверено combined-пробой).
- **R04-03:** `plans/features/r04-03/evidence/README.md` (геометрия/строки/закрытие/Android-эмуляция/provenance), независимо: `.../r04-03-round2/validation.md` — **PASS**.
- **R04-04:** `plans/features/r04-04/evidence/README.md` + `diagnostics.md` + `raw/production_diagnostics.json` (обезличенная трасса, матрица 10 сценариев, rendered before/after/interactions), независимо: `.../r04-04-round3/validation.md` — **PASS** (81/81 + 19/19; live production pending).
- **R04-05:** `plans/features/r04-05/evidence/README.md` + `benchmarks/*.json` + `before/after/report.json` + `POSTDEPLOY-R04-06.md`, независимо: `.../r04-05-fresh/validation.md` — **PASS** (timings/equivalence/cache/RBAC/rendered; production live pending).
- **R04-06:** этот каталог (`scripts/` включая `probe_combined.py`, `probe_shop_scroll.py`, `verify_provenance_r0406.py`; `raw/` включая `combined_probe.json`, `shop_scroll_{before,after}.json`, `provenance.json`; `shots/`, `frames/`, `provenance/`) + `evidence/release-2.58.371-admin-ui-r2-corrective-04/README.md`.

## Честные ограничения

- Локальные пробы — headless Chromium/SwiftShader (программный WebGL2), не аппаратный GPU и не реальный Telegram Android/Desktop/Mini App; hardware smoothness, реальная touch-инерция/клавиатура/Back/поворот, Android WebView glyphs и живой production остаются на postdeploy live-проверку Orchestrator/Reviewer/DevOps.
- R04-04: production IBM остаётся недоступен по доступу ключа к экземпляру, пустой резерв `[]` оставлен осознанно; реальный production LfDR endpoint и подтверждение рабочей выдачи через потребителя не выполнялись в этой задаче.
- R04-05: production cold/warm timing и кеш требуют postdeploy-проверки; ранее SSH recon получил `Permission denied (publickey,password)` — повторы не выполнялись.
- Деплой не выполнялся; workflow не завершался.
