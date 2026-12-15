# Consistent SQLite backup — P0A-VOTE-PREFLIGHT-BACKUP-01

- **Время backup:** snapshot создан `2026-12-15T21:08:42Z` (mtime файла; создание 82.8 с, завершено 21:08:42Z).
- **Метод:** SQLite Online Backup API (`sqlite3.Connection.backup`) из отдельного read-only соединения к live DB (`file:/var/www/admin_bot/local_database.db?mode=ro`, `PRAGMA query_only=ON`), включая закоммиченные данные WAL. Открытая БД не копировалась файловым `cp` без учёта WAL. Продуктовая БД не изменялась (кроме обычных записей самого бота).
- **Файл:** `/var/www/admin_bot/backups/p0a-vote-preflight_2.58.350_20261215T210800Z.db`
- **Размер:** `12,863,688,704` байт
- **SHA-256:** `e810230f76e7ecb502cee163fcc5b44a084aa9df2330cf3f24f023ee4a31a980`
- **Права/владелец:** `640`, `adminbot:adminbot`
- **Retention:** имя `p0a-vote-preflight_*` не совпадает с шаблонами автоматической ротации (`local_database_*.db`, `memory_rebuild_*.db`, `pre_migration_*.db`, `pre_deploy_*.db`, `predeploy-*.db`, `pre_t*.db`), поэтому автоматически не удаляется. Файл намеренно сохранён как страховка P0-гейта активного голосования; удаление/перемещение — только позднее согласованное решение после приёмки. Старые backup/данные не удалялись.

## Свободное место до/во время/после

| Точка | Свободно байт | Использование |
|---|---:|---:|
| До backup (21:07Z, проверка скрипта) | 34,172,878,848 | 66% |
| Оценка необходимого (DB+WAL × 2) | 25,771,955,872 | `FITS=True` |
| Сразу после backup | 21,309,198,336 | 79% |
| После restore-теста и удаления temp-копии | 21,308,547,072 | 79% |
| Финальная проверка 21:25:09Z | 21,307,867,136 | 79% |

Источник до backup: `local_database.db=12,863,688,704` B + `-wal=22,289,232` B. Фактический размер backup совпал с размером снимка DB. Существующие backup не удалялись: `local_database_20261215.db` (11,771,191,296 B), `pre_deploy_2.58.350_20261215T002355Z.db` (11,839,299,584 B), `pre_deploy_2.58.349_20261214T213751Z.db`, daily/deploy/прочие файлы на месте.

## Проверка backup

Проверено на production read-only открытием backup (`mode=ro`, `PRAGMA query_only=ON`):

- `PRAGMA integrity_check` → **`[('ok',)]`** (1 строка, 527.5 с; полный прогон).
- `PRAGMA journal_mode=wal`, `PRAGMA user_version=64`, `page_size=4096`, `page_count=3,140,549`.
- Таблиц: 170; `schema_migrations`: 53 строки, max version 64.
- Подпись `sqlite_master` SHA-256 `c57a9e0aee6d7e5cb436e4349b8a53a3e8e7fc9ecc337ee196f1ceabf237a763` совпала с live-БД.
- Контрольные строки снимка: vote `235506abaff844579b648dc51417decb` / order `ad403a76eb6b7b47a2e2425df4504098`, `state=open`, `closes_at=1797401237`, `message_id=pinned_message_id=1283731`; бюллетени снимка `[0]=12`, `[1]=10`, `[]=1` (23 строки); order `executing/admin_bypass/version=6`; counts `shop_votes=47`, `shop_vote_ballots=98`, `shop_orders=87`, `action_directives=65`, `task_jobs=151,855`.
- После проверки read-only открытие создало рядом `-wal` (0 B) и `-shm` (32 KiB); они удалены как наши служебные sidecar-артефакты, основной backup-файл не изменялся. Финальный листинг содержит только `.db`.

## Restore-тест (изолированная копия)

Подробный лог: [`restore-verification.log`](restore-verification.log). Кратко: backup скопирован в отдельный временный каталог `/tmp/p0a-restore-verify-55r6pn9t/local_database.db` (25.7 с), SHA-256 копии совпал с backup, копия открыта read-only без sidecar-файлов источника, подтверждены `user_version=64`, 170 таблиц, `schema_migrations (53,64)`, активный vote/order/бюллетени; временный каталог удалён. Production БД не восстанавливалась и не перезаписывалась. На пике temp-копии свободно было 8,444,821,504 B, после удаления — 21,308,547,072 B.

## Что не делалось

- Не удалялись старые backup, WAL/SHM живого файла, пользовательские данные.
- Не выполнялся откат БД и не изменялись schema/migrations/process/systemd.
- Не печатались секреты/ключи/содержимое сообщений.
