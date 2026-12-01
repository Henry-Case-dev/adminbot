# Release 2.58.283 — delivery (production)

Дата: 2026-12-01 (UTC хоста: 00:03–00:2x). Хост: `192.255.209.205`, каталог `/var/www/admin_bot`,
unit `admin_bot`, публичный вход Caddy `https://admin-bot.duckdns.org`. Роль: DevOps.
Telegram-сообщений не отправлялось, LLM не вызывался.

## 1. Развёрнутый кандидат

| Роль | Значение |
| --- | --- |
| Candidate commit (deployed) | `307ec25354357c8e000f79caa5f242596db0cf8f` |
| Candidate tree | `88e1cb5ccd75ae81fac7e7ada5020ea921f59d65` |
| Evidence tip (docs-only, НЕ деплоился) | `52a3ecfca92a7041533848ab5b7b737d4440bc18` |
| Base / предыдущий production | `1682bcbdc5e5a2cd4ff3fe4d6b90e265ab96274c` (2.58.282, tree `00612760…`) |
| Review | `plans/reports/release-2.58.283-delta-review-r1.md`, commit `b9912eff7`, SHA-256 `D60932C47F1A2E1559565EB4A7B771F520ABD2235F7140610A334BC5D203A783` (13 680 B, байты через cmd-редирект) — **APPROVED_FOR_RELEASE_PREPARATION** |
| Published ref | `refs/heads/release/2.58.283` = `307ec2535…` (новая ветка, push без `--force`); `git ls-remote` вернул точный SHA |
| Diff base→candidate | **22 пути** = 17 LP-11-C + 5 version; `+2144/−25`; `prompts/`, `media/`, `migrations/`, `alembic/`, `requirements*` — **0** |
| Версия | `config/settings.py`: ровно 2 изменённые строки в diff (1 `-`/1 `+`), `APP_VERSION = "2.58.282"` → `"2.58.283"`, комментарий строки не изменён; других config-значений нет; stale `2.58.282` в `config/`, `web/`, `services/` — 0 |
| Миграции | Нет. `pending=[]`, `user_version` 51 → 51, 134 таблицы до и после; `services/database.py` в diff отсутствует |

## 2. Preflight (до изменений)

- `HEAD=1682bcbdc`, tree `00612760890a7792037d7f7506f30c9e63580d71`, ветка `release/2.58.275`, `git status` — только `?? .cache/`.
- Health: локальный `127.0.0.1:8000/healthz` и публичный `https://admin-bot.duckdns.org/healthz` — **200 `2.58.282`**.
- Unit: `ActiveState=active`, `SubState=running`, `NRestarts=0`, `ExecMainStatus=0`, `ActiveEnterTimestamp=2026-11-30 23:39:12Z`.
- SQLite: `user_version=51`, **134** таблицы, 203 индекса, `mca_topics` **351**, `mca_topic_links` **445**.
- `.env` sha256 `a490fc0c…fe916`; `.cache` 2 файла, aggregate `fc9ca921…38bc2d` (оба совпадают с 2.58.282).
- Диск: в 00:03 наблюдалось 60G занято / 35G свободно (58% → 64%) — это запись ежедневного
  бэкапа `local_database_20261201.db` (+`-journal`); после её завершения и до конца окна
  стабильно **40G свободно (58%)** (см. §6).

## 3. Деплой кода

```
git fetch origin refs/heads/release/2.58.283 → FETCHED=307ec2535… (совпал с кандидатом)
base_is_ancestor=1, ahead=2, diff=22 файла (+2144/−25)
git merge --ff-only 307ec2535…  → Fast-forward
post_head=307ec25354357c8e000f79caa5f242596db0cf8f
post_tree=88e1cb5ccd75ae81fac7e7ada5020ea921f59d65   (точное совпадение с кандидатом)
post_status = только ?? .cache/
env_unchanged=1  cache_unchanged=1  guarded_paths_touched=0
runtime APP_VERSION = 2.58.283
```

Фактически применённые пути: `config/settings.py`, `plans/docs/param-registry-round1025.meta.md`,
`plans/features/epic-living-personality/evidence/lp-11-c-candidate.md` (A), `services/memory_topics.py`,
`services/tool_router.py`, `services/tool_schemas.py`, `tests/test_lp11c_topic_consumers.py` (A),
`tests/test_q07_field_stats.py`, 7 `tools/_ui_lp11c_*` (A) + `tools/ui_lp11c_topics_e2e.py` (A),
`tools/ui_mod_acl_m4b2_status_e2e.py`, `tools/ui_mod_acl_m4b3_status_e2e.py`,
`web/api/memory_topics.py`, `web/app.js`, `web/index.html`, `web/static/app.css`.

`.env` и `.cache` после деплоя побайтно те же (те же sha256), пользовательские настройки не тронуты.

## 4. Перезапуск и runtime

`systemctl restart admin_bot` выдан 00:07:06Z, `ActiveEnterTimestamp=00:07:07Z`, health поднялся через ~12 с.

| Проверка | Результат |
| --- | --- |
| HEAD / tree | `307ec2535…` / `88e1cb5c…` — точное совпадение |
| Handoff миграций | `[database] migrations: start \| current user_version=51 \| pending=[]` → `complete \| user_version=51 \| total 0.0s` (шагов нет, как и предсказано) |
| Локальный health | **200 `{"status":"ok","version":"2.58.283"}`** в 00:07:07, 00:09:55 и 00:11:35 (трижды) |
| Публичный health | **200 `2.58.283`** в 00:07:07, 00:09:55 и 00:11:35 (трижды) |
| Unit | `active/running`, `NRestarts=0`, `ExecMainStatus=0`, `MainPID=2370831` |
| Journal (374 строки с 00:07 к 00:11:35) | CRITICAL / `database is locked` / ImportError / ModuleNotFoundError — **0**; ERROR — **0**; Traceback — **0**; WARNING — **1** |
| Схема после старта | `user_version=51`, **134** таблицы — без изменений |

Единственный WARNING — `services.summary_memory: SmartModule: embedding generation not serviceable | index=smart_archive`
(pre-existing класс внешнего embedding-провайдера, файл релизом не менялся). Известный pre-existing шум прошлых
окон (`anticliche_worker` `sources_unavailable wikipedia`, `mca_experience_jobs` closed-client traceback) в этом окне
**не повторялся** — приписывать его релизу оснований нет, как и обратного.

## 5. Проверка продуктовых поверхностей

Подпись initData выполнялась локально на сервере из `settings.API_TOKEN` (HMAC-схема Telegram WebApp) с
самопроверкой через `aiogram.utils.web_app.safe_parse_webapp_init_data`; значения токена и telegram id не печатались.

1. `GET /api/memory/topics?chat_id=-1004482340693` без initData → **401**.
2. Тот же запрос с испорченной подписью → **401**.
3. С подписанным initData глобального админа → **200**: `state=ok`, `topics` 50 (limit по умолчанию),
   `totals={topics:50, episodes:34, messages:345, participants:8}`, `coverage.status=partial`,
   ключи конверта `chat_id/coverage/enabled/generated_at/has_more/limit/metrics/offset/period/period_status/state/topics/total_registered/totals/totals_scope`.
4. Карточка своей темы: `GET /api/memory/topics/{id}?chat_id=-1004482340693` → **200** (поля `episode_ids`, `counts`, `coverage`, …).
5. Чужая тема: `GET /api/memory/topics/351?chat_id=-1004482340693` (тема принадлежит чату `134812796`) → **404**
   без раскрытия существования; `chat_id=0` → **422**. Дополнительно проверенный приватный chat-scope: запрос той же
   темы с `chat_id=134812796` под аккаунтом владельца дал **403** — это работа существующей матрицы `roles.access_for`
   (у аккаунта нет скоупа на этот чат), а не отказ релиза; поэтому позитивным контролем карточки взят §5.4.
6. Отдаваемые файлы (публично, через Caddy):
   - `/web/app.js` — sha256 `8bfa5c8ab56b190adf0089c8e4810784e0e296a0352b90488b7014121acaf014`, 2 790 388 B —
     **байт-идентичен блобу кандидата**;
   - `/web/index.html` — sha256 `1c984d8a0e8c41018c52685fd9db962205ea491584e3da82f24332db7588378c`, 1 600 195 B —
     совпадает с блобом кандидата при подстановке 18× `__APP_VERSION__`→`2.58.283` (1 600 321 − 18×7),
     плейсхолдеров в ответе 0, `2.58.283` в шапке 18 раз;
   - `/static/app.css` — sha256 `b9609b702634caf8db217659f0d3308d2af00554f4f707e186e162c8fed6a730`, 541 307 B — рендер
     блоба кандидата (2 плейсхолдера).
   Карточка «Темы и память» присутствует в `index.html`: заголовок ×2, `data-memory-topics` ×14,
   `memoryTopics` ×111 в разметке и ×78 в `app.js`, вызовы `/api/memory/topics` ×4.
7. Схема инструмента (read-only импорт в venv, LLM не вызывался): `len(TOOL_CALLING_TOOLS) == 18` (канон не изменился),
   у `query_chat_memory` присутствует объект `topics` (`limit/mode/offset/period/topic`), `required=["query"]` прежний.
8. LP-11-B: `MCA_MEMORY_TOPIC_CONSOLIDATION_ENABLED` в env отсутствует (`None`) → `topic_consolidation_env_enabled=True`,
   `topic_consolidation_enabled=True` (**effective ON**); джоба зарегистрирована в 00:07:16Z
   (`Added job "MemoryMaintenanceService._tick_topic_consolidation"`); `topics read failed` в журнале — 0.
9. Данные: `mca_topics` **351** и `mca_topic_links` **445** — те же, что до деплоя; релиз read-only, разрушающих шагов нет.

## 6. Диск и retention

- Итог окна: `/dev/vda1` 99G, занято 54G, **свободно 40G (58%)**.
- `manage.py disk audit`: db_backup 1 × 6.9 GiB (`local_database_20261201.db`), deploy_backup **2** × 12.7 GiB
  (**keep=2 соблюдён**), facts_export 9.0 MiB, jsonl_retention 5, other 7, immutable 0; всего **19.5 GiB**.
- `manage.py disk cleanup` (dry): `candidates=0`; `--apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0`.
- Бэкап полной БД под этот релиз не создавался: миграций нет (правило §6 действует на миграционные/рискованные окна).
- Мои временные артефакты на сервере удалены (`temp_clean=1`); transient-юнитов и фоновых процессов не создавалось.
  Заодно удалён оставшийся от предыдущего DevOps-окна 36-байтный `/tmp/hz.json`.
- Наблюдение (не мой артефакт, не удалял): в корне проекта лежат осиротевшие `predeploy-258181.db-shm/-wal` и
  `predeploy-258182.db-shm/-wal` (по 32 KiB, WAL 0 B) от давно удалённых `.db`; безвредны, `git status` их не видит.

## 7. Откат (не использовался)

1. **Только код:** `git reset --hard 1682bcbdc…` (или `b08b84d96…`) + `systemctl restart admin_bot`.
   Схема остаётся v51/134 таблицы; релиз не менял DDL и не писал данные.
2. **Данные:** реверс не требуется. Изменения аддитивны и read-only (`mca_topics`/`mca_topic_links` не менялись);
   код 2.58.282 просто не показывает карточку «Темы и память» и не знает поля `topics` в схеме инструмента.
3. Полное восстановление БД (только при порче данных, чего не было): `local_database_20261201.db` (v51) в `backups/`.

## 8. Честные ограничения

- **N-2 (известное, non-blocking, не блокер деплоя):** темы, созданные джобой LP-11-B, до обновления span'ов
  сортируются по `topic_id`, а не по дате (`ORDER BY COALESCE(last_ts,0) DESC, topic_id ASC`); числа и даты в карточках
  корректны. Поведение унаследовано из 2.58.282, релизом не введено и не усилено; исправление — в LP-11-B follow-up.
- **NB-2 (известное, non-blocking):** в LP-11-C из условия карточки «Опыт и уроки» убран `isGlobalAdmin`; не-глобальный
  пользователь с доступом к разделу «Память» увидит оболочку карточки и `Данные недоступны.` (серверный RBAC держит,
  раскрытия данных нет). Косметика, рекомендация восстановить guard — follow-up.
- Визуальную вёрстку в production отдельным сеансом не перепроверял: отдаваемые блобы байт-идентичны проверенным
  в ревью (Playwright + Browser Use на тех же байтах), и это подтверждено хешами §5.6.
- Телеграм-E2E не выполнялся: релиз не меняет ни одного чатового/отправочного пути (нет prompts/handlers/telegram_send
  в diff), доказывать нечего.
- Тик LP-11-B после рестарта не форсировал: подтверждены регистрация джобы (00:07:16Z) и effective-гейт ON; штатный
  первый тик — через 900 с после старта (≈00:22:16Z), то есть вне окна этой доставки; на 00:11:35Z строк `[lp11b]` в
  журнале — 0. Это не проверка качества тем, а только расписание; форсировать его я не стал.
- Качество LLM-меток тем — вне инженерной приёмки этого релиза.

## 9. Итог

`307ec25354357c8e000f79caa5f242596db0cf8f` (tree `88e1cb5ccd75ae81fac7e7ada5020ea921f59d65`) доставлен
fast-forward'ом с `1682bcbdc` по ref `release/2.58.283` (push без force, ls-remote = точный SHA), 22 пути, из них 17 —
LP-11-C, 5 — version-only; `prompts`/`media`/`migrations`/`requirements` — 0; `.env` и `.cache` не тронуты; миграция не
потребовалась (`pending=[]`, v51/134 таблицы). Подтверждены точная identity HEAD/tree, `APP_VERSION=2.58.283`, health
200/2.58.283 локально и публично трижды, стабильный unit (`NRestarts=0`), журнал без
ERROR/traceback/lock/import-сбоев, отдаваемые `app.js`/`index.html`/`app.css` = байты кандидата (с подстановкой версии),
карточка «Темы и память» в разметке, API тем 401/401/200/404/422, канон инструментов 18 с полем `topics`,
гейт LP-11-B effective ON и джоба зарегистрирована, `mca_topics` 351 / `mca_topic_links` 445 без изменений.
Диск 40G свободно (58%), retention keep=2, cleanup 0/0/0. Откат — code-only `1682bcbdc`, не потребовался.
