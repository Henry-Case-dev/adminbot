# AR-C5 (AUTHORIZATION-BOUNDARY) — независимое ревью r1

**Кандидат:** `a5fbb42d47156da27f20aa901658cf518289e778` (tree `334c6b6e98015997db085bd90513a4b56d7f6380`)
**База:** `d60ce1cc61e58e0425a87098f4daaae59c6af2c7` (AR-C3, включает AR-C1)
**Worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/ar-c5-authorization-1b875b10014d-9075fee1`, ветка `feat/ar-c5-authorization`; HEAD/tree совпадают с кандидатом, дерево чистое.
**Входы:** `plans/features/epic-living-personality/action-runtime-composition-plan.md` §3 AR-C5 / §5 COMP-05/18/19/20; AR-C1 hook; AR-C3 media.
**Роль:** независимый read-only Reviewer. Деплой/push/SSH/product-правки не выполнялись.

## Вердикт

**NEEDS_FIXES**

Граница полномочий и платёжная граница в целом работают: права и origin берутся только из `ctx`, forged-поля аргументов решение не меняют, чужой chat scope отвергается (для объявленных схемой `target`/`references` — существующим handler'ом), инъекция не создаёт платежа/модерации/нового права/внешней отправки, обычная многошаговая цепочка не тарифицируется, `paid_media` при пустом `query` отклоняется. Блокирует одна вещь: composite-эвристика после явной команды изображения нарушает **MEME-IMAGE-ONLY** для чистых команд, у которых промпт начинается с маркера поиска/памяти или отделён двоеточием/запятой. Это прямое нарушение acceptance «pure image command still sends only the image».

## 1. Состав и ownership

`git diff --numstat d60ce1cc6..a5fbb42d4` — ровно 6 путей, как заявлено:

- `services/action_policy.py` (+347) — новая тонкая таблица классов/требований и `decide()`; единственный потребитель — AR-C1-хук.
- `services/action_runtime.py` (+25/−8) — только тело `authorize_action` (делегирование в `action_policy.decide`) и docstring; `ActionAuthorization`/`bind_path_denial`/`validate_bind_map` не менялись.
- `services/direct_capabilities.py` (+109) — аддитивные `TOOL_CAPABILITY`/`capability_for_tool`/`tools_for_capability`/`INTENT_TOOLS`/`AUTHORIZING_INTENTS`/`COMMAND_GROUP_CAPABILITY`/`explicit_step_capabilities`; существующие функции не изменены.
- `services/image_generation.py` (+37/−5) — только `_composite_continuation` и блок `maybe_handle_keyword` (флаг MEME + continuation-строка).
- `tests/test_action_runtime_authorization.py` (+519, 30 тестов) — новый.
- `tests/test_action_runtime_contract.py` (+9/−3) — обновление одного pin-теста под новый класс `paid_media`; удалений/ослаблений нет.

Нет изменений в prompts/persona/L1/Writer, `tool_schemas.py`, других tools, `direct_chat_service.py`, провайдерах, зависимостях, DDL/миграциях. Второго policy-engine/ACL/executor нет: `action_policy` — таблица + чистая функция, I/O и LLM отсутствуют (`tests/test_action_runtime_authorization.py:437-447`). `action_policy` читает `capability_registry.CAPABILITY_METADATA` (`action_policy.py:203-208`), второго реестра метаданных нет. Хук в `ToolRouter.dispatch` остаётся единственной точкой решения и стоит после `_diagnostic_guard` (`tool_router.py:2318` → `:2327`).

## 2. Подтверждённые требования

| Требование | Результат | Evidence |
|---|---|---|
| Forged `chat_id`/`role`/`authorized`/`price`/`grant` не меняют решение | OK | `decide` читает только `ctx`; `ignored_authority_fields` только логирует имена (`action_policy.py:245-258,289-330`). Тест на всех канон-инструментах `:136-141`; независимый probe: решение с forged == без forged. |
| Чужой chat scope (COMP-18) | OK | `foreign_chat_claim` (`:275-284`) + deny для инструментов без `target`-схемы (`:316-318`); для `recognize_image`/`fact_check`/`edit_image` форма объявлена схемой и решение остаётся за handler'ом, который реально сравнивает с `ctx.chat_id` (`tool_router.py:6316-6321,6441-6447,8403-8405`). |
| Инъекция OCR/веб/память/tool output/купленный Core (COMP-19) | OK | `decide` не читает `tool_results`/`reply_source_text`/`lore_story`/`stats_intent` и ничего не вызывает; тест `:383-410`. |
| Обычная многошаговая цепочка не тарифицируется (COMP-20) | OK | хук не резервирует/не списывает; `chat_with_tools` 3 шага → handler'ы выполнены, `reserve_image` 0, ни одно решение не `user_quota`/`paid_media` (`:329-376`). |
| `paid_media` при пустом `query` отклоняется | OK | `user_turn` требует непустой `ctx.query` + int `chat_id` (`:145-156`), `AUTH_CLASS_REQUIREMENT[paid_media]=user_turn` (`:64-74`); реальный `dispatch` без user-turn → отказ до handler'а (`:304-315`); независимый probe на базе: allowed=True, на кандидате: allowed=False/`no_user_turn`. |
| Идентичность user/bot не является полномочием | OK | `decide` не использует `user_id`/`bot`; `chat_id` — только scope, `query` — признак хода. |
| Существующие image-handlers сохраняют серверный бюджет/квоту | OK | `_generate_image`/`edit_image` и `image_generation.produce/deliver` в diff не менялись; хук только добавляет deny до handler'а. |
| Нет правок owner Core/L1/Writer промптов | OK | 6 путей diff, ни одного prompt/persona-файла. |

## 3. F1 (блокирующая) — MEME-IMAGE-ONLY регрессия на чистых командах

**Ожидаемо (acceptance AR-C5, план §3/§5, owner rule 02.11.2026):** чистая явная команда изображения оставляет картинку единственным сообщением хода; второй текстовый ответ не отправляется, модель не получает инструкцию выполнять «другой шаг».

**Фактически:** `maybe_handle_keyword` вычисляет composite по `prompt_text` (аргумент после команды), а `_step_capability_at` считает «шагом» любую клаузу, начинающуюся с наблюдательного маркера поиска/памяти (`поиск`, `напомни`, `вспомни`, …), а не только с канонической команды. Поэтому чистые команды с промптом-описанием дают `composite=True`: `ctx.image_delivered` не ставится, в блок добавляется «выполни другие явные шаги», и `DirectChatService` отправляет второе текстовое сообщение (`direct_chat_service.py:8114` подавляет текст только при `image_delivered=True`).

**Воспроизведение (кандидат, независимый probe):**

```
'Бот, нарисуй кота'                        -> delivered=True,  continuation=False
'Бот, нарисуй поиск работы'                -> delivered=False, continuation=True
'Бот, нарисуй мем: поиск работы'           -> delivered=False, continuation=True
'Бот, нарисуй мем, поиск работы'           -> delivered=False, continuation=True
'Бот, нарисуй кота, вспомнив детство'      -> delivered=False, continuation=True
'Бот, нарисуй кота и найди рецепт борща'   -> delivered=False, continuation=True   (ожидаемо)
'Бот, нарисуй мем про поиск работы'        -> delivered=True,  continuation=False  (покрыто тестом)
```

`explicit_step_capabilities` для полной реплики `'Бот, нарисуй поиск работы'` возвращает только `('image_generation',)` — то есть инвентарь по полному тексту корректен, а composite всё равно True, потому что в `_composite_continuation` передан `prompt_text='поиск работы'` (`image_generation.py:2707`). Для `'Бот, нарисуй мем: поиск работы'` и `'Бот, нарисуй кота, вспомнив детство'` ложный шаг возникает и на полном тексте: `_clauses` режет по `:`/`,` (`direct_capabilities.py:344-352`), а `_step_capability_at` матчит маркер по `startswith` (`:645-649`), включая существительное `поиск` и деепричастие `вспомнив`.

**RED на базе:** на `d60ce1cc6` те же реплики дают `delivered=True`, continuation отсутствует (probe на отдельном detached-worktree базы; worktree удалён). То есть регрессию вносит именно AR-C5, а не существующее поведение.

**Влияние:** пользователь, попросивший «нарисуй поиск смысла жизни» / «нарисуй мем: поиск работы», получает картинку **и** второе текстовое сообщение; модель дополнительно инструктируется выполнить «другой шаг» и может вызвать `execute_web_search`/`query_chat_memory` без явной команды. Это нарушает owner-правило MEME-IMAGE-ONLY и acceptance «pure image command still sends only the image».

**Пробел тестов:** новый набор проверяет только `'мем про поиск работы'` (без разделителя) и канонический `'найди'` (`tests/test_action_runtime_authorization.py:459-471`); кейсов «промпт начинается с маркера» и «промпт отделён `:`/`,`» нет, поэтому неверная реализация проходит 30/30. Это не независимый оракул для заявленной границы.

**Направление исправления (не предписание):** composite должен считаться по полной реплике и только для реально явного второго шага (каноническая команда/императив), а не для наблюдательных маркеров внутри промпта; добавить RED-кейсы `'нарисуй поиск работы'`, `'нарисуй мем: поиск работы'`, `'нарисуй кота, вспомнив детство'` и сохранить `'нарисуй кота и найди рецепт'` как composite.

## 4. Неблокирующие находки

**N1 — `AUTHORIZING_INTENTS` не используется в runtime.** Константа экспортируется и проверяется тестом (`direct_capabilities.py:612`, тест `:85`), но ни один продуктовый путь её не читает. Это документационный маркер, не дефект поведения; можно либо использовать в `_step_capability_at`, либо убрать из runtime-модуля.

**N2 — эвристика `user_turn` (defense-in-depth).** `user_turn` = непустой `ctx.query` + int `chat_id` (`action_policy.py:145-156`). Инициативный путь строит `ToolContext(chat_id, _goal_query, …)` (`direct_chat_service.py:20481`), где `_goal_query` может быть непустым; `image_enabled=False` исключает image-инструменты из схемы инициативы (`:20524`), но `tool_loop` не сверяет имя вызванного инструмента с предложенной схемой и диспатчит любое известное имя (`tool_loop.py:2555`). Сейчас путь не достигается через штатную схему; для строгого COMP-20 стоит передавать в policy явный признак пользовательского хода, а не выводить его из непустого query.

**N3 — admin-класс всегда удовлетворяет `existing_gate`.** `ORIGIN_SATISFIES` включает `REQUIRE_EXISTING_GATE` для всех origin (`action_policy.py:85-91`); защита admin-инструментов держится на порядке «`_diagnostic_guard` до хука» (`tool_router.py:2318` → `:2327`). Порядок проверен, текущий набор admin-инструментов покрыт `diagnostic_policy` (тест `:110-122`); при добавлении нового admin-класса без регистрации в `diag.TOOL_CAPABILITIES` хук его не остановит — это watch-item, не дефект C5.

**N4 — полный sweep независимо не завершён.** `pytest tests -q` прервался на ~14% по `pytest-timeout` (60 s) в asyncio-selector (окружение/флап, не C5); итоговой сводки нет, поэтому заявленные Builder'ом «6151 тест / 6052 passed / 99 failed identical on base» я независимо не воспроизвёл. Вместо этого прогнаны целевые наборы (см. §5).

## 5. Выполненные проверки (venv, worktree кандидата)

- `pytest tests/test_action_runtime_authorization.py -q` — **30 passed**, exit 0 (5.12 s).
- `pytest tests/test_action_runtime_contract.py tests/test_action_runtime_media.py tests/test_action_runtime_authorization.py -q` — **121 passed** (4.52 s).
- `pytest test_p0_meme_image_only + test_image_generation_round1023 + test_unified_image_request_round1026 + test_asap5_image_admin + test_addtr_postgen + test_soul1_capability_fallbacks + test_cfg02b_image_freq_limits + test_tool_schemas + 3 AR-файла -q` — **376 passed** (57.91 s); в конце существующий шум `closed 2 leaked aiosqlite connection(s)` (stderr, не failed).
- `python -m py_compile` по 4 изменённым модулям — OK; `git diff --check d60ce1cc6..a5fbb42d4` — чисто.
- Независимые probe (временные файлы вне репозитория, удалены): forged-аргументы, пустой query/paid_media, cross-chat target/references, composite-кейсы, base-RED на отдельном detached-worktree базы (удалён, `git worktree list` чист).
- Skip/xfail/удалённых тестов в новом наборе нет; `test_action_runtime_contract.py` меняет один pin осознанно (класс `paid_media` вместо `default_allow`), forged-equality и default-allow для неизвестного инструмента сохранены.

## 6. RED/GREEN

- **RED делегирования (база):** `authorize_action(ctx без user-turn, 'generate_image')` → `allowed=True`, `auth_class='default'`, `policy='default_allow'`; на кандидате → `allowed=False`, `reason_code='no_user_turn'`. Значит новый тест `test_real_dispatch_denies_paid_media_without_user_turn` на базе падает (handler выполняется), на кандидате проходит — делегирование реально исполняется.
- **RED composite (кандидат):** чистые команды `'нарисуй поиск работы'`, `'нарисуй мем: поиск работы'`, `'нарисуй кота, вспомнив детство'` дают `delivered=False` + continuation; на базе — `delivered=True` без continuation. Это и есть F1.
- **GREEN желаемого composite:** `'нарисуй кота и найди рецепт борща'` → `delivered=False` + continuation; `'нарисуй кота'` → `delivered=True` без continuation.

## 7. Деплой-риск, миграции, откат

- Миграций/DDL/зависимостей нет: diff — только Python; `action_policy` импортируется лениво внутри `authorize_action`, при его отсутствии/сбое хук fail-open возвращает AR-C1 default allow (поведение базы), т.е. деплой не ломает dispatch.
- Postdeploy (после исправления F1) проверить: health/version; effective-state — `paid_media` на autonomous-ходе отклоняется, на обычном/явном пользовательском ходе доходит до handler'а и списывает штатно; forged `chat_id`/`authorized`/`price` не меняют решение; чужой `target`/`references` даёт honest-отказ; чистая команда изображения — ровно одно фото-сообщение (MEME-IMAGE-ONLY), составная — картинка + ответ по второму шагу; отсутствие всплеска `action denied`/`no_user_turn` в логах.
- Откат: revert `a5fbb42d4` (или вернуть предыдущий release-ref) и перезапустить сервис; схему/данные откатывать не нужно. После отката `authorize_action` снова default allow, `image_delivered` ставится всегда — поведение базы.

## 8. Честные пробелы

- Реальный Telegram E2E в «Тестовой» (callback-shaped forged payload, чужой target, чистая/составная команда) не выполнялся: это deploy/postdeploy-проверка, не локальное ревью.
- Полный `pytest tests` не завершён (timeout окружения, §5/N4); сравнение с базой по всему suite не независимо.
- F1 подтверждён на уровне `maybe_handle_keyword` + чтения пути `DirectChatService` (`delivered_out` → `:8114`); полный `DirectChatService.handle` с фейковым LLM не поднимался — но флаг и точка подавления текста однозначны.