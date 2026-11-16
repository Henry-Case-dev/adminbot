# MOD-ACL-UX-01 M4A W2a — реализация и проверки (candidate)

| Поле | Значение |
|---|---|
| Дата | 2026-11-17 |
| Ветка | `release/mod-acl-w2a-2.58.211` |
| Tip | `db7c16b5` (parent `4f8d7007`, 2.58.210) |
| Статус | **REVIEW** (не bump, не деплой, не VERIFIED) |
| Строки | `MAC-S5-198`, `MAC-S5-OVW-01`, `MAC-AC-08` (UI-часть: freshness/activity-согласованность) |
| Backend | не изменялся (`services/*`, `web/api/*`) |

## 1. Что сделано (по контрактам брифа W2a)

- **К-1/К-2**: `workspace` computed — явный таб hash всегда побеждает; bare
  `#/modules/<slug>` → память → живой Обзор (`WS_OVERVIEW_LIVE` — статический
  набор `{mod_direct, mod_initiative, mod_sleep, mod_experience, mod_vision}`) →
  `settings` (если есть содержимое) → первый содержательный → `overview`.
  `mod_time` → `overview`; async-данные в предикате «живого Обзора» не
  участвуют.
- **К-3/К-4/К-5**: один `localStorage['adminbot.module_tab']`
  (`scopeKey|moduleId -> tabId`, только id; лимит 60, вытеснение старых;
  `try/catch`). Запись ровно в трёх точках: `openWorkspaceTab`, валидный
  `applyRoute` (после канонизации/применимости), `setActiveChat` (пин текущей
  вкладки в ключ НОВОГО scope до смены `activeChatId`; только свой модуль).
  Дефолт в память не пишется. Невалидная запись (id таба исчез/неприменим)
  удаляется; запись, у которой пока нет содержимого (данные scope ещё не
  загружены), игнорируется, но сохраняется — иначе reload/смена чата стирали
  бы валидную память (см. §5).
- **К-6**: `role=tablist` + roving `tabindex` (0/-1), `ArrowLeft/Right` без
  wrap, `Home/End`, `preventDefault` только обработанных клавиш, модификаторы
  и composition не перехватываются, фокус переезжает на новый активный таб
  (`$nextTick` + querySelector по полосе), высота 40 и один `aria-current`
  сохранены.
- **К-7/К-8**: `moduleFreshness(m)` — единственный источник
  `Проверено: <checked_at>`, `Последняя активность: <last_activity_at>` (только
  при наличии) и `observed` (true/false/null). `state.observed_at` НИГДЕ не
  выводится как активность. `moduleCheckedAt`, футер карточки и чипы читают
  helper; тексты не менялись. `moduleActivityText(m)` — только активность.

Файлы: `web/app.js` (+344/−19), `web/index.html` (+10/−1),
`web/static/app.css` (+7), `tests/js/mod_acl_ux_m4a_w2a_tabs_freshness_test.js`
(новый, 138 проверок), `tests/js/round1025_f5_workspace_route_test.js`
(+17/−3, design→delta), `tests/js/mod_acl_ux_m4_module_params_test.js`
(+10/−2, design→delta), `tools/ui_mod_acl_m4_catalog_e2e.py` (+367/−2: явный
`/overview` для панельных проверок + секция W2a).

## 2. Тесты (фактические результаты)

| Проверка | Команда | Результат |
|---|---|---|
| Новый node-юнит W2a | `node tests/js/mod_acl_ux_m4a_w2a_tabs_freshness_test.js` | **OK, 138 проверок** |
| Route/дефолт (обновлён) | `node tests/js/round1025_f5_workspace_route_test.js` | **MODULE-WORKSPACE-OK** |
| Параметры модуля (обновлён) | `node tests/js/mod_acl_ux_m4_module_params_test.js` | **64 проверки OK** |
| Каталог wave 1 | `node tests/js/mod_acl_ux_m4_catalog_test.js` | **207 проверок OK** |
| Весь `tests/js/*.js` (120 файлов) | `node tests/js/<file>.js` | падают ровно 4 файла, которые падают и на `4f8d7007`: `asap6_wave2_ux_tabs`, `evol_cog_scene`, `round1025_ia_routing`, `ur_ui_settings` — новых падений нет |
| Playwright e2e | `python tools/ui_mod_acl_m4_catalog_e2e.py` | **M4A-CATALOG-E2E OK, failures=0** (отчёт: `evidence/m4a/w2a/shots/w2a-e2e-report.json`) |

### Осознанные design→delta правки существующих тестов
1. `round1025_f5_workspace_route_test.js` (d): `#/modules/factcheck/prep` →
   bare → дефолт теперь `settings` (не безусловный `overview`); добавлены
   явный `/overview` (побеждает) и `#/modules/direct` → `overview`.
2. `mod_acl_ux_m4_module_params_test.js`: проверка Обзора «Векторной памяти»
   переведена на ЯВНЫЙ `/modules/embeddings/overview` (сила проверки сохранена),
   плюс отдельное ожидание нового дефолта `settings` для bare-адреса.
3. `ui_mod_acl_m4_catalog_e2e.py`: панель/чипы/gap/tabpanel страниц
   `summary|nostalgia` проверяются на явном `/overview`; добавлен кейс нового
   дефолта.

## 3. RED на базе `4f8d7007`

Лог: `evidence/m4a/w2a/red-4f8d7007.txt` (новые тестовые файлы скопированы в
чистый detached checkout `4f8d7007`):
- node-юнит падает: `methods.workspaceTabKeyTarget` отсутствует;
- проба: нет `onWorkspaceTabsKeydown/_wsTabMemory*/workspaceDefaultTab/
  moduleFreshness/moduleActivityText/_moduleHasLiveOverview/
  _wsFocusWorkspaceTab`, нет `@keydown`, roving `:tabindex`,
  `[data-module-checked]`, `.module-card-checked`, `adminbot.module_tab`;
  `#/modules/search` → `overview`;
- e2e: FAIL, 25 уникальных W2a-проверок (дефолт, клавиатура/preventDefault,
  память/reload/scope, свежесть/футер) падают по правильным причинам.

## 4. Мутации (каждая убита целевым тестом)

| # | Мутация | Кем убита |
|---|---|---|
| M1 | убран `preventDefault` | e2e: `defaultPrevented=false` для Arrow/Home/End |
| M2 | wrap на краях `(i+1)%n` | node: keyTarget edge/no-wrap |
| M3 | ключ памяти без `scope` | node: изоляция scope |
| M4 | дефолт всегда `overview` | node: workspaceDefaultTab |
| M5 | `observed_at` как активность | node: freshness honesty |
| M6 | футер читает `m.gate.checked_at` | e2e: равенство свежести карточка↔страница |

## 5. Отступления/уточнения (для Reviewer)

- **К-5 и «данные ещё не загружены»**: содержимое вкладки проверяется только
  когда `configItems` активного scope непусты. Причина: `setActiveChat`
  очищает `configItems` до ответа `/api/config`, и жёсткая проверка контента
  роняла бы вкладку в дефолт на время смены scope (нарушение К-4/3 «страница
  не прыгает»). Структурная невалидность (`m.tabs`/`_workspaceTabApplicable`)
  обрабатывается всегда и удаляет запись.
- **`mod_embeddings` (Векторная память)**: не входит в `WS_OVERVIEW_LIVE`,
  поэтому bare-адрес открывает `settings` (в wave-1 тесте ожидался `overview`;
  тест обновлён осознанно, см. §2).
- **Browser Use**: MCP-демон изначально не мог подключиться
  (`BU_CDP_URL=127.0.0.1:9222 unreachable`); запущен отдельный Chrome 156 с
  выделенным временным профилем и `--remote-debugging-port=9222`, после
  проверок Chrome и локальный стенд остановлены, профиль удалён.

## 6. Реальный Chromium (Browser Use / CDP), стенд `tools/ui_mod_acl_m4_catalog_serve.py`

- дефолт (чистая память + reload): `search → settings`, `direct → overview`,
  `sleep → overview`, явный `/modules/search/overview` → `overview`;
- клавиатура (1707×932): `→ settings → prompts`, `End → testing`,
  `→` на последнем остаётся, `← limits`, `Home → overview`, `Tab` выходит из
  полосы (`inStrip=false`), `defaultPrevented` true для 4 клавиш и false для
  Tab, `elementFromPoint`-фокус = активный таб, высоты табов 40;
- память (390×844, реальные клики): «Лимиты» → каталог → «Поиск» = «Лимиты»;
  reload = «Лимиты»; localStorage = `{"chat:-1001234567890|mod_search":"limits"}`;
- смена scope: вкладка не меняется, `/api/config` перечитан, ключ нового чата
  записан, ключ чата A цел, чужие модули не копируются; у чата B своя вкладка
  (`models`), при возврате в A страница не прыгает (pin);
- свежесть: футер `[data-mod=mod_summary]` = `[data-workspace-checked]` =
  «Проверено: 17.11.2026, 22:00:00» на 390 и 1707; «0 событий»/`1970` нет;
  карточки 132–162 px, футер без переполнения, «Открыть» внутри, страница без
  горизонтального скролла.
- Скриншоты: `bu-catalog-{390,1707}.png`, `bu-freshness-{390,1707}.png`,
  `bu-keyboard-1707.png`, `bu-memory-scope-390.png`; Playwright:
  `w2a-keyboard-390.png`, `w2a-freshness-1280.png`, `w2a-cards-{320,390}.png`.

## 7. Ограничения

- `MAC-AC-08` кодом закрывает только freshness/activity-согласованность;
  «живые permissions» (реальный второй аккаунт) — W3/`MAC-S10-16`, строка не
  переводится в VERIFIED.
- Локальный прогон (Playwright/Chromium) не заменяет живой TMA; после выката
  нужен effective-state check на проде.
- Провайдер активности не регистрируется (`last_activity_at=null` — штатный
  честный контракт, не дефект).
