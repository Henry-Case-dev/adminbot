# MOD-ACL-UX-01 — W2c/W3 readiness (2026-11-20)

**Роль:** PM, read-only. **Продукт/тесты/SSH не затрагивались; строки карты, `progress_scope` и `plans/workflow_state.md` не менялись.**
**Вопрос:** следующий bounded implementation после self-diag CL-02 (delivery PASS, 40 RFL deferred) и 2.58.220.

## 1. Фактическое состояние

| Объект | Значение |
|---|---|
| Map | `plans/features/mod-acl-ux-01/requirements-map.json`, sha256 `a157bda9eca326f983a898ffa3630c78ad9bb28407ca8fce5942a607261d578f` |
| Map candidate/deployed | `ea9f760f398a5859c5e8b981c1710b1c8bf9e787` / **2.58.214**; к 2.58.220 карта **не** перепривязана |
| Current production | **2.58.220 @ `d03027b1bc3811a0614c5a2e38342eb9e77c4ea5`** (content `8e05e9a4`, schema 48, DDL 0; `plans/workflow_state.md`) |
| Queue entry | `mod-acl-ux-01`, queue **8**, P0, `execution_state=active`, `blocked_by=[]` |
| Required rows | **288 records / 288 unique**: **86 VERIFIED / 18 REVIEW / 7 READY_FOR_LIVE / 177 PENDING** |
| M4A | 35 rows: **21 VERIFIED / 2 READY_FOR_LIVE / 12 PENDING** |
| M3 design | 18 REVIEW / 2 PENDING (`MAC-S5-281`, `MAC-AC-09`); design freeze принят, M4A уже идёт на REVIEW-дизайне |
| M2.1 | 5 READY_FOR_LIVE (2.58.209); M4A-предшественник закрыт по коду |
| M4B / M4C | 41 / 28 PENDING; зависят от M4A; не начаты |
| M5A | 9 VERIFIED / 15 PENDING; код corrective уже в deployed `bca18c1e` (2.58.205), остаток — Reviewer/evidence, не новый Builder-срез |
| M1 | 10 VERIFIED / 14 PENDING; false-403 predicate уже в `bca18c1e`; остаток — ACL-аудит/evidence, не W2c |
| `plan.md` §7 | «Следующий инженерный шаг эпика — M4A»; M5A/M5L выкачены, новых правок продукта не требуют |

**Что уже реализовано в production:** каталог 21 карточки, 5 групп, `catalog_order`; grid 4/3/2/1 и content-column `max-width:1440`; sidebar 216 px (в диапазоне 190–220); W2a (tab memory/default, keyboard, freshness); W2b B1/B2/B3 (6 источников истории, state machine, deep link на history/run_id, Overview без дублей). W2a/W2b — предки 2.58.220.

**Что осталось в M4A (12 PENDING):**

- **W2c:** `MAC-S5-NAV-01`, `MAC-S5-LAY-01`, `MAC-S5-WF-01` — 3 PENDING, **0 evidence**.
- **W2b evidence-only:** `MAC-S5-TAB-02/03/04/05/07`, `MAC-S15-14` — 6 PENDING, код уже отрисован; нужен evidence-файл на выкаченном SHA, для TAB-07 — guard/label, для S15-14 — регресс-тест.
- **W3:** `MAC-S10-16` — 1 PENDING (live-матрица 403/503/stale/disabled); `MAC-S2-84` — READY_FOR_LIVE (реальная non-editor роль).
- **Вне волн:** `MAC-S2-90` — read-only live-сверка заводского ON; `MAC-M4-01` — umbrella после M4B+M4C.

## 2. W2c — единственный следующий implementation-срез

**Строки:** `MAC-S5-NAV-01`, `MAC-S5-LAY-01`, `MAC-S5-WF-01` (M4A, `live_required=true`, `live_when=preprod`, сейчас PENDING, evidence 0).

**Контракт уже заморожен:** `evidence/m4a/w2b-brief.md` §6 (sha256 `34cbe348ac1ba5a637a7df0b9c270168023af4fb62c66fc49784f83f7dc4d155`) + `design-m3-2026-11-16.md` §3.1/§3.3/§4.1–§4.6/§8/§11.2 (sha256 `91d60e5b1bacebc389d52b9069d78127c26728d9fe133c9c09d5ab57ee181692`). Новый Architect-контракт не нужен.

### 2.1. Пользовательское поведение

1. **NAV-01.** Каталог → модуль → подраздел прямым deep link. Подмодульный чип и ссылка на владельца по фактическому `parent_id`: `Часть «Памяти»` (stories/experience/random) → `#/memory/rag`; `Часть «PERMsoc»` (character) → `#/permsoc`. Deep links на history и `#/oversight?view=runs&run_id=` сохраняются; пустой/неприменимый tab уводит на первый содержательный, не на пустую панель. Разные смысловые классы данных не смешиваются.
2. **LAY-01.** Контентная колонка простых вкладок ≤1000 px; каталог не меняется. `8/12 + 4/12` — только через opt-in wrapper и только там, где в шаблоне уже есть **два независимых sibling-блока**; перед правкой Builder снимает DOM-инвентарь, один блок не растягивает. Mobile — одна колонка, touch ≥44, без горизонтального overflow; sidebar 190–220 сохраняется; тёмный glass-стиль не заменяется.
3. **WF-01.** Композиция сложного модуля (одна шапка, без второй на 200 px, «Обзор» 3–5 событий, вкладки по классам) проверяется на «Диагностике»/«Прямых ответах»/«Сводках»; полировка подписей «Расширенные»; визуальный diff 320–1440 существующим `tools/ui_cmv_perf_parity.py` (threshold 12 / 1.5%).

**Точные acceptance-строки карты:**

| Строка | Acceptance (verbatim) |
|---|---|
| `MAC-S5-NAV-01` | «Навигация Каталог → Модуль → подраздел с прямым deep link; разные смысловые классы данных не смешаны на одном полотне.» |
| `MAC-S5-LAY-01` | «Desktop: панель 190–220 px, рабочая область 1360–1440 px, колонки 8/12 и 4/12, простые вкладки 900–1000 px; tablet и mobile раскладка, touch targets ≥44 px, тёмный стеклянный стиль сохранён.» |
| `MAC-S5-WF-01` | «Каталог и три класса модулей (сложный, малый, инфраструктурный) реализованы по нормативным wireframes с реальными пропорциями, а не декоративным эскизом.» |

### 2.2. Write scope

- `web/app.js`, `web/index.html`, `web/static/app.css`.
- Тесты: новый `tests/js/mod_acl_ux_m4a_w2c_navigation_layout_test.js` (или эквивалент) + точечное расширение `tests/js/mod_acl_ux_m3_module_routes_test.js`, `tests/js/mod_acl_ux_m4_catalog_test.js`, `tests/js/mod_acl_ux_m4a_w2a_tabs_freshness_test.js`.
- E2E: расширение `tools/ui_mod_acl_m4_catalog_e2e.py` (5 viewport) либо отдельный `tools/ui_mod_acl_m4a_w2c_e2e.py`; `tools/ui_cmv_perf_parity.py` — использовать, не переписывать.
- Evidence: `plans/features/mod-acl-ux-01/evidence/m4a/w2c/**`.
- **Не трогать:** `services/module_registry.py`, `web/api/*`, `services/chat_params.py`, `services/feature_gates.py`, `services/access.py`, `services/param_catalog.py`, prompt registry, M2.1-адаптеры, storage, `plans/workflow_state.md`.

### 2.3. Тесты и acceptance

- **RED на базе `d03027b1`** до правки: отсутствуют/неверны parent-чип и owner-link, deep link на parent surface, content ≤1000, 8/12+4/12 только для двух sibling; фиксируется лог.
- **Node/JS:** parent-маппинг (stories/experience/random→`#/memory/rag`, character→`#/permsoc`), deep links и fallback, tab memory по scope+module, content-класс, 8+4 только при двух блоках, simple-tab ≤1000, отсутствие пустых вкладок; существующие W2a/W2b assertions остаются зелёными.
- **Playwright:** 1440/1280/768/390/320; NAV/LAY/WF; `scrollWidth ≤ innerWidth + 1`; touch ≥44; 21 карточка и 4/3/2/1; deep link/чип; сложный/малый/инфраструктурный wireframe; скриншоты в evidence.
- **Visual diff:** `tools/ui_cmv_perf_parity.py` 320–1440, threshold 12/1.5%; baseline — 2.58.220.
- **Reviewer:** независимый; проверяет фактические DOM/поведение и assertions, не только «класс существует». После candidate — REVIEW; после deploy на exact SHA — VERIFIED с deployed-byte evidence. Owner QA не требуется.
- **Границы:** backend/API/DDL/флаги/промпты/storage не меняются; новых API, второго каталога, второго nav-механизма, M4B/M4C, W3/S2-90/M4-01 нет.

**Base/branch:** base/rollback **`d03027b1` (2.58.220)**, target **2.58.221**, branch `release/mod-acl-w2c-2.58.221`; DDL 0, schema 48. Карта остаётся на 2.58.214 до binding после deploy. `web/app.js`/`index.html` уже менялись VMQ TIME-09 после 2.58.214 — W2c обязан стартовать от `d03027b1` и перепрогнать W2a/W2b регрессии, иначе визуальный baseline будет неверным.

## 3. W2c vs W3: порядок

**W2c — первый; W3 — после выкаченного W2c.** W3 (`MAC-S10-16`) — live-матрица 403/503/stale/disabled на задеплоенном SHA; `MAC-S2-84` — реальная non-editor/can_read=false роль. Точные acceptance: `MAC-S10-16` — «Пустота различается по причине: 0 событий, 403, 503, stale и disabled показываются по-разному»; `MAC-S2-84` — «При can_edit=false и can_read=true контрол недоступен с объяснением роли; при can_read=false backend не отдаёт данные». W2c меняет layout/navigation/state surfaces, поэтому W3 до W2c тестировал бы поверхность, которую сразу переделают, и дал бы ложный evidence. W2b brief §1/§6 прямо задаёт: W3 требует выкаченного W2c. W3 — агентская read-only проверка на deployed SHA; absence реальной non-editor роли оставляет `MAC-S2-84` в RFL с approved wait, не owner QA.

**Вне W2c/W3:** `MAC-S2-90` — «Аварийный kill-switch отображается как emergency_block и не подменяет global master; заводское значение исправной функции — ON»; это read-only live-сверка, не implementation; при OFF — отдельный FINDING по PET_PROJECT. `MAC-M4-01` — umbrella «M4 реализует каталог, отдельные вкладки модулей, матрицу прав, панели „Статуса“ и новые живые ленты…»; закрывается только после M4B и M4C.

## 4. Блокеры и зависимости

| Класс | Что | Действие |
|---|---|---|
| **Критично для dispatch** | W2b evidence-only строки `TAB-02/03/04/05/07`, `S15-14` — 6 PENDING. W2c brief: «W2c требует W2b» | Закрыть 6 evidence-файлов на выкаченном 2.58.214/2.58.220 (агенты, без product-кода) **или** PM фиксирует dated dependency interpretation: W2b-код выкачен, evidence-строки nonblocking для W2c. Рекомендация: закрыть сначала — это дешёвый evidence-only шаг и честная зависимость. |
| **Критично для release integrity** | Map 2.58.214 vs production 2.58.220; UI-файлы менялись TIME-09 | Branch/base только от `d03027b1`; после deploy — binding W2c на точный SHA. |
| **Критично для evidence** | W2c-строки 0 evidence, W2c-тестов на master нет; `tools/ui_cmv_perf_parity.py` есть только в production base | Builder создаёт RED/tests/e2e на release-ветке от `d03027b1`; не работает от planning master. |
| **Ограничение** | Browser Use/CDP может быть недоступен | Playwright + screenshots обязательны; недоступность Browser Use записать как limitation, не «проверено». |
| **Backlog** | `MAC-S2-84` реальная non-editor роль; `MAC-S2-90` заводское ON; `MAC-M4-01` umbrella; M4B/M4C/M5C/M6 | Не блокируют W2c; отдельные срезы/наблюдения. |

**M1/M5A:** оба критичны по смыслу, но их код уже в `bca18c1e` (2.58.205), `next_role=Reviewer`; остаток — ACL-аудит/regression/evidence. Возврат к Builder — только если Reviewer докажет конкретный дефект; это не новый implementation-срез и не W2c-файлы. Они не занимают `web/app.js`/`index.html`/`app.css` и не должны блокировать W2c; Orchestrator может вести их параллельно или раньше.

**Chat filter / global oversight:** текущий H-1 — global-admin `/api/oversight/runs` показывает до 20 прогонов **всех** чатов, каждая строка подписана «чат <id>»; это принятое design-решение, не скрытый дефект. Chat-scoped фильтрация **не входит** в acceptance W2c/W3; если владелец потребует её — normal intake нового требования, не тихое расширение W2c. `MAC-S2-90` — отдельная read-only live-сверка заводского ON; при OFF — отдельный FINDING по PET_PROJECT, не выключение флага.

## 5. Классификация findings

**Критичные (для W2c):** отсутствие parent-чипа/owner-link и deep link на parent surface; отсутствие content ≤1000 и opt-in 8/12+4/12; незакрытая W2b evidence-зависимость; base mismatch 2.58.214→2.58.220; отсутствие W2c-тестов/e2e на base.

**Backlog/nonblocking:** W2b evidence-only строки (после закрытия — не блокер); `MAC-S2-84` live role; `MAC-S2-90` factory ON; `MAC-M4-01`; M4B/M4C/M5C/M6; M3 `MAC-S5-281`/`MAC-AC-09`; chat-filter/global oversight как новое требование; Browser Use/CDP limitation; устаревшая owner-live-check формулировка в `plan.md` §7 (agent-owned, не owner QA).

## 6. Рекомендация

- **Роль:** **Builder (UI)**. Контракт W2c уже заморожен (M3 design + W2b brief §6); Architect не нужен, если DOM-инвентарь 8/12+4/12 не выявит структурную неоднозначность. PM фиксирует короткий W2c work brief (base/branch/write scope/tests) и закрывает W2b evidence-зависимость.
- **Немедленное действие:** закрыть 6 W2b evidence-строк на deployed 2.58.214/2.58.220 (агенты, read-only evidence; без product-кода), затем Builder W2c от `d03027b1` под `release/mod-acl-w2c-2.58.221`.
- **W3:** после deploy W2c; live-матрица 403/503/stale/disabled, `MAC-S2-84` — RFL/approved wait при отсутствии реальной роли. Owner QA не требуется.
- **Абсолютная очередь:** W2c — правильный следующий **product implementation** внутри mod-acl и следующий инженерный шаг по `plan.md` §7. Но queue 1 `llm-vision-scheduler-p0` (operational P0), queue 3 `smart-execution-reliability-01` (acceptance) и queue 7 `vmq-onto-01` (evidence/residuals) — отдельные активные lanes; W2c не должен их прерывать. Он не конфликтует по файлам и может идти параллельно при наличии writer-слота (3 disjoint writers). `fc-trust-01`/`web-search-quality-01` остаются dependency-blocked. M1/M5A — Reviewer/evidence, не Builder; W3/S2-90/M4-01 — после W2c/M4B/M4C.

## 7. Гейты и очередь

- `requirements_gate.py check --stage plan` → `stage=plan inventory=279 manual=102 scoped=0 errors=0`, **exit 0**.
- `workflow_progress.py --scope-file plans/progress_scope.json --require-queue --json` → **exit 0**, `queue_registration_complete=true`, `stale_sources=[]`, `unmapped_tasks=["vmq-memory-cognitive-research-01"]`; mod-acl: queue 8, P0, `PENDING/active`, `blocked_by=[]`, `dispatch_disposition=assess_runnable`.
- Review/deploy/delivery гейты не запускались: W2c-кандидата нет; статусы не менялись, VERIFIED не заявлялся.

## 8. Ссылки

- Map: `plans/features/mod-acl-ux-01/requirements-map.json` (sha256 `a157bda9…578f`).
- W2b brief: `plans/features/mod-acl-ux-01/evidence/m4a/w2b-brief.md` (sha256 `34cbe348…d155`), §1, §4, §6.
- Design: `plans/features/mod-acl-ux-01/design-m3-2026-11-16.md` (sha256 `91d60e5b…1692`), §3.1–§3.3, §4.1–§4.6, §8, §11.2, §12.5.
- Design freeze: `plans/features/mod-acl-ux-01/m3-design-freeze.md` (sha256 `cbc2cb96…6ca9`).
- Plan: `plans/features/mod-acl-ux-01/plan.md` (sha256 `49699fd9…86da`), §2, §3, §7.
- Slice graph: `plans/features/mod-acl-ux-01/slice-graph.json` (sha256 `c90a48b1…df9e7`).
- Production state: `plans/workflow_state.md` (sha256 `c9c36e37…2cb4`), read-only.
- W2b B3 binding: map `w2b_b3_release_binding_2026_11_17`, `cross_chat_limitation` (H-1).
