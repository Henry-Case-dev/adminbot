# R04-06 — live-fix интеграция 2.58.372 и комбинированная проверка

**Ветка:** `release/2.58.372-r04`
**База:** `382df005505f8198b5255a1c8a0d6b2a32d0d422` (canonical master = deployed 2.58.370 `591674872` + evidence delta); deployed production 2.58.371 `cc53e3ebc222a15c6c5569fbc3a1e846eef33450` (release ancestry `95c718a04`)
**Release metadata commit:** `cce4ccd5688763724b8c75b81be3564cf2ab6810` (tree `5909891fb2ccc95b0a354b95b8c55f0595d14f55`) — APP_VERSION **2.58.372**
**Intermediate integration fix:** `6656ceb55996351598fee5142f3cde5da2e360b8` (tree `1d541e43eb713153a4467250976de5fefec36ae1`)
**Final product integration fix:** `5d4dc38013db94abf70879c23281057279ffbcf1` (tree `002acb751a172616606fc2a4d72862f351a9eeb8`)
**Evidence commit:** HEAD `release/2.58.372-r04` после коммита этого каталога (evidence/docs/provenance/meta-doc-only delta поверх `5d4dc3801`; runtime/web/services/config/tests идентичны)
**Предыдущие откаты:** 2.58.371 `cc53e3ebc`; 2.58.370 `591674872`; 2.58.369 `b47fe8682`; 2.58.368 `c90859206`
**Спецификация:** `plans/ADMINBOT-UI-R2-CORRECTIVE-SPEC-04.md` (R04-01…R04-06)

## Что интегрировано (2.58.372 live-fix)

| ID | Ветка / HEAD | Product commit | Merge commit | Результат |
|---|---|---|---|---|
| R04-04 | `feature/r04-04-qrng` / `e31b02d9b1d6131adb859d7462168b20774f5f4d` | `df0e88d39e2e91134f9ea0316730a0d98731663b` | `42a84b3f2` | Cold Random/Sleep читают только `/api/status/summary` с лёгким read-only `random`-снимком (без ожидания полного `/api/status`; честные loading/error/retry; полный статус для остальных страниц); первый LfDR check немедленно применяет состояние к `statusData.random` и всем полям UI (badge/state/строки/карточка/last-check), durable reload, пулы/пополнения/конфиг не меняются |
| R04-05 | `feature/r04-05-cognitive-map` / `e2127d566f8ab22aa9d096b208a16f768e92df94` | `e2127d566f8ab22aa9d096b208a16f768e92df94` | `4304140f0` | Изолированное read-only SQLite-соединение, singleflight и detail-кеш; `detail=core` строгий упорядоченный префикс-подмножество полной проекции с честными totals/truncated/`full_available`; «Показать больше» грузит `detail=full` только добавляя узлы/связи; маркер `data-cog-core-map`; summary/error/abort/lifecycle сохранены |
| R04-06 | integration fixes | `6656ceb55`, `5d4dc3801` | — | (1) random-only путь не запрашивает `/api/status/logs` (R04-05 независимые счётчики остаются на других страницах); (2) MutationObserver Particle Scroll игнорирует 25fps-обновления нативных ASCII-виджетов (`.nc-ascii*`, `neural-ascii`), чтобы heartbeat не сбрасывал кеш/блоки Scroll; версия 2.58.372, combined probe/evidence/provenance |

Предыдущие принятые исправления 2.58.371 и ранее (R04-01 Particle Scroll, R04-02 Heartbeat, R04-03 Particle Select, R04-04 baseline QRNG, R04-05 baseline map, Shop N1, R03 live-fix, Browser Use) сохранены; `canvas-ui/PROVENANCE.md`/бандлы не менялись (combined canvas-ui `9cfcc7a8…`, ascii-rest `10d71218…`, patches forward/reverse/rebuild byte-identical).

## Комбинированная rendered-проба (финальный кандидат)

`scripts/probe_combined.py` с собственным loopback-фикстуром `scripts/fixture_server.py` (реальные `web/`, синтетические данные; без production/Telegram/секретов/CRN/случайных значений/переписки; фикстура поддерживает summary random, core/full subset и live-like 800/2400 карту):

- **Итог:** **175/175 PASS**, `raw/combined_probe.json` (`base_commit=5d4dc3801…`, `product_version=2.58.372`).
- **Ширины/переходы:** 320/360/390/412/640/768/1024/1366/1432/1440/1600 + transition pairs 599/600/639/640/641/1023/1024/1025/1431/1432/1433 (accepted columns, `fits=true`, same `.hb-ascii`, `vmCell=measuredCell=7.234375`, `text-rendering=geometricprecision`); все R04-01..05 UI/эффекты сосуществуют без overflow.
- **Status/Shop Scroll:** content-shaped snapshots/masks/source без прямоугольной подложки; settle очищает; 20 циклов Status↔Modules+scroll стабильны (live canvases 3, ctx 3, global listeners 50, rAF 3, timeouts 2, intervals 1, mapCalls 1, scopeRoots 0, toasts 0); 20 циклов Particle Select — roots 0.
- **R04-04 live-fix:** cold Random `#/modules/random/settings` при задержанном на 25 с полном `/api/status` — ready за **~2.5 с** (`summaryCalls=1`, `statusCalls=[]`), 3 строки/3 строки провайдеров/warning/LfDR enabled; немедленный LfDR check при задержанном фоне (`summary_delay_ms=3500`) — **86.5 мс**, `доступ проверен` согласован в badge/state/строке/last-check/результате при `refreshing=true`; после фонового summary coherent, пулы/refills IBM/ANU/LfDR неизменны, `last_check.healthy=true, deposited=false, persisted=true`; reload coherent; 1 POST `/api/random/test` (provider=lfdr), 0 POST `/api/config`; cold summary 503 → error+retry → ready без completed full status.
- **R04-05 live-fix:** обычная карта: `detail=core` 24 узла/25 рёбер с маркером и «Показать больше», клик → ровно 1 `detail=full`, 48/52, 0 удалённых, core ⊂ full; live-like: core 420 узлов/900 рёбер ⊂ full 800/2400, 0 missing, +380 узлов/+1500 рёбер, totals 128323/111565 на обоих, маркер/кнопка только на core, ровно 2 запроса `detail=core`→`detail=full`, без overflow/toast; 503/retry/leave/summary error независимость сохранены.
- **Скриншоты:** `shots/combined_*` (включая `combined_r0404_cold_summary_1440.jpg`, `combined_r0404_lfdr_immediate_1440.jpg`, `combined_map_core_1440.jpg`, `combined_map_live_like_{core,full}_1440.jpg`, Shop/Scroll/Random/Map). Исторические `shots/shop_*`/`frames/shop_*` от 2.58.371 N1 проверки сохранены.

## Индексы доказательств

- **R04-04 live-fix:** `plans/features/r04-04/evidence/` (README, diagnostics, rendered/interaction/production diagnostics); независимо: `/workspace/adminbot/evidence/review-source-inputs-admin-ui-r2-corrective-04/r04-04-livefix/validation.md` — **PASS** (56/56 rendered, 25/25 server, 16/16 UI, 23 targeted passed, 409/5 base-known broad; production/live pending 2.58.372).
- **R04-05 live-fix:** `plans/features/r04-05/evidence/` (README, benchmarks production_before/after/full_equivalence/production_like_subset, POSTDEPLOY checklist/script); независимо: `.../r04-05-livefix-round2/validation.md` — **PASS** (B1 strict core subset, B2 marker `data-cog-core-map`/counts, 10/97/19+1/34+7 Python, 13 JS OK, isolated read-only/singleflight/cache/core/full/error/cycles; production live pending).
- **R04-06:** этот каталог (`scripts/`, `raw/`, `shots/`, `frames/`, `provenance/`) + `evidence/release-2.58.372-admin-ui-r2-corrective-04/README.md`; предыдущий релиз 2.58.371 сохранён в `evidence/release-2.58.371-admin-ui-r2-corrective-04/`.

## Тесты и статика (финальный кандидат `5d4dc3801`)

- **JS:** **28/28 PASS** (`raw/js_tests.txt`) — R04/R03/R02 suites + QRNG UI + `app_methods_dup_keys_guard_test.js`; добавлено assertion на ASCII-mutation fix в R04-01 JS test.
- **Python combined targeted:** **199 passed, 3 failed** (`raw/python_targeted.txt`) — 3 pre-existing base failures (`test_webapp_asap_ui02_delta.py` z-index, `test_webapp_evol_w7_nav.py` duplicate title/honest empty state); includes new `test_r04_06_shop_scroll_regression.py` 3 passed, `test_r04_01_scroll_regression.py` 2 passed, R04-04 API/matrix, R04-05/F1 map suites, F8.
- **R04-04 targeted:** **23 passed** (`raw/python_r0404_targeted.txt`); broad random/QRNG 20 файлов **409 passed, 5 failed** (`raw/python_r0404_broad.txt`) — 5 pre-existing base-known.
- **R04-05:** core 5-file **97 passed** (`raw/python_r0405_core.txt`, includes R04-05 10); graph scoring **19 passed/1 failed**, widget **34 passed/7 failed** (`raw/python_r0405_extra.txt`) — те же base-known.
- **Static:** `raw/syntax_checks.txt` — node --check 13/13, compileall, git diff --check, `VERSION_CONTRACT_OK 2.58.372`, param registry `--check` OK.
- **Provenance:** `raw/provenance.json`, `raw/provenance_verify.txt`, `provenance/SHA256SUMS.txt` — `PROVENANCE_R0406_OK` **27/27**; runtime matches final product fix `5d4dc3801`; metadata commit/tree/version/meta HEAD (`5d4dc3801`) verified; vendor rebuilds byte-identical.

## Честные ограничения

- Локальные пробы/тесты — headless Chromium/SwiftShader и синтетические фикстуры; production live 2.58.372, официальный Telegram Web K/Mini App, native Android/Desktop/WebView, hardware GPU/touch остаются `NOT_VERIFIED` до авторизованного деплоя и postdeploy-проверок.
- R04-04: production IBM `permission_denied` и осознанно пустой резерв `[]` сохранены; реальная выдача через потребителя/движение запаса и реальный production LfDR check — postdeploy; локальный откат/проверка доступа не считается восстановлением квантового пути.
- R04-05: production HTTP timings/cache/load-more и official Web K rendering — postdeploy; live-like payloads синтетические.
- Деплой не выполнялся; workflow не завершался.
