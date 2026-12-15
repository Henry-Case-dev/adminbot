# OPS-BACKUP-SINGLE-COPY-01 — Builder evidence

Base: `a763df868eec9debe2c34aefe7c921d3be7d0616` (branch
`ops/backup-single-copy-2026-12-15`). Builder stage only: production was
read-only recon; no deploy, cleanup, version bump, AGENTS.md or harness edit.

## Что изменено

- `services/memory_backup.py`: один проверенный current snapshot
  Adminbot SQLite (`local_database_current.db.zst`/`.db` + manifest), Online
  Backup API с pinned WAL-снимком (VACUUM INTO/sqlite3 CLI fallback),
  потоковое zstd-сжатие только при выигрыше (<=95 % размера), атомарная
  temp→проверка→publish→manifest замена, pending-manifest recovery,
  проверка свободного места (1.25×/2.10×, безопасный fallback на несжатый),
  переиспользование свежего verified snapshot (daily/pre-migration/pre-deploy/
  memory-rebuild, окно 3600 с, env `ADMINBOT_BACKUP_REUSE_SECONDS`),
  детерминированная классификация релизов `decide_release_backup` /
  `ensure_release_backup`, restore/verify/adopt.
- `services/backup_storage.py`: единая граница `BackupStorage` +
  `LocalFilesystemBackupStorage` (atomic publish/promote/fsync/лок); будущий
  защищённый remote store реализуется без переписывания lifecycle; сейчас
  remote не требуется, локально standalone.
- `services/disk_retention.py`: единый full-copy пул (daily/current,
  pre_deploy/predeploy/pre_t/pre_migration/memory_rebuild) — не более одной
  постоянной копии; manifest-referenced current защищён; fail-closed verify;
  WAL/SHM удаляются только со своей удалённой копией; PG/config/radio/
  working DB/WAL/SHM не матчатся. `keep` жёстко ограничен 1.
- `services/memory_rebuild.py`: safety backup использует unified current
  snapshot, отдельный пул `memory_rebuild_*` больше не создаётся.
- `manage.py`: `backup status|ensure|verify|restore|adopt` (ensure учитывает
  release classification; restore проверяет checksum/decompress/integrity до
  атомарной замены; adopt принимает legacy-копию без создания новой).
- Документация: `docs/runbook-disk-retention.md` (политика, формат, деплой,
  миграции, откат, точная restore-процедура), `README.md`,
  `docs/README.md`, исторические заметки помечены как исторические,
  `.env.example`, комментарий `config/settings.py`.
- Тесты: новый `tests/test_backup_single_copy.py` (19 проверок) и
  адаптация существующих memory_backup/disk_retention/migration/rebuild
  тестов к новому контракту.

## Исправления по независимому review (R2, 2026-12-15)

- **B1 fail-closed manifest/integrity.** `services/backup_storage.py` получил
  единый `validate_snapshot_manifest` (schema/dataset/kind/status, канонический
  filename/format/compression, размеры, SHA-256, sqlite integrity/version/
  schema_objects, timestamps, purposes, verification, source). `disk_retention`
  проверяет ВСЕ обязательные поля manifest и **фактический SHA-256** защищаемого
  current-файла (same-size corruption/substitution отклоняется). При
  отсутствующем manifest действует legacy-политика (один новейший, без удаления
  единственной копии); при невалидном/повреждённом manifest:
  `plan_cleanup` возвращает пустой план, `apply_cleanup` abort
  `current_backup_unverified` без единого удаления, прямой `prune_db_backups`
  возвращает `[]` и ничего не удаляет. Валидный current по-прежнему защищён и
  очистка legacy работает.
- **B2 sidecars.** `apply_cleanup` удаляет точные `-wal`/`-shm`/`-journal`
  компаньоны и для `db_backup` (`local_database_*`, `memory_rebuild_*`), и для
  `deploy_backup`; `prune_db_backups` делает то же. Sidecars сохраняемой копии
  и рабочей `local_database.db` не затрагиваются; добавлены тесты.
- **Nonblocking.** В `restore_current_snapshot --force` удаляются также
  устаревшие `target-journal` (документировано); добавлены тесты stale
  code-only snapshot + `ADMINBOT_BACKUP_REUSE_SECONDS`/`--reuse-seconds`
  (reuse vs fresh replacement без дубля); убран vacuous `or True` в
  retention-тесте; `plans/MEMORY.md` обновлён на single-copy политику;
  `tools/disk_retention.py` явно помечен HISTORICAL old-host script, его
  default DB-anchor rule приведён к `keep_newest=1`/`keep_current_month=False`
  с сохранённым denylist (текущий `backups/` он не управляет; DevOps проверяет
  legacy-копии явно). `tests.txt` содержит точные команды и полный node list
  (429 тестов).

## Формат/время/сжатие/восстановление (см. `benchmark.md`)

Локальная изолированная реалистичная копия 403 MB (синтетическая БД:
текст/JSON/структурированные embeddings, WAL + живой writer): Online Backup
API + `integrity_check` + публикация — 2.14 с; zstd `-3 -T1` — 0.46 с,
ratio 0.162 (65.4 MB), unified compressed snapshot — 2.10 с; deep verify —
2.15 с; restore с integrity_check — 1.79 с; `VACUUM INTO` alone — 0.59 с
(выбран Online Backup API: отдельное read-only соединение/pinned snapshot,
без перезаписи БД и без блокировки соединения бота; VACUUM INTO оставлен
fallback). На prod доступен `/usr/bin/zstd` 1.5.5; Python 3.12.3.

## Проверки

- `python -m pytest` (Python 3.12 venv) по затронутым файлам после R2:
  **429 passed** (точные команды и полный node list — `tests.txt`), включая `test_backup_single_copy.py`,
  `test_memory_backup.py`, `test_disk_retention_round1024.py`,
  `test_disk_retention_deploy_backups.py`, `test_disk_retention_server_t4506.py`,
  `test_mca14_schema_additive_round1027.py`, rebuild/consolidation,
  mca08/09/10b/16/17/18, lp11a, fc_trust, asap7, t5150. Pre-existing
  unrelated failures в полном дереве: BOM-AST в `test_p0_scheduler_loop.py` /
  `test_memory_identity.py` и устаревшие ожидания версии схемы 48 в
  `test_memory_communities_migration.py` (база уже на v64) — не вызваны
  этим изменением.
- `compileall` (Python 3.12): затронутые services/manage/tools/tests — OK
  (ранее также services/config/handlers/web/bot/manage — OK).
- `git diff --check` — OK.

## Production read-only baseline (2026-12-15 16:26 UTC, `vanilla-dream-vps`)

Полный вывод — `baseline-prod-readonly.txt`; ничего не изменялось и не
удалялось.

- `/dev/vda1`: 99G, used 62G, avail 32G, **66%**; `df -P` total
  103,083,636 KiB, used 64,393,104 KiB, avail 33,431,580 KiB.
- `/var/www/admin_bot` = 49G; рабочая БД `local_database.db` 12,764,319,744 B
  + WAL 15,771,392 B + SHM 65,536 B; SQLite magic ok, `user_version=64`,
  page_count 3,116,322, 482 schema objects.
- Полные legacy-копии в `backups/` (3 шт., суммарно 35,420,291,072 B =
  ~32.99 GiB; manifest текущей копии ещё нет):
  - `local_database_20261215.db` 11,771,191,296 B, 2026-12-15 00:08:36 UTC,
    uncompressed SQLite, magic ok, user_version 64, 482 objects;
  - `pre_deploy_2.58.349_20261214T213751Z.db` 11,809,800,192 B,
    2026-12-14 21:45:12 UTC, magic ok, user_version 64;
  - `pre_deploy_2.58.350_20261215T002355Z.db` 11,839,299,584 B,
    2026-12-15 00:32:26 UTC, magic ok, user_version 64.
- `facts_20261215.txt` 12,379,702 B; `predeploy-258234-pg-...dump` 107,847 B;
  config/dossier каталоги сохранены. В корне checkout и `/tmp` нет
  `pre_migration_*.db`/staging-копий.
- `admin_bot` active; `/healthz` 200 `{"status":"ok","version":"2.58.350"}`;
  checkout HEAD `960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d` (branch
  `release/2.58.350-lp-fixes`); все проверенные radio-юниты
  (`vanilla-dream-radio-api/icecast/station/liquidsoap`) active; Docker
  `adminbot-postgres`, `adminbot-telegram-bot-api`, `adminbot-cobalt` healthy.
- Read-only сэмпл 16 MiB из середины daily (offset 4096 MiB) через `zstd -3`
  дал 1,582,035 B (ratio ~0.094); это только сэмпл, не полный замер.

## Способ восстановления (кратко; точно — runbook §5)

```bash
systemctl stop admin_bot
cd /var/www/admin_bot && source venv/bin/activate
python manage.py backup status --verify
python manage.py backup verify
python manage.py backup restore --target /var/www/admin_bot/local_database.db --force
systemctl start admin_bot
curl -fsS http://127.0.0.1:8000/healthz
```

`restore` до замены проверяет SHA-256, декомпрессию и `PRAGMA integrity_check`
во временном файле; при `--force` атомарно заменяет цель и удаляет её
устаревшие `-wal`/`-shm`. Current snapshot при этом сохраняется.

## Релизы, которым больше не нужна новая полная копия

Обычный code-only релиз (код/документация/UI/конфиг без DDL и необратимых
изменений данных) с **доказанной** совместимостью старого кода со схемой:
`manage.py backup ensure --purpose deploy --release-class code-only
--old-code-schema-compatible yes` переиспользует существующий проверенный
снимок и не создаёт новую 11-гигабайтную копию. Без доказанной
совместимости / с DDL / необратимыми изменениями создаётся/переиспользуется
актуальный проверенный снимок. Ближайший фактический пример — деплой
`2.58.350` (code-only, `user_version` 64 совпадает с текущими снимками);
после перехода новый код сможет переиспользовать current snapshot.

## Пробелы/что осталось DevOps (вне Builder stage)

- Production cleanup не выполнялся: на VPS остаются 3 legacy-копии (~33 GiB).
  После независимого review DevOps должен: `backup adopt --expected-user-version 64`
  (принимает существующую проверенную legacy-копию без создания новой),
  `backup verify` (полный integrity/prod-замер), `disk cleanup --apply`
  (оставит одну current), проверить `df`, `backup status --verify`, health
  admin_bot и radio; затем зафиксировать before/after. Ожидаемое место после
  cleanup: примерно +~22–24 GiB свободно (зависит от выбранной/сжатой копии);
  фактический размер/время/сжатие на полной 12 GiB БД будут измерены тогда же.
- Глубокая полная `PRAGMA integrity_check` всех трёх prod-копий в read-only
  baseline не выполнялась (чтобы не создавать тяжёлую нагрузку на диск/радио);
  проверены header/magic/user_version/schema (read-only) — полная проверка
  будет при `backup adopt/verify` перед очисткой.
- Полный test suite не запускался; см. pre-existing unrelated failures выше.
- Живая production-проверка и независимый review — следующие шаги.

## Предлагаемый точный блок AGENTS.md (§8, не редактировался)

Цель: заменить два пункта §8 «Backup/deploy имеют действующий
retention/cleanup…» и «После деплоя проверить диск…» на блок ниже (остальные
пункты §8 сохранить). Тот же текст — в `proposed-agents-block.md`.

```markdown
- **Единый проверенный backup Adminbot SQLite (распоряжение 2026-12-15 §8).**
  На production VPS хранится не более **одной постоянной актуальной
  проверенной полной резервной копии** каждого необходимого набора данных
  Adminbot SQLite (`backups/local_database_current.db.zst` или `.db` +
  `backups/local_database_current.manifest.json`). Ежедневные, pre-deploy,
  pre-migration, rollback и memory-rebuild safety используют один общий
  снимок; независимые дублирующие пулы (`local_database_YYYYMMDD.db`,
  `pre_deploy_*`, `predeploy-*`, `pre_t*`, `pre_migration_*`,
  `memory_rebuild_*`) не создаются и удаляются после появления проверенного
  current snapshot. Рабочая БД и её WAL/SHM — не резервная копия;
  самостоятельные наборы (PostgreSQL, конфигурации, медиа и данные Vanilla
  Dream Radio) сохраняют собственную восстановимость и не затрагиваются.
  Новый снимок существует временно только на период безопасного
  создания/проверки; предыдущий удаляется лишь после проверки целостности
  нового и атомарной публикации manifest; при нехватке места/сбое операция
  откладывается, последняя проверенная копия сохраняется.
- **Классификация релиза и lifecycle.** Обычный code-only релиз без DDL и
  необратимых изменений данных с доказанной совместимостью старого кода со
  схемой не создаёт новую полную копию ради деплоя — переиспользует
  существующий проверенный снимок и штатный code-only rollback. DDL,
  необратимые операции и неподтверждённая/несовместимая совместимость
  требуют актуального проверенного снимка; pre-migration guard переиспользует
  свежий снимок, а не плодит копии. Использовать существующие
  `services/memory_backup.py`, `services/backup_storage.py` (граница для
  будущего secure remote store; сейчас локально standalone),
  `services/disk_retention.py`, `manage.py backup status|ensure|verify|restore|adopt`;
  подробности и точная процедура восстановления —
  `docs/runbook-disk-retention.md`. После деплоя выполнять
  `python manage.py disk audit` и `python manage.py disk cleanup --apply`
  (единый current snapshot; fail-closed; WAL/SHM рабочей БД не трогать;
  `pre_migration_*` не должен появляться в корне checkout).
```

## Merge notes

- Ветка публикуется только в `origin` как `ops/backup-single-copy-2026-12-15`
  (без merge/deploy); candidate base `a763df868eec9debe2c34aefe7c921d3be7d0616`.
- Конфликты с активными изменениями продуктового кода минимальны: затронуты
  только backup/retention/manage/docs/tests; `AGENTS.md` не изменён.
- После merge и деплоя DevOps выполняет переходный `backup adopt` и cleanup;
  до этого старые имена `pre_migration_*`/`pre_deploy_*` больше не создаются
  новым кодом (кроме fallback/legacy cleanup).
