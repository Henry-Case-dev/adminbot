# Независимое ревью corrective MR-COMPLETE-01/02 (полнота реестра и резерв)

Статус: **NEEDS_FIXES**

Кандидат: `41b7fba375d4974029d234d5df6d80d6633d4118` (parent `0824c9dddad29d0f9ca11e9aa970b8b5e45aa343` = production 2.58.279).
Worktree кандидата: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\mr-complete-01-02-06b04c16bb9e-40d54171` (clean, HEAD = кандидат).
База для сравнения pre-existing падений: отдельный detached worktree на `0824c9dd` (создан и удалён после проверки, `git worktree remove`, clean).
Ревью read-only: без deploy/SSH/push, продукт/тесты/общие планы не редактировались; изменён только этот evidence-файл.

## Что проверено независимо

### 1. Полнота реестра и call sites

- `TEXT_TASKS` = **34** реальные текстовые стадии; `_RESERVE_TASKS` = **33**, исключён только `direct.l1` (`services/model_slots.py:184-293`).
- Единственный реестр и единственный writer `models.text_task_routes` — `plan_text_task_assignment` (`services/model_slots.py:677-770`); второго writer/второго resolver нет. `resolve_task_text_profiles` — единственный runtime-resolver; `task_call_kwargs` только собирает kwargs из него (`:504-574`).
- AST-тест покрытия (`tests/test_model_routing_registry_coverage.py`) проходит; я вручную сверил все изменённые файлы: у каждой записи есть живой consumer, у каждого найденного текстового call site — mapping или явный транспорт.
- Проверены все 34 id на отсутствие dead entries: `direct.*` (5 call sites), summary (4), factcheck (4+2), memory (8), mca (4), meme (2), dream/nostalgia/lore.worker (generate_worker), initiative, checkup, search, web/youtube, lore.compile, intel.*. `summary.legacy` — реальный legacy-контур `_supervised_generate`, не дубль `summary.l2`.
- Транспортные исключения (`llm_client.generate*`, `tool_loop.chat_with_tools`, `summary_llm_supervisor._primary_attempt`, image client, три `_worker_llm` fallback-обёртки) обоснованы: они получают уже выбранную роль/цепочку и не являются семантическими стадиями.

### 2. Runtime-цепочка

- Порядок `resolve_task_text_profiles`: сохранённое specialized-подключение → reference primary → reference reserve (кроме `direct.l1`) → унаследованный родитель (`inherits`) → общая role-цепочка. `_append_unique` сохраняет порядок и убирает точные дубли (`services/model_slots.py:504-541`).
- `task_call_kwargs` при пустой конфигурации возвращает **ровно** `{"role": <role задачи>}` для всех 34 задач (независимый probe). Старые вызовы с `role=` не получили новых kwarg/лимитов.
- `dream.consolidation`, `nostalgia`, `lore.worker` наследуют `intel.background`: цепочка профилей совпадает с прежним `generate_worker("background")` (probe: `['bg-model', 'answers-main']` для всех трёх и для родителя).
- `generate_worker(task_id=...)` опционален; без него работает старый `role → intel.*` mapping (`services/llm_client.py:2931-2958`). `accepts_kwarg` защищает узкие тест-двойники (`:418-433`).
- Explicit specialized overrides сохраняют приоритет: при сохранённом legacy assignment-reference не применяется; запись «оба одновременно» отклоняется (`services/model_slots.py:716-749`).
- Новых лимитов/бюджетов/таймаутов/квот нет: `config/settings.py`, prompts, media, embedding, `param_catalog`, `requirements/pyproject/uv.lock` не менялись; `_l1_bounded`/summary supervisor attempt budget не тронуты.

### 3. API/UI

- ACL не менялся: `GET/PUT /api/model-routing*` по-прежнему `requires_global_admin()`; секреты не возвращаются (только `secret_last4`, цепочки без `api_key`) — `web/api/routes.py:903-983`, `collect_text_task_routing`.
- `inherit/own/reserve/reset` валидируются: неизвестный профиль, reserve==primary и reserve для `direct.l1` отклоняются (`:751-770`). Reset очищает base/model/secret и route.
- Реальный Playwright-рендер страницы и редактора (существующий `tests/test_model_routing_render.py`, Chromium) — PASS; 34 задачи отрисованы, drawer открывается/закрывается после save/reset, мобильный viewport без overflow/TypeError.
- Независимая Browser Use проверка (Brave, реальный DOM, тот же stub-backend):
  - `dream.consolidation` (без legacy) → форма «Основное подключение» + «Индивидуальная резервная (необязательно)»;
  - `intel.background` с одним лишь `models.intel_bg_display_name` → форма legacy «Адрес сервера / Модель / Ключ», **без** выбора резерва (см. F1).

## Блокирующая находка

### F1 — display_name-only ошибочно считается сохранённым подключением: reference/reserve недоступны, reset возвращает 422

Ожидаемо: `display_name` — это подпись, а не подключение. Если сохранены только `models.<prefix>_display_name` (или после reset остался display_name), задача должна показывать reference-форму (primary/reserve), а `inherit` должен возвращать её в чистое наследование.

Фактически:

- `services/model_slots.py:581-586` считает «сохранённым подключением» любое из `base_url/model/secret/display_name`; `display_name` одного достаточно, чтобы вернуть `legacy`-view.
- `plan_text_task_assignment(..., {"mode": "inherit"})` очищает только `base_url/model/secret` (`services/model_slots.py:704-711`), display_name остаётся; для display_name-only состояния entries пустой → API `PUT` отвечает 422 «нет изменений».
- `collect_text_task_routing` в этом состоянии отдаёт `source="inherited"`, но `legacy != None`; UI выбирает форму по `task.legacy` (`web/app.js:18353`, `web/index.html:5972`), поэтому показывает legacy-поля и не показывает reserve (`web/index.html:6019`).
- `_task_assignment_view` при этом возвращает `supports_reserve: False`, хотя task-level `supports_reserve=True` (`services/model_slots.py:659, 600`).

Воспроизведено независимо:

- probe: `models.intel_bg_display_name="Фоновые проверки"`, без base/model/key → `collect`: `legacy={'available':True,'configured':False,...}`, `source='inherited'`, `supports_reserve=True`; `plan_text_task_assignment("intel.background", {"mode":"inherit"}) == []`; reference `{"mode":"own","primary":"answers.primary"}` API принимает, но UI его не отправит.
- Browser Use: строка `intel.background` показывает badge «Наследует служебную», а редактор — legacy-форму без резерва.
- После reset реального legacy-подключения с display_name (например `summary.l1`) `legacy`-view остаётся, reference/reserve недоступны; для summary-задач display_name нет в `param_catalog`, поэтому обходного пути через «Дополнительные параметры» нет.

Влияние: прямое нарушение требований «individual reserve support for each corresponding task» и «every task exposes inherit/own/reserve correctly» для задач с сохранённым display_name (особенно `intel.history/background/reflection`, `direct.l1`, `summary_l1/l2/reviewer`); противоречивый статус «наследует» в строке и legacy-форма в редакторе. Это не pre-existing: base вообще не открывал reference-форму для prefixed-задач, дефект появился вместе с новой веткой.

Ожидаемое исправление (не prescribe implementation): `legacy`-view только при наличии хотя бы одного из `base_url/model/secret` (display_name не является подключением); reset должен очищать/игнорировать display_name; reference-форма и reserve должны оставаться доступными/редактируемыми и после reset. Нужен regression-тест: display_name-only → reference+reserve; сохранённый legacy с display_name → reset → reference+reserve; reference-assignment с display_name остаётся видимым/редактируемым.

## Per-exception judgement

- **direct.l1 — acceptable bounded limitation (не блокер).** У планировщика собственный ladder: dedicated leg → `main` leg и provider/transport fallback внутри `dedicated_generate` (`services/direct_chat_service.py:8679-8783`, `services/direct_l1.py:1384-1430`). Reference reserve добавил бы третью ногу и изменил бы документированный attempt budget; `plan` честно отклоняет reserve (`:761-762`), API отдаёт `reserve_reason`. Формулировку «резерв задаётся его отдельным подключением» стоит уточнить (отдельное подключение — primary, а не reserve), но поведение корректно.
- **summary.l1/l2/review saved-connection reserve — допустимое ограничение режима, но только при рабочем reset.** Dedicated summary transport (`_dedicated_generate`) — одна нога с provider fallback `LLM_FALLBACK_*`; per-task reserve реализуется reference-режимом (task_managed → role transport → primary → reserve → shared) и требует reset сохранённого legacy. Это осознанная mode-exclusivity, а не потеря функции — **если** reset действительно возвращает reference-форму. Из-за F1 для display_name-состояний это не так, поэтому в текущем виде требование для этих задач не выполнено.

## Pre-existing падения (identical failure sets)

Сравнение одного и того же набора на кандидате и на detached worktree базы `0824c9dd` (node-id sets совпали полностью, `Compare-Object` пуст):

| Набор | Кандидат | База |
| --- | --- | --- |
| 13 модуле-файлов (dream/factcheck/initiative/lore/mca/meme/memory_maintenance/nostalgia/search/self_reflection/summary_generator/web/youtube) | 80 failed / 312 passed | 80 failed / 312 passed |
| summary core (generator/l1/l2_writer/l2_review/supervisor/memory/l1_repair/l2_integration) | 30 failed / 350 passed | 30 failed / 350 passed |
| MCA (mca05, mca16 a-f, humor craft/feedback) | 9 failed / 196 passed | 9 failed / 196 passed |
| Direct (asap7_direct_l1/direct_l1_corrective_r1/p0_l1_model_switch/direct_chat/..._handlers/..._prompts) | 3 failed / 368 passed | 3 failed / 368 passed |
| Satellites (initiative/lore compiler/mca10b a-d/checkup*) | 12 failed / 263 passed | 12 failed / 263 passed |

Примечание о провенансе: точные суммарные числа из задания (73/177, 30/303, MCA 17, direct 2) моими более широкими наборами не воспроизведены как totals; воспроизведена и доказана главная инварианта — **идентичные наборы падающих node id на базе и кандидате**. Совпали 30 summary-падений и 3 direct (в моём direct-наборе; cited «2», вероятно, без `test_direct_l1_corrective_r1`). Ни одно падение не связано с routing-диффом.

## Фокусные проверки

```
python -m pytest tests/test_model_routing_registry_coverage.py tests/test_model_task_routing.py tests/test_model_routing_call_sites.py tests/test_factcheck_role_routing.py -q
→ 34 passed

python -m pytest tests/test_model_routing_render.py tests/test_model_routing_ui.py tests/test_model_role_routing.py tests/test_webapp_api.py -q
→ 189 passed (Playwright/Chromium render включён, не skip)

python -m compileall -q services web config handlers tools        → exit 0
node --check web/app.js                                             → exit 0
git diff --check 0824c9dd 41b7fba37                                → exit 0
git diff --name-status 0824c9dd 41b7fba37                          → 33 файла, только services/* и tests/*
```

Scope: 33 заявленных файла; нет `config/settings.py`, `prompts/`, `media/`, `param_catalog`, `requirements/pyproject/uv.lock`, embedding/vision/STT/image; новых pip-зависимостей нет (добавлен только stdlib `inspect`).

## Non-blocking observations

1. `reserve_reason` отдаётся API (`services/model_slots.py:660`), но UI его не рендерит; для `direct.l1` причина отсутствия reserve невидима. Не блокер (поведение корректно), стоит показать в редакторе.
2. `modelTaskSourceBadge` (`web/app.js:18288-18301`) не использует API `source_label`: задача, наследующая родителя (`dream.consolidation`, `nostalgia`, `lore.worker`, `summary.review`), показывает «Наследует служебную/основную» вместо «Наследует: <родитель>». Цепочка в строке/редакторе при этом truthful; косметика.
3. Oracle нового coverage-теста (`tests/test_model_routing_registry_coverage.py:182-207`) проверяет лишь наличие строки `"<task_id>"` где-либо в файле, поэтому перепутанный task id внутри одного файла (например, `factcheck.analysis` ↔ `factcheck.verbalize` в `factcheck_service.py`, или `direct.l1` ↔ `direct.writer` в `_handle_turn`) тест не поймает. Текущий mapping вручную сверен и корректен; тест стоит усилить при исправлении F1.
4. `modelTaskOwnLine` для унаследованной задачи не показывает родителя в предпросмотре цепочки; радио «Наследовать <родитель>» и `inherited_label` дают эту информацию. Косметика.

## Non-claims

Deploy, SSH, production identity/effective-state, health, live provider calls and post-deploy checks не выполнялись и не подтверждаются. Вердикт относится только к exact candidate `41b7fba375d4974029d234d5df6d80d6633d4118` и его parent `0824c9dd`.
