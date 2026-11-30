# Release 2.58.279 — delivery (production)

Дата доставки: 2026-11-30 17:22:43 UTC. Целевой хост: `192.255.209.205`, `/var/www/admin_bot`, unit `admin_bot`.

## 1. Идентичность доставленного кандидата

| Параметр | Значение |
|---|---|
| Candidate commit | `0824c9dddad29d0f9ca11e9aa970b8b5e45aa343` |
| Candidate tree | `41d35c9fe00e84041204f2910cce341d9eacd863` |
| Parent | `a440f668abce29009084d7b2d043ddef905093ed` |
| Base / previous production | `e07b5955a53e957f15b3f924be0fdca303a14f29` (2.58.278, tree `b9999e3f6fdd12522da9e629525d2dea728a2fa6`) |
| Independent review | `plans/reports/release-2.58.279-delta-review-r1.md`, commit `ce5fbef3deff99b1cfdb620f7054e97500335f45`, SHA-256 `75aecaac49cb1ee61605dc73367fb8ab053d022b555cb12cf48e77b16dbce68d` — `APPROVED_FOR_RELEASE_PREPARATION` |
| Published ref | `refs/heads/release/2.58.279` = `0824c9dd…` (non-force, new branch); `git ls-remote` возвращает ровно этот SHA |
| Local worktree | `…/worktrees/c742e4de9e92c489/release-2-58-279-…` — clean, HEAD/tree совпали с кандидатом |

Локальный preflight: merge-base(base, candidate) = `e07b5955a`; коммитов базы вне кандидата = **0** (кандидат строго впереди, ff возможен). Diff base→candidate: 20 файлов, +2341/−10; `prompts/`, `media/`, `migrations/`, `alembic/`, `AGENTS.md` — **0**; `config/settings.py` — ровно 1/1 строк (`APP_VERSION = "2.58.279"`).

## 2. Pre-state производства (до деплоя)

- `git rev-parse HEAD` = `e07b5955a53e957f15b3f924be0fdca303a14f29`, ветка `release/2.58.275`, tree `b9999e3f…`
- `git status --porcelain` = только `?? .cache/` (tracked tree чист)
- `APP_VERSION` = `2.58.278`; `http://127.0.0.1:8000/healthz` = 200 `{"status":"ok","version":"2.58.278"}`; `https://admin-bot.duckdns.org/healthz` = 200 (тот же body)
- unit: `active/running`, MainPID `2224658`, NRestarts `0`, ExecMainStatus `0`
- `.cache`: 2 файла, aggregate sha256 `fc9ca921e1c322a29c007b0d5395b7f09eefce34d486d31581531c1e8538bc2d`
- SQLite `local_database.db`: `user_version=50`, `quick_check=ok`
- диск: `/dev/vda1 99G, 53G занято, 41G свободно (57%)`

## 3. Доставка

```
git fetch --no-tags origin refs/heads/release/2.58.279:refs/remotes/origin/release/2.58.279
  fetched=0824c9dd…  fetched_tree=41d35c9f…  mergebase=e07b5955a  head_not_in_candidate=0  candidate_ahead=2
git merge --ff-only 0824c9dd…      → Fast-forward e07b5955a..0824c9ddd (20 files, +2341/−10)
systemctl restart admin_bot        → restart_ts=2026-11-30 17:22:43 UTC
```

SSH: только по ключу (`BatchMode`, `IdentitiesOnly`, `PasswordAuthentication=no`, `ConnectTimeout=15`), строго последовательные сеансы (pre-state → deploy/postdeploy → 2ch-проба → финальная сверка), без параллельных сессий и без повторов авторизации.

## 4. Post-deploy доказательства

| Проверка | Результат |
|---|---|
| HEAD / tree | `0824c9dddad29d0f9ca11e9aa970b8b5e45aa343` / `41d35c9fe00e84041204f2910cce341d9eacd863` — точное совпадение |
| `APP_VERSION` (venv python) | `2.58.279` |
| Локальный health | 200 `{"status":"ok","version":"2.58.279"}` (поднялся через 3 с после restart) |
| Публичный health | `https://admin-bot.duckdns.org/healthz` — 200 `2.58.279`, дважды с интервалом (идентично) |
| Unit | `active/running`, MainPID `2251481`, NRestarts `0`, ExecMainStatus `0` (стабильно на финальной сверке 17:28:53 UTC) |
| SQLite | `user_version=50`, `quick_check=ok` — миграции не выполнялись (50→50) |
| Импорт нового кода | `services.social_sources.contract`, `services.social_sources.dvach` — `imports_ok` |
| Реестр тестового чата | `TEST_CHAT_ID=-1005778012842`, `TEST_CHAT_TYPE=supergroup` |
| 2ch-ветка в web-экстракторе | присутствует: `services/web_content_extractor.py:466` (`is_dvach_url` → `_extract_dvach_document`), `:553` |
| Journal since restart | 406 строк: Traceback **0**, CRITICAL **0**, ERROR **0**, `database is locked` **0**, ImportError/ModuleNotFoundError **0**, WARNING **1** |
| WARNING (единственный) | `services.summary_memory - embedding generation not serviceable | index=smart_archive | status=superseded | gen_fp=7f6d610cc4ed new_fp=7f6d610cc4ed` — пре-существующее поведение (одинаковый fingerprint, без нового кода в пути) |
| Сохранность `.cache` | aggregate sha256 `fc9ca921…` — без изменений, 2 файла |
| Сохранность `.env` | sha256 `a490fc0c814143a7e710b03d70ffe6bc13b7b4165cfebd6a8ba59f422a9fe916` до и после — без изменений |
| `git status` после | только `?? .cache/` |

## 5. Эффективное состояние новой функциональности

Отдельного флага у LP-12-A нет: 2ch-ссылка обрабатывается существующим web-контуром (`WebContentExtractor` → `DvachAdapter` на общем `SafeFetcher`) безусловно, без disabled-by-default/shadow-режима. Включение по умолчанию на первом production-деплое выполнено структурно; сохранённые пользовательские настройки не затрагивались.

## 6. Реальная live-проба 2ch с целевого Linux-хоста (read-only)

- `curl https://2ch.su/api/mobile/v2/boards` → 200, 0.95 s (сеть хоста не блокирует)
- через адаптер/SafeFetcher: `list_boards(host=2ch.su)` → `status=ok`, **158** досок; `read_board("b")` → `status=ok`, **21** hit; `read_thread("b","328868282")` → `status=ok`
- Telegram-сообщения не отправлялись; постинги/капчи/вложения не выполнялись

## 7. Диск и retention

- до/после: `/dev/vda1` 41G свободно (57%)
- `manage.py disk audit`: total **19.3 GiB** (db_backup 6.6 GiB ×1, deploy_backup 12.7 GiB ×2, facts_export 8.7 MiB, jsonl 31.8 KiB, other 201 KiB), immutable 0
- `manage.py disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0` — deploy-пул уже в состоянии keep=2, удалять нечего
- временных артефактов на проде не осталось (`/tmp/hz.*`, `/tmp/jl.*` — 0; посторонние `/tmp/probe*.liq` не мои и не тронуты)

## 8. Откат

- `e07b5955a53e957f15b3f924be0fdca303a14f29` присутствует в репозитории прода и является предком текущего HEAD (`base_commit_present=1`, `base_is_ancestor=1`) — 2.58.278
- Схема не менялась (SQLite v50, DDL 0), поэтому откат кодовый: `git reset --hard e07b5955a` (или `git merge --ff-only` на ветку 2.58.278) + `systemctl restart admin_bot`, без отката данных
- Пул deploy-бэкапов keep=2 сохранён (predeploy 258257/258258), daily-бэкап `local_database_20261130.db` на месте

## 9. Честные ограничения

- Проверялся только хост `2ch.su`; `2ch.hk` из той же ветки отдельно не пробировался (код поддерживает оба, fallback-логика в коде, live-подтверждение — только su).
- Telegram E2E (реальная отправка в тестовый чат) в рамках этого деплоя не выполнялась: задача запрещала отправку сообщений; проверены импорт реестра, effective version, health и целостность кода.
- Единственный WARNING журнала относится к пре-существующей логике embedding-совместимости (`smart_archive`, одинаковый fingerprint), не к новому коду; отдельного расследования в этом релизе не требует.
- Содержимое `.cache` не изменялось и не чистилось (данные владельца/приложения).

## 10. Итог

Кандидат `0824c9dddad29d0f9ca11e9aa970b8b5e45aa343` (tree `41d35c9f…`) доставлен на production fast-forward'ом с `e07b5955a`, сервис перезапущен, фактическая identity (HEAD/tree/APP_VERSION/health), схема (v50, DDL 0), сохранность `.env`/`.cache`, диск и откат подтверждены. Готово к записи DONE оркестратором.
