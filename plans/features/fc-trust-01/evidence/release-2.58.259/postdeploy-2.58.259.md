# Release 2.58.259 — deploy evidence (FCT-S3 retrieval + VMQ P-OLDROW)

Дата: 2026-11-27 13:46:06 UTC (состояние снято до 14:00 UTC).
Deployer: DevOps session `ses_de2ce377fffeFG6HXIdaOmwiR0`.
Независимое дельта-ревью: `delta-review-r1.md` (sha256 `85028d66688d9a8f96a6af64a14688926344a4541616c594c4a268df9a37c9c6`, verdict APPROVED_FOR_DEPLOY).

## Идентичность

| Поле | Значение |
|---|---|
| deployed_sha | `1defb4e05fc3ed5cd1566b46af4eac0abd73a814` |
| tree | `9d80ace52e36c28199d6391287ec4c662c50e226` |
| product tip | `bca5563be764dd3999b0cced9011e1e945bd9c0f` / tree `dd2bd55cfc6ca9b91d643cb6c52541872fab694b` |
| evidence tip | `1defb4e05` (добавляет только `plans/`) |
| previous | `886d11073cfdaa4646597c3a2b1ae09fde42c342` / 2.58.258 |
| APP_VERSION | 2.58.259 |
| manifest | `effect=deploy`, `deployed_at=2026-11-27T13:46:06.869646Z`, `deployer=devops-2.58.259`, `previous_sha=886d11073…`, `previous_version=2.58.258`, `dirty_tracked=false` |
| service | `ExecMainStartTimestamp=2026-11-27 13:46:10 UTC`, MainPID 977414, старт 14 s, health 12 s |

Checkout: `git fetch --prune origin release/fct-s3-2.58.259`, `FETCH_HEAD=1defb4e05`, `checkout --detach`; HEAD/tree совпали, tracked-dirty 0 до и после. Прод остаётся detached, как в 2.58.257/2.58.258.

Байтовая идентичность на хосте: `factcheck_planner.py` `3099bd9c…`, `search_aggregator.py` `9a708f2c…` (кандидат `2c811d98`), `mca_retrieval_context.py` `1f9bca3c…`, `direct_chat_service.py` `2fbf8ba3…` (кандидат `773503147`); нетронуты `safe_fetch.py` `7e7cf0a5…`, `factcheck_attribution.py` `bbcedf1b…`, `routes.py` `fa354eb4…`, `direct_execution.py` `f138c7a7…`. Дельта 114 путей, продуктовых файлов 5 (4 модуля + `config/settings.py` bump).

## Проверки

1. SHA/версия: `deployed_sha == checkout_sha == git HEAD == 1defb4e05`; provenance `{manifest: 2.58.259, runtime: 2.58.259, consistent: true}`; identity `code=verified_deployed`; `deployed_at < process_started_at`.
2. HTTP: local `/healthz` 200 `{"status":"ok","version":"2.58.259"}` `no-store`; `https://admin-bot.duckdns.org/healthz` 200 тот же body; `/api/health` 200. `ActiveState=active`, `NRestarts=0`, 1 процесс (ppid 1, 0 детей). Served index 1 543 225 B: 18 пинов `2.58.259`, 0 пинов `2.58.258`, 0 плейсхолдеров; `app.js` 2 722 117 B sha `781bac1c…` = диск; `app.css` 200.
3. Схема: `user_version=49`, tables 130, indexes 196, ddl_objects 327, `ddl_sha16=9b3fba48bfc4dde7` — identical before/after; DDL Δ = 0; `quick_check=ok`.
4. Сохранность: settings 549, digest32 `5328d0e05bbaa682724f466a62c45b4d`; prompts 29, sha16 `d307292e325ed68d`; редакции промптов 3 ключа (`prompts.direct_l1_planner_system_prompt`, `prompts.summary_l1_clusterizer_system_prompt`, `prompts.summary_l2_writer_system_prompt`) stamp `25129a232d3eb2a9`; embedding 4 строки, active 1 = `graph_facts_vec` gen2 `gemini-embedding-001` 3072 `default`. Все значения equal before/after (настройки правились владельцем в 12:16 UTC, до деплоя).
5. Откат: dry-run `tools/release_manifest.py --effect rollback --dry-run` → rc 0, `{deployed_sha: 886d11073, version: 2.58.258, effect: rollback}`; временный worktree на базе чистый и удалён. Фактический откат не выполнялся.
6. Диск: `df` 54 %, свободно ~43.05 GiB до и после; `disk audit` total 18.5 GiB (deploy_backup 2 = 12.7 GiB, db_backup 1 = 5.9 GiB); `disk cleanup --apply` deleted 0 freed 0 (пул уже keep=2: `predeploy-258257`, `predeploy-258258`). Новая полная копия БД не создавалась осознанно: DDL 0, откат code-only (P0-PROD-DISK-01 §5/§7).
7. Пост-окно 13:46:06→14:00: 1459 строк, 2 ERROR, 0 CRITICAL, 0 traceback, 0 ответов 5xx, 0 упоминаний `factcheck_planner`/`search_aggregator`/`mca_retrieval_context`/`direct_chat_service`. Оба ERROR — `anticliche_worker step=fetch status=error reason=sources_unavailable` (wikipedia), та же сигнатура до деплоя (01:21). WARNING: 1× `summary_memory` A06 embedding superseded, 1× `mca_vision claim sweep slow dur=7.43s`, 1× `anticliche no usable source`. 49 входящих, 17 `[transcribe] OK`, 80 `mca_event`, 34 события памяти/RAG.
8. Live-smoke выложенного кода (read-only, пользователь `adminbot`): FCT-S3 — `claim_relevance(require_anchor=True)` переводит word-overlap в `background_only`/`basis=['word_overlap_only']`, дефолтный профиль на том же тексте даёт `supports`; `rate_limit` отличается от `provider_error`. VMQ — `resolve_period_intent(subject_present=True)` → `multi_year/subject_scope`, `current_state` → `none`, `replace_allowed=false`, `subject_scope` отсутствует в `PERIOD_REPLACE_SOURCES`, `reserve_period_append` удерживает `[2024, 2025]`. На выложенном чекауте 75 passed (56 FCT-S3 + 19 VMQ) и 100 passed / 1 предсуществующий red (`test_vmq_mem_slice_b.py::TestHistoricalMeaningSelection::test_quota_is_bounded_by_slots_and_never_adds_current_year`).

## Находка (не вызвана релизом, требует триажа)

`PRAGMA integrity_check` по `local_database.db`: `malformed inverted index for FTS5 table main.graph_facts_fts`.
Диагностика: external-content FTS над `graph_facts`; `graph_facts` = 44 196 строк, FTS-вид = 44 196, но `graph_facts_fts_docsize` = 44 216 (20 устаревших записей). MATCH работает (0.00 с), в журнале за 7 дней 0 упоминаний `inverted index`. Релиз не пишет в `graph_facts`/FTS и не меняет DDL — латентное состояние данных, обнаруженное проверкой. Зарегистрировано как отдельная задача `p0-fts-index-integrity-01`.

## Ограничения доказательств

Модельное поведение на реальном живом вводе не проверялось: инъекция сообщения в личный чат владельца запрещена, поэтому подтверждены коды исходов, профиль evidence и резерв старшего периода на выложенном коде, а не ответы модели. Фактический откат и восстановление из бэкапа не выполнялись (dry-run + наличие базы).

## Урок инцидента 2.58.258

Скрипт работал под `umask 0022`; для всех 114 изменённых путей `chown adminbot:adminbot` + 644/755; проверка чтения сервисным пользователем — 0 отказов, включая `config/settings.py`, `web/`, `services/`; `import_ok app_version=2.58.259`; `NRestarts=0`, `PermissionError` нет.

## Служебное

SSH: 6 последовательных одиночных подключений (recon, деплой, пост-проверки, атрибуция, 2 коротких FTS-проверки), без неудачных auth. `/tmp/rev259` на проде (7.2 МБ, 22 файла) удалён, `stray_rev259=0`; временный worktree удалён, `git worktree list` = только `/var/www/admin_bot`; локальные скрипты удалены; фоновых процессов не оставлено.
