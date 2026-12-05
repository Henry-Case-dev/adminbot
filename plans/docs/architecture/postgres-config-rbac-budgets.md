# PostgreSQL: настройки, RBAC, бюджеты, персона

PostgreSQL 16 (`asyncpg`, без ORM) — второе хранилище, отдельное от памяти SQLite.
Код — `services/pg_db.py`; доступ к горячим настройкам — `hot_config.py`/`config_cache.py`;
per-chat слой — `chat_params.py`.

## Таблицы (аддитивно, `CREATE TABLE IF NOT EXISTS`)

* Конфигурация: `bot_settings` (key/value), `chat_profiles`, `chat_links`.
* Доступ: `bot_admins`, `bot_roles`, `chat_admins`, `param_permissions`.
* Ключи/квоты: `chat_keys` (BYOK), `chat_usage`, `worker_budget`, `image_reservation`.
* Метрики: `llm_usage_events`, `llm_model_prices`, `uptime_events`.
* Лор/персона: `chat_lore_history`, `personas`, `persona_traits`, `persona_state`.
* Обложки: `cover_style_profiles`, `cover_style_references`, `cover_style_assets`,
  `cover_style_connections`, `cover_style_issue_assignments`, `cover_style_provenance`.
* Прочее: `anticliche_cache`.

Точный список — `DDL_STATEMENTS`/`init()` в `services/pg_db.py`. Миграции только аддитивные
(`ADD COLUMN IF NOT EXISTS`), без деструктивных перестроек и FK-каскадов; инициализация
идемпотентна. SQLite-миграции ведутся отдельно (`database.py`, `user_version`).

## Путь чтения настроек

```
hot.get(key, default)
  → ConfigCache (in-memory; LISTEN/NOTIFY при изменениях; fail-open)
    → per-chat chat_params (chat_id)
      → код-дефолт config/settings.py
```

* `param_catalog.py` — каталог всех регулируемых параметров (секции/группы/типы/секретность);
  UI и валидация опираются на него.
* `chat_settings_seed.py`, `config_migrations.py` — сид и идемпотентные миграции значений.
* `chat_params_notify.py` — LISTEN-подписка на изменения.
* Значения ключей наружу отдаются только как `{configured, last4}` (R17); полные секреты
  не логируются и не возвращаются API.

Без доступного PostgreSQL бот работает на env-дефолтах и локальном кэше; запись настроек
из TMA в этом состоянии честно завершается ошибкой, а не «успехом без сохранения».

## RBAC и доступ

* `permissions.py` — гранулярные permissions (`section.*`, `param.*`, `key.*`, `action.*`),
  `roles.py` — иерархия ролей, `access.py` — per-param права и матрица доступа,
  `chat_access.py` — лёгкие привилегии внутри чата.
* `web/api/deps.py` валидирует Telegram `initData` (HMAC) и резолвит роль; неаутентифицированный
  запрос → 401/403, а не пустые данные.
* Глобальный API-ключ не показывается локальным админам; BYOK-ключ чата — отдельный слой.
* Права проверяются на сервере; UI скрывает кнопку, но не является защитой.

## Бюджеты и расходы

`budget_gate.py` (master-рубильник), `budget_limits.py` (единый источник лимитов),
`auto_budget.py`/`model_capacity.py` (окно/резерв стадии), `worker_budget.py` (фон),
`chat_usage.py` (использование), `llm_pricing.py` + `usage_events.py` (стоимость/телеметрия).
Ключевые инварианты:
* бюджет одного чата не должен молча обнулять другие чаты сверх явно заданной модели;
* отказ по лимиту приходит **до** платного вызова и показывает фактический остаток/источник;
* OFF-тумблеры и лимиты — с областью действия и поведением на границе (`AGENTS.md` §0/§4);
* тестовые/симулированные платежи не смешиваются с реальной выручкой.

## Персона и лор

`bot_persona.py` (персона бота, origin `bot_self_reply`), `mca_self_model.py` (self-model),
`lore_*`/`chat_lore_store.py` (лор, транзакционный PG-слой), `persona_dossier_overrides`
(ручные правки досье неприкосновенны). Правки авторских промптов/Personality Core не делаются
ради тестов или несвязанных фиксов (`AGENTS.md` §3).

## Эксплуатация

Инициализация — при старте (`PgDatabase.init()`); бэкапы/retention — `manage.py`, `docs/runbook-*`.
Диагностика — `/api/status*`, `web/api/oversight*`. Секреты и DSN не печатать в логи/отчёты.

См. `plans/docs/architecture/web-tma.md`, `plans/ARCHITECTURE.md` §7.
