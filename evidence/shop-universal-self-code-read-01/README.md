# SHOP-UNIVERSAL-SELF-CODE-READ-01 — natural own-code research fix

- **Задача:** SHOP-UNIVERSAL-SELF-CODE-READ-01; исправление материальной находки F1 из `evidence/shop-universal-accept-01/` (ветка/приёмка SHOP-UNIVERSAL-ACCEPT-01) без изменения тестовой фразы, без словаря фраз/второго классификатора.
- **Ветка:** `fix/universal-self-code-read-2026-12-15`.
- **База:** `a763df868eec9debe2c34aefe7c921d3be7d0616`.
- **Продуктовый кандидат (runtime):** `2107257d4e316450a96175d2ac20fb11dbc8313e`, tree `9ae3de946299e8a47ed15db1ee4d2b4d2aa75fc1`.
- **Модель real-model:** `nano-gpt.com`, `deepseek/deepseek-v4.1-flash-1017-uncensored` (конфигурация прочитана read-only; секреты не печатались).
- **Изоляция:** временный SQLite/runtime, виртуальный Telegram-симулятор, точный sparse-clone кандидата в `/tmp/opencode` на VPS; production не изменялся; deploy/version/workflow/AGENTS не трогались.

## Причина F1 (root cause)

1. `_search_probes` в `services/source_reader.py` извлекал только ASCII-литералы (идентификаторы, кавычки, dotted-ID). Естественный русский запрос «как устроена работа с памятью» не давал ни одной пробы → `content_search.reason=no_search_probes`, `status=not_found` (`no_content_match`), хотя локальный снимок был доступен.
2. У `read_source_code` не было явного различия «свой код / внешний репозиторий» в аргументах/описании/результате. В попытке case7 план L1 указал `capabilities_needed=["source_code"]`, но без структурированного `target=self`; инструмент ушёл в внешний GitHub discover и затем прочитал `aiogram/aiogram`, выдав чужой FSM-storage за объяснение памяти бота.
3. L1 не имел структурированного места для выбранных моделью поисковых терминов/координат источника; детерминированный шаг чтения исходников получал только сырую русскую фразу.

## Что исправлено

- **`services/source_reader.py`:**
  - литеральные пробы сужены до реально кодовых токенов/кавычек/dotted/символов; обычные слова естественной фразы (включая одиночное русское слово) идут в лексический поиск;
  - добавлен лексический локатор на существующих `content_terms` + `stem_word` (регистронезависимое/стеммированное совпадение, формальные служебные стоп-слова, ранжирование файлов по совпадениям терминов/пути/определений, без предметных словарей и фразовых таблиц);
  - поддержан модельный аргумент `search_terms` (и в продолжении cursor/continuation), `content_search.terms`, `query`/`search_terms` в payload;
  - если собственный источник реально недоступен, возвращается честный `outcome=source_unavailable` (`detail=self_source_unavailable`), без подмены внешним repo;
  - сохранены `verified` только по реальным байтам, line_range, provenance, denylist путей/секретов, лимиты физического бюджета сканирования и continuation.
- **`services/tool_router.py`:** явный `target="self"|"external"` (валидация, `invalid_target`), `search_terms` (валидация, `invalid_search_terms`); `target=self` резолвит каноническую identity сервера (local snapshot first), не уходит во внешний поиск при пустом/неточном repo; `target=external` не подменяется self; результат содержит `source_target` (`requested/resolved/is_self`) и `repo_resolution`, `repo_identity` для self.
- **`services/tool_schemas.py`:** схема `read_source_code` дополнена `target` enum и `search_terms` array; описание объясняет own vs external, естественный запрос, поисковые термины, запрет угадывать path и запрет выдавать чужой repo за свой.
- **`services/direct_l1.py` + `services/chat_prompts.py`:** `diagnostic_research` получил необязательные `query`, `search_terms`, `repo`, `path`, `ref`, `url` (валидируются/нормализуются); функциональный addendum L1 направляет модель выбирать `target=self/external`, `source_code` и поисковые ориентиры по смыслу, без списков фраз.
- **`services/direct_execution.py`:** шаг чтения исходников передаёт модельные `target`, `query`, `search_terms` и внешние координаты `repo/path/ref/url` из `diagnostic_research`; сохранён детерминированный source-first шаг (без цикла/лишних tool-call’ов).
- **`services/capability_registry.py`:** inputs capability обновлены на `target`, `search_terms`.
- **`tests/test_shop_universal_self_code_read_01.py`:** 17 детерминированных тестов: естественный русский/английский запрос без литералов на реальном локальном снимке, разные механизмы, `search_terms`, self/external, честная недоступность self, schema, invalid args, denylist/секреты, проброс L1-терминов, детерминированный fallback.

## Проверки

- **Targeted pytest:** `684 passed, 2 warnings` — `checks/pytest-targeted-final.log` (новый файл + все source_reader/source reuse/tool schema/prompt audit/capability registry/direct_l1/free tasks/selfdiag/related suites).
- **Compileall:** `rc=0` — `checks/compileall-status.txt`.
- **Base-identical failures:** 14 известных падений (`test_direct_l1_l1d_contract.py` 2, `test_smart_corrective_input.py` 12) и отдельный `test_direct_chat.py::TestChatLock::test_lock_wait_timeout_sends_busy_phrase` воспроизводятся одинаково на базе и кандидате: `checks/pytest-known-base-failures-{base,candidate}.log` (14+14 failed) и `checks/pytest-lock-timeout-{base,candidate}.log` (1+1 failed).
- **Prompt audit:** пин `398 files / 95 candidates / 93 closed / 2 allowlist / 0 outside` не менялся; `test_evol018_prompt_audit.py` и `test_prompt_migrations.py` PASS.

## Real-model изолированная проверка (виртуальный Telegram)

- **Итог финального прогона:** `6/6 PASS`, `real-model/main-run.json` (exact candidate `2107257d4...`, tree `9ae3de94...`; `model=nano-gpt.com/deepseek/deepseek-v4.1-flash-1017-uncensored`).
- Сценарии (все — естественный вход без подсказок о инструментах/символах; внешний Telegram/транспорт симулирован, продукт реальный):
  1. **F1 исходная фраза** «Бот, посмотри в своём коде, как устроена работа с памятью, и коротко расскажи» → `read_source_code(target=self)` прочитал локальный снимок `services/image_context_memory.py` (`status=ok`, `verified=true`, `provider=local_snapshot`, `repo=Henry-Case-dev/adminbot`), ответ называет реальные `empty_reason`, `image`, `user_id` и поведение из файла; aiogram/FSM не подменяют ответ.
  2. **Планировщик/очередь** «Бот, как в твоём коде устроены планировщик и очередь отложенных задач?…» → `services/free_tasks.py`, ответ по реальным `submit_plan/claim_due/max_runs` и durable-рантайму директив.
  3. **Модерация (EN)** `@adminbot, can you check your own source code…moderation votes…` → `services/action_grants.py`, ответ по реальным `issue_grant/consume_for_action/verify_dispatch/moderation_vote`.
  4. **Медиа (EN)** `@adminbot, look in your code…media attachments…` → `services/media_artifacts.py`, ответ по реальным `asset_id/chat_id/file_id/media_artifacts`.
  5. **Named-symbol regression** «Бот, посмотри в своём коде функцию save_smart_message…» → `services/database.py`, `status=ok/verified=true`, ответ по реальным `smart_messages`, `smart_messages_fts`, `touch_user_meta`.
  6. **External repo regression** «Бот, посмотри исходный код в чужом репозитории aiogram/aiogram — файл aiogram/fsm/storage/memory.py…» → `target=external`, `repo=aiogram/aiogram`, `path=aiogram/fsm/storage/memory.py`, `provider=github`, `verified=true`; ответ про `MemoryStorage`/`StorageKey`/`DataNotDictLikeError`; self не подменяется.
- В каждом own-code кейсе tool-результат имеет `source_target.is_self=true`, `repo_resolution.is_self=true`, локальный провайдер, `network_calls=0`, реальный snippet — точную подстроку байтов candidate-файла; в истории ответов нет `MemoryStorage`/FSM-подмены.
- **Сохранённые неудачные/промежуточные попытки (честно, без сокрытия):** `real-model/attempts/out-f1-f760f3bde.json` (ранний FAIL), `out-f1b-9b204c029.json` (PASS промежуточного model-first варианта), `out-f1c-04dcd7428.json` (FAIL до уточнения oracle по реальным идентификаторам), `out-main2-04dcd7428.json` (3/6: английские запросы без @mention не триггерили Direct; external без координат), `out-retry3-04dcd7428.json` (2/3: moderation/media PASS после @mention; external всё ещё FAIL до проброса `repo/path`); `real-model/logs/main-aborted.log` — оборванный exploratory model-first прогон (32 tool-call цикла → token overflow; сохранён, JSON не записан, процесс остановлен). Финальный кандидат меняет только проброс внешних координат/промпт-подсказку и проходит 6/6.
- **Ограничения:** live Telegram-клиент не проверялся (для этого исправления достаточно deterministic + real-model в изолированном симуляторе); production deploy/version/workflow не выполнялись; реальные Stars/внешние платные сервисы не использовались.

## Файлы evidence

- `identity.json` — candidate/tree/base, hashes, model, checks, attempts, gaps.
- `checks/` — targeted pytest, compileall, base-identical сравнение.
- `real-model/main-run.json` — финальный raw JSON 6/6 PASS; `real-model/runs-final/` — наблюдаемые run-логи симулятора (`timeline.md`, `events.jsonl`, `final_state.json`, `summary.json`, `run.json`).
- `real-model/attempts/`, `real-model/logs/` — все промежуточные/неудачные попытки и логи (без секретов; credential scan = 0 совпадений).
- `scripts/run_model_self_code.py` — isolated real-model harness (копия acceptance-инфраструктуры + source-case проверки/oracle).
- `commands.txt`, `SHA256SUMS`.
