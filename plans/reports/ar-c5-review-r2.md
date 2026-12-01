# AR-C5 F1 corrective — focused re-review r2

**Кандидат:** `f285cea97d9b5dc5a179877e7e7dc5be896e4fff` (tree `683f2cc0666b47d7af881020e7f5113162fe92bc`)
**Предыдущий кандидат:** `a5fbb42d47156da27f20aa901658cf518289e778` (r1 NEEDS_FIXES, F1)
**База:** `d60ce1cc61e58e0425a87098f4daaae59c6af2c7`
**Worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/ar-c5-authorization-1b875b10014d-9075fee1`, ветка `feat/ar-c5-authorization`; HEAD/tree совпадают, дерево чистое.
**Входы:** `plans/reports/ar-c5-review-r1.md` F1; план §3 AR-C5/§5 COMP-05/18/19/20.
**Роль:** независимый read-only Reviewer. Деплой/push/SSH/product-правки не выполнялись.

## Вердикт

**APPROVED_FOR_RELEASE_PREPARATION**

F1 закрыт: чистые команды изображения снова оставляют картинку единственным сообщением хода (`image_delivered=True`, continuation отсутствует), а реальный явный второй шаг (каноническая команда реестра / явная форма фактчека) сохраняется. RED предыдущего кандидата воспроизведён, новый профиль зелёный. Остались только неблокирующие смысловые края (N5/N6).

## 1. Scope исправления

`git diff --stat a5fbb42d4..f285cea97` — ровно 3 файла, как заявлено:

- `services/direct_capabilities.py` (+49/−19) — `_step_capability_at` больше не повышает наблюдательные маркеры (`поиск`, `вспомнив`, …) до шага; шагом считаются только `command_registry` группы, `BARE_COMMANDS` (таблица `BARE_COMMAND_CAPABILITY`) и существующая явная форма `is_explicit_factcheck_request`; в `explicit_step_capabilities` первый фрагмент команды-картинки не считается шагом.
- `services/image_generation.py` (+9/−6) — `_composite_continuation` получает ПОЛНУЮ реплику `query`, а не `prompt_text`.
- `tests/test_action_runtime_authorization.py` (+67/−12) — параметризованные pure/composite кейсы, пин `BARE_COMMAND_CAPABILITY == BARE_COMMANDS`, проверка `send.await_count == 1`.

`action_policy.py`/`action_runtime.py` не менялись (`git diff --stat a5fbb42d4..f285cea97 -- services/action_policy.py services/action_runtime.py` пуст). От базы — те же 6 путей. Новых regex-семейств, промптов, инструментов, зависимостей и DDL нет.

## 2. F1: pure vs composite (независимый probe)

`maybe_handle_keyword` на кандидате (мок `generate_and_send`):

| Реплика | `image_delivered` | continuation |
|---|---|---|
| `Бот, нарисуй кота` | True | нет |
| `Бот, нарисуй поиск работы` | True | нет |
| `Бот, нарисуй мем: поиск работы` | True | нет |
| `Бот, нарисуй мем, поиск работы` | True | нет |
| `Бот, нарисуй кота, вспомнив детство` | True | нет |
| `Бот, нарисуй мем про поиск работы` | True | нет |
| `Бот, нарисуй кота, который ищет смысл жизни` | True | нет |
| `Бот, нарисуй кота и собаку` | True | нет |
| `Бот, нарисуй кота и найди рецепт борща` | False | да |
| `Бот, нарисуй кота и загугли рецепт` | False | да |
| `Бот, нарисуй кота. Потом проверь факт что коты спят` | False | да |
| `Бот, нарисуй кота, и фактчек` | False | да |
| `Бот, нарисуй кота и чекап` | False | да |
| `Бот, нарисуй кота и скачай видео` | False | да |
| `Бот, нарисуй кота, а потом найди рецепт` | False | да |
| `Бот, нарисуй кота, затем проверь факт что коты спят` | False | да |
| `Бот, нарисуй кота и проверь факт что коты спят` | False | да |

`DirectChatService._image_delivered_this_turn` — реальная точка подавления текста (`direct_chat_service.py:8114`) — возвращает True для pure и False для composite; тесты проверяют оба направления. Для composite `ctx.image_delivered=False`, поэтому второй ответ по явному шагу не отбрасывается.

**RED предыдущего кандидата (detached worktree `a5fbb42d4`, удалён):** `нарисуй поиск работы`, `нарисуй мем: поиск работы`, `нарисуй кота, вспомнив детство` дали `delivered=False`/continuation; `нарисуй кота` — `True`/нет. На `f285cea97` первые три — `True`/нет. RED/GREEN воспроизведён.

## 3. Нет over-suppression и нет нового повышения маркеров

- Наблюдательные маркеры поиска/памяти больше не создают шаг (`поиск`, `вспомнив`, `напомни`); это соответствует P1 semantic-routing §7 и закрывает F1.
- Реальные двери шаг создают: `найди`/`загугли` (search), `скачай` (download), `чекап` (bare health), `фактчек` (bare fact_check), `проверь факт` / `правда ли` (явная форма фактчека). Канонический `найди` после запятой/точки/союза продолжения детектируется.
- `BARE_COMMAND_CAPABILITY` = `{"чекап": "health", "фактчек": "fact_check"}`; тест `test_bare_command_map_matches_the_registry` пинит точное совпадение ключей с `command_registry.BARE_COMMANDS` и принадлежность значений `CAPABILITY_TOOLS`. Дрейф таблицы будет красным; жёстко зашитых пользовательских фраз сверх реестра нет.

## 4. Тесты и проверки (venv, worktree кандидата)

- `pytest tests/test_action_runtime_authorization.py -q` — **40 passed** (3.59 s).
- `pytest test_p0_meme_image_only + test_image_generation_round1023 + test_unified_image_request_round1026 + test_asap5_image_admin + test_addtr_postgen + test_soul1_capability_fallbacks + test_cfg02b_image_freq_limits + test_tool_schemas + test_action_runtime_media + test_action_runtime_contract + test_action_runtime_authorization -q` — **386 passed** (28.01 s); в конце существующий шум `closed 2 leaked aiosqlite connection(s)` (stderr, не failed).
- `python -m py_compile` по 4 изменённым модулям — OK; `git diff --check d60ce1cc6..f285cea97` — чисто.
- Skip/xfail/удалённых проверок нет. Старые одиночные pure/composite тесты сохранены, а не удалены: pure-тест остался, composite заменён параметризованной версией на 4 кейса; добавлен `send.await_count == 1`. Ослабления нет.
- RED на `a5fbb42d4` воспроизведён отдельным probe (см. §2), временный worktree удалён, `git worktree list` чист.

## 5. Неблокирующие находки (N1–N4 не ухудшены)

**N1** — `AUTHORIZING_INTENTS` по-прежнему не используется в runtime (документационный маркер); не влияет на поведение.
**N2** — `user_turn` по-прежнему выводится из непустого `ctx.query` + int `chat_id`; инициативный путь строит `_goal_query`, но image-инструменты исключены из его схемы (`image_enabled=False`). Defense-in-depth, не дефект C5.
**N3** — admin-класс удовлетворяет `existing_gate` для всех origin, защита держится на порядке `_diagnostic_guard` → хук (проверено); watch-item при добавлении нового admin-инструмента.
**N4/N6** — полный `pytest tests` в этом окружении снова не завершался (в r1 прервался на pytest-timeout ~14%); заявленные Builder'ом 629/449 профили независимо не перепроверены целиком. Прогнаны целевые 386 тестов и 40 новых.

**N5 (смысловой край, не блокер):** явная форма фактчека внутри промпта после разделителя всё ещё считается шагом: `нарисуй мем: правда ли что коты спят` → `('image_generation','fact_check')`, `delivered=False`. Это существующая явная дверь `is_explicit_factcheck_request` (вопрос-форма «правда ли»), которую условие задачи прямо разрешает сохранять; трактовка «нарисуй мем + ответь на вопрос» допустима. Аналогично `и напомни…`/`и переведи…` больше не считаются шагом (нет канонической двери) — согласовано с P1; если владелец захочет эти шаги, нужна явная команда реестра. Рекомендация: при желании сузить composite для image-промпта — не повышать вопрос-форму фактчека внутри первого промпт-фрагмента, но это не требуется контрактом C5.

## 6. Деплой-риск, откат, пробелы

- Миграций/DDL/зависимостей нет; изменения только Python. `action_policy` по-прежнему импортируется лениво, хук fail-open к AR-C1 default allow.
- Postdeploy: health/version; pure image command → ровно одно фото-сообщение; composite (найди/загугли/фактчек/чекап/скачай) → картинка + ответ по шагу; forged-аргументы не меняют решение; `paid_media` на autonomous-ходе отклоняется.
- Откат: revert `f285cea97` (или вернуть предыдущий release-ref) и перезапуск; схему/данные не откатывать.
- Честные пробелы: полный suite не завершён (timeout окружения), реальный Telegram E2E в «Тестовой» — deploy/postdeploy-проверка, не локальное ревью.
---

## r3 (2026-12-02) — semantic composition rework

**Кандидат:** `3eb9ff4a3198899c64339543d2172ea09afe6ff3` (tree `661735bea082792d9898961d1dc13b493cdabffe`)
**Предыдущий:** `f285cea97d9b5dc5a179877e7e7dc5be896e4fff` (r2 APPROVED, затем отклонён владельцем 02.12.2026 за лексический механизм)
**База:** `d60ce1cc61e58e0425a87098f4daaae59c6af2c7`
**Worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/ar-c5-authorization-1b875b10014d-9075fee1`, ветка `feat/ar-c5-authorization`; HEAD/tree совпадают, дерево чистое.

### Вердикт

**APPROVED_FOR_RELEASE_PREPARATION**

Лексический механизм состава удалён полностью; замена — формулировочно-независимая семантическая инструкция в `<image_result>` и обычный путь L1/план → tool loop → Action Runtime. Фреймворк больше не глушит непустой смысловой ответ из-за доставленной картинки; одиночность сообщения на простой просьбе обеспечивает модель (пустой ответ по инструкции), что подтверждено тестами и RED на предыдущем кандидате. Блокирующих находок нет.

### 1. Лексика удалена, декларативные таблицы не участвуют

- Удалены `image_generation._composite_continuation`, `direct_capabilities.explicit_step_capabilities`/`_step_capability_at`/`_CONTINUATION_SPLIT_RE`/`BARE_COMMAND_CAPABILITY`. `grep` по всему worktree не находит ни одного использования (0 совпадений).
- `COMMAND_GROUP_CAPABILITY`, `INTENT_TOOLS`, `AUTHORIZING_INTENTS` остались только декларативными: `grep` находит их лишь в объявлении/`__all__` и в тесте; ни один продуктовый путь их не читает. `AUTHORIZING_INTENTS` по-прежнему не используется (N1).
- В `image_generation` нет импорта `direct_capabilities`/`command_registry`/`is_explicit_factcheck_request`; остаётся только существующая дверь явной команды `is_image_keyword`/`extract_prompt`, которую владелец прямо просил сохранить. Никаких новых regex/списков состава нет.
- `direct_chat_service` больше не содержит ветки `if _image_delivered_this_turn(...): <подавить текст> return`. `image_delivered` остаётся только наблюдаемым фактом: B2-тишина обработчиков ошибок, B1 «ход отвечен», B3 сброс CB. `grep` по `services/` подтверждает: иных потребителей нет.

### 2. Семантическая замена

- `maybe_handle_keyword` после успешной доставки ставит `ctx.image_delivered=True` и возвращает один и тот же блок для любой формулировки: изображение уже отправлено; если картинка исчерпывает просьбу — пустой ответ (молчание); иначе выполнить остальные задачи обычными инструментами и ответить только по ним, картинку не пересказывать.
- Тест `test_image_block_does_not_depend_on_wording` сравнивает блоки для трёх формулировок (чистая, с союзом, с контекстом) — они равны; `test_image_result_block_explains_composition_semantically` проверяет оба пути и отсутствие «явных шагов»/`чекап`/`фактчек` в блоке.
- Турн идёт обычным путём: pre-gate отправляет картинку (сохранённый direct path), затем L1/план → tool loop → `ToolRouter.dispatch`/Action Runtime. Нового executor/LLM-вызова/classifier/лимитов нет; `action_policy.py`/`action_runtime.py` в diff не менялись.

### 3. Поведение и B3

- Простая просьба + молчание модели → ровно одно сообщение: `test_pure_image_request_with_model_silence_sends_one_message` (реальный `DirectChatService`, `calls == ["photo"]`, `send_message.await_count == 0`), обновлённые `test_p0_meme_image_only`/`test_rlr_negative_matrix`.
- Сложная просьба без слова-команды («…и скажи, что в нём главное») → план объявляет `chat_memory`, `query_chat_memory` реально диспатчится, текст доставляется: `test_second_need_without_command_words_is_executed_and_answered` (`calls == ["photo","text"]`).
- Явная вторая команда → тот же путь: `test_explicit_second_command_composes_through_the_same_path` (`execute_web_search`, photo+text).
- Непустой ответ после картинки не глушится: `test_nonempty_semantic_answer_after_image_is_not_suppressed`.
- Ошибка после доставки картинки → второй фразы об ошибке нет: `test_image_delivered_then_llm_failure_adds_no_second_error` (`calls == ["photo"]`).
- B3: `on_success` перенесён в ветку «доставленный артефакт = ответ» (`direct_chat_service.py:8055-8064`); непустой успех по-прежнему вызывает `on_success` после отправки (`:8291-8294`); пути отказа вызывают `on_failure` (`:8337-8341`, `:8354-8355`), сброса на отказе нет. `_complete_resume_intent` вызывается и для пустого (`:8063`), и для непустого (`:8210`) ответа. Тест `test_f3_breaker_closes_after_image_only_turn` обновлён на молчание модели и проходит; залипания HALF_OPEN нет.

### 4. RED / тесты / проверки

- **RED на `f285cea97`:** новый `test_second_need_without_command_words_is_executed_and_answered`, скопированный в detached-worktree `f285`, падает ровно на `assert calls == ["photo","text"]` → `['photo']` (подавление текста); на `3eb9ff4a3` проходит. Worktree удалён.
- `pytest tests/test_action_runtime_authorization.py` — **34 passed**; `test_action_runtime_contract + test_action_runtime_media` — **91 passed**.
- `pytest` профиль AR-C5 + `p0_meme_image_only` + `rlr_negative_matrix` + `addtr_postgen` — **95 passed**.
- Широкий профиль (image/meme/unified/asap5/addtr/soul1/cfg02b/tool_schemas + 3 AR + rlr + direct_chat + asap7_direct_l1) — **603 passed** (65.62 s); существующий шум `closed 2 leaked aiosqlite connection(s)` в stderr, не failed.
- `python -m py_compile` 5 изменённых модулей — OK; `git diff --check d60ce1cc6..3eb9ff4a3` — чисто; `python -m tests.routes_contract --check` — **CHECK OK**.
- **Pre-existing (проверено на базе):** `test_checkup_contract.py` (3) + `test_round1025_f8_registry.py` (3) — **6 failed / 159 passed** на кандидате и ровно те же **6 failed / 64 passed** на `d60ce1cc6`; к diff отношения не имеют. Полный suite не гонялся (pytest-timeout окружения, как в r2), поэтому список Builder'а покрыт выборочно, а не целиком.
- Обновления `test_p0_meme_image_only`/`test_rlr_negative_matrix`/`test_addtr_postgen` — легитимная смена канона (модель молчит; непустой ответ доставляется; pin блока), не ослабление: старые одиночные проверки сохранены/параметризованы, skip/xfail/удалений нет.

### 5. Неблокирующие находки

**N7 — устаревший docstring `ToolContext.image_delivered`.** `tool_router.py:2161-2167` всё ещё утверждает, что ход с картинкой «не добавляет к ней текстовое сообщение». Поведение уже не такое; это только документация, но её стоит привести к новому канону.

**N8 — мёртвые декларативные таблицы.** `COMMAND_GROUP_CAPABILITY`/`INTENT_TOOLS`/`AUTHORIZING_INTENTS` больше не читаются продуктом. Задача разрешает оставить `COMMAND_GROUP_CAPABILITY` как декларативный маппинг; допустимо, но можно удалить или пометить documentation-only.

**N9 — direct path и зависимый порядок.** Если сложная реплика начинается с явной команды и картинка зависит от предыдущего шага («сначала найди…, потом нарисуй…»), pre-gate всё равно генерирует картинку до плана. Это сохранённый владельцем direct path; риск — смысловой порядок, не блокер C5, наблюдать в postdeploy.

**N5/N6 (из r2)** остаются: фактчек-вопрос внутри промпта после разделителя — допустимая явная форма; `user_turn`/admin-порядок — без изменений. N1–N4 не ухудшены.

### 6. Live Telegram checks после деплоя (обязательные, «Тестовая»)

1. **Simple:** «Бот, нарисуй мем про дедлайн» → ровно одно фото-сообщение, без второго текста и без caption.
2. **Complex without command words:** «Бот, нарисуй плакат по мотивам вчерашнего разговора и скажи, что в нём главное» → фото + текстовый ответ по существу; в tool/plan-событиях виден дополнительный capability/tool, второго фото нет.
3. **Explicit second command:** «Бот, нарисуй кота и найди рецепт борща» → фото + текст рецепта; один generate, без дубля.
4. **Error path:** контролируемый сбой Writer/провайдера после доставки фото → одно фото, без второй фразы об ошибке; CB не залипает в HALF_OPEN (следующий обычный ход обслуживается).
5. **Authorization spot checks:** autonomous `generate_image` отклоняется; forged `chat_id`/`authorized`/`price` не меняют решение; чужой `target`/`references` даёт honest-отказ.