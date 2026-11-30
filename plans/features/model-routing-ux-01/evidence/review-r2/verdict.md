# Независимое ревью MODEL-ROUTING-UX-01, review-r2

Статус: **NEEDS_FIXES**

Кандидат: `809089dce516908ab8287d24d7392fddbeada265` (parent `bf6bfc4610f0aedc26181ae7991dc76c7a431816`).
Линия: `04b8486f6` → `201e26e03` → merge production `50ae1147e` (содержит `30ec9a024`) → `bf6bfc461` → `809089dce`.
Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\release-2-58-275-assembly-4059a07ade6d-53c55fb9`.
Требование: `plans/current_task.md` §0 rev 0.6, строки 15506–15627 (файл в каноническом checkout, SHA-256 `7B3522B2BF33331470898B762BF14DFE4ECD13DAB1A736D271746C02B2D96885`).

Примечание о провенансе: указанный в задании префикс SHA-256 `5937E595…` не совпал с текущим `plans/current_task.md` в каноническом checkout. Проверялся фактический §0 rev 0.6 в указанных строках; это расхождение провенанса, не дефект продукта, но его нельзя скрывать.

## Блокирующие находки

### R2-UI-01 — BLOCKER: страница «Модели и подключения» падает при первом рендере, экран пустой

Ожидаемо: при открытии `#/ai/llm` рендерятся четыре секции, две базовые карточки, реестр задач и редактор; страница пригодна для визуальной и интерактивной проверки (§0.4, UI-01).

Фактически:

- `web/app.js:9221` объявляет `providerGroupsFor: function (section) { ... }` внутри объекта **computed**. Vue Options API вызывает computed-getter без аргументов и кэширует результат; `this.providerGroupsFor` становится массивом, а не функцией.
- `web/index.html:5924`, `:5933`, `:5943` вызывают его как функцию: `providerGroupsFor('media')`, `providerGroupsFor('embed')`, `providerGroupsFor('reliability')`.
- Результат: `TypeError: providerGroupsFor is not a function` в `Proxy.render`; корневой `#app` остаётся без дочерних узлов. `document.body.innerText.length === 0`.

Воспроизведено двумя независимыми способами на фактическом кандидате:

- Playwright, Chromium, 1440×900: страница пустая (только фон), консоль содержит `TypeError: providerGroupsFor is not a function`; `document.querySelectorAll('.model-center').length === 0`, `document.querySelectorAll('.app-shell').length === 0`.
- Browser Use / CDP, 502×706: `BODY_TEXT: ''`, `.model-center: 0`, `.app-shell: 0`, `#app` children `0`.

Скриншоты: `playwright_blank_models_page.png`, `browseruse_blank_models_page.png`.

Влияние: UI-01 не выполнен вообще; страница моделей недоступна пользователю, визуальная приёмка §0.4 невозможна, кандидат нельзя выпускать как исправление review-r1. Это регрессия, внесённая corrective-коммитом `201e26e03`, а не pre-existing baseline.

Тестовый промах: `tests/test_model_routing_ui.py` проверяет только наличие строк в `index.html`/`app.js`/`app.css` и поэтому остаётся зелёным при полностью нерабочей странице. Для UI-01 нужен реальный runtime/DOM-тест (Playwright), а не source-presence.

### R2-UI-02 — MEDIUM: редактор задачи не закрывается после успешного сохранения/сброса

Ожидаемо: после «Сохранить» или «Сбросить к наследованию» drawer закрывается, строка реестра показывает новое состояние.

Фактически:

- `web/app.js:18341`: `closeModelTaskEditor()` немедленно возвращает управление при `this.modelTaskSaving === true`.
- `web/app.js:18392` (`saveModelTask`) и `web/app.js:18419` (`resetModelTask`) вызывают `closeModelTaskEditor()` внутри `try`, до `finally`, который сбрасывает `modelTaskSaving` (`:18397`, `:18424`).
- Итог: drawer остаётся открытым; после reset в нём сохраняется старый draft «Своя модель», хотя строка уже наследует группу. Это вводит в заблуждение и противоречит §0.4 («Сброс к наследованию явно показывает, какая модель будет действовать»).

Влияние: функциональность сохранения/сброса работает на backend, но UI после операции остаётся в устаревшем состоянии. Устраняется до release вместе с R2-UI-01.

## Известный gap, который остаётся требованием к финальному релизу

### R2-FC-01 — role classification фактчека не завершена

`services/factcheck_service.py:3831`, `:3905`, `:3923`, `:4904` вызывают LLM без `role`, поэтому внутренний анализ фактчека и его финальная вербализация идут через legacy/Answers-транспорт (основную модель), а не через служебную цепочку. Это нарушает §0.2 (фактчек: выбор предмета, поиск/анализ, claims, вердикт, внутреннее представление — служебная группа) и §0.6 (все текстовые стадии должны иметь однозначное назначение).

Gap задокументирован в `plans/workflow_state.md` и обусловлен тем, что файл принадлежит FC-corrective: кандидат намеренно оставил `factcheck_service.py` идентичным production `30ec9a024`. Проверено: `git diff 30ec9a024 809089dce -- services/factcheck_service.py services/factcheck_planner.py` пуст; `git merge-base --is-ancestor 30ec9a024 809089dce` = 0; FC relation-binding — 45 passed.

Это не единственное оставшееся нарушение §0: R2-UI-01 блокирует UI-01. После исправления UI gap по фактчеку должен быть закрыт в финальном routing-релизе (после production-merge), как и запланировано; выдавать его за выполненный нельзя.

## Что проверено и подтверждено

- Идентичность кандидата и ancestry корректны; merge production `30ec9a024` действительно включён.
- ROUTE-01 (runtime, controlled transport, независимый probe):
  - при Answers=`answers-main` и Service=`service-main` `resolve_l1_model()` даёт `source=service`, `model=service-main`, chain `service-main → service-reserve → answers-main → answers-reserve`;
  - `direct.react` chain — та же служебная цепочка; `direct.writer` — `answers-main → answers-reserve`;
  - при отказе service-primary вызов уходит на service-reserve, без параллельного/повторного вызова основной;
  - роль `answers` начинает с `answers-main`;
  - при сохранённой только Answers служебная цепочка наследует `answers-main` (L1 source=`answers`, chain `answers-main`).
  - Код Direct L1/ReAct/orchestrator/history segmenter/tool-loop использует service; L2 Writer и legacy single Writer — answers. Успешный tool-раунд возвращает текст без второго платного вызова (`services/tool_loop.py`, существующий return-путь + strip_reasoning_tags).
- ROUTE-02: `TEXT_TASKS` — единый backend-реестр, используется runtime-резолвером, `GET /api/model-routing` и редактором; один ключ `models.text_task_routes` для reference-overrides; сохранённые specialized-подключения (`direct_l1`, `summary_l1/l2`, `intel_*`) редактируются in place; PUT tasks/{id} и roles/service валидируют inherit/own/reserve/reset; ACL — `requires_global_admin()` на GET и PUT; полные ключи не возвращаются (только `secret_last4`). Тесты `test_model_role_routing.py`, `test_model_task_routing.py`, `test_webapp_api.py` это покрывают.
- Preservation: routing-diff не добавляет новых токенных/денежных/итерационных лимитов, квот или context cuts; `config/settings.py` и prompts не менялись; embedding identity (`gemini-embedding-001`, 3072) и vision/STT/image код не затронуты. Изменения `factcheck_service.py` в diff от base — это production `30ec9a024`, не новое изменение кандидата.
- Предыдущий review-r1 `CHANGES_REQUIRED` по ROUTE-01/ROUTE-02 в основном исправлен; UI-01 — нет.

## Команды и измеренные результаты

```
uv run --offline pytest -q tests/test_model_role_routing.py tests/test_model_task_routing.py tests/test_model_routing_call_sites.py tests/test_model_routing_ui.py tests/test_webapp_api.py tests/test_param_catalog.py tests/test_deep_sleep.py tests/test_summary_supervisor_asap41.py tests/test_fc_trust_relation_binding.py
→ 375 passed, 3 warnings in 68.84s

uv run --offline pytest -q tests/test_fc_trust_relation_binding.py
→ 45 passed, 2 warnings in 3.28s

uv run --offline pytest -q tests/test_webapp_round109_ui.py tests/test_webapp_f9_round1025.py
→ 1 failed, 42 passed
   FAILED tests/test_webapp_round109_ui.py::TestDescriptions::test_no_forbidden_jargon
   Причина — запрещённое слово "api" в описании keys.random_ibm_api_key.
   Тот же тест падает идентично на baseline worktree 04b8486f6 → pre-existing, не блокер кандидата.

python -m compileall -q services web config
→ exit 0

node --check web/app.js
→ exit 0

git diff --check 04b8486f6 809089dce
→ exit 0

git merge-base --is-ancestor 30ec9a024 809089dce
→ exit 0

git diff --stat 30ec9a024 809089dce -- services/factcheck_service.py services/factcheck_planner.py
→ empty
```

UI-проверка выполнялась локальным read-only harness (Temp): статический сервер фактического `web/` + stub `/api/me`, `/api/config`, `/api/model-routing`, `/api/access/*`; Telegram.WebApp stub; desktop 1440×900, mobile 390×844, non-admin 1280×800. Harness не менял продукт. Browser Use открывал тот же URL независимо; после проверки вкладка закрыта, сервер остановлен.

## Итог

Кандидат нельзя принимать: UI-01 не работает из-за runtime-падения страницы; дополнительно есть UI-дефект закрытия drawer и незакрытый role-gap фактчека. ROUTE-01/ROUTE-02 и preservation в остальном выглядят выполненными, но зелёные suite и source-presence тесты не заменяют реальный рендер — именно это и выявила независимая проверка.