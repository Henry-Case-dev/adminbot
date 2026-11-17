# MOD-ACL-UX-01 — M4A W2b/W2c brief (ARCH_DECISION)

| Поле | Значение |
|---|---|
| Дата | 2026-11-17 |
| Эпик / срез | MOD-ACL-UX-01 / M4A, волны **W2b** (контент) и **W2c** (навигация/сетка/wireframe) |
| Base | `9de44231` — 2.58.211 (content `1e41afd5`), branch `release/mod-acl-w2a-2.58.211`; rollback-база `4f8d7007` (2.58.210) |
| Target | 2.58.212 |
| Статус | **ARCH_DECISION, implementation not started** |
| Строки (req_id) | W2b: `MAC-S5-TAB-01`, `MAC-S5-TAB-06`, `MAC-S5-EMPTY-01`, `MAC-AC-07` (код) + `MAC-S5-TAB-02/03/04/05/07`, `MAC-S15-14` (доказательство на выкаченном SHA); W2c: `MAC-S5-NAV-01`, `MAC-S5-LAY-01`, `MAC-S5-WF-01`; вне: `MAC-S10-16` (W3), `MAC-S2-90` (live-преflight), `MAC-M4-01` (umbrella) |
| Источники | `evidence/m4a/wave1-brief.md` §7, `evidence/m4a/w2a-brief.md`, `design-m3-2026-11-16.md` §2.4/§3.3/§4.2–§4.6/§12.2/§12.5, `m3-design-freeze.md`, `copy-inventory.md`, текущий код `9de44231` |
| Границы | Только чтение и план. Продуктовый код, тесты, `requirements-map.json`, `slice-graph.json`, `plan.md` этим документом не изменяются; ни одна строка не переводится в `VERIFIED` |

**Ключевые границы, зафиксированные явно:**

1. **Backend не меняется.** `services/module_registry.py` (поле `history_source` уже объявлено и уже в DTO), `web/api/routes.py`, `services/chat_params.py`, `services/feature_gates.py`, `services/access.py`, `services/param_catalog.py`, prompt registry — не трогаются. Новых API, таблиц, второго каталога, ACL/activity-provider нет: используются **существующие** эндпоинты.
2. **W2b-first B1 = `memory.dream.log` + `memory.nostalgia.log`** (модули «Сон» и «Ностальгия»). Это не весь W2b.
3. **W2c (NAV-01 / LAY-01 / WF-01) — отдельный релиз** после W2b: W2b меняет поведение и данные, W2c — сетку/навигацию/полировку. Смешивать нельзя: одна и та же правка шаблонов иначе дважды перебазирует визуальный эталон.
4. **Не входят:** `MAC-S10-16` (живые 403/503/stale/disabled — W3 на задеплоенном SHA), `MAC-S2-90` (заводское ON — read-only live-сверка, отдельный FINDING), `MAC-M4-01` (umbrella закрывается только после M4B+M4C), M4B («Статус»), M4C («Роли и права»).
5. **Browser Use заблокирован** на этой сессии: CDP `127.0.0.1:9222` недоступен (Chrome запущен без `--remote-debugging-port`), `browse` MCP — relay `127.0.0.1:19988` не поднят. Живая визуальная проверка этими каналами зафиксирована как **ограничение**, а не как «проверено»; выполнена только Playwright-проверка на реальных ассетах.
6. Локальные скриншоты этой проверки лежат в `%TEMP%\opencode\w2shots\*` и **не коммитятся** (временные артефакты вне репозитория).

---

## Erratum N1 (2026-11-17) — источник истории Summary

Документ остаётся историческим планом: §0–§7 не переписаны. Единственная фактическая поправка контракта:

- **LEGACY:** `oversight:summary.window` и `pipeline_type=summary.window` (H-1 §2, B3 §3, а также design-m3) — **не источник истории**. Такая метка не создаёт ни запроса, ни вкладки (fail-closed).
- **Канон B3 (выкачен 2.58.214 @ `ea9f760f`):** DTO `history_source = 'oversight:summary'` → `GET /api/oversight/runs?pipeline_type=summary&limit=20`; строки несут `pipeline_run_id`, деталь — `#/oversight?view=runs&run_id=`.
- **Причина:** компонентные события окна (`services/summary_memory.py` → `_emit_mca("SUMMARY_WINDOW_BUILD")`) пишутся без `pipeline_run_id`; `/api/oversight/runs` группирует только `pipeline_run_id IS NOT NULL` и фильтрует точный `pipeline_type`, поэтому `summary.window` не может вернуть ни одной строки. Реальные прогоны Summary идут через `services/pipeline_events.py` → `mca_trace.span_fields(run_id, pipeline_type="summary")`.
- **Доказательство:** `evidence/release-2.58.214/limitations.md` §2, `tests-2.58.214.json` `summary_source`, `evidence/m4a/deploy-2.58.214.md` (маркер `'oversight:summary.window'` = 0; `types_seen=["random.uses","summary"]`).
- `random.uses` не менялся. Поправка не создаёт новых требований, строк или гейтов.

---

## 0. Фактическая проверка UI (обязательная по политике)

Playwright на реальных ассетах `9de44231`: локальный стенд `tools/ui_mod_acl_m4_catalog_serve.py` (стабы `/api/config` строятся из **реального** `registry_for_frontend()` и `param_catalog`), 21 модуль × viewports 1440×900 и 390×844, все декларированные вкладки + bare-URL. Скриншоты (локальные, не коммитятся): `nostalgia-overview-1440.png`, `nostalgia-settings-1440.png`, `checkup-settings-1440.png`, `summary-settings-1440.png`, `nostalgia-overview-390.png`.

Измеренные факты (не пересказ):

| Факт | Значение на `9de44231` |
|---|---|
| Вкладка `history` | **отсутствует** у всех 21 модуля. `history_source` приходит в DTO (`module_registry.py` 841), но в JS только пробрасывается в карточку (`app.js` 17895) и нигде не используется |
| Набор вкладок (bare-URL) | summary 10 → `settings`; nostalgia 3 → `settings`; sleep 2 → `overview`; experience 2 → `overview`; random 2 → `settings`; factcheck 5 → `settings`; `mod_time` — 0 вкладок; `mod_initiative` — 5 |
| «Обзор» | 5 чипов осей + «нет данных» + `Проверено:` + адресные ссылки; **те же 5 чипов повторены вторым рядом** (`[data-workspace-chips]` index.html 1210 и `[data-overview-chips]` 1282) — видно и на 1440, и на 390 |
| Реальные события уже есть | sleep (`data-dream-panel`, 6 строк), factcheck (`data-factcheck-temporal`, 5 runs + detail-модалка), initiative (свои `publications`/`diagnostics`). У nostalgia/summary/random/experience на workspace-странице событий **нет**; журнал ностальгии живёт только в старой модалке `activeModule` (index.html 8189) |
| Лоадеры уже существуют | `loadDreamLog` 35116, `loadNostalgiaLog` 35151, `loadTemporalRuns` 24644 (кэш 30 с, fail-open `null`), `loadLessons` 17129, `oversight/runs` 22438 |
| Точка запуска данных | `_ensureModuleData(m)` 20278, вызывается из `applyRoute` (19493) и из модалки (20251); выполняется **только для global admin** |
| «Расширенные» | серверно: 15/21 карточек имеют ≥1 видимый параметр `progressive_level=advanced` (проверено по `param_catalog.REGISTRY` + `resolve_progressive_level`); зона уже рисуется `<details>` в трёх шаблонах, но с двумя разными подписями: «Расширенные системные (N)» и «Расширенные настройки» |
| Layout | `main` — grid `auto-fill minmax(320px,1fr)`, все блоки `col-span-full`; контент 1224 px при 1440, карточка 1192 px → одна широкая колонка; 8/12+4/12 нет нигде (`richLayout: 0`) |

Проверенные точки кода: `web/app.js` 701 (`WORKSPACE_TABS`), 756 (`WS_OVERVIEW_LIVE`), 765 (`WORKSPACE_TAB_LABELS`), ~846 (`_wsDefaultTab`), 17895, 20278, 24102 (`moduleLastEventState`), 24644, 25127 (`workspaceTabHasContent`), 35116, 35151; `web/index.html` 1210, 1277–1310, 1369, 1410, 8189; `services/module_registry.py` 833–857; `services/param_catalog.py`; `web/api/memory_agi.py` 1363/1384/1497; `web/api/oversight_router.py` 263; `web/api/routes.py` 4811.

---

## 1. Разделение остатка (16 PENDING)

| Волна | req_id | Тип работы |
|---|---|---|
| **W2b** | `MAC-S5-TAB-01`, `MAC-S5-TAB-06`, `MAC-S5-EMPTY-01`, `MAC-AC-07` | код |
| **W2b** | `MAC-S5-TAB-02/03/04/05/07`, `MAC-S15-14` | доказательство на выкаченном SHA + точечные правки (§4) |
| **W2c** | `MAC-S5-NAV-01`, `MAC-S5-LAY-01`, `MAC-S5-WF-01` | layout / IA / wireframe / полировка |
| **W3** | `MAC-S10-16` | live-матрица 403/503/stale/disabled на задеплоенном SHA |
| **вне** | `MAC-S2-90`, `MAC-M4-01` | read-only live-преflight; umbrella после M4B/M4C |

Зависимости: W2b и W2c требуют закрытого W2a (`9de44231`) — выполнено. W2c требует W2b (иначе `history`-ссылки и Обзор переделываются дважды). W3 требует выкаченного 2.58.212/W2c.

---

## 2. Замороженные контракты W2b

**H-1 (один источник данных, без нового API).** `HISTORY_SOURCES` — presentation-map по строке DTO `history_source` (закрытый набор 6):

```text
oversight:summary.window  → GET /api/oversight/runs?pipeline_type=summary.window&limit=20   rows=runs    ts=started_ts  detail=#/oversight?view=runs&run_id=
oversight:random.uses     → GET /api/oversight/runs?pipeline_type=random.uses&limit=20      rows=runs
memory.dream.log          → GET /api/memory/dream/log?limit=20                              rows=[]      ts=run_at
memory.nostalgia.log      → GET /api/memory/nostalgia/log?limit=20                          rows=[]      ts=ts
memory.lessons            → GET /api/memory/lessons?limit=50                                rows=lessons envelope{enabled,state,count}
factcheck.temporal.runs   → GET /api/factcheck/temporal/runs?limit=20                       rows=runs    detail=openTemporalDetail(run_id)
```

Неизвестная строка источника → **ни запроса, ни вкладки** (fail-closed). Новых эндпоинтов/полей/таблиц нет; все отдаваемые поля уже R17-safe.

> **LEGACY (Erratum N1):** строки `oversight:summary.window` / `pipeline_type=summary.window` в таблице H-1 выше — историческая запись плана; реализованный и выкаченный контракт B3 — `oversight:summary` → `pipeline_type=summary` (см. Erratum N1 в начале документа).

**H-2 (видимость вкладки).** `history` объявляется в `WORKSPACE_TABS` только для `mod_summary, mod_factcheck, mod_sleep, mod_nostalgia, mod_experience, mod_random`; подпись `history: 'История'` — в `WORKSPACE_TAB_LABELS`. Вкладка рендерится **только** при `status === 'ready' && rows > 0` (design §2.4). `403 / 503 / available:false / enabled:false / пусто` → вкладки нет, её роль играет компактный блок «Последние события» в «Обзоре» (`TAB-06`, `TAB-01`).

Прочтение `EMPTY-01` согласовано осознанно: «функциональной вкладки нет → не показывать» применяется к журналу без источника/без данных; вторая часть («функционал есть, но записей нет → компактное состояние») применяется к уже существующим вкладкам (`publications`, `inspector`, `testing`), не к `history`. Reviewer сверяет это как design-решение, а не как ослабление.

**H-3 (честные состояния).** Одно состояние на `scopeKey + moduleId`:
`idle | loading | ready | empty | denied | off | error`, где `denied = 403`, `off = 503 | available:false | enabled:false`, `error = сеть/парс`. `error` даёт компактную строку «История недоступна» внутри панели, но вкладку не создаёт. Никогда «0 событий» вместо 403/unknown.

**H-4 (дефолт и память не ломаются).** `history` **никогда** не является дефолтной вкладкой: `_wsDefaultTab` (~846) получает явный `continue` для `history`. `WS_OVERVIEW_LIVE` (756) **не меняется** — иначе пере-базируется приёмка W2a и возвращается двухфазный скачок таба. Пока `status ∈ {idle, loading}`, `_wsTabMemoryGet` (~24363) **не удаляет** запомненный `history` (иначе холодный старт стирал бы валидную память); удаление/подмена — только при `empty/denied/off`.

**H-5 (deep link).** `#/modules/<slug>/history` валиден, как только `history` объявлен в `m.tabs`. Пока идёт загрузка — панель с «Загружаем историю…»; при резолве в `empty/denied/off` — **однократный** переход на bare `#/modules/<slug>` (существующий путь `applyRoute` для неприменимого таба), без пустой панели и без цикла. Bare-URL в `/settings` не канонизируется (W2a К-2 сохранён).

**H-6 (Overview без дублей).** Из «Обзора» удаляется повторный ряд 5 чипов (`[data-overview-chips]`, index.html 1282); авторитетный ряд остаётся в строке управления (1210, design §3.3). Вместо него: «Сейчас: …» (2–3 факта из журнала: последняя попытка / последний прогон / пропуски), «Последние 3–5 событий», `Проверено:`, адресные ссылки. Так `TAB-01` («3–6 реальных индикаторов») выполняется фактами журнала, а не копией осей. `moduleLastEventState` (24102) для этих 6 модулей берёт **самую новую строку своего источника**, иначе поведение прежнее.

**H-7 (один фетч на источник, без дублей запросов).** Новых поллеров нет. Расширяются существующие лоадеры мета-состоянием (`dreamLog`, `nostalgiaLog`, `temporalRuns`, `lessonsData`) плюс один тонкий `loadModuleRuns(source)` для `summary/random` с кэшем 30 с (по образцу `loadTemporalRuns`). `_ensureModuleData` дополняется: `mod_experience → loadLessons()`, `mod_summary|mod_random → loadModuleRuns()`. Каталог не грузит ничего. На открытие страницы: +0 запросов там, где лоадер уже вызван; +1 у experience/summary/random.

---

## 3. W2b-first инкремент B1 (не весь W2b)

**B1 = `memory.dream.log` + `memory.nostalgia.log`** — модули **«Сон»** и **«Ностальгия»**, без oversight-ветки и без detail-drill-down.

Почему именно он: оба эндпоинта существуют и уже вызываются с этой страницы (`_ensureModuleData` → `loadDreamLog`/`loadNostalgiaLog`), ответы — плоские массивы, RBAC — global admin, гейтов доступности нет. Наименьший риск и максимум переиспользования: один новый экран (журнал), ноль новых запросов.

Точные правки B1:

| Файл | Правка |
|---|---|
| `web/app.js` | `WORKSPACE_TABS` 701 (+`'history'` у `mod_sleep` 730 и `mod_nostalgia` 731); `WORKSPACE_TAB_LABELS` 765 (+`history: 'История'`); `data()` 6639/6640 (+`historyMeta: {}`); `loadDreamLog` 35116 / `loadNostalgiaLog` 35151 — писать `historyMeta[source] = {status, at}` (403→`denied`, 503→`off`, сеть→`error`), без тоста; новые `historyStateFor(m)`, `historyRowsFor(m)`, `historyIsReady(m)`; `workspaceTabHasContent` 25127 — ветка `history`; `_wsDefaultTab` ~846 — skip `history`; `_wsTabMemoryGet` ~24363 — pending-исключение; `moduleLastEventState` 24102 — самая новая строка журнала |
| `web/index.html` | панель `data-module-history` (строки: дата · тип · статус/причина · чат; компактный клиентский фильтр по статусу; состояния loading/empty/denied/off/error); удалить `[data-overview-chips]` 1282; в «Обзор» sleep/nostalgia — «Сейчас» + до 5 событий из того же стора |
| `web/static/app.css` | `.module-history*` (строки, badge, компактный фильтр); сетку/плотность/бейджи wave 1 **не трогать** |
| `tests/js/mod_acl_ux_m4a_w2b_history_test.js` | новый файл (H-1…H-6) |
| `tests/js/mod_acl_ux_m4a_w2a_tabs_freshness_test.js` | +2 кейса: дефолт ≠ `history`; pending не чистит память |
| `tools/ui_mod_acl_m4_catalog_e2e.py` | секция W2b-B1 + стабы ответов 200/403/503/`[]` |

**Не менять в B1:** `services/module_registry.py`, `web/api/*`, `chat_params.py`, `feature_gates.py`, `access.py`, `param_catalog.py`, prompt registry, M2.1-адаптеры, схему/хранилища, `/api/modules`, ACL, `#/status`, `#/access/roles`, CSS сетки/плотности/бейджей wave 1.

**B2** — `factcheck.temporal.runs` (переиспользовать `temporalRuns` + `openTemporalDetail(run_id)`) и `memory.lessons` (`lessonsData`: `enabled/state/count` + строки урока), плюс `mod_experience → loadLessons()` в `_ensureModuleData`.
**B3** — `oversight:summary.window` и `oversight:random.uses` (`loadModuleRuns`, ссылка на `#/oversight?view=runs&run_id=`, парсер уже есть — `app.js` 21286).

> **LEGACY (Erratum N1):** `oversight:summary.window` в этой строке — историческая запись. Выкаченный B3 (2.58.214 @ `ea9f760f`) использует `oversight:summary` → `pipeline_type=summary`; `summary.window` вкладки не создаёт (fail-closed).

`MAC-S5-TAB-01`, `MAC-S5-TAB-06`, `MAC-S5-EMPTY-01`, `MAC-AC-07` закрываются **только после B3** (нужны все 6 модулей и все состояния).

---

## 4. Доказательство-строки W2b (код не требуется там, где уже работает)

- `MAC-S5-TAB-02/03/04/05`: живые поля каталога по смыслу, prompt registry (список/ревизии/редактор/история/сравнение/восстановление/права), модели с маскированными ключами и readiness, лимиты/наследование — уже отрендерены (снимки 1440). Закрываются **по одному evidence-файлу на строку на выкаченном 2.58.212**, снятыми агентами, а не по локальному стенду.
- `MAC-S5-TAB-07`: зона уже рисуется по `advancedItems(grp) > 0`; W2b добавляет (а) guard-тест «зона рендерится ⇔ есть видимый advanced-параметр, hidden не считается», (б) нормализацию двух подписей в одну (`Расширенные системные (N)`) — только если существующие тесты не привязаны к строкам (проверить перед правкой; иначе перенести в W2c polish).
- `MAC-S15-14`: код не нужен — измерено (`mod_time` 0 вкладок, registry-only 2, initiative 5). Нужен регресс-тест в e2e и evidence-файл.

---

## 5. Тесты, RED, мутации, acceptance, бюджет

**RED на `9de44231` (обязателен):** лог в `plans/features/mod-acl-ux-01/evidence/m4a/w2b/red-9de44231.txt`. Новый node-тест падает по правильным причинам (`history` нет в `WORKSPACE_TABS`, нет `historyMeta`/предиката/`moduleHistoryLast`); e2e-секция падает (нет `[data-workspace-tab="history"]`, нет `[data-module-history]`, `#/modules/nostalgia/history` → `settings`, в «Обзоре» **два** ряда чипов). Факты §0 уже наблюдались — их нужно переснять в коммитируемый артефакт.

**Node-юнит:** переходы `historyState` (`idle→loading→ready/empty/denied/off/error`); неизвестный source → 0 запросов; `workspaceTabHasContent('history')` для всех состояний; дефолт никогда не `history`; pending не чистит память; `moduleLastEventState` = max(ts) своего источника; чужая область не подставляется; `observed_at` не используется как активность.

**Playwright (расширение `tools/ui_mod_acl_m4_catalog_e2e.py`):** 1280×800 и 390×844, маршруты `#/modules/sleep|nostalgia` и `/history`: вкладка появляется при 200 с данными; отсутствует при `[]`/403/503/`available:false`; deep link при пустом возвращает на bare; клиентский фильтр сужает строки; `scrollWidth ≤ innerWidth + 1`; ровно **один** ряд `[data-workspace-chips]`; у sleep в «Обзоре» 5 событий и нет дубля строк «Последние сны».

**Browser Use:** заблокирован (см. шапку §5 «границы»). Фиксируется как ограничение визуального канала; после появления CDP — тот же стенд, 1707×932 и 390×844, скриншоты в evidence.

**Мутации (каждая должна быть убита):** M1 вкладка при пустом массиве → `EMPTY-01`; M2 вкладка при 403 → права; M3 второй ряд чипов в «Обзоре» → дубли; M4 «последнее событие» из `checked_at` → честность; M5 нет возврата при пустом deep link → e2e; M6 pending чистит память → регресс W2a; M7 `history` попал в дефолт → регресс W2a.

**Acceptance W2b (наблюдаемое):**

1. 6 модулей: вкладка «История» есть **только** при реальных строках; содержит дату, тип, статус/причину, чат и фильтр.
2. `403/503/available:false/пусто` — вкладки нет; в «Обзоре» компактный блок «Последние события» либо честная причина.
3. «Обзор»: один ряд чипов (без дубля), 3–5 событий, `Проверено:`, адресные ссылки; нет CTA «Открыть настройки модуля».
4. Deep link `.../history` не оставляет пустую панель.
5. `mod_time` без табов, registry-only 2, initiative 5 — ни один модуль не рисует пустых вкладок.
6. Новых API/таблиц/каталогов нет; `module_registry.py` и `/api/*` не изменены.

**Diff budget:** B1 ≈ `app.js` +120/−8, `index.html` +35/−6, `app.css` +25, node-тест +120, e2e +80 (~+380). Полный W2b ≈ +880 (`app.js` +260, `index.html` +120, `app.css` +40, тесты +460). Без DDL/миграций/эндпоинтов.

---

## 6. Что отложено в W2c (контракт, не реализация)

- **`MAC-S5-NAV-01`:** чип подмодуля и ссылка на владельца — `parent_id` уже в DTO (833, 17895+), UI его не использует: `Часть «Памяти»` → `#/memory/rag` (stories/experience/random), `Часть «PERMsoc»` → `#/permsoc` (character); deep links на `history` и на `run_id` (`#/oversight?view=runs&run_id=`, парсер `app.js` 21286). Критерий: Каталог → Модуль → подраздел прямым deep link, разные классы данных не смешаны.
- **`MAC-S5-LAY-01`:** контентная колонка — простые вкладки ≤1000 px, каталог не меняется; **8/12 + 4/12** — только через opt-in wrapper и **только** там, где в шаблоне уже есть два независимых sibling-блока (перед правкой Builder снимает DOM-инвентарь; один блок — не растягивать). Mobile — одна колонка, тач-цели ≥44, без горизонтального overflow; боковая панель 190–220 px сохраняется.
- **`MAC-S5-WF-01`:** композиция сложного модуля (одна шапка, без второй на 200 px, «Обзор» 3–5 событий, табы по классам) — проверка на «Диагностике»/«Прямых ответах»/«Сводках»; полировка подписей «Расширенные», визуальный diff 320–1440 существующим `tools/ui_cmv_perf_parity.py` (threshold 12 / 1.5%).

---

## 7. Риски и границы

| Риск | Смягчение |
|---|---|
| Асинхронная видимость вкладки ломает K-2/K-5 (дефолт, память, hash) | H-2/H-4/H-5 + тесты на pending и «дефолт ≠ history»; `WS_OVERVIEW_LIVE` не меняется |
| Фликер вкладки на пустом журнале | вкладка только при `ready`; панель из deep link живёт отдельно и однократно уводит на bare |
| Дубли (чипы; «Последние сны» в «Обзоре» и в «Истории») | H-6 + e2e-счётчики: один ряд чипов, один блок событий на экран |
| Двойные запросы (модалка + страница) | H-7: один лоадер на источник + мета-состояние, без второго поллера |
| Тяжёлый `oversight/runs` (`limit` 20, скан-кап 5000) | только global admin, только на странице модуля, кэш 30 с (B3) |
| R17/секреты | только уже отдаваемые whitelisted-поля; `meta`/`error` целиком не печатать |
| Визуальный регресс при удалении дубля чипов | baseline-скриншоты `9de44231` до правки + diff существующим инструментом |
| Тест-контракт вкладок (`tests/test_webapp_f5_round1025.py` 38–41) | добавление `history` в конец массивов не ломает проверяемые подстроки; `mod_media_download` не трогать |
| Browser Use/CDP недоступен | визуальная проверка фиксируется как blocked; Playwright-прогон и скриншоты обязательны, «проверено» не заявляется |

**Границы (не закрывать здесь):**

- `MAC-S10-16` — живые 403/503/stale/disabled/permissions только на выкаченном SHA (W3, агенты; не владелец).
- `MAC-S2-90` — заводское ON исправной функции: read-only live-сверка `PRODUCT_DEFAULTS`/живых значений; при OFF — отдельный FINDING по PET_PROJECT, не «выключенный флаг как способ закрыть дефект».
- `MAC-M4-01` — umbrella только после M4B и M4C.
- Backend: `module_registry.py`, `web/api/*`, `chat_params.py`, `feature_gates.py`, `access.py`, `param_catalog.py`, prompt registry, M2.1-адаптеры, storage — не меняются; новых API/эндпоинтов/таблиц/второго каталога/activity-provider нет.
- M4B («Статус»), M4C («Роли и права»), `#/access/roles` — не в этом срезе.

---

## Что этот документ не делает

- не реализует W2b/W2c и не меняет продуктовый код, тесты, `requirements-map.json`, `slice-graph.json`, `plan.md`;
- не заявляет `VERIFIED` ни по одной строке;
- не создаёт новых эпиков, гейтов, API, ACL, storage или второго каталога;
- не расширяет scope на backend, W3, `MAC-S2-90`, `MAC-M4-01`, M4B/M4C.
