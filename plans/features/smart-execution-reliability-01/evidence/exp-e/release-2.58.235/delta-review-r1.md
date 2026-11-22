# Delta-review release 2.58.235 (E-TRUNC / E-LAG) перед деплоем

```json
{
  "verdict": "APPROVED_FOR_DEPLOY",
  "review_id": "EXP-E-REL-258235-R1",
  "reviewed_tip": "f4ad6902f92a025f62f0054efb0e85c8c64b3844",
  "content_tip": "b1036c53d26350c36b15e75d172f7008eb49a59f",
  "bump_commit": "f2c39e36921a0487c5e645f01184c60895bc68a6",
  "base_rollback": "56e2450d2c02e3d8ac595b9a412a121127f57b57",
  "base_version": "2.58.234",
  "branch": "release/exp-e-trunc-lag-2.58.235",
  "reviewed_candidate": "066909923b1366e84e544b3aa5dfb3c7eb8fa18a",
  "review_r3": "55aafa79f62f70e6f9837410bb4cc8c184e628ec",
  "remote_matches_local": true,
  "merges_in_range": 0,
  "cherry_picks_patch_id_match": "6/6",
  "content_tree_equals_reviewed": true,
  "product_blob_equality": ["services/mca_experience_jobs.py", "tests/test_exp_e_trunc_lag_amendment.py", "tests/test_mca16_experience_block_d_round1039.py"],
  "version": "2.58.235",
  "bump": {"files": 32, "insertions": 35, "deletions": 35, "active_2_58_234_pins": 0},
  "ddl": {"sqlite_user_version": 48, "tables": 101, "pg_ddl": 0, "schema_files_changed": [], "deploy_mode": "code-only"},
  "tests": {
    "new_13": "13 passed",
    "related_superset_18": "322 passed, 1 deselected, 1 warning",
    "version_pins_24": "856 passed, 4 failed (same 4 node IDs fail on base 56e2450d2)",
    "js_pins": "4/4 OK (node v24.16.0)",
    "py_compile": "exit 0",
    "git_diff_check": "exit 0",
    "plan_gate": "stage=plan inventory=15 manual=2 scoped=0 errors=0",
    "pre_existing": "test_deep_sleep_not_mixed_with_lessons fails identically on HEAD and base 56e2450d2"
  },
  "manifest_actual_head": {
    "command": "python tools/release_manifest.py --dry-run",
    "deployed_sha": "f4ad6902f92a025f62f0054efb0e85c8c64b3844",
    "version": "2.58.235",
    "previous_sha": "56e2450d2c02e3d8ac595b9a412a121127f57b57",
    "previous_version": "2.58.234",
    "dirty_tracked": false,
    "release_branch": "release/exp-e-trunc-lag-2.58.235",
    "exit": 0
  },
  "blockers": [],
  "non_blocking": ["EXP-E-REL-R1-N01", "EXP-E-REL-R1-N02", "EXP-E-REL-R1-N03"],
  "rfl": ["production lag/throughput drop not measured pre-deploy", "provider behavior at 8192/reduced windows not exercised", "archive re-anchor intentionally not performed"],
  "deploy_approved": true
}
```

## 1. Lineage и состав

- База/rollback `56e2450d2` (2.58.234) - предок tip. В диапазоне `56e2450d2..f4ad6902f` ровно 8 first-parent коммитов: 6 cherry-pick (f82ca8b72, 1faafeafc, df1371b01, 49609456d, 689318580, b1036c53d), bump f2c39e369 и docs f4ad6902f. Merge-коммитов 0.
- Patch-id совпадают 1:1 для всех 6 источников: `819361a71→f82ca8b72`, `ece1e1ca9→1faafeafc`, `a5049c842→df1371b01`, `1df6fff16→49609456d`, `161a17059→689318580`, `066909923→b1036c53d`.
- `b1036c53d^{tree}` == `066909923^{tree}` (bb601619...); blob SHA идентичны для `services/mca_experience_jobs.py` (b7c03540...), `tests/test_exp_e_trunc_lag_amendment.py` (127ed919...), `tests/test_mca16_experience_block_d_round1039.py` (7acabefd...). Product bytes = reviewed candidate.
- Worktree чист; `origin/release/exp-e-trunc-lag-2.58.235` = tip. Продуктовые каталоги против reviewed: только `config/settings.py` (1 строка версии); services/handlers/web без изменений.

## 2. Version wave и пины

- `APP_VERSION = "2.58.235"`; bump f2c39e369 = 32 файла, +35/-35; все измененные строки - версии/assertions/`PROD_VERSION` в e2e-tools, поведения не меняют.
- `git grep 2.58.234` на tip: только historical - `Prior 2.58.234` в settings, evidence/release-2.58.234, путь `test_acl_audit.py`, m4c c3 history. Действующих пинов 2.58.234 нет.
- BOM/CRLF: блобы кода/тестов не меняли кодировку (pre-existing BOM/CRLF в settings и 24 pytest-файлах сохранены). Новые `release-2.58.235/test-output/*.txt` записаны с UTF-8 BOM+CRLF (снятые логи PowerShell) - косметика, не product.
- `git diff --check` exit 0.

## 3. DDL / schema

- Schema/migration/`database.py`/`pg_db.py` в diff отсутствуют; новых таблиц/колонок/индексов нет.
- Независимый smoke на чистой БД из release worktree: `PRAGMA user_version=48`, 101 table - совпадает с evidence. PG DDL 0 статически (DDL не добавлялся). Деплой code-only, PG backup/DDL не требуются.

## 4. Код

- Product-код байт-в-байт равен reviewed candidate (`066909923`); E-TRUNC/E-LAG и per-lane/fresh-наследование не менялись на release-ветке. Ревью r3 `55aafa79f` APPROVED_FOR_RELEASE_PREPARATION, B01/N01/B02 закрыты; этот delta-review не переоткрывает код.
- Второго extractor/очереди нет; курсор/lag не подменяются; DDL/ACL/UI/embedding не затронуты (diff files).

## 5. Тесты (мой прогон на release worktree)

| Проверка | Команда | Результат |
|---|---|---|
| E-TRUNC/E-LAG | `pytest tests/test_exp_e_trunc_lag_amendment.py -q` | 13 passed in 12.61s |
| Релевантный superset (18 файлов) | `pytest <18 experience files> -q -k "not deep_sleep_not_mixed_with_lessons"` | 322 passed, 1 deselected, 1 warning in 75.17s |
| Version pins (24 py) | `pytest <24 files containing 2.58.235> -q` | 856 passed, 4 failed in 93.02s |
| Same 4 на base | те же 4 node ID на `56e2450d2` (clean worktree) | 4 failed in 15.18s - идентично, не regression |
| JS pins | `node` hotfix7/8/9/10 | 4x OK, exit 0, node v24.16.0 |
| Pre-existing | `test_deep_sleep_not_mixed_with_lessons` HEAD и base | failed в обоих, та же assertion |
| Static | `py_compile`, `git diff --check`, plan gate | 0 / 0 / `inventory=15 manual=2 scoped=0 errors=0` |
## 6. Manifest

- Я независимо восстановил предыдущий `.deploy/release.json` из документированного deployed-состояния (`deployed_sha=56e2450d2`, `version=2.58.234`) и выполнил `python tools/release_manifest.py --dry-run` на **фактическом HEAD** `f4ad6902f`: exit 0, `version=2.58.235`, `deployed_sha=f4ad6902f...`, `previous_sha=56e2450d2...`, `previous_version=2.58.234`, `dirty_tracked=false`, `release_branch=release/exp-e-trunc-lag-2.58.235`. После прогона `.deploy` удален, worktree чист.
- Закоммиченный `manifest-dry-run.json` фиксирует bump f2c39e369 (docs-коммит выше); это dry-run артефакт, а не финальный deployed SHA. Runbook §3.4 требует манифест по фактическому HEAD до restart, и инструмент на HEAD работает корректно (N01).

## 7. Runbook (postdeploy-runbook-2.58.235.md)

Проверены и присутствуют все обязательные шаги:

- Preflight: single-process (MainPID/NRestarts/pgrep, 1 процесс bot.py), read-only ACL sanity, текущее состояние 2.58.234/schema 48/NRestarts 0, disk audit, SQLite pre-deploy backup штатным механизмом `keep=2`, **PG backup/DDL не выполнять**, effective settings/overrides не сбрасывать.
- Deploy: fetch/pull --ff-only до authorized SHA, чистый porcelain, `git diff --quiet 066909923 HEAD -- services/... tests/...`, manifest по фактическому HEAD **до** restart, restart unit.
- Postdeploy: health/version 2.58.235, served bytes `/`/`web/app.js`, NRestarts 0, journal clean, schema 48/migrations 48/48/DDL 0, experience counters (`semantic_batches_run>0`, `semantic_throughput_rows>0`, fresh lane или чат догнан, `semantic_truncated` не штормом, `semantic_llm_unavailable` не растет, курсор только по валидному контенту), bounded 2-3 прохода 15-30 мин с фиксацией lag до/после, запрет подмены lag нулем и заявления о полном 5-дневном дренаже, disk audit + cleanup --apply.
- Rollback: code-only checkout `56e2450d2`, health 2.58.234/schema 48/DDL 0/NRestarts 0; новый payload `semantic_fresh` старым кодом игнорируется, таблицы/DDL/история не менялись, возможный повтор строк защищен `dedup_key`; PG backup/DDL и откат настроек не нужны.
- RFL: спад lag/успешность модели на 8192 проверяются только post-deploy; archive re-anchor не выполнялся.

## 8. Non-blocking

- **EXP-E-REL-R1-N01**: закоммиченный `manifest-dry-run.json` содержит `deployed_sha=f2c39e369` (bump), тогда как release tip - `f4ad6902f`. Assembly это документирует; финальный манифест обязан быть сгенерирован на фактическом HEAD (runbook так и делает, проверено). Трассируемость, не product.
- **EXP-E-REL-R1-N02**: три новых `test-output/*.txt` имеют UTF-8 BOM+CRLF (захват PowerShell). Косметика evidence, на code/parse не влияет.
- **EXP-E-REL-R1-N03**: 4 version-pin теста и `test_deep_sleep_not_mixed_with_lessons` падают идентично на base 56e2450d2 (pre-existing, задокументировано); не candidate-regression и не блокер релиза.
- Carried from r1: N02-N07 (мертвый `SEMANTIC_FRESH_LANE_EVERY_BATCHES`, счетчик merge, разрыв id, archive retry, потолок попыток, capability primary при fallback) остаются backlog-only.

## 9. RFL / ограничения

- Реальный production-спад lag/throughput до деплоя не измерен; после выката - bounded 2-3 прохода. `VERIFIED` не заявляется.
- Реакция конкретной модели на 4608/8192 и уменьшенные окна не проверялась против провайдера.
- Archive re-anchor для чата без `archive_start` намеренно не выполнен; fresh-полоса сохраняет старый хвост и честный lag.
- Я не выполнял deploy/SSH/LLM/прод; оценка основана на release worktree, локальных тестах и manifest dry-run.
- `progress_scope.json`/`workflow_state.md` не изменялись.

## 10. Итог

Release 2.58.235 линейна, без merge; 6 patch-id-совпадающих cherry-pick на базе 2.58.234; контент и product-блобы байт-в-байт равны reviewed/approved candidate; bump 32/35/35 только версии; DDL 0, schema 48; тесты 13/13, релевантный superset 322, version-pins 856/4 с теми же 4 pre-existing на базе; manifest на фактическом HEAD корректен; runbook покрывает preflight/backup/restart/health/counters/bounded lag/disk/rollback/RFL. **APPROVED_FOR_DEPLOY**; blockers нет. Деплой - штатным DevOps по runbook; E-LAG/DOD-B остаются RFL до post-deploy замера.