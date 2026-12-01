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