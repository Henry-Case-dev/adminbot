# UI re-review MODEL-ROUTING-UX-01, candidate 2fb9a67d9

Статус: **APPROVED (UI delta)**

Кандидат: `2fb9a67d97a3656f5560d5280c3806e41e9418be`
Parent: `809089dce516908ab8287d24d7392fddbeada265`
Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\release-2-58-275-assembly-4059a07ade6d-53c55fb9`

Проверялся именно UI-дельта после review-r2. ROUTE-01/ROUTE-02 и preservation не изменились: `git diff 809089dce 2fb9a67d9 -- services/ config/ prompts/` пуст.

## R2-UI-01 — исправлен

Фактический рендер подтверждён двумя независимыми способами на `2fb9a67d9`.

### Playwright, Chromium 1440×900 (независимый harness)

- `bodyTextLen`: **2850**, `hasModels`: true.
- `.model-center`: **1**.
- role cards: **2**.
- task rows: **9** (`direct.l1`, `direct.writer`, `direct.react`, `direct.history`, `intel.history`, `intel.background`, `intel.reflection`, `summary.l1`, `summary.l2`).
- section tabs: **4**, активна ровно **1** (`text`).
- горизонтальный overflow: **0** px (`scrollWidth 1440 / innerWidth 1440`).
- console errors: **[]**.
- Редактор Answers открывается по кнопке «Настроить»: `[data-block="direct"]` виден, содержит реальные значения:
  - адрес `https://answers.example/v1`;
  - модель `answers-main`;
  - ключ замаскирован `••••••••1234`;
  - резерв: `https://answers-fb.example/v1`, `answers-reserve`, `••••••••5678`.
- Секции: Media — **8** карточек, Embeddings — **5**, Reliability — **1**; заголовки групп и карточки реально отрисованы в общем хосте `[data-model-editors]`.

Скриншоты: `candidate_desktop_1440x900.png`, `candidate_desktop_editor.png`.

### Browser Use / CDP, 390×844 (независимая сессия)

- `bodyTextLen`: **2743**, `.model-center`: **1**, role cards: **2**, task rows: **9**, tabs: **4**.
- горизонтальный overflow: **0**.
- Редактор Answers открывается; в нём видны адрес `https://answers.example/v1`, модель `answers-main`, маска `••••••••1234`.
- Скриншот: `candidate_browseruse_mobile_390x844_editor.png`.

### Playwright, 390×844 (контроль mobile)

- `bodyTextLen`: **2743**, `.model-center`: **1**, role cards: **2**, task rows: **9**, tabs: **4**.
- overflow: **0**, console errors: **[]**.
- Скриншот: `candidate_mobile_390x844.png`.

### RED proof

`evidence/fix-r2/red_proof_809089dce.json` фиксирует на parent: `model_center: 0`, `body_text_len: 0`, `app_children: 0`, `TypeError: providerGroupsFor is not a function`.

Я независимо повторил RED: создал временный worktree на `809089dce`, скопировал туда только `tools/ui_model_center_matrix.py` (без правок продукта) и запустил его. Результат: exit 1, `Page.wait_for_selector: Timeout`, `.model-center` не отрисован, `body_text_early: ""`, `app_children: 0`. После проверки временный worktree удалён.

Причина исправления подтверждена по diff: `providerGroupsFor` перенесён из `computed` в `methods` (`web/app.js`), Teleport заменён единым хостом `modelCenterVisibleGroups`/`[data-model-editors]`; пустые Teleport-цели больше не участвуют в первом рендере.

## R2-UI-02 — исправлен

Независимый Playwright на desktop:

- открыть `direct.react` → drawer виден;
- выбрать «Своя модель» и сохранённое подключение → «Сохранить»;
- drawer **закрылся** (`[data-model-task-editor]` count **0**), строка показывает **«Своя модель»**;
- открыть снова → «Сбросить к наследованию» (confirm принят);
- drawer **закрылся**, строка показывает **«Наследует служебную»**.

Force-path не скрывает реальные ошибки: при принудительном ответе `422` на PUT drawer остаётся открыт (`count 1`), показывает `forced save failure`, строка остаётся «Наследует служебную». `closeModelTaskEditor(true)` вызывается только после успешного `applyRoutingSnapshot`; в `catch` закрытие не выполняется.

## ROUTE-01 / ROUTE-02 / preservation

- `git diff 809089dce 2fb9a67d9 -- services/ config/ prompts/` пуст → предыдущие выводы review-r2 по ROUTE-01/ROUTE-02 и preservation применимы без изменений.
- `git merge-base --is-ancestor 30ec9a024 2fb9a67d9` → exit 0.
- `git diff 30ec9a024 2fb9a67d9 -- services/factcheck_service.py services/factcheck_planner.py` → пуст; FC-файлы остаются byte-identical production.
- Файлы, изменённые с `809089dce`, соответствуют заявленному UI-дельта-скоупу:
  `web/app.js`, `web/index.html`, `web/static/app.css`, `tools/ui_model_center_matrix.py`, `tests/test_model_routing_render.py`, `tests/test_model_routing_ui.py`, evidence. Изменений в `services/` нет.

## Тесты и проверки

```
uv run --offline pytest -q tests/test_model_role_routing.py tests/test_model_task_routing.py tests/test_model_routing_call_sites.py tests/test_model_routing_ui.py tests/test_model_routing_render.py tests/test_webapp_api.py tests/test_param_catalog.py tests/test_deep_sleep.py tests/test_summary_supervisor_asap41.py tests/test_fc_trust_relation_binding.py
→ 376 passed, 3 warnings in 89.41s

python -m compileall -q services web config
→ exit 0

node --check web/app.js
→ exit 0

git diff --check 809089dce 2fb9a67d9
→ exit 0
```

`tests/test_model_routing_render.py` — реальный Chromium/Playwright-тест, не source-grep: запускает `tools/ui_model_center_matrix.py`, проверяет отрисовку, редакторы, закрытие drawer и mobile overflow. На parent `809089dce` этот же матричный прогон падает (RED подтверждён); на кандидате — PASS.

## Остаточное требование вне UI-дельты

**R2-FC-01** остаётся известным отложенным gap: `services/factcheck_service.py:3831`, `:3905`, `:3923` должны использовать служебную группу, `:4904` — Answers; файл не входит в эту UI-дельту и остаётся byte-identical production `30ec9a024`. Это требование к финальному routing-релизу после production-merge, не дефект данного UI-исправления.

## Наблюдение (не блокер)

`data-model-section="media|embed|reliability"` — пустые zero-height маркеры; фактическое содержимое секции рендерит общий хост `[data-model-editors]`. Переключение вкладок и содержимое хоста проверены визуально и по DOM. Тест `section_*_visible` в матрице проверяет наличие маркера, а не его высоту; это не мешает текущей приёмке, но название проверки сильнее её фактического смысла.

## Итог

UI-дельта `2fb9a67d9` исправляет оба finding review-r2: страница реально рендерится на desktop и narrow mobile без console errors и горизонтального overflow; drawer закрывается после save/reset и показывает новое effective-состояние; RED на `809089dce` воспроизведён. ROUTE-01/02 и preservation не затронуты. Остаётся только ранее известный R2-FC-01.