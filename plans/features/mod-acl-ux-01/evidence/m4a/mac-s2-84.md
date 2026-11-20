# MAC-S2-84 — can_read/can_edit и реальная non-editor роль — evidence на deployed 2.58.222

**Строка:** `MAC-S2-84` (M4A), `live_required=true`, `live_when=postdeploy`, статус в карте
`READY_FOR_LIVE` (postrelease_wait, owner=agents).
**Acceptance (verbatim):** «При can_edit=false и can_read=true контрол недоступен с объяснением роли;
при can_read=false backend не отдаёт данные.»
**pending_condition (verbatim):** «Живая ACL-роль: реальный non-editor/can_read=false пользователь не
проверен; backend-опущение и синтетическая UI-роль доказаны.»
**База:** production `26b8880c` / 2.58.222 (identity и байты — `w3-live-2026-11-20.md` §1–§2).
**Роль исполнителя:** DevOps, read-only.

---

## 1. Реальные роли в проде (PostgreSQL, `READ ONLY`)

`bot_roles` (4): `admin` → `global_admin`, wildcard=true; `local_admin` → секции
`limits, flags, reactions, content, chat_lore`; `moderator` → секция `limits` + 3 action
(`control.start/stop/restart`); `user` → без прав.

`bot_admins` (3): `****2796` → `moderator`; `****7079` → `moderator`; `****3495` → `admin`
(`global_admin`). `chat_admins` (1): чат `-1002661910336`, `****7079` → `local_admin`.
Идентификаторы маскированы до последних 4 цифр.

То есть **потенциальные реальные non-editor роли существуют** (`moderator` ×2, `local_admin` в одном
чате). Ни одна роль не лишена чтения своими правами; `can_read=false` возникает только у аккаунта без
гранта на конкретный чат (роль `user`) — в проде активных таких пользователей нет.

## 2. Source-proof: что делает выкаченный код

### 2.1. `can_read=false` → backend не отдаёт данные

- `web/api/routes.py:556–633` (`_module_states_for_config`) — снимок состояния модуля:
  `permissions{can_read,can_edit}` считаются **теми же** guard'ами, что и запись
  (`access_srv.can_view_param` / `can_edit_param`, `feature_gates.gate_authorization`), новых
  ACL-функций нет.
- `services/module_registry.py:831–837` — при `can_read === false` поле `state` в DTO **не
  формируется** (`state_out = None`), а `gate` строится по `gate_snapshot(spec.id, None)`
  (`module_registry.py:865–868`). То есть отказ не соседствует с «Включено/Исполняется» — значения
  не уходят клиенту вовсе.
- `web/api/routes.py:659–662` — чат-скоуп: если `can_access_chat(ctx, chat_id)` ложно, `GET /api/config`
  отвечает `403` «нет доступа к чату» (то есть backend-отказ, а не пустой список).
- `services/feature_gates.py:132–161` — `can_read = global_admin | dm_owner | role_chat ∈
  {local_admin, moderator} | can_access_chat`; `can_edit = global_admin | (heavy & local_admin)`.
  Следствие: у реального `moderator` всегда `can_read=true, can_edit=false`; у `local_admin` —
  `can_edit=false` для всех не-heavy модулей, то есть ровно приёмочный случай строки.

### 2.2. UI: отказ и режим «только просмотр»

| Случай | Селектор | Текст | Где |
|---|---|---|---|
| `can_read=false` — карточка каталога | `[data-module-state][data-module-denied]` | `Нет доступа к этому модулю. Ваша роль: <role>.` | `index.html:8282–8286` |
| `can_read=false` — шапка страницы модуля | `[data-workspace-denied]` | то же | `index.html:1181–1184` |
| `can_read=false` — блок «Обзор» | `[data-overview-denied]` | то же | `index.html:1332–1335` |
| `can_read=false` — чипы осей | — | чипы не рисуются вовсе (`moduleStateChips` → `[]`) | `app.js:24051–24053` |
| `can_read=false` — текст состояния | — | `Нет права смотреть` | `app.js:24025, 24191` |
| `can_edit=false, can_read=true` | причина у чатового контрола | `Только просмотр. Ваша роль: <role>` | `app.js:24189–24196` |
| `can_edit=false` — сам контрол | `is-readonly`, `:disabled` | переключатель недоступен, значения видны | `index.html:1189–1200`, `app.js:24179–24188` |

В live-байтах маркеры присутствуют: `data-module-denied` = 1, `data-workspace-denied` = 1,
`data-overview-denied` = 1, `Только просмотр. Ваша роль: ` = 1 в `app.js` и текст отказа
`Нет доступа к этому модулю. Ваша роль: ` = 3 в `index.html` (проверено на файле, отданном продом).

## 3. Живое наблюдение: реальной non-editor сессии нет

| Проверка | Результат |
|---|---|
| Валидных Mini App-сессий на 2.58.222 (с 04:22:20Z) | **0** (`[tma-auth]` — только 3 моих зонда `valid=False reason='missing init data'`) |
| Валидных сессий за 7 дней | 3 229: `admin` (****3495) — 3 228 (последняя 2026-11-19T06:31Z), `user` — 1 |
| Сессии `moderator` / `local_admin` за 7 дней | **0** — оба moderator-аккаунта и local_admin-грант Mini App не открывали |
| Одна `user`-сессия | `2026-11-18T15:56:47Z user=1 role=user perm=none valid=True age=0.9s init_data_len=213` — **до** выката 2.58.222, один запрос; валидация initData идёт секретом `settings.API_TOKEN` (не токен бота), поэтому сессия воспроизводима владельцем секрета. Как реального пользователя не засчитываю |
| 403 / `permission_denied` в проде за 7 дней | **0** / **0** |

Итог: живое объяснение роли (`Только просмотр. Ваша роль: …`) и живой backend-отказ
(`403`/опущенный `state`) **не наблюдались** — не потому, что код недоступен, а потому, что ни один
non-editor не открывал Mini App. Синтетическая UI-роль (из прежних артефактов 4f8d7007) и
backend-опущение (§2.1) остаются единственным доказательством; они не подменяются mock-сессией.

## 4. Вердикт

- **Дефекта продукта по строке не найдено**: backend-опущение при `can_read=false` и disabled-контрол
  с объяснением роли при `can_edit=false` присутствуют в выкаченных байтах и в guard-коде.
- **Живое условие строки не выполнено.** `READY_FOR_LIVE` сохраняется; строка не может стать
  VERIFIED без реального non-editor/can_read=false пользователя в Mini App.
- **Owner QA не требуется.** Триггер прежний и агентский: реальный пользователь с
  `can_read=true/can_edit=false` или `can_read=false` открывает `#/modules` и страницу модуля.
  Проверка read-only: контрол disabled и названа роль; при `can_read=false` backend не отдаёт
  `state`/данные, страница показывает только отказ.
- Если триггер так и не наступит, строка остаётся в `READY_FOR_LIVE` с этим доказательством; закрывать
  её «по коду» нельзя — её приёмка по природе требует реальной роли.

Не заявляется: ни VERIFIED, ни «живая роль проверена», ни «403 наблюдался».
