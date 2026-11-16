# MOD-ACL-UX-01 — M4A wave-1 brief (ARCH_DECISION)

| Поле | Значение |
|---|---|
| Дата | 2026-11-17 |
| Эпик / срез | MOD-ACL-UX-01 / M4A (UI: каталог модулей + рабочие страницы) |
| Base | `37f6c76f` — 2.58.209, `release/mod-acl-m21-2.58.209` (rollback-база 2.58.208 `a3262403`) |
| Статус | **ARCH_DECISION, implementation not started** |
| Источники | `plans/features/mod-acl-ux-01/design-m3-2026-11-16.md` §12.2/§12.5 (блокирующая зависимость M2.1 → M4A, write scope), `plans/features/mod-acl-ux-01/m3-design-freeze.md` (§1–§9, frozen) |
| Доп. опоры | `design-m3-2026-11-16.md` §2–§11 целиком, `copy-inventory.md`, `requirements-map.json` (slice M4A, 31 PENDING / 4 VERIFIED), `slice-graph.json` (M4A depends_on M3, M2.1), `plans/workflow_state.md` |
| Границы | Только чтение и план. Продукт, тесты, `requirements-map.json`, `slice-graph.json`, `plan.md` этим документом не изменяются |

**Границы среза, зафиксированные явно:**

1. **M4A не реализует `#/access/roles`** — страница «Роли и права» принадлежит **M4C** (design §3.6, §12.5). В wave 1 ACL-часть = серверные `permissions{can_read,can_edit}` + read-only/403-состояния страницы модуля. Полная матрица ролей, наследование, preview и 409 страницы прав — не M4A.
2. **Wave 1 = ровно 15 строк** M4A (перечень в §1). Остальные 16 PENDING разложены на W0 (read-only preflight), W2, W3 и umbrella `MAC-M4-01` (§7).
3. **Один источник каталога** — серверный `services/module_registry.py`. JS-копия реестра (`MODULES` в `web/app.js`) удаляется (design D2).
4. **Запрещено вводить** новый API (`/api/modules` и любой второй каталог), второй ACL/roles storage, второй storage/lesson store/prompt store, нового провайдера промптов и вторую точку записи чатового состояния. M4A использует только существующие эндпоинты.

M4B («Статус») и M4C («Роли и права») — отдельные срезы после M4A; их дизайн не переписывается.

---

## 0. База и рабочее дерево (критично)

| Факт (проверено) | Значение |
|---|---|
| Текущий cwd — planning-линия | `master` @ `058cf28a`; `web/app.js` здесь **старее** production (нет карточки `mod_time`) |
| Production-линия | `release/mod-acl-m21-2.58.209` @ **`37f6c76f`**, worktree `…/mod-acl-m21-2-58-209-a85c7e98549b-50581165` |
| Деплой | 2.58.209, rollback-база `a3262403` (2.58.208) |
| Реестр сейчас | 11 `ModuleSpec`, из них `factcheck_temporal` hidden → DTO отдаёт **10**; UI-карточки = **16 JS + 5 registry-only = 21** |
| M2.1 | выкачен, независимый Reviewer **Approved (predeploy)**; 5 строк в REVIEW только из-за живых наблюдений — они не блокируют M4A |

Все цитаты кода ниже — из worktree `37f6c76f` (это и есть база для ветки `2.58.210`). M4A **нельзя** начинать в cwd на `master`.

---

## 1. Первый связный сценарий и точный состав wave 1

**Сценарий:** владелец открывает «Модули» → видит 21 карточку в 5 группах в порядке `catalog_order` → переключает «Весь бот» на карточке → открывает «Сводки чатов» → переключает scope на чат → `Наследовать / Включить / Выключить` → видит раздельные `Желаемое / Готовность / Фактическая работа` → сохраняет группу настроек → получает `409` и выбирает «Оставить серверное». Второй проход тем же shell: «Ностальгия» (gate-путь записи) и «Время» (без тумблера).

**Wave 1 = 15 строк** (остальные 16 PENDING разложены по W0/W2/W3):

| req_id | Почему в wave 1 |
|---|---|
| MAC-S2-49 | Устранение дрейфа Python-реестр ↔ JS-каталог — корневая причина |
| MAC-S5-CAT-01 | Каталог: заголовок/поиск/фильтры/счётчик/группы/карточка |
| MAC-S5-CAT-02 | 21 карточка, подмодули без top-level дублей, без JS-копии |
| MAC-S5-292 | Запрет 12 nested glass — карточка wave 1 |
| MAC-S9-BLD-01 | «на действующей UI-системе, без JS-реестра/скрытия 403 CSS-ом» |
| MAC-S5-196 | Компактная шапка модуля: крошка/H1/scope/одна фраза |
| MAC-S5-197 | Строка управления: GLOBAL + CHAT tri-state + effective/ready |
| MAC-S5-198 | Табы 38–44, `aria-current`, overflow внутри полосы |
| MAC-S5-199 | Контент 16–24 px после табов, один основной скролл |
| MAC-S2-82 | `Включено · сейчас не работает: <причина>` |
| MAC-S2-83 | `desired=OFF → Выключено` независимо от readiness |
| MAC-S2-84 | `can_edit=false` → read-only с ролью; `can_read=false` → отказ, не пустая таблица |
| MAC-S5-OVW-01 | «Обзор» без CTA «Открыть настройки модуля» |
| MAC-S5-SAVE-01 | Per-group disabled+spinner, 409 с merge, без ложного «Сохранено» |
| MAC-AC-08 | Согласованный GLOBAL/CHAT/INHERIT + ready/effective + права на каталоге и страницах |

**Остальные 16 PENDING:**

| Волна | Строки | Почему не сейчас |
|---|---|---|
| **W0 (read-only preflight, без кода)** | `MAC-S2-90` | Заводское ON исправной функции — живая проверка, не UI |
| **W2** | `MAC-S5-TAB-01…07`, `MAC-S5-EMPTY-01`, `MAC-S5-WF-01`, `MAC-S5-NAV-01`, `MAC-S5-LAY-01`, `MAC-AC-07`, `MAC-S15-14` | Требуют контента 18 оставшихся страниц, `history`-источников, зоны «Расширенные» (15/21), 8/12+4/12 |
| **W3 (live на задеплоенном SHA)** | `MAC-S10-16` | 403/503/stale/disabled/0 — нужен живой прогон, локальный стенд это не закрывает |
| **не в M4A** | `MAC-M4-01` | Umbrella закрывается только после M4B+M4C |

**Важное уточнение по «ACL-матрице»:** M4A по frozen M3 (§3.6, §12.5) **не реализует** `#/access/roles` — это M4C. ACL-часть wave 1 = серверные `permissions{can_read,can_edit}` + read-only/403-состояния страницы модуля. Полная матрица ролей в wave 1 не входит и это не новый гейт, а зафиксированная граница среза.

---

## 2. Файлы, функции, контракты

### 2.1 Backend (аддитивно, без нового API)

`services/module_registry.py` (`ModuleSpec` стр. 37, `gate_snapshot` 444, `registry_for_frontend` 479, `validate_spec` 527):

1. Новые поля `ModuleSpec`: `catalog_group`, `catalog_order`, `scope_capability`, `gate_feature`, `history_source`. `runtime_gate` остаётся единственным именем оси; `scope` не вводится.
2. +11 specs (ровно по §2.5): `summary, direct, search, web, transcribe, video_summary, media_download, images, checkup, budgets, time`. Итого 21 visible + 1 hidden.
3. `settings_groups` для 11 новых **не изобретаются**: берутся из существующего `param_catalog.TAB_RULES` (стр. 4561); тест сравнивает с `tab_group_ids(tab)`. Новых групп/вкладок нет.
4. `runtime_gate` → `per_chat` ровно у 8: `initiative, stories, character, random, factcheck, vision, nostalgia, sleep` (runtime уже честный после M2.1). `experience` уже `per_chat`; `embeddings` остаётся `global` (инфраструктура); `factcheck_temporal` — `hidden/global`; `time` — `per_chat` без мастера.
5. `character`: `visibility` сейчас `advanced` — для карточки «Характер» ставится `visible` (design §2.1/§2.2); `hidden` фильтруется как раньше.
6. `registry_for_frontend`:
   - сортировка по `catalog_order` (DOM обязан совпасть);
   - новые ключи `kind`(=classification), `catalog_group`, `catalog_order`, `scope_capability`, `gate_feature`, `history_source`;
   - **`permissions{can_read,can_edit}` — единственное место** `can_*`; из `gate` они убираются (`gate` = причина + мастер-снимок, как §6.2 п.2);
   - `state` — единственное имя осей (`usage_state` не вводится); `service_state` — только infra и только W2;
   - `checked_at` — момент снимка (см. инвариант И-4).
7. `validate_spec`: `catalog_group ∈ {communication,memory,autonomy,media,system}`, `catalog_order` — уникальная перестановка 1…21, `scope_capability` пуст или pg-ключ с `per_chat=True`, `gate_feature` пуст или ∈ `ALL_GATED_FEATURES`, `history_source` пуст или именованный источник §2.4.

`web/api/routes.py` (`get_config` 501, `post_config` 767, `get_config_time` 1138):

- `module_states` считать для всех осей:
  - `gate_feature` (`dream`/`nostalgia`) → `feature_gates.gate_state(chat_id, feature, root=chat_root, with_readiness=True, with_observation=True)`;
  - иначе `per_chat` + `master_param` → существующий `resolve_module_capability` (передавать уже прочитанный `chat_root`, второго чтения не делать);
  - `embeddings` → `state` из `resolve_param_capability(chat_id, "flags.memory_search_enabled")`; `service_state` в W1 не выдаётся (страница продолжает читать `/api/memory/embeddings`);
  - global scope → `state` собирается из `gate_snapshot` + `hot.get(master)|PRODUCT_DEFAULTS`; `ready/observed = null` (не «Норма»).
- `permissions` считать **теми же guard'ами, что и запись**: gate → `gate_authorization`; параметр → `effective_matrix` + `can_view_param/can_edit_param` (чат) / `_post_config_global`-guard (global). Новых ACL-функций нет.
- Никаких `/api/modules`, второго реестра/ACL/storage. `POST /api/config` уже умеет `mode:"inherit"`, `operation_id`, 409 `{code:"conflict", conflicting:[...]}`; `PUT /api/chat/{id}/gates` уже принимает `enabled: true|false|"inherit"`.

**Именованный набор данных (единожды, из design §2.1/§2.4):**

```text
order id               group         runtime_gate scope_capability              gate_feature history_source
1  mod_summary        communication per_chat     flags.summary_enabled         —            oversight:summary.window
2  mod_direct         communication per_chat*    flags.direct_chat_botword_enabled —         —(inspector уже есть)
3  mod_factcheck      communication per_chat*    flags.factcheck_enabled       —            factcheck.temporal.runs
4  mod_search         communication per_chat*    flags.search_enabled          —            —
5  mod_web            communication per_chat*    flags.webpage_enabled         —            —
6  mod_stories        memory        per_chat*    flags.stories_vitrina_enabled —            —(владелец: #/memory/rag)
7  mod_experience     memory        per_chat     memory.experience_learning_enabled —        memory.lessons
8  mod_embeddings     memory        global       flags.memory_search_enabled   —            —
9  mod_character      memory        per_chat*    flags.self_model_enabled      —            —
10 mod_random         memory        per_chat*    memory.random_enabled         —            oversight:random.uses
11 mod_initiative     autonomy      per_chat*    flags.initiative_enabled      —            —(publications/diagnostics есть)
12 mod_sleep          autonomy      per_chat     memory.dream_enabled          dream        memory.dream.log
13 mod_nostalgia      autonomy      per_chat     memory.nostalgia_enabled      nostalgia    memory.nostalgia.log
14 mod_transcribe     media         per_chat*    flags.enable_voice_transcription —         —
15 mod_video_summary  media         per_chat*    flags.video_summary_enabled   —            —
16 mod_media_download media         per_chat*    flags.download_enabled        —            —
17 mod_images         media         per_chat     flags.image_generation_module_enabled —    —
18 mod_vision         media         per_chat*    flags.vision_enabled          —            —
19 mod_checkup        system        per_chat*    flags.checkup_enabled         —            —
20 mod_budgets        system        per_chat     flags.budgets_enabled         —            —
21 mod_time           system        per_chat     ""                            —            —(control: timezone)
```

`*` — адаптер уже выкачен в M2.1. `history_source` **объявляется** в W1, но вкладка `history` в W1 не рендерится (её включает W2 при 200 с данными) — пустой вкладки не появляется.

### 2.2 Frontend

`web/app.js` (стр. из 209):

| Что | Действие |
|---|---|
| `MODULES` (600) | **удалить** (design D2) |
| `WORKSPACE_TABS` (724), `WORKSPACE_TAB_LABELS*` (776/794) | оставить как presentation-map вкладок; не реестр модулей |
| `f3ApplyModuleRegistry` (17733) | переписать в «применить DTO»: `this.modules = data.modules` (21), без `known`/`push`-fallback; сохранить переприменение холодного deep-link |
| `visibleModules/moduleCounters/filteredModules/moduleFilterOptions` | заменить на `moduleGroups` (по `catalog_group`, сортировка `catalog_order`), `moduleAttentionCount`, фильтры `Все/Включены/Выключены/Требуют внимания`; счётчики-плитки убрать (caption) |
| `moduleScope*` (23322–23462) | развести на два контракта (И-1): карточка — scope-bound контрол; страница — GLOBAL + CHAT одновременно |
| новый `setModuleChatTriState(m, state)` | gate → `PUT /api/chat/{id}/gates`; param → `POST /api/config` (`mode:"inherit"` / `value:bool`), `operation_id`, epoch до `await`, один POST на ключ |
| `moduleStateText/moduleGlobalState/moduleRuntimeNotice` (23051/23271) | переписать под таблицу осей §5/И-2; `unknown ≠ OFF` |
| новый `moduleStateChips(m)` | 5 подписанных чипов `Настройка/Исполняется/Готовность/Измерение/Источник` — иконка **и** текст |
| `workspaceTabs` (7771), `workspaceTabHasContent` (24393) | сохранить; добавить `aria-current`, `role=tabpanel` на контейнер; `history` не объявлять в `tabs` в W1 |
| `_workspaceGroupsFor` (24329), `persistItems` (28304) | не переписывать; использовать как есть (409/operationId/scope-split уже реализованы) |

`web/index.html`:

- ветка каталога (7588): новый head (без дубля H1), тулбар (поиск + 4 фильтра + caption `21 модуль · N требуют внимания`), 5 `<section>`-групп с заголовком 12 px и `role="list"` внутри, карточка по §4.1: иконка/название/**одна фраза**/контрол/одна строка статуса/footer `Открыть`.
- шапка модуля (1120–1170): крошка `Модули / <Название>`, H1 20–24, одна фраза ≤120, строка управления (GLOBAL + CHAT tri-state или `Общий сервис`/`Без тумблера`), чипы осей, табы; убрать `data-module-managed-link` («Управляется из каталога →»).
- «Обзор» (1173–1198): убрать `Обзор модуля`, повтор subtitle, инструкцию «Настройки модуля сгруппированы…» и CTA `Открыть настройки модуля`; вместо — чипы состояния, `Проверено: <checked_at>`, последние события (если источник есть), адресные ссылки на вкладки.
- Модуль-специфичные блоки (Summary coverage, Factcheck temporal, Sleep, Direct inspector, prompts/models/limits) **не трогать** — они уже работают.

`web/static/app.css`:

- `.module-catalog` (3764): убрать потолок `max-width:1100`; контентная колонка = viewport − sidebar − 48, `max-width:1440` применяется к колонке; сетка `repeat(auto-fit, minmax(280px,1fr))` с потолком **4** → 1440:4, 1280:3, 768:2, <768:1; `gap:16`.
- `.module-list` (736) базовый `minmax(min(100%,300px))` и `.module-catalog` переопределения привести к 280/4; правило 3/2/1 (3771–3780) заменить на 4/3/2/1.
- карточка: padding 12–14, icon 20, title 14/16 semibold, description clamp 2 строки, **natural height 132–164** (проверяется измерением, не `max-height`), footer `Открыть` ghost.
- групповой заголовок: 12 px uppercase/muted + count, без glass-карточки.
- табы: сохранить `min-height:44` (3929/3958), горизонтальный overflow внутри полосы для любой группы, не только `mod_initiative`.
- `sidebar` 216 px (314) уже в 190–220 — не менять.

---

## 3. Замороженные инварианты (иначе wave 1 не принимается)

- **И-1 (control semantics).** Карточка каталога: при scope `Весь бот` — GLOBAL-переключатель; при scope `чат` — CHAT tri-state с глагольной подписью §7.2.1. Карточка **никогда** не пишет глобальный слой из чат-scope. Страница модуля показывает **оба** контрола одновременно с явными подписями `Весь бот` / `В этом чате`. Это снимает противоречие §4.1 и §5.3 без нового поведения.
- **И-2 (оси).** `desired` (и `source`), `effective_runtime`, `ready`, `observed`, `authorization`. Приоритет: `can_read=false` → отказ без данных; `desired=false` → `Выключено` (не «не работает»); `emergency_block` → «Включено, но заблокировано аварийным переключателем сервера» (не OFF); `ready=false` → «Включено · сейчас не работает: <человеческая причина>»; `ready=true, observed=null` → «Включено · работа ещё не подтверждена» (не зелёный); `pending_restart` → «применится после перезапуска». `null/unknown` **никогда** не `Выключено`/`Норма`. «Нет права» не стилизуется как OFF.
- **И-3 (один источник).** Ни одного модульного массива/заголовка/порядка в JS. JS хранит только presentation-map: `WORKSPACE_TABS`, `WORKSPACE_TAB_LABELS*`, 5 подписей групп `communication→Общение…`, иконки. Проверяется тестом: `MODULES` в `app.js` отсутствует; каждый `title/description/catalog_order` карточки равен DTO.
- **И-4 (честное время).** `checked_at` (момент снимка) подписывается `Проверено:`; `observed_at` **не** выводится как «последняя активность»; активность — только `last_activity_at`, подтверждение — только `observed`. Сегодня activity-provider не зарегистрирован, поэтому `last_activity_at=null` → `Измерение не подтверждено`, а не «0 событий».
- **И-5 (запись/409).** `Сохраняем…` до ответа, `Настройка сохранена` только после; disabled+spinner — только для соответствующей группы; `409` → баннер `Настройка изменилась в другом окне` + diff `ваше/на сервере` + `Применить снова`/`Оставить серверное`, без автоповтора и второго POST; черновик не уничтожается (уже реализовано в `persistItems`).
- **И-6 (scope/epoch).** Любая мутация фиксирует scope+epoch **до** `await`; поздний ответ чужого чата не применяется и не смешивает состояния. Запоминание вкладок по `scope+module` — W2 (в W1 дефолт `overview`, чтобы не создать утечку таба между чатами).
- **И-7 (a11y).** `role=list/listitem`, `role=tablist/tab`, `aria-selected` + `aria-current` на активном табе, `role=tabpanel`; каждый state-чип — иконка **и** текст (WCAG 1.4.1); тач-цели ≥44×44; фокус-видимый; `prefers-reduced-motion` не ломает (новой анимации нет).
- **И-8 (пустота).** В W1 различаются: поиск (`Ничего не найдено. Очистить поиск.`), фильтр (`В этой области нет включённых/выключенных/требующих внимания модулей`), отказ 403, выключенный модуль, `Нет зарегистрированных данных` + `Проверено:`. 503/stale — W3.

### Visual Preservation Map (затрагиваемые блоки)

| BLOCK | ACTION | MUST PRESERVE | ALLOWED CHANGE |
|---|---|---|---|
| `#/modules` grid | **REDESIGN** (группировка/плотность) | 21 карточка, поиск, фильтры, scope, `[data-mod]` | 5 групп, 4/3/2/1, 132–164, `catalog_order` |
| `article.module-card` | **REFINE** | иконка/название/контрол/состояние/`Открыть`, `stopPropagation` | одна фраза, один контрол, одна строка статуса |
| Шапка каталога | **REFINE** | поиск `Ctrl K`, фильтры | подписи фильтров, caption вместо плиток-счётчиков |
| Module header | **REDESIGN** | H1, breadcrumb, scope, честное состояние | убрать дубль H1/subtitle и «Управляется из каталога →» |
| Module tabs | **KEEP/REFINE** | реальные id/подписи/маршруты | `aria-current`, overflow внутри полосы |
| Overview | **REDESIGN** | 3–6 индикаторов + ссылки | убрать `Обзор модуля`/CTA/инструкцию |
| Settings/Prompts/Models/Limits/Testing | **KEEP** | поля/группы/prompt registry/маскировка | только `Сохраняем…`/409 и группировка |
| `#/modules/time` | **REFINE** | одно поле пояса, серверные часы, наследование | H1/`Без тумблера`/source/checked |
| `#/modules/embeddings` | **REDESIGN** (W2) | 21-я карточка, реальные параметры, 403/503 различимы | `Общий сервис` + chat-use отдельно |
| `#/status`, `#/access/roles` | **KEEP** | frozen §4/§5 | M4A не трогает |

---

## 4. План проверок wave 1

**Backend / контракт (pytest):** новый `tests/test_mod_acl_ux_01_m4_catalog.py` + фикстура `tests/fixtures/module_registry_visible.json`:

- 21 видимый + 1 hidden; `registry_for_frontend()` отдаёт ровно 21, без дублей;
- `catalog_order` = перестановка 1…21, DOM-порядок проверяется в UI-тесте;
- распределение групп 5/5/3/5/3;
- `settings_groups` каждого static-модуля == `tab_group_ids(tab)`;
- `runtime_gate`: 8 исправленных == `per_chat`, остальные по таблице;
- `permissions` — единственное место `can_read/can_edit`; `gate` их не содержит; `usage_state` отсутствует;
- `scope_capability`/`gate_feature`/`history_source` — только допустимые значения;
- `GET /api/config` (chat и global): у каждой карточки `state` с пятью осями; `dream/nostalgia` — из `gate_state`; `embeddings` — `flags.memory_search_enabled`; нет raw-секретов; 403-пути не изменились;
- `validate_spec` на всех 21 без ошибок.

**JS unit (node, без DOM):** новый `tests/js/mod_acl_ux_m4_catalog_test.js`:

- `MODULES` отсутствует; 21 запись берётся из DTO; порядок/группы/подписи;
- tri-state: INHERIT → `mode:"inherit"` / gates `"inherit"`; ON/OFF → bool; один POST на ключ; `operation_id` есть; epoch до `await`;
- 409 → `stickyConflict`, черновик сохранён, нет второго POST;
- `unknown ≠ OFF`, `desired=false` → «Выключено», `ready=false` → причина;
- `can_edit=false` → disabled + роль; `can_read=false` → отказ.
- **Обновить по design (не удалять проверки):** `tests/js/round1025_f4_catalog_ui_test.js` (3/2/1→4/3/2/1, фильтры, счётчики, единственный scope-тумблер), `asap8_v63_w3_modules_ui_test.js` (старые тексты runtime-notice), `round1025_f4_module_store_test.js`, `round1025_f5_workspace_route_test.js` (табы/aria), `evol_w12_internals_test.js` (master read-only). Изменения тестов — обязательное следствие frozen design; Reviewer сверяет «design → delta теста», а не ослабление.

**Playwright (repo e2e):** новый `tools/ui_mod_acl_m4_catalog_e2e.py` по образцу `tools/ui_round1025_matrix.py` (static server + route stubs, `/api/config` — из реального `registry_for_frontend()`):

- viewports 1440×900, 1280×800, 768×1024, 390×844, 320×568; routes `#/modules`, `#/modules/summary`, `#/modules/nostalgia`, `#/modules/time`;
- проверки: 21 `[data-mod]` в `catalog_order`; 5 заголовков; ≥8 карточек в первом viewport при 1280×800; 4/3/2/1; высота карточки 132–164; `scrollWidth ≤ innerWidth+1`; таб 38–44 и `aria-current`; контент 16–24 px после табов; клик по телу → workspace, клик по контролу — нет;
- состояния: GLOBAL/CHAT/INHERIT, `GLOBAL OFF + CHAT ON`, ready=false с причиной, unknown, `can_edit=false`, `can_read=false`, disabled, 0 событий;
- 409: POST-стаб отдаёт `409 {code:"conflict", conflicting:[…]}` → баннер/diff/кнопки, **нет** тоста `Настройка сохранена`, ровно 1 POST;
- 403/503/stale — стабы + разный UI (полная матрица закроется в W3 живым прогоном).

**Визуальный diff:** скриншоты `plans/features/mod-acl-ux-01/evidence/m4a/shots/` (catalog-1440, catalog-1280, catalog-390, page-summary-1280, page-chat-1280) и сравнение существующим `tools/ui_cmv_perf_parity.py` (PIL, threshold 12 / 1.5%) — новый фреймворк не вводится.

**Browser Use (обязательно по правилам проекта):** тот же локальный билд на реальном браузере (1707×932 и mobile-окно) — 21/21 карточек, отсутствие горизонтального overflow, клики/табы, 409-баннер; скриншоты в evidence. Если MCP недоступен после одной проверки каталога — фиксируется блокировка визуальной проверки, а не пропуск.

**Accessibility:** `aria-selected`+`aria-current`, `role=tablist/tab/tabpanel`, `role=list/listitem`, чипы с текстом, 44×44, контраст существующих токенов, масштаб 125–200% без среза табов.

---

## 5. Acceptance wave 1 (наблюдаемое)

1. `#/modules`: ровно 21 карточка (при живом `IMAGE_MODULE_CARD_ENABLED=true`), 5 групп, DOM-порядок == `catalog_order`; 1280×800 — ≥8 карточек в первом viewport (baseline 4), 1440 — 4 колонки, 768 — 2, 390/320 — 1, без горизонтального скролла; высота 132–164.
2. Карточка: клик по телу открывает `#/modules/<slug>`; клик по контролу не навигирует; одна фраза, одна строка статуса, `Открыть`.
3. Страницы `Сводки чатов`, `Ностальгия`, `Время` (один shell): крошка `Модули / <Название>`, один H1, одна фраза ≤120, строка управления; у «Сводок» — GLOBAL + CHAT tri-state (param-путь), у «Ностальгии» — GLOBAL + CHAT tri-state (gate-путь), у «Времени» — без тумблера + существующий редактор пояса.
4. INHERIT снимает override (проверяется `mode:"inherit"` / `"inherit"` в запросе и серверным `chat_state=inherit`); ON/OFF пишут explicit bool; `GLOBAL OFF + CHAT ON` → `Включено отдельно для этого чата` + `Исполняется`.
5. `ready=false` → `Включено · сейчас не работает: <причина>`; `desired=false` → `Выключено`; `unknown` → `Состояние неизвестно` (не OFF/не «Норма»); `can_edit=false` → disabled + `Только просмотр: <role>`; `can_read=false` → отказ с ролью, не пустая таблица.
6. Сохранение: `Сохраняем…` → `Настройка сохранена` только после ответа; disabled+spinner только у группы; 409 → `Настройка изменилась в другом окне` + diff + `Применить снова`/`Оставить серверное`; один POST на ключ; поздний ответ чужого scope не применяется.
7. Табы 38–44 px, `role=tablist`, `aria-selected`+`aria-current`, overflow внутри полосы; пустых табов нет; deep link открывает тот же модуль/таб; контент через 16–24 px; один основной скролл.
8. Один источник: `MODULES` в `app.js` отсутствует; тест доказывает совпадение `title/description/order` карточки с DTO; второго каталога/эндпоинта нет.
9. «Обзор» без `Обзор модуля`, без CTA `Открыть настройки модуля`, без инструкции вместо данных; показывает состояние, `Проверено:`, события (если источник есть), ссылки на вкладки.
10. Playwright + Browser Use + скриншоты; unit-снимок экрана не заменяет живой прогон.

---

## 6. Diff budget, риски, что не трогать

**Бюджет (оценка):** `module_registry.py` +~330; `web/api/routes.py` +~90; `web/app.js` +~700/−~450 (включая −150 за `MODULES`); `web/index.html` +~260/−~150; `web/static/app.css` +~220/−~80; тесты +~900 и правки 5–6 существующих файлов. Итого ≈ +2.5–3.0k строк, 80% — specs/copy/tests. **Нет** DDL, миграций, нового storage, новых эндпоинтов, изменений prompt registry.

**Риски:**

| Риск | Влияние | Смягчение |
|---|---|---|
| Тест-контракт каталога закреплён старыми JS-тестами (3/2/1, «Есть проблемы», один scope-тумблер) | «зелёные» тесты противоречат frozen design | обновлять осознанно, с построчным маппингом design→delta; Reviewer проверяет, что ни одна проверка не удалена без замены |
| 19 capability-резолюций на каждый `/api/config` чата | латентность/размер ответа | передавать уже прочитанный `chat_root`; activity-provider не зарегистрирован (доп. БД-запросов нет); замерить p95 и размер JSON (~35 KB → gzip) |
| Кросс-scope запись (переключил чат — изменил всех) | порча настроек | И-1: карточка пишет только свой scope; global-слой — только с явной подписью `Весь бот` |
| `unknown → OFF` регресс | ложное «выключено» | таблица осей + тесты на `null` |
| `mod_images` uiFlag OFF в проде | 20/21, AC-01 невыполним | W0 read-only preflight; при OFF — честная фиксация причины, не код-дефект и не сброс пользовательской настройки |
| 8 флагов `runtime_gate` меняются в декларации | UI покажет CHAT там, где runtime уже честный (M2.1), но при откате на 2.58.208 станет инертным | релиз 2.58.210 идёт поверх 2.58.209; rollback — на 2.58.209, не на 2.58.208 |
| Payload/DTO drift | новый модуль без карточки/скоупа | тест 21/21 + `validate_spec` в CI |

**Не трогать:** ACL-backend (`services/access.py`, `permissions.py`, `/api/access/*`), storage/схему БД, prompt registry (`/api/prompts/*` тексты/версии), M2.1-адаптеры (`handlers/*`, `services/direct_chat_service.py`, `media_download.py`, `tool_router.py`, `mca_gates.py`, `feature_gates.py`, `initiative_observer.py`), VMQ/SMART, `memory_agi.py`, `config_cache.py`, `param_catalog.py` (только чтение), `cognitive_map.py`, `status_service.py`, «Статус» (M4B), `#/access/roles` (M4C).

---

## 7. Последовательность волн

| Волна | Содержание | Зависит | Объём | Строки |
|---|---|---|---|---|
| **W0** | read-only preflight 2.58.209: `/api/me.ui_flags`, `modules[]` count, фабричные значения мастеров, конфиг-дайджест | — | ~0.5 дня, без кода | `MAC-S2-90` |
| **W1** | Каталог из DTO + shell страницы модуля + tri-state (param/gate) + права/409; приёмка на «Сводки», «Ностальгия», «Время» | M3 (frozen), M2.1 (deployed) | ~2–3 дня | 15 строк |
| **W2** | Остальные 18 страниц: Overview по данным, `history` по именованным источникам (6), зона «Расширенные» (15/21), rich-вкладки 8/12+4/12, пустые табы, wireframe сложного модуля, tab-memory по scope+module | W1 DTO/shell | ~3–4 дня | 13 строк |
| **W3** | Живая матрица 403/503/stale/disabled/0 на задеплоенном SHA + полировка | W2, деплой | ~1 день | `MAC-S10-16` |

M4B/M4C — не волны M4A: отдельные срезы после M4A (`depends_on` в slice-graph сохраняется). `MAC-M4-01` закрывается только после них.

---

## 8. Технические проверки (не Human Gate)

1. **`IMAGE_MODULE_CARD_ENABLED`** — read-only `/api/me.ui_flags` на 2.58.209: при OFF 21/21 недостижимо; фиксируется точная причина (существующая пользовательская настройка не сбрасывается).
2. **Фабричные значения** мастеров (`MAC-S2-90`) — read-only сверка `PRODUCT_DEFAULTS`/живых значений; OFF у готовой функции — отдельный FINDING по правилу PET_PROJECT, а не «выключенный флаг как способ закрыть дефект».
3. **21/21 DTO** — `registry_for_frontend()` на задеплоенном SHA, не только на кандидате.
4. **Perf/размер** `/api/config` с 19 состояниями — p95 и размер ответа до/после; порог: без ухудшения более чем на 30% и без новых ошибок.
5. Живые 403/503/stale/disabled — W3, силами агентов (DevOps/Builder/Reviewer), не владельца.

---

## Что этот документ не делает

- не реализует M4A и не меняет продуктовый код, тесты, `requirements-map.json`, `slice-graph.json`, `plan.md`;
- не заявляет `VERIFIED` ни по одной строке M4A;
- не создаёт новых эпиков, гейтов, API, ACL, storage или второго каталога;
- не переписывает frozen §4/§5 (`m3-design-freeze.md`) и не переносит M4B/M4C в M4A.
