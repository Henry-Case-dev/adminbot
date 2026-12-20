# R04-06 — live-fix интеграция 2.58.373 и комбинированная проверка

**Ветка:** `release/2.58.373-r04`
**База/предыдущий релиз:** deployed production 2.58.372 `5db1a45e0ed1a470e4fcd5d77f6a8b96871c277a` (release lineage `a3356c0dcdd84cf623c8dca09576a5e732c9f670`); canonical master `382df005505f8198b5255a1c8a0d6b2a32d0d422`
**Product integration commit:** `7192c845be625baa4762891a451670fdf553e374` (tree `9ff24cba8a2fc4b52df619dc0e7071139318ab0e`) — merge `feature/r04-04-qrng` HEAD `202b7e69940b77a2c27c4fc600baf148faa5d945` (product `ee97be3939c9f5590383cc49450de451673e1930`)
**Release metadata commit:** `50dd3d24b67800ebd0b5fd0e66b3bbb618d293ea` (tree `a2e272345052522fa713499807ada580b738f798`) — APP_VERSION **2.58.373**; runtime `web/`, `services/` identical to product integration; version/pin/meta/harness delta
**Evidence commit:** HEAD `release/2.58.373-r04` после коммита этого каталога (evidence/docs/provenance-only delta поверх `50dd3d24b`)
**Предыдущие откаты:** 2.58.372 `5db1a45e0`; 2.58.371 `cc53e3ebc`; 2.58.370 `591674872`; 2.58.369 `b47fe8682`; 2.58.368 `c90859206`
**Спецификация:** `plans/ADMINBOT-UI-R2-CORRECTIVE-SPEC-04.md` (R04-01…R04-06)

## Что интегрировано (2.58.373 live-fix R04-04)

| ID | Ветка / HEAD | Product commit | Merge commit | Результат |
|---|---|---|---|---|
| R04-04 | `feature/r04-04-qrng` / `202b7e69940b77a2c27c4fc600baf148faa5d945` | `ee97be3939c9f5590383cc49450de451673e1930` | `7192c845b` | После production live 2.58.372 FAIL (intermittent 22–60 с / client 7 с timeout `/api/status/summary`): `last_check_events` ограничен `chat_id IS NULL AND component='random' AND event_name='random_check'` и использует существующий индекс `idx_mca_events_chat_component` (2.4–4.4 мс вместо SCAN `idx_mca_events_ts` до 5050 мс); summary random читает durable-состояние через отдельное per-request read-only WAL-соединение (`mode=ro`, `query_only`, `busy_timeout=1500`) через `_ReadOnlyDbView`/`RandomStore`, read-хелперы принимают изолированные `store`/`db` (fallback на общий store только при ошибке подключения); тяжёлые `field`/`uses` в summary явно отложены (`diagnostics_deferred:true`, `field.state='deferred'`, `uses.deferred=true`) с сохранением реальных essential-полей, а полный `/api/status` сохраняет реальные `field`/`uses`; UI честно показывает deferred-тексты, сохраняет подтверждённые full-значения того же scope и не переносит их между областями. |
| R04-05 | `feature/r04-05-cognitive-map` / `e2127d566` | `e2127d566` | `4304140f0` | Сохранено из 2.58.372: изолированное read-only соединение, singleflight/кеш, `detail=core` строгий префикс-подмножество, «Показать больше» → `detail=full` только добавляет, маркер `data-cog-core-map`. |
| R04-06 | integration/release | merge `7192c845b`, metadata `50dd3d24b` | — | Версия 2.58.373, combined probe/harness (deferred/full API+UI, blocked shared DB reliability, scope switches), provenance/evidence; 2.58.372 fixes (`6656ceb55` random-only no log counts, `5d4dc3801` ASCII mutation scroll cache) сохранены. |

Предыдущие принятые исправления 2.58.371/2.58.372 и ранее (R04-01 Particle Scroll, R04-02 Heartbeat, R04-03 Particle Select, R04-04/R04-05 live-fix, Shop N1, R03, Browser Use) сохранены; vendor bundles/patches не менялись (canvas-ui `9cfcc7a8…`, ascii-rest `10d71218…`).

## Комбинированная rendered-проба (финальный кандидат)

`scripts/probe_combined.py` + `scripts/fixture_server.py` (реальные `web/`, синтетический loopback-фикстур; без production/Telegram/секретов/CRN/случайных значений/переписки; fixture поддерживает summary deferred/full real field+uses, `shared_db_blocked`, `vitality_quantum`/`field_unavailable`, core/full subset и live-like 800/2400 карту):

- **Итог:** **189/189 PASS**, `raw/combined_probe.json` (`base_commit=50dd3d24b…`, `product_version=2.58.373`), unique loopback port.
- **Ширины/переходы:** 320/360/390/412/640/768/1024/1366/1432/1440/1600 + transition pairs 599/600/639/640/641/1023/1024/1025/1431/1432/1433; Scroll/Heartbeat/Select/Map/Random сосуществуют без overflow.
- **R04-01..03 и lifecycle:** Shop/Status content-shaped scroll + settle/cold/recovery + quality levels; 20 циклов Status↔Modules+scroll и 20 циклов scope; after lifecycle: live canvases 3, ctx 3, global listeners 50, rAF 4, timeouts 2, intervals 1, mapCalls 1, scopeRoots 0, toasts 0.
- **R04-04 2.58.373 summary-fix:**
  - API contract: global/chat/restricted `/api/status/summary` → `projection=summary`, `diagnostics_deferred=true`, `field.state='deferred'`, `uses.deferred=true`, no full field/uses leak, providers 3, reserves `0/1053/1023`, forecast present; full `/api/status` global/chat → real `field` (`ready=true`, `observations 21/6`, `cells 3/2`, `maps 2/1`, scope) и real `uses` (`enabled=true`, event purpose `fixture_use_global/chat`), без deferred-маркеров.
  - UI: cold Status summary показывает честный pending «Лента применений загрузится вместе с полной сводкой статуса.»; full приносит реальные field/uses; field-unavailable full → честный `unavailable`; same-scope summary refresh показывает «Поле загрузится вместе с полной сводкой статуса» при сохранённых confirmed full `uses`; следующий full восстанавливает поле `Наблюдений 21 · ячеек 3 · карт 2` и coherent uses.
  - Reliability under blocked shared DB (`shared_db_blocked` задерживает полный `/api/status` на 30 с): **5/5 cold reloads** Random ready за 1.19–2.12 с (3 строки/3 провайдера, LfDR enabled, 0 full `/api/status`, 0 POST, 0 ошибок); **6/6 UI scope switches** global↔chat ready за 0.93–1.86 с, scope/заголовок `X-Chat-Id` совпадают, 0 global leak, 0 full/POST.
  - Pre-existing cold-Random summary-only (full задержан 25 с): ready 2.74 с (`summaryCalls=1`, `statusCalls=[]`); immediate LfDR check 116.7 мс (`refreshing=true`, coherent `доступ проверен` в badge/state/row/last-check, пулы/refills неизменны, `deposited=false`, persisted, reload coherent, 1 POST `/api/random/test`, 0 config POST); summary 503 → error/retry без full status.
- **R04-05:** core 24/25 → full 48/52 (0 missing, 1 `detail=full`); live-like core 420/900 → full 800/2400 (missing 0/0, +380 nodes/+1500 edges, totals `128323/111565`, маркер/кнопка только на core, ровно 2 map-запроса); 503/retry/leave/summary independence сохранены.
- **Скриншоты:** `shots/combined_*`, новые `combined_r0404_summary_deferred_1440.jpg`, `combined_r0404_summary_full_1440.jpg`, `combined_r0404_cold_summary_1440.jpg`, `combined_r0404_lfdr_immediate_1440.jpg`, map core/live-like; исторические `shots/shop_*`/`frames/shop_*` сохранены.

## Индексы доказательств

- **R04-04 live-fix:** `plans/features/r04-04/evidence/` (обновлённые README/diagnostics, `raw/production_profile_372.json`, rendered_before/after, tests_summary, production read-only profiling script); независимо: `/workspace/adminbot/evidence/review-source-inputs-admin-ui-r2-corrective-04/r04-04-summaryfix/validation.md` — **PASS** (backend isolated/blocked DB probe, deferred/full API+UI, scope isolation, 24 targeted, 458/5 pre-existing, 9 JS suites, rendered widths/interactions; live postdeploy 2.58.373 pending).
- **R04-05 live-fix:** `plans/features/r04-05/evidence/` (README, benchmarks, POSTDEPLOY checklist/script); независимо: `.../r04-05-livefix-round2/validation.md` PASS; production map core/full live 2.58.372 PASS (`.../live-372/validation.md`).
- **Live 2.58.372 FAIL context:** `/workspace/adminbot/evidence/review-source-inputs-admin-ui-r2-corrective-04/live-372/validation.md` (R04-04 FAIL; R04-05/R04-01..03/R04-06 smoke PASS; real LfDR immediate PASS). Root evidence не изменялся.
- **R04-06:** этот каталог (`scripts/`, `raw/`, `shots/`, `frames/`, `provenance/`) + `evidence/release-2.58.373-admin-ui-r2-corrective-04/README.md`; предыдущие релизы 2.58.371/2.58.372 сохранены в `evidence/release-2.58.371-admin-ui-r2-corrective-04/` и `evidence/release-2.58.372-admin-ui-r2-corrective-04/`.

## Тесты и статика (финальный кандидат `50dd3d24b`)

- **JS:** **28/28 PASS** (`raw/js_tests.txt`).
- **Combined targeted Python:** **201 passed, 3 failed** (`raw/python_targeted.txt`) — только base-known (`test_webapp_asap_ui02_delta.py` z-index; 2 `test_webapp_evol_w7_nav.py` duplicate title/empty state); включает R04-06 Shop scroll 3 passed, R04-01 scroll 2 passed, R04-04 API/matrix, R04-05/F1 map, F8.
- **R04-04 targeted:** **25 passed** (`raw/python_r0404_targeted.txt`; API/matrix + quick summary + F8; независимая проверка фиксирует 24 на своём наборе); expanded 21-file random/QRNG **458 passed, 5 failed** (`raw/python_r0404_expanded21.txt`) — те же base-known.
- **R04-05:** core 5-file **97 passed** (`raw/python_r0405_core.txt`, включает R04-05 10); extras **53 passed / 8 failed** (`raw/python_r0405_extra.txt`: graph scoring 19/1, widget 34/7 base-known).
- **Static:** `raw/syntax_checks.txt` — node `--check` 13/13, compileall, git diff --check, `VERSION_CONTRACT_OK 2.58.373`, param registry `--check`, оба routes contract OK.
- **Provenance:** `raw/provenance.json`, `raw/provenance_verify.txt`, `provenance/SHA256SUMS.txt` — `PROVENANCE_R0406_OK` **33/33**; runtime `web/services` matches product integration; metadata commit/tree/version/meta HEAD (`7192c845b`) и ожидаемая version-pin дельта; vendor rebuilds byte-identical. Ключевые новые хэши: `web/app.js bf6c3e05…`, `web/index.html 905aa9ab…`, `web/static/app.css 4a5a76bd…`, `services/status_service.py 18007fc6…`, `services/mca_random_source.py e88f17ee…`, `config/settings.py 25366bc0…`.

## Честные ограничения

- Локальные пробы/тесты — headless Chromium/SwiftShader и синтетические фикстуры; fixture `shared_db_blocked` моделирует блокировку полного `/api/status`, реальная изоляция SQLite/индекс проверены backend-тестами и независимым probe в `r04-04-summaryfix/validation.md`. Production live 2.58.373, официальный Telegram Web K/Mini App, native Android/Desktop/WebView, hardware GPU/touch остаются `NOT_VERIFIED` до авторизованного деплоя и postdeploy-проверок.
- R04-04: production IBM `permission_denied` и осознанно пустой резерв `[]` сохранены; реальная выдача через потребителя/движение запаса, реальный production LfDR check/profile summary — postdeploy; локальный fallback/проверка доступа не считается восстановлением квантового пути. Глобальная причина 30–49 с блокировок shared DB в других сервисах этим релизом не устранялась — изолирован только summary random.
- R04-05: production HTTP timings/cache/load-more и official Web K rendering — postdeploy; live-like payloads синтетические; production filter UI отсутствует в payload 2.58.372 и остаётся `NOT_VERIFIED`.
- Pre-existing base failures сохранены честно (combined 3, expanded21 5, extras 8); full repository pytest не запускался. Деплой не выполнялся; workflow не завершался.
