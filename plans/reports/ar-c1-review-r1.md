# AR-C1 (ACTION-CONTRACT) — independent review r1

**Кандидат:** `728bba786c06cd22ba1d2f53e1be87f769e9b688` (tree `36afb9225175517e593605e9341fcbce2d32dac3`)
**База:** `a5874553935e975c76f393679990b4037a587c32` (LP-12-C product + F1)
**Worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/ar-c1-action-contract-906db07850cf-5eb63bf9`, ветка `feat/ar-c1-action-contract`, дерево чистое.
**Входные документы:** `plans/features/epic-living-personality/action-runtime-composition-plan.md` (§2.4, §3 AR-C1, §8), `plans/owner_inputs/2026-11-30-action-runtime-composition.md`.
**Роль:** независимый read-only Reviewer. Деплой/SSH/push/product-правки не выполнялись.

## Вердикт

**APPROVED_FOR_RELEASE_PREPARATION**

Блокирующих дефектов не найдено. Слайс аддитивен, behavior-preserving (default allow), контракт соответствует плану AR-C1. Найденные замечания — неблокирующие, с областью действия в будущих слайсах AR-C2/C3/C5.

## Проверенная композиция

`git diff --name-only a5874553..HEAD` — ровно 6 путей:

- `services/action_runtime.py` (+479, новый)
- `services/capability_registry.py` (+139)
- `services/tool_result.py` (+11/-2 комментария)
- `services/tool_router.py` (+34)
- `tests/test_action_runtime_contract.py` (+637, новый)
- `tests/test_tool_schemas.py` (+26)

Не изменены: `services/tool_loop.py`, схемы/канон `services/tool_schemas.py` (только тест), image-handlers/`image_generation.py`, `direct_chat_service.py`, prompts, `web/`, прочие capabilities. `git diff --check` — exit 0. `python -m compileall` по 6 файлам — exit 0.

AST `services/action_runtime.py`: импорты `__future__, base64, dataclasses, json, re, time, typing` — нет shell/SQL/HTTP/network/asyncio; нет I/O, нет глобального состояния.

## Контракт: независимые результаты

| Проверка | Результат | Evidence |
|---|---|---|
| 6 видов refs round-trip (dict + opaque token) | OK, включая `DeliveryReceipt.tg_message_id/delivered_at` | `action_runtime.py:163-186`, тест `test_ref_dict_and_token_round_trip_for_all_kinds` |
| cross-chat / foreign-producer / expired → `ref_out_of_scope` | OK (код + тесты + мой probe) | `action_runtime.py:188-227` |
| malformed id/rev/expires → `invalid_dependency` | OK | там же |
| wrong kind → `type_mismatch` (в т.ч. non-TypedRef объект) | OK | там же |
| scope обязателен для message/media/artifact/delivery, но не для user/evidence | OK | `SCOPED_REF_KINDS`, `action_runtime.py:38-43` |
| deny-list: auth/scope/price/system-role/chat-id, camelCase, indexed (`target[0].chat_id`, `Target.ChatId`) | OK для перечисленных семейств; allow-list обычных путей OK | `action_runtime.py:354-413`, табличный тест `test_action_runtime_contract.py:254-311` |
| `LEGACY_ENVELOPE_KEYS` байт-неизменны (12 ключей) | OK, diff только в `CANONICAL_ENVELOPE_KEYS` | `tool_result.py:104`, `:114` |
| новые ключи additive и **не** эмитятся (`make_envelope` не менялся) | OK: `set(env) == CANONICAL - {typed_outputs,artifact_refs,delivery_refs,provenance}` | `tool_result.py` diff без хунков в `make_envelope`; тест `:333` |
| OFF-паритет / скрытого флага нет | OK: единственный режим default allow | `action_runtime.py:454-461` |
| no new dependency/network/limit | OK | AST + diff |

## Dispatch hook

- Ровно один вызов `authorize_action` перед handler'ом: `tool_router.py:2321-2336` (второй `decision` на `:2433` — это существующий `_diagnostic_output`, третий на `:6502` — callbacks, к AR-C1 не относятся).
- Неизвестный инструмент отсекается **до** хука (`tool_router.py:2311-2314`) — поведение и тест совпадают.
- `authorize_action` игнорирует `arguments`, читает только `ctx` (фактически ничего не читает и возвращает allow), не мутирует аргументы, синхронна, без I/O.
- Fail-open `except Exception` вокруг хука; deny-ветка недостижима в AR-C1.
- Независимый sweep (мой probe, реальный `authorize_action`, без его подмены): все **19** канонических инструментов дошли до handler'а ровно один раз (`handled=19, unique=19`), вывод не изменён, `arguments` не мутированы; handler с `RuntimeError` вызван один раз, ошибка обработана существующим `try/except` dispatch (`tool_router.py:2338-2345`).
- `take_signal`/`set_signal` не тронуты; `tool_loop.py` не изменён. Слот `ctx.action_runtime_outputs` ленивый, per-instance; `ToolContext` создаётся на ход (`direct_chat_service.py:7095,16326,20481`, `factcheck_service.py:3987`), `vars(ctx)`/`__dict__` нигде не сериализуются — кросс-чатового переноса нет (проверено: publish в ctx₁ не виден в ctx₂, take one-shot).

## Capability metadata

- `CAPABILITY_METADATA` (`capability_registry.py:978`) содержит только реальные id, у которых есть ветка в `resolve` (19 записей; `_DEFAULT_VIEW_IDS` + source_read/source_code/deep_diagnostics/statistics/health покрыты). Новых capability id и проб нет.
- `_with_metadata` (`:1058`) вызывается после построения состояния (`:1186`) и меняет только 5 аддитивных полей; `status/reason_code/detail` не трогаются. Проверено: `statistics` остаётся `unsupported/no_tool`, `image_generation` — `disabled/module_disabled`, unknown — без метаданных.
- `ready` не выводится из наличия ключа: тесты с `keys.image_api_key=""` → `not_configured/key_absent`, с выключенным модулем → `disabled`; для `web_search` — `not_configured` без ключей и `ready` с ключом.
- `as_dict()` всегда добавляет 5 ключей (`:160-171`) — аддитивный read-model для `capability_view`/inspector. Потребители (`settings_view` выбирает конкретные ключи, `runtime_probes` — диагностика) не ломаются; на диалоговое поведение не влияет.

## Тесты (локально, venv проекта, `PYTHONPATH=.`)

- `pytest tests/test_action_runtime_contract.py tests/test_tool_schemas.py -q` → **89 passed**
- Набор 147 (`...contract.py toolschemas caps_tool_results mca11_tool_result`) → **147 passed**
- Набор 158 (`...contract.py toolschemas caps_tool_results tool_router`) → **158 passed**
- Набор 233 (`...contract.py toolschemas caps_tool_results mca11_tool_result tool_router soul1_capability_intent mod_acl_ux_m2_capability_state`) → **233 passed**
- Объединение 10 профильных файлов (включая `soul1_capability_registry/fallbacks`, `mod_acl_ux_m2_runtime_edges`) → **321 passed**
- Диагностический кластер (`diagnostic_probes`, `diagnostic_settings_adapter`, `self_diag_golden`, `self_diag_samples`, `mca15_chat_statistics`, `agentic_ai`, `checkup_contract`) → **299 passed, 3 failed** (см. F-6, baseline).
- В новом файле нет `skip`/`xfail`; тесты не удалялись (`git diff tests/` не содержит удалённых строк). Оракулы поведенческие: deny-тест доказывает, что handler не вызывается; sweep доказывает один вызов хука на инструмент; envelope-тест ловит и удаление legacy-ключа, и преждевременную эмиссию новых.

## Неблокирующие замечания

**F-1. Deny-list неполон по вариантам имён (hardening).**
Expected: отклонять все auth/scope/price/chat-id пути. Actual (probe): `bind_path_denial` пропускает `amount_total`, `stars_count`, `chat.id`, `target.chat.id`, `price-stars`, `userAuth` (`action_runtime.py:354-413`). Impact: в AR-C1 `validate_bind_map` не вызывается product-кодом, поэтому поведение/безопасность не затронуты; AR-C2/C5 должны расширить matcher (суффиксы/nested) и не полагаться на него как на единственный барьер.

**F-2. Ref-токены не подписаны (security note).**
Expected: opaque-токен не даёт менять trust-поля. Actual: base64(json) без целостности; подделанный `chat_scope=-100999` декодируется и проходит `validate_ref(chat_id=-100999)` (`action_runtime.py:163-186,188-227`). Impact: сегодня нет потребителя и токены не принимаются от модели; C2/C5 обязаны оставлять их серверными либо добавить HMAC при пересечении trust-boundary.

**F-3. `origin`/`sha256` переносятся, но не валидируются.**
Expected (по чек-листу ревью): валидация полей ref. Actual: `validate_ref` проверяет kind/ref_id/expected_kind/revision/chat_scope/producer/expires_at; `origin` — свободный текст, `sha256` — любая строка ≤128. Impact: AR-C1 не использует; C3 должен валидировать `sha256` перед проверкой целостности артефакта.

**F-4. Дублирующий канал выходов.**
`ToolContext.step_outputs` (`tool_router.py:2230-2239`) копируется, но нигде не читается; фактический слот — ленивый `ctx.action_runtime_outputs` (`action_runtime.py:305-351`). `publish_outputs` перезаписывает тот же step_id; `dispatch` очищает только `tool_result`-сигнал, не AR-слот. Impact: пока нет публикаций — нулевой; C2 должен зафиксировать take/clear-семантику и уникальность step_id (или использовать `step_outputs`).

**F-5. `as_dict()` всегда эмитит 5 новых ключей, в т.ч. для unknown-состояний** (`capability_registry.py:160-171`). Это аддитивный read-model (R17-safe); проверенные потребители устойчивы, диалог не меняется. Отметить для C6: inspector получит новые поля.

**F-6. Baseline-падение, не связанное с AR-C1.**
`tests/test_checkup_contract.py::TestB1PromptTelemetry` — 3 failed: `_FakeLLM.generate() got an unexpected keyword argument 'role'` (`services/checkup_service.py:770` через `model_slots.task_call_kwargs`). `git diff --stat base..HEAD` для `services/checkup_service.py` и `tests/test_checkup_contract.py` пуст — файлы не менялись, падение воспроизводимо на базе; к AR-C1 отношения не имеет.

## Честные пробелы

- Полный прогон всего репозитория не выполнялся; прогнаны 321 профильный тест + 302 диагностических + заявленные наборы (89/147/158/233), все профильные зелёные.
- UI не менялся: Playwright/Browser Use не применимы (нет визуальных изменений); inspector-эффект F-5 проверен кодом и тестами потребителей, не браузером.
- Модуль 479 строк оценён чтением кода, AST и поведенческими probe; исчерпывающий фаззинг всех unicode-вариантов bind-путей не выполнялся.
- Релиз 2.58.285 — отдельный; данный review покрывает только AR-C1 candidate `728bba786`.

## Заключение

Кандидат `728bba786c06cd22ba1d2f53e1be87f769e9b688` готов к сборке релиза: контракт типизированных действий аддитивен, канон 19 инструментов неизменен, dispatch behavior-preserving, capability-метаданные не влияют на статусы, тесты честные и зелёные. Блокирующих находок нет; F-1..F-6 передаются как неблокирующие замечания и вход для AR-C2/C3/C5/C6.