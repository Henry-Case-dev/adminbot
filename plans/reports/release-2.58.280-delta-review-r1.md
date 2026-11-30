# Release 2.58.280 — независимое combined integration-ревью (r1)

Вердикт: **NEEDS_FIXES** (одно блокирующее замечание F-1; остальное — non-blocking).

- Кандидат: `c3efa89febfab0643f23acaf4fe104566c611811`, tree `9a834636969712d7e77f586c12ae484558269d61`, parent `08656721ecc50b04041f0aab16eac8645631bcf1`.
- Production-база: `0824c9dddad29d0f9ca11e9aa970b8b5e45aa343` (2.58.279); `git merge-base --is-ancestor 0824c9dd c3efa89f` → 0 (rollback на базу возможен).
- База сборки: `daee2a090429c2975dcad46f7e36da6d3935d24c` (parent `41b7fba37`, далее `0824c9dd`).
- Worktree ревью: `...\worktrees\c742e4de9e92c489\release-2-58-280-27de1b624364-1d81cabf` (clean на момент проверки).
- Режим: read-only. Деплой/SSH/push не выполнялись; продукт, тесты и общие планы не редактировались. Создан только этот файл (в каноническом checkout).

## 1. Состав и идентичность входов

`git diff --name-status 0824c9dd c3efa89f` — 57 файлов: `services/model_slots.py`, `web/api/routes.py`, 29 файлов `services/*` (рантайм-потребители реестра), `web/app.js`, `web/index.html`, `web/static/app.css`, `tools/ui_model_center_matrix.py`, 2 e2e-хелпера, тесты/фикстуры, evidence, версия и predeploy-отчёт. Ничего другого нет: ни промптов, ни `media/`, ни embedding, ни миграций/DDL, ни новых провайдеров.

Идентичность собранных дельт проверена независимо: `git diff -U0` без строк `diff --git`/`index`/`@@`/`---`/`+++` (нормализация номеров строк), сравнение исходной дельты входа с дельтой в собранном дереве на сборке `3f4e4278d` (до integration-коммита):

| Набор | Source | Assembled | sha256 (мой расчёт) |
| --- | --- | --- | --- |
| backend: `model_slots.py`, `routes.py`, `test_model_connections.py`, `routes_contract.json` | `41b7fba37..50eeeef7` | `daee2a090..3f4e4278d` | `464bca831b9507839427107cdfce5bc1414d54d431df79b40267e917b209c5b7` (50 227 b) |
| frontend core: `app.js`, `app.css`, `ui_model_center_matrix.py` | `41b7fba37..a234efef` | `daee2a090..3f4e4278d` | `b692e1af7655a11121002c5dfffb8e9dfc232b7b2b37dfb83e53ec344be496cb` (34 060 b) |
| `web/index.html` | то же | то же | `48cc4ef6fbfd4784bccfbd1c08bf0bb905ec94ca4ee9479eb679f976e4836e4b` |
| `tests/test_model_routing_ui.py` | то же | то же | `45bce1f21188c54db2f88f9034b3e0abe8b4593025008d8e2d6e5117bbd2f8e0` |
| `tests/test_model_routing_render.py` | то же | то же | `10c76a823a91a103f63731a5d1bc3385e45640e8a6c8336fbf70074e60658cb8` |

Все пары совпали байт-в-байт (5/5). На финальном tip отличия есть только в файлах, которые меняет `08656721e` (FR-1…FR-4 + версия): `tests/test_model_connections.py` +124 строки (FR-3 тест), harness/`tests/test_model_routing_ui.py`/`test_model_routing_render.py` (FR-1/FR-2 проверки), `web/app.js` −6 строк (FR-4, мёртвый computed).

F1 (`daee2a090`) сохранён точно: `git diff 50eeeef7 c3efa89f -- services/model_slots.py` = ровно F1-дельта (7/6), `git diff daee2a09 c3efa89f -- services/model_slots.py` = ровно MRC-03-дельта (436/14). `services/model_slots.py:763-788`: сохранённым подключением считается только `base_url`/`model`/`secret`, `display_name` в одиночку форму primary/reserve не скрывает; `:887-898` при `inherit` очищает и `display_name`. После базы сборки `daee2a09` из `services/` меняется только `model_slots.py`; остальные 29 файлов пришли из уже одобренного `41b7fba37`.

## 2. Версия и границы

- `APP_VERSION = "2.58.280"` (`config/settings.py:3618`); конвенция 5 файлов / 9 замен: `config/settings.py` 1/1, `plans/docs/param-registry-round1025.meta.md` 1/1, `tests/test_q07_field_stats.py` 3/3, `tools/ui_mod_acl_m4b2_status_e2e.py` 3/3, `tools/ui_mod_acl_m4b3_status_e2e.py` 1/1 (`git diff --numstat`).
- В `config/settings.py` изменена только строка версии; иных значений настроек/флагов/лимитов нет.
- `git diff --check 0824c9dd c3efa89f` → exit 0; новых библиотек, z-index-шкал, тем и квот инструкций LLM нет.

## 3. Контракт интеграции (проверено на реальном backend)

- `tests/test_model_connections.py` (610 строк, 12 тестов) гоняет реальный ASGI-клиент: смешанное назначение «роль primary + `connection:<id>` reserve» принимается (200), цепочка `service-main → ui-reserve-model`, токен совпадает с хранимым, delete → inherited (`tests/test_model_connections.py:489-593`).
- Keyless-подключение: создаётся (201), в `connections[]` отдаётся с `has_key=false`/`key_last4=""`, в `choices` задач отсутствует, назначение отклоняется 422. Независимый probe (temp-тест, реальный endpoint): id `ca4e4c41a96`, `in_choices=False`, `PUT /api/model-routing/tasks/factcheck.analysis` → `422 {"detail":"выберите настроенное подключение"}`.
- Секреты: `_connection_view` отдаёт только `has_key`/`key_last4` (`services/model_slots.py:184-198`); секрет — `keys.text_connection_<id>_api_key`; `GET /api/config` исключает реестр и префикс ключей (`web/api/routes.py:666-676`, `:726-731`). Тесты `test_api_connection_crud_acl_and_config_non_leak` проверяют отсутствие полного ключа в телах GET/POST/PUT/DELETE. В браузере (Brave) ни полного тестового ключа, ни `api_key` в DOM/тексте нет.
- ACL: все `/api/model-routing*` требуют `requires_global_admin()`; moderator/user → 403 (тест и probe).
- Delete очищает task- и role-ссылки и возвращает детерминированные `affected_tasks`/`affected_roles` (`services/model_slots.py:1170-1205`), секрет гасится.
- Запрет резерва для `direct.l1` цел (`services/model_slots.py:459-464`, `:948-949`); тест `test_connection_primary_and_reserve_resolve_into_task_chain` проверяет отказ.
- Сохранённое legacy-подключение приоритетнее ссылки (`services/model_slots.py:712-714`) — тест F1 зелёный.
- Реестр: 34 задачи / 33 резерва (`TEXT_TASKS`=34, `_RESERVE_TASKS`=33, `_NO_RESERVE_REASONS={direct.l1}`), дублей нет; AST-тест покрытия потребителей и call sites проходит.

## 4. Прогоны (мои, не из отчёта)

| Команда | Результат |
| --- | --- |
| `pytest tests/test_model_routing_ui.py tests/test_model_routing_render.py tests/test_model_routing_registry_coverage.py tests/test_model_routing_call_sites.py tests/test_model_task_routing.py tests/test_model_connections.py tests/test_webapp_api.py tests/test_factcheck_role_routing.py tests/test_model_role_routing.py -q` | **241 passed** (48.81 s); без render-файла — 240 passed |
| `pytest tests/test_q07_field_stats.py -q` | 10 passed |
| `pytest tests/test_model_connections.py -q` | 12 passed |
| `pytest ... -k "display_name or saved_connection or reset"` (F1) | 14 passed |
| `python -m compileall -q services/model_slots.py web/api/routes.py tools/ui_model_center_matrix.py` | exit 0 |
| `node --check web/app.js` | exit 0 (node v24.16.0) |
| `python -m tests.routes_contract --check` | `CHECK OK` |
| `git diff --check 0824c9dd c3efa89f` | exit 0 |
| `python tools/ui_model_center_matrix.py` (plain, Chromium) | `status=PASS`, `failures=[]`, `task_rows=34`, `mobile_horizontal_overflow_px=0`, `console_errors_*=[]`, все connection-проверки true |
| RED-контроль (temp-копия `web/`: в `applyRoutingMutation` убран GET-fallback) | exit 1, `FAIL`, «desktop: connection was not created» — проверка не тавтологична |

Chromium-прогон harness через PowerShell-пайплайн (`| Select-Object`) дважды дал FAIL на шаге reserve-select; plain-запуск и запуск через `subprocess`/pytest (в т.ч. `capture_output`) — PASS. Воспроизводится только в этом способе вызова, к продукту отношения не имеет, но способ вызова в отчёте лучше не использовать.

## 5. Pre-existing (воспроизведено на базе `0824c9dd`, не связано с релизом)

Запускал те же файлы в worktree production-базы `0824c9dd` (`...\release-2-58-279-...`):

- `tests/test_cfg03_param_audit.py` → **3 failed / 14 passed** и на кандидате, и на базе (тот же набор: `test_visible_dead_knobs_are_exactly_documented`, `test_dynamic_consumer_paths_intact`, `test_counts_and_artifacts`; `674 == 668`).
- `tests/test_tool_chains_round1026.py tests/test_memory_lookup_round1026.py` → **2 failed / 92 passed** на обоих (`assert len(pc.REGISTRY) == 668`, фактически 674). Блоб `services/param_catalog.py` идентичен: `d14365bd507f537e198cb2de89d486d4d2bdccc2`.
- `tests/test_memory_quality_contract_07.py tests/test_memory_communities_migration.py` → **7 failed / 25 passed** на обоих (migration-пины v44 / `migration_steps()==48`).
- `tests/test_dream_worker.py::TestWindowAndBudgets::test_distillations_budget_per_day_and_reset`, `tests/test_webapp_asap_cover_ui_v21.py::TestModulesOneScopedToggle::test_inheritance_and_reset_action` → падают и на базе.

Ни один из этих red не связан с дельтой 2.58.280 (файлы не менялись; `param_catalog.py` байт-идентичен).

## 6. Блокирующее замечание

### F-1 (blocking) — keyless-подключение предлагается в назначениях задачи, хотя backend его отклоняет

- Ожидаемо: подключение без ключа — легальное состояние карточки (FR-2), но оно не referenceable (backend-контракт: `services/model_slots.py:50-52` `configured` требует `api_key`; `:161-168` в каталог попадают только complete-профили; `:943-947` отказ «выберите настроенное подключение»; тест `tests/test_model_connections.py:167-181` — «listed but not referenceable»). Значит UI не должен предлагать его в списках назначения.
- Фактически: `web/app.js:9267-9276` строит `modelTaskConnectionChoices` из **всех** `modelConnections` (фильтр только по уже присутствующим `task.choices`), `:9277-9294` подмешивает эту группу в оба селекта, шаблон — `web/index.html:6161-6192` (`optgroup «Дополнительные подключения»`). Конфигурированные подключения backend уже отдаёт в `task.choices`, поэтому в этой группе на практике остаются только keyless-подключения — то есть группа состоит из заведомо невыбираемых опций.
- Репро (реальный backend, ASGI): создать `POST /api/model-routing/connections` без `api_key` → `201`; `GET /api/model-routing` → `connections[0].id=ca4e4c41a96`, `choices` задачи без него; `PUT /api/model-routing/tasks/factcheck.analysis {"mode":"own","primary":"connection:ca4e4c41a96"}` → `422 {"detail":"выберите настроенное подключение"}`.
- Репро (real DOM, Brave, harness-заглушка с 3 подключениями, одно без ключа): в select «Основное подключение» значения `["", "answers.primary", "answers.reserve", "service.primary", "connection:c00000000a1", "connection:c00000000a2", "connection:c00000000a3"]`, где `c00000000a2` — «Без ключа» (`Ключ не задан`).
- Влияние: владелец выбирает предложенную опцию, сохранение всегда падает 422 с неспецифичным текстом; данные не портятся, но легальный сценарий гарантированно ломается. Тестами не покрыто: harness-заглушка keyless-назначение принимает (`tools/ui_model_center_matrix.py:243-263` + `_conn_by_ref`), поэтому дефект проходит мимо зелёного harness.
- Минимальное исправление: исключить из assignment-choices подключения без ключа (`has_key === false`) — и в `modelTaskConnectionChoices`, и в `reconcileModelTaskDraft`; добавить проверку (source-тест или harness-проверка, что keyless-ссылки нет в options) и привести заглушку к реальному отказу.

## 7. Non-blocking

- **F-2 (test fidelity, связано с F-1).** Заглушка harness: (а) принимает назначение keyless-подключения, тогда как backend отвечает 422; (б) при удалении резервного подключения сохраняет primary (`tools/ui_model_center_matrix.py:326-333`), а реальный backend снимает всё назначение задачи (`services/model_slots.py:1183-1187`, тест `tests/test_model_connections.py:316-332`). Коммит FR-1 честно выровнял формы ответов, но семантика осталась мягче backend. Рекомендация: выровнять заглушку и покрыть резервное удаление.
- **N-1 (evidence accuracy).** `plans/reports/release-2.58.280-combined-predeploy-evidence.md:39-51` — таблица идентичности дельт измерена до integration-коммита (`3f4e4278d`); на финальном tip frontend-core/тестовая дельта отличается на задокументированные в §7 FR-1/FR-2 правки harness. Формулировку стоит привязать к точке измерения; сами числа в отчёте с моими не совпадают (другая нормализация), но идентичность подтверждена моим методом.
- **N-2 (уже известно как OBS-3 backend-ревью, не новое).** `PUT /connections/{id}` возвращает `in_use_by` без фильтра task-id (`services/model_slots.py:1164-1166`), поэтому роль-назначение отобразится как `service`/`answers`, хотя §7 evidence утверждает «`in_use_by` остаётся task-only» (это верно только для GET-списка/снимка). Уже зафиксировано в `review-backend-r1.md`.
- **N-3 (minor).** `key_last4` = `secret[-4:]` (`services/model_slots.py:196`): для ключа короче 4 символов через API виден весь секрет. Доступно только global admin; паттерн совпадает с существующим `secret_last4` legacy. Не блокирует.
- **N-4 (minor).** Группа «Модели и группы» содержит и `connection:<id>` (backend отдаёт подключения в `task.choices`), а `modelTaskChoiceLabel` для них не помечен `is_connection` — подпись «модель · провайдер». Косметика.

## 8. UI (Browser Use, независимо)

Реальный Brave (viewport 1578x865, без эмуляции устройства), локальный harness-стаб (не production):
- карточка `.model-connections` одна; строки: «Провайдер A» `Ключ: ••••1234`, «Без ключа» `Ключ не задан`, «Провайдер B» `Ключ: ••••5678`; `task_rows=34`; горизонтального переполнения нет;
- drawer задачи открывается, «Своя модель» доступна, оба селекта и подсказка на месте; цепочка-превью «общая служебная цепочка»;
- модалка «Новое подключение»: `role=dialog`, `aria-modal=true`, `aria-label="Новое подключение"`, поля «Название / Адрес сервера (base_url) / Модель / API-ключ», ключ `type=password`, `autocomplete=new-password`, `value=""`;
- полных тестовых ключей нет ни в `innerText`, ни в `outerHTML`;
- мобильная геометрия отдельно не перепроверялась в Brave (эмуляция viewport не применялась); её покрывает Chromium-harness `mobile_horizontal_overflow_px=0` и предыдущее Browser-Use ревью frontend-кандидата `a234efef2`; после `a234efef2` разметка менялась только на 5 строк заметки резерва (`web/index.html:6192-6196`, F1), CSS не менялся.

## 9. Непретензии

- Push, deploy, SSH, production identity/effective-state и post-deploy проверки не выполнялись. Production остаётся на `0824c9dd` (2.58.279).
- Реальный backend проверялся ASGI-клиентом на тестовом кэше, не на production-БД.
- Смешанное назначение и удаление проверены на реальных эндпоинтах, но не в браузере против production-инстанса.
