# Proposed exact AGENTS.md block (not edited in Builder stage)

Target: `AGENTS.md`, section `## 8. Workspace, данные и дисковая гигиена`,
replace the two bullets beginning «Backup/deploy имеют действующий
retention/cleanup…» and «После деплоя проверить диск…» with the block below
(keep the remaining §8 bullets unchanged).

<!-- BEGIN AGENTS.md PROPOSED BLOCK -->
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
<!-- END AGENTS.md PROPOSED BLOCK -->
