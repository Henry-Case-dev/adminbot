# Независимое ревью backend MR-COMPLETE-03 — произвольные text-подключения

Вердикт: **APPROVED_FOR_RELEASE_PREPARATION** (backend-only).

- Кандидат: `50eeeef7aacc817d0133afa6918d891c252effc5` (код идентичен `1b0274c63`; цепочка `00e139331 -> 4637df085 -> 1b0274c63 -> 50eeeef7a`).
- База: `41b7fba375d4974029d234d5df6d80d6633d4118` (MR-COMPLETE-01/02).
- Worktree: `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\mr-complete-03-backend-7ea13038ac4d-b4f1c705` (clean, HEAD = кандидат).
- Режим read-only: deploy/SSH/push не выполнялись, продукт/тесты/общие планы не редактировались; создан только этот review-файл.
- Окружение: Python 3.12.0, pytest 9.1.1 (venv канонического checkout).

## Независимо проверено

### 1. CRUD, валидация, ACL

- `POST /api/model-routing/connections` -> `201`, ответ — credential-free view; `PUT` -> `200`, отсутствующий id -> `404`, невалидные данные -> `422`; `DELETE` отсутствующего -> `404`.
- Валидация: пустое/слишком длинное имя, недопустимые символы, пустая модель, не-http(s) URL, URL с userinfo, пустой ключ допустим, ключ с пробелами отклоняется, дубль имени (casefold) отклоняется (в т.ч. при переименовании).
- ACL: `GET/POST/PUT/DELETE /api/model-routing*` требуют `requires_global_admin()`; moderator/user получают `403` (проверено API-probe и тестами).
- Идемпотентность: повторный `PUT` с теми же значениями не пишет ничего и возвращает `200`; пустой/отсутствующий `api_key` сохраняет прежний секрет; явный новый ключ заменяет.
- Лишние поля запроса игнорируются Pydantic; id всегда серверный (`c` + 10 hex), подменять id через payload нельзя.
- Удаление очищает и task-, и role-ссылки; `affected_tasks`/`affected_roles` сортированы и детерминированы. Probe: удаление connection, использованного `intel.background` + ролями `answers`/`service`, вернуло `affected_tasks=['intel.background']`, `affected_roles=['answers','service']`, роут-запись и секрет очищены.

### 2. Хранение и секреты

- Один writer: `plan_connection_create/update/delete` вызываются только routing-endpoint'ами (`web/api/routes.py:1060-1133`); generic `/api/config` их не пишет.
- Метаданные — `models.text_connections` (JSON `id/name/base_url/model`, без ключа). Секрет — существующая защищённая категория `keys.*`: `keys.text_connection_<id>_api_key`; нового secret-store нет.
- `GET /api/config` исключает и `models.text_connections`, и `keys.text_connection_*` (`web/api/routes.py:670-676,726`); probe: ни метаданных, ни секрета в ответе, `api_secret` отсутствует в тексте.
- `POST /api/config` отклоняет оба ключа как неизвестные (`422`) — проверено фактическим вызовом.
- Наружу отдаются только `has_key`/`key_last4` (`services/model_slots.py:184-198`); полный ключ не сериализуется ни одним routing-view.
- Debug-дамп (`services/debug_config.py:194-200`) маскирует динамические `keys.*` по категории (probe: `{'configured': True, 'last4': '1234'}`), сырого ключа в JSON нет. Метаданные `models.text_connections` в debug видны, но они не секретны и endpoint требует `action.debug.config`; контракт запрещает их только в generic `/api/config`.
- `output_projection`/`log_ring`: динамические `keys.text_connection_*` не входят в статический список `CREDENTIAL_FIELDS`/каталога (`services/output_projection.py:238-254`, `services/log_ring.py:39-69`), поэтому литеральная маскировка по значению их не знает. **Текущего пути утечки нет**: routing-код ключ не логирует, в заголовке он маскируется bearer-правилом, debug маскирует по категории. Остаточный риск — только если провайдер вернёт ключ в тексте ошибки, а формат ключа не попадёт под `sk-/gsk_/or-/tvly-`; это defense-in-depth follow-up, не блокирующая утечка (честно указано в evidence).

### 3. Резолвер

- `connection:<id>` попадает в единый `_configured_profile_catalog` (`services/model_slots.py:686`) и резолвится в реальный `TextModelProfile` со своим `base_url/model/api_key`, `source='connection'`, тем же `identity`-дедупом; второго резолвера нет.
- Порядок для задачи: reference primary -> reference reserve -> унаследованный родитель -> shared-цепочка. Probe: `dream.consolidation` (connection B) при назначенном `intel.background` (connection A) дал `['model-b','model-a','service-main','answers-main','answers-reserve']`; `profiles_override` содержит тот же порядок.
- Роли: назначение `service` connection A+B дало `['model-a','model-b','service-main','answers-main','answers-reserve']`; назначение `answers` connection A дало `['model-a','answers-main','answers-reserve']` и корректно наследуется service-цепочкой. Сохранённые service/answers/legacy-подключения сохраняют приоритет (service-items идут после собственных connection-назначений роли, но раньше answers-слоя).
- Существующие specialized/legacy подключения задач по-прежнему приоритетнее reference (probe и `tests/test_model_task_routing.py` — PASS). Дефолты не материализуются: все `resolve_*` read-only.
- Неизвестный/удалённый connection в сохранённом роуте не роняет runtime: tolerant-read оставляет ссылку видимой, резолвер пропускает её и честно уходит в inherited-цепочку.

### 4. Назначения задач и ролей

- Probe по всем 34 задачам: все 33 задачи с `supports_reserve=True` принимают `connection:<id>` в primary и reserve и резолвят оба профиля первыми; `direct.l1` стабильно отклоняет reserve (`422`, «резерв не поддерживается»), primary-only принимается.
- `PUT /api/model-routing/roles/{answers|service}` с `mode=own` принимает только настроенные `connection:<id>`; `mode=inherit` снимает назначение роли, для service также очищает сохранённые service-профили; сброс answers снимает только connection-назначение (глобальные answers не трогает) — корректно.
- `unknown reference` -> `422` до любой записи; `reserve == primary` -> `422`; роль вне `answers|service` -> `422`.
- Удаление connection трактуется как «ссылка исчезла -> inherit»: весь assignment с этой ссылкой снимается, даже если второй слот был валиден (это же поведение зафиксировано тестом для reserve-only ссылки).
- Искусственных лимитов/квот на количество подключений или назначений не добавлено.

### 5. Тесты, команды, измеренные результаты

| Команда | Результат |
| --- | --- |
| `pytest tests/test_model_connections.py -q` | **10 passed** (10 реальных тестов: CRUD, валидация, keyless, task primary/reserve, роль/reset, delete task+role, идемпотентность, API ACL, config non-leak, 422/404) |
| `pytest tests/test_model_task_routing.py tests/test_model_role_routing.py tests/test_model_routing_registry_coverage.py tests/test_model_routing_call_sites.py tests/test_webapp_api.py tests/test_routes_contract_barriers.py -q` | **263 passed** |
| `pytest tests/test_model_routing_render.py tests/test_model_routing_ui.py -q` | **9 passed** |
| Итого совместных | **282 passed** |
| `python -m compileall -q services/model_slots.py web/api/routes.py tests/test_model_connections.py` | exit 0 |
| `git diff --check` | exit 0 |
| `python -m tests.routes_contract --check` (кандидат) | **CHECK OK** |
| `pytest tests/test_cfg03_param_audit.py -q` (кандидат) | **3 failed, 14 passed** |
| то же на base `41b7fba3` | **3 failed, 14 passed** (те же 3: 674 vs 668; `llm_client` `f"models.{slug}_base_url"`; dead knobs) |
| то же на `0824c9dd` | **3 failed, 14 passed** (те же 3) |

- Тесты не тавтологичны: проверяют фактический `TextModelProfile` (endpoint/model/key), порядок цепочки и identity-дедуп, отсутствие ключа в JSON/`/api/config`, очистку task+role ссылок и реальные HTTP-коды; неверная реализация резолвера/удаления/маскирования их не пройдёт.
- `routes_contract` на базе `41b7fba3` **уже падал** (`CHECK FAILED`, отсутствовали 3 давно существующих маршрута `GET /model-routing`, `PUT /model-routing/tasks/{task_id}`, `PUT /model-routing/roles/{role_id}`); кандидат переэмитировал fixture вместе с 3 новыми connection-маршрутами. Переэмиссия легитимна и необходима для зелёного `--check`.
- Отдельный probe подтвердил, что на базе fixture был stale, а не сломан кандидатом.

### 6. Scope

`git diff --name-status 41b7fba3..50eeeef7a` — ровно 5 файлов:

- `A plans/features/model-routing-ux-01/evidence/connections/backend.md`
- `M services/model_slots.py`
- `M tests/fixtures/routes_contract.json` (легитимная переэмиссия)
- `A tests/test_model_connections.py`
- `M web/api/routes.py`

Нет изменений `web/app.js`, `web/index.html`, CSS, settings/prompts/embedding/media, нет нового provider/client-слоя, нет удалённых тестов.

## Non-blocking findings (стабильные ID)

- **OBS-1 (residual, defense-in-depth).** Динамические `keys.text_connection_*` не добавляются в `output_projection.known_secret_values`/`log_ring._collect_secrets` (`services/output_projection.py:238-254`, `services/log_ring.py:39-69`). Текущей утечки нет (routing не логирует ключ, bearer-заголовок маскируется, debug маскирует по категории), но провайдерский текст ошибки с нестандартным форматом ключа не будет вычищен литерально. Ожидаемо: расширить сбор секретов динамическими `keys.*` из ConfigCache отдельным follow-up; на блокировку не влияет.
- **OBS-2 (minor).** `key_last4` для ключа длиной <=4 символов возвращает весь ключ (`services/model_slots.py:196`). Ключ вводит только global admin; контракт прямо разрешает `key_last4`. Рекомендация: минимальная длина ключа или пустой last4 для коротких значений. Не блокирует.
- **OBS-3 (consistency).** `in_use_by` в `GET /api/model-routing`/snapshot фильтрует только task-id (`services/model_slots.py:201-209`), а view, возвращаемый `PUT /connections/{id}`, использует нефильтрованный usage и может показать `answers`/`service` (`services/model_slots.py:1163-1165`). Роль-использование всё равно корректно очищается и попадает в `affected_roles`, поэтому это UI-несогласованность, не потеря данных.
- **OBS-4 (validation edge).** `plan_text_role_reset` (`services/model_slots.py:959-976`) не проверяет, что `role_id` входит в `_ROLE_ASSIGNMENT_IDS`: если передать id задачи, у которой есть route-назначение, roles-endpoint снимет именно task-назначение (без очистки legacy-ключей). Доступно только global admin, frontend использует `answers|service`; рекомендуется отклонять не-role id с `422`. Не блокирует.
- **OBS-5 (informational).** Debug-дамп показывает несекретные метаданные `models.text_connections` пользователю с `action.debug.config`; секрет маскируется. Контракт запрещает метаданные только в generic `/api/config`, поэтому это допустимо.

## Non-claims

- Backend-only вердикт. Совмещённая интеграция backend+frontend (DOM/Playwright/Browser Use, реальные селекты `connection:<id>`, удаление-в-inherit в UI) проверяется отдельным ревью собранного релиза.
- Deploy, SSH, production identity/effective-state, health, live provider calls и post-deploy проверки не выполнялись и не подтверждаются.
- Вывод относится строго к exact candidate `50eeeef7aacc817d0133afa6918d891c252effc5` (код `1b0274c63`) и его базе `41b7fba3`.