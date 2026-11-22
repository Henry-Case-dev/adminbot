# MOD-ACL-UX-01 M4C ACL-hardening S1/S2/S3 - независимое security-ревью R1

- Дата: **2026-11-22 14:26 +12:00 / 02:26 UTC**, роль **Reviewer** (read-only по продукту/тестам/карте).
- Кандидат: `feat/mod-acl-hardening` tip **`c67fd490ff11f7c72bdd6cf82bef5513a8b29b3f`**;
  product-кандидат **`3b9909447982eadffb0c20beb266870b21eb2a3a`** (product-блобы tip идентичны).
- База: **`462568ed7662cf5786a543bce8ecb6618e073c87` / 2.58.232** (`release/mod-acl-m4c2-2.58.232`).
- Контракт: `plans/features/mod-acl-ux-01/evidence/m4c/acl-hardening-contract-2026-11-22.md`
  (planning `master` `1da5dd5b9`).
- Вердикт: **APPROVED_FOR_RELEASE_PREPARATION**. S1/S2/S3 закрыты для кандидата;
  блокеров нет; есть один nonblocking backlog-дефект (N01). Это **не** VERIFIED:
  deploy/postdeploy, single-process preflight, bump 2.58.233 и live-проверки остаются
  release-этапу. Деплой/SSH/LLM/прод не вызывались; `progress_scope.json`,
  `workflow_state.md`, продукт, тесты и карта не менялись.

## 0. JSON-вердикт

```json
{
  "schema": "review-verdict/v1",
  "task": "mod-acl-ux-01 / M4C ACL-hardening S1/S2/S3",
  "review": "R1",
  "role": "Reviewer",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "reviewed_tip": "c67fd490ff11f7c72bdd6cf82bef5513a8b29b3f",
  "reviewed_product": "3b9909447982eadffb0c20beb266870b21eb2a3a",
  "base": "462568ed7662cf5786a543bce8ecb6618e073c87",
  "base_version": "2.58.232",
  "contract": "plans/features/mod-acl-ux-01/evidence/m4c/acl-hardening-contract-2026-11-22.md",
  "contract_ref": "1da5dd5b9",
  "closed": ["S1", "S2", "S3"],
  "blockers": [],
  "nonblocking": [
    {
      "finding_id": "M4C-HARD-R1-N01",
      "classification": "BACKLOG_ONLY",
      "severity": "low",
      "status": "open_nonblocking",
      "same_as": null,
      "title": "post_admins: роль проверяется до ACL-lock; concurrent delete_role дает FK-ошибку/500 (или dangling admin без FK)",
      "source_refs": [
        "web/api/routes.py:3407-3423",
        "services/pg_db.py:53-56",
        "services/config_cache.py:817-834"
      ],
      "expected": "Роль либо проверяется/перечитывается внутри той же критической секции, либо FK-ошибка отображается в 409/422/404; состояние bot_admins не меняется.",
      "actual": "Проверка payload.role_name not in cache.roles() стоит до _acl_mutation_lock. Если DELETE /api/roles/{name} успевает удалить роль между проверкой и захватом lock, upsert_admin вставляет несуществующую роль: на production PostgreSQL FK bot_admins_role_name_fkey дает uncaught asyncpg.ForeignKeyViolationError -> 500; в fake-PG (без FK) создается dangling-admin. Только effective global admin, без lockout/эскалации.",
      "repro": "Два global-admin запроса: DELETE /api/roles/custom_role (роль без назначений) и POST /api/admins {target, custom_role} так, чтобы delete выполнился после pre-check, но до lock. Runtime-probe: lock-enter удаляет роль; POST вернул 200, admin записан на отсутствующую роль (fake-PG). На реальном PG ожидается FK-ошибка/500.",
      "evidence": "Temp probe m4c_acl_race_probe.py: status 200, role_present False, admin_assigned custom_role. PG FK: services/pg_db.py:55. upsert_admin не ловит ошибки БД: config_cache.py:817-834; post_admins ловит только ConfigCacheUnavailableError.",
      "disposition": "Не блокирует S1/S2/S3: S1/S2 security-граница и lockout-инварианты не нарушаются, путь доступен только global admin. Рекомендация: перенести проверку роли в lock или маппить FK в 409/422 (малая правка C3/next touch)."
    }
  ],
  "release_preconditions": [
    "DevOps подтверждает single-process (systemctl show admin_bot -p MainPID -p NRestarts и ровно один pgrep -af bot.py); при >1 процессе остановиться и эскалировать Architect (per-app asyncio.Lock не дает глобальной атомарности).",
    "Release assembly: APP_VERSION 2.58.233 + version-pin wave; routes.py при этом остается 453e17f8..., route-set 76=76.",
    "Read-only production preflight: bot_roles 4 / bot_admins 3 / chat_admins 1, custom access/wildcard 0; при неожиданном global/wildcard - не деплоить до триажа.",
    "Deploy/postdeploy: health 200, APP_VERSION, schema 48, PG DDL 0, identity verified_deployed, NRestarts=0; digest'ы ролей/админов без изменений; 401 без initData; read-only GET при доступной сессии (иначе RFL); 0 ERROR; disk audit/cleanup; rollback 462568ed."
  ],
  "limitations": [
    "Playwright и Browser Use выполнены на локальном стенде с TMA_STUB/API-стабами C1, не live TMA; реальные POST-клики в UI не выполнялись (серверная граница доказана deterministic-тестами).",
    "Полные focused 334/2, pin-guard 856/4, B1/B2/B3, C1/C2 e2e и schema-smoke не перезапускались; проверены их evidence и перезапущены критичные наборы (new 63, C1/C2 141, pins 53, admin/role tests 91, syntax).",
    "Production-данные и digest'ы взяты из deploy evidence 2.58.232; повторный read-only preflight - за DevOps.",
    "N01 500-путь выведен из объявленного PG FK; реальный PostgreSQL не поднимался, fake-PG показал dangling-admin (без FK).",
    "Multi-process deployment не проверялся; это release-precondition, не кандидатное доказательство."
  ]
}
```
## 1. Что именно проверено

### 1.1. S1 - граница мутаций ACL

| Маршрут | Кандидат | Факт |
|---|---|---|
| `POST /api/admins` | `requires_global_admin()` (`routes.py:3398-3401`) | non-global 403 до записи |
| `POST /api/admins/remove` | `requires_global_admin()` (`:3432-3435`) | 403; последний админ 409 |
| `POST /api/roles` | `requires_global_admin()` (`:3497-3500`) | 403; валидация 422 |
| `DELETE /api/roles/{name}` | `requires_global_admin()` (`:3580-3583`) | 403; superuser 403/builtin 409/usage 409/404 |
| `POST /api/roles/{name}/rename` | `requires_global_admin()` (`:3627-3631`) | 403; superuser 403/builtin 409/404 |

- Read-маршруты не тронуты: `GET /api/admins` (`:3364-3367`), `GET /api/roles`
  (`:3473-3477`), `GET /api/roles/tree` (`:3669-3673`) остаются
  `requires_permission("access")`.
- `web/api/access.py` byte-identical базе; его 9 write-маршрутов остаются под
  inline `is_global_admin` (счетчик подтвержден: 9).
- Скрытых write-путей к `bot_roles`/`bot_admins` нет: repo-wide поиск
  `upsert_admin|remove_admin|upsert_role|delete_role|rename_role` дает только
  `web/api/routes.py` и `services/config_cache.py` (плюс другой домен
  `web/api/chat_lore.py`); `chat_admins`/`param_permissions` - существующие
  отдельные поверхности.
- Two-step takeover и self-escalation закрыты: оба шага non-global -> 403,
  состояние до/после совпадает (тест + собственный probe).

### 1.2. S2 - инварианты назначенных админов

- `services/roles.py`: `is_effective_global_admin_role`, `assigned_global_admin_ids`
  (I1), `assigned_wildcard_admin_ids` (I2), `guard_admin_lockout` - только переход
  `>0 -> 0`, сначала I2, затем I1; сообщения "полным доступом" и "глобального
  администратора" сохранены.
- Guard применен в `post_admins`, `remove_admin`, `post_roles`; `delete_role`/
  `rename_role` сохранили прежние superuser/builtin/usage/collision/last-wildcard
  guard'ы; `guard_last_wildcard` не отменен.
- `remove_admin` сохранил `len(admins) <= 1 -> 409`; `post_roles` сохранил
  role-level `guard_last_wildcard` и `is_custom`; `role_type` через API не
  меняется, `upsert_role` его не пишет.
- Lock `_acl_mutation_lock` - per-app + loop-keyed, ленивый на `app.state`,
  охватывает snapshot -> guard -> write -> reload во всех 5 маршрутах. Второго ACL,
  store, флага, DDL или миграции нет.

### 1.3. S3 - preview/UI/pins

- `services/access_preview.py`: изменены только `consumers`/guard-подпись для
  `section.access`; resolver/layers/decision/response/strict не тронуты;
  `mixed` для custom `section.access` сохранен. Role-layer теперь перечисляет
  только read-GET, ceiling - +5 write-маршрутов с `requires_global_admin`.
- `web/index.html`: `#/access/admins` - `v-if="isGlobalAdmin"` на "Удалить" и
  блоке add; подпись `data-admins-readonly` "Только просмотр" для non-global;
  список/бейджи/модалка/`#/access/roles` не менялись. `web/app.js` byte-identical.
- `routes.py` перепинен в обоих F8-пинах: `ROUTES_SHA256_F11 =
  453e17f8a1cd29d54fcdb187a6c6ccac53673426d3c284e6db2672acdeb604a5` с NOTE
  (S1/S2, Delta routes=0, DDL=0); канон и зеркало совпадают.

## 2. Независимо выполненные проверки (команды и факты)

| Проверка | Команда | Результат |
|---|---|---|
| Новый набор | `pytest tests/test_mod_acl_ux_m4c_acl_hardening.py -q` | **63 passed** |
| RED на базе | тот же test-файл, cwd/PYTHONPATH = base worktree `462568ed`, `--import-mode=importlib` | **19 failed, 44 passed** (совпадает с evidence; в т.ч. last-global-type remove -> 200 вместо 409) |
| C1+C2 read-model | `pytest tests/test_webapp_access_matrix_read.py tests/test_webapp_access_effective.py -q` | **141 passed** (17+124) |
| Существующие admin/roles | `pytest tests/test_webapp_api.py -k "Admins or Roles"`; `pytest tests/test_roles_admin.py tests/test_permissions.py tests/test_config_cache.py` | **31 passed**; **60 passed** |
| Pins | `pytest tests/test_round1025_f8_registry.py tests/test_mca23_planned_vs_actual.py -q` | **53 passed** |
| SHA-256 routes.py | `git cat-file blob 3b99094:web/api/routes.py` -> SHA-256 | **453e17f8...604a5** (tip и product совпадают; base `70875819...`) |
| Route-set | подсчет `^@api_router\.` | candidate **76** = base **76** |
| Protected blobs | `git rev-parse base:path` vs `tip:path` | `access.py`, `deps.py`, `permissions.py`, `services/access.py`, `config_cache.py`, `pg_db.py`, `database.py`, `web/app.js` - **IDENTICAL** |
| Schema/DDL | `services/database.py`/`pg_db.py` не менялись | target **48**, PG **DDL 0** |
| Синтаксис | `py_compile` измененных py; `node --check web/app.js` | rc=0; rc=0 |
| HTML encoding | bytes `web/index.html` | BOM **False**, CRLF **0**, LF **19973**, bytes **1483700** |
| Playwright (сам) | `python tools/ui_mod_acl_m4c_hardening_admins_e2e.py` (temp `MOD_ACL_HARDENING_SHOTS`) | **PASS 0 failure(s)**: non-global 1440/390 - 0 "Удалить"/0 add, "Только просмотр", без h-scroll; global - 4 "Удалить", add-блок |
| Browser Use (сам) | local Chrome/CDP, тот же стенд (`--serve`), TMA_STUB через `Page.addScriptToEvaluateOnNewDocument` | non-global 1440/390: 4 строки, 0 delete/add, note видима, `scrollWidth==vw`, 0 JS-ошибок; global 1440/390: 4 delete, 1 add, note отсутствует |
| Independent concurrency | cross-route I1 (post_admins demote A + remove B), cross-route I2 (demote wildcard A + remove wildcard B) | I1: **[200, 409]**, final 1 global; I2: **[200, 409]**, final 1 wildcard |
| No-lock control | runtime monkeypatch `_acl_mutation_lock` -> no-op, тот же I2 сценарий | **[200, 200]**, final wildcard **0** - lock действительно является сериализатором |
| Helper anti-drift | seeded admin/global_type/wildcard_custom/custom_access/moderator/user | helper == `deps.user_is_global_admin` на всех 6; I1={1,2,3}, I2={3} |
| Error matrix | 401/403/404/409/422/200 на 5 маршрутах | 401 missing initData; 403 non-global; read 200; unknown role 422; unknown admin/role 404; superuser rename 403; builtin rename 409; unknown section 422; positive assign 200 |
| Mutation probes | runtime-подмена helper'ов/guard'а без правки файлов | M2 (I2 off): superuser wildcard strip -> 200 (тест ждет 409; role-edit 409 с I1-сообщением - тест падает по detail); M3 (I1 off): 200; M4 (role-count-only): 200; M5 (no lock): 200/200. M1 подтвержден static diff + 403-матрицей. |
## 3. Находки

### 3.1. Блокеры

Нет. S1/S2/S3 не нарушены; non-global не получает write; lockout-инварианты
работают; preview/UI не создают ложного write-affordance; DDL/second ACL нет.

### 3.2. Nonblocking

**M4C-HARD-R1-N01 - BACKLOG_ONLY, low.** `post_admins` проверяет существование
роли (`routes.py:3407`) до `_acl_mutation_lock` (`:3410`). Конкурентный
`DELETE /api/roles/{name}` может удалить роль между проверкой и lock. В
production PostgreSQL `bot_admins.role_name` имеет FK (`pg_db.py:55`), а
`upsert_admin` (`config_cache.py:817-834`) не преобразует FK-ошибку; `post_admins`
ловит только `ConfigCacheUnavailableError` -> возможен 500. В fake-PG без FK
probe дал 200 и dangling-admin (role absent, admin assigned). Это **не**
security/lockout-баг: путь доступен только effective global admin, S1-граница и
I1/I2 не обходятся. Рекомендация: перечитать роль внутри lock или маппить
FK-ошибку в 409/422/404; не требует отдельного релиза.

### 3.3. Соседние наблюдения (не блокеры)

- Ceiling-`consumers` preview по-прежнему не перечисляет 4 write-маршрута
  `diagnostic_policy` (pre-existing; S3 добавляет только +5 ACL-write и не
  меняет resolver/decision). Не является регрессией кандидата.
- `BL-M4C-USER-ROLE-WILDCARD`, `BL-M4C-NONWILDCARD-CEILING`,
  `BL-M4C-RESERVED-ROLE-NAMES`, `BL-M4C-SUPERUSER-IMMUTABLE` остаются
  задокументированными backlog/политикой C3; S1-S3 их не расширяют.

## 4. Security-вывод

- **Эскалация снизу закрыта:** 5 write-маршрутов требуют effective global
  admin; custom `section.access` сохраняет только read (GET 200), write - 403
  до записи; two-step takeover и self-role-edit невозможны.
- **Lockout закрыт:** I2/I1 считают назначенных админов, блокируют только
  `>0 -> 0`, сохраняют существующие 409-сообщения; последняя строка админа,
  superuser/builtin/usage и role-level wildcard-guard сохранены; cross-route
  конкурентные демоции дают ровно один успех.
- **Нет нового ACL/store/DDL/флага:** `access.py`/`deps.py`/`permissions.py`/
  `config_cache.py`/`pg_db.py`/`database.py`/`app.js` байт-идентичны; route-set
  76=76; schema 48; PG DDL 0. C3 (revisions/audit/chat-override/recheck/DDL 1)
  не дублируется.
- **UI честный:** non-global видит read-only список и подпись "Только просмотр"
  без кнопок; global - прежние controls; 1440/390 без обрезки; 0 JS-ошибок.
- Остаточные риски: per-app lock требует single-process; N01 (не security);
  глобальный admin остается trust boundary (принятые backlog-политики не
  меняются). Live non-owner TMA - RFL, не owner QA.

## 5. Что осталось (release, не review)

1. DevOps: single-process confirmation; production preflight `bot_roles`/
   `bot_admins`/`chat_admins`; при аномалии - стоп.
2. Release assembly: `APP_VERSION` 2.58.233 + version-pin wave; routes pin
   остается `453e17f8...`; route-set 76.
3. Deploy/postdeploy: health/version/schema 48/DDL 0/identity/NRestarts; digest'ы
   без изменений; 401; read-only GET 200 (или RFL); journal 0 ERROR; disk
   audit/cleanup; rollback `462568ed`.
4. C3 - отдельный эпик после 2.58.233; S1-S3 не повторять.

## 6. Ограничения доказательства

- Playwright/Browser Use - локальный стенд с TMA_STUB/API-стабами, не live TMA;
  реальные POST-клики в UI не выполнялись (серверная граница - deterministic
  tests; UI-эффект скрытия controls проверен rendered).
- No production/SSH/LLM/deploy; VERIFIED не заявляется.
- Полные focused 334/2, pin-guard 856/4, B1/B2/B3, C1/C2 e2e и schema-smoke не
  перезапускались; проверены evidence, критические наборы перезапущены.
- N01 500-путь - статический вывод из схемы PG + uncaught exception; реальный
  PostgreSQL не поднимался; fake-PG показал dangling row.