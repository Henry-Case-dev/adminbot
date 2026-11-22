# Forensic k3_settings — 2.58.236 (read-only)

- **Роль:** DevOps, **read-only**. Настройки не исправлялись; write-операций нет.
- **Окно:** 2026-11-22T14:15:58Z (recon), 14:17:52–14:19:21Z (forensic SQL). Хост `192.255.209.205`,
  checkout `/var/www/admin_bot`, release **`e0cc932469e92fb0c79aa3ef4f7045e85257e695`** / 2.58.236.
- **Источник:** PG `bot_settings`, `chat_profiles`, `chat_lore_history`, `prompt_activations` (SELECT-only);
  SQLite `mca_events` (`mode=ro`); journal unit. Тексты сообщений и секреты не читались.
- **Итог:** **реального изменения настроек после деплоя 2.58.236 нет.** Все 4 false assertion harness-а —
  следствие **устаревшего baseline (2.58.200, 2026-11-14)** и **автоматического touch `last_auto_at`**,
  а не действий деплоя.

## 1. Что именно изменилось (факт)

| Поле | Значение |
|---|---|
| Chat | `chat-bb8fd239` (основной чат; hash = sha256(chat_id)[:8]) |
| Текущий `override_count` | **32** (ключи `chat_params.overrides`) |
| Реальная правка | **2026-11-14T06:11:54.954581Z**, `changed_by=588***` (админ), `chat_lore_history.field='chat_params'` |
| Добавленный ключ | **`prompts.checkup_system_prompt`** (old=31 → new=32), removed/changed — пусто |
| `chat_profiles.updated_at` | 2026-11-22T13:14:05.288616Z |
| `chat_profiles.last_auto_at` | **2026-11-22T13:14:05.288616Z** — совпадает с `updated_at` до микросекунды |
| Контент сейчас vs последняя lore-запись | **идентичен** (`added=[] removed=[] changed=[]`, `CUR_EQ_LAST_LORE=true`) |

**Вывод:** +1 override — правка владельца **14.11.2026**, за 8 дней до деплоя 2.58.236. Сегодняшняя метка
13:14:05 — обновление `last_auto_at` автоматическим lore-джобом (`auto_enabled=true`) без изменения
содержимого `chat_params`. Триггеров на `chat_profiles` нет (`TRIGGERS=[]`).

## 2. Источник записи 13:14:05Z — проверенные каналы

| Канал | Проверка | Результат |
|---|---|---|
| `chat_lore_history` (`field='chat_params'`) | все записи по чату, 173 строки | последняя — **2026-11-14T06:11:54Z**; на 2026-11-22 записей **нет** |
| `prompt_activations` | `created_at >= 2026-11-22T12:00Z` | **0 строк** |
| `mca_events` (SQLite) | 13:09:05–13:19:05Z, фильтр config/prompt/override | **0 событий**; окно занято cover/summary/quantum |
| Journal unit | 13:12:00–13:17:00Z (309 строк) | `override=0`, `profile=0`, `chat_params=0`, `manual_edit=0`, `api/config=0`; `config=1` (нерелевантная строка), `prompt=7` (cover-промпты) |
| PG-триггеры `chat_profiles` | `pg_trigger` (не internal) | **нет** |
| Авто-лоры | `last_auto_at == updated_at` | **да** → routine-джоб, не ручная правка |

Таким образом, запись 13:14:05Z — **не** изменение настроек, **не** prompt activation и **не** следствие
деплоя (деплой 12:40:48Z, +33 мин, без config-write в это время).

## 3. Остальные false assertions — baseline mismatch, не реальные изменения

| Assertion | Baseline harness | Факт | Классификация |
|---|---|---|---|
| `override_counts_unchanged` | `[5,8,31]` (2.58.200) | `[5,8,32]` | **stale baseline**: +1 = правка 14.11 (`prompts.checkup_system_prompt`), до 2.58.236 |
| `chat_profiles_unchanged_since_baseline` | max updated 2026-11-13T11:07:51Z | 2026-11-22T13:14:05Z | **auto-touch** `last_auto_at`, контент идентичен; не изменение профиля |
| `protected_not_rewritten:models.llm_model_name` | ожидаемая дата **2026-11-11** | `updated_at=2026-11-18T07:40:08Z`, value `deepseek/deepseek-v4.1-flash-1017-uncensored:thinking` | **stale baseline**: смена модели 18.11, до 2.58.236 |
| `prompts_not_overwritten` | «не менять после 2026-11-14T05:18:47Z» | `prompts.checkup_system_prompt` — **2026-11-17T10:20:58Z** (4596 симв.); `prompts.factcheck_subject_system_prompt` — 2026-11-14T05:19:03Z (в allowed_new) | **stale baseline**: правка промпта 17.11, до 2.58.236 |

Совпавшие baseline-даты (контроль метода): `flags.budgets_enabled` — 2026-10-25 (match),
`models.llm_base_url` — 2026-09-12 (match); `bot_settings` total **548** = baseline (settings_not_deleted ok).

## 4. Связь с деплоем / prompt activation

- Deploy 2.58.236: restart **2026-11-22T12:40:48Z**, code-only, без DDL и без записи настроек.
- `prompt_activations` после 12:00Z — **0**; в deploy evidence 2.58.236 активаций промптов не было.
- Единственная реальная правка конфигурации (+1 chat override) датирована **14.11.2026**, т.е. относится
  к периоду 2.58.200–2.58.201, а не к текущему релизу.
- **Итог: причинно-следственной связи с 2.58.236 нет.**

## 5. Наблюдение о harness (не блокер, evidence-side)

В одном payload `k3_settings` один и тот же ряд профиля подписан по-разному:
`details.chat_profiles.rows` / `attribution` → `chat-f42f8a1b` (count 32, ts 13:14:05.288616),
а `assertions[override_counts_unchanged].detail` → `chat-bb8fd239` (тот же ts/count).
По БД истина — **`chat-bb8fd239`** (sha256 основного chat_id). Это внутренняя рассогласованность
меток harness-а, не продуктовый дефект; на вердикт k3 не влияет (оба false по причине baseline).

## 6. Точные SQL/ключи (сокращённо)

```sql
-- chat_profiles: hash, updated_at, last_auto_at, len(chat_params.overrides)
select row_to_json(t) from chat_profiles t;
-- bot_settings: защищённые ключи и даты
select row_to_json(t) from bot_settings t
 where key in ('models.llm_model_name','models.llm_base_url','flags.budgets_enabled','prompts.checkup_system_prompt');
-- аудит chat_params
select row_to_json(t) from chat_lore_history t where field='chat_params' order by created_at desc;
-- активации промптов после деплоя
select row_to_json(t) from prompt_activations t where created_at >= '2026-11-22T12:00:00+00:00';
-- промпты, изменённые после baseline 2.58.200
select row_to_json(t) from bot_settings t where category='prompts' and updated_at > '2026-11-14T05:18:47+00:00';
-- триггеры
select tgname, pg_get_triggerdef(t.oid) from pg_trigger t join pg_class c on c.oid=t.tgrelid
 where c.relname='chat_profiles' and not t.tgisinternal;
```

SQLite (read-only, `query_only=ON`): `mca_events` в окне 1795352945–1795353545 (13:09:05–13:19:05Z),
фильтры `event_name like '%config%'|'%prompt%'|'%override%'` → пусто.

## 7. Ограничения

1. Старого снимка `chat_params` на 13:14:05Z нет (история lore хранит только фактические правки) —
   вывод «контент не менялся» основан на равенстве текущего значения последней lore-записи 14.11
   и совпадении `updated_at` с `last_auto_at`.
2. `changed_by` маскирован (первые 3 цифры); значение не публикуется.
3. Значения промптов не выводились (только длины/даты); тексты сообщений не читались.
4. Harness не исправлялся; baseline k3 остаётся 2.58.200 — для будущих прогонов нужен актуальный baseline
   (это к владельцу harness, не к DevOps).
