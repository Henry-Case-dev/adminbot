# Delta-review release 2.58.236 (B03 postdeploy fix) перед деплоем

```json
{
  "verdict": "APPROVED_FOR_DEPLOY",
  "review_id": "EXP-E-REL-258236-R1",
  "reviewed_tip": "e0cc932469e92fb0c79aa3ef4f7045e85257e695",
  "content_tip": "145f9a67a6ca09465177d3fb8b88aa4bfef9b369",
  "bump_commit": "ab66b66e7d5995978efd882c75a06434cd1c4dec",
  "base_rollback": "f4ad6902f92a025f62f0054efb0e85c8c64b3844",
  "base_version": "2.58.235",
  "catastrophic_fallback": "56e2450d2c02e3d8ac595b9a412a121127f57b57",
  "branch": "release/exp-e-trunc-lag-2.58.236",
  "reviewed_b03_candidate": "66ed5cd28363a1ab7b4074f838126b1d0135fcfe",
  "b03_review": "e91c9ccfc68d9b63e1d87407ab3e339f6afaa241",
  "remote_matches_local": true,
  "merges_in_range": 0,
  "cherry_picks_patch_id_match": "2/2",
  "product_blobs_equal_b03": ["services/mca_experience_jobs.py", "tests/test_exp_e_trunc_lag_amendment.py", "tests/test_sxr_i2_fresh_stream_drain.py"],
  "prior_6_commits_repeated": false,
  "version": "2.58.236",
  "bump": {"files": 32, "insertions": 35, "deletions": 35, "active_2_58_235_pins": 0},
  "ddl": {"sqlite_user_version": 48, "tables": 101, "pg_ddl": 0, "schema_files_changed": [], "deploy_mode": "code-only"},
  "tests": {
    "amendment_17": "17 passed",
    "related_superset_18": "326 passed, 1 deselected, 1 warning",
    "version_pins_24": "856 passed, 4 failed (same 4 node IDs fail on f4ad6902f/2.58.235)",
    "js_pins": "4/4 OK",
    "py_compile": "exit 0",
    "git_diff_check": "exit 0",
    "plan_gate": "stage=plan inventory=15 manual=2 scoped=0 errors=0"
  },
  "manifest_actual_head": {
    "command": "python tools/release_manifest.py --dry-run",
    "deployed_sha": "e0cc932469e92fb0c79aa3ef4f7045e85257e695",
    "version": "2.58.236",
    "previous_sha": "f4ad6902f92a025f62f0054efb0e85c8c64b3844",
    "previous_version": "2.58.235",
    "dirty_tracked": false,
    "release_branch": "release/exp-e-trunc-lag-2.58.236",
    "exit": 0
  },
  "blockers": [],
  "non_blocking": ["EXP-E-REL-236-N01", "EXP-E-REL-236-N02", "EXP-E-REL-236-N03"],
  "carried_backlog": ["EXP-E-B03-N01"],
  "rfl": ["exact worker_lost trigger not reproduced", "production lag/model 8192 post-deploy only", "archive re-anchor not performed"],
  "deploy_approved": true
}
```

## 1. Lineage и состав

- База/rollback `f4ad6902f` (2.58.235) - предок tip. В диапазоне 4 first-parent коммита: 8db82e5db (B03 fix), 145f9a67a (B03 evidence), ab66b66e7 (bump), e0cc93246 (release docs). Merge-коммитов 0. Ранние 6 коммитов E-TRUNC/E-LAG повторно не cherry-pick'ались (base уже их содержит).
- Patch-id совпадают 1:1: `2b5347af4 -> 8db82e5db`, `66ed5cd28 -> 145f9a67a`.
- Product/test blob идентичны reviewed B03 `66ed5cd28`: `services/mca_experience_jobs.py` c8b38bde7, `tests/test_exp_e_trunc_lag_amendment.py` afb9302a, `tests/test_sxr_i2_fresh_stream_drain.py` a41372bc; `git diff --quiet 66ed5cd28 HEAD -- <3 files>` exit 0. N01 не «тихо» исправлен: код равен reviewed B03, evidence/runbook явно держат его backlog.
- Worktree чист; `origin/release/exp-e-trunc-lag-2.58.236` = tip.

## 2. Version wave и пины

- `APP_VERSION = "2.58.236"`; bump ab66b66e7 = 32 файла, +35/-35; все измененные строки - версии/assertions/`PROD_VERSION`, поведения не меняют.
- `git grep 2.58.235`: только `config/settings.py` (историческая запись Prior) и plans evidence; действующих пинов 2.58.235 в tests/tools/config нет (24 Python + 4 JS пина обновлены на 236).
- BOM/CRLF: блобы кода/тестов не меняли кодировку (settings BOM/CRLF сохранены); новые `release-2.58.236/test-output/*.txt` имеют BOM+CRLF (косметика).
- `git diff --check` exit 0.

## 3. DDL / schema

- `services/database.py`, `pg_db.py`, миграции/schema не менялись; новых таблиц/колонок/индексов нет.
- Независимый smoke на чистой БД из release worktree: `PRAGMA user_version=48`, 101 table. PG DDL 0 статически (DDL не добавлялся). Деплой code-only; PG backup/DDL не нужны.
## 4. Тесты (мой прогон, tip `e0cc93246`)

| Проверка | Команда | Результат |
|---|---|---|
| B03/amendment | `pytest tests/test_exp_e_trunc_lag_amendment.py -q` | 17 passed in 15.43s |
| Релевантный superset (18 файлов) | `pytest <18 experience files> -q -k "not deep_sleep_not_mixed_with_lessons"` | 326 passed, 1 deselected, 1 warning in 80.70s |
| Version pins (24 py) | `pytest <24 files containing 2.58.236> -q` | 856 passed, 4 failed in 84.86s |
| Same 4 на базе | те же 4 node ID на `f4ad6902f` (2.58.235) | 4 failed in 15.49s - идентично, не regression |
| JS pins | node hotfix7/8/9/10 | 4x OK, exit 0 |
| Schema smoke | чистая БД из release worktree | user_version=48, 101 table |
| Static | `py_compile`, `git diff --check`, plan gate | 0 / 0 / `inventory=15 manual=2 scoped=0 errors=0` |

Pre-existing `test_deep_sleep_not_mixed_with_lessons` B03 не трогал; он идентично падает на base 56e2450d2 (проверено в B03 re-review), в наборе deselected.

## 5. Manifest

- Я восстановил предыдущий `.deploy/release.json` из документированного deployed-состояния (`deployed_sha=f4ad6902f`, `version=2.58.235`) и выполнил `python tools/release_manifest.py --dry-run` на **фактическом HEAD** `e0cc93246`: exit 0, `version=2.58.236`, `deployed_sha=e0cc93246`, `previous_sha=f4ad6902f`, `previous_version=2.58.235`, `dirty_tracked=false`, `release_branch=release/exp-e-trunc-lag-2.58.236`. `.deploy` после прогона удален, worktree чист.
- Закоммиченный `manifest-dry-run.json` фиксирует bump ab66b66e7 (docs-коммит выше); это dry-run артефакт, а не финальный deployed SHA. Runbook §3.4 требует манифест по фактическому HEAD до restart, инструмент на HEAD работает (N01).
## 6. Runbook (postdeploy-runbook-2.58.236.md)

Проверены и присутствуют все обязательные шаги:

- Preflight: single-process (MainPID/NRestarts/pgrep, 1 процесс bot.py), read-only ACL sanity, текущее состояние 2.58.235/schema 48/NRestarts 0, последний experience.review не в застрявшем running/queued, disk audit, SQLite predeploy backup `keep=2`, PG backup/DDL не выполнять, настройки/override не сбрасывать.
- Deploy: fetch/pull --ff-only до authorized SHA, чистый porcelain, проверка product bytes против `66ed5cd28`, manifest по фактическому HEAD до restart, restart unit.
- Postdeploy: health/version 2.58.236, served bytes `/`/`web/app.js`, NRestarts 0, journal clean, schema 48/migrations 48/48/DDL 0, counters на completed (`batches_run>0`, `throughput_rows>0`, fresh lane, без шторма truncated), durable counters на terminal failed/worker_lost (`COUNTERS={}` недопустим), heartbeat/fencing (heartbeat чаще lease; N01 явно назван backlog, не выдается за исправленный), bounded 2-3 прохода 15-30 мин с фиксацией lag до/после, запрет подмены нулем и заявления о полном 5-дневном дренаже, disk audit + cleanup --apply.
- Rollback: primary `f4ad6902f` (2.58.235), health/schema 48/DDL 0/NRestarts 0; catastrophic fallback `56e2450d2` (2.58.234) только по отдельному решению, ручной DDL не выполняется; новые payload-ключи/counters старым кодом игнорируются, история не удаляется, `record_feedback` идемпотентен.
- Backlog/RFL: N01 nonblocking, worker_lost trigger RFL, production lag/model 8192 после деплоя, archive re-anchor не выполнялся.

## 7. Non-blocking

- **EXP-E-REL-236-N01**: закоммиченный `manifest-dry-run.json` содержит `deployed_sha=ab66b66e7` (bump), не tip `e0cc93246`; финальный манифест обязан генерироваться на фактическом HEAD (runbook, проверено). Трассируемость, не product.
- **EXP-E-REL-236-N02**: новые `release-2.58.236/test-output/*.txt` имеют UTF-8 BOM+CRLF (захват PowerShell). Косметика evidence.
- **EXP-E-REL-236-N03**: 4 version-pin теста и `test_deep_sleep_not_mixed_with_lessons` падают идентично на базе (pre-existing, задокументировано); не candidate-regression.
- **Carried EXP-E-B03-N01** (fencing `_fence=0`): nonblocking backlog B03, код не менялся и не выдается за исправленный; terminal write защищен store-гардом, payload-перезапись идемпотентна. Блокером 2.58.236 не является.
## 8. RFL / ограничения

- Точный триггер `worker_lost` 2.58.235 (registry/watchdog vs heartbeat) не воспроизведен; B03 закрывает heartbeat/counters/bounded retry, но registry/watchdog-потерю нужно подтверждать post-deploy.
- Реальный production-спад lag/throughput и успешность модели на 8192/уменьшенных окнах не измерены (deploy не выполнялся).
- Archive re-anchor не выполнялся.
- Я не выполнял deploy/SSH/LLM/прод; проверки основаны на release worktree, локальных тестах и manifest dry-run.
- `progress_scope.json`/`workflow_state.md` не изменялись.

## 9. Итог

Release 2.58.236 линейна, без merge; 2 patch-id-совпадающих cherry-pick поверх deployed `f4ad6902f`; product/test blobs байт-в-байт равны reviewed/approved B03 `66ed5cd28`; bump 32/35/35 только версии; DDL 0, schema 48; тесты 17/17, релевантный superset 326, version-pins 856/4 с теми же 4 pre-existing на базе; manifest на фактическом HEAD корректен; runbook покрывает preflight/backup/restart/health/counters (включая failed/worker_lost)/heartbeat/bounded lag/disk/rollback/RFL. **APPROVED_FOR_DEPLOY**; blockers нет. Деплой - штатным DevOps по runbook; E-LAG/DOD-B остаются RFL до post-deploy замера.