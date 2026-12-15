# Deployment: сервер-sайд retention/cleanup диска (T-4506 → T-4507)

> **Исторический документ (2026-11).** Действующая политика резервного
> копирования и retention — в
> [`runbook-disk-retention.md`](runbook-disk-retention.md) (2026-12-15 §8:
> один проверенный current snapshot Adminbot SQLite; legacy-пулы keep=2 и
> отдельные pre-deploy/pre-migration копии больше не действуют). Описанные
> ниже правила T-4506 относятся к отдельному серверному скрипту
> `tools/disk_retention.py` и не заменяют runtime lifecycle.

Feature: `post-asap4-corrective-pass` · Задача: **T-4506 [@Builder]** (реализация + тесты) →
**T-4507 [@DevOps]** (установка на прод + первая чистка по disk-audit §9).
Скрипт: `tools/disk_retention.py` (только stdlib, без импорта приложения).
Тесты: `tests/test_disk_retention_server_t4506.py` (45+1).
Секретов в файле нет (R17). Хост: `racknerd-f4e3456` (198.46.175.136), Ubuntu.

## 1. Что это и что НЕ трогает

Скрипт чистит ТОЛЬКО whitelist-классы из disk-audit §9
(`plans/features/post-asap4-corrective-pass/disk-audit.md`), файл-за-файлом.
Внутри скрипта HARDCODE denylist — сильнее whitelist, никогда не трогается
(даже если файл лежит в whitelist-каталоге):

| Защищено всегда | Как |
|---|---|
| Рабочая БД + WAL/shm (`local_database.db*`) | точные имена |
| Суточный авто-бэкап и любые именованные копии (`local_database_2*.db`) | glob |
| `pre_migration_20261002_101544.db` и любые `pre_migration_*.db` | glob |
| Версионные якоря (`*pre_v*` — pre_v21 и будущие pre_vNN) | маркер |
| `.env*` (секреты), `*cookie*` | glob/маркер |
| История сообщений (`*history*` — бессрочно, UPD3 №5) | маркер |
| `media/`, `uploads/`, память/GraphRAG (`graphrag|chroma|lancedb|embeddings|memory`) | сегменты пути |
| `venv/`, `.git/`, браузерный профиль (`chrome-profile*`) | сегменты пути |

`migrate_history/` — **conditional**: по умолчанию исключён; только с явным
`--with-owner-confirm` (после off-site архива; и всё равно только файлы старше
7 дней). Никаких `rm -rf` по широким путям: только `unlink` отдельных файлов
из вычисленного плана, с повторной проверкой каждого пути перед удалением и
логом построчно. Каталоги не удаляются.

Kill-switch: `ADMINBOT_DISK_RETENTION_ENABLED=0` → полный no-op (default ON).
Dry-run — режим по умолчанию; реальное удаление — только `--apply`.

## 2. Классы очистки (правила из аудита)

| Класс | Корни | Правило | Аудит-диспозиция |
|---|---|---|---|
| `db_anchor_backups` | `/home/nik/backups`, `/home/nik/backups_adminbot` (+ `/var/www/admin_bot` read-only для ранжирования) | keep 2 новейших по всем местам якорей + текущий месяц | `pre_mca_v19` (0.79G) удаляется; `pre_v21`, `pre_migration`, daily — защищены всегда |
| `app_adhoc_db_baks` | `/var/www/admin_bot` (корень) | `local_database.db.bak.*` старше 14 дней | `local_database.db.bak.2026-09-15-0744` (0.71G) |
| `playwright_artifacts` | `/var/www/admin_bot/.playwright-mcp` | всё старше 7 дней | screenshot/traces/videos |
| `pytest_tmp` | `/tmp/pytest-of-nik` | всё старше 3 дней | 88M |
| `pytest_tmp_files` | `/tmp` (не рекурсивно) | `adminbot_test_*` старше 3 дней | темп-файлы тестов |
| `rotated_logs` | `/opt/headroom/home/.headroom/logs` | `proxy.log.N[.gz]` старше 14 дней | 50M; активный `proxy.log` не совпадает с паттерном |
| `migrate_history` | `/var/www/admin_bot/migrate_history` | старше 7 дней, только `--with-owner-confirm` | 1.01G (после off-site архива) |

## 3. Установка на прод (@DevOps, T-4507)

Код доставляется git-ом (`tools/disk_retention.py` уже в репо после мерджа).
Юниты systemd создаются на месте (в репо не хранятся — host-specific):

```bash
# 3.1 Юнит-сервис (dry-run по умолчанию внутри скрипта; таймер гоняет dry-run,
#     реальная чистка — ручной --apply по процедуре §4)
sudo tee /etc/systemd/system/adminbot-disk-retention.service >/dev/null <<'EOF'
[Unit]
Description=adminbot disk retention (T-4506, whitelist-only, dry-run)
After=network.target

[Service]
Type=oneshot
User=nik
WorkingDirectory=/var/www/admin_bot
ExecStart=/var/www/admin_bot/venv/bin/python tools/disk_retention.py
# Kill-switch (раскомментировать для полного no-op):
# Environment=ADMINBOT_DISK_RETENTION_ENABLED=0
EOF

# 3.2 Еженедельный таймер (понедельник 06:30, догоняет пропущенный запуск)
sudo tee /etc/systemd/system/adminbot-disk-retention.timer >/dev/null <<'EOF'
[Unit]
Description=weekly adminbot disk retention dry-run

[Timer]
OnCalendar=Mon *-*-* 06:30:00
Persistent=true
RandomizedDelaySec=300

[Install]
WantedBy=timers.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now adminbot-disk-retention.timer
systemctl list-timers adminbot-disk-retention.timer
```

Альтернатива без systemd (cron, от nik): `crontab -e` →
`30 6 * * 1 cd /var/www/admin_bot && venv/bin/python tools/disk_retention.py >> /var/log/adminbot-disk-retention.log 2>&1`

### logrotate (ротированные логи headroom)

Ротация уже есть (proxy.log.1–5); дать logrotate сжимать и ограничить число
копий (старше 14 дней досчищает сам `tools/disk_retention.py`):

```bash
sudo tee /etc/logrotate.d/headroom >/dev/null <<'EOF'
/opt/headroom/home/.headroom/logs/proxy.log {
    weekly
    rotate 5
    compress
    delaycompress
    missingok
    notifempty
    copytruncate
}
EOF
```

journald уже ограничен (SystemMaxUse=200M, audit §8) — менять не нужно;
опционально разово: `sudo journalctl --vacuum-size=100M` (+~0.09G).

## 4. Первая чистка (T-4507) — процедура

```bash
cd /var/www/admin_bot && git pull --ff-only   # после мерджа pass'а
source venv/bin/activate

# 4.1 Dry-run: план с размерами, НИЧЕГО не удаляется
python tools/disk_retention.py                 # текстовый отчёт
python tools/disk_retention.py --json > /tmp/disk-retention-plan.json

# 4.2 Сверить план с disk-audit §9 (каждый путь ∈ whitelist-классам)
df -h | grep -E 'Filesystem|/dev/vda2'         # df ДО

# 4.3 Применить (по-файлу, с построчным логом)
python tools/disk_retention.py --apply 2>&1 | tee /tmp/disk-retention-apply.log

# 4.4 df ПОСЛЕ + зафиксировать «освобождено X GB» в evidence
df -h | grep -E 'Filesystem|/dev/vda2'

# 4.5 Checklist защиты (R5-B-003): рабочая БД/WAL, pre_migration_20261002_101544.db,
#     pre_v21, суточный backups/local_database_20261002.db, media/, .env — целы
ls -lh local_database.db* pre_migration_20261002_101544.db backups/ | head
```

Одноразовые позиции аудита вне правил автоматики (по явным путям §9, guarded-команды
DevOps; скрипт их не покрывает сознательно):

- `apt-get clean` (безопасно; либо `python tools/disk_retention.py --apply --with-apt` —
  выполняет ТОЛЬКО `apt-get clean` без shell);
- `rm -rf /var/lib/apt/lists/*` — ТОЛЬКО вручную (широкая маска; списки
  регенерируются при первом `apt update`), ~0.30G;
- часть `proxy.log.[1-5]` моложе 14 дней на момент чистки — по явным путям
  аудита либо дождаться автоматики (~неделя);
- `migrate_history/` (1.01G): сначала off-site архив → затем
  `python tools/disk_retention.py --apply --with-owner-confirm`
  (удалит файлы старше 7 дней).

Ожидание (audit §9): занято 18G → ~16.1G (−1.9G); с migrate_history — до ~15.1G.

## 5. Откат / отключение

- Полный no-op: `sudo systemctl edit adminbot-disk-retention.service` →
  `Environment=ADMINBOT_DISK_RETENTION_ENABLED=0` (или закомментировать строку
  в юните) → `sudo systemctl restart adminbot-disk-retention.service`;
- Снять с автозапуска: `sudo systemctl disable --now adminbot-disk-retention.timer`;
- Скрипт без `--apply` ничего не удаляет — dry-run безопасен всегда.

## 6. Деплой-копии: keep=2, sidecar и cleanup после деплоя (P0-PROD-DISK-01)

Раздел дополняет §1–§5 и не меняет поведение `tools/disk_retention.py`:
каталог `backups/` приложения этот скрипт по-прежнему НЕ трогает.
Деплой-копии (`pre_deploy_<ver>_<ts>.db`, `predeploy-<ver>*.db`,
`pre_t<ticket>_*.db`, runtime `pre_migration_*.db`) ротирует само приложение:

- `services/disk_retention.py` — общий rollback-пул `deploy_backup`, **keep=2**
  (две новейшие копии среди deploy и pre-migration); `DEPLOY_BACKUP_PATTERNS`
  покрывает все семейства фактических имён, `prune_deploy_backups(keep=2)`;
- пул включён в `manage.py disk cleanup` (`plan_cleanup`/`apply_cleanup`,
  `reason=deploy_keep_newest_2`), поэтому dry-run показывает кандидатов, а
  `--apply` реально удаляет старые копии. `apply_cleanup` дополнительно
  исполняет `prune_deploy_backups(keep=2)` сам — частично поданный план не
  отменяет политику, а fail-closed отказ (нет свежего daily/safety-бэкапа)
  приоритетнее и не удаляет ничего;
- ежедневный джоб `memory_backup._rotate` исполняет ту же политику
  автоматически — отдельный таймер для деплой-копий не нужен;
- WAL/SHM-компаньоны (`<copy>.db-wal`, `<copy>.db-shm`) удаляются строго
  вместе со своей копией (точные имена, без масок): иначе они остаются
  сиротами навсегда, потому что ни один паттерн пула их не матчит.

Первопричина инцидента 16.11.2026: в паттерне был только `pre_t*.db`,
поэтому фактические имена деплой-копий не ротировались — 17 копий (44G)
накопились за 4 дня, диск дошёл до 94%.

После успешного деплоя на `192.255.209.205` (реальный production-маршрут —
ручной SSH `root@192.255.209.205`, каталог `/var/www/admin_bot`:
`git pull --ff-only` → `systemctl restart admin_bot` → healthz/version)
обязателен retention-шаг:

1. `python manage.py disk audit` — read-only снимок (категория
   `deploy_backup`, размеры, свободное место);
2. `python manage.py disk cleanup --apply` — исполняет план и deploy-пул
   keep=2. `plans/archive/legacy-root-scripts/deploy_v2.9.2.py` — **исторический** деплой-харнесс (старый хост
   `198.46.175.136`/`nik`), это НЕ production-маршрут 2.58.205; полагаться на
   его автоочистку нельзя, шаг выполняется вручную;
3. временные staging-копии `/tmp/predeploy-*.db`, `/tmp/pre_deploy_*.db`,
   `/tmp/pre_t*.db` удаляются сразу после переноса в `backups/` — они не
   должны переживать прогон;
4. `/root/deploy-*`, `/root/vmq*`, исследовательские корпуса на проде не
   оставляются (вне прода либо удалить сразу);
5. journald: `MaxRetentionSec=7d`, `SystemMaxUse=500M` (см.
   `docs/runbook-disk-retention.md`).

Если шаг 2 пропущен — ежедневный `memory_backup._rotate` всё равно подрежет
деплой-пул до 2 новейших автоматически (страховка, а не замена шага).

Проверка после выката:

```bash
cd /var/www/admin_bot && source venv/bin/activate
python manage.py disk audit            # категория deploy_backup видна
python manage.py disk cleanup --apply  # сохраняет 2 новейших deploy-копии
ls -1t backups/pre_deploy_*.db backups/predeploy-*.db 2>/dev/null | head -3
```

Сохраняются: 2 новейших rollback-бэкапа (deploy/pre-migration вместе),
daily `local_database_*` (ровно 1), `facts_*.txt` (1) и вся история сообщений
(immutable). `pre_migration_*` создаётся backup-guard'ом в `backups/`.
Живая БД
`local_database.db` + её `-wal`/`-shm` не совпадают с паттернами и не
удаляются. Полный runbook — `docs/runbook-disk-retention.md`.
