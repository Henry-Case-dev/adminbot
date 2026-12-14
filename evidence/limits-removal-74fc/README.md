# OWNER-LIMITS-REMOVAL-01 — удаление искусственных ограничений

## Identity

- production-line base: `74fcbadcfcdce7e44f12365b5391d519288b764e`, tree `43e547f67eee9dfbaaa246c6c73717255cc95e18`
- candidate (code): `1cd61431c689cf4898e33f87d428f72f04c12b70`, tree `381b876cc98a8fac168af0784ab2f920273664f0`
- worktree: `/scratch/worktrees/b09e23f3a1543f6e/OWNER-LIMITS-REMOVAL-01-cf0ba616e200-27e3e070`
- files `direct_execution.py`, `direct_l1.py`, `direct_chat_service.py`, `free_tasks.py` идентичны в `74fcbadc` и `255a8d14`; работа велась от `74fcbadc` по поручению.
- Проверены на HEAD основной рабочей копии (`466f739b0`): удалённые нарушения присутствовали; в `direct_l1.py`/`direct_chat_service.py` HEAD есть независимые отличия (магазин), поэтому candidate собран от production-line `74fcbadc`.

## Что удалено

1. `services/direct_execution.py`
   - удалены `ORCHESTRATOR_MAX_STEPS=4`, `ORCHESTRATOR_MAX_TOTAL_TOKENS=6000`,
     `ORCHESTRATOR_MAX_METERED_CALLS=4`, `ORCHESTRATOR_STEPS_WINDOW_DIVISOR`,
     `ORCHESTRATOR_STEPS_HARD_MAX=16`, `ORCHESTRATOR_TOKENS_WINDOW_DIVISOR`,
     `_apply_ceiling` и `safety_steps`;
   - `OrchestratorBudget` больше не содержит `max_steps`/`max_total_tokens`;
     окно модели задаёт только `query_chars`/`snippet_chars` (физический payload);
   - adaptive-цепочка завершается по прогрессу: `finish`, тот же `tool+args`
     (`cycle_detected`), отсутствие нового материала (`step_skipped`), invalid
     output, типизированный отказ, отмена. Длинная последовательность разных
     полезных вызовов не режется числом;
   - явные `DIRECT_ORCHESTRATOR_MAX_*` и `MCA_TOOL_MAX_*` остаются политикой
     оператора и применяются только при `flags.budgets_enabled=true`.

2. `services/direct_l1.py` + `services/direct_chat_service.py`
   - удалены `L1_PLAN_OUTPUT_TOKENS=2048`, `L1_REASONING_RESERVE_TOKENS=2048`,
     `L1_OUTPUT_MARGIN_RATIO`, `L1_OUTPUT_CEILING_TOKENS=8192`,
     `L1_MAX_CALLS_PER_LEG=3`, `with_attempt`, `CORRECTION_BUDGET` и
     `output_reserve`;
   - output-лимит L1: явный owner-override → иначе реальный `max_output`
     модели → иначе ключ не отправляется (default провайдера). Локального
     расчётного потолка/резерва reasoning нет;
   - цикл коррекций не имеет счётчика: температура, поле output и repair
     prompt — независимые содержательные изменения, каждое не более одного
     раза; одинаковый неуспех не повторяется;
   - `_fuse_seconds` больше не подменяется `LLM_TOTAL_BUDGET/360` как общий
     дедлайн анализа истории. Остаётся только явный операторский fuse
     (`MCA_TOOL_CHAIN_TIMEOUT_SECONDS>0`); каждый вызов ограничен своим
     transport-таймаутом; таймаут одного сегмента даёт честную `failed`-строку,
     а не обрывает весь анализ.

3. `services/direct_l1.py`, `services/free_tasks.py`,
   `services/managed_directives.py`, `services/chat_prompts.py`
   - `every_seconds` без `repeat` — валидное бессрочное interval-поручение
     (durable `interval`-триггер, `indefinite=1`, `expires_at=NULL`, без
     `max_runs`), а не отказ/one-off/выдуманное число;
   - `repeat` (если человек назвал общее число) по-прежнему становится
     `max_runs`; расписание, отмена, владелец/чат, идемпотентность и
     восстановление после рестарта сохраняются;
   - prompt-addendum L1 обновлён: `repeat` необязателен.

4. `services/shop_task_plan.py` (эквивалент того же класса)
   - `SHOP_PLAN_MAX_REPAIRS=2` и `max_calls` удалены; repair-цикл завершается
     по эквивалентному неуспеху (тот же reason+detail) или отсутствию repair
     prompt. Разные детерминированные ошибки не обрываются счётчиком.

5. UI-копия L1 (затронутая поверхность)
   - `services/param_catalog.py`: описание явного output-лимита больше не
     обещает расчёт «из контракта плана с резервом reasoning»;
   - `web/app.js` карточка L1: пустые поля показывают «Транспортный таймаут
     модели», «Максимум выбранной модели», «По окну выбранной модели» вместо
     ложных `15 с`, `512`, `1600 (по умолчанию)`;
   - `tests/js/asap7_f2_direct_ui_test.js` обновлён.

## Что проверено и сохранено

- ACL/скоуп, grantless-исполнение бесплатных поручений, оплата и коммерческие
  условия не менялись; `create_free_directive` по-прежнему без гранта.
- Идемпотентность, дедуп side effects, lease/restart, отмена, emergency stop,
  FloodWait/сетевые таймауты, rate limits и конкурентность не ослаблены.
- `METERED_TOOLS`, read-only защита фактов (ER-08), явные fuse и денежные
  политики оператора, `MCA_TOOL_TRANSIENT_RETRIES_MAX` сохранены.
- Контекстный one-step recovery L2 (`CONTEXT_RECOVERY_MAX_ATTEMPTS=1`)
  оставлен: это техническая пересборка payload под доказанный предел, а не
  продуктовая квота; повтор после неё был бы тем же запросом.
- Фоновые ограничения Observer (частотные профили, `MAX_CHATS_PER_PASS`,
  `MAX_EVALS_PER_PASS`) — операционные fairness/rate-политики фонового прохода,
  не предел авторизованного пользовательского поручения; не менялись.

## Доказательства

### Base RED / candidate GREEN (независимый behaviour probe)

`probe_limits.py` (в этой папке) проверяет 4 наблюдаемых свойства на реальных
модулях. Запуск из корня соответствующего worktree:

```
/scratch/oc-abvenv312/bin/python evidence/limits-removal-74fc/probe_limits.py
```

- base `74fcbadc` → `PROBE_FAIL`: 30 разных полезных шагов остановлены на 16
  (`max_steps`), L1 budget 4608 вместо реальных 32000, история оборвана
  (`complete=0`, `processed=80`, `timeout`), free interval без repeat не создан
  (`free_task=None`). Лог: `raw/probe-base.log`.
- candidate `1cd61431c` → `PROBE_PASS`: 30/30 шагов + `finish`, L1 budget
  32000/reserve 0, история `complete=1`/120, free interval durable
  `indefinite=true`/без `max_runs`. Лог: `raw/probe-candidate.log`.

### Тесты

- `raw/tests-affected.log` — 393 passed, 2 deselected (два теста, падающие уже
  на base; см. ниже), 53.32 s. Отсеянные ID:
  `tests/test_p0_l1_model_switch.py::TestL1RouteContract::test_dedicated_key_never_crosses_endpoint`,
  `tests/test_p0_l1_model_switch.py::TestL1Turn::test_dedicated_without_key_skips_leg_never_leaks_key`.
- `raw/tests-broad.log` — 858 passed, 8 failed; все 8 падают и на base
  `74fcbadc` (подтверждение: `raw/base-preexisting-failures.log`), к этому
  изменению не относятся:
  - `test_tool_loop.py::...test_crushed_arguments_wrapped_by_loop`
  - `test_p0_l1_model_switch.py::...test_dedicated_key_never_crosses_endpoint`
  - `test_p0_l1_model_switch.py::...test_dedicated_without_key_skips_leg_never_leaks_key`
  - `test_smart_exec_ab_round1114.py::...test_no_progress_stops_identical_repeats`
  - 4 теста `test_selfdiag_corrective_research.py`
- `raw/tests-affected.log` включает: adaptive budgets/window, P0 L1 route и
  turn, retry matrix, history segments, free tasks (durable/restart/cancel/
  idempotency), managed directives, shop plan repair contract, param catalog,
  admin config tests, unified reply orchestration.

### Visual scope

- Затронуты только текстовые значения: описание настройки L1 и три подписи
  карточки L1 в админке. Разметка/лейаут/действия не менялись.
- Изолированный рендер реальной админки (реальный `create_app` и
  `GET /api/config`, реальный каталог; только внешнее хранилище настроек и
  Telegram-справочник чатов — стенд) на exact candidate:
  **Playwright 375 проверок / 0 fail** и независимый **Browser Use
  93 проверки / 0 fail**, ширины 320×568, 390×844, 1280×800. Пустые и
  заполненные (20 с / 32000 / 128000) значения, отсутствие старых «15 с»,
  «512», «1600», перенос полного описания `limits.direct_l1_max_output_tokens`
  без горизонтального скролла, сохранение, reload и повторное открытие
  модуля. Артефакты — `visual-rendered/` (`README.md`, JSON-метрики,
  60 PNG: 42 Playwright + 18 Browser Use).
- Non-blocking copy: «Максимум выбранной модели» при неизвестном
  `max_output` означает «ключ не отправляется, действует default
  провайдера» — уточнение формулировки возможно без изменения кода.
- `node tests/js/asap7_f2_direct_ui_test.js` → `ASAP7-F2-DIRECT-UI-OK`
  (`visual/asap7-f2-direct-ui.log`), значения и описание зафиксированы в
  `visual/copy-values.txt`.

## Файлы

- `identity.txt` — base/candidate/tree/worktree/Python.
- `diff.patch` — полный diff base → candidate.
- `probe_limits.py` — воспроизводимый RED/GREEN probe.
- `raw/` — probe и pytest-логи.
- `visual/` — JS render-проверка и снимок копий.
- `visual-rendered/` — rendered Playwright + независимый Browser Use
  (метрики, 60 PNG, sanitized stand metadata, скрипты стенда).
- `secret-scan.txt` — path-only скан evidence/логов (без значений).
- `SHA256SUMS` — контрольные суммы всех tracked evidence-файлов.

## Дисковая гигиена

- Временных процессов не осталось.
- Evidence компактно (~8.4 MB с PNG-скриншотами) и сохраняется как
  доказательство задачи; все временные run-roots удалены.
- Временный base-worktree `/tmp/opencode/base-limits-check` (detached
  `74fcbadc`, чистый) оставлен: удаление worktree ограничено действующим
  recovery-контрактом; используется только для повторного base-сравнения.
