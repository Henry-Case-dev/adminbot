# Release 2.58.281 — delivery (production)

Дата: 2026-12-01 (UTC-время хоста: 2026-11-30 22:23–22:34). Хост: `192.255.209.205`,
каталог `/var/www/admin_bot`, unit `admin_bot`. Роль: DevOps. Telegram-сообщений не отправлялось.

## 1. Развёрнутый кандидат

| Роль | Значение |
| --- | --- |
| Candidate commit | `b08b84d966817eba00a5a8d7780e7f72c52a67c5` |
| Candidate tree | `a1af6239b2403cbfdd5af1e9fb0d1cd068bf0eba` |
| Evidence tip (не деплоился) | `27d57042712098d5696b8ba99eefad016533a29c` (tree `635ca545…`) |
| Base / предыдущий production | `d774d75223fdf6488fa8fae72d6f252c37cf9707` (2.58.280, tree `b0306a78…`) |
| Review | `plans/reports/release-2.58.281-delta-review-r1.md`, commit `829a5b183f3932829000d72b6fc03546fbaabb46`, SHA-256 `9a3bcd0e08618d1eaf7636b43ecf979d72b0056f9f4e95bc9028a8855639eb5b`, **APPROVED_FOR_RELEASE_PREPARATION** |
| Published ref | `refs/heads/release/2.58.281` = `b08b84d96…` (new branch, push без `--force`), `git ls-remote` вернул точный SHA |
| Diff base→candidate | 12 файлов; `prompts/`, `media/`, `migrations/`, `alembic/` — 0 |

## 2. Preflight (до изменений)

- `HEAD=d774d752`, tree `b0306a78`, ветка `release/2.58.275`, `git status` — только `?? .cache/`.
- Unit: **`Type=simple`**, `Restart=always`, `TimeoutStartSec` не задан (default), `User=adminbot`,
  `EnvironmentFile=/var/www/admin_bot/.env`, `ExecStart=venv/bin/python bot.py`, `active/running`, `NRestarts=0`.
  Миграция в старте идёт в процессе (не ExecStartPre), поэтому для F1 выбран путь «миграция при остановленном сервисе».
- `APP_VERSION` в коде = `2.58.280`; health `127.0.0.1:8000/healthz` = 200 `2.58.280`; публичный health = 200.
- SQLite: `user_version=50`, 132 таблицы, 197 индексов, книга 39 строк (голова 50), объектов `mca_topic*` нет.
- БД: `local_database.db` = 7 820 525 568 B (1 909 308 × 4096), WAL 6 221 232 B; свободно 43 661 676 544 B (41G) — guard требует 2× ≈ 15,6 GB, запас есть.
- `.env` sha256 `a490fc0c814143a7e710b03d70ffe6bc13b7b4165cfebd6a8ba59f422a9fe916`; `.cache` — 2 файла, aggregate `dc61b4ea279bfe9e48b90c7e281977eb68e96edab76fe4a1f134ca768c05ee0d`.
- Pre-migration копия на входе: `pre_migration_20261128_040748.db` 6 596 562 944 B (v50).

## 3. Деплой кода

```
git fetch refs/heads/release/2.58.281 → FETCHED=b08b84d96… (совпал)
base_is_ancestor=1, ahead=2, diff_files=12
git merge --ff-only b08b84d96… → Fast-forward 2 файла
post_head=b08b84d966817eba00a5a8d7780e7f72c52a67c5  post_tree=a1af6239b2403cbfdd5af1e9fb0d1cd068bf0eba
post_status = только ?? .cache/
```

## 4. Миграция v50 → v51 (R281-F1)

Сервис **остановлен** (`systemctl stop admin_bot`, `inactive`, процессов `bot.py` — 0), затем миграция
выполнена штатным каноническим входом приложения — `DatabaseService.initialize()` (тот же путь, что
`bot.py:345` на старте, без ExecStartPre) — через transient unit с жёстким пределом:

```
systemd-run --unit=ab281-migrate --property=Type=oneshot --property=TimeoutStartSec=7200 \
  --property=WorkingDirectory=/var/www/admin_bot --property=User=adminbot --property=Group=adminbot \
  venv/bin/python /tmp/ab281_migrate.py      # DB_PATH=local_database.db
```

| Параметр | Факт |
| --- | --- |
| Старт / финиш | 22:23:13Z → 22:30:14Z, **421,3 s** (7 мин) |
| Результат unit | `Result=success`, `ExecMainStatus=0`, `Deactivated successfully` |
| Backup-guard | `pre_migration_20261130_222313.db`, **7 366 033 408 B**, `user_version=50`, 132 таблицы, `mca_topic*` отсутствуют |
| Содержимое копии | `smart_messages` 2 126 739, `mca_events` 752 939 — **идентично живой БД** |
| Integrity копии | `integrity_check == ok` выполнен самим guard'ом при создании (без него шаг не применяется); файл с тех пор read-only, повторный полный `integrity_check` не запускался (честное ограничение, §9) |
| Ротация | `keep=1` удалил старую `pre_migration_20261128_040748.db` (F2 как предсказано); deploy-пул `keep=2` не тронут |

**Схема после миграции (проверено ДО старта сервиса):**

| Проверка | Значение |
| --- | --- |
| `user_version` | **51** |
| Таблицы | **134** = 132 + `mca_topics`, `mca_topic_links` |
| Индексы | **203** = 197 + 4 `idx_mca_topic*` + 2 неявных `sqlite_autoindex_mca_topic*` (UNIQUE) |
| Новые объекты | ровно: `mca_topics`, `mca_topic_links`, `idx_mca_topics_chat_state`, `idx_mca_topic_links_chat_topic`, `idx_mca_topic_links_episode`, `idx_mca_topic_links_story` (+2 autoindex) |
| Книга миграций | 40 строк, голова 51, **ровно одна** строка `version=51 name=memory_topics_v51` |
| Legacy-схема | digest 225 объектов **идентичен** pre-state `7e9a8967489b8f5f9f953922b2764e3983b5047489684356e8cab03de943fb83` |
| Данные | `smart_messages` 2 126 739 (без изменений), `self_diag_samples` 1 094, `schema_migrations` 39→40 |
| Каталог тем | `mca_topics` 0, `mca_topic_links` 0 (честно пусто) |

Примечание: в брифе указано «103 таблицы» — это цифра локального prod-like fixture (101+2); на этом
production legacy-надстройка даёт 132 таблицы, поэтому корректный факт здесь 134 (+2).

## 5. Старт и проверка runtime

`systemctl start admin_bot` → 22:31:20Z, health 200 через 15 s (ActiveEnterTimestamp 22:31:06Z).

| Проверка | Результат |
| --- | --- |
| HEAD / tree | `b08b84d96…` / `a1af6239…` — точное совпадение |
| `APP_VERSION` | literal `2.58.281` в `config/settings.py` |
| `git status` | только `?? .cache/` |
| Локальный health | 200 `{"status":"ok","version":"2.58.281"}` дважды (22:31, 22:34) |
| Публичный health | 200 `{"status":"ok","version":"2.58.281"}` дважды |
| Unit | `active/running`, `NRestarts=0`, `ExecMainStatus=0`, стабильно ≥3 мин |
| Journal (655 строк с 22:31) | Traceback **0**, CRITICAL **0**, ERROR **0**, `database is locked` **0**, ImportError/ModuleNotFoundError **0** |
| Handoff миграции | `[database] migrations: start \| current user_version=51 \| pending=[]` → `complete \| user_version=51` (guard не повторялся — шагов нет) |
| Diff base→HEAD | 12 файлов; prompts/media/migrations/alembic — **0** |
| `.env` | sha256 `a490fc0c…` — не изменён |
| `.cache` | 2 файла, aggregate `dc61b4ea…` — не изменён |

## 6. Поведение новых endpoint'ов (production, реальный HTTP)

| Запрос | Ответ |
| --- | --- |
| `GET /api/memory/topics` без initData | **401** (маршрут смонтирован, не 404) |
| `GET /api/memory/topics/{id}` без initData | **401** |
| Подписанный initData global admin (`5885953495`), `chat_id=5885953495` | **200**: `state=ok`, `total_registered=0`, `topics=[]`, `coverage.status=unknown` |
| initData с испорченной подписью | **401** |
| Несуществующая тема `999999999` | **404** `{"detail":"тема не найдена"}` |
| `chat_id=0` | **422** |
| `period=2026-11` | **200**, `totals` = нули, `coverage=partial` (в чате есть реальная история; нули — точный производный счёт по пустому реестру, не измерение истории — LP-11-C) |

initData подписан локально на сервере из штатного токена (значение не печаталось и не покидало хост),
Telegram-клиент не использовался.

## 7. Диск и retention

- До/после: `/dev/vda1` 53G→54G занято, **40G свободно (58%)**; guard использовал пик ~7,4 GB и освободил его ротацией.
- `manage.py disk audit`: категории db_backup 7,1 GiB ×1, deploy_backup 6,8 GiB ×2, facts_export 8,7 MiB, прочее < 1 MiB; immutable 0.
- `manage.py disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0` (deploy-пул уже keep=2).
- Временные артефакты агента удалены: `/tmp/ab281_*` — 0 файлов, transient unit снят (`reset-failed`), посторонних процессов `ab281` нет.

## 8. Откат (не использовался)

1. **Только код:** `git reset --hard d774d752…` + `systemctl restart admin_bot` — безопасен: Reviewer проверил,
   что код 2.58.280 на БД v51 работает как no-op и версию не понижает (таблицы не читаются).
2. **Схема:** при остановленном сервисе `DROP TABLE IF EXISTS mca_topic_links; DROP TABLE IF EXISTS mca_topics; PRAGMA user_version = 50;`
   (строка книги v51 остаётся и не мешает — проверено Reviewer'ом).
3. **Полное восстановление:** вернуть `pre_migration_20261130_222313.db` (v50, 7,37 GB, данные совпадают) на место
   `local_database.db`, удалить его `-wal`/`-shm`, стартовать.

## 9. Честные ограничения

- Повторный полный `integrity_check` 7,4 GB копии не запускался: guard выполнил его при создании и без `ok` миграция
  не применялась; файл после этого не изменялся.
- Аутентифицированный 200 проверен локально подписанным initData на сервере, а не живым Telegram-клиентом; UI-изменений
  релиз не содержит (Playwright/Browser Use к нему неприменимы).
- `.deploy/release.json` по-прежнему содержит устаревший `deployed_sha` (2.58.275) — это pre-existing состояние,
  отмеченное ещё в 2.58.280, релизом не затрагивалось.
- Долгосрочное качество агрегатов тем (LP-11-B/C) не оценивается: каталог после выката пуст.
- Падения version-pin тестов (`max(steps)==48`, `len(REGISTRY)==668`) — pre-existing test-debt, воспроизведён на базе (review §4).

## 10. Итог

`b08b84d966817eba00a5a8d7780e7f72c52a67c5` (tree `a1af6239…`) доставлен fast-forward'ом с `d774d752`,
сервис поднят после ручной миграции v51 (421,3 s, сервис был остановлен, guard-копия создана и проверена).
Подтверждены точная identity HEAD/tree/APP_VERSION, health 200/2.58.281 локально и публично дважды,
стабильный unit (NRestarts 0), отсутствие traceback/lock/import-ошибок, аддитивная схема v51 (+2 таблицы,
+4 индекса, ровно 1 строка книги, legacy-схема и данные без изменений), сохранность `.env`/`.cache`,
поведение `/api/memory/topics` 401/200/404/422, диск и retention. Откат готов на трёх уровнях, не потребовался.
