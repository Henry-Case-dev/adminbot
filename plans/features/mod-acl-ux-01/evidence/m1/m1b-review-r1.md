# MOD-ACL-UX-01 · M1-B — независимое ревью r1

**Ревьюер:** `ses_deaef8030ffeBAboRzWrRM1qOU` (независимая сессия).
**Дата:** 2026-11-26 11:46 +12:00.
**Кандидат:** `b070382b15844d3d5b2692a83a8cf078860a70f5` (ветка `feat/mod-acl-m1b`, запушена), продуктовый коммит
`1704c2e62`, база — выкаченный `a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba` (2.58.250).
**Рабочее дерево:** `WorkspaceData/worktrees/c742e4de9e92c489/mod-acl-ux-01-1e46be007668-ed629f84`.
**Роль ревью:** контрактная приёмка инкремента (bounded acceptance), без деплоя/merge/push и без правок продукта.

## Вердикт: APPROVED_FOR_RELEASE_PREPARATION

Блокирующих находок нет. MAC-S4-174 закрывается этим инкрементом; MAC-S4-172, MAC-S4-171 и
MAC-S10-13 остаются PENDING с честными границами. Выпуск возможен как малый code-only релиз
(1 продуктовый файл, без DDL/флагов/конфига/UI) с постдеплой-гейтом ниже.

```json
{
  "artifact": "plans/features/mod-acl-ux-01/evidence/m1/m1b-review-r1.md",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "candidate": "b070382b15844d3d5b2692a83a8cf078860a70f5",
  "product_candidate": "1704c2e62",
  "base": "a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba",
  "base_version": "2.58.250",
  "reviewer_session": "ses_deaef8030ffeBAboRzWrRM1qOU",
  "reviewed_at": "2026-11-26T11:46:06+12:00",
  "scope": [
    "MAC-S4-174",
    "MAC-S4-172",
    "MAC-S4-171",
    "MAC-S10-13"
  ],
  "per_row": {
    "MAC-S4-174": {
      "verdict": "MET",
      "note": "Bot-side predicate delegates to services.roles.is_effective_global_admin_role; both bot consumers fixed and covered; web side byte-identical, so one semantics on HTTP/chat. ws/SSE absent on 2.58.250; tool calls and background jobs make no divergent rights decision. deps.py spelling its own clauses is a maintainability residual, parity locked by a mutation-killed test.",
      "evidence": [
        "tests/test_mod_acl_ux_01_m1_predicate.py::TestPredicateParity/TestConsumers",
        "tests/test_chat_access.py::TestGlobalAdminCanon",
        "mutations M1/M2/M3"
      ]
    },
    "MAC-S4-172": {
      "verdict": "PARTIAL_ROW_STAYS_PENDING",
      "note": "Log channel and console/journald masking are genuinely pre-existing on the base (10/10 of TestAccessStates+TestSecretsDoNotLeave pass with the base chat_access.py) and are now locked by a discriminating test (mutation D killed 2/3). Chat/Telegram output, DOM/HTML and telemetry are not covered; the row acceptance is not met and the row stays PENDING.",
      "evidence": [
        "base swap: 10 passed",
        "mutation D: 2 failed",
        "README boundary text"
      ]
    },
    "MAC-S4-171": {
      "verdict": "PARTIAL_ROW_STAYS_PENDING",
      "note": "Backend 401/403/404/503 are genuinely correct on the base (all state tests pass with base chat_access.py) and are now locked at served-response level. UI toasts are not exercised and the row is live_required=true, so it cannot be attached as VERIFIED on this increment.",
      "evidence": [
        "base swap: 10 passed",
        "TestAccessStates"
      ]
    },
    "MAC-S10-13": {
      "verdict": "PARTIAL_AS_DECLARED",
      "note": "Only the network/log part is advanced (same tests as MAC-S4-172); prompt visibility in group chat is untouched and declared. Honest partial, row stays PENDING."
    }
  },
  "findings": {
    "blocking": [],
    "backlog": [
      {
        "id": "M1B-R1-F01",
        "class": "BACKLOG_ONLY",
        "title": "web/api/deps.py still spells the three-clause canon instead of calling services.roles.is_effective_global_admin_role",
        "impact": "future drift risk; today parity is enforced by a test killed by deps drift (M3)",
        "disposition": "separate one-line increment on web/api/*; outside M1-B write scope"
      },
      {
        "id": "M1B-R1-F02",
        "class": "BACKLOG_ONLY",
        "title": "Evidence README references non-existent green-full.txt",
        "impact": "documentation only; actual full-suite attempts are present and honestly labelled",
        "disposition": "fix wording on the next evidence edit"
      },
      {
        "id": "M1B-R1-F03",
        "class": "BACKLOG_ONLY",
        "title": "Read-only served-bundle/UI scans named in the PM check plan for MAC-S4-172/171 were not performed",
        "impact": "does not affect the product candidate; rows 172/171/S10-13 cannot be attached as VERIFIED from this increment",
        "disposition": "leave rows PENDING"
      },
      {
        "id": "M1B-R1-F04",
        "class": "BACKLOG_ONLY",
        "title": "RED-on-base prose needs care",
        "impact": "15/12 is reproduced, but 5 of 7 parity rows fail on base only because is_global_admin does not exist (AttributeError); only role_type=global_admin and wildcard are behavioural RED",
        "disposition": "wording only"
      },
      {
        "id": "M1B-R1-F05",
        "class": "BACKLOG_ONLY",
        "title": "is_global_admin reads cache.roles() before delegating",
        "impact": "if roles() raises while get_role() works, a non-owner legacy admin becomes non-admin (base: admin); fail-closed and unreachable with the real ConfigCache",
        "disposition": "observation only"
      },
      {
        "id": "M1B-R1-F06",
        "class": "BACKLOG_ONLY",
        "title": "Small refactor beyond a purely additive branch",
        "impact": "unused _ROLE_ADMIN removed, role_of factored into _role_from; no behaviour removed, pre-existing tests unchanged and green",
        "disposition": "accepted"
      }
    ]
  },
  "tests": {
    "green_increment": {
      "command": "pytest tests/test_mod_acl_ux_01_m1_predicate.py tests/test_chat_access.py -q",
      "result": "40 passed",
      "reproduced_by_reviewer": true
    },
    "scoped_regression": {
      "command": "pytest @scoped-files.txt -q",
      "files": 62,
      "result": "2304 passed, 13 failed",
      "reproduced_by_reviewer": true,
      "duration_s": 161.74
    },
    "base_same_13": {
      "command": "pytest @scoped-failed.txt -q with services/chat_access.py from a64ecb89b",
      "result": "13 failed",
      "set_identical_to_candidate": true,
      "reproduced_by_reviewer": true
    },
    "base_pre_existing_rows": {
      "command": "pytest -k TestAccessStates or TestSecretsDoNotLeave with base chat_access.py",
      "result": "10 passed"
    }
  },
  "base_red": {
    "command": "git checkout a64ecb89b -- services/chat_access.py; pytest tests/test_mod_acl_ux_01_m1_predicate.py -q",
    "observed": "15 failed, 12 passed",
    "matches_builder_evidence": true,
    "behavioural_rows": [
      "parity[role_type=global_admin]",
      "parity[custom role with wildcard]"
    ],
    "note": "other parity rows fail on base with AttributeError (function absent), not with a semantic difference"
  },
  "mutations": [
    {
      "id": "M1",
      "file": "services/roles.py",
      "change": "removed the role_type_of(...) == ROLE_GLOBAL_ADMIN branch from is_effective_global_admin_role",
      "result": "4 failed, 23 passed",
      "failed": [
        "parity[role_type=global_admin]",
        "global_admin_by_role_type_is_admin_in_chat",
        "privilege_and_moderator_for_global_admin",
        "mca_style_scope_chat_admin_rights"
      ],
      "restored_blob": "05072893989984654824d894e2eb344fdb3d8ce9"
    },
    {
      "id": "M2",
      "file": "services/chat_access.py",
      "change": "is_admin returns role_of(...) == admin (bypasses canonical predicate)",
      "result": "6 failed, 34 passed",
      "failed": [
        "global_admin_by_role_type_is_admin_in_chat",
        "wildcard_custom_is_admin_in_chat",
        "privilege_and_moderator_for_global_admin",
        "mca_style_scope_chat_admin_rights",
        "test_chat_access::test_role_type_global_admin_is_admin",
        "test_chat_access::test_wildcard_role_is_admin"
      ],
      "restored_blob": "e435fd829d421463d854f08b1bd8550e46481917"
    },
    {
      "id": "M3",
      "file": "web/api/deps.py",
      "change": "removed the perms.wildcard clause from user_is_global_admin (deps drift)",
      "result": "1 failed, 26 passed",
      "failed": [
        "parity[custom role with wildcard]"
      ],
      "restored_blob": "509b387d4894dda8575b6d36ab307e6fbb2a848c"
    },
    {
      "id": "M4",
      "file": "services/log_ring.py",
      "change": "removed literal-secret replacement from sanitize (secret lock only)",
      "result": "2 failed, 1 passed",
      "failed": [
        "test_planted_literal_is_caught_by_literal_masking_only",
        "test_planted_secrets_absent_from_served_log_payload"
      ],
      "restored_blob": "11f36e80d880b699f4c8a522eb78a2a143ff7344"
    }
  ],
  "probes": {
    "independent_counterexamples": [
      {
        "case": "legacy role name admin, role_type=user, non-wildcard sections",
        "expected": true,
        "bot_side": true,
        "admin_side": true,
        "privilege": "admin"
      },
      {
        "case": "revoked wildcard (empty permissions, role_type NULL)",
        "expected": false,
        "bot_side": false,
        "admin_side": false,
        "privilege": "user"
      },
      {
        "case": "role_type=global_admin with permissions None",
        "expected": true,
        "bot_side": true,
        "admin_side": true,
        "privilege": "admin"
      },
      {
        "case": "custom role with keys section, no wildcard",
        "expected": false,
        "bot_side": false,
        "admin_side": false,
        "privilege": "user"
      },
      {
        "case": "assigned role absent from roles()",
        "expected": false,
        "bot_side": false,
        "admin_side": false,
        "privilege": "user"
      }
    ],
    "other_states": [
      {
        "case": "ADMIN_USER_ID absent from cache",
        "is_global_admin": false,
        "is_admin": true,
        "deps": false
      },
      {
        "case": "cache.get_role/roles raise",
        "is_global_admin": false,
        "is_admin": false,
        "privilege": "user"
      },
      {
        "case": "cache is None",
        "is_global_admin": false,
        "is_admin": false,
        "privilege": "user"
      },
      {
        "case": "non-numeric telegram_id",
        "is_global_admin": false,
        "is_admin": false
      }
    ],
    "result": "ALL_OK"
  },
  "write_scope_violations": [],
  "product_files_changed": [
    "services/chat_access.py"
  ],
  "blob_identity": {
    "web/api/deps.py": "509b387d4894dda8575b6d36ab307e6fbb2a848c (base == candidate)",
    "services/roles.py": "05072893989984654824d894e2eb344fdb3d8ce9 (base == candidate)",
    "services/chat_access.py": "candidate e435fd829d421463d854f08b1bd8550e46481917, base 6a40dffe48c0bba2f253e9bbe5b372d8d97fbcef"
  },
  "ui_visual_gate": "NOT_APPLICABLE: no visual output, route, template or client asset changed (web/* byte-identical)",
  "deployable": true,
  "rollback": "a64ecb89b0a5930bb37e9a6e73931174f7a8e7ba",
  "postdeploy_gate": [
    "deployed HEAD == release SHA; version endpoint shows the bumped release version; single process; /healthz 200",
    "server checkout: git hash-object web/api/deps.py == 509b387d4894dda8575b6d36ab307e6fbb2a848c and services/roles.py == 05072893989984654824d894e2eb344fdb3d8ce9",
    "served services/chat_access.py contains def is_global_admin, is_effective_global_admin_role and ADMIN_USER_ID",
    "OpenAPI path set unchanged vs predeploy; no new endpoints; no new DDL/config/flag; schema version unchanged",
    "run pytest tests/test_mod_acl_ux_01_m1_predicate.py tests/test_chat_access.py on the deployed checkout -> 40 passed",
    "logs: no chat_access WARNING flood, no new tracebacks; owner ADMIN_USER_ID still privilege=admin via a read-only probe",
    "disk audit + disk cleanup --apply (deploy pool keep=2) per P0-PROD-DISK-01; rollback = a64ecb89b + restart"
  ],
  "limitations": [
    "full 23k suite not run to completion (builder attempts aborted at 27% and 5%); not re-run by reviewer",
    "no live Telegram Mini App session (locally signed initData only; no production token, no network)",
    "websocket/SSE do not exist on 2.58.250 (verified by search over web/ and web/api)",
    "MAC-S4-172 / MAC-S4-171 / MAC-S10-13 must stay PENDING; only MAC-S4-174 is attachable"
  ],
  "recommendation": "ATTACH_ONLY_MAC_S4_174; keep the other three PENDING with declared boundaries; proceed to a small code-only release with the postdeploy gate above"
}
```

## 1. Что именно проверено

### 1.1 Диф и область записи

| Факт | Значение |
|---|---|
| Изменённые продуктовые файлы | только `services/chat_access.py` (+47/−6) |
| `web/` | ни одного изменения; блоб `web/api/deps.py` = `509b387d4894dda8575b6d36ab307e6fbb2a848c` и на базе, и в кандидате |
| `services/roles.py` | не менялся; блоб `05072893989984654824d894e2eb344fdb3d8ce9` совпадает с базой |
| Прочие изменённые файлы | `tests/test_chat_access.py`, новый `tests/test_mod_acl_ux_01_m1_predicate.py`, `plans/features/mod-acl-ux-01/evidence/m1/m1b/**` |
| Область записи PM-плана | соблюдена; `web/*`, `direct_chat_service.py`, `tool_router.py` не тронуты |

Единственное поведенческое расширение — `chat_access.is_admin` теперь = канон
`services.roles.is_effective_global_admin_role` **или** `settings.ADMIN_USER_ID`. Разбор роли в
`chat_access` не дублируется: имя роли и её данные читаются один раз, решение принимает
существующая канонная функция. `is_moderator`/`privilege` не переписаны и наследуют новый предикат.

### 1.2 Потребители (реальные пути)

* `services/direct_chat_service.py` 16925 и 16955 — `chat_access.privilege(user.id) == "user"`;
  те же строки на базе. Новый предикат даёт глобальному админу ветку «админ/модератор» (факт чата
  вместо личного), что и есть целевое поведение MAC-S4-174.
* `services/mca_style_scope.py` 428–429 — `chat_access.is_admin(int(user_id))` внутри
  fail-closed `_has_chat_admin_rights`; на базе глобальный админ получал `style_request_denied`.
* Других потребителей `chat_access` в продуктовом коде нет (grep по `import chat_access`,
  `privilege(`, `is_admin(` по `services/`, `handlers/`, `web/`). `web/api/*` потребителями
  `chat_access` не являются (упоминания в docstring — не вызовы).
* `services/tool_router.py` и `services/tool_loop.py` не принимают решений о правах пользователя
  (нет `ADMIN_USER_ID`/`is_admin`/`privilege`), фоновые задачи — тоже (только owner-only гейты
  `ADMIN_USER_ID`, которые не являются «правом глобального админа»). Поэтому ветка acceptance
  «tool calls / фоновые задачи» не имеет расходящегося решения, а не «проверена на живом вызове».
* websocket/SSE на 2.58.250 отсутствуют: поиск `WebSocket|EventSource|text/event-stream` по
  `web/` и `web/api/` пуст. Часть acceptance неприменима, а не подтверждена.

## 2. RED/GREEN и регрессия — воспроизведено ревьюером

| Прогон | Команда | Результат |
|---|---|---|
| GREEN инкремента | `pytest tests/test_mod_acl_ux_01_m1_predicate.py tests/test_chat_access.py -q` | **40 passed** |
| RED на базе | `git checkout a64ecb89b -- services/chat_access.py` + `pytest tests/test_mod_acl_ux_01_m1_predicate.py -q` | **15 failed, 12 passed** (совпадает с evidence) |
| Регрессия 62 файлов | `pytest @scoped-files.txt -q` | **2304 passed, 13 failed**, 161.7 s |
| Те же 13 node id на базовом `chat_access.py` | `pytest @scoped-failed.txt -q` | **13 failed**, множества падений побитово совпадают (`Compare-Object` пуст) |
| 171/172 на базовом `chat_access.py` | `pytest ... -k "TestAccessStates or TestSecretsDoNotLeave"` | **10 passed** — «уже корректно на базе» подтверждено |

RED-нюанс: из 15 падений на базе только две строки паритета (`role_type=global_admin`, wildcard)
являются поведенческим RED; остальные падают потому, что `is_global_admin` на базе не существует
(`AttributeError`). Это не ослабляет GREEN-дискриминацию: её доказывают мутации, а не RED.

Восстановление файлов после каждого прогона проверялось `git hash-object`; рабочее дерево после
всех проверок чистое (`git status --porcelain` пуст).

## 3. Мутации (дискриминация тестов; все файлы восстановлены побайтово)

| ID | Файл | Изменение | Результат | Восстановление |
|---|---|---|---|---|
| M1 | `services/roles.py` | removed the role_type_of(...) == ROLE_GLOBAL_ADMIN branch from is_effective_global_admin_role | 4 failed, 23 passed | `05072893989984654824d894e2eb344fdb3d8ce9` |
| M2 | `services/chat_access.py` | is_admin returns role_of(...) == admin (bypasses canonical predicate) | 6 failed, 34 passed | `e435fd829d421463d854f08b1bd8550e46481917` |
| M3 | `web/api/deps.py` | removed the perms.wildcard clause from user_is_global_admin (deps drift) | 1 failed, 26 passed | `509b387d4894dda8575b6d36ab307e6fbb2a848c` |
| M4 | `services/log_ring.py` | removed literal-secret replacement from sanitize (secret lock only) | 2 failed, 1 passed | `11f36e80d880b699f4c8a522eb78a2a143ff7344` |

Вывод: матрица паритета действительно ловит и удаление канонной ветки, и деградацию `deps.py`
(сценарий будущего дрейфа), а тесты `is_admin`/потребителей ловят обход канона. Секретный тест не
тавтологичен: положительный контроль (секрет есть в сырой записи), контроль чувствительности (без
литерала каталога не маскируется) и мутация M4 убивают 2 из 3 проверок.

## 4. Независимые контрпримеры ревьюера

Собственная матрица вне тестов кандидата (тот же снимок `ConfigCache`, обе стороны):

| Кейс | Ожидание | bot | admin | privilege |
|---|---|---|---|---|
| legacy role name admin, role_type=user, non-wildcard sections | True | True | True | admin |
| revoked wildcard (empty permissions, role_type NULL) | False | False | False | user |
| role_type=global_admin with permissions None | True | True | True | admin |
| custom role with keys section, no wildcard | False | False | False | user |
| assigned role absent from roles() | False | False | False | user |

Дополнительно: `ADMIN_USER_ID` не в кэше → `is_global_admin=False`, `is_admin=True`,
`deps=False` — заявленная асимметрия действительно намеренная и зафиксирована тестом. Сбой
`cache.get_role`/`cache.roles()` и отсутствие кэша → `False`/`"user"` без исключений
(fail-closed). Нечисловой `telegram_id` → `False`, без падения.

## 5. Суждение по строкам

| Строка | Статус карты | Вердикт ревью | Основание |
|---|---|---|---|
| `MAC-S4-174` | PENDING | **MET (инкремент)** | HTTP-сторона байт-идентична и остаётся каноном; bot-сторона приведена к тому же предикату; оба потребителя покрыты; ws/SSE нет; tool calls/фоновые задачи не принимают расходящихся решений. Тест паритета + 3 убитые мутации. |
| `MAC-S4-172` | PENDING | **PARTIAL → PENDING** | Заперт канал «лог/ответ `/api/status/logs`/консоль-journald» и механизм маскировки; чат/Telegram, DOM/HTML и telemetry не покрыты. Строка не закрывается этим инкрементом. |
| `MAC-S4-171` | PENDING | **PARTIAL → PENDING** | Backend 401/403/404/503 различаются статусом и телом (10/10 на базе, заперто тестом); UI-состояния не упражнялись, `live_required=true`. |
| `MAC-S10-13` | PENDING | **PARTIAL (как заявлено)** | Сетевая/логовая часть — тот же набор, что 172; «промпты в контексте группы» не тронуты. Частичность заявлена честно. |

Рекомендация Orchestrator: привязывать к кандидату **только `MAC-S4-174`**; остальные три оставить
PENDING с их границами. Привязка 172/171 как VERIFIED на этом инкременте была бы ложной: acceptance
этих строк шире проверенного канала (и 171 требует живой UI).

## 6. Находки

Блокирующих (IN_SCOPE / CRITICAL_OUT_OF_SCOPE) нет. Ниже — только backlog/наблюдения, не вето:

* **M1B-R1-F01 (BACKLOG_ONLY).** `web/api/deps.py` по-прежнему записывает три клауза сам. Сегодня
  паритет держит тест (мутация M3 его убивает), но единого импорта нет. Отдельный однострочный
  инкремент в `web/api/*`.
* **M1B-R1-F02 (BACKLOG_ONLY).** README evidence ссылается на несуществующий `green-full.txt`
  (строка 92). Фактические прогоны полного набора присутствуют и честно помечены как прерванные.
* **M1B-R1-F03 (BACKLOG_ONLY).** Запланированные PM-планом read-only сканы served-бандлов
  (`app.js/index.html/app.css`) для 172 и UI-состояний для 171 не выполнены; это не влияет на
  продуктовый кандидат, но означает, что строки 172/171/S10-13 нельзя привязывать как VERIFIED.
* **M1B-R1-F04 (BACKLOG_ONLY).** Формулировка «на базе падают ровно две строки, задающие дефект»
  требует осторожности: 15 падений RED включают `AttributeError` из-за отсутствующей функции.
* **M1B-R1-F05 (BACKLOG_ONLY).** `is_global_admin` читает `cache.roles()` до делегирования. Если
  `roles()` бросит, а `get_role()` работает, не-владельческая legacy-роль `admin` станет не-админом
  (на базе была админом). Это fail-closed и недостижимо с реальным `ConfigCache`, но поведенческое
  сужение в патологическом состоянии зафиксировано.
* **M1B-R1-F06 (BACKLOG_ONLY).** Небольшой рефакторинг сверх «аддитивной ветки»: удалена неиспользуемая
  константа `_ROLE_ADMIN`, `role_of` вынесен в `_role_from`. Поведение не удалено, существующие
  тесты не переписаны и зелены.

## 7. Честные ограничения этого ревью

* Полный набор 23k тестов не прогонялся ни Builder'ом до конца (прерван на 27% и 5%), ни ревьюером.
  Вместо него: 62-файловый набор затронутых швов (2304 passed / 13 failed) + побитовое сравнение
  13 падений с базой + 4 мутации + независимая матрица контрпримеров.
* Живой TMA-сессии нет: `initData` подписан локальным тестовым токеном в модуле зависимостей,
  продовый токен и сеть не использовались. Это ограничение evidence, а не дефект.
* Websocket/SSE на сборке отсутствуют — эта часть acceptance неприменима.
* UI/визуальный гейт (Playwright + Browser Use) неприменим: ни один экран, шаблон, стиль или
  клиентский файл не изменён (`web/*` байт-идентичен базе); единственный пользовательский эффект —
  решение о правах внутри существующих бот-путей.

## 8. Деплоимость и постдеплой-гейт

Кандидат деплоируем как малый code-only релиз от `a64ecb89b`; откат — `a64ecb89b`. Гейт после
выката (не заменяет независимое ревью, а подтверждает факт выката):

1. `HEAD` на сервере == release SHA; версия в `/api/version` соответствует bump; один процесс;
   `/healthz` → 200.
2. `git hash-object web/api/deps.py` на сервере == `509b387d4894dda8575b6d36ab307e6fbb2a848c` и
   `services/roles.py` == `05072893989984654824d894e2eb344fdb3d8ce9` (дрейфа нет).
3. В отданных байтах `services/chat_access.py` присутствуют `def is_global_admin`,
   `is_effective_global_admin_role` и `ADMIN_USER_ID`.
4. Набор путей OpenAPI не изменился (новых endpoint нет); DDL/схема/флаги/конфиг не менялись.
5. На серверном checkout: `pytest tests/test_mod_acl_ux_01_m1_predicate.py tests/test_chat_access.py -q`
   → 40 passed (паритет на выкаченном дереве).
6. Логи: нет потока `chat_access` WARNING / новых traceback; owner (`ADMIN_USER_ID`) остаётся
   `privilege=admin` (read-only проба).
7. `python manage.py disk audit` и `disk cleanup --apply` (deploy pool keep=2) по P0-PROD-DISK-01;
   временные артефакты деплоя не оставлять. Откат: `a64ecb89b` + restart.

## 9. Гигиена

Мутационные прогоны выполнялись только в рабочем дереве кандидата, каждый файл восстанавливался
`git checkout HEAD --` с проверкой `git hash-object` (все блобы совпали с HEAD). Продуктовые файлы,
тесты и планы не редактировались. Временные файлы сравнения падений в `%TEMP%/opencode/m1b-*`
удалены после употребления. Единственный созданный артефакт — этот файл.
