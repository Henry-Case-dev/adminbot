# MOD-ACL-UX-01 — M4C «Доступы → Роли и права»: архитектурное решение

- Дата: **2026-11-20**, роль Architect, режим **read-only**. Продукт, тесты, `requirements-map.json`,
  `workflow_state.md`, `progress_scope.json` не изменялись; коммитов нет.
- База фактов: deployed **`26b8880c` / 2.58.222** (schema 48 SQLite, DDL 0). Номера строк ниже —
  указатели этого дерева; после **2.58.223 (W3 503 fix)** и M4B B1–B3 их нужно перепроверить
  (`web/app.js`, `web/index.html`, `web/static/app.css` меняются M4B; access-код — нет).
  Продуктовая работа — только от release tip, **не** от planning `master`.
- Входы: `m4b-m4c-brief.md` §2/§5/§9, `design-m3-2026-11-16.md` §4.8/§5.4/§6.4/§8/§11,
  `plans/owner_inputs/2026-11-09-mod-acl-ux-01.md` §8, AC-10/AC-13, правило
  «simulation != granted».

## 0. Вердикт

**ARCHITECT_ADJUSTMENT_REQUIRED.** Целевой wireframe §4.8 переиспользуется, но фактическая
модель прав в 2.58.222 — **два независимых слоя**, а design/UI местами подают их как один.
Без корректировки C1 нарисует «эффективные права», которых нет, C2 покажет ложный 403/allow,
C3 создаст второй write-path или потеряет права при конфликте.

Минимальные корректировки (обязательны для C1–C3):

1. Разделить **«Права роли»** (`bot_roles.permissions`: sections/params/keys/actions → API-guard)
   и **«Доступ к параметрам»** (`param_permissions` default ⊕ global override, `chat_params.
   perm_overrides` ⊕ грант `chat_admins` → `GET/POST /api/config`). Не сводить в один чекбокс.
2. C2 — только серверный **read-model поверх существующих резолверов** (`roles.access_for`,
   `access.effective_matrix/can_view/can_edit`, `deps.user_has_permission`); никакого второго ACL
   и никакой клиентской реконструкции политики.
3. C2 — **fail-closed**: при недоступном PG/кэше preview обязан вернуть 503, а не «нет гранта»/
   «дефолт». Существующий fail-open `access_for`/`db_override_map` для runtime сохраняется, для
   preview вводится strict-режим тех же функций.
4. C3 — ревизии/409 на **существующих** write-paths; чатовый override получает недостающие
   `GET` (C2) и `DELETE` (C3, «сбросить в наследование»); audit — durable, в существующем
   `chat_lore_history`, без второй таблицы; один минимальный PG-DDL (CHECK enum), SQLite schema 48.
5. C3 — до приёмки S8-501/S8-506 закрыть **эскалацию прав**: `POST /api/roles` и `POST /api/admins`
   сейчас под `requires_permission("access")`, поэтому кастомная роль с `section.access` может
   создать wildcard-роль и назначить её себе. Рекомендуемая политика — мутации только global admin
   (см. §4.6); если Orchestrator выберет делегирование, нужен потолок прав, а не текущий guard.

---

## 1. Фактическая база 2.58.222 (что есть и чего нет)

### 1.1. Два независимых слоя авторизации

| Слой | Хранилище / резолвер | Что решает | Где применяется |
|---|---|---|---|
| **A. Права роли** | `bot_roles.permissions` (`sections/params/keys/actions/wildcard`), `services/permissions.requires_permission` (`services/permissions.py:117`), `web/api/deps.user_has_permission` (`web/api/deps.py:240`) | API-guard: `/api/roles`, `/api/admins`, `/api/access/*`, `edit_info`, `control.*`, глобальная запись `POST /api/config` (`param.<key>`), raw key (`key.<key>`) | Глобальная роль актора; грант чата **не** учитывается |
| **B. Доступ к параметрам** | `param_permissions` (`default_matrix` ⊕ global override), `chat_params.perm_overrides`, `chat_admins(role_name)`; `services/access.effective_matrix` (`services/access.py:229`), `can_view_param` (`:278`), `can_edit_param` (`:288`), `services/roles.access_for` (`services/roles.py:140`) | Видимость/правка **значений** в `GET/POST /api/config` с `X-Chat-Id`; `can_edit_param` требует chat-грант (или global admin / DM owner) | Чат-скоуп; глобальный `POST /api/config` слой B **не** использует (`deps.can_edit_param`, `web/api/deps.py:277`) |

Следствия, которые нельзя замалчивать:

- `GET /api/config` в global scope слой B не применяет; секреты фильтруются отдельно
  (`web/api/routes.py:637`). В chat scope — `can_view_param` + secret-фильтр.
- `POST /api/config` global пишет по `param.<key>` роли (`routes.py:3152+`), chat — по матрице
  и chat-гранту (`routes.py:910+`). Поэтому «матрица» — это **дефолт/override для чатов**, а не
  право глобальной записи; текущая подпись «действует для всех чатов сразу» вводит в заблуждение.
- `requires_permission("access")` / `user_has_permission` (`web/api/deps.py:192`, `:240`) —
  **только** глобальные права роли + global-admin bypass. Chat-грант не даёт доступ к `/api/roles`
  или `/api/admins`.

### 1.2. Инвентарь read/write (проверено по коду)

| Что | API / код | Состояние |
|---|---|---|
| Роли | `GET /api/roles` (`routes.py:3426`), `POST /api/roles` (`:3444`), `DELETE /api/roles/{name}` (`:3507`), `POST /api/roles/{name}/rename` (`:3548`) | Есть; `role_name/permissions/is_custom/role_type`; нет ревизии, нет durable audit; upsert — **whole-object** |
| Дерево прав роли | `GET /api/roles/tree?role_name=` (`routes.py:3586`) | Есть: categories → params/keys + actions, `checked`; нет `group/nav/tab` метаданных |
| Матрица параметров | `GET /api/access/param_permissions` (`web/api/access.py:320`), `PUT/DELETE .../{key}` (`:374`, `:400`) | Есть; `default`, `view_roles/edit_roles`, `nav/tab/group/title/secret`; **нет** `updated_at` в ответе; GET при ошибке PG отдаёт дефолт (fail-open) |
| Чатовый override прав | `POST /api/access/chats/{id}/param_permissions/{key}` (`access.py:425`) | Есть запись; **нет GET**, **нет DELETE**; `set_chat_params` вызывается **без** `expected_updated_at` |
| Глобальные админы | `GET/POST /api/admins` (`routes.py:3341/3369`), `POST /api/admins/remove` (`:3388`) | Есть; guard — `access`; `added_by/created_at`; upsert не двигает `created_at` |
| Чатовые гранты | `POST/DELETE /api/access/chats/{id}/admins` (`access.py:242/287`); `GET /api/chat_lore/admins?chat_id=` (`web/api/chat_lore.py`) | Запись есть; GET отдаёт **только telegram_id** без роли/added_by; GET `/api/access/chats/{id}/admins` **отсутствует** |
| Эффективные права Actor+Scope | — | **Нет** |
| Preview / «Проверить доступ» | — | **Нет** (есть только `diagnostic_policy/explain` — другой домен, `access.py:534`) |
| Ревизия/409 ролей | `bot_roles` без `updated_at` (`services/pg_db.py:46`) | **Нет** |
| Ревизия/409 global param | `param_permissions.updated_at` есть (`pg_db.py:164`), но GET/PUT/DELETE её не читают/не проверяют | **Нет контракта** |
| Ревизия/409 chat param | `chat_params.set_chat_params(expected_updated_at=…)` уже поддерживает (`services/chat_params.py:450`), `ChatParamsConflict` (`:47`) | Механизм есть, endpoint его **не использует** |
| Audit ролей/глобальных прав | — | Только `logger.info`; durable нет |
| Audit чатовых грантов | `chat_lore_history.field='chat_admin'` (`access.py:242/287`, `chat_lore_store.py`) | Есть, но в access-пути `old/new` = имена ролей **без target telegram_id**; в lore-пути `new_value=str(telegram_id)` — форматы расходятся |
| Audit чатовых override | `chat_lore_history.field='chat_params'` (`services/chat_params.py:543+`) | Есть `changed_by`, old/new — **весь root**, включая prompt-тексты; наружу в ACL-audit отдавать нельзя |
| «История изменений» в UI | `web/index.html:11412+`, `web/app.js:31500+` | Строка «в этой сессии правки не сохранялись» — **клиентская**, не серверный audit |

### 1.3. Фактический rendered UI (Playwright, байты 26b8880c)

Проверено на реальном `web/index.html`/`web/app.js` (Playwright/Chromium, API-стабы, без
production-доступа; TMA-заглушка, реальные initData не фабриковались):

| Вьюпорт | Факт |
|---|---|
| 1440×900 | `#/access/roles` — **модалка** `.modal-card` 672×720 (x=384), поверх страницы с заголовком «Матрица ролей»; один вложенный скролл `.modal-body` (581 px видно / 1141 px контента); роли — 4 строки, матрица — 5 групп; горизонтального скролла страницы нет |
| 390×844 | модалка 390×776; `.modal-body` 629/1337 px; кнопки роли «Переименовать/Удалить» **обрезаются справа** (нет переноса/меню); горизонтального скролла страницы нет |
| Оба | audit-строка: «Кто меняет: … · Когда: в этой сессии правки не сохранялись · Что и где: глобальная матрица…» — подтверждает отсутствие серверного «кто/когда» |

Скриншоты/замеры: `C:\Users\main\AppData\Local\Temp\opencode\m4c-ui-audit\`
(`access-roles-desktop.png`, `access-roles-mobile.png`, скрипт `m4c_visual_audit.py`).
Это read-only аудит текущего состояния; durable скриншоты C1 делает Builder/Reviewer на кандидате.

**Visual architecture check:** Playwright — выполнен на deployed-байтах. **Browser Use — ограничен,
не выдан за выполненный:** существующий локальный стенд M4A (`tools/ui_mod_acl_m4_catalog_serve.py`)
стыкует только `/api/config`, а не `/api/roles`/`/api/access/*`, а живой TMA-сеанса на 2.58.222
сейчас **0 valid sessions**. C1 обязан закрыть Browser Use на стенде с этими стабами и реальным
Chromium; до этого визуальная приёмка считается частичной, а не «зелёной».

### 1.4. Расхождения design / owner / deployed

| Design/owner | 2.58.222 | Следствие |
|---|---|---|
| §4.8 табы `[Просмотр][Изменение][Запуск/действия]` как одно дерево выбранной роли | «Права роли» (A) и матрица параметров (B) — разные сущности; матрица не роль-центрична | C1: три зоны `Права роли` / `Доступ к параметрам` / `Фактические гейты`; не сливать |
| §4.8 «глобальная матрица действует для всех чатов» | B влияет на chat scope; global write идёт по A | C1: честная подпись «дефолт/override для чатов; глобальная запись — по правам роли» |
| §6.1 `/api/access/*` уже даёт preview | preview/effective отсутствуют | C2: два аддитивных GET; без второго резолвера |
| §5.4 409 `current_updated_at` для записи прав | у ролей нет версии; у `param_permissions` `updated_at` не используется; chat override не шлёт токен | C3: контракт ревизий (роль — content hash; global — `updated_at`; chat — `expected_updated_at`) |
| S8-502 «разделы Статус/Модули/ИИ/Память/Аналитика/Доступы/PERMsoc» | `bot_roles` sections = categories (prompts/models/keys/limits/flags/reactions/content/memory/temporal) + `access` + `chat_lore`; `/api/status` — любой TMA, `/api/analytics/*` — global admin; page-level прав нет | C1: показывать **фактические** секции и гейты; не выдумывать «право видеть Статус»; S8-502 формулировать как «IA + фактические гейты» |
| S8-503 действия read/write/run/delete/rebuild/restart/test/export/see_history | `ACTIONS_TREE` — 7 действий (`services/permissions.py:50+`); embeddings/analytics/llm-test — `requires_global_admin`/inline, не role-настройка | C1: 7 actions + read-only «только владелец» для остального; не создавать фиктивные action id |
| S8-504 «модуль-владелец» | `ParamSpec` (`services/param_catalog.py`) не содержит module owner; `ModuleSpec.settings_groups/model_slots` (`services/module_registry.py:36`) дают выводимого владельца | C1: владелец выводится UI-join по `group`→`modules[].settings_groups/model_slots`; неуникально → «общий/инфраструктура», без backend-GAP |
| S8-PREV-01 «путь до backend guard» | один и тот же ресурс проверяется разными guard'ами в global/chat | C2: путь из слоёв A и B с именами реальных функций; не один «allowed» |

---

## 2. Классификация 28 строк M4C

Классы: `UI` — без backend/DDL; `API-R` — аддитивное read-only; `API-W` — write/ревизия/audit;
`TEST` — guard/negative/evidence; `RFL` — живое натуральное событие/актор недоступны (не owner QA).
Строки могут иметь несколько классов; в колонке «куда» — первый инкремент.

| # | req_id | Класс | Куда | Источник / почему |
|---|---|---|---|---|
| 1 | MAC-S0-10 | UI | C1 | `#/access/roles` уже route (`app.js:611/2037/2099`), но рендерится модалкой (`index.html:11413`); нужна страница, права/гранулярность сохранить |
| 2 | MAC-S4-175 | UI | C1 | 401/403/404/503 и «безопасная часть» — существующие ответы; `/api/access/me` даёт роль/чаты |
| 3 | MAC-S4-176 | API-W + TEST + RFL | C3 | Нужен повторный ACL-check в retry/чатовом override; натуральный долгий запрос — RFL |
| 4 | MAC-S5-293 | UI + evidence | C1 | Инвариант: не удалять группы/пункты; проверка count/parity с `/roles/tree` + матрицей |
| 5 | MAC-S5-294 | UI | C1 | 403 не заменять пустой таблицей: отдельная карточка отказа, safe-часть |
| 6 | MAC-S8-501 | UI + API-R (1 GET) | C1 | `/api/roles`, `/api/admins` есть; чатовые гранты с ролью — новый `GET /api/access/chats/{id}/admins`; guards `_is_superuser_role`/`role_usage`/last admin |
| 7 | MAC-S8-502 | UI | C1 | Показывать фактические sections/actions/гейты; page-level прав нет — не выдумывать |
| 8 | MAC-S8-503 | UI | C1 | `ACTIONS_TREE` + read-only inventory guarded endpoints; embeddings/analytics/llm-test — «только владелец» |
| 9 | MAC-S8-504 | UI | C1 | `param_catalog` metadata уже в матрице; module owner выводится из `modules[].settings_groups/model_slots`; fallback честный |
| 10 | MAC-S8-505 | API-R + API-W audit | C2 + C3 | Effective Actor+Scope и чтение override — C2; «кто/когда» глобальных прав — только durable audit C3 |
| 11 | MAC-S8-506 | API-W + UI | C3 | Dirty state + ревизии/409 + audit; существующие write-paths, без второго store |
| 12 | MAC-S8-520 | API-R + RFL | C2 | Резолвер проверяем на real global/moderator/DM owner; `chat_admins` local_admin grant есть (1), но live non-editor сеанса нет; user/custom нет → RFL |
| 13 | MAC-S8-521 | UI | C1 | Полные payload'ы уже есть; поиск/дерево/свёрнутость — клиентские; без одного длинного scroll |
| 14 | MAC-S8-522 | UI + API-R/W | C1/C2/C3 | Поиск key→owner→state (C1); чтение чатового override (C2); `DELETE` чатового override (C3) |
| 15 | MAC-S8-523 | API-R + UI + API-W | C2/C3 | Preview при смене роли/scope (C2); сохранение через реальные API и 409/recheck (C3) |
| 16 | MAC-S8-524 | TEST + RFL | C3 | Embeddings уже только global admin (`web/api/memory_agi.py:479`); negative local admin/no session — тесты; real local admin — RFL |
| 17 | MAC-S10-17 | API-W + TEST + RFL | C3 | Recheck в доступных write/retry путях; долгая публикация — RFL |
| 18 | MAC-AC-13 | UI + API-R | C1/C2 | Страница/группы/поиск — C1; путь preview — C2; полностью закрывается после C2 |
| 19 | MAC-S15-08 | UI + API-W | C3 | Смена роли/чата при открытой матрице: generation-guard + 403/409; запись запрещена после отзыва |
| 20 | MAC-S15-09 | evidence | C1/C3 | Устаревшие `param_permissions` не удалять без плана; в C1/C3 нет авто-миграции/чистки |
| 21 | MAC-S15-13 | UI + TEST | C1/C3 | Чтение вкладки ≠ правка ключа/чужая настройка: `can_view_param`/`can_edit_param`, secret-фильтр; negative-тест |
| 22 | MAC-S15-1-08 | UI | C1 | Поиск по уже загруженным данным, 0 запросов на символ, без чтения истории; 403 не прятать |
| 23 | MAC-S8-PAGE-01 | UI | C1 | Страница; модалки — только подтверждение удаления/одного гранта |
| 24 | MAC-S8-PAGE-02 | UI + evidence | C1 | Route/deep link/Back; `bot_roles`/`bot_admins`/`chat_admins`/`param_permissions`/`permissions.py`/`access.py` не заменяются |
| 25 | MAC-S8-LAY-01 | UI | C1 | 220–280 px роли, flex-grid справа, один основной scroll, максимум один виртуализированный список |
| 26 | MAC-S8-PREV-01 | API-R + UI | C2 | Новый effective/preview GET + панель; read-only, без закрытых данных |
| 27 | MAC-S8-LEG-01 | API-R/script + evidence | C3 | Diff-инвентарь `section/action/param` против реальных guarded endpoints; legacy не удалять |
| 28 | MAC-S8-SEC-01 | UI + TEST | C1/C3 | Mobile/initData/RBAC/401-403-404-503/секреты; существующие guards, negative-тесты |

### 2.1. Сводка по классам

- **Полностью UI-only (13):** MAC-S0-10, MAC-S4-175, MAC-S5-293, MAC-S5-294, MAC-S8-502,
  MAC-S8-503, MAC-S8-504, MAC-S8-521, MAC-S15-1-08, MAC-S8-PAGE-01, MAC-S8-PAGE-02,
  MAC-S8-LAY-01, MAC-S8-SEC-01.
- **UI + один аддитивный GET (1):** MAC-S8-501 — `GET /api/access/chats/{chat_id}/admins`
  (иначе `/api/chat_lore/admins` теряет роль и `added_by`; см. §2.2).
- **Аддитивный read-only API (C2):** MAC-S8-505, MAC-S8-520, MAC-S8-522 (read-часть),
  MAC-S8-PREV-01, MAC-AC-13 (preview-часть), MAC-S8-523 (preview-часть), MAC-S15-13 (read-часть).
- **Write/ревизия/audit (C3):** MAC-S8-506, MAC-S8-523, MAC-S4-176, MAC-S10-17, MAC-S15-08,
  MAC-S8-522 (reset-часть), MAC-S8-LEG-01, MAC-S15-09 (инвариант/evidence), MAC-S8-524 (тесты).
- **RFL (натуральный актор/событие):** MAC-S8-520 (live non-editor: `chat_admins` local_admin grant
  есть, но рабочего non-editor сеанса/user/custom нет), MAC-S8-524 (реальный local_admin-сеанс),
  MAC-S4-176/MAC-S10-17/MAC-S15-08 (натуральный долгий запрос + отзыв), MAC-S8-506 (натуральный
  конфликт двух окон). Детерминированные тесты обязательны и не заменяются RFL; RFL не назначает
  owner QA и оформляется только после решения Reviewer.

### 2.2. Обязательный аддитивный GET для C1

`GET /api/access/chats/{chat_id}/admins` — global admin only; 404 нет профиля; 503 PG.

```
[{"telegram_id":123,"role_name":"local_admin","added_by":456,
  "created_at":"…","display_name":null|"…"}]
```

Источник — `chat_admins` (существующая таблица), `display_name` — best-effort
`global_user_display_info` (как `/api/admins`, `routes.py:3341`), без секретов. Он нужен, потому
что `GET /api/chat_lore/admins` возвращает только ID и не различает `local_admin`/`moderator`.
Без него MAC-S8-501 закрывается лишь частично («все — local_admin» было бы ложью).

### 2.3. RFL — почему и что именно

- **MAC-S8-520.** `bot_admins`: 2 moderator + 1 global_admin; `chat_admins`: 1 local_admin grant.
  Отдельного реального non-editor **сеанса** (свой initData/UI) для local_admin нет, `user/custom`
  в production нет; на 2.58.222 — 0 valid Mini App sessions. Серверный `effective` можно прогнать
  по реальному moderator и по local_admin-ID, если это отдельный человек; но live-наблюдение его
  собственного экрана/сессии — RFL. Фабриковать initData/менять production-данные запрещено.
- **MAC-S8-524.** Негативные тесты local admin/без сессии делаются детерминированно (fixtures,
  dependency override, 401 без initData); реальный local_admin-сеанс — RFL по той же причине.
- **MAC-S4-176 / MAC-S10-17 / MAC-S15-08.** Натуральный долгий запрос с отзывом прав в середине
  не создаётся в access-странице; C3 покрывает доступные write/retry-пути детерминированным
  тестом (hook/два клиента), а live-событие — RFL с названным gap. Не выдавать стенд за live.
- **MAC-S8-506.** Детерминированный конфликт двух клиентов/вкладок обязателен; натуральный
  конфликт «второй админ сохранил в тот же момент» — RFL.

RFL не назначает owner QA и не блокирует C1/C2; для C3 он оформляется только после решения
Reviewer, с `approved_postrelease_wait`, если это единственный оставшийся gap.

---

## 3. C1 — страница «Роли и права» (read-only + существующие write-affordances)

### 3.1. Границы

C1 **не добавляет** новых write-контрактов, preview, чтения чатовых override или audit. Он
переносит существующую модалку в страницу, сохраняет работающие role/matrix-действия (role save,
matrix toggle/reset) в их текущем прямом поведении, чтобы не отнять функцию; C3 переводит их на
dirty/409. Для не-global роли с `section.access` запись **не предлагается** (read-only), потому
что серверная политика мутаций сейчас небезопасна (§4.6). Если Orchestrator выберет строгий
read-only C1 для всех, включая global admin, это временно отнимет существующую функцию до C3;
рекомендуется сохранить текущие действия global admin, но не расширять их.

### 3.2. Источники данных

| Блок | API | Guard | Примечание |
|---|---|---|---|
| Контекст/скоуп | `GET /api/access/me`, `GET /api/access/chats` (`access.py:153/193`) | TMA | роль, чаты, DM |
| Роли | `GET /api/roles` (`routes.py:3426`) | `access` | + `revision` в C3 |
| Дерево роли | `GET /api/roles/tree?role_name=` (`routes.py:3586`) | `access` | `checked`; метаданные group/nav — join с матрицей |
| Глобальные назначения | `GET /api/admins` (`routes.py:3341`) | `access` | `role_name/added_by/created_at` |
| Чатовые назначения | **new** `GET /api/access/chats/{id}/admins` | global admin | роль + target; 403/404/503 различать |
| Матрица | `GET /api/access/param_permissions` (`access.py:320`) | global admin | `default`, `view_roles/edit_roles`, `nav/tab/group/title/secret` |
| Модуль-владелец | `GET /api/config` → `modules` (существующий ключ) | TMA | join `group`→`settings_groups/model_slots`; fallback «общий/инфраструктура» |
| Audit / preview / chat overrides | — | — | **не в C1** (C2/C3) |

### 3.3. IA и компоновка

```text
#/access/roles
Доступы / Роли и права                         [Весь бот ▼]
Настройка доступа к разделам и действиям.      [← Назад в Доступы]
┌ РОЛИ (220–280) ┐ ┌ [Права роли] [Доступ к параметрам] [Фактические гейты] ┐
│ ● admin        │ │ [Поиск: раздел / ключ / название…]   [Только изменения]│
│   local_admin  │ │ Выбрана: local_admin · Весь бот                          │
│   moderator    │ │ Разделы ▸ / actions ▸ / параметры ▸                     │
│   user         │ │ … чекбоксы, наследование/override, владелец модуля …     │
│   custom…      │ │                                                          │
│ [+ Создать]    │ │                                                          │
└────────────────┘ └──────────────────────────────────────────────────────────┘
```

- **Права роли** — дерево `sections` (фактические категории + `access` + `chat_lore`) и
  `actions` из `/api/roles/tree`; `checked/indeterminate` сохраняются. Это слой A.
- **Доступ к параметрам** — матрица `nav → tab → group → param` из `/api/access/
  param_permissions`; колонки «Чтение/Запись» — `user/moderator/local_admin`; бейдж
  `дефолт`/`переопределение`; `secret` только бейджем, без значения. Это слой B.
  Подпись: «Действует в чатах без своего перекрытия; глобальная запись настраивается правами
  роли, а не этой матрицей».
- **Фактические гейты** — read-only disclosure: `access`, `edit_info`, `edit_persona`,
  `edit_humor_library`, `control.*`, `debug.config`, `section.chat_lore` + chat-грант,
  `requires_global_admin`-операции (analytics/oversight/embeddings/llm-test/cover seeded).
  Никаких чекбоксов; это объяснение, почему часть операций «только владелец».
- Табы design §4.8 `[Просмотр][Изменение][Запуск/действия]` **заменяются** этой тройкой:
  первые два смешивали слой A и B. Это и есть архитектурная корректировка, а не косметика.

### 3.4. Поиск, дерево, производительность

- Данные грузятся один раз на scope/role: `/api/roles`, `/api/admins`, `/api/access/chats`,
  `/api/access/me`, матрица (global admin), новый chat admins GET; роль-дерево — 1 запрос при
  выборе роли. Поиск — **клиентский** по уже загруженным `key/title/group/nav`; **0 запросов на
  символ**, без чтения `chat_lore_history` и без «бесконечной» подгрузки.
- Группы свёрнуты по умолчанию; раскрывается выбранный раздел/группа; на mobile — одна группа.
  Один основной scroll страницы; внутренний scroll — только если роль-список станет длинным
  (максимум один виртуализированный список, позиция/фокус сохраняются). Никаких трёх вложенных
  scroll, как в текущей модалке (факт: `.modal-body` 581/1141 px).
- Счётчик «N из M» — из фактических данных, не хардкод 259. Поиск покрывает все пункты,
  включая keys/actions; hidden-параметры не скрывать без отдельного решения (флага hidden в
  матрице сейчас нет).

### 3.5. Состояния, auth, mobile

- `401` — «Сессия устарела», открыть заново; `403` — «Нет доступа», роль + безопасная часть;
  `404` — выбранная роль исчезла (другое окно) → обновить список; `503` — «Сервис временно
  недоступен», без пустой таблицы/дефолтной матрицы; `200 []` — честное «ролей нет».
- Блочные отказы: роли 200 + матрица 403 → показать роли и карточку «матрица только владельцу»;
  чатовые назначения 403 → «только владелец», не пустой список. Это S4-175/S5-294.
- **Fail-closed чтение:** `GET /api/access/param_permissions` при ошибке PG должен отдавать 503,
  а не `default=true` для всех; `GET /api/roles`/`/roles/tree` при недоступном кэше/PG — 503, а не
  «ролей нет». Это небольшая правка существующих read-эндпоинтов (без DDL), обязательная для
  честного C1; сейчас `db_override_map` fail-open (`services/access.py:84`).
- Mobile: switcher ролей над деревом; группы по одной; действия роли — в overflow-меню (текущий
  факт 390 px: кнопки обрезаются); тач-цели ≥44; нет horizontal overflow; Back в шапке.
- Секреты: только `{configured,last4}`/маска в других экранах; в матрице/дереве — бейдж `secret`,
  raw-значений нет.

### 3.6. Protected superadmin / last admin

Использовать существующие guards, не изобретать новые в C1:

- `_is_superuser_role` (`routes.py:3464+`) — запрет rename/delete `admin/global_admin/superuser`
  и роли с `role_type=global_admin`.
- `_is_builtin_role` — запрет rename/delete встроенных.
- `cache.role_usage` + FK `bot_admins` — запрет delete занятой роли.
- `remove_admin` (`routes.py:3388`) — 409 последнего админа и последнего wildcard-админа.
- UI: disabled + человеческая причина; не показывать «Удалить» там, где сервер вернёт 403/409.
- C1 **не** позволяет не-global роли редактировать роли/назначения (read-only); global admin
  сохраняет текущие действия. C3 закрывает серверную эскалацию (§4.6).

### 3.7. Visual Preservation Map (фактический текущий UI)

| BLOCK / route / selector | CURRENT PURPOSE | USER VALUE | ACTION | MUST PRESERVE | ALLOWED CHANGE | DATA / STATE | INTERACTION | RESPONSIVE | WHY |
|---|---|---|---|---|---|---|---|---|---|
| `#/access` hub, «Мой доступ» + карточки разделов | вход в Доступы, безопасная сводка роли | понять свою роль и куда идти | **KEEP** | карточки, «Мой доступ», роли/чаты | только ссылка/Back с подстраницы | `/api/access/me`, `/api/access/chats` | клик по разделу | 1 колонка на mobile | это safe-part при 403 и точка возврата |
| `#/access/roles` header «Матрица ролей» | заголовок страницы под модалкой | ориентация | **REFINE** | route/deep link, breadcrumb «Доступы» | один заголовок «Роли и права», без дубля с модалкой | route | Back | sticky header | сейчас два заголовка (страница + модалка) |
| Модалка «Роли и права» `.modal-card` 672×720 | вся матрица в popup | быстрый доступ | **REDESIGN** | роли/матрица/поиск/аудит-строка | вынести в страницу; modal только для confirm | `/api/roles`, tree, matrix | убрать nested scroll | 390 — full-screen sheet→page | owner §8.1: страница, не modal; факт 672 px/один scroll |
| Карточка «Роли» (`#sec-roles`) | список ролей, create, rename/delete | управление ролями | **REFINE** | названия, wildcard/custom/type, disabled-причины, create | actions в overflow на mobile; «назначено» из admins | `/api/roles`, `/api/admins`, new chat admins | выбор роли → дерево | 390: без обрезки кнопок | факт: кнопки обрезаются на 390 |
| Карточка «Матрица ролей» (`#sec-matrix`) | per-param view/edit, default/reset | гранулярные права | **MOVE** | все группы/пункты, чекбоксы, `default`, reset | вкладка «Доступ к параметрам»; один scroll; без вложенного modal | `/api/access/param_permissions` | toggle/reset (C1 direct, C3 dirty) | desktop table, mobile cards | нельзя терять 259/фактические пункты |
| Audit-строка `[data-access-audit]` | «кто/когда/что» | доверие | **REFINE** | кто меняет, scope | C1: честно «в этой сессии»; C3: серверный audit | client session → C3 API | открыть историю (C3) | текст wrap | сейчас не серверный audit |
| Редактор роли (modal tree, `openRoleEditor`) | правка sections/params/keys/actions | точная настройка | **MOVE** | checked/indeterminate, wildcard, dirty guard, действия | правый pane вкладки «Права роли»; не отдельная modal | `/api/roles/tree` | раскрытие/поиск | mobile one group | большая modal-в-modal запрещена owner §8.2 |
| `#/access/local` «Локальные админы» | чатовые гранты | управление local_admin/moderator | **KEEP** | отдельный экран, роли | не сливать с ролями; ссылка | `/api/chat_lore/admins`, POST/DELETE access | add/remove | mobile | другая сущность (грант чата), не роль |
| Footer «Закрыть» модалки | выход | — | **REMOVE** | Back | page Back/шапка | route | Back | — | страница не закрывается modal-кнопкой |
| «Создать роль» input | новая custom-роль | расширяемость | **KEEP** | inline/confirm, имя | modal только подтверждение | `/api/roles` | create → open | mobile full width | сохранить функцию |

**Новый layout (достаточно для Builder):** desktop ≥1280 — grid `220–280px / minmax(0,1fr)`,
gap 16, один page scroll; header 48–64 px; tabs 40 px; search 44 px; role list — простой список
(виртуализация только при >~30 custom); right tree groups collapsed, выбранная роль раскрыта;
matrix groups collapsed; «Фактические гейты» collapsed. Tablet 768–1199 — role column 220 или
drawer, один column. Mobile <768 — scope+role switcher сверху, tabs горизонтально внутри полосы,
одна группа, role actions в `⋯`, footer Back, save bar только C3 и не поверх клавиатуры.
Loading — skeleton/spinner по блоку; empty — «нет ролей/пунктов»; error — 401/403/404/503
разными карточками. Motifs: существующие glass-карточки, aurora, `badge`, `btn-ghost`,
`btn-accent`, `matrix-table`; **не** превращать страницу прав, роли, матрицу, preview, audit в
generic KPI/dashboard; никаких donut/radial и выдуманных score.

### 3.8. Acceptance C1

- Playwright 1440/1280/768/390/320: `#/access/roles` — страница (нет `.modal-backdrop` для
  ролей), breadcrumb/Back, левая колонка 220–280, нет h-scroll, один основной scroll, все
  роли/группы из API, поиск находит каждый key/title, 0 сетевых запросов на ввод, role switch —
  1 запрос, scope switch — 1–2; 403/404/503/401 разными состояниями; 390 — actions не обрезаны.
- Node: чистые helper'ы поиска/группировки/owner-derivation; mutation: убрать группу → fail;
  скрыть secret badge → fail; поиск только по title → fail; вернуть modal → fail.
- Browser Use на локальном стенде с реальными `/api/roles`/`/api/access/*` стабами; скриншоты
  desktop/tablet/mobile в `evidence/m4c/c1/`; baseline CMV пересобрать осознанно (сетка меняется).
- MAC-S8-501/502/503/504/521/AC-13(page part) — evidence; S8-502 принимается в формулировке
  «IA + фактические гейты», иначе строка остаётся PENDING с названным gap.

---

## 4. C2 — effective/preview (аддитивный read-only)

### 4.1. Новые endpoint'ы

1. `GET /api/access/chats/{chat_id}/param_permissions` — global admin; DM — только владелец.
   Ответ: `{chat_id, updated_at, items: {key: {view_roles, edit_roles, updated_at?, changed_by?}}}`.
   Только **sparse** override'ы (не все ключи), без значений/секретов. 404 нет профиля, 403
   чужой DM, 503 PG. `updated_at` — токен C3; `changed_by` — null до C3.
2. `GET /api/access/effective?telegram_id=&chat_id=&resource=&operation=` — `get_tma_user`.
   - `telegram_id` отсутствует/равен вызывающему → self; иначе только `user_is_global_admin`.
   - `chat_id` отсутствует → global scope; для DM `chat_id` разрешён только self (чужой DM → 403).
   - `resource` — канонический namespace: `section.<id>`, `param.<pg_key>`, `key.<pg_key>`,
     `action.<id>`; `operation` — `view|edit` для param/key, `execute` для action; иначе 422.
   - 404 — только если запрошен несуществующий chat profile (для chat override); неизвестный
     resource → 422, не пустой allow.

### 4.2. Резолвер — только существующие функции

| Шаг | Функция | Что даёт |
|---|---|---|
| Actor+scope | `roles.access_for(telegram_id, chat_id, cache, strict=True)` (`services/roles.py:140`) | `role_global/role_chat/perms_global/perms_chat/rank/is_dm_owner` |
| Слой A (API/global write) | `deps.user_has_permission(cache, telegram_id, required)` (`deps.py:240`) + `user_is_global_admin` (`:229`) | фактическое решение guard'а, включая global-admin bypass |
| Слой B (чат) | `access.effective_matrix(key, db_override, chat_override)` (`services/access.py:229`) + `can_view_param`/`can_edit_param` (`:278/:288`) | view/edit решение по матрице и chat-гранту |
| Raw key | `deps.can_view_key_value` (`deps.py:269`) | право на raw-значение (не маску) |
| Chat-грант metadata | `chat_admins` row (`role_name, added_by, created_at`) | кто/когда назначен |
| Override source | `param_permissions.updated_at`; `chat_profiles.updated_at`; C3 audit | источник/момент/автор |

**Strict-режим:** `access_for(..., strict=True)` и strict-чтение override'ов/чата (аддитивный
параметр или отдельная обёртка тех же функций) — при PG/кэш-сбое **raise → 503**. Runtime
fail-open (`access_for` default) не меняется: бот должен жить при PG down. Preview — объяснение,
поэтому fail-open запрещён: иначе он покажет ложный «нет гранта»/«дефолт». Это ключевой контракт.

### 4.3. Форма ответа и путь решения

```json
{
  "mode": "self|delegated",
  "preview": true,
  "note": "Предварительная проверка. Права не изменены.",
  "actor": {"telegram_id": 123, "display_name": "…", "global_role": "moderator",
            "role_type": "moderator", "is_global_admin": false, "is_dm_owner": false},
  "scope": {"kind": "global|chat|dm", "chat_id": -100…, "title": "…"},
  "resource": {"namespace": "param.limits.x", "kind": "param",
               "title": "…", "secret": false},
  "chat_grant": {"role_name": "local_admin|null", "added_by": 456,
                 "created_at": "…", "source": "chat_admins|dm_owner|none"},
  "layers": [
    {"id": "role", "label": "Права роли", "decision": "allowed|denied",
     "reason": "wildcard|section|param|action|no_match|global_admin_bypass",
     "guard": "web.api.deps.user_has_permission", "required": "param.limits.x",
     "matched": "section.limits", "consumers": ["POST /api/config (global)"]},
    {"id": "chat_matrix", "label": "Доступ к параметру в чате",
     "decision": "allowed|denied|not_applicable",
     "reason": "edit_role|view_role|no_chat_grant|matrix_absent|dm_owner",
     "source": "default|global_override|chat_override",
     "matrix": {"view_roles": ["moderator","local_admin"],
                "edit_roles": ["local_admin"]},
     "guard": "services.access.can_edit_param",
     "consumers": ["POST /api/config (X-Chat-Id)"]}
  ],
  "overrides": {
    "global": {"present": true, "updated_at": "…", "changed_by": null},
    "chat": {"present": false, "updated_at": "…", "changed_by": null}
  },
  "evaluated_at": "2026-11-20T…Z",
  "resolver": "roles.access_for+access.effective_matrix+access.can_*+deps.user_has_permission/v1"
}
```

Правила: `decision` по слоям не сворачивать в один «allowed» без подписи слоя; для global scope
`chat_matrix.decision="not_applicable"` (слой B не участвует в global write); для section/action
один слой A; для `key.*` — raw-value слой A + отдельная строка «маска config». `changed_by` null
до C3 — честно «автор не записан», не выдумывать.

### 4.4. «Simulation != granted», auth, секреты

- Только GET; нет заголовка импersonation, нет записи, нет «войти как». Preview вызывает **те же**
  guard-функции; actual backend guard остаётся обязательным. UI: «Права не изменены».
- Self-preview разрешён любому валидному TMA-пользователю (разбор своего 403), но chat scope —
  только если `can_access_chat`; чужой DM/чат → 403. Delegated (другой telegram_id) — только
  global admin. Это не даёт кастомной `access`-роли перечислять чужие права.
- В ответе нет значений параметров, prompt-текстов, raw-ключей, `last4` и чужих настроек; только
  role names, booleans, матрицы, title, timestamps.
- 401 (нет initData), 403 (delegated/чужой DM/нет чата), 404 (нет chat profile), 422 (resource/
  operation), 503 (PG/кэш strict). 403 не подменять пустым ответом.

### 4.5. Производительность и анти-дрейф

- Один вызов на явную проверку (кнопка/смена selection), не на символ. Сервер: cache roles/admins,
  один запрос `chat_admins`, один `param_permissions` map, один chat profile; истории не читает;
  ответ — единицы KB. Никакого полного перебора `chat_lore_history`.
- Обязательный тест анти-дрейфа: для матрицы (actor × resource × scope) `layers[].decision`
  сравнивается с фактическим `user_has_permission`/`can_view_param`/`can_edit_param` на тех же
  входах. Любое расхождение — fail. Это доказательство «без второго резолвера».
- C2 не закрывает S8-505 полностью: «кто» для глобальных override появляется только в C3 audit;
  строка bind'ится после C3 либо принимается с явно названным gap (не рекомендуется).

### 4.6. Acceptance C2

- Python: shape/401/403/404/422/503; self/delegated/DM; no-secrets test (grep ответа на значения/
  `last4`/prompt); strict PG-down → 503, не default/deny.
- Анти-дрейф тест (выше) + mutation: заменить `can_edit_param` на «rank>=2» → fail; убрать
  chat-грант → fail; вернуть fail-open при PG down → fail.
- Playwright: preview-панель; смена роли/чата/ресурса обновляет путь; allowed/denied; source/
  moment; «права не изменены»; mobile stack; 403/503.
- Live на deployed bytes: real global_admin + moderator + owner DM; `chat_admins` local_admin grant
  можно проверить серверным preview (если это отдельный реальный человек), но **live-сеанс**
  non-editor (его собственный UI/initData) сейчас недоступен; user/custom — fixtures, live RFL
  (фабрикация initData/данных запрещена). На 2.58.222 — **0 valid Mini App sessions**: для любого
  live-сеанса нужен свежий реальный initData, иначе честный RFL.

---

## 5. C3 — запись, dirty state, 409, audit

### 5.1. Существующие write-paths (второй не создавать)

| Объект | Путь | Механизм | Действие C3 |
|---|---|---|---|
| Роль | `POST /api/roles` (`routes.py:3444`) | whole-object upsert (`cache.upsert_role`, `config_cache.py:848`) | + `revision`, `expected_revision`/`create_only`, audit в той же транзакции |
| Роль | `DELETE /api/roles/{name}` (`:3507`), `POST /{name}/rename` (`:3548`) | guards + `delete_role`/`rename_role` | + optional `expected_revision`, audit |
| Глобальный админ | `POST /api/admins` (`:3369`), `POST /api/admins/remove` (`:3388`) | `upsert_admin`/`remove_admin` (`config_cache.py:817/836`) | + guard последнего **назначенного** wildcard, audit; мутация только global admin |
| Чатовый грант | `POST/DELETE /api/access/chats/{id}/admins` (`access.py:242/287`) | `chat_admins` + `chat_admin` history | + `access` audit (target id), мутация уже global admin |
| Global param | `PUT/DELETE /api/access/param_permissions/{key}` (`access.py:374/400`) | upsert/delete (`services/access.py:115/125`) | + `expected_updated_at` CAS, audit в транзакции |
| Chat param | `POST /api/access/chats/{id}/param_permissions/{key}` (`access.py:425`) | `chat_params.set_chat_params` (`:450`) | + `expected_updated_at`; **new DELETE** для reset-to-inherit; audit |
| Значения настроек | `POST /api/config` | `param_permissions` не пишет; это значения | **вне C3** (кроме recheck retry, §5.5) |

### 5.2. Ревизии и 409

**Роль (DDL 0).** `GET /api/roles` добавляет `revision`:

```
sha256(canonical_json({role_name, permissions: Permissions.to_dict(),
                       role_type, is_custom}))
```

`Permissions.to_dict()` уже сортирует массивы (`services/permissions.py:96+`). `POST /api/roles`
принимает optional `expected_revision` и `create_only`:
- `create_only=true` и роль существует → 409 `{code:"conflict", reason:"role_exists", current}`;
- `expected_revision` задан, роль отсутствует → 409 `{code:"conflict", reason:"role_absent"}`;
- задан и не совпал → 409 `{code:"conflict", reason:"revision_mismatch",
  current_revision, current:{permissions, role_type, is_custom}}`;
- без токена — прежний upsert (backward compatible).
`DELETE`/`rename` принимают optional `expected_revision` (query/body) с той же проверкой до
изменения. `POST`/`GET` возвращают новый `revision`. Это закрывает stale create/rename/recreate.

**Global param (DDL 0).** `GET /api/access/param_permissions` добавляет `updated_at` (nullable;
прямое чтение строк, не 60-сек кэш). `PUT` body `expected_updated_at`, `expect_absent`:
- `expect_absent=true` и строка есть → 409 `override_exists`;
- `expected_updated_at` задан и строки нет/не совпал → 409 `override_absent`/`revision_mismatch`
  + `current:{view_roles,edit_roles}`, `current_updated_at`;
- CAS: `UPDATE … WHERE key=$1 AND updated_at=$2 RETURNING updated_at`; 0 строк → conflict; insert
  без токена — прежний upsert.
`DELETE` — optional query `expected_updated_at`; mismatch → 409; строки нет → 404 (UI: «уже
наследует», без ложного «сохранено»).

**Chat param (DDL 0).** `POST` body `expected_updated_at` + optional `expect_absent`; передаётся в
`set_chat_params` (механизм уже есть). На `ChatParamsConflict` — 409 с `current_updated_at` и
`conflicting` (`chat_params.py:188`) — наружу только ключи `perm_overrides` (не весь root с
prompt-текстами). `DELETE /api/access/chats/{id}/param_permissions/{key}` — read-modify-write:
прочитать root, убрать key, записать с токеном; 404 нет key; 409 stale. Это **reset to
inheritance**, он не трогает глобальную роль/матрицу (S8-522).

**Токен чата — profile-wide** (`chat_profiles.updated_at`): любое параллельное изменение
чатовых значений даёт 409 на запись прав. Это безопасно (нет потери), но шумно; UI показывает
«матрица прав изменена в другом окне» и перечитывает. Введение второго per-namespace токена —
второй источник ревизии; не вводить без доказанной необходимости.

### 5.3. Dirty state / UX

- Изменения накапливаются в локальном списке `{scope, entity, key/role, field, before, after}`;
  заголовок «Изменения: N», кнопки «Отменить все»/«Сохранить». До сохранения ничего не пишется.
- Подтверждение показывает **точный** список («3 изменения: …»), не «применить всё».
- Сохранение: role — один `POST` (атомарно, whole-object); матрица — последовательные `PUT`/
  `DELETE` по существующим endpoint'ам, **без batch-эндпоинта** (не второй write-path). После
  каждого ответа обновлять токен из ответа. При 409/403/422 остановиться, показать per-item
  статус: «сохранено N, не сохранено M», без «Сохранено» для неуспешных.
- 409 UI: серверный `current`/`conflicting` + diff «добавлено/удалено»; действия «Применить снова»
  (перечитать, пересчитать diff, повторить только неконфликтные) и «Оставить серверное»
  (отбросить локальное). Никакого автоматического retry без пользователя.
- Двойной клик: in-flight set, кнопка disabled; повторный POST не создаёт вторую запись.
- После сохранения — перечитать затронутые GET'ы; baseline dirty сдвигать только по
  подтверждённым элементам. Смена scope/роли во время запроса: generation-guard, поздний ответ
  не применяется к новому scope; запись всегда содержит исходный chat_id.
- S15-08: если права отозваны/роль исчезла — 403/404, save запрещён, показать причину; не
  «сохранить в пустоту».

### 5.4. Audit

**Что реально есть:** `chat_lore_history` (`pg_db.py:90`): поля `chat_id, field, changed_by,
old_value, new_value, created_at`; CHECK допускает `manual/auto/auto_enabled/auto_period_hours/
auto_window_hours/remap/chat_admin/chat_params/chat_keys/gates` (`pg_db.py:202–207`).
`chat_admin` пишется и access-путём (роль, без target id), и lore-путём (target id) — формы
расходятся; `chat_params` пишет весь root (включая prompt-тексты) — в ACL-audit его нельзя
отдавать. Для ролей/`bot_admins`/глобальных `param_permissions` durable audit **нет**, только
`logger.info`. In-memory `diagnostic_policy._audit_log` (`services/diagnostic_policy.py:272`) —
другой домен и не durable; не переиспользовать как M4C audit.

**Рекомендуемое решение (DDL 1, без второй таблицы):** добавить в CHECK значение `access` и писать
компактные строки в **ту же** `chat_lore_history`:
- `chat_id=0` — глобальные сущности; `chat_id=<id>` — чатовые. Sentinel 0 уже используется
  (`services/chat_keys.py:33`).
- `field='access'`, `changed_by=actor` (NULL = система), `old_value`/`new_value` — компактный JSON:
  `{v:1, entity:"role|admin|chat_admin|param_global|param_chat", op:"upsert|delete|rename|set|reset",
  role_name?, telegram_id?, key?, before?, after?}`. Никаких значений, raw-ключей, prompt-текстов.
- Запись — **в той же транзакции**, что мутация: roles/admins (`config_cache`), global param
  (`services/access`), chat param (`set_chat_params(conn=…)`), chat admin (`access.py`). Ошибка
  audit → rollback мутации (fail-closed). Это защита от «изменено без следа».
- Чтение: `GET /api/access/audit?scope=global|chat&chat_id=&entity=&limit=50` — global admin;
  `WHERE chat_id=$1 AND field='access' ORDER BY created_at DESC, id DESC LIMIT $2` (существующий
  индекс `chat_lore_history(chat_id, created_at DESC)`, `pg_db.py:102`); лимит ≤200; без
  полнотекстового поиска по истории. Возвращает `created_at, changed_by, entity, op, key/role/
  telegram_id, before, after`; 403/404/503.
- UI: «История изменений» — drawer/панель, scope = текущий (Весь бот/активный чат), фильтр
  entity, 50 строк, «Показать ещё» до 200; без revert (revert — новый write-path, не входит).
- Старые `chat_params`/`chat_admin` строки в ACL-audit не отдавать; `access`-строки не показывать
  в lore-таймлайне (front-end фильтр или фильтр history-endpoint), чтобы не путать.
- **Fallback при запрете DDL:** писать те же компактные JSON в `field='chat_params'`/`chat_admin`
  с `entity` внутри; это даёт durable audit без DDL, но семантика поля вводит в заблуждение и
  требует tech-debt записи. Если и это запрещено — S8-505/S8-506 остаются PENDING с названным
  gap («кто/когда глобальных прав не хранится»); не выдавать лог за audit.

**Совместимость/rollback:** SQLite schema остаётся 48; меняется только PG CHECK (идемпотентный
DROP/ADD, уже практикуется). Старый код не пишет `access` и не читает его; новые строки ему не
мешают (кроме возможного отображения `field=access` в lore-таймлайне чата — без секретов, но
шумно; поэтому фильтр в том же релизе). Rollback кода безопасен; данные audit сохраняются.

### 5.5. Recheck ACL/scope

- Чатовый override и `_write_chat_overrides_with_retry` (`routes.py:855+`): на retry после
  конфликта **перерезолвить** `access_for`/матрицу по свежему `perm_overrides` и проверить
  `can_edit_param` до второй записи; отзыв прав → 403, а не «дописать». Сейчас комментарий
  `routes.py:855+` явно говорит «пере-проверка не нужна» — для M4C это больше не верно.
- Preview — read-only, без защищённых данных; recheck не требуется.
- Долгие публикации/генерации (cover/lore/LLM) — **вне C3**: их натуральный сценарий не создаётся
  в access-странице; S4-176/S10-17 в этой части — RFL с названным gap. Не заявлять закрытие
  «тестом на стенде» как live.
- Все записи C3 выполняют guard в начале запроса; для коротких транзакций окно TOCTOU минимально.
  Отдельный «fresh check внутри транзакции» для ролей/админов — только если Reviewer докажет
  необходимость; это не бесплатно (доп. чтение в транзакции) и не должно становиться вторым
  резолвером.

### 5.6. Обязательные security-корректировки C3

| # | Дефект (evidence) | Минимальная коррекция | Тест |
|---|---|---|---|
| S1 | `POST /api/roles`/`/api/admins` под `requires_permission("access")` (`routes.py:3373/3448`); роль с `section.access` может создать wildcard-роль и назначить себе → эскалация | Мутации ролей/админов — `requires_global_admin()` (или ceiling: нельзя выдать право, которого нет; нельзя wildcard без wildcard). Рекомендуется global-admin-only; чтение остаётся `access` | custom access role → 403 на POST wildcard/assign; global admin → 200 |
| S2 | `guard_last_wildcard` считает **роли**, не назначенных админов (`permissions.py:178`); `upsert_admin` без guard (`config_cache.py:817`) | Считать назначенных wildcard-админов (`bot_admins` join); guard на смену/удаление последнего назначенного wildcard; не оставлять lockout при не назначенной wildcard-роли | удалить/сменить последнего назначенного wildcard → 409; unassigned wildcard роль не спасает |
| S3 | `post_roles` не защищает superuser от снятия wildcard (только rename/delete, `routes.py:3464+`) | UI: права superuser read-only; сервер: не снимать wildcard с superuser, если это оставляет <1 назначенного wildcard/global_admin | superuser wildcard off → 409/403; UI disabled |
| S4 | Нет GET/DELETE чатового override (`access.py` routes) | C2 GET; C3 DELETE через `set_chat_params` | reset не меняет global/role; 404/409 |

S1–S3 — **in-scope** для C3, потому что S8-501/S8-506 прямо обещают protected superadmin/last
admin и безопасную запись. Если Orchestrator вынесет их в отдельный urgent lane, C3 не может
честно закрыть S8-501/S8-506; это должно быть записано, а не замаскировано UI.

### 5.7. Acceptance C3

- Python: role `create_only`/revision/rename/delete 409; global param `expect_absent`/CAS 409;
  chat override `expected_updated_at` 409 + `conflicting`; chat DELETE reset; audit row на каждую
  мутацию (entity/op/changed_by/scope), audit failure → rollback; audit read 403/404/503/limit;
  S1–S3 negative; recheck retry 403. No-secret grep.
- Node/Playwright: dirty list, confirm, per-item result, 409 diff/reapply/discard, reload,
  double-click, scope switch during save, mobile save bar/keyboard, audit drawer; no «Сохранено»
  без ответа; 401/403/404/503.
- Deploy: backup; PG CHECK applied; SQLite `user_version=48`; no new tables/columns/index; rollback
  to base + restart; audit rows readable; old code doesn't write `access`.
- RFL: натуральный двухоконный 409, натуральный долгий запрос + отзыв; tests remain mandatory.

---

## 6. Исключения, риски, owner input

### 6.1. Исключения

M5/M5A-C/M5L-OBS, M6, umbrella `MAC-M4-01`, W3 (`MAC-S10-16`, `MAC-S2-84`), S2-90, live TMA,
M4B B1–B3, значения `POST /api/config` (кроме recheck), module gates, `diagnostic_policy`,
prompts/cover/lore-подсистемы, второй ACL/registry/storage/lesson/prompt store, batch write
endpoint, новые page-level права для Статус/Аналитики, фиктивные action id, auto-delete/migration
legacy `param_permissions`, revert audit, owner QA. Не менять `LOCAL_ADMIN_PRESET`/
`MODERATOR_PRESET`/`default_matrix`/chat role domain без отдельного решения.

### 6.2. Риски

| Риск | Степень | Митигация |
|---|---|---|
| Эскалация через `access`-роль (S1) | **P0 security** | §5.6 S1; C1 read-only для не-global; C3 серверный guard |
| Lockout последнего назначенного wildcard (S2) | **P0 availability** | §5.6 S2; тест; UI disabled |
| Superuser wildcard edit (S3) | High | UI read-only + S2 guard |
| Нет «кто» для глобальных override до C3 | Medium | C2 честно null; C3 audit; S8-505 bind после C3 |
| Fail-open матрицы/резолвера в preview | **High** | strict-режим; 503 вместо default/deny; тест |
| `chat_params` history содержит prompt-тексты | **High** | ACL-audit только `access`; не отдавать raw `chat_params` |
| Profile-wide токен чата даёт лишние 409 | Low/Medium | честный 409 + reload; не вводить второй токен |
| DDL CHECK и rollback | Medium | идемпотентный DROP/ADD; backup; старый код не пишет `access`; фильтр в UI |
| Base drift после W3/B3 | Medium | branch от release tip; re-anchor line numbers; не planning master |
| Нет live non-editor/user/custom | Medium | `chat_admins` local_admin grant есть, но live-сеанса нет; user/custom нет; fixtures + RFL; не фабриковать initData/данные |
| Page-level прав для Статус/Аналитики нет | Medium | S8-502 как «IA + фактические гейты»; не выдумывать |
| `ACTIONS_TREE` уже списка owner | Medium | 7 actions + «только владелец»; не фиктивные id |
| Module owner выводится частично | Low | unique/fallback «общий/инфраструктура»; не блокер |
| M4B и M4C в одних `app.js/index.html/css` | Medium | C1 после B3; один writer; serialized |
| 390 px actions clip | Medium | overflow-меню; Playwright 390/320; 44 px |

### 6.3. Нужен ли owner input

**Сейчас — нет блокирующего Human Gate.** C1/C2 можно dispatch'ить после M4B B3. C3 содержит два
материальных выбора, но у них есть безопасный default в рамках делегированной архитектуры:

1. **DDL:** рекомендуется PG DDL 1 (CHECK `'access'`), SQLite schema 48, без таблиц/колонок.
   Если Orchestrator запрещает любой DDL — fallback §5.4 (существующее поле + tech-debt) или
   честный PENDING для S8-505/506.
2. **Кто управляет ролями:** рекомендуется global-admin-only мутации (S1). Если нужен
   делегированный `access`-менеджмент, это отдельное продуктовое решение с потолком прав; точный
   вопрос: «Может ли роль с разделом «Доступы» создавать роли и назначать их, или управление
   ролями/назначениями остаётся только у владельца? При делегировании какое правило потолка
   (нельзя выдать право, которого нет; wildcard только wildcard-роль)?»

Не создавать gate «на флаг»/«на включение»: функция не флаговая, PET_PROJECT-стоячее согласие
действует. Owner QA не назначается.

---

## 7. Порядок, база, rollback, acceptance mapping

### 7.1. Порядок и база

`M4B B3` (deploy) → **C1** → **C2** → **C3**. C1 стартует от release tip, включающего **W3 503
fix (2.58.223)** и B3; **не** от `26b8880c` жёстко и **не** от planning `master`. Перед dispatch
Orchestrator фиксирует фактический base/SHA/version; line numbers этого документа
перепроверяются. C1/C2 — sequential; C3 — после C2. C3 можно вести двумя коммитами (write-safety
и audit) в одном кандидате, но acceptance bind'ится после обоих.

- C1 branch: `release/mod-acl-m4c1-<version>`; C2/C3 — следующие версии в той же линии.
- Worktree — только через `workflow_housekeeping.py worktree-path` + `git worktree add` +
  `register-worktree`; не создавать рядом с репозиторием.
- Schema: SQLite 48; C1/C2 DDL 0; C3 — PG CHECK 1 (SQLite 48). Rollback: base release branch +
  restart; C3 backup; no downgrade/DROP user data.

### 7.2. Rollback/совместимость

- C1/C2: аддитивные GET/ответы; старый UI/клиенты не ломаются; rollback кода без данных.
- C3: `expected_revision`/`expected_updated_at`/`create_only`/`expect_absent` — optional; старые
  клиенты работают по-прежнему. `access` audit rows — аддитивные; старый код их не пишет; новые
  читаются только новым endpoint. CHECK extension идемпотентна; SQLite не меняется.
- Если C3 откатывается после записи audit: строки остаются; новый код не нужен для чтения старым
  (он их игнорирует); `field=access` может появиться в lore-таймлайне чата — без секретов, но
  шумно; фильтр в том же релизе. Это допустимый остаточный риск, не data loss.
- Никаких удалений/миграций legacy `param_permissions`; S15-09 соблюдается.

### 7.3. Acceptance mapping

| Инкремент | Строки | Обязательное evidence | RFL |
|---|---|---|---|
| **C1** | S0-10, S4-175, S5-293/294, S8-501, S8-502, S8-503, S8-504, S8-521, S15-1-08, S8-PAGE-01/02, S8-LAY-01, S8-SEC-01 (UI), AC-13 (page) | Playwright 5 viewports + Browser Use; screenshots; no modal; all groups; 403/404/503/401; search 0 requests; mobile actions; new chat admins GET | — |
| **C2** | S8-505, S8-520, S8-522 (read), S8-PREV-01, AC-13 (preview), S15-13 (read), S8-523 (preview) | endpoint tests; anti-drift; no-secrets; strict 503; Playwright preview; live global/moderator/DM | S8-520 live non-editor/user/custom |
| **C3** | S4-176, S8-506, S8-523, S8-524, S10-17, S15-08, S15-13 (write), S8-522 (reset), S8-LEG-01, S15-09, S8-SEC-01 (negative) | revision/409 tests; dirty/audit; security S1–S3; reset; recheck; deploy/rollback | natural 409, long request/revoke, real local_admin |

AC-13 полностью — после C2 (страница C1 + preview C2). AC-10 — скриншоты/Playwright на реальном
backend/байтах; live non-editor/user/custom — RFL, не owner QA. AC-07/08 — существующие ACL
инварианты; C3 S1–S3 не ослаблять.

### 7.4. Mandatory checks (без owner QA)

`requirements_gate.py check --stage plan` до реализации; targeted node/pytest; Playwright +
Browser Use на одних байтах; независимый Reviewer (код + assertions + counterexample); deploy на
точный SHA; binding строк по deployed bytes; evidence в `plans/features/mod-acl-ux-01/evidence/
m4c/{c1,c2,c3}/`. Секреты/raw-ключи не логировать. Владельцу — только реальный material fork
(§6.3), не QA.

---

## Appendix A — file:line (26b8880c; re-anchor после 2.58.223/B3)

- Роли/админы: `web/api/routes.py:3341/3369/3388` (admins), `:3426/3444/3507/3548/3586` (roles/tree),
  `:3464+` superuser/builtin guards, `:3400+` last admin/wildcard.
- Доступы: `web/api/access.py:153` `/me`, `:193` `/chats`, `:242/287` chat admins, `:320/374/400`
  param_permissions, `:425` chat param, `:534` diag explain (другой домен).
- Права: `services/permissions.py:117` matcher, `:152` validate, `:178` `guard_last_wildcard`;
  `services/roles.py:140` `access_for`, `:234` union; `services/access.py:84/115/125/229/278/288`.
- Config: `web/api/routes.py:637` GET config, `:910` POST config, `:3152` global write;
  `web/api/deps.py:192/229/240/269/277` guards.
- Хранилища: `services/pg_db.py:46` bot_roles, `:53` bot_admins, `:90` chat_lore_history,
  `:114` chat_admins, `:164` param_permissions, `:202–207` CHECK; `services/config_cache.py:
  817/836/848/866/916`; `services/chat_params.py:47/188/450/543`.
- UI: `web/index.html:11412–11600` roles modal, `web/app.js:611/2037/2099` route, `:7908/20938/
  20966` access hub/window, `:31497+` roles/matrix, `:15012+` local admins.
- Модуль-владелец: `services/module_registry.py:36` spec, `:800` frontend payload
  (`settings_groups/model_slots`).
- Audit-прецедент: `services/chat_keys.py:33/190` sentinel 0 + global secret audit;
  `web/api/chat_lore.py` history; `services/diagnostic_policy.py:272` in-memory (не durable).

## Appendix B — минимальные API-дельты

| Endpoint | Тип | Изменение |
|---|---|---|
| `GET /api/access/chats/{id}/admins` | new GET | `telegram_id, role_name, added_by, created_at, display_name`; global admin; 404/503 |
| `GET /api/access/chats/{id}/param_permissions` | new GET | sparse overrides + `updated_at`; global admin/DM owner |
| `GET /api/access/effective` | new GET | actor/scope/resource, layers A/B, path, source/moment, preview |
| `GET /api/access/audit` | new GET | `access` rows, scope/chat, limit; global admin |
| `GET /api/roles` | additive | `revision` per role |
| `POST /api/roles` | additive | optional `expected_revision`, `create_only`; 409 shape; response `revision` |
| `PUT/DELETE /api/access/param_permissions/{key}` | additive | `expected_updated_at`, `expect_absent`; 409 shape; GET `updated_at` |
| `POST /api/access/chats/{id}/param_permissions/{key}` | additive | `expected_updated_at`, `expect_absent`; response `updated_at`; 409 `conflicting` |
| `DELETE /api/access/chats/{id}/param_permissions/{key}` | new DELETE | reset to inherit; 404/409/503 |
| `POST /api/admins`, `POST /api/admins/remove` | policy guard | global admin only (S1); audit; S2 guard |
| `services/roles.access_for`, `access.db_override_map` | additive strict | `strict=True` → 503 source unavailable; runtime default unchanged |
| `chat_lore_history` CHECK | PG DDL 1 | add `'access'`; SQLite schema 48; no new table/column |

**Итог:** reuse существующих stores/resolvers; C1 — страница и честная IA; C2 — минимальный
read-model и preview без второго ACL; C3 — ревизии/409, dirty state, durable audit и закрытие
эскалации. Ни одна строка не VERIFIED этим документом; вердикты — только после независимого
Reviewer и deployed evidence.
