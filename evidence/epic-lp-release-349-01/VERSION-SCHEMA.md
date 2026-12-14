# Version, schema, migration and rollback — 2.58.349

## Version contract (2.58.348 → 2.58.349)

Обновлены только authoritative/own sources:

- `config/settings.py`: `APP_VERSION = "2.58.349"` (+ краткая release-заметка).
- `plans/docs/param-registry-round1025.meta.md`: `APP_VERSION: 2.58.349`.
- `README.md`: текущая версия `2.58.349` (15.12.2026).
- `CHANGELOG.md`: запись 2.58.349 сверху.

`tests/version_contract.py::assert_version_contract()` → OK. Литералов
текущей версии в тестах/tools не требуется: `tests/test_q07_field_stats.py`
содержит исторический `config_version "2.58.340"` (не пин runtime-версии),
`test_round1025_f8_registry` сверяет `APP_VERSION in meta` (прошёл).
Старые node-тесты с захардкоженным `2.58.255` не затрагивались этой задачей
и падают одинаково на base; полный version/registry прогон и base-сравнение —
в `TESTS.md`/`logs/`.

## Schema / migration

- Новых DDL нет: `services/database.py` и `services/shop_store.py` не
  менялись относительно `1fa059a40`.
- Global migration head остаётся **64** (`directive_event_content_v64`,
  additive column из 2.58.348); shop schema revision остаётся **55**.
- Деплой 2.58.349 на БД 2.58.348 не запускает новых миграций и не требует
  down-migration. Данные/активные обязательства сохраняются.

## Retention fix deployment effect (approved `40553fdcc`)

- `services/memory_backup.migration_backup` для live-БД (`settings.DB_PATH`)
  теперь пишет `pre_migration_*.db` в канонический `backups/`
  (`resolve_backup_dir`), а для изолированной/тестовой или явно заданной
  `backup_dir` сохраняет прежний контракт.
- `pre_migration_*.db` включён в `DEPLOY_BACKUP_PATTERNS` и делит общий
  rollback-пул `deploy_backup` **keep=2** с `pre_deploy_*`/`predeploy-*`/
  `pre_t*`; после создания копии сразу вызывается
  `prune_deploy_backups(keep=2)`, WAL/SHM-спутники удаляются вместе с копией.
- Поэтому после первого деплоя 2.58.349 `manage.py disk audit/cleanup` будет
  классифицировать существующие `pre_migration_*` как `deploy_backup` и
  держать только 2 новейшие rollback-копии суммарно. Это меняет lifecycle
  будущих DDL-релизов, а не схему текущего.

## Rollback plan

Target: **2.58.348** `1fa059a40d4d141e78821edc6cba1ba034c58bac`
(tree `d2c0688fcff0e81d217373e378ddde69105a63bb`).

1. Остановить/квисцировать всех писателей (CLEAN STOP), сохранить текущую
   БД и активные обязательства.
2. Штатным release workflow выкатить проверенный `1fa059a40` (2.58.348),
   перезапустить сервис, проверить health/версию/схему 64 и shop 55.
3. Down-migration не нужна: новых DDL в 2.58.349 нет; 2.58.348 уже
   поддерживает schema 64/55; данные, созданные после деплоя 2.58.349, при
   code-only откате сохраняются.
4. Учесть: после отката на 2.58.348 fix retention перестаёт действовать —
   старый код снова пишет будущие `pre_migration_*.db` в корень checkout и
   не держит их в общем keep=2 пуле. При откате проверить корень checkout и
   `backups/` вручную; после повторного подъёма 2.58.349 fix возвращается.

## Post-deploy required checks (2.58.349; не выполнялись в этой задаче)

- Deployed identity: exact ref/HEAD = `a25d9d65b`/release candidate, branch
  `release/2.58.349-lp-fixes`, tracked tree чистый, `APP_VERSION 2.58.349`.
- `systemctl is-active admin_bot` = active; проверить MainPID/NRestarts/start
  time и journal на ошибки запуска.
- `/healthz` → HTTP 200, `version == "2.58.349"`; `/api/health` → 200 `ok`;
  веб-панель/Mini App health доступны.
- SQLite: `PRAGMA user_version` = 64, `PRAGMA quick_check(1)` = ok;
  `SHOP_SCHEMA_VERSION`/shop schema = 55; PostgreSQL доступен/целостен
  (штатная проверка сервиса).
- `python manage.py disk audit` и `python manage.py disk cleanup --apply`:
  без fail-closed abort, `pre_migration_*` классифицируется как
  `deploy_backup`, сохраняются свежий daily и 2 новейшие rollback-копии.
- Активные обязательства/возвраты/заказы/голосования/moderation effects и
  очереди не повреждены (read-only сверка до/после), БД/WAL/SHM и backup-set
  сохранены.
- Деплой, рестарт и push в master в рамках этой задачи не выполнялись.
