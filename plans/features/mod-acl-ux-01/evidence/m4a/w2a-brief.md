# MOD-ACL-UX-01 — M4A W2a brief (ARCH_DECISION)

| Поле | Значение |
|---|---|
| Дата | 2026-11-17 |
| Тип решения | **ARCH_DECISION** (затрагивается shared-контракт: дефолт вкладки + персист памяти вкладок + единый источник «свежести»; не локальный ремонт) |
| Эпик / срез | MOD-ACL-UX-01 / M4A, волна **W2a** |
| Base | `4f8d7007` — 2.58.210 (content `368e3001`), ветка `release/mod-acl-m4a-2.58.210` |
| Target | 2.58.211 |
| Статус | **ARCH_DECISION, implementation not started** |
| Строки (req_id) | `MAC-S5-198`, `MAC-AC-08`, `MAC-S5-OVW-01` |
| Источники | `design-m3-2026-11-16.md` §12.2/§12.5; `evidence/m4a/wave1-brief.md` (§7 «W2»: остатки wave 1); `m3-design-freeze.md` §1 (память вкладки по модулю и scope; Обзор не прокладка); `copy-inventory.md` §118/§130; текущий код `4f8d7007` |
| Доп. опоры | `requirements-map.json`: `MAC-S5-198`, `MAC-AC-08` (в `items`), `MAC-S5-OVW-01` (в `additional_requirements`); `evidence/release-2.58.210/deployed-static-2026-11-17.json` (что именно отсутствует на выкаченном SHA) |
| Границы | Только UI-слой (`web/app.js`, `web/index.html`, `web/static/app.css`, тесты/e2e). **Backend не меняется** |
| Выход | План. Продуктовый код, тесты, `requirements-map.json`, `slice-graph.json`, `plan.md` этим документом не изменяются; ни одна строка не переводится в VERIFIED |

**Проверено фактически по коду `4f8d7007`** (не по пересказу): `WORKSPACE_TABS` 701, `_workspaceCanonicalTab` 789, `parseWorkspaceRoute` 1734, `workspace` 7669 (разрешение таба 7690–7696), `workspaceTabs` 7757, `setActiveChat` 13991, `openWorkspaceTab` 24157, `moduleStateText` 23127, `moduleStateChips` 23160, `moduleCheckedAt` 23697, `moduleHealthView` 23937, `moduleLastEventState` 23964, `workspaceTabHasContent` 24802, `created` 12874; `index.html`: полоса табов 1262–1271, карточка 7726–7856, Обзор 1277–1300, политика «Время» 8223–8251; `routes.py::_module_states_for_config` 551 (кладёт `checked_at` в 626), `_module_global_state` 500; `chat_params` 1333/1348 (`observed_at = _now_iso()`), `capability_last_activity` (провайдер `None`), `_activity_provider` **нигде не регистрируется** в production-коде.

---

## 0. Явные границы W2a (зафиксировано)

1. **Backend не меняется.** Ни `services/module_registry.py`, ни `web/api/routes.py`, ни `services/chat_params.py`, ни `feature_gates.py`, ни `access.py`, ни `param_catalog.py`. `checked_at` уже приходит в DTO для chat- и global-scope; `observed`/`observed_at`/`last_activity_at` уже в `state`.
2. **Новых API/эндпоинтов/таблиц/второго каталога нет.** «Провайдер активности» в W2a не регистрируется: честный `null` — штатный контракт, а не дефект кода.
3. **W2b/W2c не входят.** Вкладка `history` по 6 `history_source`, rich-вкладки, зона «Расширенные», остальные 18 страниц, wireframe сложного модуля, пустые табы — не W2a. `MAC-AC-07` (скрытие пустого Обзора) — тоже не W2a.
4. **`MAC-AC-08`:** кодом закрывается **freshness/activity-согласованность** «каталог ↔ страницы». Наблюдение **живых permissions** (реальный второй аккаунт/роль) в W2a не обеспечивается — остаётся **W3** со ссылкой на `MAC-S10-16`; строка не переводится в VERIFIED по одной лишь stub-проверке.
5. **`localStorage`:** хранится **только** id таба, id модуля и id чата (`scopeKey`). Ни названий, ни значений параметров, ни секретов, ни контента, ни пользовательских данных.

---

## 1. Замороженные контракты W2a (нарушение = отказ)

**К-1 (дефолт вкладки).** Дефолт применяется **только** когда в hash нет явного таба (`#/modules/<slug>`). Явный `#/modules/<slug>/<tab>` (включая `overview`) всегда побеждает память и дефолт.

**К-2 (порядок разрешения).**

```text
tab = hash[tab]                     (если есть и применим, с канонизацией _workspaceCanonicalTab)
    > память[scopeKey|moduleId]     (если применим и workspaceTabHasContent=true)
    > overview                      ЕСЛИ модуль сегодня имеет живой контент Обзора
    > settings                      ЕСЛИ у него есть содержимое
    > первый содержательный таб ≠ overview
    > overview
```

«Живой контент Обзора» — **стабильный presentation-признак**, не асинхронные данные:

```text
WS_OVERVIEW_LIVE = { mod_direct, mod_initiative, mod_sleep, mod_experience, mod_vision }
```

Причина: `mod_sleep/experience/vision` рисуют реальный health (cognition / `statusData.experience` / `adjacentVision`), `mod_direct` — фактические режимы (`data-direct-modes`), `mod_initiative` — блок механизмов (`data-initiative-overview`). Использовать загружаемые async-данные в предикате **запрещено**: это даст скачок таба после `loadConfig` (двухфазный рендер) и неснимаемый флак в e2e.

`mod_time` → принудительно `overview` (полосы табов нет; шаблон 8223 от `workspaceTab` не зависит — защита от регресса).
`history_source` **не** делает модуль «живым» в W2a: у summary/factcheck/random/nostalgia вкладка `history` ещё не рендерится (W2b), Обзор остаётся прокладкой.

**К-3 (память вкладок).** Ключ — `scopeKey + moduleId`, где `scopeKey = 'global' | 'chat:<id>'` (по `activeChatId`; `isDmCtx` не разводится в отдельный тип — это тот же `chat:<id>`). Хранение — **один** ключ `localStorage['adminbot.module_tab']` = JSON-объект `{ "chat:-100123|mod_search": "limits", "global|mod_direct": "settings" }`. Никаких названий/значений/секретов — только id таба и id модуля/чата. Лимит 60 записей (переполнение → вытеснение самых старых по порядку вставки). `try/catch` на чтении/записи (private mode → память живёт только в реактивном стейте, без падения).

**К-4 (кто пишет память).** Ровно три точки, все — явное намерение:

1. `openWorkspaceTab(tabId)` — клик по табу / адресной ссылке Обзора;
2. `applyRoute`, ветка `wsParsed.tab` **после** канонизации и проверки `_workspaceTabApplicable` (deep link на реальный таб);
3. `setActiveChat(chatId)` — **до** присвоения `this.activeChatId`: пин текущего `workspaceTab` в память **нового** scope-ключа (страница не «прыгает» при смене чата; данные и права перечитываются штатным `loadConfig`). Пишется только текущий модуль; память других модулей чужого чата не копируется.

Дефолт (К-2) в память **не** пишется: иначе первый холодный заход навсегда «залипает» в settings даже когда живые данные появились.

**К-5 (валидация памяти).** На чтении: значение ∈ `m.tabs`, `_workspaceTabApplicable`, `workspaceTabHasContent`. Невалидная/устаревшая запись игнорируется и удаляется. Битый JSON/не-объект → `{}` без исключения.

**К-6 (клавиатура).** ARIA tabs + roving tabindex, автоматическая активация (таб = навигация, как клик сегодня):

- `ArrowRight/ArrowLeft` — соседний **рендерящийся** таб (`workspaceTabs`, уже отфильтрованный по контенту), **без wrap**: на краю остаёмся на краю;
- `Home/End` — первый/последний;
- `preventDefault()` **только** для обработанных клавиш (иначе стрелки скроллят страницу);
- модификаторы (`ctrl/alt/meta/shift`) и composition — не перехватывать; клавиши вне набора — не трогать;
- `tabindex`: `0` у активного, `-1` у остальных (Tab входит в полосу один раз и выходит);
- после навигации фокус возвращается на новый активный таб (`$nextTick` + scoped `querySelector('[data-workspace-tabs] [data-workspace-tab="…"]')`), т.к. Vue перерисовывает кнопки;
- `aria-selected` + `aria-current="page"` (ровно один) — сохраняются как в wave 1; высота 40 (38–44) не меняется.

**К-7 (свежесть ≠ активность).** Единственные корректные источники:

| Поле | Значение | Подпись |
|---|---|---|
| `state.checked_at` | момент **этого** снимка (`routes.py:626`) | `Проверено: <ts>` |
| `state.observed` | подтверждение работы (`true/false/null`) | `Подтверждено` / `Нет подтверждённой активности` / `Измерение не подтверждено` |
| `state.last_activity_at` | активность от провайдера | `Последняя активность: <ts>` — **только** при непустом значении |
| `state.observed_at` | **момент снимка** (`chat_params:1348` = `_now_iso()`), не активность | **не выводится нигде** |

Провайдер активности не зарегистрирован → `last_activity_at=null` → честное «Измерение не подтверждено», **никогда** не «0 событий», не «—», не подстановка `observed_at`/`checked_at`.

**К-8 (один источник строк).** Ввести `moduleFreshness(m)` → `{ checked: 'Проверено: <ts>'|'', activity: 'Последняя активность: <ts>'|'', observed: <bool|null> }`; `moduleCheckedAt`, карточный футер и страничные чипы читают **только** его. Это и есть «согласованность каталог ↔ страницы»: одинаковый источник и семантика, разный объём (карточка — только freshness; активность — в state-строке/чипах, где она уже есть).

---

## 2. Точные правки по пунктам

### 2.1 `MAC-S5-198` — клавиатура (файлы: `web/index.html`, `web/app.js`)

`web/index.html` 1262–1271 (полоса `[data-workspace-tabs]`):

- на контейнер: `@keydown="onWorkspaceTabsKeydown($event)"`;
- на кнопку: `:tabindex="workspaceTab === wt.id ? 0 : -1"`.

Ничего больше не менять: `role="tablist"`, `role="tab"`, `aria-selected`, `aria-current`, `data-workspace-tab`, классы/высоты — как есть.

`web/app.js`:

- новый метод `workspaceTabKeyTarget(currentId, key, tabs)` — чистая арифметика без DOM (тестируется в node): возвращает `''` для необработанных клавиш, иначе id; clamp без wrap; `currentId` не найден → первый;
- новый метод `onWorkspaceTabsKeydown(event)`: guard модификаторов, `event.target.closest('[data-workspace-tab]')`, `preventDefault` только при непустом результате, `openWorkspaceTab(next)`, затем `$nextTick` + фокус;
- `openWorkspaceTab` (24157) получает запись памяти (К-4/1).

`role=tabpanel` **остаётся** на `<main>` (index.html 576–580), хотя по APG tablist не должен быть внутри панели. Разносить полосу и панель = перестройка shell вне W2a → **BACKLOG_ONLY** с записью в существующий backlog, не в этот релиз.

### 2.2 `MAC-AC-08` — свежесть/активность (файлы: `web/index.html`, `web/app.js`, `web/static/app.css`)

- `web/app.js`: `moduleFreshness(m)` (К-8) на базе существующего `moduleStateAxes` + `m.gate.checked_at` (fallback для старых payload); `moduleCheckedAt` переписать на него (поведение то же); новый `moduleActivityText(m)` — только `last_activity_at`, иначе `''`. Тексты чипов/state-строки **не менять** (copy-inventory §118/§130 уже канон, тесты на них зелёные).
- `web/index.html` 7850–7855 (футер карточки): слева от `Открыть` —
  `<span class="module-card-checked" :data-module-checked="m.id" :title="moduleFreshness(m).checked">{{ moduleFreshness(m).checked }}</span>`, рендерится только при непустом.
- `web/static/app.css`: `.module-card-checked { font-size:10px; color:var(--text-3); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; min-width:0; }`. Не ломать `.module-card-footer` 7688, `min-height:132px` 7676, сетку wave 1 — не трогать.
- Страница/Обзор/Время **уже** показывают `Проверено:` (index.html 1226, 1292, 8247) — не дублировать, оставить через новый helper.
- Backend **не трогать**: `checked_at` уже в DTO для chat и global (`_module_states_for_config` вызывается для обоих scope).

### 2.3 `MAC-S5-OVW-01` — память табов + условный дефолт (файл: `web/app.js`)

- `data()`: `moduleTabMemory: {}`; `created()` 12874: `this._wsTabMemoryLoad();` **до** `initialRoute()`.
- новые методы: `_wsScopeKey()`, `_wsTabMemoryKey(scopeKey, moduleId)`, `_wsTabMemoryLoad()`, `_wsTabMemorySet(scopeKey, moduleId, tab)`, `_wsTabMemoryGet(scopeKey, moduleId)`, `_wsTabPrune()` (лимит 60), `workspaceDefaultTab(m)`, `_moduleHasLiveOverview(m)` (константа `WS_OVERVIEW_LIVE` рядом с `MODULE_ICONS`, с комментарием «presentation-признак, не каталог»).
- `workspace` computed 7690–7696: заменить безусловный `'overview'` на `this.workspaceDefaultTab(m)`; ветка «неприменимый явный таб» (после `applyRoute` route уже переписан на bare) тоже идёт в `workspaceDefaultTab` — иначе клик по карточке и дубликат-ссылка разойдутся.
- `setActiveChat` 13991: перед `this.activeChatId = id` — `_wsTabMemorySet(newScope, currentModuleId, this.workspaceTab)`, только если `door === 'modules'` и в hash нет явного таба.
- `applyRoute` 19252–19263: в ветке `canonTab === wsParsed.tab` (валидный deep link) — `_wsTabMemorySet(..., canonTab)`; при `!applicable` ничего не писать.
- Deep links: `#/modules/<slug>/<tab>` не ломаются; `#/modules/<slug>` меняет смысл на «память → дефолт» (это и есть требование). URL **не** канонизируется в `/settings`, чтобы закладка оставалась нейтральной.
- И-3 не нарушается: `WS_OVERVIEW_LIVE` не содержит title/description/order и не является вторым каталогом.

---

## 3. Visual Preservation Map

| BLOCK | ACTION | MUST PRESERVE | ALLOWED CHANGE | WHY |
|---|---|---|---|---|
| `[data-workspace-tabs]` (полоса табов) | **REFINE** | 38–44 px, один `aria-current`, `aria-selected`, overflow внутри полосы, порядок/подписи из `WORKSPACE_TABS` | `tabindex` roving, `@keydown`, focus-ring после стрелок | a11y-дефект, структура и вид не меняются |
| `main[role=tabpanel]` | **KEEP** | факт роли, `aria-label` с активным табом | ничего | перестройка shell вне W2a |
| `article.module-card` футер | **REFINE** | `Открыть` справа, высота карточки 132–164, `stopPropagation`, natural height | слева компактное `Проверено: <ts>` (10 px, ellipsis, `title`) | freshness на каталоге без новой строки/высоты |
| Module header / Overview «Проверено:» | **KEEP** | источник и подпись | переезд на общий helper | одинаковая семантика двух поверхностей |
| Дефолтный лендинг `#/modules/<slug>` | **REDESIGN (точечно)** | табы/URL/ссылки/вкладка Обзор остаётся в полосе | стартовый таб = память → живой Обзор → «Основные настройки» | требование владельца: Обзор не прокладка |
| Плотность/сетка/бейджи wave 1 | **KEEP** | всё | ничего | запрет расширять wave-1 CSS |

---

## 4. План проверок (RED на `4f8d7007` обязателен)

**Node-юнит (новый `tests/js/mod_acl_ux_m4a_w2a_tabs_freshness_test.js`, стиль `mod_acl_ux_m4_catalog_test.js` + `module_fixture.js`):**

1. `workspaceTabKeyTarget`: right/left/Home/End; край без wrap; одиночный таб; неизвестная клавиша → `''`; модификатор → `''`.
2. Статические срезы: в `index.html` у полосы есть `keydown`, у кнопок `:tabindex`; `aria-selected`/`aria-current` не потеряны; `data-module-checked` присутствует.
3. Память: roundtrip; изоляция `global` / `chat:-100A` / `chat:-100B`; невалидный таб/модуль игнорируется и чистится; битый JSON → `{}`; `setItem` бросает → нет исключения; лимит 60.
4. `workspaceDefaultTab`: память выигрывает; недоступная в этом scope память → дефолт; `mod_direct/initiative/sleep` → `overview`; `mod_search/budgets/web` → `settings`; `mod_time` → `overview`; пустой settings → первый содержательный.
5. `workspace` computed: `#/modules/search` → settings; `#/modules/search/overview` → overview; `#/modules/search/limits` → limits; `#/modules/direct` → overview; с памятью `limits` → limits.
6. `openWorkspaceTab('limits')` пишет память текущего scope+module и вызывает `navigateTo`.
7. `setActiveChat(-100B)`: таб сохраняется в UI, пишется ключ B, ключ A не перезаписан; обратное переключение восстанавливает A.
8. Свежесть: `checked_at` даёт `Проверено:`; `observed_at` (иное значение) **не попадает** ни в одну строку; `observed=null` → «Измерение не подтверждено»; `observed=true + last_activity_at` → «Подтверждено: <ts>»; пустое state без `gate.checked_at` → `''` (без «unknown»/без падения).

**Обновления существующих тестов (осознанные, с маппингом design→delta, не удаление проверок):**

- `tests/js/round1025_f5_workspace_route_test.js:244` — сейчас требует безусловный `overview` для `#/modules/factcheck` (неприменимая `prep`). После W2a ожидается `settings`; проверку заменить на «дефолт = settings (нет живого Обзора)», плюс добавить кейс `#/modules/direct` → overview.
- `tools/ui_mod_acl_m4_catalog_e2e.py:483` — `#/modules/summary|nostalgia` без таба сейчас неявно проверяет overview (gap 16–24 px тихо пропускается, если панели нет — 519). Обязательно: для проверок панели/gap/tabpanel навигировать на `#/modules/<slug>/overview` (сохранить силу проверки) и отдельным кейсом проверить новый дефолт.

**Playwright (тот же `ui_mod_acl_m4_catalog_e2e.py`, новая секция W2a, статик-сервер и стабы уже есть):**

- дефолт: `search → settings`, `direct → overview`, `sleep → overview` (при загруженном health), явный `/overview` уважается;
- клавиатура: фокус на первом табе → `ArrowRight` (активный и `document.activeElement` = второй), `ArrowRight` на последнем (без смены), `ArrowLeft`, `Home`, `End`, `Tab` выходит из полосы; `window.scrollY` не меняется (доказательство `preventDefault`);
- память: клик «Лимиты» на `#/modules/search` → уход в каталог → повторное открытие «Поиска» = «Лимиты»; reload страницы → «Лимиты»; смена scope (стаб чата) → та же вкладка, данные/права перечитаны; возврат → своя вкладка;
- свежесть: футер `[data-mod="mod_summary"]` содержит `Проверено:` и совпадает со страничным `[data-workspace-checked]`; нет «0 событий»/выдуманного времени; 320/390 — футер не переполняется (`scrollWidth <= clientWidth + 1`), высота карточки остаётся 132–164.

**Browser Use (обязательно):** реальный Chromium 1707×932 и 390×844 — проход клавиатурой (Tab → стрелки → Home/End), память после reload и после смены чата, скриншоты в `evidence/m4a/w2a/shots/`. Недоступность MCP после одной проверки каталога фиксируется как блокировка визуальной проверки.

**RED:** новый node-юнит и новая секция e2e на `4f8d7007` падают по правильным причинам (`workspaceTabKeyTarget`/`_wsTabMemory*` отсутствуют; `@keydown`/`:tabindex` нет; `[data-module-checked]` нет; `#/modules/search` = overview). Лог — `evidence/m4a/w2a/red-4f8d7007.txt`.

**Мутации (после green, каждая должна быть убита):** M1 без `preventDefault` → падает scroll-проверка; M2 wrap `(i+1)%n` → падает no-wrap; M3 ключ памяти без scope → падает cross-scope; M4 дефолт всегда `overview` → падает default; M5 `observed_at` в activity → падает honesty-проверка; M6 футер читает `m.gate.checked_at` вместо `state.checked_at` → падает равенство с шапкой.

---

## 5. Acceptance (наблюдаемое) и бюджет

1. `#/modules/search|web|budgets|checkup|images|transcribe|…` открывают «Основные настройки»; `#/modules/direct|initiative|sleep|experience|vision` — «Обзор»; `#/modules/<slug>/overview` всегда Обзор.
2. Стрелки/Home/End двигают фокус и активный таб, без wrap, без скролла страницы; в Tab-порядке полоса = одна остановка; `aria-selected`+`aria-current` ровно у одного; высота 40 (38–44).
3. Последняя вкладка восстанавливается после reload; при смене чата страница остаётся на той же вкладке, но данные и права — нового scope; вкладка чужого чата не подставляется.
4. Каталог показывает `Проверено: <ts>` из `state.checked_at`, совпадающее с шапкой страницы; активности без провайдера нет; `observed=null` → «Измерение не подтверждено» (страница) / «работа ещё не подтверждена» (карточка); `observed=true` + провайдер → реальное время.
5. Нет горизонтального overflow на 320/390/768/1280/1440; высота карточки 132–164; визуально wave 1 не расширен.
6. Новых API/эндпоинтов/таблиц/второго каталога нет; backend-файлы не менялись.

**Diff budget:** `web/app.js` +~150/−~15; `web/index.html` +~8/−2; `web/static/app.css` +~10; новый node-юнит +~320; правки `round1025_f5_workspace_route_test.js` ~6 строк; e2e +~180/−~6. Итого ≈ +650/−25, без DDL/миграций/эндпоинтов.

---

## 6. Риски и решения

| Риск | Решение |
|---|---|
| `localStorage` privacy (id чатов/модулей) | только id таба/модуля/чата, без контента; один ключ, лимит 60, `try/catch`; документировано в комментарии к ключу |
| Скачок таба после async-загрузки | предикат дефолта **статический** (К-2); async health только наполняет контент, не выбирает таб |
| Устаревшие id табов/модулей в памяти | валидация + удаление при чтении (К-5) |
| a11y-регресс | roving tabindex, `preventDefault` только для обработанных клавиш, модификаторы игнорируются, `prefers-reduced-motion` не затрагивается (анимаций не добавляем) |
| Визуальный регресс карточки на 320 | текст в футере с `min-width:0`+ellipsis+`title`; высота меряется, а не «на глаз» |
| Тихий распад старых тестов wave 1 | явный маппинг design→delta (два файла выше); Reviewer сверяет, что ни одна проверка не удалена без замены |
| `observed_at` снова примут за активность | отдельный тест с разными значениями `checked_at`/`observed_at`; строки формируются только в `moduleFreshness` |
| Кросс-scope запись таба | память пишется только для своего `scopeKey`; пин при `setActiveChat` — только текущий модуль, без копирования чужой памяти |

---

## 7. Что НЕ делать (фиксированная граница)

Не менять: `services/module_registry.py`, `web/api/routes.py`, `services/chat_params.py`, `feature_gates.py`, `access.py`, `param_catalog.py`, prompt registry, M2.1-адаптеры, схему/хранилища, wave-1 CSS сетки/плотности/бейджей, `#/access/roles`, «Статус» (M4B). Не вводить эндпоинт активности и `/api/modules`. Не прятать вкладку «Обзор» из полосы (это `MAC-AC-07`, W2b). Не канонизировать bare-URL в `/settings`. Не регистрировать activity-provider (отдельный backend-срез).

**W2b/W2c (не сейчас):** вкладка `history` по 6 `history_source` + расширение предиката «живого Обзора» на модули с реальными событиями; настоящий activity-provider; `MAC-AC-07` (скрытие пустого Обзора); разнесение tablist/tabpanel по APG; остальные 18 страниц/rich-вкладки/зона «Расширенные».

**Про доказательства/гейт:** строка `MAC-S5-OVW-01` лежит в `additional_requirements` карты (не в `items`) — биндить evidence в неё же, без дубля. `MAC-S5-198` и `MAC-S5-OVW-01` закрываются локальным + deployed-build e2e и Browser Use (агентами). `MAC-AC-08` кодом закрывает только freshness/activity-согласованность; «живые permissions» без реального второго аккаунта не наблюсти — строку **не** переводить в VERIFIED без живого прогона, оставить PENDING с явной ссылкой на W3 (`MAC-S10-16`), без выдуманного «0 событий» и без новых гейтов.

---

## Что этот документ не делает

- не реализует W2a и не меняет продуктовый код, тесты, `requirements-map.json`, `slice-graph.json`, `plan.md`;
- не заявляет `VERIFIED` ни по одной строке;
- не создаёт новых эпиков, гейтов, API, ACL, storage или второго каталога;
- не расширяет scope на backend, W2b/W2c и `MAC-AC-07`.
