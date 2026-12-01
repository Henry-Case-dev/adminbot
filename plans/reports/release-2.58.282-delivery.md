# Release 2.58.282 — delivery (production)

Дата: 2026-12-01 (UTC-время хоста: 2026-11-30 23:38–23:59). Хост: `192.255.209.205`,
каталог `/var/www/admin_bot`, unit `admin_bot`. Роль: DevOps. Telegram-сообщений не отправлялось.

## 1. Развёрнутый кандидат

| Роль | Значение |
| --- | --- |
| Candidate commit | `1682bcbdc5e5a2cd4ff3fe4d6b90e265ab96274c` |
| Candidate tree | `00612760890a7792037d7f7506f30c9e63580d71` |
| Evidence tip (не деплоился) | `e864e3e7b23907dad89e8ea426c85c06a84a72e4` (tree `a8be6ffa…`) |
| Base / предыдущий production | `b08b84d966817eba00a5a8d7780e7f72c52a67c5` (2.58.281, tree `a1af6239…`) |
| Review | `plans/reports/release-2.58.282-delta-review-r1.md`, commit `f65832b7c`, SHA-256 `1d8b2d05e119771324dc6693b0e770fbfa1fcfe125e09d6eaf88049f961b9617`, **APPROVED_FOR_RELEASE_PREPARATION** |
| Published ref | `refs/heads/release/2.58.282` = `1682bcbdc…` (новая ветка, push без `--force`); `git ls-remote` вернул точный SHA |
| Diff base→candidate | 12 файлов = 7 LP-11-B + 5 version/docs; `prompts/`, `media/`, `migrations/`, `alembic/`, `.env` — **0** |
| LP-11-B patch identity | `git diff b08b84d96 c07985d5c` SHA-256 `8a96b75926b89ce978bcffa845b00f88b4f2dad4e8df445baf2aa64e10952bc1` — **совпал** с одобренным патчем (проверено локально, байты через cmd-редирект) |
| Версия | `config/settings.py` меняется ровно в одной строке: `APP_VERSION 2.58.281 → 2.58.282` (построчное сравнение обоих блобов, 3665 строк, отличие только в строке 3618); других config-значений релиз не меняет |

## 2. Preflight (до изменений)

- `HEAD=b08b84d96`, tree `a1af6239`, ветка `release/2.58.275`, `git status` — только `?? .cache/`.
- `APP_VERSION` = `2.58.281`; health `127.0.0.1:8000/healthz` и публичный — **200 `2.58.281`**.
- Unit: `ActiveState=active`, `SubState=running`, `NRestarts=0`, `ExecMainStatus=0`, `ActiveEnterTimestamp=22:31:06Z` (uptime с релиза 2.58.281).
- SQLite: `user_version=51`, **134** таблицы, 203 индекса, `mca_topics` **0**, `mca_topic_links` **0**, `smart_messages` 2 126 749, книга миграций 40 строк / голова 51.
- БД: `local_database.db` 7 833 178 112 B, WAL 14 172 832 B.
- `.env` sha256 `a490fc0c814143a7e710b03d70ffe6bc13b7b4165cfebd6a8ba59f422a9fe916`; `.cache` 2 файла, aggregate `fc9ca921e1c322a29c007b0d5395b7f09eefce34d486d31581531c1e8538bc2d`.
- Диск: `/dev/vda1` 99G, занято 54G, **свободно 40G (58%)**. Миграции в релизе нет, поэтому полная копия БД не создавалась (см. §7).

## 3. Деплой кода

```
git fetch origin refs/heads/release/2.58.282 → FETCHED=1682bcbdc… (совпал)
base_is_ancestor=1, ahead=2, diff_files=12
git merge --ff-only 1682bcbdc…  → Fast-forward, 12 files changed, 1891 insertions(+), 14 deletions(-)
post_head=1682bcbdc5e5a2cd4ff3fe4d6b90e265ab96274c  post_tree=00612760890a7792037d7f7506f30c9e63580d71
post_status = только ?? .cache/
env_unchanged=1  cache_unchanged=1  prompts_media_migrations_touched=0
appver = APP_VERSION = "2.58.282"
```

Изменённые файлы (фактически применённые): `config/settings.py`, `plans/docs/param-registry-round1025.meta.md`,
`plans/features/.../evidence/lp11b-topic-consolidation-2026-12-01.md` (A), `services/mca_exploration.py`,
`services/mca_gates.py`, `services/memory_maintenance.py`, `services/memory_topic_jobs.py` (A),
`tests/test_lp11b_memory_topic_consolidation.py` (A), `tests/test_p0_scheduler_loop.py`,
`tests/test_q07_field_stats.py`, `tools/ui_mod_acl_m4b2_status_e2e.py`, `tools/ui_mod_acl_m4b3_status_e2e.py`.

Конфигурация и данные не затронуты: `.env` и `.cache` побайтно те же, что до деплоя.

## 4. Перезапуск и runtime

`systemctl restart admin_bot` выдан 23:38:12Z, `ActiveEnterTimestamp=23:39:12Z`.

| Проверка | Результат |
| --- | --- |
| HEAD / tree | `1682bcbdc…` / `00612760890a…` — точное совпадение |
| Handoff миграций | `[database] migrations: start \| current user_version=51 \| pending=[]` → `complete \| user_version=51 \| total 0.0s` (шагов нет, как и предсказано) |
| Локальный health | **200 `{"status":"ok","version":"2.58.282"}`** в 23:39:37, 23:53:17, 23:59:01 (трижды) |
| Публичный health | **200** в 23:39:37, 23:53:17, 23:59:01; тело `2.58.282` подтверждено |
| Unit | `active/running`, `NRestarts=0`, `ExecMainStatus=0`, uptime ≥ 20 мин |
| Схема после старта и после первого прогона джобы | `user_version=51`, **134** таблицы, 203 индекса — не изменилась |
| Journal (1508 строк с 23:39) | CRITICAL **0**, `database is locked` **0**, ImportError/ModuleNotFoundError **0**, ERROR **2** и Traceback **1** — оба класса pre-existing, вне релиза (ниже) |

Pre-existing шум в журнале (не регрессия этого релиза):

- ERROR ×2 — `services.anticliche_worker`, `step=fetch status=error reason=sources_unavailable wikipedia`
  (внешний источник); тот же код писал это 11 раз за 2 суток **до** деплоя.
- Traceback ×1 (23:57:33) — `services/mca_experience_jobs` `_semantic_llm_call` → `RuntimeError: Cannot send a request,
  as the client has been closed.`; этот путь логирует `[mca16] semantic batch failed — retry next pass` и до релиза
  (55 таких WARNING за 2 суток). Файл релизом не менялся.

## 5. Новая джоба: регистрация, гейт, первый прогон

**Гейт.** В `.env` и в `systemctl show -p Environment` ключа `MCA_MEMORY_TOPIC_CONSOLIDATION_ENABLED` нет
(`env_raw=None`) → `topic_consolidation_env_enabled=True`, `topic_consolidation_enabled=True` (заводское ON).
Проверено импортом в venv на сервере с загруженным `.env`.

**Регистрация.** `23:39:16,644 - apscheduler.scheduler - Added job "MemoryMaintenanceService._tick_topic_consolidation"
to job store "default"`. По коду: интервал 900 с, `misfire_grace_time=60`, `max_instances=1`, `coalesce=True`,
гейт читается на каждом заходе, вне dream-package.

**Первый прогон.** Тик сработал в 23:54:16Z (через 900 с после старта), завершился 23:58:17Z.
`[lp11b] topic consolidation tick | status=partial chats=5 deferred=0 errors=0`; durable-задачи `task_jobs`:

| chat_id | job_id (первые 8) | status / reason_code | batches | episodes | linked | topics_created | links | unresolved | errors |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| -1004482340693 | `87bad2bf` | `completed` / `topic_consolidation_completed` | 2 | 46 | 36 | 62 | 88 | 10 | 0 |
| -1002661910336 | `f610837c` | `paused` / `topic_consolidation_partial` | 6 | 230 | 149 | 288 | 356 | 81 | 1 |
| 134812796 | `c28e823f` | `completed` | 1 | 1 | 1 | 1 | 1 | 0 | 0 |
| 527255716 | `ee20354a` | `completed` | 1 | 1 | 0 | 0 | 0 | 1 | 0 |
| 529151103 | `60f7faab` | `completed` | 1 | 1 | 0 | 0 | 0 | 1 | 0 |

- `kind=memory.topics.consolidate`, `owner=lp11b`, coalesce key `memory.topics.consolidate:<chat_id>` —
  ровно одна строка на чат (singleflight), `attempt=1`, `max_attempts=3`.
- Один батч чата `-1002661910336` упал на провайдере: `23:57:31 [lp11b] topic batch failed | chat=-1002661910336 |
  reason=model_unavailable` → батч не применён, `errors=1`, курсор сдвинут, остальные батчи чата и остальные чаты
  доработали, задача закрылась честным `paused/topic_consolidation_partial` (не ложный `completed`), повтор после
  in-memory backoff 1 ч. Секундой позже тот же провайдерный сбой дал pre-existing WARNING в `mca_experience_jobs`.
- Реестр тем реально наполнился: `mca_topics` **351** (62 + 288 + 1), `mca_topic_links` **445** (88 + 356 + 1);
  суммы совпадают с counters задач. Чаты `527255716`/`529151103` остались без тем — модель не дала ни одной
  разрешимой метки (`unresolved=1`), это честный результат, а не сбой.

## 6. Диск и retention

- До/после: занято 54G, **свободно 40G (58%)**, изменений нет (полной копии БД не требовалось).
- `manage.py disk audit`: db_backup 1 × 6,6 GiB (`local_database_20261130.db`), deploy_backup **2** × 12,7 GiB
  (keep=2 соблюдён), facts_export 8,7 MiB, jsonl_retention 5, other 7, immutable 0; всего 19,3 GiB.
- `manage.py disk cleanup` (dry) `candidates=0`; `--apply` → `deleted=0 bytes_freed=0 skipped=0 errors=0`.
- Временные артефакты агента на сервере удалены (`/tmp/p_*`, `/tmp/ab282_*`), проверка `temp_clean=1`;
  своих transient-юнитов/фоновых процессов не создавалось.

## 7. Откат (не использовался)

1. **Только код** (миграции в релизе нет): `git reset --hard b08b84d96…` + `systemctl restart admin_bot`.
   Схема остаётся v51/134 таблицы; код 2.58.281 таблицы `mca_topics*` не читает — данные релиза для него инертны.
2. **Аварийное выключение джобы:** `MCA_MEMORY_TOPIC_CONSOLIDATION_ENABLED=off` в `.env` (или drop-in unit) +
   restart — тик выходит до любого SQL/LLM-вызова. Env читается при старте процесса, поэтому нужен перезапуск.
3. **Данные:** реверс не требуется — релиз только аддитивен (`mca_topics`, `mca_topic_links`, строки `task_jobs`);
   удалять их при откате кода не нужно. Полное восстановление БД (только при порче данных, чего не было):
   `local_database_20261130.db` (v51) в `backups/`.

## 8. Честные ограничения

- Оценка долгосрочного качества тем (и качество LLM-меток) не входит в инженерную приёмку: измерены регистрация,
  гейт, реальный первый прогон и фактические строки реестра.
- Один батч чата `-1002661910336` остался непримененным из-за провайдерного `model_unavailable`: 149 из 230
  эпизодов размечены в первом прогоне, остальные будут добираться следующим проходом. Это честный `partial`,
  не выданный за `completed`.
- Второй прогон (через 900 с после первого, с истёкшим backoff — не ранее 1 ч) в этом окне не наблюдался;
  план-задача создаётся тиком, ручных триггеров не было.
- UI/Telegram-поверхностей релиз не меняет: Playwright/Browser Use и отправки в чат неприменимы.
- Версия проверена по health-эндпоинту (`version`) и литералу `APP_VERSION`; `journalctl`-проверки ограничены
  окном с 23:39 UTC.

## 9. Итог

`1682bcbdc5e5a2cd4ff3fe4d6b90e265ab96274c` (tree `00612760890a…`) доставлен fast-forward'ом с `b08b84d96`,
LP-11-B патч байт-идентичен одобренному (`8a96b759…`), миграции не потребовалось (v51/134 без изменений).
Подтверждены точная identity HEAD/tree/`APP_VERSION`, health 200/2.58.282 локально и публично (трижды), стабильный
unit (`NRestarts=0`), отсутствие новых ошибок/lock/import-сбоев, сохранность `.env`/`.cache`, эффективный гейт ON,
зарегистрированная джоба и **реальный первый прогон**: 5 durable-задач, 351 тема, 445 связей, 4 задачи `completed`,
1 честный `partial` по провайдерному сбою. Диск и retention в норме, откат готов (код-only), не потребовался.
