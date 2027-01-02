# M1 ACL audit supplement — candidate `85ced0a318d4eeef8d93bab74060903e65863749`

Дата: 2026-12-25. Ветка: `mod-acl-ux-01-resume-2027-01-02`.
База продукта/выкат: `2fac582f4a396117e5c48cc0f217fe62ec74eadc` (2.58.392); исходный resume-проход базировался на 2.58.389.
Это дополнение к аудиту M1, а не замена независимого ревью. Проверки ниже —
изолированная симуляция на реальном FastAPI-приложении, реальных guard'ах,
резолверах и хранилищах с синтетическими Telegram initData и стабом кэша/PG;
это не production-лог и не живая TMA-сессия.

## 1. Ошибочные 401/403 и причина

Исходный дефект M1: локальная копия проверки админа в `web/api/memory_agi.py`
не учитывала `role_type=global_admin` без legacy-имени роли `admin`, поэтому
такая идентичность получала 403 на memory/embeddings. В кандидате локальная
копия удалена; проверка идёт через канонический
`web.api.deps.user_is_global_admin` (и общий `_require_global_admin`).

Подтверждение на кандидате:
- `tests/test_mod_acl_ux_01_m1_acl_false_403.py::TestNoLocalAdminCopy::test_memory_module_has_single_canonical_guard`
  — в `web/api/memory_agi.py` нет `def _is_global_admin`, импортируется
  `web.api.deps`, все memory-эндпоинты идут через `_require_global_admin`.
- `tests/test_mod_acl_ux_01_m1_acl_false_403.py::TestCanonicalAdminGetsAccess::test_role_type_global_admin_gets_200`
  — `role_type=global_admin` без legacy-имени и без wildcard получает 200
  на `/api/memory/stats` и `/api/memory/embeddings`.
- `tests/test_webapp_request_status_log.py::TestDenialsAreVisible::test_403_logs_one_line_with_path_status_and_user`
  — реальный `/api/admins` для роли `user`: 403; ровно одна строка
  `[api-status]` с `request_id`, `method`, `path=/api/admins`, `status=403`,
  `user`, `auth=ok`, `role=user`, `scope=global`,
  `guard=web.api.deps.requires_permission`, `reason=permission_denied`;
  `X-Request-ID` совпадает с `request_id`; initData, токен, cookie, query,
  bearer и подпись в строку не попали.
- `tests/test_webapp_request_status_log.py::TestDenialsAreVisible::test_403_not_global_admin_reason`
  — 403 `not_global_admin` с `guard=web.api.deps.requires_global_admin`.
- `tests/test_webapp_request_status_log.py::TestDenialsAreVisible::test_403_vector_memory_guard_and_chat_scope`
  — API-трасса Embeddings: `/api/memory/embeddings`, `scope=chat`, guard
  `web.api.memory_agi._require_global_admin`, `reason=not_global_admin`,
  request_id связан с `X-Request-ID`.
- `tests/test_webapp_request_status_log.py::TestDenialsAreVisible::test_401_missing_init_data_reason_without_user`
  и `test_401_expired_init_data_has_reason` — 401 без подмены на 403/503,
  с причиной `missing_init_data` / `init_data_expired`.
- `tests/test_mod_acl_ux_01_m1_predicate.py::TestAccessStates::test_four_states_are_pairwise_distinct`
  — 401/403/404/503 различаются в одном прогоне на реальном приложении.
- `tests/test_mod_acl_ux_01_m1_predicate.py::TestAccessStates::test_401_stale_tma_auth_date`
  — просроченный TMA `auth_date` даёт 401 `init data expired`.
- `tests/test_mod_acl_ux_01_m1_predicate.py::TestAccessStates::test_503_backend_unavailable_under_valid_admin`
  — при недоступном backend валидный админ получает 503 с причиной PostgreSQL,
  а не 403 «нет доступа».

## 2. Штатные отказы и границы ролей

- `tests/test_mod_acl_ux_01_m1_predicate.py::TestAccessStates::test_analytics_and_oversight_endpoints_require_global_admin`
  — параметризовано по `/api/analytics/usage/latest`,
  `/api/analytics/usage/summary`, `/api/analytics/prices`,
  `/api/oversight/summary`, `/api/oversight/processes`: global admin 200,
  обычный пользователь 403.
- `tests/test_mod_acl_ux_01_m1_acl_false_403.py` — global_admin role_type 200;
  legacy admin 200; wildcard 200; local admin и обычный user 403; отсутствие
  или битая подпись initData 401; local admin чата A не получает чат B и
  глобальный memory API.
- `tests/test_acl_global_admin_role_permission_gate.py` — role_type
  `global_admin` проходит section-гейты; custom-роль без права `access`
  получает 403; custom с секцией `access` — 200; plain user и неизвестный id —
  403; отсутствие/битая подпись — 401; legacy `admin` — 200.
- `tests/test_mod_acl_ux_m4c_acl_hardening.py` — на всех защищённых write-маршрутах
  non-global 403, отсутствие initData 401, effective global admin (owner,
  role_type global_admin, wildcard) не 403; legacy `admin` с пустыми правами
  не 403; read-пути остаются section-gated.
- `tests/test_mod_acl_ux_01_m1c_prompt_chat_acl.py::TestDef02GlobalAdminEditsWithoutWildcard`
  — MAC-DEF-02: global_admin без wildcard сохраняет глобальный параметр
  `POST /api/config` (200 и значение в `GET`), активирует глобальный промпт
  при `chat_id=None` без 403; custom-роль без `param.*`/`key.*` получает 403;
  полное значение секрета категории `keys` остаётся замаскированным;
  401 не смешивается с 403.
- `tests/test_mod_acl_ux_01_m1c_prompt_chat_acl.py` — resource-based матрица
  промптов: запрет версий/исходника/diff/baseline, скрытие контента при
  chat override, запрет чужой истории, запрет записи/rollback/reset без права;
  default matrix и global admin не затронуты.
- `tests/test_webapp_access_effective.py` — effective разрешение по слоям
  role/chat_override/chat_matrix; role_type global_admin без wildcard проходит
  section-гейты и `param.*`, полный секрет остаётся строгим; custom-без-права
  denied.
- `tests/test_webapp_access_write_safety.py::TestEmbeddingsGuard` — 401 без
  initData; 403 для moderator/local admin/user; 200 для global admin.
- `tests/test_webapp_access_write_safety.py::TestAuditRead` — аудит: 401/403,
  filter/limit, malformed rows, чужой DM 403 и свой DM 200, отсутствие секрета
  и промпта в аудите, 503 при недоступном PG.
- `tests/test_dm_access.py::test_global_admin_foreign_dm_denied` — глобальный
  админ не получает чужой личный чат (`can_access_chat(chat_id)` False);
  свой DM доступен; `test_dm_not_owner_for_foreign_positive_chat` — обычный
  пользователь не получает чужой DM.
- `tests/test_webapp_deps.py::TestGroupOriginLaunchContext` — подписанный
  запуск и `X-Chat-Id` не расширяют доступ: non-admin privileged write 403,
  чужой чат/DM не открываются, права local admin в группе и private launch
  совпадают; `TestInitDataValidation` — валидная/битая/просроченная подпись.

## 3. Исправления guard/frontend в кандидате

- `web/api/deps.py`: единый канонический `user_is_global_admin` /
  `user_has_permission` / `can_edit_param`; MAC-DEF-02 разрешает
  `role_type=global_admin` сохранять глобальный не-секретный параметр и
  активировать глобальный промпт; `can_view_key_value` остаётся строгим.
- `web/api/memory_agi.py`: удалена локальная копия проверки; trace/guard
  отражаются в строке запроса.
- `web/api/routes.py`: локальный `_is_global_admin` (фильтр событий ленты
  логов) заменён делегированием в `web.api.deps.user_is_global_admin`
  (fail-closed сохранён); структурный тест
  `TestNoLocalAdminCopy::test_routes_admin_helper_delegates_to_canonical_guard`.
- `services/access_preview.py`: зеркалит каноническое правило для preview.
- `web/request_status.py`: одна R17-safe строка на non-2xx под `/api/*`,
  allowlisted поля, request id, endpoint, effective role, scope, guard, reason;
  секреты/подписи/query не логируются.
- `web/api/analytics.py` и `web/app.js`: ссылка на полную трассу вызова
  (`?correlation_id=...`) ведёт в существующий viewer; ошибка 403 на
  `/api/config` очищает ранее загруженный каталог/кэш и скрывает карточки.
- `web/app.js`: при `configErrorStatus === 403` `filteredModules` возвращает
  пустой список; `loadConfig` очищает `configItems`, `configGroups`,
  `configVersion++`, `modules`, `_f4Registry`, `_f3RegistryApplied`,
  `moduleRunsCache`.

## 4. Таблица прав до/после (по проверкам кандидата)

| Роль / сценарий | До (дефект/контракт) | Кандидат |
|---|---|---|
| `role_type=global_admin` без wildcard: memory/embeddings | 403 из-за локальной копии guard (дефект baseline M1) | 200; guard канонический |
| `role_type=global_admin` без wildcard: analytics/oversight | путь `requires_global_admin` (не локальный ACL) | 200; обычный user 403 |
| `role_type=global_admin` без wildcard: глобальный param/prompt | 403 на записи (MAC-DEF-02) | 200; значение читается; prompt активируется |
| `role_type=global_admin` без wildcard: секрет `keys.*` | полное значение не отдаётся | маска сохранена; нет права на ключ — не редактируется |
| legacy `admin` (role_type NULL) | 200 | 200 без регрессии |
| wildcard custom | 200 | 200 без регрессии; custom без `access` — 403 |
| custom без `param.*`/`key.*` | 403 | 403 |
| local admin чата / обычный user | 403 на глобальных API | 403; чужой чат/DM недоступен |
| отсутствие/битая подпись initData | 401 | 401 с причиной `missing_init_data` / `invalid_init_data` |
| просроченный TMA `auth_date` | 401 | 401 `init_data_expired` |
| PG недоступен под валидным админом | 503 | 503 с причиной PostgreSQL, не 403 |
| неизвестный маршрут / отсутствующий ресурс | 404 | 404, отличим от 401/403/503 |

## 5. Команда и результат

```
ADMINBOT_SKIP_DOTENV=1 /scratch/r05-venv312/bin/python -m pytest -q \
  tests/test_webapp_request_status_log.py \
  tests/test_mod_acl_ux_01_m1_acl_false_403.py \
  tests/test_mod_acl_ux_01_m1_predicate.py \
  tests/test_acl_global_admin_role_permission_gate.py \
  tests/test_mod_acl_ux_m4c_acl_hardening.py \
  tests/test_webapp_access_effective.py \
  tests/test_webapp_access_write_safety.py \
  tests/test_mod_acl_ux_01_m1c_prompt_chat_acl.py \
  tests/test_webapp_access_matrix_read.py \
  tests/test_dm_access.py \
  tests/test_pipeline_analytics_asap4.py \
  tests/test_webapp_oversight_api.py \
  tests/test_webapp_analytics_api.py \
  tests/test_webapp_deps.py::TestInitDataValidation \
  tests/test_webapp_deps.py::TestGroupOriginLaunchContext
```

Результат: `552 passed, 2 warnings in 50.62s` (логи приложены в
`test-output/pytest-m1.txt`). Отдельно зафиксирован известный baseline-сбой
`tests/test_webapp_deps.py::TestFrontNoContext::test_retry_binds_self_and_config`
— он не относится к ACL и отсутствует уже на родительском коммите и на базе
`ab2b59349` (см. `test-output/pytest-baseline-failure.txt`), поэтому в данный прогон
не включался как ложный зелёный.

## 6. Явные ограничения

- Это симуляция через реальные FastAPI handlers/deps/guard'ы с синтетической
  подписью Telegram и стабом кэша/PG; production-сессия Telegram и реальный
  production-лог не использовались (owner directive 2026-12-24 разрешает такую
  functional acceptance, но требует честного разделения simulation/real).
- Исторические production-логи ошибочного 403 до появления request-id
  отсутствуют; воспроизведение дефекта и исправление подтверждены тестами на
  кандидате, а не выдаются за production-наблюдение.
- Поля `MAC-S4-161`, `MAC-AC-06`, `MAC-S10-11`, `MAC-S10-12`, `MAC-S15-10`,
  `MAC-S4-157` в карте имеют `live_required=true`; в gate стадии `review`
  для них требуется proof type `live|ui|provider`. Здесь использован честный
  тип `test`, поэтому gate review-stage может вернуть policy mismatch; это
  не повод подменять тип на `live` или объявлять production-проверку.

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
