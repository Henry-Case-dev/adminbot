# Release 2.58.285 — mechanical assembly (LP-12-C + version bump)

**Тип:** механическая сборка релиза (перенос одобренной ветки LP-12-C + version-only bump). Продуктовые изменения не вносились.
**Worktree:** `WorkspaceData/worktrees/.../release-2-58-285-lp12c-3a7a9cbd95ca-cf7fea24`, ветка `release/2.58.285`.
**Дата:** 2026-12-01. Push/deploy не выполнялись; `plans/progress_scope.json` и `plans/workflow_state.md` не изменялись.

## Кандидат

| Поле | Значение |
|---|---|
| Base (production 2.58.284) | `e556100e09e9f73f97bd3873d0fba4f784bc3a75` (tree `56070ff04c51932a6a9e01dc92ac41fd6b66ef3e`) |
| Источник — продукт LP-12-C | `9d9b29820b3c11331686af009b6d46e88feeaf80` (19 файлов, +2545/−3) |
| Источник — corrective F1 | `a5874553935e975c76f393679990b4037a587c32` (6 файлов, +38/−5) |
| Cherry-pick продукта | `0594d789e9cd0b81b39c6b884e8079b74f512da7` |
| Cherry-pick corrective | `3afd82516432dc88dc2aeca11c330dd5876948a4` |
| Version-only commit | `5096243e49756b2bc255e72f620b228aa2617167` |
| Кандидат (release HEAD до этого отчёта) | `5096243e49756b2bc255e72f620b228aa2617167` |
| Tree кандидата | `47d572792ab05bf88be65911e5353a7989fa01d6` |

Перенос `9d9b29820` + `a58745539` применился чисто: без конфликтов, без ручных правок, порядок коммитов сохранён.

Замечание по диапазону: `git rev-list e556100e0..a58745539` содержит **5** коммитов — три (`e77f9b23b`, `d0df53cdb`, `f10878d5a`) уже доставлены в base 2.58.284 как LP-12-B. Это подтверждено: patch-id `f10878d5a` == `692f82f60` (`cb98dd0246…`); для всех 7 изменённых путей продукта blob в base совпадает с `9d9b29820^`; 12 добавленных путей в base отсутствуют. Перенесены ровно 2 назначенных коммита.

## Идентичность переноса

- `git diff --binary 0594d789e^ 0594d789e` **байт-идентичен** `git diff --binary 9d9b29820^ 9d9b29820`: SHA-256 `74b117bcff287d1af83156d25d887a52cfb98283ce2c5f1769d1a2d4221e20be`, 1 412 241 байт. То же значение у ограниченного 19 путями diff `e556100e0..0594d789e` и у `e556100e0..9d9b29820 -- <19 путей>`.
- `git diff --binary 3afd82516^ 3afd82516` **байт-идентичен** `git diff --binary a58745539^ a58745539`: SHA-256 `0c99e18f66ec85f6f3ac1e98994babcf0fbdbda038b894fa4170d976fbd58cd4`, 7 612 байт.
- Карта «путь + blob SHA» (19 продуктовых): кандидат == ref, SHA-256 `99eb40d3fa7372c60e278440cfce607ffb3f1a3c5c769f988b48711e94075d2b`.
- Карта «путь + blob SHA» (6 corrective): кандидат == ref, SHA-256 `be340b985df3e3327f8636cfe9e23b868c4d17c9df79a3e8ddb9294511aa6b86`.
- Полный diff `e556100e0..5096243e4`: SHA-256 `16ae007d4cc684efdda41d1a8dce797410530d2b421cdee32f6914a4d89e11ed`, 1 581 771 байт. Поверх — только этот отчёт.

## Полная identity `git diff --name-status e556100e0 HEAD` (до этого отчёта)

Ровно 29 путей: 17 `M`, 12 `A`; 29 файлов, +2592/−17.

Арифметика: 19 продуктовых + 6 corrective − 1 общий путь (`plans/features/epic-living-personality/evidence/lp-12-c-candidate.md` есть в обоих коммитах; 5 corrective test-файлов `test_mca10b_…a_round1041`, `test_mca17c_…`, `test_mca19_block_f_…`, `test_mca20_integration_…`, `test_mca20_rework1_f1_f2` с продуктовыми **не пересекаются**) = 24 + 5 version-only файлов (`config/settings.py`, `plans/docs/param-registry-round1025.meta.md`, `tests/test_q07_field_stats.py`, `tools/ui_mod_acl_m4b2_status_e2e.py`, `tools/ui_mod_acl_m4b3_status_e2e.py`) = 29. Этот отчёт — 30-й путь (единственный добавленный сверх переноса и bump).

## Изменения версии 2.58.284 -> 2.58.285

Отдельный commit `5096243e4`, 5 файлов / 9 вхождений (те же поверхности, что у `045052e96`):

| Файл | Вхождений |
|---|---|
| `config/settings.py` | 1 (`APP_VERSION`) |
| `plans/docs/param-registry-round1025.meta.md` | 1 (`APP_VERSION`) |
| `tests/test_q07_field_stats.py` | 3 |
| `tools/ui_mod_acl_m4b2_status_e2e.py` | 3 |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | 1 |

Word-level diff (`--word-diff=porcelain -U0`): ровно 9 удалённых и 9 добавленных токенов, все — литерал версии (`"2.58.284"` → `"2.58.285"` и его варианты в бэктиках/круглых скобках/с запятой). Иных изменений нет. `HEAD (short)` в `.meta.md` намеренно не менялся — как во всех предыдущих bump-коммитах.

Patch version-commit: SHA-256 `41e4009872f649f9d8b9111e53af9c62e5a7d15731854c2eee7c55372c477d29`, 162 725 байт.

## Проверки

`py -3` (Python 3.12.0, pytest 9.1.1), запуск из worktree кандидата.

| Проверка | Результат |
|---|---|
| `pytest -q tests/test_lp12c_social_control_plane.py` | **28 passed** (5.97 s) |
| `pytest -q tests/test_webapp_api.py` | **171 passed** (46.50 s) |
| focused: `test_lp12b_social_selection`, `test_social_sources_dvach`, `test_social_sources_fetch_article`, `test_soul1_capability_registry`, `test_tool_schemas` | **105 passed** (4.03 s) |
| `pytest -q tests/test_mca13_event_contract_round1027.py` | **27 passed** (4.27 s) |
| 5 REASON_CODES-файлов на кандидате | **7 failed, 75 passed** (8.57 s) |
| те же 5 файлов на base `e556100e0` (отдельный detached worktree) | **7 failed, 75 passed** (11.15 s) |
| сравнение множеств падений candidate vs base | **NEW=0, CLOSED=0** — 7 id идентичны |
| `python -m compileall -q services/social_sources web/api/social_sources.py services/tool_router.py services/mca_events.py web/app.py web/api/__init__.py` | EXIT 0 |
| `node --check web/app.js` | EXIT 0 |
| `git diff --check e556100e0 HEAD` | EXIT 0 |
| `git diff --check 5096243e4^ 5096243e4` (bump) | EXIT 0 |
| `python -m tests.routes_contract --check` | `CHECK OK`, EXIT 0 |
| `python tools/gen_param_registry_round1025.py --check` | `CHECK OK: реестр 676 == REGISTRY, карта полна, R17-чисто, TSV/map идемпотентны`, EXIT 0 |
| runtime `APP_VERSION` (`import config.settings`) | `2.58.285` |

7 предсуществующих падений (одинаковы на base и кандидате):

```
test_mca19_block_f_round1043.py::test_js_mirrors_mod_vision
test_mca20_integration_round1045.py::TestOneEnvelopeThroughBranches::test_analyst_and_verbalizer_get_same_envelope
test_mca20_integration_round1045.py::TestOfflineSmokeA69A70::test_age_is_not_falsehood_contextual
test_mca20_integration_round1045.py::TestRunRecording::test_record_and_read_roundtrip
test_mca20_rework1_f1_f2.py::TestValidatorStage::test_validator_between_analyst_and_verbalizer
test_mca20_rework1_f1_f2.py::TestValidatorStage::test_evidence_injection_stays_data_not_instructions
test_mca20_rework1_f1_f2.py::TestValidatorStage::test_validator_correction_passes_server_guard
```

## Честные пробелы

- **Полный `pytest tests` не прогонялся** — как и в кандидате LP-12-C: сборка содержит долгие/сетевые pre-existing кейсы; покрытие соответствует назначенному набору проверок.
- **Визуальная проверка не выполнялась**: LP-12-C переносит готовые скриншоты evidence (`evidence/lp-12-c/*.png`), UI-приёмка была выполнена на кандидате; механическая сборка не меняла `web/**` относительно одобренного tip (blob-идентичность подтверждена).
- **Deploy/effective-state не проверялись** — вне назначения задачи, за DevOps.
- **Промежуточная ошибка bump-коммита исправлена до коммита**: первичная запись `config/settings.py` без BOM дала `-﻿import/+import` в word-diff; файл восстановлен из base и заменён побайтово с сохранением BOM (первые байты остались `EF BB BF`). Итоговый bump — 9/9 токенов только версия, `git diff --check` EXIT 0.
- Временный base-worktree `WorkspaceData/worktrees/.../release-2-58-285-base-check-…` (detached `e556100e0`, чистый) создавался только для сравнения падений и удалён штатным `git worktree remove` без `--force`; остатков нет.
