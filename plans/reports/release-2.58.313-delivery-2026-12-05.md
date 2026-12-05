# Release 2.58.313 — delivery

**Дата:** 2026-12-05
**Версия:** 2.58.313
**Развёрнутый ref:** `fb901819e31e309dbcc91f9f11c9af5a5b330a63`
**Предыдущий развёрнутый ref:** `ed9075a839cae681360115fd90f3c806968c98cf` (2.58.312; rollback target)
**Ревью:** `940d80be` — `plans/reports/review-release-2.58.313-2026-12-05.md` (APPROVED_FOR_DEPLOY)
**Сборка:** `fb901819e` — `plans/reports/release-2.58.313-assembly-2026-12-05.md`
**Target:** VPS `192.255.209.205`, `/var/www/admin_bot`, systemd unit `admin_bot`

## 1. Идентичность кандидата

- Локальный worktree переключён на `release-2-58-313`; `git rev-parse HEAD` = `fb901819e31e309dbcc91f9f11c9af5a5b330a63`, tracked-дерево чистое.
- Review-коммит `940d80be` — прямой потомок `fb901819e` и добавляет **только** `plans/reports/review-release-2.58.313-2026-12-05.md` (`git diff --name-status fb901819e 940d80be` → `A` одного файла). Код кандидата не подменялся после ревью.
- `release-2-58-313` запушена в origin до деплоя; `git ls-remote origin refs/heads/release-2-58-313` = `fb901819e:`.

## 2. Состояние до деплоя

- Production HEAD: `ed9075a83:`, branch `release-2-58-312`, tracked tree clean.
- `systemctl`: `active`, `NRestarts=0`, MainPID `4071016`, старт 2026-12-05 02:35:33 UTC.
- `/healthz` (`127.0.0.1:8000`): HTTP 200 `{"status":"ok","version":"2.58.312"}`.
- `/` свободно 31G (68%). `local_database.db` 9,109,520,384 B (WAL).
- `.deploy/release.json` до деплоя: `deployed_sha=ed9075a83:`, `version=2.58.312`, `previous_sha=6c2eb3d06:` / `2.58.311`.

## 3. Read-only проверки БД перед рестартом

- `PRAGMA user_version` = **61**; `journal_mode=wal`.
- Guard R-313 (`d.session_message_id = w.message_id`, `w.kind='main'`): **0 строк**.
- `shop_panel_windows`: **0 строк**.
- `shop_panel_drafts`: **58 строк** — `done` 30, `cancelled`/superseded 25, `awaiting_description` 1, `intake_error` 1, `intake_preview` 1. Все `session_message_id = NULL`.
- Строка/токен `449`: **отсутствует**.
- Free-task директивы (`action_directives.source_kind='free'`): 6, все `state='completed'`.

## 4. Backup

- `backups/pre_deploy_258313_20261205T042212Z.db`
- Размер **9,109,520,384 B** (8.5 GiB); SQLite online backup API при работающем старом процессе; 59.2 s.
- Проверки копии: `PRAGMA user_version=61`, `PRAGMA quick_check=ok`, 58 draft-строк, 0 windows.
- Свободно после копии: 23,786,377,216 B (22.1 GiB) — достаточно для 9.1 GB БД и возможного restore.

## 5. Деплой

- `git fetch origin --prune` как `adminbot` (ownership в порядке); появился `origin/release-2-58-313=fb901819e`.
- `git checkout -B release-2-58-313 fb901819e` → HEAD `fb901819e`, branch `release-2-58-313`, tracked DIRTY=0.
- Манифест записан до рестарта:
  `deployed_sha=fb901819e:`, `version=2.58.313`, `previous_sha=ed9075a83:`, `previous_version=2.58.312`, `dirty_tracked=false`, `release_branch=release-2-58-313`, `effect=deploy`, `deployed_at=2026-12-05T04:27:00.455008Z`.
  `previous_sha` = фактически развёрнутый `ed9075a83`, не docs-only `8f90f4eea`.
- Один `systemctl restart admin_bot`, rc=0. Service `active`, `NRestarts=0`, MainPID `4104768`, старт 2026-12-05 04:27:02 UTC.

## 6. Deployed identity / health / schema / seal

- Deployed HEAD: **`fb901819e31e309dbcc91f9f11c9af5a5b330a63`**; branch `release-2-58-313`; tracked tree clean.
- `APP_VERSION` = **2.58.313**.
- `PRAGMA user_version` = **61**; `schema_migrations` последний шаг `(61, 'shop_panel_windows_v61', ...)`.
- Seal tuple `(pin, computed, seal_integrity)` = **(`bd9e3f3cd932`, `bd9e3f3cd932`, `{}`)**.
- Prompt counts: blocks **122**, `FACTORY_REVISION_SEALS` **121**, `FACTORY_REVISION_LABELS` **109**; runtime `_FACTORY_TEXTS` = 122 (PG-overlay при живом реестре; pin=computed и `seal_integrity()={}` — дрейфа печати нет).
- `/healthz` local `http://127.0.0.1:8000/healthz` и public `https://admin-bot.duckdns.org/healthz`: HTTP 200, `{"status":"ok","version":"2.58.313"}`.
- С момента рестарта: **0 CRITICAL**, **2 ERROR** — обе `services.anticliche_worker` (`sources_unavailable`, `fetch_error`, 04:32:06), внешний источник, не shop-путь; ERROR-шторма нет.

## 7. Post-deploy sweep (без отправки сообщений и без ручного cleanup)

- Рестарт 04:27:02 UTC; startup-цикл и плановый 300-секундный цикл (~04:32:02) отработали.
- `[shop] window cleanup` в логах: **0 строк**; `window cleanup failed`: **0 строк**. Это ожидаемо: `bot.py` логирует строку только при `retired/deferred/retried/done > 0`, а кандидатов не было — все `session_message_id` уже `NULL`, `shop_panel_windows` пуст.
- Фактическое состояние после sweep (сверка live DB с pre-deploy backup по rowid):
  - 58 строк до и после; **0 добавленных, 0 удалённых, 0 изменённых** (`changed_rows=[]`; stage/superseded/panel_message_id/session_message_id/revision/updated_at/description/order_id/expires_at совпадают).
  - `shop_panel_windows` = 0; guard = 0; `449` отсутствует.
  - Legacy 28 не воссозданы: нет новых draft/window-строк, нет новых delete/deactivate операций.
  - Free-task директивы: 6 `completed` до и после — не затронуты.
- Новое правило владельца соблюдено: естественные тестовые сообщения/ответы в «Тестовой» не удалялись; cleanup тестовых сообщений не запускался. Автоматическую очистку окон магазина вручную не трогали.

## 8. Disk audit / cleanup

`python manage.py disk audit` до cleanup:

- `db_backup`: 1 / 8,540,123,136 B (8.0 GiB)
- `deploy_backup`: 3 / 27,286,368,256 B (25.4 GiB)
- `facts_export` 10.0 MiB; `jsonl_retention` 31.8 KiB; `other` 265.1 KiB
- total 35,837,300,408 B (33.4 GiB); `/` 31G free (68%)

`python manage.py disk cleanup --apply`:

- deleted=**1**, bytes_freed=**9,080,844,288** (8.5 GiB), skipped=0, errors=0; удалён устаревший `pre_deploy_258311_20261205T003359Z.db`.
- Повторный `--apply`: deleted=0, errors=0.
- Остались 2 свежие deploy-копии: `pre_deploy_258313_20261205T042212Z.db` и `pre_deploy_258312_20261205T023008Z.db`; daily `local_database_20261205.db` сохранён.
- После: `/` **31G free (68%)**; service `active`, `NRestarts=0`.

## 9. Rollback readiness (не использован)

Code-only rollback на `ed9075a83` (2.58.312), схема совместима (v61, DDL не менялся):

```bash
cd /var/www/admin_bot
sudo -u adminbot -H git checkout -B release-2-58-312 ed9075a839cae681360115fd90f3c806968c98cf
sudo -u adminbot -H venv/bin/python tools/release_manifest.py --effect rollback
systemctl restart admin_bot
```

Полный data-level restore доступен из `backups/pre_deploy_258313_20261205T042212Z.db` (v61). Откат кода не восстанавливает уже удалённые Telegram-сообщения.

## 10. Отклонения и остаточные риски

- **Нет строки `[shop] window cleanup`:** sweep отработал без кандидатов; метрики выведены как нулевые из пустого реестра окон и неизменной БД, а не из лог-строки. Ошибок sweep нет.
- Runtime `_FACTORY_TEXTS`=122 против 121 в assembly — эффект живого PG-overlay реестра; pin/computed/`seal_integrity()` совпадают, канонические тексты не менялись.
- 2 ERROR от `anticliche_worker` (внешний источник недоступен) — не связаны с релизом, shop-путь чист.
- 28 legacy-карточек и 449: DB-строки не создавались; визуальное отсутствие сообщений в Telegram в этом прогоне не проверялось (по правилу владельца тестовая переписка не очищается и не пересматривается).
- Deployed SHA остаётся `fb901819e`; последующий docs-коммит отчёта не меняет развёрнутый checkout.
