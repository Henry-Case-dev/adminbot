# MAC-S2-AX-05: production-источник оси `observed` — durable `mca_events`

Дата: 2027-01-02. Кандидат: `85ced0a318d4eeef8d93bab74060903e65863749`
(ветка `mod-acl-ux-01-resume-2026-12-25`).
База продукта / production: `2fac582f4a396117e5c48cc0f217fe62ec74eadc`
(2.58.392, `release/2.58.392-p0`).

## Что реализовано

Единственный production-источник `last_activity_at`/`observed` — durable
таблица `mca_events` (существующий контракт mca-13/mca-17; новых таблиц,
полей и эмиттеров нет):

- `services/module_registry.py`:
  - `ModuleSpec.activity_components` — реальные `mca_events.component`,
    которыми capability сообщает о работе **в чате** (события обязаны нести
    `chat_id` этого чата);
  - `activity_components_for(capability, key)` ищет по `id` модуля,
    `gate_feature`, `master_param`, `scope_capability`; пустой результат —
    честное «источник не поддержан» (`None`), а не выдуманный `False`/`0`;
  - `GATE_FEATURE_ACTIVITY_COMPONENTS = {"lore_auto": ("lore.compile",)}`.
- `services/mca_events.py`:
  - `capability_last_activity(db, chat_id, capability, key)`:
    `SELECT MAX(ts) FROM mca_events WHERE chat_id = ? AND component IN (...)`
    (используется существующий индекс `idx_mca_events_chat_component`);
    `chat_id=None`, отсутствие `db`/соединения, пустой набор компонентов и
    отсутствие строк дают `None`; события с `chat_id IS NULL` не
    подтверждают ни один чат;
  - `make_activity_provider(db)` — адаптер к
    `chat_params.set_activity_provider`; `ts` (UTC unix) переводится в
    ISO-8601 `+00:00`.
- `bot.py` (`on_startup`): регистрирует провайдер поверх уже
  инициализированного `DatabaseService`; ошибка регистрации — fail-open
  WARNING (ось остаётся честным `None`).
- `services/chat_params.py` (изменение resume-прохода, без нового состояния):
  `observed=True` ставится только при фактическом `last_activity_at` от
  провайдера; из `desired`/`effective_runtime`/`ready` ось не выводится;
  ошибка провайдера даёт `None` + WARNING, решение по настройке не страдает.

## Закрепление реальных chat-scoped компонентов

Проверено по фактическим эмиттерам кода (не по имени модуля):

| capability / gate | компоненты (`mca_events.component`) | chat-scoped эмиттер |
|---|---|---|
| `initiative` | `intents`, `initiative` | `mca_intents._emit(chat_id)`, `initiative_observer` |
| `stories` | `episodes`, `episodes.build` | `mca_episodes` (`chat_id=int(...)`) |
| `character` (`self_model`) | `self_model` | `mca_self_model` (`chat_id=scope_chat_id/chat_id`) |
| `experience` | `experience` | `mca_experience` (`chat_id=scope_chat_id`) |
| `random` | `random` | `mca_exploration` `random_uses` (`chat_id=...`) |
| `factcheck` | `factcheck`, `factcheck.evidence`, `factcheck.claims`, `factcheck.target` | `factcheck_service`/`factcheck_orchestrator`/handler (`chat_id`) |
| `vision` | `vision.media`, `vision.readiness` | `mca_vision.vision_adapt(chat_id)`, `media_readiness` |
| `sleep` / gate `dream` | `persona.traits` | `dream_worker` deep-sleep шаг (`chat_id=int(chat_id)`) |
| `embeddings` | `embeddings` | `summary_memory.EMBED_API_DEFERRED` (`chat_id`) |
| `summary` | `summary`, `publish` | `pipeline_events`/`summary_generator` (`chat_id`) |
| `direct` | `direct_chat` | `direct_chat_service`/`direct_execution` (`chat_id`) |
| `images` | `image_generation` | `image_generation._emit_image` (`chat_id`) |
| `checkup` | `checkup` | `handlers/checkup.py` (`chat_id`) |
| gate `lore_auto` | `lore.compile` | `lore_worker.generate_for_chat` (`chat_id=int(chat_id)`) |

`nostalgia` (и иные capability без chat-scoped событий в `mca_events`) не
имеют записи в маппинге: `observed` остаётся `None`, даже если
`effective_runtime=True`. Обычные `sleep_dream`/`nostalgia_run` эмитятся
глобально без `chat_id` и осознанно не используются.

## Тест production-пути

`tests/test_mod_acl_ux_m2_capability_state.py::test_production_activity_provider_reads_real_mca_events`:
реальный `emit_mca_event` → `flush_events` в реальную SQLite
`DatabaseService` → `make_activity_provider` → `chat_params` resolver:

- событие `experience` чата `-100` подтверждает `observed=True` и
  `last_activity_at` с `+00:00`;
- тот же компонент в другом чате (`-200`) не подтверждает чат `-300` /
  `-400` (межчатовая изоляция);
- глобальное событие без `chat_id` никого не подтверждает;
- `resolve_module_capability(-200, "experience")` и
  `resolve_gate_capability(-100, "dream")` / `("lore_auto")`
  подтверждаются реальными событиями своих чатов;
- `nostalgia` и неподдержанная capability `search` дают `observed=None`,
  `last_activity_at=None` (нет выдуманного `False`/нуля).

Команда и результат (кандидат `85ced0a31`):

```
ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_mod_acl_ux_m2_capability_state.py \
  tests/test_mod_acl_ux_m2_resolver.py \
  tests/test_mod_acl_ux_m2_runtime_edges.py \
  tests/test_mod_acl_ux_m2_consumers.py \
  tests/test_mod_acl_ux_m2_tristate_write.py \
  tests/test_mod_acl_ux_m2_inflight.py \
  tests/test_mod_acl_ux_01_m21_gates.py \
  tests/test_mod_acl_ux_01_m21_adapters.py
```

Результат: `122 passed, 1 warning in 6.38s`
(`test-output/pytest-m2.txt`).

## Ограничения

- Это проверка production-пути на изолированной SQLite с реальными
  эмиттером/flush/resolver; production-таблица `mca_events` не читалась и
  production-наблюдение не выдаётся за проверку.
- При выключенном `MCA_EVENT_CONTRACT_ENABLED`/телеметрии события не
  пишутся — `observed` остаётся честным `None`, а не подменяется
  `effective_runtime`.
- Для capability без chat-scoped событий ось `observed` этим источником не
  подтверждается (`None`); перечень маппинга ограничен реально
  существующими chat-scoped эмиттерами.
