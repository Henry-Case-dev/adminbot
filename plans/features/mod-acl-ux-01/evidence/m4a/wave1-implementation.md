# MOD-ACL-UX-01 — M4A wave 1: результат реализации (кандидат, не VERIFIED)

| Поле | Значение |
|---|---|
| Дата | 2026-11-17 |
| База | `37f6c76f` (2.58.209, `release/mod-acl-m21-2.58.209`) |
| Ветка | `release/mod-acl-m4a-2.58.210` |
| Worktree | `WorkspaceData/worktrees/…/mod-acl-m4a-2-58-210-974a5f8ea6d3-cb5948dd` |
| Кандидат (SHA) | `44d3b6f6` (review) → **`bc3ca3de`** (fix D1–D10) → **`a6348f8f`** → **`7e60e09d`** (R1–R4) → **`9bfc67e5`** (D1–D2 corrective; evidence — planning-checkout, в product-ветку не входит) |
| Статус | **REVIEW** (самоприёмки/VERIFIED/деплоя нет) |
| Скоуп | ровно 15 строк wave 1 (IDs ниже); W2/W3, `#/access/roles` (M4C) и «Статус» (M4B) не трогались |

**Строки:** `MAC-S2-49`, `MAC-S5-CAT-01`, `MAC-S5-CAT-02`, `MAC-S5-292`, `MAC-S9-BLD-01`,
`MAC-S5-196`, `MAC-S5-197`, `MAC-S5-198`, `MAC-S5-199`, `MAC-S2-82`, `MAC-S2-83`, `MAC-S2-84`,
`MAC-S5-OVW-01`, `MAC-S5-SAVE-01`, `MAC-AC-08`.

## 1. Что изменено (факт)

**Backend, аддитивно (без нового API/storage/ACL):**

- `services/module_registry.py`:
  - `ModuleSpec` + `catalog_group`, `catalog_order`, `scope_capability`, `gate_feature`,
    `history_source`; `runtime_gate` — единственное имя оси;
  - 11 новых specs (`summary, direct, search, web, transcribe, video_summary, media_download,
    images, checkup, budgets, time`) → **21 visible + 1 hidden**; `settings_groups` новых 11 —
    ровно `param_catalog.tab_group_ids()` их вкладки (проверено тестом), новых групп нет;
  - `runtime_gate=per_chat` у 8 исправленных (`initiative, stories, character, random, factcheck,
    vision, nostalgia, sleep`); `experience/summary/budgets/images/time` уже/сразу `per_chat`;
    `embeddings` — `global`; `factcheck_temporal` — `hidden/global`; `Характер` → `visible`;
  - копия карточек приведена к `copy-inventory.md` §1 (заголовки/одно предложение ≤120 симв.,
    `Сон`, `Характер`, `Векторная память`); технические детали — в `rationale`;
  - `registry_for_frontend`: сортировка по `catalog_order`, ключи `kind/catalog_group/
    catalog_order/scope_capability/gate_feature/history_source`, `permissions{can_read,can_edit}`
    (единственное место `can_*`), `state` — единственное имя осей; `gate` — причина+мастер-снимок;
  - `validate_spec` (закрытые домены/перестановка/`per_chat`) + `validate_registry()` (21/1, 5/5/3/5/3).
- `web/api/routes.py`: `module_states` для ВСЕХ карточек: `gate_state` (dream/nostalgia),
  `resolve_module_capability` (per_chat+master), `resolve_param_capability`
  (`flags.memory_search_enabled` для chat-use «Векторной памяти»), global-снимок; `permissions`
  теми же guard'ами, что запись; `checked_at` = момент снимка. Второго чтения `chat_root` нет.

**Frontend (один источник — DTO):**

- `web/app.js`: `MODULES` удалён; `WS_MODULES` — рантайм-кэш DTO (не каталог). Presentation-map:
  иконки, поисковые синонимы, подписи CHAT tri-state (§7.2.1), 5 групп. `f3ApplyModuleRegistry`
  применяет DTO построчно (`title/description/group/order/permissions/state/gate`).
  Каталог: `moduleGroups` (5 групп, `catalog_order`), caption `21 модуль · N требуют внимания`,
  фильтры `Все/Включены/Выключены/Требуют внимания` по осям, пустота по причине. Карточка:
  клик по телу → workspace, контрол `@click.stop`; **И-1** — в global scope GLOBAL-тумблер,
  в chat — CHAT tri-state (без записи глобального слоя). `setModuleChatTriState`: gate →
  `PUT /api/chat/{id}/gates`, param → `POST /api/config` (`mode:"inherit"`/bool), `operation_id`,
  epoch до `await`, in-flight guard, 409 → `stickyConflict` + перечитывание без второго POST.
  Оси/подписи: `unknown ≠ OFF`, `desired=false → Выключено`, `ready=false → причина`,
  `can_read=false → «Нет права смотреть»`, `can_edit=false → disabled+роль`; чипы 5 осей
  (иконка+текст); шапка модуля: крошка/H1/одна фраза/GLOBAL+CHAT/чипы/`Проверено:`;
  «Обзор» без `Обзор модуля`, без CTA `Открыть настройки модуля`, с адресными ссылками.
- `web/index.html`: каталог (тулбар → 5 `<section>` → карточка), шапка модуля (+ header для
  policy-страницы «Время»), «Обзор», табы `aria-current`/`role=tabpanel`.
- `web/static/app.css`: `4/3/2/1` (1440/1280/768/390/320), потолок `.module-list/1100` снят,
  карточка natural 132–164 (замер 159.9), групповой заголовок 12px, табы 40px с overflow
  внутри полосы, контент 16–24px после табов (замер 23), тач-цели 44×44 через hit-area.

## 2. Тесты и фактические результаты

| Проверка | Команда | Результат |
|---|---|---|
| Контракт DTO/каталога | `.venv\Scripts\python.exe -m pytest tests/test_mod_acl_ux_01_m4_catalog.py -q` | **10 passed** (21/1, 1…21, 5/5/3/5/3, `settings_groups==tab_group_ids` для 11 новых, runtime_gate, permissions единственное место, gate_state-спай dream/nostalgia, chat-use embeddings, global `ready/observed=None`, 403-пути) |
| M4A+M2/M2.1/M3/M4+ASAP7/8 набор | pytest 22 файла (см. коммит-сообщение) | **332 passed** |
| JS unit новый | `node tests/js/mod_acl_ux_m4_catalog_test.js` | **206 проверок OK** (MODULES нет; DTO-порядок; param/gate tri-state; 1 POST; 409/stickyConflict/без повтора; epoch; unknown≠OFF; can_edit/can_read) |
| JS unit весь каталог | `node tests/js/*.js` | падают только 4 файла, **которые падают и на базе** `37f6c76f`: `asap6_wave2_ux_tabs`, `evol_cog_scene`, `round1025_ia_routing`, `ur_ui_settings`. Новых падений нет |
| Playwright | `.venv\Scripts\python.exe tools/ui_mod_acl_m4_catalog_e2e.py` | **rc=0, failures=0**: 1440→4 кол., 1280→3, 768→2, 390/320→1; 21 карточка в порядке 1…21; 5 групп; высоты 159.9 (132–164); 1280×800 в первом viewport **8** (baseline 4); табы 40px, `aria-current` один, `role=tabpanel`, контент 23px; клик по телу → `#/modules/summary`, клик по контролу не навигирует; 409 → баннер, один POST, без «Настройка сохранена»; «Время» без табов/тумблера |
| Browser Use (реальный Chrome 156, CDP) | `tools/ui_mod_acl_m4_catalog_serve.py` + Browser Use | 21/21 `[data-mod]` (порядок 1…21), 5 групп, 4 колонки при 1693px, высоты 159; mobile 390/320 — 1 колонка, overflow 0, высоты 137–159; карточки: заголовки/фразы == DTO; summary: 1 H1, крошка, GLOBAL+CHAT, 5 чипов, `Проверено:`; 409 — баннер «Настройка изменилась в другом окне», ложного «Сохранено» нет |

Скриншоты: `evidence/m4a/shots/` — `catalog-{1440,1280,768,390,320}.png`,
`page-{summary,nostalgia,time,chat}-1280.png` (Playwright), `bu-catalog-desktop.png`,
`bu-summary-desktop.png`, `bu-conflict-1280.png`, `bu-catalog-mobile-390/320.png` (Browser Use).
Сырые отчёты: `m4a-e2e-report.json`, `bu-m4a-report.json`, `bu-m4a-mobile.json`.

## 3. Инварианты (как проверены)

- **И-1** — карточка пишет только свою область: template `v-if moduleScopeIsGlobal` (GLOBAL),
  `v-else` (CHAT tri-state); `setModuleChatTriState`/`setModuleGlobalState` — разные методы;
  Playwright: клик по контролу не навигирует, global scope даёт `data-module-global-toggle`.
- **И-2** — оси: `moduleStateText`/`moduleStateChips` по `state` из DTO; тесты на
  `null` (`Состояние неизвестно`), `desired=false` (`Выключено`), `ready=false` (причина),
  `emergency_block`, `can_read=false`.
- **И-3** — один источник: `var MODULES = [` отсутствует; тест сверяет title/description/order
  каждой карточки с DTO; порядок DOM == `catalog_order` (Playwright).
- **И-4** — `checked_at` (снимок) подписан `Проверено:`; `observed_at` как активность не выводится;
  `last_activity_at=null` → «Измерение не подтверждено».
- **И-5** — `Сохраняем…` до ответа, успех только после; 409 → баннер+перечитывание, один POST,
  без автоповтора; черновик не уничтожается (`stickyConflict`).
- **И-6** — scope+epoch до `await`; поздний ответ чужого scope → `stale`, без `loadConfig` и без
  ложного тоста (unit-блок 6).
- **И-7** — `role=list/listitem`, `role=tablist/tab`, `aria-selected`+`aria-current`,
  `role=tabpanel`; чипы с иконкой и текстом; 44×44 через hit-area.
- **И-8** — пустота различается: поиск (`Очистить поиск`), фильтр (по области), 403
  (`Нет права смотреть`/«Нет доступа»), disabled (строка статуса), 0 событий (W3).

## 4. Ограничения и честные границы

1. **Живой TMA с owner `initData` не открывался**; Playwright/Browser Use работали на локальном
   стенде с синтетическими состояниями осей (структура/плотность/DOM/поведение записи), не с
   production-значениями флагов.
2. **Не деплоилось, не bump'илось, VERIFIED не заявляется.** Реальный 21/21 на 2.58.210,
   live 403/503/stale/disabled/0 и effective-state — после деплоя (W3/DevOps+Reviewer).
3. `settings_groups == tab_group_ids` проверено для **11 новых** static-карточек (design §2.1 п.3);
   у ранее зарегистрированных (`factcheck/vision/initiative/sleep/nostalgia/embeddings`) объявлены
   исторические поверхности (prompts/models/keys живут в родителе) — равенство к их config-вкладке
   не заявлено и не изменялось.
4. Строка `Общий сервис`/`Без тумблера` в футере карточки — presentation по `kind/noToggle`
   (DTO), не второй каталог.
5. Поисковые синонимы (`MODULE_KEYWORDS`) и иконки (`MODULE_ICONS`) — presentation-map (design И-3);
   названий/описаний/порядка/групп в JS нет.
6. `caption` считает «требуют внимания» по доказанным осям (unknown/ready=false/emergency/403/ошибка
   сохранения); «работа ещё не подтверждена» проблемой не считается.
7. 4 предсуществующих JS-файла падают и на базе (список §2) — не следствие M4A, в скоуп не входят.
8. Глобальный путь сохранения сохраняет прежний toast (`Глобально включено/выключено`) — целевой
   `Настройка сохранена` реализован на chat tri-state (wave-1 save-контракт); унификация копии
   global-тоста — W2/копийная полировка.

## 5. Cleanup

Временные скрипты и профиль автоматизации — в `Temp/opencode` (вне продукта), удалены после прогона;
локальный статический стенд и Chrome с CDP остановлены. Production не затрагивался.

## 6. Review-fix round (independent Reviewer, findings D1–D10)

База ревью: `44d3b6f6` (Needs Fixes). Исправления — тем же кандидатом ветки
`release/mod-acl-m4a-2.58.210`, без bump/deploy.

| ID | Что исправлено | Как проверено |
|---|---|---|
| **D1** | hit-area tri-state только вертикальная (`inset: -11px 0`), кнопки не перекрывают друг друга; высота 22 px + 44 px hit по вертикали | Playwright touch 390: тап у **правого** края «Включить» → `value:true` (1 POST), у **левого** края «Выключить» → `value:false` (1 POST) |
| **D2** | карточка: подпись CHAT — отдельная строка (flex-column), `white-space: normal`, без ellipsis/overflow; tri-state под ней, полные подписи кнопок | Playwright 1440/1280/768/390/320: у всех подписей `scrollWidth <= clientWidth`, `clientWidth >= 60`; Browser Use: `w == sw` (напр. 168/168, 149/149), `labelsBad=0`; перегенерирован `bu-catalog-desktop.png` |
| **D3** | backend: при `can_read=false` `state` не отдаётся, `gate` — только мастер-снимок; UI карточки — только отказ с ролью, страница — `data-workspace-denied` без контролов/чипов | pytest `test_can_read_false_hides_state_d3` (state=None, gate без осей); JS unit (chips=0, «Нет права смотреть»); Playwright: карточка `data-module-denied` без контрола, `#/modules/budgets` — denied, chips=0, ctrl=0 |
| **D4** | 409: diff «Ваше/На сервере» + «Применить свою» / «Загрузить серверное»; **нет** авто-`loadConfig` до выбора; серверное значение читается отдельным GET только для diff; ровно один явный повтор с серверным optimistic-token; gate-путь: `stickyConflict = feature`, diff/выбор тоже | Playwright: после 409 — 1 POST + 1 diff-GET, баннер с diff и двумя кнопками, без «Сохранено»; «Применить свою» → 1 POST, конфликт снят, тост успеха; «Загрузить серверное» → 0 POST, reload, конфликт снят. JS unit: gate 409 → `stickyConflict=['nostalgia']`, без авто-reload; перегенерирован `bu-conflict-1280.png` |
| **D5** | осознанный re-pin `ROUTES_SHA256_F11` (канон `tests/test_round1025_f8_registry.py` + дубль `tests/test_mca23_planned_vs_actual.py`) на фактический `5a169fd4…`; комментарий — аддитивные `state/permissions` в существующем `GET /api/config`, Δ маршрутов = 0 | `test_round1025_f8_registry` + `test_mca23` — зелёные (53 passed в наборе) |
| **D6** | `moduleEffectiveBadge`: «Включено отдельно для этого чата» (GLOBAL OFF + CHAT ON), «Выключено в этом чате» (GLOBAL ON + CHAT OFF), «Общий режим: выключен (новые чаты наследуют)»; badge в карточке и шапке (не дублирует строку состояния) | JS unit (3 кейса + отсутствие лишнего badge); Playwright D6-варианты DTO → видимый badge в шапке (`d6-global-off-chat-on.png`, `d6-global-on-chat-off.png`) |
| **D7** | GLOBAL switch карточки только при `m.toggleKey`; no-master: `Общий сервис: master-тумблера нет` / `Без тумблера: значение задаётся на странице`; «Время» — без дубля «Без тумблера» и без «управляется глобально»; чатовый tri-state в GLOBAL scope disabled с подсказкой | JS unit (template/`moduleChatScopeAvailable`); Playwright: `time` — 0 switch, 1 «Без тумблера»; `embeddings` в GLOBAL — без master-switch, chat-use tri-state виден |
| **D8** | `configErrorStatus` (403) → «Нет доступа к разделу «Модули»», кнопка «Очистить поиск» скрыта; обычный пустой поиск сохранён | JS unit; Playwright 403-стаб: текст отказа, `clear=false` |
| **D9** | причина `ready=false` доступна через `title` **и** `aria-label` строки состояния | JS unit (оба атрибута) |
| **D10** | `role=tabpanel` + `aria-label` на общем контейнере всех вкладок (`main`), дубль у «Обзора» убран | JS unit; Playwright: `main[role=tabpanel]` на `#/modules/summary/settings`; Browser Use `tabpanel=true` |

### RED и мутации

- RED на tip `44d3b6f6` (product+tests откатывались stash'ем): временный пробник
  D1–D10 → `RED: ['D1','D2a','D2b','D3a','D3b','D4a','D4b','D4c','D4d','D6','D7a','D7b','D8','D9','D10','D5']`;
  новый JS-тест падает на D1, pytest D3 — failed.
- Мутации (каждая возвращает finding и валит целевой тест):
  1) снять `can_read`-фильтр backend → `test_can_read_false_hides_state_d3` failed;
  2) вернуть горизонтальный hit-area `inset: -11px` → JS review-тест failed;
  3) вернуть авто-`loadConfig` при 409 → JS review-тест (D4) failed.

### Итоговые прогоны fix-round

- `pytest`: **386 passed** (M4A/M2/M2.1 + ASAP7/8 + `test_round1025_f8_registry` + `test_mca23` + webapp JS unit).
- JS: `mod_acl_ux_m4_review_fixes_test.js` — **57 проверок OK**; `mod_acl_ux_m4_catalog_test.js` — **207 OK**;
  полный каталог `tests/js/*.js` — падают только те же 4 предсуществующих на базе файла.
- Playwright: **rc=0, failures=0** (5 viewport; D1 touch, D2 labels, D3 denied, D4 diff/apply/load,
  D6 badges, D7 no-master, D8 403, D10 tabpanel). Карточки 162.1 px (132–164), 1280×800 — 8 в первом viewport.
- Browser Use (Chrome 156/CDP): 21/21, порядок 1…21, высоты 161 (mobile 132–161), overflow 0,
  подписи не обрезаны (`labelsBad=0`), 409 с diff и двумя кнопками, «Время» — 1 «Без тумблера».
  Скриншоты: `bu-catalog-desktop.png`, `bu-conflict-1280.png`, `bu-catalog-mobile-390/320.png`,
  `d6-global-off-chat-on.png`, `d6-global-on-chat-off.png`; отчёт — `bu-m4a-fixes-report.json`.

## 7. Targeted corrective R1–R4 (second review)

База: `a6348f8f` (D1–D10 приняты). Исправлены только R1–R4, без bump/deploy.

| ID | Исправление | Проверка |
|---|---|---|
| **R1** | badge эффективного состояния — **inline** в строке состояния (`module-effective-inline`, 10 px, короткая подпись «Отдельно для чата»/«Выключено в чате»/«Общий режим: выкл.»; полный текст — в `title`/`aria-label` и в шапке). Отдельного badge-блока в карточке нет | Playwright badge-state 1440/1280/390/320: card=**162.06**, row=**162.06** (≤164); Browser Use: card/row=**160.76**, mobile 390 — 160.76, `overflow=0`; скриншоты `bu-badge-card-1440.png`, `bu-badge-card-390.png` |
| **R2** | 409 в карточке — компактный индикатор `[data-module-conflict]` + «Разрешить» → workspace; полный diff «Ваше/На сервере» и кнопки «Применить свою»/«Загрузить серверное» — в workspace. Дубль error-строки при конфликте убран | Playwright 1440 conflict-state: card=**162.06**, row=**162.06**, compact=true, link=true, diffInCard=false, POST=1; workspace: hash=`#/modules/summary`, diff/обе кнопки доступны; Browser Use: card/row=**160.76**, `bu-conflict-card-1280.png`, `bu-conflict-1280.png` (workspace diff «Выключить/Включить») |
| **R3** | для no-master (`time`) строка состояния не рендерится — остаётся один текст контроля («Без тумблера» / «Без тумблера: значение задаётся на странице модуля») | Playwright R3: `Без тумблера` в карточке time ровно **1** и в chat-, и в global-scope |
| **R4** | workspace CHAT tri-state: реальная высота **44 px** на coarse/mobile (`.module-tristate-btn[data-workspace-chat-tristate]`), без горизонтального pseudo-перекрытия | Playwright 390: `onH=44`, `offH=44`, `overlapX=0`; Browser Use mobile 390 — 44/44, overlap 0, `tabpanel=true`; `bu-workspace-390.png` |

### RED и мутации (R1–R4)

- RED на `a6348f8f`: пробник R1–R4 → `['R1a','R1b','R1c','R2a','R2b','R3','R4']` (R2c/R2d — workspace-часть
  и CSS высоты уже существовали; карточная часть падала).
- Мутации (каждая валит целевой E2E, rc=1):
  1) badge обратно отдельным блоком → `R1 ... card=166.8`;
  2) card-конфликт высотой 48 px → `R2 ... card=194.1`;
  3) вернуть строку состояния no-master → `R3 ... chat=2, global=2`;
  4) workspace tri-state 32 px → `R4 onH=32/offH=32`.

### Итоговые прогоны (R-round)

- `pytest`: **386 passed** (тот же набор: M4A/M2/M2.1 + F8 pin + mca23 + webapp JS unit).
- JS: review — **71 проверка**, catalog — **207**; полный `tests/js/*.js` — только 4 предсуществующих на базе.
- Playwright: **rc=0, failures=0**; добавлены R1 badge heights (4 viewport), R2 conflict card/workspace,
  R3 time label count, R4 workspace 44/overlap; прежние D1–D10 потоки сохранены.
- Browser Use: badge/conflict/R4 замеры выше, скриншоты перегенерированы; отчёт `bu-m4a-r-report.json`.

## 8. Third narrow corrective D1–D2 (workspace tri-state / mobile 409)

База: `7e60e09d` (R1–R4 приняты). Исправлены только D1–D2.

| ID | Исправление | Проверка |
|---|---|---|
| **D1** | workspace CHAT-контрол: label и tri-state переносятся (`flex-wrap: wrap`; на coarse/mobile — `flex-direction: column; width:100%`), `.module-tristate` ограничен шириной и не режется `overflow:hidden`. Все три подписи — полностью | Playwright 390: group `client=338, scroll=338`, labels `118/118, 106/106, 111/111`, `onH/offH=44`, `overlapX=0`; 320: `268/268`, полные подписи, 44/0; 1440/1280: `235/235` без регрессии. Browser Use 390: `cw=sw=339`, `rightLast=364.7 < headRight=382`, все подписи полные |
| **D2** | 409 в карточке — реальная 44-px строка действия в слоте контроля («Настройка изменилась» + «Разрешить»), state-строка на это время скрыта; hit-area не обрезается родителем | Playwright 390/320: `rowH=44, btnH=44, visibleHit=true`, card/row **162.06**, POST=1, «Разрешить» → workspace diff + обе кнопки. Browser Use 390: row/btn 44, visibleHit=true, card 160.76; 1280: row/btn 44, card 160.76 |

### RED и мутации (D1–D2)

- RED на `7e60e09d` (поведенческий замер 390, product откатывался stash'ем):
  `D1: cw=185, sw=235, rightLast=413.5 > headRight=382`; `D2: rowH=16` (btn computed 44,
  но полоса 16 px — обрезана).
- GREEN: `D1: cw=sw=338, rightLast=364 < 382`; `D2: rowH=44, visibleHit=true`.
- Мутации (каждая валит целевой E2E): вернуть `nowrap` + row в медиа → `D1 390: client=214,
  scroll=235`; вернуть parent 16 px для 409-строки → `D2 390: rowH=16`.

### Итоговые прогоны (D1–D2 round)

- `pytest`: **386 passed**; JS: review **75**, catalog **207**; полный `tests/js/*.js` —
  только 4 предсуществующих на базе.
- Playwright: **rc=0, failures=0**; новые D1 width/labels (1440/1280/390/320) и D2 mobile
  hit-area/workspace (390/320), card/row и прежние потоки.
- Browser Use: перегенерированы `bu-workspace-390.png`, `bu-conflict-card-1280.png`,
  добавлены `bu-conflict-card-390.png`, `bu-conflict-390.png`; отчёт `bu-m4a-d12-report.json`.
