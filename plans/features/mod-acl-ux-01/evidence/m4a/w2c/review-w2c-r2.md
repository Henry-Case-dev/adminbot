# MOD-ACL-UX-01 M4A W2c - повторный targeted-ревью r2 (2026-11-20)

**Роль:** Reviewer, read-only по продукту/тестам/картам. Артефакт ревью - этот файл; коммитов, деплоя, bump версии, правок `plans/requirements-map.json`, `plans/progress_scope.json`, `plans/workflow_state.md` не было. Проверки выполнялись в существующем candidate-worktree; продуктовые файлы не изменялись. Одноразовый mutation-worktree создан и удалён; временные скриншоты/JSON - в закрытом run-артефакте.

## Объект ревью

- Candidate: `release/mod-acl-w2c-2.58.221` @ `67ef30cd120163132a2f2e894a0fe474bba9623d` (2026-11-20 12:55 +12:00).
- Parent: `1d1c234247d99a9813213a6cd49513b4603b1963` (review r1).
- Base / rollback: `d03027b1bc3811a0614c5a2e38342eb9e77c4ea5` - 2.58.220; merge-base с tip = `d03027b1`.
- Дельта: `1d1c234..67ef30cd`, 3 коммита (`2978a605f` fix, `40ffec595` evidence, `67ef30cd1` docs).
- Контракт: `readiness-2026-11-20.md`, `w2b-brief.md` section 6, `design-m3-2026-11-16.md` sections 3.1/3.3/4.1-4.6/8/11.2 (те же sha256, что в r1).
- Требования: `MAC-S5-NAV-01`, `MAC-S5-LAY-01`, `MAC-S5-WF-01`.

## 1. Delta и границы

`git diff --name-status 1d1c234 67ef30cd` - 19 файлов:

- продукт: `web/app.js` (+3 type-guard, -3 безусловных вызова), `web/index.html` (обёртка label чипа), `web/static/app.css` (F2 touch-правило, F3 порог 1199);
- тест/инструмент: `tests/js/mod_acl_ux_m4a_w2c_navigation_layout_test.js` (порог 1199 + одно assertion 44 px), `tools/ui_mod_acl_m4a_w2c_e2e.py` (замер `h` чипа + split-прогон 1024/1152/1199/1200/1680);
- evidence: README, broad-js base/candidate, e2e summary/json, node/python summaries, regression summary, 5 скриншотов, parity JSON.

`services/`, `config/settings.py`, `web/api/`, DDL, flags, prompts, storage - не тронуты. `APP_VERSION = "2.58.220"` в base и tip (bump - задача PM при сборке 2.58.221). Нового UI-контракта нет: DOM-обёртка label - реализационная деталь, href/title/семантика чипа и owner-ссылки прежние. Синтаксис: `node --check web/app.js` = 0, `py_compile` инструмента = 0.

## 2. Findings

### R1-F1 - CLOSED

- Candidate: `node tests/js/round1025_f7_permsoc_local_test.js` -> `F7-PERMSOC-LOCAL-UNIT-OK`, exit 0; `node tests/js/routing_test.js` -> `JS-UNIT-OK`, exit 0.
- Все три вызова `submoduleOwnedGroups` защищены `typeof ... === 'function'` (app.js:8832, 30216, 30352); определение на месте (25067). Guard - no-op в реальном runtime, восстанавливает урезанные unit-контексты.
- **Мутация:** удалены три guard'а -> f7 exit 1 (`TypeError: ... is not a function`, `_permsocOwnerGroups`, app.js:30350), routing exit 1 (routing_test.js:1420). После восстановления - 0. Тест дискриминирующий, не тавтология: `routing_test.js` проверяет состав owner-групп (kostik/limits), а не наличие guard'а.

### R1-F2 - CLOSED

- Правка: `.module-catalog .module-parent-chip { min-height:44px; padding-block:14px; margin-block:-14px }` в `@media (max-width:1199px), (pointer:coarse)`; визуальная пилюля перенесена на внутренний `.module-parent-chip__label` (16 px).
- Playwright (Chromium): чипы `[44,44,44,44]` на 768/390/320, `[16,16,16,16]` на 1680/1440/1280/1200; высоты карточек `[132,146,162]` на mobile/tablet - **идентичны pre-fix e2e** (`git show 1d1c234:.../e2e-w2c.json`), desktop 162; overflow 0.
- Независимый geometry/hit-probe (Chromium, 768/390/320): anchor ровно 44.0, label 16, footer 26, card 161/162; box выступает на 14 px прозрачного padding; пересечений с интерактивными элементами нет; 3 px выше чипа - `.module-state-value` (не интерактивен), 3 px ниже - `.module-list`; все три точки (top+2/center/bottom-2) попадают в anchor.
- Browser Use (реальный Brave): 390/320/768 - чипы 44, card 161, footer 26, `scrollWidth == viewport`; на 320 anchor 385.19-429.19 внутри card 269.09-429.85, `overflow: visible` (не клипается). **Реальный tap в прозрачный padding** ведёт на `#/memory/rag` (stories) и `#/permsoc` (character).
- **Мутация:** удалено F2-правило -> node assertion `6: parent-чип каталога - touch-цель 44 px` падает; e2e - 3 fail `[16,16,16,16]` на 768/390/320. После восстановления - 0.

### R1-F3 - CLOSED

- Правка: порог схлопывания `.workspace-split` `1023px -> 1199px`.
- Playwright: 1024 - 992/992, tops 467/649; 1152 - 1120/1120, 440/622; 1199 - 1167/1167, 440/622 (одна колонка, side ниже main); 1200 - 629/307, tops 390/390; 1680 - 949/467, 363/363; 768/390/320 - 736/374/304 обе колонки на всю ширину, side ниже. Overflow 0.
- Browser Use (Brave): 1024 - 977/977, tops 421/602, doc 1024; 1200 - 619/302, tops 389/389, sidebar 216, doc 1185. Визуально: 1024 main -> "L1 Planner - сводка" ниже; 1200 две колонки, читаемо.
- **Мутация:** `1199 -> 1023` -> node assertion `6: на tablet/compact (768-1199) 8/4 схлопывается` падает; e2e - 12 fail, на 1024/1152/1199 воспроизведена ровно геометрия R1 (656/320 top 467; 741/363; 773/378). После восстановления - 0.

**Новых IN_SCOPE / CRITICAL_OUT_OF_SCOPE findings нет.**

## 3. Выполненные проверки (независимо, candidate tip)

| Проверка | Результат |
|---|---|
| Broad JS sweep (`node tests/js/*_test.js`) | candidate **124 файла / 4 fail**, base d03027b1 **123 / 4**; те же 4: `asap6_wave2_ux_tabs`, `evol_cog_scene`, `round1025_ia_routing`, `ur_ui_settings`. Новых нет; +1 файл - добавленный W2c-тест. |
| W2c node-тест | `OK ... 83 checks`, exit 0 (было 82 + 1 F2-assertion). |
| `tests/test_webapp_js_unit.py` | 47 passed, 0 failed. |
| Полный webapp-suite (67 файлов: `test_webapp_*.py` + 3 mod-acl) | base **34 failed / 1473 passed**; candidate **34 / 1473**, наборы падений совпадают (`lastfailed` diff пуст). 6 "известных" падений (nav_disclosure 2, round1020_ui 3, f5_round1025 1) присутствуют в обоих. |
| W2c Playwright (6 viewport) | `viewports=6 failures=0`: 21 карточка, 4/3/2/1/1 колонок, chips 16/16/16/44/44/44, cardH `[132,146,162]`, sidebar 216, split 2:1, touch 0 нарушений, overflow 0, pageerror 0. |
| M4A catalog e2e | `M4A-CATALOG-E2E OK / failures=0` (W2a/W2b регрессия). |
| Parity surfaces (re-run `ui_cmv_perf_parity.py` на записанных base/cand) | catalog-1440 **0.3184 % ok**, catalog-390 **0.000 % ok**, summary-1440 **0.000 % ok**; fails=9 на затронутых W2c поверхностях - ожидаемо. |
| Scope | backend/API/DDL/flags/prompts/storage - 0; `APP_VERSION` не менялся. |

## 4. Визуальная проверка (Browser Use, реальный Brave; локальный сервер + TMA stub)

- 390, 320, 768 - каталог "Память": 4 чипа 44 px, пилюля 16 px читаема, footer-строка (чип + "Проверено" + "Открыть") не ломается, обрезки/overflow нет; на 320 "Проверено: 17.11.202..." усекается с ellipsis (pre-existing, у элемента есть `title`; не вызвано R2).
- 1024, 1200 - `#/modules/direct/models`: одна колонка / две колонки соответственно, блоки не пересекаются, боковая колонка читаема, stale/противоречивых значений не добавлено.
- Pattern preservation: чип остаётся компактной пилюлей, owner-ссылки/иерархия не передизайнены; цвет не единственный сигнал (текст "Часть Памяти"/"PERMsoc").
- Visual neighborhood: B-1 r1 (topbar "Статус / <страница>" на module-route) воспроизводится и в R2, но это pre-existing backlog, не R2. B-2 (каталог 3 колонки на 1152-1199) и B-3 (serve stub oversight) остаются backlog без изменений.

## 5. Остаточные ограничения

- Browser Use и Playwright работают на локальном http-сервере с TMA stub, без production backend и реального Telegram initData. Live/TMA-поведение не проверялось и не заявляется.
- Parity-скриншоты `surfaces-base`/`surfaces-cand` сняты до R2 (11:49); мой re-run подтверждает записанные 0.3184/0.000/0.000, но не является новым снимком R2. Для целевых поверхностей R2 пиксельно-нейтрален (видимая пилюля 16 px не менялась; F3 - только split 1024-1199), поэтому метрика применима; повторная генерация снимков не выполнялась.
- Точный набор "218 passed / 6 failed" из evidence не воспроизведён как уникальная комбинация файлов; вместо него прогнан superset (67 файлов), где base и candidate дают одинаковые 34F/1473P и одинаковый набор падений - это строже, чем заявленное "6 baseline-identical".
- Высота чипа на 1199 отдельно не мерилась; 768/390/320 (44) и 1200 (16) измерены, а split на 1199 доказывает срабатывание того же media-блока, в котором лежит F2-правило.
- 4 pre-existing JS-падения и 34 pre-existing Python-падения не исправлялись (вне W2c); 6 из них - известный baseline.

## 6. Backlog (не блокирует W2c)

- **B-1 (pre-existing):** topbar/breadcrumb "Статус / <страница>" на module-route (design section 3.3/10 #10 - "Модули / <раздел>"). Воспроизведено в Brave на 1024/1200; в base тоже.
- **B-2 (pre-existing):** каталог на 1152-1199 - 3 колонки (design section 4.1: 768-1199 - 2). R2 не менял; parity-диф 0.318 % только чипы.
- **B-3 (tooling):** `ui_mod_acl_m4_catalog_serve.py` отдаёт пустой `/api/oversight/runs` для summary (Browser Use видел 0 строк, Playwright-route - 5). Вне продукта, не блокер.
- **Процедурное:** прогон webapp-suite в candidate-worktree перегенерирует tracked evidence `plans/features/evol/audit/evidence/*`; я восстановил их к HEAD, worktree чист. При сборке 2.58.221 не включать такие тестовые артефакты.

## 7. Вердикт

**Approved for release preparation.**

F1, F2, F3 закрыты фактическими проверками и тремя независимыми мутациями; новых блокирующих дефектов нет. PM может биндить W2c-строки и собирать 2.58.221; далее - delta review/deploy по штатному процессу.

Это **не** VERIFIED, не подтверждение live-TMA и не разрешение пропустить delta review/деплой. `APP_VERSION` не поднят; схема/DDL/флаги/промпты не менялись.
