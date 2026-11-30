# Bounded re-review F1 — MR-COMPLETE-01/02 (review-completeness-r2)

Статус: **APPROVED_FOR_RELEASE_PREPARATION**

Кандидат: `daee2a090429c2975dcad46f7e36da6d3935d24c` (parent `41b7fba375d4974029d234d5df6d80d6633d4118`).
Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\mr-complete-01-02-06b04c16bb9e-40d54171` (clean, HEAD = кандидат).
Ревью read-only: без deploy/SSH/push; продукт/тесты/общие планы не редактировались, изменён только этот evidence-файл.

## Scope

`git diff --name-status 41b7fba3 daee2a09` — ровно 5 файлов:

```
M services/model_slots.py
M tests/test_model_routing_ui.py
M tests/test_model_task_routing.py
M tests/test_webapp_api.py
M web/index.html
```

Нет изменений `config/settings.py`, prompts, media, embedding, `param_catalog`, зависимостей; нет новых лимитов и второго resolver.

## F1 fix — verified

Ожидаемо: `display_name` — подпись, не подключение; display_name-only не должен скрывать reference-форму; reset должен очищать осиротевшую метку и отдавать 200; реальное сохранённое подключение (base_url/model/secret) сохраняет legacy-приоритет.

Фактически в кандидате:

- `services/model_slots.py:583-586` — `legacy`-view строится только по `base_url/model/secret`; display_name больше не считается подключением.
- `services/model_slots.py:704-711` — `inherit` очищает и `display_name`, поэтому stale-only метка удаляется, а не даёт 422.
- `web/index.html:6030-6033` — `reserve_reason` рендерится как `data-model-task-reserve-note` в own-режиме; без редизайна.
- Runtime/registry не тронуты: `TEXT_TASKS` = 34, `_RESERVE_TASKS` = 33, `resolve_task_text_profiles`/`task_call_kwargs`/`generate_worker` без изменений (diff содержит только два hunks `_task_assignment_view`/`inherit`).

Независимые проверки (probe + реальный Browser Use/Brave, stub-backend, реальные `web/`-ассеты):

| Состояние | Результат |
| --- | --- |
| display-only `direct.l1` | `source=inherited`, `legacy=None`, `supports_reserve=False`, `reserve_reason` есть; `task_call_kwargs` = только `role`; inherit = очистка `models.direct_l1_display_name` |
| display-only `summary.l1` | `source=inherited`, `legacy=None`, `supports_reserve=True`; kwargs только `role`; inherit очищает label |
| display-only `intel.background` | `source=inherited`, `legacy=None`, `supports_reserve=True`; kwargs только `role`; inherit очищает label |
| saved `summary.l1` (base/model/secret+label) | `source=legacy`, `legacy.configured=True`, ссылка на saved-model первая в `profiles_override`; `saved-key` не попадает в API-view |
| UI `direct.l1` display-only | реально отрисованы «Основное подключение» + note `reserve_reason`; reserve select отсутствует (ожидаемо) |

API-тест `test_model_routing_reset_clears_orphaned_display_name` подтверждает `PUT ... {"mode":"inherit"}` → **200** (было 422) и `legacy=None`.

Замечание: явный reset реального сохранённого подключения теперь очищает и `display_name` (раньше метка переживала reset). Это осознанная полная очистка индивидуального назначения; runtime-приоритет и цепочка реального saved-подключения не изменились. Ранее проверенная семантика registry/chain не затронута.

## Regression tests

- `tests/test_model_task_routing.py:372-404` — параметризованно `direct.l1`/`summary.l1`/`intel.background` display-only: source/legacy/supports_reserve/reserve_reason/`task_call_kwargs`/inherit-очистка.
- `tests/test_model_task_routing.py:407-423` — реальный saved `summary.l1`: legacy source, display_name, saved-model первая в override, отсутствие `saved-key` в API-view.
- `tests/test_webapp_api.py:479-513` — display-only inherit через реальный HTTP endpoint → 200.
- `tests/test_model_routing_ui.py:95-96` — наличие `reserve_reason`/`data-model-task-reserve-note` в UI.
- Обновлён ожидаемый reset-набор `test_plan_saved_connection_is_edited_in_place_and_reset_clears_it` (теперь включает очистку display_name). Существующие проверки не удалены/не ослаблены.

## Команды и measured counts

```
pytest tests/test_model_routing_registry_coverage.py tests/test_model_task_routing.py \
       tests/test_model_routing_call_sites.py tests/test_factcheck_role_routing.py \
       tests/test_model_routing_ui.py tests/test_webapp_api.py tests/test_model_role_routing.py -q
→ 227 passed

pytest tests/test_model_routing_render.py tests/test_model_routing_ui.py \
       tests/test_model_role_routing.py tests/test_webapp_api.py -q
→ 190 passed (Playwright/Chromium render, не skip)

pytest tests/test_model_routing_render.py -q -rs     → 1 passed (17.07 s)
python -m compileall -q services web config handlers tools → exit 0
node --check web/app.js                              → exit 0
git diff --check 41b7fba3 daee2a09                   → exit 0
```

## Ранее отмеченные non-blocking

- `reserve_reason` не рендерился — **исправлено** (UI note + Browser Use).
- `modelTaskSourceBadge` не использует API `source_label` (унаследованные задачи показывают «Наследует служебную/основную» вместо имени родителя) — остаётся косметикой, не блокер.
- Oracle coverage-теста проверяет только наличие task-id где-либо в файле (same-file swap не ловится) — остаётся non-blocking test-quality note; mapping вручную сверен.
- `modelTaskOwnLine` не показывает родителя в предпросмотре цепочки — косметика.
- Новое: метка display_name, оставшаяся после назначения reference-модели, невидима и очищается при reset; функционального влияния нет.

## Non-claims

Deploy, SSH, production identity/effective-state, health, live provider calls and post-deploy checks не выполнялись и не подтверждаются. Вердикт относится только к exact candidate `daee2a090429c2975dcad46f7e36da6d3935d24c` и его parent `41b7fba3`.

