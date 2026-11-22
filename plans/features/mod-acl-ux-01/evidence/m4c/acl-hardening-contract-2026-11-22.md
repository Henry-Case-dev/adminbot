# MOD-ACL-UX-01 — M4C ACL-hardening S1/S2/S3: контракт на 2.58.232

- Дата: **2026-11-22**, роль Architect, режим **read-only**. Продукт, тесты, карта, очередь,
  `progress_scope.json`, `workflow_state.md` не менялись; деплой/SSH/LLM не вызывались.
  Изменён только этот артефакт (коммит в planning `master`).
- Проверенная продуктовая база: **`462568ed7662cf5786a543bce8ecb6618e073c87` / 2.58.232**,
  ветка `release/mod-acl-m4c2-2.58.232`, schema **48**, PostgreSQL DDL **0**.
- Замороженные источники: `evidence/m4c/arch-decision-2026-11-20.md` (`e2f9bd45`) §0/§1.2/§4.6;
  `evidence/m4c/c1-contract-2026-11-21.md` (`74ac099e3`) §6; `evidence/m4c/c2-contract-2026-11-22.md`
  §0.4/§5; C2 review `a4d3ce033`; backlog `BL-M4C-ACL-ESCALATION` (`plans/backlog.md:732`);
  deploy **2.58.232** (`evidence/m4c/c2/release-2.58.232/deploy-2.58.232.md`) §2/§8.
- Метод: только `git show 462568ed:<path>` / `git grep` по этому SHA. Planning `master` — другая
  линия (C2 §1.3); номера строк ниже — указатели **production-дерева 2.58.232**, не рабочего дерева.
  Production-данные — из deploy evidence 2.58.232; повторный SSH в этом контракте не выполнялся.

---

## 0. Вердикт

**Архитектура подтверждена, объём backlog требует уточнений.** Решение «мутации ролей/глобальных
админов — только effective global admin; отдельный guard по **назначенным** админам; negative tests»
верно и не требует нового ACL, store, флага или DDL. Но backlog описывает только 2 маршрута и только
wildcard-эскалацию; фактическая поверхность шире (см. §2, D1–D7).

- **Builder может стартовать: да**, один Builder, один кандидат **S1+S2+S3**, ветка от
  production-tip `462568ed`, без owner-гейта и без owner QA. Условия — §9.
- **S1** закрывает источник: 5 write-маршрутов ролей/админов становятся global-admin-only.
- **S2** закрывает lockout: инварианты по назначенным админам (последний global admin, последний
  wildcard admin) на `upsert_admin`, `remove_admin` и снятии wildcard с роли.
- **S3** — проверяемость: negative-матрица, RED/GREEN, mutations, production-preflight, deploy/rollback.
- **C3** остаётся только за ревизиями/409-протоколом, durable audit, chat-override `DELETE`, recheck,
  legacy-инвентарём, DDL 1 и UI dirty/save; S1–S3 из C3 **изымаются** и здесь закрываются.
- Human Gate не требуется: предыдущие решения владельца (arch-decision §0 п.5, C1 §6.3) уже
  фиксируют global-admin-only и guard последнего админа; текущая задача прямо авторизует S1–S3.

### 0.1. Обязательные уточнения к backlog (D1–D7)

| # | Уточнение | Почему |
|---|---|---|
| D1 | Write-поверхность — **5** маршрутов, не 2: `POST /api/admins`, `POST /api/admins/remove`, `POST /api/roles`, `DELETE /api/roles/{name}`, `POST /api/roles/{name}/rename` | Все пять под `requires_permission("access")`; remove/delete/rename — тоже мутации ACL и тоже доступны custom-роли с `section.access` |
| D2 | Эскалация — **любое право**, не только wildcard: `sections` (models/keys/limits/…), `params`, `keys`, `actions` | `POST /api/roles` — whole-object upsert собственной роли; далее `POST /api/config` (models/keys), `POST /api/control/*`, raw-value путь и т.д. |
| D3 | Достаточно **назначить существующую** роль (`admin`/`moderator`/`local_admin`), создавать wildcard-роль не обязательно | `POST /api/admins` проверяет только существование роли (`routes.py:3381-3386`) |
| D4 | `guard_last_wildcard` — **role-level**; `remove_admin` уже считает назначенных wildcard-админов, а `upsert_admin` и снятие wildcard с роли — нет | `permissions.py:178-189`; `routes.py:3409-3420`; `routes.py:3478-3485` |
| D5 | Non-global демоция владельца — это **takeover + lockout владельца**, а не только lockout | Демоция (`upsert`) + самоповышение до `admin` — две легальные сейчас операции |
| D6 | C2 read-model: меняется **только metadata `consumers`** для `section.access`; resolver/decision/response не меняются | Иначе preview после S1 будет утверждать несуществующий write-путь (нарушение C2-инварианта «preview = фактические guard'ы»). Если Orchestrator запрещает любое касание `access_preview.py`, единственная альтернатива — оставить заведомо ложный consumers-список до C3; это не рекомендуется и должно быть оформлено отдельным finding, а не молчаливым пропуском |
| D7 | UI: в `#/access/admins` для non-global скрыть add/remove; список остаётся read-only | Иначе S1 оставляет кнопки, которые всегда дают 403; C1-page/preview не перестраиваются |

Отдельный запрет «role с `section.access` → wildcard» **не вводится**: он неполон (тот же путь даёт
models/keys/actions) и создал бы второй ACL. Закрывается источник — сама мутация. Потолок прав
(«нельзя выдать больше, чем имеешь») — отдельная политика C3/владельца, не S1.

**Нумерация:** в C1 §6.3 пункт «superuser wildcard» назывался S3; здесь он входит в **S2** (I2), а
**S3** — проверяемость/rollout по текущему заданию. Это осознанный перенос метки, не потеря объёма.

---

## 1. Проверенная база

| Файл | blob `462568ed` | bytes |
|---|---|---|
| `web/api/routes.py` | `2f0ff2ab1a7e1ae452dbf1bbd9d90221541aa438` | 373 480 |
| `web/api/access.py` | `a98cb5588f2fc17d612a20e85646b509e09061b5` | 41 548 |
| `web/api/deps.py` | `509b387d4894dda8575b6d36ab307e6fbb2a848c` | 13 110 |
| `services/roles.py` | `8f4d6457fc37ae0b309802683c4d8aefec921fbc` | 12 189 |
| `services/permissions.py` | `e20d46ebf1591bfa4f1c9df622d6babcb33d7ccb` | 9 230 |
| `services/access.py` | `7431ba68a7d4fb6da5ac9d029a9f0ddcc3e71880` | 25 122 |
| `services/access_preview.py` | `ac66a212012da73c4b22a0f3c7f908921f462140` | 44 147 |
| `services/config_cache.py` | `b0dc9bf4b277db5151a90eb45af3819a217ffb99` | 53 320 |
| `services/pg_db.py` | `00c641333703fe28c6bb75819d17cb3fefeb4f4a` | 42 128 |
| `web/index.html` | `1e14b3903cb885f51f0f9f9288c7e7a77682c719` | 1 483 306 |
| `web/app.js` | `851d85cf6393dd8bb6dcffe662f8e87d5976ff55` | 2 573 398 |

Production preflight 2.58.232 (deploy §2): `bot_roles` **4** (`admin`, `local_admin`, `moderator`,
`user`; `is_custom=false` у всех), `bot_admins` **3** (`admin` 1, `moderator` 2), custom-ролей с
`section.access`/wildcard **0**. `chat_admins` **1**. Это текущая база; S3 требует повторить preflight
перед деплоем (§5.5).

---

## 2. Сверка backlog с кодом 2.58.232

| # | Утверждение backlog | Вердикт | Факт / evidence | Следствие |
|---|---|---|---|---|
| B1 | `POST /api/roles` и `POST /api/admins` требуют лишь `requires_permission("access")` | **Подтверждено, но неполно** | `routes.py:3377`, `:3456`; тот же guard у `:3396` (`/admins/remove`), `:3519` (`DELETE /roles/{name}`), `:3561` (`/rename`) | D1: закрывать все 5 |
| B2 | Custom-роль с `section.access` может создать wildcard-роль | **Подтверждено** | `post_roles` (`:3452-3496`): `validate_permissions` не запрещает `wildcard`; для новой роли `guard_last_wildcard` не вызывается; `upsert_role` (`config_cache.py:848-864`) пишет любую роль | Закрывается S1 |
| B3 | …и назначить её себе | **Подтверждено, но есть путь короче** | `post_admins` (`:3373-3389`): только `role_name in cache.roles()`; `upsert_admin` (`config_cache.py:817-834`) без guard | D3: можно сразу назначить существующую `admin` |
| B4 | `guard_last_wildcard` не спасает | **Подтверждено частично** | `guard_last_wildcard` (`permissions.py:178-189`) считает **роли**; `remove_admin` отдельно считает назначенных wildcard-админов (`routes.py:3409-3420`); `post_admins` — без guard; `post_roles` вызывает role-guard только при снятии wildcard и не смотрит назначения (`:3478-3485`) | D4: нужны assignment-invariants |
| B5 | `upsert_admin` без guard → lockout | **Подтверждено** | `post_admins` не проверяет ни последнего админа, ни последнего wildcard/global admin; `upsert_admin` меняет `role_name` (`config_cache.py:822-831`) | D5: S2; для non-global это ещё и takeover |
| B6 | В production 0 custom ролей | **Подтверждено** | deploy-2.58.232 §2: 4 built-in / 3 admin / 0 custom | S1 сейчас не отнимает функцию ни у одного живого актора |
| B7 | `local_admin` limits/flags/reactions/content/chat_lore; `moderator` limits; `user` none | **Подтверждено, moderator уточнить** | `pg_db.py:625-645`: `moderator` = `sections:["limits"]` + `actions:["control.restart","control.stop","control.start"]`; `local_admin` = указанные 5 секций; `admin` = wildcard + `role_type=global_admin` | Backlog-описание moderator неполное |
| B8 | Исправление — только global admin **или** потолок прав | **Подтверждено; выбран global-admin-only** | `requires_global_admin()` уже существует (`deps.py:252-266`) и используется на других маршрутах | Новый ACL не нужен |

### 2.1. Дополнительные подтверждённые векторы (важнее wildcard-частности)

1. **Самоправка собственной роли.** `POST /api/roles` — whole-object upsert любой роли, включая роль
   вызывающего (`routes.py:3474-3491`). Custom-роль с `section.access` может добавить себе:
   - `models`/`keys`/`limits`/`content`/… → затем `POST /api/config` глобально пишет
     `param.<cat>.*`/`key.<cat>.*` (`routes.py:3195-3199`; `deps.can_edit_param:277-283`,
     `can_view_key_value:269-274`). Это смена конфигурации моделей/ключей (с существующими
     provider-key исключениями), а не косметика.
   - `actions: control.restart/stop/start` → `POST /api/control/*` (`routes.py:4514-4532`).
   - `edit_persona`/`edit_humor_library`/`edit_info` → соответствующие write-поверхности.
2. **Назначение существующей роли.** `POST /api/admins` даёт `admin` (takeover), `moderator`
   (control-действия), `local_admin` (глобальные секции limits/flags/reactions/content/chat_lore,
   т.к. `perms_global` = пресет). Создавать роль не нужно.
3. **Чужие админы.** `POST /api/admins/remove` под `access`: custom-роль может снять модератора
   (не последнего wildcard-владельца — тот защищён `:3409-3420`) и поэтапно сузить состав. Это
   административный DoS/tampering, даже если полного lockout нет.
4. **Двухшаговый takeover.** (a) `POST /api/admins {owner_id, "user"}` → владелец демотирован;
   (b) `POST /api/admins {self, "admin"}` → атакующий global admin. Оба шага сейчас 200.
   Это представительный end-to-end сценарий для RED-теста.
5. **Role-edit lockout.** Две wildcard-роли, единственный global admin назначен на custom-wildcard:
   `guard_last_wildcard` пропускает снятие wildcard (ролей ещё 2), админ теряет wildcard → 0
   назначенных global/wildcard админов → lockout. `post_roles` назначения не проверяет.
6. **Owner self-lockout.** Единственный global admin (prod: owner) может `POST /api/admins`
   перевести себя в `user`; `remove_admin` такое блокирует, `upsert_admin` — нет. После S1 это
   остаётся единственным путём lockout и закрывается S2.
7. **Superuser-объект.** `_is_superuser_role` защищает только rename/delete (`routes.py:3500-3512`,
   `:3527`, `:3570`); `POST /api/roles` может править права `admin` (снять wildcard — только если
   это не последняя wildcard-роль). `role_type` через API не задаётся (`RoleUpsert` `:137-140`),
   поэтому custom-роль нельзя превратить в `global_admin`-тип. Это подтверждает: отдельного
   «создания superuser» вектора нет, но снятие wildcard с superuser-роли должно подчиняться S2.

### 2.2. Что опровергнуто / не является вектором

- **Unauthenticated доступ.** `get_tma_user` (`deps.py:82-144`) даёт 401 без/с неверным initData;
  S1 не меняет этот слой.
- **9 write-маршрутов `web/api/access.py`** уже global-admin-only через inline `ctx.is_global_admin`
  (`access.py:410-412,454-456,557-559,582-584,609-611`; diagnostic — `_require_diag_admin:682-686`).
  S1 их не трогает; их регрессия — обязательна.
- **`POST /api/config` сам по себе** не даёт custom-роли с `access` прав на параметры: нужен
  `param.<category>.*`/`key.*`, которых у неё нет. Вектор возникает только после самоправки роли
  (B2/2.1.1).
- **`DELETE /api/roles/{name}`** не удаляет назначенную роль (`role_usage`, `routes.py:3533-3537`) и
  не удаляет superuser/builtin (`:3527-3532`); это destructive, но не эскалация. Всё равно
  закрывается S1 как мутация ACL.

### 2.3. Найдено рядом, но вне S1–S3 (backlog, не блокер)

| ID (предлагаемый) | Находка | Почему не S1–S3 |
|---|---|---|
| `BL-M4C-USER-ROLE-WILDCARD` | `POST /api/roles` может выдать builtin `user` роль `wildcard`/`access`; тогда **любой** TMA-пользователь станет global admin (`_user_permissions` fallback на `user`, `roles.py:118-126`) | Это ошибка владельца, а не эскалация снизу; после S1 доступна только global admin. Требует отдельного решения (запрет wildcard/access для `user`) |
| `BL-M4C-RESERVED-ROLE-NAMES` | Можно создать custom-роль с именем `superuser`/`global_admin`; она станет name-protected от rename/delete (`_is_superuser_role`) | Junk/UX, не эскалация; после S1 только global admin |
| `BL-M4C-SUPERUSER-IMMUTABLE` | `POST /api/roles` не делает superuser-роль полностью неизменяемой; снятие wildcard разрешено, если остаётся другой назначенный wildcard-админ | Предыдущее решение (C1 §6.3) — **условный** guard, не blanket; менять политику без владельца нельзя |
| `BL-M4C-NONWILDCARD-CEILING` | Non-wildcard `role_type=global_admin` может выдать себе wildcard (и обойти отсутствие bypass в `can_edit_param`) | Полный потолок прав — второй ACL; сейчас global admin = trust boundary, а тот же актор может назначить себе существующую wildcard-роль. Отдельная политика C3/владельца |

---

## 3. S1 — граница мутаций ACL

### 3.1. Политика (frozen)

> Мутации ролей и глобальных админов разрешены только **effective global admin**:
> `role_type == "global_admin"` **или** `perms.wildcard` **или** legacy имя роли `admin`.
> Чтение ролей/админов/дерева остаётся под `section.access`.

Это ровно существующий канон `deps.user_is_global_admin` (`deps.py:229-237`) и dependency
`requires_global_admin()` (`deps.py:252-266`). Новый матчер/ACL не вводится.

### 3.2. Точные изменения (5 маршрутов)

| Маршрут | Строка 2.58.232 | Было | Стало |
|---|---|---|---|
| `POST /api/admins` | `routes.py:3373-3389` | `Depends(requires_permission("access"))` | `Depends(requires_global_admin())` |
| `POST /api/admins/remove` | `routes.py:3392-3425` | то же | то же |
| `POST /api/roles` | `routes.py:3452-3496` | то же | то же |
| `DELETE /api/roles/{name}` | `routes.py:3515-3553` | то же | то же |
| `POST /api/roles/{name}/rename` | `routes.py:3556-3591` | то же | то же |

`requires_global_admin` уже импортирован (`routes.py:73`); новых зависимостей/полей нет.
Read-маршруты **не меняются**: `GET /api/admins` (`:3341`), `GET /api/roles` (`:3430`),
`GET /api/roles/tree` (`:3594`) остаются `requires_permission("access")` — custom-роль с
`section.access` сохраняет read-only доступ (C1/S4-175).

### 3.3. Superuser / role_type / is_custom

- `rename`/`delete` superuser-ролей — **403** без изменений (`:3527-3529`, `:3570-3572`).
- `POST /api/roles` по superuser-роли разрешён global admin, но снятие `wildcard` подчиняется S2
  (I2); blanket-immutability не вводится (предыдущее решение C1 §6.3 — условный guard).
- `role_type` не входит в `RoleUpsert` (`:137-140`) и не пишется `upsert_role` (`config_cache.py:853-860`);
  custom-роль не может стать `global_admin`-типом через API. Это проверено и фиксируется инвариантом.
- `is_custom` для существующей роли сохраняется (`:3486`), для новой может быть задан; это влияет
  только на rename/delete, не на права. Вне S1.

### 3.4. Self-escalation и принятый остаток

- Non-global **не может**: назначить себе любую роль; снять/сменить чужого админа; создать/изменить/
  удалить/переименовать роль; добавить себе wildcard/sections/params/keys/actions.
- Global admin **может** назначать роли/админов, включая себя; это не эскалация (он уже максимум).
- **Принятый остаток:** non-wildcard `role_type=global_admin` может выдать себе wildcard. Это не
  закрывается точечным правилом, потому что тот же актор может назначить себе существующую
  wildcard-роль; полный потолок прав — отдельная политика (`BL-M4C-NONWILDCARD-CEILING`, C3/владелец).

### 3.5. API-семантика S1

| Ситуация | Статус | Тело/деталь | Примечание |
|---|---|---|---|
| Нет/битый/просроченный initData | **401** | существующее | `get_tma_user`; без изменений |
| Аутентифицированный non-global (custom `access`, moderator, user, local_admin/DM) | **403** | `"только для глобального админа"` | Для валидного запроса; запись не выполняется |
| Effective global admin | 200 / 409 / 422 / 404 / 503 | существующие формы | Успешные response-shape не меняются |
| Неизвестная роль при назначении | 422 | существующее | `:3381-3383` |
| Неизвестная роль при delete/rename | 404 | существующее | `:3525-3526`, `:3568-3569` |
| Superuser rename/delete | 403 | существующее | `:3527`, `:3570` |
| Builtin rename/delete | 409 | существующее | `:3530`, `:3573` |
| Роль назначена | 409 | существующее | `:3533-3537` |
| Последний админ / последний wildcard / последний global | 409 | S2 | §4.4 |
| PostgreSQL | 503 при отсутствии пула (`ConfigCacheUnavailableError`); прочие ошибки БД — существующее поведение | без изменений | S1/S2 не меняют обработку хранилища |

Никакого нового 409-протокола ревизий (`expected_revision`/`current_updated_at`) в S1 нет — это C3.

---

## 4. S2 — инварианты назначенных админов и lockout

### 4.1. Определения (frozen)

Считаются **назначенные** админы (`bot_admins`), а не только роли:

- **I1 — last global admin:** существует ≥1 `bot_admins`-строка, чья роль effective-global:
  `role_type == "global_admin"` **или** имя роли `admin` **или** `permissions.wildcard == true`.
- **I2 — last wildcard admin:** существует ≥1 `bot_admins`-строка, чья роль имеет
  `permissions.wildcard == true`.

I1 и I2 — **разные** инварианты: `role_type=global_admin` без wildcard даёт I1, но не I2;
wildcard всегда даёт оба.

### 4.2. Guard «no-decrease» (не блокировать уже деградированное состояние)

Для каждой мутации строятся `before_roles/before_admins` (текущий cache-снимок) и
`after_roles/after_admins` (предлагаемое состояние). Блокировка — только при переходе **>0 → 0**:

```text
if |wildcard_admins(before)| > 0 and |wildcard_admins(after)| == 0  -> 409 (I2)
if |global_admins(before)|   > 0 and |global_admins(after)|   == 0  -> 409 (I1)
```

Так уже сломанное состояние (0 global) не блокирует восстановление, а случайное/злонамеренное
обнуление — блокируется. Порядок: I2, затем I1 (сохраняет существующее сообщение про «полный доступ»).

### 4.3. Точки применения

| Мутация | before → after | Что проверяется |
|---|---|---|
| `POST /api/admins` (upsert/reassign) | roles = cache.roles(); admins = cache.admins() с заменой/добавлением target | I2, I1 |
| `POST /api/admins/remove` | roles = cache.roles(); admins = cache.admins() без target | I2, I1 + существующий `len(admins)<=1` |
| `POST /api/roles` (снятие wildcard у существующей роли) | roles = cache.roles() с заменой target; admins = cache.admins() | I2, I1 + существующий `guard_last_wildcard` (role-level) |
| `DELETE /api/roles/{name}` | guard-логика не меняется; lock покрывает удаление | `role_usage` не даёт удалить назначенную роль; `guard_last_wildcard` — последняя wildcard-роль; I1/I2 не меняются |
| `POST /api/roles/{name}/rename` | guard-логика не меняется; lock покрывает rename | `role_type`/permissions переносятся каскадом (`config_cache.py:916-941`); I1/I2 не меняются |

Проверка выполняется **до** записи, в той же критической секции (§4.6). `upsert_role`/`upsert_admin`
пишут PG, затем `reload()`. Отсутствие пула — существующий `ConfigCacheUnavailableError` → 503;
прочие ошибки БД остаются существующим поведением (S2 не добавляет частичной записи и не меняет
обработку ошибок хранилища). Helper поднимает `RoleGuardError`; маршруты переводят его в 409 так же,
как уже делает `post_roles`/`delete_role`.

### 4.4. 409-семантика (человеческие причины)

| Случай | Статус | Detail |
|---|---|---|
| Удаление последнего админа (строка) | 409 | существующее `"нельзя удалить последнего админа"` |
| Снятие/удаление последнего **wildcard** админа | 409 | `"нельзя оставить систему без администратора с полным доступом"` (подстрока «полным доступом» сохраняется для существующего теста) |
| Снятие/удаление последнего **global** админа | 409 | `"нельзя оставить систему без глобального администратора"` |
| Попытка non-global | 403 | S1 |

Это те же 409, что уже используются для last-admin/last-wildcard; новый код статуса не вводится.

### 4.5. Что сохраняется

- `guard_last_wildcard` (`permissions.py:178-189`) остаётся: role-level инвариант «хотя бы одна
  wildcard-роль» не отменяется.
- `remove_admin` `len(cache.admins())<=1` (`routes.py:3404-3408`) остаётся.
- `delete_role` superuser 403 / builtin 409 / usage 409 / last-wildcard 409 — без изменений.
- `rename_role` superuser 403 / builtin 409 / collision 409 — без изменений.
- `role_type`/`is_custom`/`Permissions` матчер (`permissions.py:117-149`) — без изменений.

### 4.6. Конкурентность (обязательно для lockout)

Guard «check-then-write» неатомарен: две одновременные self-демоции могут оба пройти. Требуется
**per-app/loop-keyed `asyncio.Lock`** (создаётся лениво на `request.app.state`, не один
module-global `Lock` — иначе привязка к event loop ломает тесты), охватывающий
**снимок → guard → запись → reload** в пяти write-маршрутах. Это не новый store/ACL, а
сериализация существующих мутаций.

- Если deployment фактически single-process (Builder/DevOps проверяют число процессов на preflight)
  — lock достаточен. Если процессов >1 — **остановиться и эскалировать Architect**: per-process lock
  не даёт глобальной атомарности; альтернатива — PostgreSQL advisory lock в той же транзакции (без
  DDL), но это отдельное решение, не скрытая правка.

### 4.7. Audit

S1/S2 **не добавляют** durable audit и не пишут `chat_lore_history`. Остаются существующие
`logger.info` об успешных мутациях; допустим `logger.warning` о 403/409 без секретов. Durable
audit, «кто/когда/что», allowlist и защита prompt-текстов — **C3** (`BL-M4C-AUDIT-PROMPT`).

---

## 5. S3 — проверяемость, preflight, rollout

### 5.1. Negative-матрица S1 (все 5 write-маршрутов)

| Актор | Ожидание |
|---|---|
| Нет initData / битая подпись / просроченный auth_date | 401 |
| `role_type=global_admin`, пустые права | не 403 (200/409/422 по сценарию) |
| custom wildcard-роль | не 403 |
| legacy имя `admin`, `role_type=NULL`, пустые права | не 403 |
| custom-роль `sections:["access"]` | **403** на всех 5 |
| custom-роль `sections:["access"]` + попытка создать wildcard-роль / назначить себе `admin` | **403**, cache/БД без изменений |
| custom-роль `sections:["access"]` + попытка правки собственной роли (wildcard/models/keys/actions) | **403**, роль без изменений |
| moderator / user | 403 |
| local_admin chat-грант (DM/группа) | 403 (chat-грант не даёт глобальных мутаций) |
| DM-владелец без global-роли | 403 |
| Двухшаговый takeover (демоция владельца → самоповышение) | шаг 1 — 403, шаг 2 — 403, владелец/атакующий без изменений |

### 5.2. S2-тесты (дискриминирующие)

1. Единственный global admin (wildcard) reassign → `user` → **409**, роль не изменена.
2. Единственный global admin (`role_type=global_admin`, **без** wildcard) remove → **409** (это
   RED на базе: старый код разрешает, если есть другой админ).
3. Единственный wildcard admin remove → **409** (существующее поведение сохранено).
4. Два global admin: demote одного → **200**, второй остаётся.
5. Две wildcard-роли, единственный global admin назначен на custom-wildcard; снятие wildcard с
   этой роли → **409** (role-guard проходит, I2 ловит).
6. Та же схема, но владелец параллельно назначен на вторую wildcard-роль → **200** (нет over-block).
7. `remove_admin` последнего админа (строка) → **409** (существующее).
8. `post_admins` с новым Telegram ID (инварианты не убывают) → **200**.
9. Superuser `admin`: rename/delete → **403**; снятие wildcard при единственном wildcard-админе →
   **409**; роль без изменений.
10. Anti-drift helper'а: `role_type_of`/`Permissions` считают global-админа так же, как
    `deps.user_is_global_admin`, на seeded-ролях (admin, legacy admin, global type без wildcard,
    wildcard custom, moderator, user, custom access).

### 5.3. Регрессия

- **C1:** `#/access/roles` — страница, 3 вкладки, read-only non-global, 401/403/404/503, 390 без
  обрезки; `tests/test_webapp_access_matrix_read.py`, C1 e2e/node — зелёные.
- **C2:** `GET /api/access/effective` — те же `layers/decision/response`; `section.access` для
  custom — `mixed`; матрица/гранты — 403; только `consumers` metadata обновлена (§6.1).
- **C2 fail-closed:** strict `access_for`/`db_override_map` 503 — без изменений.
- **B1/B2/B3:** targeted node/e2e — без изменений (S1 не трогает Status/Analytics/UI-модули).
- **9 write-маршрутов `access.py`:** `web/api/access.py` **байт-идентичен** 2.58.232; non-global —
  403, global — не 403 (200/422/404/503); счётчик write-маршрутов = 9.
- **Существующие роли/админы-тесты:** `tests/test_webapp_api.py::TestAdmins/TestRoles`,
  `tests/test_roles_admin.py`, `tests/test_permissions.py`, `tests/test_config_cache.py` — зелёные;
  `test_update_keeps_is_custom_flag` (moderator) остаётся 200; `test_strip_wildcard_from_last_admin_role_409`
  — 409 (role-guard или I2, статус тот же). В `test_webapp_access_matrix_read.py::test_section_access_role_matrix_403`
  обновить **docstring** «S1 остаётся C3» → «S1 закрыт; read остаётся 200»; assertions (200 read /
  403 matrix) не меняются.
- **Pins:** `tests/test_round1025_f8_registry.py` (`ROUTES_SHA256_F11`), `tests/test_mca23_planned_vs_actual.py`
  (`ROUTES_SHA256_F11`) — переутвердить с NOTE (L-F11S-1); routes-set не меняется; `APP_VERSION`
  → 2.58.233 и все version-pins — bump-wave.

### 5.4. RED / GREEN / mutations

RED на `462568ed` (до правки) — обязательные падения:
- non-global write → сейчас 200/успех, тест ждёт 403;
- takeover (демоция владельца) → сейчас 200, тест ждёт 403;
- last-global-admin (`role_type` без wildcard) remove → сейчас 200, тест ждёт 409;
- role-edit lockout (2 wildcard-роли, единственный admin на custom) → сейчас 200, тест ждёт 409.

Mutations (каждая должна убить соответствующий тест):
- M1: вернуть `requires_permission("access")` на один write-маршрут → non-global тест падает.
- M2: убрать I2-вызов → role-edit/remove-wildcard тест падает.
- M3: убрать I1-вызов → last-global-type тест падает.
- M4: заменить no-decrease на старый role-count-only → role-edit lockout тест падает.
- M5 (если реализован concurrency-тест): убрать lock → второй одновременный demote проходит.

### 5.5. Production preflight (read-only, перед деплоем)

Повторить подход deploy-2.58.232 §2 (существующий read-only probe; без записи):

```sql
SELECT role_name, is_custom, role_type, permissions FROM bot_roles ORDER BY role_name;
SELECT telegram_id, role_name FROM bot_admins ORDER BY telegram_id;
SELECT chat_id, telegram_id, role_name FROM chat_admins ORDER BY chat_id, telegram_id;
```

Ожидание: **4 / 3 / 1**, custom-ролей **0**, custom с `section.access`/wildcard **0**; md5-якоря
deploy-2.58.232 §8 (`bot_roles 5446e7d4e1b3dbbb2620b900e3bd976f`,
`bot_admins 894309cda0acae0c1b48b54769e164ab`, `chat_admins 31d503dd97f6dff2649b6b18d25bd7c3`)
— для контроля дрейфа, не security-hash.

Правила:
- Любое расхождение — записать в release evidence; не «додумывать» причину.
- Если появился **неожидаемый global admin/wildcard** (custom-роль с wildcard, назначенная
  не-владельцу) — **не деплоить** до триажа: это уже активная аномалия ACL, а не латентная.
- Если появилась custom-роль с `section.access` у non-owner — S1 всё равно безопасен (снимает
  write-возможность), но актора/роль зафиксировать; read-GET после деплоя должен остаться 200.
- Preflight не является owner QA: выполняет DevOps/Builder.

### 5.6. Deploy / postdeploy

- Версия **2.58.233**, health 200, `APP_VERSION` совпадает, schema **48**, PostgreSQL **DDL 0**,
  identity `verified_deployed`, `NRestarts=0`.
- `bot_roles`/`bot_admins`/`chat_admins` — те же digest'ы (S1/S2 не пишут данные). Если владелец
  в окне деплоя сам менял роли — единственная допустимая дельта, объяснить в evidence.
- `POST /api/admins` без initData → **401** (live, сессия не нужна);
  read-only owner `GET /api/roles`/`/api/admins` → **200** при доступной реальной admin-сессии;
  если сессии нет — честный RFL, не owner QA и не блокер (deterministic-тесты покрывают).
  Позитивный owner-write **не выполнять** (данные не мутировать) — он доказан deterministic-тестами.
- Journal: 0 ERROR/CRITICAL/Traceback; `python manage.py disk audit` +
  `disk cleanup --apply` (deploy-пул keep=2) по project-правилу.
- Опциональное наблюдение: рост 403 на 5 маршрутах от owner = сигнал бага guard; от остальных —
  ожидаемо. Не обязательное evidence, не блокирует.

### 5.7. Rollback

- Откат на **`462568ed` / 2.58.232** + restart; schema/данные не меняются; штатный backup keep=2.
- Откат возвращает уязвимое состояние; применять только при доказанной регрессии кандидата, затем
  перевыпустить исправление. Security-регрессия не является причиной оставить откат.

---

## 6. Точный write scope

### 6.1. Продуктовые файлы

| Файл | Что меняется | Что не меняется |
|---|---|---|
| `web/api/routes.py` | 5 зависимостей → `requires_global_admin()`; S2-guard в `post_admins`/`remove_admin`/`post_roles`; per-app lock; использование helper'а из `services.roles` | Read-маршруты, response-shape, `access.py`-маршруты, существующие 403/409/422/404/503 |
| `services/roles.py` | Аддитивные pure-helpers: `is_effective_global_admin_role`, `assigned_global_admin_ids`, `assigned_wildcard_admin_ids`, `guard_admin_lockout(before_roles, before_admins, after_roles, after_admins)`; используют существующие `role_type_of`/`Permissions` | `access_for`, `AccessCtx`, strict-режим C2, presets, ранги |
| `services/access_preview.py` | Только `consumers` metadata для `section.access`: role-layer — read-GET; ceiling-layer — +5 write-маршрутов; guard-подпись `requires_global_admin`; комментарий «S1 закрыт» | Resolver, layers/decision, response-shape, strict/503, anti-drift логика |
| `web/index.html` | `#/access/admins`: `v-if="isGlobalAdmin"` на кнопке «Удалить» (`:11494`) и на блоке add (`:11498-11504`); честная подпись «Только просмотр» для non-global | Список админов, аватары/бейджи, модалка, `#/access/roles`, `#/access/local`, шапка/сетка |

`web/app.js` **не меняется**: строка гейтов уже говорит «access — **чтение** ролей/админов/дерева;
матрица и чатовые гранты — только global admin» (`app.js:33393`); после S1 она остаётся точной.

### 6.2. Явно не меняется

- `web/api/access.py`, `web/api/deps.py`, `services/permissions.py`, `services/access.py`,
  `services/config_cache.py`, `services/chat_params.py`, `services/pg_db.py` — **байт-идентичны**
  2.58.232. `requires_global_admin`/`user_is_global_admin`/`guard_last_wildcard` уже существуют.
- Никаких новых endpoint'ов/полей/флагов/таблиц/колонок/очередей; schema 48, DDL 0.
- Никакого второго ACL/resolver/store; S2 — pure-функции над существующими cache-снимками.
- **Флагов/настроек активации нет:** S1/S2 действуют безусловно для всех чатов/сред; «factory-off»
  состояния не существует. Приёмка проверяет фактический production-код и effective guard-путь, а не
  «включённый флаг». Откат — только код/релиз.
- C1 roles-страница, C2 preview-блок и его решения — не перестраиваются.
- `chat_lore_history`/audit — не пишутся (C3).

### 6.3. UI: Visual Preservation Map (минимальная дельта)

```text
BLOCK / route / selector: #/access/admins, #sec-admins (модалка «Роли»)
CURRENT PURPOSE: список глобальных админов + назначение/удаление
USER VALUE: увидеть, кто имеет доступ; владельцу — управлять
ACTION: REFINE
MUST PRESERVE: строки админов, avatar/display_name/telegram_id/role badge, модалка, closed/open,
               существующий GET /api/admins и read-only список для non-global
ALLOWED CHANGE: скрыть «Удалить» и блок add для non-global; подпись «Только просмотр»
DATA SOURCE / STATE: GET /api/admins (read), isGlobalAdmin из /api/access/me
INTERACTION: non-global — только чтение; global — без изменений
RESPONSIVE BEHAVIOR: без изменений; 390 без h-scroll
WHY: S1 делает мутации global-admin-only; кнопки, всегда дающие 403, — ложный affordance
```

```text
BLOCK / route / selector: #/access/roles (C1 page), [data-roles-pane="gates"] (C2 preview)
ACTION: KEEP
MUST PRESERVE: вся C1-структура/3 вкладки/read-only non-global/поиск/матрица; C2 preview-поля
ALLOWED CHANGE: нет
WHY: S1/S2 — серверная граница; UI уже honest/read-only; не перестраивать принятое
```

**Playwright обязателен** (1440/390): `#/access/admins` non-global — 0 кнопок «Назначить»/«Удалить»,
список виден; global — кнопки на месте; без overflow. **Browser Use** — affected-neighborhood check
той же модалки на локальном стенде (как C1/C2); если реальный Chrome/CDP недоступен, зафиксировать
blocked честно, не выдавать за выполненное. Скриншоты — в evidence кандидата.

### 6.4. Release-механика

- Ветка от `462568ed`; версия **2.58.233**; bump-wave всех version-pins.
- `routes.py` перепинивается в двух F8-тестах с NOTE (L-F11S-1); route-set не меняется; `pg_db.py`
  остаётся byte-identical (DDL 0).
- Точечные правки; **никакого repo-wide форматирования/переформата** (F8 byte-freeze, BOM/CRLF).
  `web/index.html` — сохранить существующие BOM/CRLF и не переформатировать шаблон.
- Manifest/rollback: previous `462568ed`/2.58.232; backup keep=2; disk audit/cleanup.

---

## 7. Волновая нарезка и порядок

**Рекомендация: один Builder, один кандидат, три внутренних коммита, один review/deploy.**

| Коммит | Содержание | Почему вместе |
|---|---|---|
| S1 | 5 guards + per-app lock | Меняет те же 5 handler'ов; отдельный релиз потребовал бы второй pin/bump/review |
| S2 | helpers + I1/I2 + guards + unit/http-тесты | S1 без S2 оставляет owner self-lockout и role-edit lockout; S2 без S1 оставляет takeover |
| S3 | admins-modal read-only, C2 consumers metadata, negative/RED/mutations, pins/evidence | Проверяемость и честность C2/UI относятся к тому же кандидату |

- Порядок: S1 → S2 → S3; после каждого — focused-тесты; финальный candidate — все три.
- Почему не отдельные релизы: пересечение `routes.py`/тестов/pins; два деплоя 2.58.233/234 без
  пользы; S1 и S2 — одна security-граница (нельзя оставить половинчатое состояние).
- **C3 начинается после 2.58.233** и rebase'ится на него; C3 **не повторяет** S1–S3.

### 7.1. Что остаётся C3 (не размывать)

- Ревизии/409: role content hash/`expected_revision`, `current_updated_at` для глобальных
  `param_permissions`, `expected_updated_at` для chat override; GET `updated_at` (C2 read уже есть).
- Durable audit: та же транзакция, существующий store, allowlist, **без prompt-текстов**;
  UI «История изменений»; закрытие «кто менял» для MAC-S8-505.
- `DELETE` чатового override («сбросить в наследование»), chat GET `updated_at` в UI.
- Recheck/revocation/generation-guard в долгих/retry-путях (MAC-S4-176, MAC-S10-17, MAC-S15-08).
- Legacy endpoint inventory/diff (S8-LEG-01), endpoint-level матрица.
- Один минимальный PG-DDL (CHECK enum) и связанная schema-механика.
- UI dirty/save bar, discard/apply, 409 conflict UX.
- Опциональные политики: полный permission-ceiling/делегирование, запрет wildcard/access для
  `user`, reserved role names, blanket superuser immutability (`BL-M4C-*` §2.3).

---

## 8. Acceptance (machine-checkable)

1. `requirements_gate.py check --stage plan` — зелёный на карте `mod-acl-ux-01` (до реализации).
2. S1 negative-матрица §5.1 — RED на `462568ed`, GREEN на кандидате.
3. S2-тесты §5.2 — RED на `462568ed` (минимум пп.1,2,5), GREEN; helper anti-drift — GREEN.
4. Mutations M1–M4 убиты; M5 — если реализован concurrency-тест.
5. Регрессия §5.3 зелёная; `web/api/access.py` byte-identical; write-route count = 9.
6. `routes.py` pin обновлён в обоих F8-тестах; `APP_VERSION=2.58.233`; route-set/`pg_db.py`/DDL 0/
   schema 48 — инварианты зелёные.
7. Playwright `#/access/admins`: non-global read-only (0 add/remove), global — controls; 390/1440
   без overflow; C1 roles page/C2 preview — без регрессии.
8. Reviewer: независимо проверил код, assertions (не тавтологии), counterexample (two-step takeover /
   last-global-type / role-edit lockout); verdict записан.
9. Deploy 2.58.233: health/version/schema/identity, digests unchanged, 401 unauth, read-only owner
   GET 200 при доступной сессии (иначе RFL), 0 ERROR; disk audit/cleanup; rollback `462568ed`.
10. C3 разблокирован; S1–S3 не дублируются в C3.

---

## 9. Условия старта Builder и границы

- **Старт: да.** Один Builder, ветка `release/mod-acl-hardening-2.58.233` от `462568ed`
  (не от planning `master`), один кандидат S1+S2+S3.
- Перед кодом: `requirements_gate.py check --stage plan`; зафиксировать в Assignment, что S1–S3
  изъяты из C3.
- Один writer на `web/api/routes.py`, `services/roles.py`, `services/access_preview.py`,
  `web/index.html`; C2 postdeploy binding (read-only) не конфликтует; C3 не параллелить.
- Preflight single-process — до деплоя; при >1 процессе остановиться (§4.6).
- Human Gate/owner QA не требуются. Проверки — агентские; RFL (live non-owner session) не
  назначается владельцу и не блокирует S1–S3.

---

## 10. Явные не-действия

- Не менялись продукт, тесты, `requirements-map.json`, `progress_scope.json`, `workflow_state.md`,
  `backlog.md`; коммит — только этот артефакт.
- Не добавлялись endpoint'ы/поля/флаги/DDL/таблицы/очереди/второй ACL/store.
- Не ослаблялись C1 UI, C2 strict/503/no-leak/anti-drift, `guard_last_wildcard`, superuser/builtin
  guards, `role_usage`.
- Не деплоилось, SSH/LLM не вызывались, VERIFIED не заявлялся.
