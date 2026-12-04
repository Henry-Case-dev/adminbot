# Review — LP-PLAN-INTERVAL-FORM-01

- **Кандидат:** `773c90531ff0024ca0a60f7b83675e5a1bc6da12` (ветка `feat/lp-plan-interval-form-01`)
- **База:** `9c4caa67e` (2.58.308)
- **Вердикт:** **APPROVED** (non-blocking замечания ниже; live-прогон не выполнялся и не является блокером для заявленного контракта).

## 1. Что проверено и чем

### 1.1 Смысловой контракт промпта
`services/shop_task_plan.py:247-262` добавляет в `SHOP_TASK_PLAN_SYSTEM_PROMPT` требование выражать повтор одним `deliver`-шагом и триггером `interval/calendar/event`, а число/границу — `limits.max_runs` / `until` / `expires_at`; отдельно запрещает дублировать одинаковые `deliver`-шаги и разрешает несколько одинаковых сообщений за запуск через массив `text`. Тот же текст входит в `services.prompt_registry.factory_text("shop.task_plan")` (проверено: подстроки `Не дублируй одинаковые deliver-шаги`, `max_runs=N`, `массивом text` присутствуют).

### 1.2 Проверка структурная, а не лексическая
`services/shop_task_plan.py:597-622` — `_identical_delivery_steps` берёт нормализованные шаги (`managed_directives._validate_steps`, `services/managed_directives.py:877-951` убирает недопустимые ключи, нормализует `action`/`text`/`reply_to`) и сравнивает `json.dumps(step, sort_keys=True, ensure_ascii=False, separators=(",", ":"))`. Никаких списков слов, регексов по смыслу или таблиц «фраза → действие» в коде нет. Вызов — `services/shop_task_plan.py:794-800`, после `_validate_steps` и проверки каталога инструментов.

### 1.3 Независимые пробы (сверх тестов Builder)
| Вход | Результат |
|---|---|
| два `deliver` с одинаковым текстом, разный порядок ключей | `steps_ambiguous`, repair |
| `text` + `reply_to: null` против `text` без `reply_to` | `steps_ambiguous` (после нормализации совпали) |
| три идентичных `deliver` | `steps_ambiguous`, пара `steps[0]/steps[1]` |
| один `deliver`, `interval every=60`, `max_runs=2` | принят |
| `deliver` с массивом `["X","X"]` | принят (несколько сообщений за запуск) |
| два РАЗЛИЧНЫХ `deliver` (`X`, `Y`) | приняты |
| одинаковый `text`, разные `reply_to` | приняты (payload различается) |
| один `deliver` + `interval until=…` | принят |

### 1.4 Repair-контур
`compile_plan_outcome` использует существующий `_plan_call_budget() = max(2, L1_MAX_CALLS_PER_LEG=3)` (`services/shop_task_plan.py:919-928`); цикл `attempts < max_calls`, остановка по одинаковой ошибке (`:1064-1073`), repair через общий `direct_l1.build_repair_messages` (`:931-941`, `services/direct_l1.py:1138-1173`). Новых лимитов, циклов или обходов нет.

### 1.5 Печати и реестр
Фактический прогон на кандидате:
- `sha12(factory_text("shop.task_plan")) = 3602b697b418` == `FACTORY_REVISION_SEALS["shop.task_plan"][1]` == `shop-task-plan-06`;
- `factory_set_fingerprint() = f1aabfd7a88b` == `FACTORY_SET_SHA256_12`;
- `seal_integrity() = {}`;
- `git show --stat 773c90531` меняет только `services/prompt_registry.py`, `services/shop_task_plan.py` и 3 тест-файла; прочие seals не тронуты.

Обновлённые пины не ослаблены: оба теста по-прежнему сверяют литерал с `pr.factory_set_fingerprint()` (`tests/test_expression_isolation_followup.py:250-257`, `tests/test_p0_prompts_core.py:203-208`).

### 1.6 Финансы / интервальный термин / гранты / БД
В диффе нет `managed_directives.py`, `schedule_calendar.py`, `action_grants.py`, `shop_orders.py`, миграций/DDL. Схема БД не менялась.

## 2. RED / GREEN и регрессия

- **RED на базе** (`9c4caa67e`, новый тест-файл скопирован без изменений): `3 failed, 2 passed` — падают `test_duplicate_deliver_steps_without_interval_are_rejected_with_repair`, `test_f1b_interval_plan_with_duplicate_deliver_steps_is_rejected`, `test_duplicate_steps_use_existing_bounded_repair_contour`.
- **GREEN на кандидате:** `tests/test_lp_plan_interval_form_2026_12_05.py` — `5 passed`.
- `tests/test_shop_agentic_execution.py` — 30 passed.
- `tests/test_plan_delivery_shape_2026_12_04.py` — 22 passed.
- `tests/test_shop_replan_recovery_2026_12_04.py` — 15 passed.
- `tests/test_managed_directives_full_sequence_2026_12_04.py` — 16 passed, 2 failed (базовые).
- `tests/test_evol016_prompt_activation.py` — 22 passed, 1 skipped.
- prompt/registry-набор (12 файлов) — 258 passed, 2 skipped.
- `tests/test_shop_prepay_clarify_2026_12_04.py` + `test_shop_web_prepay_clarify_2026_12_04.py` — 26 passed.

Тесты не подогнаны под одну формулировку: новый файл проверяет структуру плана (индексы шагов, reason, repair), а `_SequencedLLM` возвращает JSON и не ветвится по тексту пользователя.

## 3. Базовые падения (воспроизведены на базе, non-blocking)

- `grant_id None`: `tests/test_shop_personality_task_effects.py` — 23 failed / 28 passed и на кандидате, и на базе `9c4caa67e`; `tests/test_interval_term_2026_12_04.py` — 6 failed на обоих; `tests/test_managed_directives_full_sequence_2026_12_04.py` — те же 2 failed на обоих.
- registry pointer: `tests/test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines` — failed и на кандидате, и на базе.

Причина — окружение/устаревший line-pointer, к диффу отношения не имеет.

## 4. Non-blocking

1. **Живой LLM/Telegram не прогонялся.** Промпт-часть (семантическое поведение модели) не подтверждена live; остаётся риск, что модель выдаст два *не идентичных* `deliver`-шага (парафраз), которые структурная проверка не поймает. Для точного дефекта (идентичные шаги) путь закрыт детерминированно, поэтому это не блокер; рекомендуется live-проверка до/после релиза.
2. **`X, Y, X`** (одинаковый `deliver` до и после другого шага) отклоняется. Для чисто доставочной последовательности эквивалент — массив `text`; с interleaved tool/behavior такой сценарий невыразим. В заявленный контракт не входит, считаю границей дизайна, не блокером.
3. `REASON_STEPS_AMBIGUOUS` не добавлен в `__all__` (`services/shop_task_plan.py:1184`). Функционально не влияет.
4. Заявленные «188/16» не удалось однозначно сопоставить с командой: в кандидате нет коммита с builder-отчётом. Прогнаны прямые затронутые наборы (см. §2) с фактическими числами.

## 5. Не проверено

- Живой ответ реальной LLM на формулировки вида «каждую минуту … всего два раза» и фактическая доставка сообщений в Telegram (интервальный рантайм не менялся; live не выполнялся).
- Полный `pytest` всего репозитория (25k+ тестов) не запускался; регрессия проверена по затронутым и смежным наборам.

## 6. Итог

Дефект закрыт на уровне контракта: промпт требует интервальную форму, а компилятор структурно отвергает дублирующиеся `deliver`-шаги и отдаёт их в существующий bounded repair. Ложных срабатываний на разрешённых формах не найдено; печати и пины корректны; финансы/гранты/интервальный термин/БД не тронуты. **APPROVED** с non-blocking замечаниями §4.
