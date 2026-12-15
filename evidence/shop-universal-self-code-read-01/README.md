# SHOP-UNIVERSAL-SELF-CODE-READ-01 — natural own-code research fix (needs-fixes B1/B2 refresh)

- **Задача:** SHOP-UNIVERSAL-SELF-CODE-READ-01; исправление F1 из `evidence/shop-universal-accept-01/` и двух blockers независимого ревью (B1/B2) без хардкода тестовой фразы, словарей фраз/предметных ключей и второго классификатора.
- **Ветка:** `fix/universal-self-code-read-2026-12-15`.
- **База:** `a763df868eec9debe2c34aefe7c921d3be7d0616`.
- **Продуктовый runtime-кандидат:** `f953ffcbe008258bd639eff571acd6a76c7ac1d5`, tree `da79449482708713f7b66655348c429f2b4e1473`.
- **Модель real-model:** `nano-gpt.com`, `deepseek/deepseek-v4.1-flash-1017-uncensored` (конфигурация read-only; секреты не печатались).
- **Изоляция:** временный SQLite/runtime, виртуальный Telegram-симулятор, точный sparse-clone кандидата в `/tmp/opencode` на VPS (включая `tests/` для hash-binding); production не изменялся; deploy/version/workflow/AGENTS не трогались.

## Причина F1 и blockers B1/B2

1. **F1:** `_search_probes` извлекал только ASCII-литералы; русский естественный запрос давал `no_search_probes`/`not_found` без поиска по локальному снимку. В case7 не было явного `target=self`, и инструмент ушёл во внешний GitHub (`aiogram/aiogram`) вместо своего кода.
2. **B1 (mixed literal + natural/search_terms):** при наличии любого literal-probe `_content_search` отбрасывал `lexical_terms=[]`, включая модельные `search_terms` и естественные слова; uppercase/acronym/CamelCase probe (`SQLite`, `GitHub`, `MemoryStore`) искался регистрозависимо `probe in line`, поэтому lowercase `sqlite`/`sqlite3` код не находился. Обратная крайность — разбиение underscore-идентификатора `save_smart_message` на шумные `save`/`smart`/`message`.
3. **B2 (reuse metadata/query scoping):** ранний reuse-путь возвращал payload из `source_reuse` без `source_target`, `repo_resolution`, `repo_identity`; `_source_pointer_matches` не учитывал `query`/`search_terms`, поэтому при том же claim key другой исследовательский запрос молча получал прежний файл/сниппет.

## Что исправлено

- **`services/source_reader.py`:**
  - литеральные пробы остаются приоритетными пробами, но теперь всегда сочетаются с лексическим поиском при естественном запросе/`search_terms`: `_natural_search_terms` + `_probe_lexical_variants` (casefold + CamelCase-компоненты), формальные служебные стоп-слова, существующий `stem_word`/`content_terms`; без словаря предметов;
  - идентификаторы с `_`/`.`/`/` в `search_terms` сохраняются цельно (не разбиваются на части); разбиваются только фраза/список/hyphen-составные;
  - приоритет literal-совпадений в ранжировании (literal file/line boost) с лексическим fallback; `verified`, line_range, provenance, denylist и continuation сохранены; при недоступном self — честный `outcome=source_unavailable` (`detail=self_source_unavailable`).
- **`services/tool_router.py`:**
  - `target=self|external` и `search_terms` валидируются/пробрасываются; явный `target=self` резолвит каноническую identity сервера (local snapshot first) и не уходит во внешний поиск; `target=external` не подменяется self; результат содержит `source_target`, `repo_resolution`, `repo_identity` для self;
  - reuse pointer хранит `target`, `query`, `search_terms`, `source_target`, `repo_resolution`, `repo_identity`; `_source_pointer_matches` сверяет target/query/search_terms (нормализованные), поэтому другая формулировка/термины даёт свежий поиск, а не прежний файл;
  - reuse payload возвращает те же metadata-поля (`source_target`, `repo_resolution`, `repo_identity` для self, `search_terms`), без утечек путей хоста/секретов.
- **`services/tool_schemas.py`:** схема `read_source_code` с `target` enum и `search_terms` array; описание требует не угадывать path, не выдавать чужой repo за свой, использовать query+search_terms.
- **`services/direct_l1.py` + `services/chat_prompts.py`:** `diagnostic_research` поддерживает необязательные `query`, `search_terms`, `repo`, `path`, `ref`, `url`; L1 направляет модель выбирать target/source_code/поисковые ориентиры по смыслу.
- **`services/direct_execution.py`:** детерминированный source-step передаёт модельные target/query/search_terms и внешние координаты; без extra tool-call циклов.
- **`services/capability_registry.py`:** inputs capability `target`, `search_terms`.
- **`tests/test_shop_universal_self_code_read_01.py`:** 25 детерминированных тестов, включая B1 mixed uppercase/CamelCase/hyphen/search_terms, literal priority, underscore precision и B2 reuse metadata/query/terms scoping self+external.

## Проверки

- **Targeted pytest:** `692 passed, 2 warnings` — `checks/pytest-targeted-final.log` (25 тестов нового файла + source_reader/source reuse/tool schema/prompt audit/capability/direct_l1/free tasks/selfdiag/related).
- **Compileall:** `rc=0` — `checks/compileall-status.txt`.
- **Prompt audit:** пин `398 files / 95 candidates / 93 closed / 2 allowlist / 0 outside` не менялся; `test_evol018_prompt_audit.py` + `test_prompt_migrations.py` PASS (52 passed).
- **Base-identical failures:** 14 узлов (`test_direct_l1_l1d_contract.py` 2, `test_smart_corrective_input.py` 12) одинаково на base и кандидате — `checks/pytest-known-base-failures-{base,candidate}.log`; отдельный `TestChatLock` timeout — `checks/pytest-lock-timeout-{base,candidate}.log` (1+1 failed).

## Real-model изолированная проверка (виртуальный Telegram)

- **Итог на exact candidate `f953ffcbe...`:** `main-run.json` — **6/7 PASS** (`source_own_moderation_en_natural`: инструмент прочитал `services/shop_moderation_intent.py` `status=ok/verified=true`, но стохастически пустой финальный ответ → 2 oracle check FAIL сохранены). Неизменный retry этого кейса `retry-moderation.json` — **1/1 PASS**; композиция **7/7 PASS** (`acceptance-summary.json`, `hash_binding_mismatches=[]`: `candidate.file_sha256` в main-run совпадает с identity/current files, включая test и script).
- Сценарии (естественный вход, без подсказок об инструментах; внешний Telegram симулирован, продукт реальный):
  1. **F1 исходная фраза** → `read_source_code(target=self)` читает локальный снимок `services/image_context_memory.py` (`ok`, `verified=true`, `provider=local_snapshot`), ответ по реальным символам/поведению файла; без aiogram/FSM-подмены.
  2. **Mixed literal + natural SQLite (B1)** «Бот, посмотри в своём коде: как устроена работа с SQLite?» → probes `['SQLite']`, terms включают `sqlite/sqlite3/aiosqlite/database...`, найден `services/database.py` (`ok`, `verified=true`), ответ называет `DatabaseService` и реальное устройство SQLite-слоя.
  3. **Планировщик/очередь** → `services/task_supervisor.py`, ответ по реальным символам/поведению.
  4. **Модерация (EN)** → `services/shop_moderation_intent.py`; retry PASS с реальным ответом.
  5. **Медиа (EN)** → `services/media_artifacts.py`, ответ по реальным `asset_id`/`media_artifacts`/`file_id`.
  6. **Named-symbol regression** `save_smart_message` → `services/database.py`, `verified=true`, реальный snippet; underscore `search_terms` не размылись.
  7. **External repo regression** → `target=external`, `repo=aiogram/aiogram`, `path=aiogram/fsm/storage/memory.py`, `ref=5071b9...`, `provider=github`, `verified=true`; self не подменяется.
- **Сохранённые неудачные/промежуточные попытки (честно):** `attempts/out-final2-35e3eed47.json` (5/7: named-symbol over-split fallback + GitHub 403), `out-final3-f953ffcbe.json` (6/7: external GitHub shared egress 403 rate_limit), `out-ext-retry4-f953ffcbe.json` (external provider-limit retry fail), плюс более ранние попытки previous candidate/iterations (`out-main-2107257d4.json`, `out-f1*`, `out-main2-04dcd7428.json`, `out-retry3-04dcd7428.json`, `logs/main-aborted.log`). Внешний GitHub regression зависит от общего unauth rate limit egress; финальный прогон `main-run.json` external PASS.
- **Nonblocking packaging:** оригинальные F1-выдержки сохранены с provenance в `reference/shop-universal-accept-01-f1-excerpt.json` и `reference/shop-universal-accept-01-f1-readme-excerpt.md` (source branch `evidence/shop-universal-accept-01`, commit `72e6812b48dfff98608e18bf0f0bfbeab3000885`). Raw LLM request messages harness не сохраняет (только response content/meta и tool calls); отмечено в identity gaps. Live Telegram для этого изменения не требовался; production deploy/version/workflow не выполнялись.

## Файлы evidence

- `identity.json` — candidate/tree/base, hashes, model, checks, attempts, reference, gaps; `hash_binding_mismatches=[]`.
- `checks/` — targeted pytest, compileall, prompt audit, base-identical ссылки.
- `real-model/main-run.json`, `retry-moderation.json`, `acceptance-summary.json`, `runs-final4/`, `runs-mod-retry/`, `attempts/`, `logs/`.
- `reference/` — минимальные F1-выдержки исходной приёмки с provenance.
- `scripts/run_model_self_code.py`, `commands.txt`, `SHA256SUMS`.
