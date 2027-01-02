# M6 static invariants — candidate `85ced0a318d4eeef8d93bab74060903e65863749`

Дата: 2026-12-25. Ветка: `mod-acl-ux-01-resume-2027-01-02`.
База продукта: `2fac582f4a396117e5c48cc0f217fe62ec74eadc` (2.58.392); исходный resume-проход базировался на 2.58.389.
Проверка — чтение активного кода и целевые тесты кандидата; это не
production-наблюдение.

## MAC-S17-726: один каталог, один resolver, одна ролевая ACL, существующие storage

### Один каталог модулей

- Единственный серверный каталог: `services/module_registry.py:MODULE_REGISTRY`
  (`ModuleSpec`, `_register`, `validate_registry`, `registry_for_frontend`).
- API отдаёт карточки только через `registry_for_frontend`
  (`web/api/routes.py:923-924`), состояние capability — из реестра и
  `chat_params.resolve_module_capability` (`web/api/routes.py:610-640`).
- Во фронтенде нет второго каталога: `web/app.js:952` прямо фиксирует, что
  `WS_MODULES` — рантайм-кэш ответа `registry_for_frontend`; статический
  массив `MODULES` удалён (см. комментарий `services/module_registry.py:411-413`
  и `web/app.js:25624-25627`).
- Тесты реестра/каталога в `test-output/pytest-m6-m5-m4.txt`:
  `tests/test_asap8_v6_p1_d11_registry.py` (регистрация модулей и master,
  дефолты, kill-switch, отсутствие сотни карточек, payload для фронта) и
  `tests/test_asap8_f5_module_truth.py` (реальные runtime-гейты, отсутствие
  фейкового родительского summary-гейта).

### Один effective resolver на capability

- Канонический resolver: `services/chat_params.py:resolve_capability`
  (единая семантика GLOBAL default → CHAT override, emergency kill-switch,
  separate axes) и тонкие адаптеры
  `resolve_module_capability` / `resolve_gate_capability`.
- Потребители вызывают его, а не собственную копию приоритета:
  `services/feature_gates.py`, `services/permsoc.py`, `services/mca_gates.py`,
  `web/api/routes.py`; `services/universal_capabilities.py` читает
  `MODULE_REGISTRY` как каталог, не заводя свой resolver.
- `tests/test_mod_acl_ux_m2_resolver.py::test_one_resolver_no_second_gateway`
  подтверждает одинаковый `desired`, `chat_state` и `source` для модульного
  и gate-домена на одном входе.
- Межчатовые/consumer/inflight проверки: `test_mod_acl_ux_m2_consumers.py`,
  `test_mod_acl_ux_m2_runtime_edges.py`, `test_mod_acl_ux_m2_tristate_write.py`,
  `test_mod_acl_ux_m2_inflight.py`, `test_mod_acl_ux_01_m21_gates.py`,
  `test_mod_acl_ux_01_m21_adapters.py` — 122 passed (`test-output/pytest-m2.txt`).

### Одна ролевая ACL

- Канонические предикаты: `web/api/deps.py` — `user_is_global_admin`
  (role_type `global_admin` / legacy `admin` / wildcard), `user_has_permission`,
  `requires_permission`, `requires_global_admin`, `can_edit_param`,
  `can_view_key_value`; разбор role_type — `services/roles.role_type_of`.
- В кандидате `85ced0a31` локальный `_is_global_admin` в `web/api/routes.py`
  заменён делегированием в `web.api.deps.user_is_global_admin` (fail-closed
  сохранён); структурная страховка добавлена в
  `tests/test_mod_acl_ux_01_m1_acl_false_403.py::TestNoLocalAdminCopy::test_routes_admin_helper_delegates_to_canonical_guard`.
- `web/api/memory_agi.py` больше не содержит локальной копии проверки: все
  эндпоинты идут через `_require_global_admin` → `deps.user_is_global_admin`
  (`TestNoLocalAdminCopy::test_memory_module_has_single_canonical_guard`).
- `web/api/chat_lore.py::_is_global_admin` делегирует в
  `deps.user_is_global_admin` (плюс прежний shortcut `settings.ADMIN_USER_ID`),
  `web/api/shop.py::_is_global_admin` использует
  `services.chat_access.is_admin_with_cache` → общий предикат
  `services.roles.is_effective_global_admin_role`, `services/effect_authority.py`
  — `services.roles.access_for(...).is_global_admin`; это адаптеры одного
  канона, а не отдельные правила.
- `services/access_preview.py` зеркалит каноническое правило для preview;
  `tests/test_webapp_access_effective.py` и
  `tests/test_mod_acl_ux_01_m1c_prompt_chat_acl.py` подтверждают совпадение.
- Границы local admin/DM/чужого чата и секретов проверены в
  `tests/test_mod_acl_ux_01_m1_acl_false_403.py`, `tests/test_mod_acl_ux_m4c_acl_hardening.py`,
  `tests/test_webapp_access_write_safety.py`, `tests/test_dm_access.py`.

### Существующие storage

- Диф кандидата относительно `ab2b59349` не меняет SQL-схему, миграции и
  `services/database.py`: `git diff --name-only ab2b59349..HEAD -- '*.sql'
  services/database.py services/migrations/` — пусто (по состоянию на
  `85ced0a31`).
- Capability/параметры читаются через существующие `services/chat_params.py`
  и `services/config_cache.py`; новых таблиц/параллельных хранилищ нет.
  Сохранённые `false` не переписываются (`test_stored_explicit_false_is_never_rewritten`).

## Команды и результаты

```
ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_mod_acl_ux_m5b_shared_review.py \
  tests/test_mod_acl_ux01_exp_fix_semantic_checkpoint.py \
  tests/test_mod_acl_ux_m5c_corrective_e2e.py \
  tests/test_asap8_v6_p1_d11_registry.py \
  tests/test_asap8_f5_module_truth.py \
  tests/test_mod_acl_ux_01_m3_module_routes.py \
  tests/test_mod_acl_ux_01_m4_catalog.py \
  tests/test_mod_acl_ux_01_m4_module_params.py
```

Результат: `89 passed, 5 skipped, 2 warnings in 13.00s`
(`test-output/pytest-m6-m5-m4.txt`; 5 skipped — Playwright-браузерные тесты
`m5c_corrective_e2e` в окружении без browser-фикстуры, они отдельно
покрыты rendered-прогонами `ui/catalog` и `ui/status`).

## Ограничения

- Статическая инвариантная проверка и изолированные тесты; production-деплой
  и живая TMA-сессия не выполнялись. Параллельных владельцев истины в
  затронутых M1/M2/M4/M6 путях не найдено; исторические адаптеры вне
  затронутого контура не переписывались.

## Перепроверка 2027-01-02 (интеграция с production-базой 2.58.392)

Кандидат пересобран merge-коммитом `85ced0a318d4eeef8d93bab74060903e65863749`
поверх production-базы `2fac582f4a396117e5c48cc0f217fe62ec74eadc` (2.58.392,
`release/2.58.392-p0`) с сохранением всех прежних коммитов ветки; добавлен
production activity provider для MAC-S2-AX-05 (см. `m2-activity-provider.md`).
Все команды ниже перепройдены на `85ced0a31`; актуальные логи — в
`test-output/` этого каталога. Исходные ограничения о симуляции и отсутствии
production live сохраняются. Статусы карты, разделение обязательной
симуляции и опционального live, а также оставшиеся REVIEW/PENDING —
в `reconciliation-2027-01-02.md`.
