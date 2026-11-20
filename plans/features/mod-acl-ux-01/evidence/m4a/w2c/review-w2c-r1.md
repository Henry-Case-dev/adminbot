# MOD-ACL-UX-01 M4A W2c - независимое ревью r1 (2026-11-20)

**Роль:** Reviewer, read-only по продукту/тестам/карте. Продуктовые файлы, тесты, `requirements-map.json`, `progress_scope.json`, `workflow_state.md` не изменялись; коммитов и деплоя нет. В candidate-worktree после прогонов восстановлен исходный `git status` (удалены только созданные прогоном untracked shots, возвращены перезаписанные e2e-скриншоты).

## Объект ревью

- Candidate: `release/mod-acl-w2c-2.58.221` @ `1d1c234247d99a9813213a6cd49513b4603b1963` (2026-11-20 12:03 +12:00).
- Base / rollback: `d03027b1bc3811a0614c5a2e38342eb9e77c4ea5` - 2.58.220 (content `8e05e9a4`, schema 48, DDL 0).
- Contract: `evidence/readiness-2026-11-20.md` sha256 `7f65bdc1...294f`; `w2b-brief.md` section 6 sha256 `34cbe348...d155`; `design-m3-2026-11-16.md` section 3.1/3.3/4.1-4.6/8/11.2 sha256 `91d60e5b...1692`.
- Строки: `MAC-S5-NAV-01`, `MAC-S5-LAY-01`, `MAC-S5-WF-01` (live_required=true, live_when=preprod).
- Write scope кандидата: `web/app.js`, `web/index.html`, `web/static/app.css` + tests/tools/evidence; backend/API/DDL/flags/prompts/storage не тронуты.

## 1. Вердикт

**Needs Fixes.** Три in-scope пункта ниже. NAV-01 и WF-01 по существу выполнены и подтверждены; LAY-01 не выполнен в части touch на мобильном каталоге (F2) и в полосе 1024-1199 (F3); кроме того, кандидат ломает два существующих JS-юнита, чего нет в заявленном evidence (F1). После исправления F1-F3 нужен точечный re-review изменённых швов и повторный прогон затронутых проверок, не полный аудит.

## 2. Findings

### R1-F1 - блокирующий (IN_SCOPE): кандидат ломает 2 существующих JS-юнита; evidence-набор их не покрывает

**Воспроизведение (candidate):**

    node tests/js/round1025_f7_permsoc_local_test.js
      TypeError: self.submoduleOwnedGroups is not a function
      at Object._permsocOwnerGroups (web/app.js:30347:26)
    node tests/js/routing_test.js
      тот же TypeError (routing_test.js:1420)

На base `d03027b1` оба файла: `F7-PERMSOC-LOCAL-UNIT-OK` / `JS-UNIT-OK`, exit 0.

**Bounded baseline-diff (весь `tests/js`, 123 файла base / 124 candidate):**

- base: 4 падения - `asap6_wave2_ux_tabs_test.js`, `evol_cog_scene_test.js`, `round1025_ia_routing_test.js`, `ur_ui_settings_test.js` (pre-existing).
- candidate: те же 4 + `round1025_f7_permsoc_local_test.js`, `routing_test.js` -> **+2 candidate-caused**.

**Python-collected:** `pytest tests/test_webapp_js_unit.py` - 2 failed / 45 passed; новые:
`test_js_unit_routing_and_scope_guard`, `test_js_unit_round1025_f7_permsoc_local`.
Широкий UI-набор (`test_webapp_*.py` + 3 mod-acl python): candidate **36 failed / 1471 passed**, base **34 failed / 1473 passed**; разница ровно эти 2, остальные 34 идентичны base, включая заявленные 6 (`nav_disclosure` 2, `round1020_ui` 3, `f5_round1025` 1). То есть формулировка "те же 6 падают на base" верна только для набора, где нет `test_webapp_js_unit.py`; фактический affected-набор был уже, чем заявление.

**Ожидаемо:** существующий набор зелёный (кроме baseline), новый вызов не ломает изолированные контексты тестов.
**Фактически:** `_permsocOwnerGroups` безусловно вызывает `self.submoduleOwnedGroups(...)`; тесты вызывают метод с частичным ctx.
**Продукт:** в реальном приложении `self` - полный компонент, runtime-путь PERMsoc работает (e2e/390 подтверждены); дефект - хрупкая связка + красный обязательный тест-гейт.

**Минимальное исправление (на выбор):**

1. Предпочтительно - защитный вызов в `web/app.js` в стиле уже существующих guard'ов файла (`typeof self._wsResetHistoryFilter === 'function'` и т.п.):
   `var owned = (typeof self.submoduleOwnedGroups === 'function') ? self.submoduleOwnedGroups('persona') : {};`
   (по той же схеме проверить `_memoryGroups`/`memorySubgroupChips`, если решено закрыть класс проблемы целиком);
2. либо добавить метод в частичные ctx обоих тестов.

После - заново прогнать оба файла, `test_webapp_js_unit.py` и весь `tests/js`; приложить фактические логи.

### R1-F2 - блокирующий (IN_SCOPE, LAY-01): новый parent-чип в каталоге 15-16 px на mobile/tablet, touch < 44

**Воспроизведение:** `#/modules`, 390x844, candidate.

- Playwright (Chromium): `.module-catalog [data-module-parent]` height **16 px**, width 86-92.
- Browser Use (реальный Brave, 390): height **15 px** у всех 4 чипов.
- Новый контрол `.module-parent-chip` (CSS: font 10 px, padding 1 px 6 px). Touch-правило кандидата применяется только к `main.workspace-surface ...`; каталог класса `workspace-surface` не имеет, поэтому чип не увеличивается. В DOM чип - ссылка в footer карточки; кликабельное тело карточки (`openModuleWorkspace`) находится непосредственно выше, поэтому мелкая цель повышает риск случайного открытия модуля вместо перехода к родителю.

**Почему e2e это не поймал:** PROBE измеряет только `main.workspace-surface` (module pages); заявление "touch 0 нарушений" верно ровно для этого среза, но не для каталога, где живёт новый чип. Acceptance LAY-01 требует touch >=44 для tablet/mobile, а каталог - основная поверхность TMA.

**Ожидаемо:** интерактивный чип (и его tap-area) >=44x44 на coarse/mobile.
**Фактически:** 15-16 px.
**Исправление:** включить `.module-catalog .module-parent-chip` в `@media (max-width:1199px), (pointer:coarse)` с `min-height:44px` (inline-flex + выравнивание) либо сделать чип полноценным 44-px контролом; добавить чип каталога в touch-PROBE и assertion для 390/320/768.

### R1-F3 - in-scope (LAY-01/design section 8): 8/12+4/12 остаётся двухколоночным в 1024-1199, контракт требует одну колонку

**Воспроизведение:** `#/modules/direct/models` (Playwright probe + Brave):

- 1024x768: main **636** / side **310**, `mainTop == sideTop == 421` (две колонки);
- 1152x800: 741 / 363, одна линия;
- 1199x900: 773 / 378, одна линия;
- 1023 и ниже, а также 768/390/320 - одна колонка (корректно).

Design section 8: "768-1199 ... контент в одну колонку"; кандидат схлопывает только `max-width: 1023px`. E2e проверяет 768 и >=1280, поэтому полоса 1024-1199 не покрыта. Визуально на 1024 side-колонка ~310 px с длинным переносом текста (локальный снимок ревьюера `bu-direct-1024.png`, не коммитится; воспроизводится probe'ом).

**Ожидаемо:** одна колонка на всей полосе 768-1199.
**Фактически:** две колонки 1024-1199.
**Исправление:** порог `max-width: 1199px` для схлопывания split (согласовать с touch-порогом), добавить 1024/1152/1199 в e2e.

## 3. Покрытие acceptance-строк

| Строка | Статус в этом ревью | Что проверено |
|---|---|---|
| `MAC-S5-NAV-01` | **Выполнено по поведению** (при исправлении F1-F3 не меняется) | 4 parent-чипа (stories/experience/random/character) с точными href `#/memory/rag`/`#/permsoc` в каталоге и шапке; клик по чипу карточки уводит на родительскую поверхность и не открывает модуль; на `#/memory/rag` 3 ссылки "Настраивается в ...", на `#/permsoc` - "Характер"; клик по owner-ссылке открывает `#/modules/stories` (H1 "Истории и эпизоды", `data-module=mod_stories`); группы подмодулей (flags_stories/memory_experience/memory_random) отсутствуют на "Памяти" как поля и присутствуют на страницах владельцев (5/12/21 ключей в фикстуре), `flags_character` - на странице "Характера"; deep links "Обзора" - реальные `<a href="#/modules/<slug>/<tab>">`, клик `history` и reload сохраняют вкладку; оставлен живой блок "Опыт и уроки" (MCA-16, без cfg-полей) - второй формы настроек нет. |
| `MAC-S5-LAY-01` | **Не выполнено** (F2, F3) | Sidebar 216 (190-220) на >=1200; complex/infrastructure: 1432 px при 1680, 1440 при 1920, 1192 при 1440, 1032 при 1280; small/maintenance: 1000 при 1280/1440/1680/1920, 992 при 1024; split только на `mod_direct/models`, 2 sibling-блока, пропорции 2.03-2.05 на desktop, стек <=768; горизонтального overflow нет на 320/390/768/1024/1152/1199/1200/1280/1440/1680/1920; touch в workspace >=44 (0 нарушений на 390/768/1024/1152/1199), но каталог-чип 15-16 px (F2); 1024-1199 две колонки (F3). |
| `MAC-S5-WF-01` | **Выполнено по поведению** | Одна шапка/один H1 на summary/nostalgia/direct/embeddings/time; классы `complex/small/infrastructure/maintenance` в DOM и `data-workspace-class`; "Обзор" - 5 реальных событий на всех 6 viewport (stub-источник oversight); единая подпись "Расширенные системные (N)", старой подписи в шаблоне нет; layout измерен реальными rect'ами, декоративного эскиза нет. |

## 4. Выполненные проверки

| Проверка | Результат |
|---|---|
| 7 node-файлов (M3 routes, M4 catalog, module params, review fixes, W2a, W2b, W2c) | все exit 0; 235/207/64/75/141/356/**82** проверок - совпадает с заявленным |
| `tools/ui_mod_acl_m4a_w2c_e2e.py` (повторно, независимо) | `viewports=6 failures=0`; 21 карточка; колонки 4/4/3/2/1/1; headW 1432/1192/1032/736/374/304; overviewRows=5 везде; split 949/467, 789/387, 683/333 и стек <=768 |
| `tools/ui_mod_acl_m4_catalog_e2e.py` | `M4A-CATALOG-E2E OK - failures=0` (W2a/W2b сценарии) |
| RED на base | подтверждён по `red-node-d03027b1b.txt`: на base новый тест падает (`moduleParentInfo` отсутствует); мой прогон воспроизводит |
| Широкий JS-sweep (все `tests/js/*_test.js`) | base 4 падения, candidate 6 - **+2** (R1-F1) |
| Широкий Python UI-набор | base 34F/1473P, candidate 36F/1471P - **+2** (R1-F1); заявленные 6 - base-identical |
| `ui_cmv_perf_parity.py` (surfaces-base vs surfaces-cand) | 12 пар, 9 fail; **catalog-1440 0.318 % ok**, catalog-390 0.000 % ok, **summary-1440 0.000 % ok**; остальные diff'ы (4.9-31.9 %) - заявленные W2c-поверхности; воспроизведено |
| `ui_cmv_perf_parity.py` (base vs base2, cognition scenes) | 6/8 fail, diff до 17.9 % - сцена нестабильна; candidate cmv `fails=6` неотличим от шума |
| Мутация (temp-копия, продукт не тронут) | pristine 82 checks exit 0; `span 4 -> span 5` -> exit 1; удаление parent-чипа из шапки -> exit 1 |
| Scope-diff | 23 файла: 3 product + 2 label-правки тестов + новый тест + tool + evidence; нет `services/`, `web/api/`, DDL, flags, prompts, storage; `APP_VERSION` не менялся |
| Browser Use (реальный Brave, локальный сервер candidate) | 1680: 21 карточка/4 колонки, чипы 15 px; "Память" - 3 owner-ссылки, 0 запрещённых ключей; "Опыт" - чип `#/memory/rag`, 1 head/1 H1, small 1000; direct - complex, split 955/469; 390: 1 колонка, чипы 15 px, workspace touch 0 нарушений, split стек; 1024: split 636/310 (F3); клик owner-ссылки -> `#/modules/stories`; PERMsoc - ссылка "Характер", 0 character-ключей; страницы без overflow |

## 5. Visual / overflow / touch - что именно наблюдалось

- Скриншоты candidate (`evidence/m4a/w2c/shots/*`, run-artifact 6 viewport) и мои повторные: каталог 4 колонки, чипы в footer, шапки модулей, owner-строки, split, малая колонка, инфраструктура, policy "Время".
- Sidebar 216 на desktop; на 768-1199 - drawer (sidebar в потоке 0), контент одна колонка для малых, но split остаётся 2-колоночным в 1024-1199 (F3).
- Overflow: `document.scrollWidth <= viewport`, `main.scrollWidth <= clientWidth + 1` на всех проверенных ширинах; на 1024 document 1009 < 1024 (без горизонтального скролла).
- Touch: workspace-контролы (anchors, кнопки, tabs, summary, select, inputs) >=44 на <=1199 - 0 нарушений; **каталог-чип 15-16 px** - F2.
- Одна шапка и один H1 подтверждены на всех классах, включая policy `#/modules/time`.
- Цвет не единственный сигнал: чипы состояний несут иконку+текст (наследие M4A, не изменено); новый parent-чип - текст+иконка.

## 6. Backlog (не блокирует W2c)

1. **B-1 (pre-existing).** Topbar на module route показывает "Статус / <Модуль>" ("Статус / Сводки чатов"), тогда как design section 3.3/10 #10 требует "Модули / <Название>". Есть и на base (run-artifact `surfaces-base/base-summary-1440.png`), W2c его не менял - отдельный backlog-пункт, не расширение W2c.
2. **B-2 (pre-existing).** Каталог на 1152-1199 даёт 3 колонки (design section 4.1: 768-1199 - 2); каталог не изменён (parity 0.318 % только чипы), вне W2c.
3. **B-3 (tooling).** `tools/ui_mod_acl_m4_catalog_serve.py` отдаёт пустой `/api/oversight/runs` для summary: в Browser Use "Обзор" показывает 0 событий, хотя Playwright-route с `SUMMARY_RUNS` - 5. Это разница стенда, не продукта; "5 событий" подтверждено Playwright, но Browser Use этого не показывает - не заявлять обратное.

## 7. Остаточные ограничения (честно)

- E2E - локальный http-сервер + стабы `/api/*`, не production backend, не реальный Telegram/TMA initData на устройстве. Live/TMA-поведение не проверялось и не заявляется.
- `ui_cmv_perf_parity.py` нестабилен на cognition-сценах (base-vs-base 6/8 fail до 17.9 %); стабильны и проходят только catalog-1440, catalog-390, summary-1440; остальные diff'ы относятся к заявленным изменениям, но инструментом не доказуемы как "только они".
- 6 baseline Python-падений и 4 baseline JS-падения не исправлялись (вне W2c); 34 baseline-падения широкого UI-набора - состояние base, не кандидата.
- Проверка "открыть в новой вкладке" подтверждена наличием реального `href`; фактическое поведение новой вкладки в TMA не воспроизводилось.
- Никакого deployed-SHA, production или VERIFIED: строки остаются PENDING/REVIEW до binding после выката точного SHA.

## 8. Что это ревью не делает

Не меняет продукт/тесты/карту/`progress_scope`/`workflow_state`, не коммитит, не деплоит, не заявляет VERIFIED, не закрывает S1-S7 и не назначает owner QA. PM привязывает строки только после исправлений и повторного ревью; binding на deployed SHA - после фактического выката 2.58.221.
