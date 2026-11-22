# MOD-ACL-UX-01 - M4C C3 "Запись, 409, audit, recheck": независимое ревью R1

- Дата: **2026-11-22**, роль Reviewer, режим **read-only по продукту/тестам/карте/очереди**.
  Изменён только этот артефакт (коммит в planning `master`). Деплой/SSH/LLM не вызывались,
  `progress_scope.json` и `workflow_state.md` не менялись, VERIFIED не заявлялся.
- Кандидат R1: **`7b242bde1301613ca137445a927cc51cde40e43c`**; актуальный tip R1.1:
  **`0f808810d92fcb9116e2549c8106b5f360b9229c`** (parent `7b242bde1`), ветка `feat/mod-acl-m4c3`,
  база **`f232a3a30a79c074fc3d7fa75d8aa947720d76a4`** / 2.58.233, версия **2.58.234**.
- Контракт: `plans/features/mod-acl-ux-01/evidence/m4c/c3-contract-2026-11-22.md` (master `09e62ff7a`).
- Проверенные коммиты: C3a `d4b9b190e`, C3b `a56713509`, follow-up `7b242bde1`, C3.1 `0f808810d`.

## 0. Вердикт R1.1 (актуальный, C3.1): APPROVED_FOR_RELEASE_PREPARATION

Точечное ре-ревью correction set `7b242bde1..0f808810d` по C3-R1-B01/N01.
R1-вердикт ниже сохранён как исторический; актуальный вердикт - этот блок.

```json
{
  "schema": "mod-acl-ux-01/m4c-c3-review/1.1",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "supersedes": "R1 NEEDS_FIXES (C3-R1-B01)",
  "candidate": {
    "sha": "0f808810d92fcb9116e2549c8106b5f360b9229c",
    "parent": "7b242bde1301613ca137445a927cc51cde40e43c",
    "base": "f232a3a30a79c074fc3d7fa75d8aa947720d76a4",
    "branch": "feat/mod-acl-m4c3",
    "version": "2.58.234"
  },
  "finding_status": {
    "C3-R1-B01": "RESOLVED",
    "C3-R1-N01": "RESOLVED",
    "C3-R1-N02": "OPEN_BACKLOG",
    "C3-R1-N03": "OPEN_BACKLOG",
    "C3-R1-N04": "OPEN_BACKLOG",
    "C3-R1-N05": "OPEN_BACKLOG",
    "C3-R1-N06": "OPEN_BACKLOG",
    "C3-R1-N07": "OPEN_BACKLOG",
    "C3-R1-N08": "OPEN_BACKLOG"
  },
  "blockers": [],
  "verification": {
    "diff_scope": "7 files, +252/-18: routes.py recheck closure, tests (+161), F8 re-pin, evidence. pg_db/access_preview/permissions/deps/web-ассеты/services.access/chat_params/tools не менялись",
    "b01_partial_legacy": "200, writes=2 при неизменных правах",
    "b01_partial_newform": "200, writes=2",
    "b01_partial_hidden": "200, writes=2",
    "b01_real_revoke": "403 denied, writes=1, keys=[partial_key]",
    "b01_request_time_deny": "403 до записи, writes=0 (fresh snapshot, обхода нет)",
    "n01_inherit_revoke": "403 denied, writes=1",
    "n01_inherit_unchanged": "200, writes=2 (ровно один retry, expected_updated_at=None)",
    "complete_row_sanity": "200, writes=2 (полная строка не регрессировала)",
    "pins": {
      "PG_DB_SHA256_B07": "469775c2a363f5550e80a10b6717cec62c7cc7fce541bbc0a9e34f0437dc9dcd",
      "ROUTES_SHA256_F11": "9ac3a8a60fe85eb4ca9af20f2e2be0c3b84b12a23b6c03fa6690ae41a3d4f4bf"
    },
    "route_set": {"api_router": 76, "access_router": 21, "c2_write_routes": 10, "changed": false},
    "ddl": "62 statements; только CHECK += access; SQLite 48; без таблиц/колонок/индексов",
    "tests": {
      "c3": "71 passed",
      "focused": "576 passed, 0 failed",
      "c1": "17 passed",
      "c2": "124 passed",
      "hardening": "63 passed",
      "f11": "33 passed",
      "pin_guard": "4 failed на candidate и на базе f232a3a (те же node-ids) - pre-existing",
      "node": "C3/C1/C2/editor/admins OK; node --check rc=0",
      "py_compile": "rc=0",
      "e2e": "C3 5 viewport PASS 0 failures; C1 PASS 0; C2 PASS 0; B1/B2/B3 OK"
    }
  },
  "rfl": [
    "натуральный двухоконный 409 и натуральный отзыв в середине долгого запроса",
    "реальная local_admin TMA-сессия для embeddings-403",
    "live TMA не проверялась (локальный стенд)"
  ],
  "limitations": [
    "PostgreSQL в ревью-окружении нет: DDL/транзакции не исполнялись на живом PG (без изменений с R1)",
    "production-данные не читались, SSH не вызывался",
    "VERIFIED не заявлялся, деплой не выполнялся",
    "N02-N08 остаются backlog, не блокируют C3"
  ]
}
```

B01 закрыт: `entry["raw_value"]` в recheck, partial legacy/new-form проходят при неизменных правах,
реальный отзыв по-прежнему 403 без второй записи; request-time отказ остаётся до записи.
N01 закрыт: recheck передаётся при `settings_overrides or inherit_keys`, inherit-ключи проверяются
через `can_edit_param`; отзыв -> 403/1, неизменные права -> ровно один retry -> 200/2.
F8 re-pin `9ac3a8a6...` совпадает с байтами `web/api/routes.py`; `B07`, DDL, route-set, C2-инварианты
и `access_preview.py` не изменились. RFL остаются RFL и не назначаются owner QA. C3 готов к
подготовке релиза 2.58.234; деплой и VERIFIED - вне этого артефакта.

## 0-R1. Вердикт R1 (исторический, до C3.1): NEEDS_FIXES

```json
{
  "schema": "mod-acl-ux-01/m4c-c3-review/1",
  "verdict": "NEEDS_FIXES",
  "candidate": {
    "sha": "7b242bde1301613ca137445a927cc51cde40e43c",
    "base": "f232a3a30a79c074fc3d7fa75d8aa947720d76a4",
    "branch": "feat/mod-acl-m4c3",
    "version": "2.58.234",
    "commits": ["d4b9b190e", "a56713509", "7b242bde1"]
  },
  "contract": {
    "path": "plans/features/mod-acl-ux-01/evidence/m4c/c3-contract-2026-11-22.md",
    "master_commit": "09e62ff7a"
  },
  "row_status": {
    "MAC-S4-176": "NEEDS_FIXES",
    "MAC-S8-505": "VERIFIED_ELIGIBLE",
    "MAC-S8-506": "VERIFIED_ELIGIBLE",
    "MAC-S8-523": "VERIFIED_ELIGIBLE",
    "MAC-S8-524": "VERIFIED_ELIGIBLE",
    "MAC-S10-17": "NEEDS_FIXES",
    "MAC-S15-08": "VERIFIED_ELIGIBLE",
    "MAC-S8-LEG-01": "VERIFIED_ELIGIBLE"
  },

  "blockers": [
    {
      "id": "C3-R1-B01",
      "class": "IN_SCOPE",
      "severity": "medium",
      "title": "recheck использует нормализованный snapshot вместо raw: ложный 403 на retry для partial override",
      "sources": [
        "c3-contract-2026-11-22.md §7.1 (recheck - те же функции/условия, что в начале запроса)",
        "MAC-S4-176", "MAC-S10-17"
      ],
      "where": [
        "web/api/routes.py:1092-1098 (_recheck_config_chat_rights: entry.value)",
        "web/api/routes.py:1010-1012 (первый guard: db_overrides raw)",
        "services/access.py:487-505 (effective_matrix наследует отсутствующие поля из base)",
        "services/access.py:224-231 (snapshot.value нормализован; raw_value добавлен C3)"
      ],
      "expected": "recheck воспроизводит решение request-time guard: при неизменных правах повторная запись выполняется",
      "actual": "для partial override (legacy only-view / hidden-only / new-form только view_roles) нормализованный value теряет унаследованные edit_roles: can_edit_param=false, 403 details.code=denied, message=права изменены во время сохранения, второй записи нет",
      "reproduction": "probe: global param_permissions[limits.search_max_symbols]={view_min_role:moderator}; chat grant local_admin на -1001234567890; права неизменны; первый set_chat_params бросает ChatParamsConflict; POST /api/config (chat, local_admin) -> 403, writes=1; function-level: effective_matrix(raw)=edit[local_admin] vs effective_matrix(snapshot.value)=edit[]",
      "trigger_condition": "наличие partial-строки override для каталогового ключа; для полных строк (3 legacy поля / оба новых) расхождения нет (перебор форм выполнен)",
      "impact": "fail-closed: легитимное сохранение отклоняется с неверной причиной, восстанавливается после перечитывания; утечки/эскалации нет",
      "fix": "использовать raw_value (как в GET-матрице после follow-up 7b242bde1) либо вычислять матрицу тем же raw-входом, что первый guard; добавить тест recheck на partial legacy/partial new-form",
      "production_trigger_frequency": "не проверена: доступ к production param_permissions в этом ревью не выполнялся (без SSH); текущий UI пишет полные строки"
    }
  ],

  "nonblocking": [
    {
      "id": "C3-R1-N01",
      "class": "CONTRACT_SCOPED_RESIDUAL",
      "severity": "low-medium",
      "title": "inherit-only retry не вызывает recheck",
      "evidence": "probe: POST /api/config {mode:inherit} при отзыве прав после ChatParamsConflict -> 2 записи, 200; recheck=None, т.к. settings_overrides пуст",
      "contract": "§7.1 ограничивает recheck набором settings_overrides; строка MAC-S4-176 требует перепроверки в доступных write/retry-путях",
      "recommendation": "в том же исправлении передавать recheck при settings_overrides ИЛИ inherit_keys и проверять оба множества",
      "disposition": "не блокер по букве контракта; исправить вместе с B01"
    },
    {
      "id": "C3-R1-N02",
      "class": "BACKLOG_ONLY",
      "severity": "low",
      "title": "403 из recheck после сохранения промптов не сообщает applied",
      "evidence": "код: _write_prompt_items коммитит раньше; ChatParamsConflict -> recheck -> HTTPException(403) не проходит через partial_save-ветку (routes.py:1145-1163)",
      "impact": "клиент видит нет прав без списка уже сохранённых промптов; данные не теряются, повтор после перечитывания",
      "disposition": "backlog, отдельная honesty-правка"
    },
    {
      "id": "C3-R1-N03",
      "class": "BACKLOG_ONLY",
      "severity": "cosmetic",
      "title": "В сводке audit нет пробела после Последнее изменение:",
      "evidence": "рендер 1440 и 390 (Browser Use): Последнее изменение:Audit · id 5885953495 · ...; строка новая в C3 (index.html:11798-11803)",
      "disposition": "backlog/полировка, однострочная правка"
    },
    {
      "id": "C3-R1-N04",
      "class": "BACKLOG_ONLY",
      "severity": "low",
      "title": "тач-цели #/access/local на 390 меньше 44 px",
      "evidence": "измерено: summary 315x40, Сбросить в наследование 172x33; существующие C1/C2 кнопки модала 74x33 и 96x38 - тот же pre-existing паттерн",
      "contract": "§9.1 #/access/local: тач >=44",
      "disposition": "backlog (shared с C1/C2), не блокер C3"
    },
    {
      "id": "C3-R1-N05",
      "class": "BACKLOG_ONLY",
      "severity": "low",
      "title": "chat_admin upsert с той же ролью пишет access-строку before==after",
      "evidence": "web/api/access.py:464-483: no-op не выделен; в §6.2 no-op-перечень не включает chat_admin",
      "disposition": "backlog"
    },
    {
      "id": "C3-R1-N06",
      "class": "BACKLOG_ONLY",
      "severity": "info",
      "title": "inventory.json привязан к C3a SHA",
      "evidence": "перегенерация на tip: routes=140, unmatched=74, guarded_without_catalog=0, catalog_without_guard=2 - совпадает; отличается только generated_from_sha (d4b9b190e vs 7b242bde1)",
      "disposition": "backlog: перегенерировать при следующем касании"
    },
    {
      "id": "C3-R1-N07",
      "class": "BACKLOG_ONLY",
      "severity": "low",
      "title": "rollback на 2.58.233 покажет access-строки в lore/oversight сырым JSON",
      "evidence": "базовый services/chat_lore_store.py:HISTORY_SQL выбирает все field без фильтра; откат совместим по данным, metadata без секретов",
      "disposition": "уточнить в rollback-плане; не блокер"
    },
    {
      "id": "C3-R1-N08",
      "class": "BACKLOG_ONLY",
      "severity": "low",
      "title": "expect_absent INSERT без ON CONFLICT",
      "evidence": "services/access.py INSERT_PERM_RETURNING_SQL: конкурентный дубль может дать исключение -> 503 вместо 409; матрица не под _acl_mutation_lock",
      "disposition": "backlog (single-process административный поток)"
    }
  ],
  "ddl": {
    "statements_total": 62,
    "changed": "только CHECK chat_lore_history.field += access (DROP CONSTRAINT IF EXISTS + ADD, superset)",
    "new_tables_columns_indexes": 0,
    "sqlite_schema_version": 48,
    "sqlite_has_chat_lore_history": false,
    "superset_simulation": "SQLite: все старые значения + access проходят; неизвестное значение отклоняется; повторный старт копирует 11 строк без потерь",
    "pg_execution": "не выполнялась (нет PostgreSQL в ревью-окружении); доказательство - superset-свойство + тесты + симуляция"
  },
  "security": {
    "escalation": "не обнаружено: 5 мутаций ролей/админов остаются requires_global_admin; новые DELETE/GET - global admin; S1/S2-инварианты без изменений",
    "audit_leak": "allowlist builder отклоняет лишние поля; parse_event отбрасывает неизвестные; sentinel prompt/value/last4/raw key отсутствуют; malformed:true не скрывает факт",
    "audit_fail_closed": "вставка на коннекте транзакции мутации; fake-rollback и source подтверждают; ошибка -> 503 без изменения",
    "auth_reads": "audit GET: 401 без initData, 403 non-admin/чужой ЛС, 200 global admin (в т.ч. группа); 503 при недоступном PG",
    "second_acl_store": "нет: revision - pure sha256, audit - существующая chat_lore_history, override - существующий perm_overrides",
    "c2_frozen": "services/access_preview.py, services/permissions.py, web/api/deps.py, tools/ui_mod_acl_m4c1/m4c2 - байт-идентичны базе",
    "routes": "@api_router 76/76; @access_router 19 -> 21 (DELETE chat override, GET audit); C2 write-route 9 -> 10 с NOTE в тесте",
    "lore_oversight": "field=access исключён SQL-фильтром и на двух call-site; manage.py audit читает только chat_params"
  },

  "pins": {
    "PG_DB_SHA256_B07_expected": "469775c2a363f5550e80a10b6717cec62c7cc7fce541bbc0a9e34f0437dc9dcd",
    "PG_DB_SHA256_B07_actual_candidate_bytes": "469775c2a363f5550e80a10b6717cec62c7cc7fce541bbc0a9e34f0437dc9dcd",
    "ROUTES_SHA256_F11_expected": "71d837c247f2e7be999f583dc91516bd19222276572c0be07c62dbe1c4479e76",
    "ROUTES_SHA256_F11_actual_candidate_bytes": "71d837c247f2e7be999f583dc91516bd19222276572c0be07c62dbe1c4479e76",
    "route_set_changed": false,
    "repin_deliberate": true
  },
  "checks_executed": {
    "python_c3": "63 passed (test_acl_audit + test_webapp_access_write_safety + test_acl_legacy_inventory)",
    "focused": "568 passed (C3a set + api/config_cache/roles_admin/permissions/diagnostic/deps/matrix/F8)",
    "c1": "17 passed", "c2": "124 passed", "hardening": "63 passed",
    "f11": "33 passed",
    "pin_guard_same_4": "4 failed на candidate И на базе f232a3a (идентичные node-ids) - pre-existing",
    "node": "C3 WRITE-OK, C1 ROLES-PAGE-OK, C1 EDITOR-PRESERVE-OK, C2 PREVIEW-OK, C2 ADMINS-SEED-OK; node --check app.js rc=0",
    "py_compile": "rc=0 для всех изменённых .py",
    "e2e": "C3 5 viewports PASS 0 failures; C1 PASS 0; C2 PASS 0; B1/B2/B3 M4B-...-OK",
    "inventory": "перегенерация совпадает по содержимому (140 routes, unmatched 74, catalog_without_guard 2, guarded_without_catalog 0)",
    "browser_use": "реальный Chrome (CDP), local stub stand 8813: 1440x900 и 390x844; roles/matrix/dirty/audit-panel/local-overrides; h-scroll 0; console/net errors 0"
  },
  "limitations": [
    "PostgreSQL недоступен в ревью-окружении: DDL/constraint и транзакции audit не исполнялись на живом PG; доказательство статическое + fake-rollback + SQLite-симуляция",
    "production param_permissions/bot_roles не читались (без SSH по заданию ревью): частота триггера B01 неизвестна",
    "Browser Use - локальный стенд с API-заглушкой, не live TMA; CDP Input в фоновой вкладке не доставлял click, переходы вкладок/чекбоксы переключались программно, layout/размеры/скриншоты реальные",
    "RFL остаются RFL и не назначаются owner QA: натуральный двухоконный 409/отзыв в середине запроса, реальная local_admin TMA-сессия",
    "Долгие публикации/LLM-cover/lore вне C3; натурный 409/reapply и live TMA не проверялись"
  ],
  "not_claimed": [
    "VERIFIED по строкам карты не заявлялся (деплой не выполнялся)",
    "deployed SHA / production effective-state не проверялись",
    "C3 не закрыт: MAC-S4-176 и MAC-S10-17 остаются открытыми до исправления B01/N01"
  ]
}
```


### 0.1. Что именно проверено (кратко)

- **DDL:** единственная дельта в `services/pg_db.py` - DROP CONSTRAINT IF EXISTS + ADD с супермножеством
  (10 старых значений + access); 62 statement, таблиц/колонок/индексов не добавлено; SQLite
  `user_version=48`, `chat_lore_history` в SQLite нет. Симуляция на SQLite: старые строки + access
  проходят, неизвестное значение отклоняется, повторный старт без потерь. PUMP/prompt-данных в DDL нет.
- **Роли/revisions:** GET отдаёт `revision` (pure sha256 из cache-снимка); `create_only` -> 409
  `role_exists`; `expected_revision` при отсутствующей роли -> 409 (роль не пересоздаётся - проверено
  тестом и чтением кода); stale delete/rename -> 409; оба токена -> 422; no-op не пишет audit и не
  двигает ревизию. 5 мутаций остаются global-admin; S1/S2-guard не изменены.
- **Матрица:** per-item `updated_at` из свежего strict snapshot; CAS/`expect_absent`/`override_absent`
  409; DELETE с токеном; no-op не двигает `updated_at` и не пишет audit; audit `param_global` в той же
  транзакции; legacy-семантика GET сохранена через `raw_value` (follow-up `7b242bde1`, тест
  `test_get_legacy_partial_override_keeps_effective_semantics`).
- **Чатовый override:** `set_perm_override` - одна транзакция FOR UPDATE профиля -> CAS/merge
  только `perm_overrides[key]` -> UPDATE -> audit access -> NOTIFY; инвалидация кэша после
  commit; 404 `chat_profile_absent`/`override_absent`; 409 только ключ; другие ключи, `overrides`,
  gates, roles и глобальная матрица не затрагиваются (тесты + HTTP-пробы).
- **Audit:** `GET /api/access/audit` - global admin (strict), 401/403/503, `scope=global|chat`
  (чужой ЛМ -> 403), `entity`/`limit` 1..200/`before_id`, `malformed:true`, только metadata.
  Собственная проба builder: лишние поля отклоняются, sentinel-значения не попадают, `parse_event`
  отбрасывает неизвестные ключи и возвращает None на битом JSON.
- **Fail-closed:** audit-ошибка откатывает роль/глобальный/чатовый override (fake-транзакция,
  снапшот/rollback) и даёт 503; в коде вставка идёт на коннекте транзакции мутации.
- **Recheck:** deny -> 403 без второй записи; PG down -> 503; allow -> вторая запись; meme-settings -
  свой гейт. **Найден B01** (см. JSON) и N01.
- **UI:** C3 e2e PASS на 1440/1280/768/390/320; C1/C2 e2e PASS без правок тестов; B1/B2/B3 OK.
  Browser Use: реальный рендер `#/access/roles` (aside 280, 3 вкладки, 622 пункта, 121 группа,
  h-scroll 0), dirty -> save bar "Изменения: 1" + per-item "Изменено - не сохранено" и **0 запросов**
  на toggle, audit-панель с 3 строками и фильтром entity, `#/access/local` - свёрнутый блок
  "Доступ к параметрам в этом чате (1 перекрытий)" и reset. Замечания N03/N04 - в backlog.
- **Пины:** B07 и F11 совпадают с байтами кандидата (sha256 посчитан заново); набор путей
  `@api_router` 76 -> 76; `@access_router` 19 -> 21; `PARAM_CATALOG_SHA256_FOLLOWUP` не тронут.
- **Pre-existing:** те же 4 падения pin-guard воспроизводятся на базе `f232a3a` - не регрессия C3.

### 0.2. Ограничения вердикта

Это **не** APPROVED и **не** release-подтверждение: B01 должен быть исправлен (одна строка ввода
`raw_value` + тест на partial legacy/new-form), желательно вместе с N01. После исправления
перепроверяются только recheck-шов, затронутые тесты и e2e/UI-регрессия затронутой поверхности,
а не весь проект. Деплой, production-проверки и VERIFIED - вне этого артефакта.

