# Runbook: единый бэкап БД и retention диска

Применяется @DevOps на production VPS `192.255.209.205` (`/var/www/admin_bot`).
Политика закрепляет распоряжение владельца 2026-12-15 §8; секретов в файле нет
(R17).

## 1. Политика хранения (2026-12-15 §8)

- **Не более одной постоянной актуальной проверенной полной копии** базы
  Adminbot SQLite на VPS. Канонический снимок —
  `backups/local_database_current.db.zst` (или `...current.db`, если сжатие
  недоступно/не дало выигрыша) вместе с
  `backups/local_database_current.manifest.json`.
- Ежедневный, pre-deploy, pre-migration, rollback и memory-rebuild safety
  используют **один общий снимок**. Отдельные пулы `local_database_YYYYMMDD.db`,
  `pre_deploy_*.db`, `predeploy-*.db`, `pre_t*.db`, `pre_migration_*.db`,
  `memory_rebuild_*.db` больше не создаются и удаляются после появления
  проверенного current snapshot.
- Рабочая БД `local_database.db` и её `-wal`/`-shm` — не резервная копия и
  никогда не удаляются retention/cleanup.
- `facts_*.txt` — одна пара к текущему снимку. `imported_history_*.jsonl` и
  любые архивы истории сообщений неприкосновенны (бессрочно). Прочие
  не-history JSONL — окно 180 дней. Логи journald — 7 дней
  (`MaxRetentionSec=7d`, `SystemMaxUse=500M`).
- Самостоятельные наборы данных — PostgreSQL dump, необходимые конфигурации,
  медиа/аудио/плейлисты и данные **Vanilla Dream Radio**, активные медиа
  поручений — не подпадают под SQLite full-copy паттерны и не удаляются
  политикой Adminbot. Не вмешиваться в работу радио и его данные.
- Новый снимок может существовать временным файлом **только** на период
  создания, проверки целостности и атомарной публикации. Предыдущая
  проверенная копия не удаляется до подтверждения новой; при сбое/нехватке
  места/нехватке прав остаётся последний проверенный снимок. Система не должна
  оставаться без рабочей резервной копии.

## 2. Формат, целостность и атомарность

`services/memory_backup.py` использует существующий единый lifecycle:

1. Копия снимается через **SQLite Online Backup API** отдельным read-only
   соединением с зафиксированным WAL-снимком (бот не блокируется). Fallback:
   `VACUUM INTO`, затем `sqlite3` CLI, если доступен.
2. Временный файл на том же диске проверяется: `PRAGMA integrity_check == ok`,
   `PRAGMA user_version`, размер и SHA-256.
3. При наличии `zstd` CLI и достаточного места выполняется потоковое сжатие
   (`zstd -3 --check -T1`) и проверочная распаковка с сверкой SHA-256. Если
   сжатый файл не меньше 95 % исходного или сжатие недоступно, честно
   сохраняется несжатый SQLite-файл (`.db`, `compression=none`).
4. Файл публикуется атомарным `os.replace`; рядом пишется pending-manifest,
   который атомарно становится `local_database_current.manifest.json`.
   Прерванный процесс восстанавливается при следующем запуске: проверяется
   соответствие pending-manifest опубликованному файлу, временные файлы
   подчищаются, старая проверенная копия остаётся валидной.
5. Проверка свободного места до начала: минимум `1.25 × (DB+WAL)` для
   несжатого снимка; для попытки сжатия требуется `2.10 ×`. Если места хватает
   только на несжатый вариант — используется он; если меньше минимума —
   операция откладывается/отклоняется с сохранением предыдущей копии.
6. Manifest хранит формат/сжатие, размеры, SHA-256 (сжатого и содержимого),
   `user_version`, `integrity_check`, источник, назначения (`purposes`) и
   отметки переиспользования.

Восстановление/проверка всегда доступны штатной воспроизводимой командой
(раздел 5): `manage.py backup verify` и `manage.py backup restore`.

### Переиспользование снимка

Свежий проверенный снимок переиспользуется по умолчанию в течение 3600 с
(переопределяется `ADMINBOT_BACKUP_REUSE_SECONDS`) и при совпадении
`user_version`. Поэтому daily job, pre-deploy и pre-migration guard не создают
повторные почти идентичные 11-гигабайтные копии. Назначения фиксируются в
`purposes` manifest.

## 3. Классификация релиза: когда нужен новый снимок

| Ситуация | Новый полный снимок ради релиза? | Действие |
|---|---|---|
| Только код/документация/UI/конфиг без изменения схемы и данных; **доказана** совместимость старого кода с актуальной схемой | **Нет** | `backup ensure --purpose deploy --release-class code-only --old-code-schema-compatible yes`: переиспользует существующий проверенный снимок; штатный code-only rollback |
| Есть DDL/миграция схемы | Да, актуальный проверенный снимок | `backup ensure --purpose deploy --release-class ddl` (или `--has-ddl`); pre-migration guard переиспользует свежий снимок |
| Необратимое изменение данных | Да, актуальный проверенный снимок | `--irreversible-data-change` / `--release-class irreversible`; без возможности восстановления операцию не запускать |
| Совместимость старого кода не доказана (`unknown`) или несовместим | Да; нельзя считать отсутствие нового DDL гарантией безопасного отката | классифицируется `unproven`/`incompatible`, создаётся проверенный снимок |

Обычный code-only релиз не создаёт новую 11-гигабайтную копию только ради
деплоя. Если подходящего проверенного снимка нет, команда `backup ensure`
завершается ошибкой (fail-closed), а не создаёт скрытый новый полный backup;
сначала нужно восстановить штатный daily snapshot/adopt.

## 4. Команды

```bash
cd /var/www/admin_bot && source venv/bin/activate

# READ-ONLY состояние: manifest, проверяемость, legacy-копии, свободное место
python manage.py backup status
python manage.py backup status --verify

# Создать/переиспользовать единый current snapshot
python manage.py backup ensure --purpose daily
python manage.py backup ensure --purpose deploy --release-class code-only \
    --old-code-schema-compatible yes
python manage.py backup ensure --purpose deploy --release-class ddl
python manage.py backup ensure --purpose deploy --release-class ddl --json

# Проверка целостности (sha256, распаковка, PRAGMA integrity_check)
python manage.py backup verify
python manage.py backup verify --checksum-only

# Однократный переход со старых копий: принять существующую проверенную
# legacy-копию как current snapshot БЕЗ создания новой копии
python manage.py backup adopt --expected-user-version <N>
python manage.py backup verify

# Retention/аудит диска (dry-run по умолчанию; удаление только с --apply)
python manage.py disk audit
python manage.py disk cleanup
python manage.py disk cleanup --apply
```

`disk cleanup --apply` fail-closed: без валидного свежего снимка (не входящего
в удаляемый набор) очистка не удаляет ничего. Manifest-referenced current
snapshot защищён; остальные legacy-полные копии удаляются, их точные `-wal`/
`-shm`-компаньоны снимаются только вместе с собственной копией. Рабочая БД,
история, PostgreSQL, конфиги, медиа и данные радио не матчатся паттернами и
не трогаются.

## 5. Точная процедура восстановления

Восстановление в живую БД выполняется **только при остановленном** `admin_bot`
(остановить, не перезапускать до завершения restore). Команда `backup restore`
проверяет SHA-256, декомпрессию и `PRAGMA integrity_check` во временном файле;
только после успешной проверки атомарно заменяет цель и (при `--force`) убирает
устаревшие `target-wal`/`target-shm`/`target-journal`.

```bash
cd /var/www/admin_bot && source venv/bin/activate

# 1. Остановить бота (и убедиться, что процесс остановлен)
systemctl stop admin_bot
systemctl is-active admin_bot || true

# 2. Проверить текущий снимок и его метаданные
python manage.py backup status --verify
python manage.py backup verify

# 3. Восстановить в рабочую БД (атомарно, после проверки целостности)
python manage.py backup restore \
    --target /var/www/admin_bot/local_database.db --force

# 4. Запустить бота и проверить здоровье/версию
systemctl start admin_bot
systemctl status admin_bot --no-pager
curl -fsS http://127.0.0.1:8000/healthz
journalctl -u admin_bot -n 50 --no-pager
```

Сам current snapshot при restore не удаляется и остаётся единственной
постоянной резервной копией. Если нужен только предпросмотр/проверка, укажите
новый путь `--target` без `--force`. Для PostgreSQL и конфигураций
используются их собственные механизмы восстановления; радио не затрагивается.

## 6. Деплой, миграции и откат

### Обычный code-only релиз

1. `python manage.py backup status --verify` — убедиться, что проверенный
   current snapshot есть.
2. `python manage.py backup ensure --purpose deploy --release-class code-only --old-code-schema-compatible yes`
   — не создаёт новую полную копию, переиспользует проверенный снимок (stale/
   отсутствующий снимок → fail-closed).
3. `git pull --ff-only`, `python tools/release_manifest.py`,
   `systemctl restart admin_bot`, проверка health/версии.
4. `python manage.py disk audit && python manage.py disk cleanup --apply`
   (идемпотентно; при отсутствии лишних копий `deleted=0`).

### Релиз с DDL/миграцией или необратимой операцией

1. `python manage.py backup ensure --purpose deploy --release-class ddl`
   (или `--irreversible-data-change`) — создаёт/переиспользует свежий
   проверенный снимок атомарно, сохраняя предыдущий до проверки нового.
2. Стартовый migration guard (`services/database.py` → `migration_backup`)
   переиспользует этот свежий снимок; при его отсутствии/нехватке места
   миграция не применяется (fail-closed).
3. После деплоя — health/версия и `disk cleanup --apply`.

### Откат

- **Только код** (совместимость схемы доказана): `git revert`/возврат на
  проверенный SHA + `systemctl restart admin_bot`; существующий проверенный
  snapshot остаётся единственной копией, новый полный backup не нужен.
- **После применённой миграции/изменения данных**: остановить `admin_bot`,
  восстановить current snapshot по разделу 5, проверить health. Перед
  необратимой операцией без проверенного снимка операцию не выполнять.
- Vanilla Dream Radio и его данные не затрагиваются ни деплоем, ни cleanup,
  ни restore Adminbot.

## 7. Будущее внешнее хранилище

Граница хранения вынесена в `services/backup_storage.py` (`BackupStorage`,
`LocalFilesystemBackupStorage`). Сейчас поддерживается только локальный
каталог и он полностью самостоятелен; удалённый VPS/платное хранилище не
арендуются и не требуются. Будущий защищённый remote-store реализует тот же
интерфейс (`temp_path`/`publish_file`/`promote`/`open_binary`/`copy_to_local`
и т.д.) без переписывания жизненного цикла, проверки целостности, retention
или restore-политики.

## 8. Логи journald — 7 дней (применяет @DevOps)

Файл `/etc/systemd/journald.conf.d/retention.conf`:

```ini
[Journal]
MaxRetentionSec=7d
SystemMaxUse=500M
```

Применение:

```bash
sudo mkdir -p /etc/systemd/journald.conf.d
sudo tee /etc/systemd/journald.conf.d/retention.conf >/dev/null <<'EOF'
[Journal]
MaxRetentionSec=7d
SystemMaxUse=500M
EOF
sudo systemctl restart systemd-journald
journalctl --disk-usage
```

## 9. Хвосты и ограничения

- `/root/deploy-*`, `/root/vmq*`, `/tmp/predeploy-*`, `/tmp/pre_deploy_*`,
  `/tmp/pre_t*`, тяжёлые candidate/test-копии — не хранить на production;
  запускать тяжёлые прогоны вне сервера и убирать временные файлы после
  переноса/завершения.
- Исторические материалы (`docs/deploy-disk-retention-t4506.md`,
  `plans/archive/...`, старые evidence) описывают прежние пулы keep=2 и
  являются историей; действующая политика — этот runbook.
- `tools/disk_retention.py` — HISTORICAL old-host whitelist script (T-4506),
  текущий каталог `backups/` и single-copy lifecycle им не управляются;
  default DB-anchor rule приведён к одному новейшему (без current-month пула),
  denylist сохранён как дополнительная защита; лишние legacy-копии DevOps
  проверяет явно через `manage.py backup`/`disk`.
- Kill-switch retention: `DISK_RETENTION_ENABLED=false` (runtime) /
  `ADMINBOT_DISK_RETENTION_ENABLED=0` (server-side `tools/disk_retention.py`).
  Отключение не удаляет данные и не ослабляет fail-closed verify.
