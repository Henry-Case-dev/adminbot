# Release 2.58.291 — mechanical assembly (AR-C3 image-edit capability + AR-C6 observability + FCT221-R3-F1)

**Роль:** сборка релиза из трёх независимо одобренных кандидатов (`APPROVED_FOR_RELEASE_PREPARATION`) + отдельный version-only bump + это evidence. Продуктовых правок в задаче не делалось; единственная согласованная ручная работа — объединение `services/tool_router.py` (ниже).
**Worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/release-2-58-291-d5a7c930`, ветка `release/2.58.291`.
**Дата:** 2026-12-02. Push/deploy не выполнялись; `plans/progress_scope.json` и `plans/workflow_state.md` не трогались.

## Идентичность

| Роль | Значение |
|---|---|
| Base (production 2.58.290) | `24d7c24392d5558d9c5f6d44a66bcb23b135022b` (tree `d0f4cc483cb2a10568bea40dd80a59a3a32ef0ba`) |
| Кандидат 1 — image-edit capability | `7ae5d2734e7a8e99fda7536f2f7aa3a86aca3d61` (tree `d0a61a70bd6c2ec731c942a082be474450f53fbd`), ветка `fix/image-edit-capability`, base `e10582249` (2.58.288) |
| Кандидат 2 — AR-C6 | `3d02018a0bfda05f130c25c9ae9aa8cac74bfb56` (tree `3465a39a5d11f36df595a159a745e90975cf1b5f`), evidence head `e2cb574d`, ветка `feat/ar-c6-observability`, base `24d7c2439` |
| Кандидат 3 — FCT221-R3-F1 | код-коммит `a320c418018f6c79f2e68f185d60fba566b62f79` (tree `805448fd835dc7b44428b997563eb1322b44f500`), ветка `fct221-r3-fix-2026-12-02`, base `24d7c2439` |
| Review 1 | `32b814d80` → `plans/reports/image-edit-capability-review-r1.md` (APPROVED) |
| Review 2 R2 | `6e6f21ee8` → `plans/reports/ar-c6-review-r1.md` (APPROVED; R1 в кандидате — NEEDS_FIXES) |
| Review 3 | `7341727d6` → `plans/reports/fct221-r3-review-r1.md` (APPROVED) |
| Commit 1 (image-edit, 7 файлов) | `f18a2aff120f53897d332a13d14212f78b9e66e8` |
| Commit 2 (AR-C6, 12 файлов, union `tool_router`) | `e971b4474868344cb9302d8db90afdaa4c19c4c9` |
| Commit 3 (FCT221 код, 3 файла) | `cea825b7c9377c8eb3efbb994f0da2bcb10dd37d` |
| Version-only commit | `4a182289ce158a842951dcff7b27eacb5e5a128b` (tree до evidence) |
| HEAD ветки | финальный evidence-коммит (см. `git log -1`) |

## Метод сборки

1. **Image-edit — точные блобы кандидата.** База `e10582249` и `24d7c2439` не различаются ни в одном из 7 файлов (`git diff e10582249..24d7c2439 -- <7 путей>` пуст), поэтому взяты блобы кандидата `git checkout 7ae5d2734 -- <7 путей>`. Review-коммит `32b814d80` в продуктовое дерево не входит.
2. **AR-C6 — точные блобы кандидата (10 файлов) + одобренные docs R2-головы (2 файла).** 10 продуктов/тестовых файлов взяты из `3d02018a0` байт-в-байт. Два плановых документа взяты не из `3d02018a0`, а из одобренной головы `6e6f21ee8` — осознанное решение: в `3d02018a0` лежит ещё не заменённый R1-отчёт `NEEDS_FIXES` (141 строка) и evidence с плейсхолдером `__CANDIDATE_SHA__`; в `6e6f21ee8` — APPROVED R2 (252 строки) и evidence с пиннингом `3d02018a0`. `git diff 3d02018a0..6e6f21ee8` меняет **только эти два документа** (2 файла, +112/−1), продуктовые блобы идентичны, поэтому одобренный кандидат продуктово не изменён.
3. **FCT221 — только код-коммит.** `git checkout a320c4180 -- services/factcheck_service.py services/temporal_factcheck.py tests/test_fc_trust_fct221_r3_top_refuted.py`. Map/evidence-коммит `0929b9493` в дерево **не** переносился (по указанию и по N1 ревью: `requirements-map.json` дал бы add/add на master).
4. Review-коммиты (`32b814d80`, `6e6f21ee8` как источник docs, `7341727d6`) продуктами не являются; отчёт R2 включён как документ кандидата AR-C6. `f285cea97` не применялся.

## Побайтовая идентичность (HEAD)

`MATCH` — blob HEAD == blob кандидата; `UNION` — единственный файл, где объединены два слайса; `BUMP` — version-only файл (см. отдельную таблицу).

| Файл | Blob в HEAD | Источник | Статус |
|---|---|---|---|
| `services/capability_registry.py` | `8904f077518a667482218292a4de02a2ee40e34c` | 7ae5d2734 | MATCH |
| `services/image_capabilities.py` | `4373352918cdc734e4e1ad4af326a7bec1ba0004` | 7ae5d2734 | MATCH |
| `tests/test_action_runtime_media.py` | `71f671c72ee7a6330e0e2f317528287b7d3830e9` | 7ae5d2734 | MATCH |
| `tests/test_ar_c3_image_edit_capability.py` | `922949456ba8fdef89d1d92f86fa412cf92ea7e9` | 7ae5d2734 | MATCH |
| `tests/test_asap5_image_admin.py` | `7ea4aea02ec3c21b7dfbae6c845e828dbb7fc0fb` | 7ae5d2734 | MATCH |
| `tests/test_asap5_integration_w3.py` | `0cd06afacfc0b2e5f9cfe3ea5c971ae54c6f844b` | 7ae5d2734 | MATCH |
| `services/action_runtime.py` | `63da425fb0456e69fe9d3b235abae33bd3c04e9e` | 3d02018a0 | MATCH |
| `services/agentic_events.py` | `69221aa6eb4cc64bbad80f3988053946917d4d78` | 3d02018a0 | MATCH |
| `services/execution_graph_source.py` | `40e6fbc1e8676d8651d4c461fefe9e9b91a697c3` | 3d02018a0 | MATCH |
| `services/image_generation.py` | `33b5f6bc89312649bb97b842bf6f1d041f52e5ea` | 3d02018a0 | MATCH |
| `services/tool_loop.py` | `62e98da0471d8d43890f19aa2cbf13e2090400e0` | 3d02018a0 | MATCH |
| `tests/test_action_runtime_e2e.py` | `9ab57535b81c94d3452362592a487a0ddb7996bf` | 3d02018a0 | MATCH |
| `tests/test_agentic_events_round1026.py` | `1bdfb2d52b94f82e63b4f4065e0fb15dcd4df24a` | 3d02018a0 | MATCH |
| `web/api/analytics.py` | `dfbbe859b98b20713aec7b6ae86206d282f2bc1a` | 3d02018a0 | MATCH |
| `web/app.js` | `52a756a5c96211b88680e165deaeeb9e6cc3de81` | 3d02018a0 | MATCH |
| `plans/features/epic-living-personality/evidence/action-runtime-composition-c6.md` | `644effa7203c18d9556195200bb582c5abd1803d` | 6e6f21ee8 | MATCH (R2-голова) |
| `plans/reports/ar-c6-review-r1.md` | `1467d4fa33620a8b3f78f169d002f8ebe75e70ba` | 6e6f21ee8 | MATCH (APPROVED R2) |
| `services/factcheck_service.py` | `7f017720fb448dcc68627046cad8a1d3192db991` | a320c4180 | MATCH |
| `services/temporal_factcheck.py` | `edba72535138a22a4eb26e3eca1a5285da63a3f1` | a320c4180 | MATCH |
| `tests/test_fc_trust_fct221_r3_top_refuted.py` | `244d349698e71b00339fc460502fa9d4e7be7195` | a320c4180 | MATCH |
| `services/tool_router.py` | `44feecbbadb0048a46fac7b4b8a132641e6ede6e` | UNION | **UNION** |
| `config/settings.py` | `e85b4d02e26d4c67a0e65cb125632dbd6ad06452` | BUMP | BUMP |
| `plans/docs/param-registry-round1025.meta.md` | `3604eb8bccc150708cabe116a47df180df690ef0` | BUMP | BUMP |
| `tests/test_q07_field_stats.py` | `1bffba93c8956b479e55e221699e3647cc39123e` | BUMP | BUMP |
| `tools/ui_mod_acl_m4b2_status_e2e.py` | `b643aaf549292c1c224917bbb1c9e780e503da83` | BUMP | BUMP |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | `159cd65fd41382a663be7c86e880f0aa3dac863b` | BUMP | BUMP |

Итог: 20 файлов — побайтово кандидаты, 1 файл — объединение, 5 — только литерал версии. Ни одного пути сверх трёх слайсов и version-only набора.

### Объединение `services/tool_router.py` (единственный union)

Файл затронут двумя слайсами в разных регионах:

- **AR-C3 (image-edit):** 4 хунка — `_EDIT_VARIANT_PRIORITY` + сортировка/дедуп по одному источнику на `tg_message_id`, дедуп референсов по `asset_id`+`sha256`, гейт `resolve_capabilities()` → `await _icap.resolve_capabilities_verified(...)`.
- **AR-C6:** 2 хунка — эмиссия `_ae.ACTION_POLICY` в `dispatch` перед handler'ом и `_action_runtime.publish_outputs(ctx, step, outputs, tool=tool)`.

Сборка: взят блоб AR-C3, поверх применён точный патч AR-C6 (`git diff 24d7c2439..3d02018a0 -- services/tool_router.py`, `git apply --check` → 0) — регионы не пересекаются.

Доказательство «ни один хунк не потерян»:

| Проверка | Результат |
|---|---|
| `git diff 3d02018a0 -- services/tool_router.py` | ровно 4 хунка, +54/−8 — это в точности AR-C3-часть (те же хунки `@@ -8276 @@ -8338 @@ -8590 @@ -8612`) |
| `git diff 7ae5d2734 -- services/tool_router.py` | ровно 2 хунка, +21/−1 — это в точности AR-C6-часть (`@@ -2330` policy-эмиссия, `@@ -8488` `tool=` ) |
| `_ae.ACTION_POLICY` в файле | 1 вхождение (строка 2339), внутри единственного `dispatch`-пути |
| `emit_agentic_event` в файле | 1 вхождение |
| `resolve_capabilities_verified` | 1 вхождение (строка 8665, image-edit гейт) |
| `_EDIT_VARIANT_PRIORITY` | определение + одно использование |

Поведение не изменено: policy-решение по-прежнему принимается один раз (`authorize_action`), deny-возврат сохранён после аддитивной эмиссии; image-edit-гейт по-прежнему идёт в verified-резолвер, дедуп источников и `references_available = max_input_images − 1` не тронуты. Оба набора тестов (AR-C3 21/21, AR-C6 E2E 16/16) проходят на union-дереве.

## Version bump 2.58.290 → 2.58.291

Тот же паттерн, что у 2.58.290 (`914543371`): 5 файлов / 9 вхождений, +9/−9. Отдельный коммит `4a182289c`.

| Файл | Base blob | HEAD blob | Вхождений |
|---|---|---|---|
| `config/settings.py` | `c89be4dbeef29ab82c945d2c0daedaeb6b310692` | `e85b4d02e26d4c67a0e65cb125632dbd6ad06452` | 1 |
| `plans/docs/param-registry-round1025.meta.md` | `4710607a8c488c5180e7bf93bfa9d6d9ea914abf` | `3604eb8bccc150708cabe116a47df180df690ef0` | 1 |
| `tests/test_q07_field_stats.py` | `572ebac6033c35e4f6bd40c3590e4e79389ef1f1` | `1bffba93c8956b479e55e221699e3647cc39123e` | 3 |
| `tools/ui_mod_acl_m4b2_status_e2e.py` | `62c2dd251ddd4d7eaa28b2ede59532ddc643edb6` | `b643aaf549292c1c224917bbb1c9e780e503da83` | 3 |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | `59a1af08e7cf5f7a2be2b4b3a6d5df9da4a19d8f` | `159cd65fd41382a663be7c86e880f0aa3dac863b` | 1 |

Доказательство «только литерал»: байтовая замена `bytes.replace(b"2.58.290", b"2.58.291")` с контролем числа вхождений; обратная замена в каждом файле даёт blob, **побайтово равный** base (`reverse_equal=True` для всех 5). `config/settings.py` — единственное содержательное место `APP_VERSION = "2.58.291"` внутри существующей строки-истории; BOM/CRLF сохранены. Word-diff `--word-diff-regex='[0-9.]+'` показывает только `[-2.58.290-]{+2.58.291+}`. Исторические упоминания `2.58.290` в evidence/review/предыдущем assembly-отчёте **не** переписаны (это факты прошлых релизов).

## Прогоны (venv проекта, Python 3.12)

| Набор | Результат | Комментарий |
|---|---|---|
| `test_ar_c3_image_edit_capability.py` + `test_action_runtime_e2e.py` + `test_fc_trust_fct221_r3_top_refuted.py` | **50 passed** | 21 + 16 + 13 — ровно как в трёх review |
| Image/media/action-runtime профиль (6 `test_action_runtime_*` + `agentic_events_round1026` + `summary_execution_graph` + 13 `*image*` + 20 `*media*`) | **1085 passed, 4 failed** | 4 падения — `test_youtube_video_media.py` (`test_document_checks_size_only`, `test_fetch_failure_phrase`, `test_document_video_mime_transcribed`, `test_media_trigger_consumed_before_reactions`) |
| Тот же профиль на истинной базе `24d7c2439` (без новых файлов AR-C3/AR-C6) | **1048 passed, 4 failed** | тот же набор из 4 имён — `Compare-Object` → `IDENTICAL IMAGE/MEDIA FAILURE SET`; дельта 1085−1048 = **+37** = 21 тест AR-C3 + 16 тестов AR-C6 E2E (проверено промежуточным прогоном HEAD без AR-C3-файла: 1064 passed) |
| Factcheck профиль (16 `test_fc_trust_*.py` + 28 `test_factcheck_*.py`) | **980 passed, 7 skipped, 7 failed** | 7 падений — `test_factcheck_two_call_round1022.py` (два-вызовный пайплайн) |
| Тот же профиль на базе `24d7c2439` | **967 passed, 7 skipped, 7 failed** | идентичный набор 7 имён — `IDENTICAL FACTCHECK FAILURE SET`; дельта +13 passed = новый файл FCT221 |
| `test_factcheck_two_call_round1022.py` отдельно | **9 passed** | и на HEAD, и на базе — 7 падений возникают только при совместном прогоне 44 файлов (предсуществующее межфайловое загрязнение состояния, не дифф) |
| `test_direct_fallback_recompose_asap32.py` + `test_webapp_js_unit.py` + `test_round1025_f8_registry.py` | **21 failed, 66 passed** | 5 fallback + 13 js_unit + 3 registry |
| То же на базе `24d7c2439` | **21 failed, 66 passed** | `Compare-Object` по именам → `IDENTICAL FAILURE SET (21 names)` |

Итог: **ни одного нового падения**. Все падения воспроизведены на истинной базе `24d7c2439` с идентичными именами тестов; ни один затронутый слайсом файл в этих наборах не отказывает.

## Статические проверки

- `python -m compileall -q services tests web` → exit 0.
- `python -m tests.routes_contract --check` → `CHECK OK` (`tests/fixtures/routes_contract.json` соответствует `web/api/routes.py`).
- `node --check web/app.js` → exit 0.
- `git diff --check 24d7c2439..HEAD` → exit 0.

## Границы изменения

- Всего в `24d7c2439..HEAD` 26 файлов: 21 продуктовый/тестовый (7 image-edit ∪ 12 AR-C6 ∪ 3 FCT221, минус общий `tool_router` = 21) + 5 version-only.
- Затронутые каталоги: `config`, `plans`, `services`, `tests`, `tools`, `web`.
- `web/` — только `web/app.js` и `web/api/analytics.py` из AR-C6; `web/index.html`, CSS не менялись.
- Нет изменений в `prompts/`, `media/`, `requirements*`, `database.py`, `services/migrations/`, `handlers/`, `docker/` (`git diff --name-only` по этим префиксам пуст).
- Нового DDL нет: в diff по `services/` 0 вхождений `CREATE TABLE`/`ALTER TABLE`/`DROP TABLE`/`CREATE INDEX`.
- `config/settings.py`: единственное изменение — литерал `APP_VERSION = "2.58.291"` (доказано обратной заменой и word-diff).
- Runtime-данные, настройки, ключи и секреты не читались и не писались; рабочее дерево чистое перед evidence-коммитом.

## Откат

`24d7c24392d5558d9c5f6d44a66bcb23b135022b` (production 2.58.290). Откат — deploy предыдущего SHA; схема БД, данные, настройки и секреты не меняются, миграций нет.

## Остаётся вне этой задачи (честные пробелы)

- Push и deploy `release/2.58.291` на production штатным процессом, проверка фактической identity/версии (`APP_VERSION=2.58.291`), health, effective-state и свободного места — задача DevOps, не выполнялась.
- **Live Telegram заблокирован** (сессия тестового аккаунта недоступна): живой single-image edit, 2 references и reply-photo `edit_image` в «Тестовой» не выдаются за выполненные.
- **Inspector на реальных данных** (AR-C6): открыть «Ответ (Pipeline)» на реальном direct-прогоне и убедиться, что видны goal → «Модели» → actions → «Входы» → policy/deny → tg-receipt; проверить заполнение durable receipt/artifact-слоя.
- **Браузерная/визуальная проверка Inspector** (Playwright + Browser Use) на стенде с реальными прогонами не выполнялась ни ревью, ни сборкой: детерминированно исполнены реальные computed-функции `web/app.js` на реальном `build_graph`, layout не менялся (`web/index.html` не тронут). Это честный пробел стадии DevOps, а не заявленный успех.
- Live поведение AR-C3 discovery после выката (реальный каталог провайдера, TTL-восстановление после `edit_capability_unknown`).
