# UR-F (params) — независимое ревью r1

Ревьюер: отдельная сессия `ses_dec39f3b7ffejQk5FOrk86iKFJ` (никем не редактировался
продукт/тесты/план). Предмет: четыре PENDING-строки среза `UR-F` —
`UR-RES-07`, `UR-22`, `UR-21`, `UR-29`.

```json verdict
{
  "schema": "openworkflow-review-v1",
  "reviewer_session": "ses_dec39f3b7ffejQk5FOrk86iKFJ",
  "verdict": "NEEDS_FIXES",
  "candidate": "90f4114f3049487a477c61c2ce27628cb6a6f7d8",
  "base": "b01138b556572e55802755960cf4437eb3ff3b06",
  "branch": "feat/ur-f-params",
  "slice": "UR-F",
  "per_row": {
    "UR-21": "PASS",
    "UR-22": "PASS",
    "UR-29": "PASS",
    "UR-RES-07": "FAIL"
  },
  "blocking_findings": ["URF-R1-F1"],
  "findings": [
    {
      "id": "URF-R1-F1",
      "row": "UR-RES-07",
      "disposition": "IN_SCOPE",
      "severity": "medium",
      "blocking": true,
      "title": "Статус-чип режима противоречит строке состояния на карточках «Интернет для фактов» и «Память»",
      "expected": "Чип режима не противоречит строке: «действует» только для реально включённого режима (или нейтральная формулировка доступности), «выключено» — для выключенного",
      "actual": "Чип выводится из факта наличия данных (mode.available), а не из состояния режима: [data-mode-badge=\"Интернет для фактов\"] = «действует» (badge-ok) при [data-mode-line] = «выключен · заводское значение»; то же для «Память»: «действует» при «конспект выключен · заводское значение»",
      "repro": "Хешированный стаб /api/config (flags.search_enabled=false, flags.chat_running_summary_enabled=false) → #/modules/direct/overview → DOM-проба бейджей/строк; воспроизводится и в присланном артефакте evidence/ur-f-params-2026-11-26/visual/urf-modes-desktop-1440.png",
      "why_in_scope": "Кандидат переписал именно это выражение чипа (index.html 1756-1765) и сделал чип носителем состояния режима для «Инициативы» (blocked/off/active), оставив для остальных карточек прежнюю семантику «данные есть». В результате один и тот же чип в одной сетке означает разное, а в панели, чья приёмка — «действующий режим … в понятной диагностике», карточка прямо противоречит себе. Это не независимый старый баг вне среза, а недоделанный changed-seam.",
      "fix_hint": "В directModesView задать status для всех карточек из фактического состояния (on/off), бейдж рендерить из status (active→«действует», off→«выключено», blocked→«заблокировано», нет item→«нет данных»); добавить assert на выключенный режим в tests/js/ur_ui_settings_test.js и в PROBE_MODES.",
      "evidence": [
        "plans/features/unified-reply/evidence/ur-f-params-2026-11-26/visual/urf-modes-desktop-1440.png",
        "DOM-проба ревьюера: Интернет для фактов | badge=действует badge-ok | line=выключен · заводское значение; Память | badge=действует badge-ok | line=конспект выключен · заводское значение"
      ]
    },
    {
      "id": "URF-R1-F2",
      "row": "UR-21/UR-22",
      "disposition": "BACKLOG_ONLY",
      "severity": "low",
      "blocking": false,
      "title": "Визуальный стаб не передаёт eff.readonly/eff.status — артефакт приёмки не показывает disabled-поля и legacy-бейджи",
      "expected": "tools/ui_urf_visual_e2e.py::_config_stub повторяет контракт /api/config (в т.ч. eff.readonly и реальный eff.status/reason_inactive)",
      "actual": "_config_stub собирает eff только из status='active' по умолчанию (demo_eff — 2 ключа) и без readonly; поэтому экран «Лимиты» в артефакте показывает legacy-капы редактируемыми и без бейджа",
      "repro": "Прочитать tools/ui_urf_visual_e2e.py:134-148; затем прогнать probe с eff из param_catalog.effective_meta — поля становятся disabled, бейджи появляются",
      "note": "Продукт корректен: с полным eff капы disabled, «хвост конспекта» (legacy, но читается) остаётся редактируемым; это проверено отдельной пробой ревьюера. Проблема — только в охвате присланного артефакта."
    },
    {
      "id": "URF-R1-F3",
      "row": "UR-21",
      "disposition": "BACKLOG_ONLY",
      "severity": "low",
      "blocking": false,
      "title": "Числа в evidence не совпадают с фактическим прогоном",
      "expected": "«node tests/js/*_test.js (149 файлов) → 7 failed»",
      "actual": "138 файлов `tests/js/*_test.js`; на кандидате 9 падений, и ровно те же 9 падают на базе (база дополнительно 10-м падает own ur_ui_settings_test.js, который кандидат починил). Суть вывода («все падения каталога базовые») верна, числа — нет.",
      "repro": "Перебор tests/js/*_test.js на снапшотах cand и base"
    },
    {
      "id": "URF-R1-F4",
      "row": "process",
      "disposition": "OBSERVATION",
      "severity": "info",
      "blocking": false,
      "title": "Изменены файлы вне write_scope среза (только тесты/инструмент/доказательства)",
      "expected": "write_scope UR-F: web/app.js, web/index.html, web/static/app.css, services/param_catalog.py, tests/js/ur_ui_settings_test.js, tests/test_ur_ui_effective_config.py",
      "actual": "Дополнительно: tests/js/unified_ui21_test.js, tests/test_cfg03_param_audit.py (+2 ключа в точный пин hidden-списка, не ослабление), tools/ui_urf_visual_e2e.py, plans/.../evidence/**. Продуктового кода вне scope нет, конфликтов общих файлов нет.",
      "repro": "git diff --stat b01138b55 90f4114f3"
    },
    {
      "id": "URF-R1-F5",
      "row": "UR-29",
      "disposition": "OBSERVATION",
      "severity": "info",
      "blocking": false,
      "title": "WORKER_BUDGET_TZ остаётся редактируемым каталоговым полем",
      "expected": "«нет второй настройки часового пояса» в смысле UR-24/UR-29",
      "actual": "Скрыты три чат-поверхности (limits.chat_timezone, limits.summary_timezone, reactions.goodmorning_tz); limits.worker_budget_tz остаётся видимым — это таймзона дня фоновых бюджетов (читается worker_budget/dream_worker), не пояс чата; acceptance UR-29 ограничен «Модули → Время»",
      "repro": "param_catalog.REGISTRY: все pg_key с tz/timezone → 3 hidden, 1 limits_worker"
    },
    {
      "id": "URF-R1-F6",
      "row": "UR-RES-07",
      "disposition": "BACKLOG_ONLY",
      "severity": "low",
      "blocking": false,
      "title": "В шапке модуля текст «Состояние неизвестно» дублируется",
      "expected": "Одна строка состояния",
      "actual": "«Настройка: Состояние неизвестно» и сразу ниже «Состояние неизвестно» (data-workspace-state); видно в присланном urf-modes-desktop-1440.png",
      "note": "Наблюдалось на стабе без per-chat state; в проде при наличии state ветка может не достигаться — потому BACKLOG, не блокер",
      "repro": "urf-modes-desktop-1440.png; index.html 1289-1293 + строка «Настройка:»"
    },
    {
      "id": "URF-R1-F7",
      "row": "UR-21",
      "disposition": "BACKLOG_ONLY",
      "severity": "low",
      "blocking": false,
      "title": "Проверки __uiHidden стали мёртвыми",
      "expected": "Нет мёртвых веток применимости",
      "actual": "__uiHidden больше нигде не выставляется (скрытие делает backend), но basicItems/advancedItems/_syntheticGroup/others продолжают его проверять",
      "repro": "grep __uiHidden web/app.js — только чтения"
    }
  ],
  "tests": {
    "candidate": {
      "tests/test_ur_ui_effective_config.py": "36 passed",
      "param_catalog+cfg03+ur_11+ur_12+ur_context_selection+ur_c_clock+ur_ui_effective_config": "201 passed, 1 failed (pre-existing)",
      "test_webapp_api+test_ur_e_speech+test_ur_f_inspector_step1": "233 passed, 1 failed (pre-existing; файл-набор 361 в evidence усечён, полностью не перепрогонялся)",
      "js": "UR-F-UI-OK, UNIFIED-UI21-OK",
      "js_catalog": "138 файлов, 9 failed — все 9 падают и на базе",
      "playwright": "URF-VISUAL-OK (1440/390), console_errors=0, zoneInputCount=1, legacyTzFields=0, initiativeBadge=заблокировано, hScroll=false"
    },
    "base_red": {
      "tests/test_ur_ui_effective_config.py": "9 failed / 27 passed — имена совпадают с заявленными",
      "js": "unified_ui21_test.js: AssertionError 'UR-22: readonly — из item.eff.readonly'; ur_ui_settings_test.js: AssertionError 'UR-22: бейдж режима берёт статус из backend-гейта'"
    },
    "pre_existing": [
      "test_cfg03_param_audit.py::TestConsumerCoverage::test_visible_dead_knobs_are_exactly_documented — те же 4 чужих ключа (flags.dig_pre_gate_enabled, limits.graph_hist_*) на базе и кандидате; ни один не входит в группы «Ответов в чате»",
      "test_ur_f_inspector_step1.py::test_identical_quotes_credit_only_the_surviving_item — FakeDB AttributeError на базе и кандидате"
    ]
  },
  "mutations": [
    {
      "id": "M1",
      "change": "убран CHAT_CONTEXT_FILL_RATIO из _UR_F_WITHOUT_RUNTIME_READER (поле снова редактируемо)",
      "killed_by": "3 pytest-падения (test_dead_keys_hidden_but_registry_readable, test_dead_keys_absent_from_config_and_params_meta, test_noop_hidden_legacy_marked) + URF-VISUAL FAIL: dead keys visible [«Порог заполнения окна»] на 1440 и 390"
    },
    {
      "id": "M2",
      "change": "удалена передача eff.readonly → __uiReadonly в _normalizeConfigItems",
      "killed_by": "node tests/js/unified_ui21_test.js — AssertionError 'UR-22: readonly — из item.eff.readonly'"
    },
    {
      "id": "M3",
      "change": "directModesView: initiativeStatus = null (режим только из KV-флага)",
      "killed_by": "node tests/js/ur_ui_settings_test.js — AssertionError 'UR-22: бейдж режима берёт статус из backend-гейта'"
    }
  ],
  "probes": [
    {
      "id": "P1",
      "what": "Реальный PG-ряд для снятых ключей + /api/config и /api/config/params-meta",
      "candidate": "limits.chat_context_fill_ratio и limits.chat_current_question_max_chars отсутствуют в обоих ответах; запись в REGISTRY жива (значение читаемо); limits.chat_global_context_max_chars: eff = legacy + readonly=true; limits.chat_running_summary_tail: legacy + readonly=false",
      "base": "оба снятых ключа присутствуют в /api/config и params-meta; ключа eff.readonly вообще нет (KeyError)"
    },
    {
      "id": "P2",
      "what": "Одинаковое значение 4321 у явной global-строки и синтетического дефолта",
      "result": "effective_value совпадает, source различается: global vs default"
    },
    {
      "id": "P3",
      "what": "JS-контрпримеры moduleModeStatus (5 кейсов, свой скрипт)",
      "result": "env OFF побеждает KV=true (blocked, «аварийный переключатель сервера»); product OFF при KV=true → off; per-chat state побеждает gate (active + «заводское значение»); KV=false при state on → active + «из настроек чата»; DTO без gate/state → честный фолбэк на item"
    },
    {
      "id": "P4",
      "what": "End-to-end Playwright со стабом, повторяющим реальный eff (status+readonly+reason_inactive)",
      "result": "1440 и 390: cap-поле disabled=true, legacy-бейджи и reason-нотисы видны, running_summary_tail enabled, hScroll=false, ошибок страницы нет"
    },
    {
      "id": "P5",
      "what": "Единственность IANA-поверхности",
      "result": "data-time-zone-input=1, data-time-editor=1, data-time-actions=1; второй пояс не рендерится; поиск по полному zoneinfo (>100 зон) на сервере"
    }
  ],
  "ui_checks": {
    "playwright": "свой прогон tools/ui_urf_visual_e2e.py на кандидате: URF-VISUAL-OK, оба viewport, console_errors=[]; дополнительно свои пробы (инициатива: badge=заблокировано, line честная, в вьюпорте 390; readonly-капы disabled)",
    "browser_use": "не выполнялся: локально нет поднятого backend, стаб отдаётся только через Playwright; визуальная часть проверена рендером реальных web/app.js+web/index.html и осмотром снимков",
    "viewports": ["1440x900", "390x844"],
    "artifacts_inspected": [
      "urf-modes-desktop-1440.png (присланный + свой прогон)",
      "urf-modes-mobile-390.png",
      "urf-direct-limits-desktop-1440.png",
      "urf-time-desktop-1440.png",
      "urf-time-mobile-390.png",
      "свои: initiative-{1440,390}.png, ro2-{1440,390}.png, eff-{1440,390}.png"
    ]
  },
  "write_scope_violations": [],
  "write_scope_notes": [
    "вне списка slice, но без продуктового кода: tests/js/unified_ui21_test.js, tests/test_cfg03_param_audit.py, tools/ui_urf_visual_e2e.py, plans/**/evidence/**"
  ],
  "limitations": [
    "живой backend/прод не поднимался: строки live_required=false, live_when=preprod",
    "набор «361 passed» в evidence усечён («…»); перепроверены 3 названных файла (233 passed / 1 pre-existing), полный перечень не восстановить",
    "Browser Use недоступен в этой среде (см. ui_checks.browser_use)"
  ]
}
```

## Что именно проверено по строкам

### UR-21 — PASS
- Оба снятых ключа реально не читаются рантаймом: `grep` по кандидату даёт только
  объявления `settings`, подписи каталога, комментарии и тесты; `preview_text(limit)`
  вызывается только из теста, значения `limits.chat_current_question_max_chars` в
  рантайм-пути нет.
- Скрытие делают backend-списки (`_UR_F_WITHOUT_RUNTIME_READER`), а не JS: в
  `/api/config` и `/api/config/params-meta` ключей нет даже при наличии PG-строки
  (P1). На базе они есть — RED воспроизведён.
- Клиент больше не решает применимость: `UI21_ITEM_UI` содержит только `advanced`;
  `canEditConfig` читает `__uiReadonly` из `item.eff.readonly`; `_normalizeConfigItems`
  применяется при каждой загрузке, включая chat-scope (app.js 32163-32230).
- Пометки: `configEffBadge` даёт «legacy»/«не влияет», `configItemNotice` выводит
  `reason_inactive`; на экране «Лимиты» это видно (P4, скриншоты).
- Прочие мёртвые ручки, которые ловит pre-existing audit-тест, лежат в
  `flags_memory`/`limits_graph` — не в группах «Ответов в чате».

### UR-22 — PASS
- Ось `eff.readonly` аддитивна: поле добавлено в `effective_meta` и в fail-open
  заглушку; список `_EFFECTIVE_READONLY` = 14 прежних JS-readonly ключей + 2 снятых
  (последние уже hidden, флаг для них бесполезен, но безвреден). Новых запретов нет:
  `limits.chat_running_summary_tail` (legacy, читается fallback) остаётся
  редактируемым — проверено и в API (P1), и в UI (P4), и JS-тестом.
- `source` — backend-факт: `global` при наличии строки PG, `default` при синтетике;
  равные значения различаются только источником (P2), на базе такого различения в
  тесте не было.
- Режим «Инициативы»: `moduleModeStatus` берёт `state.desired/effective_runtime/source`,
  затем `gate.requested/effective`; env-ось приходит из
  `chat_params.resolve_module_capability` (`emergency = not registry.env_enabled(...)`,
  `_reason_code` → `emergency_block`). P3 подтверждает приоритет env над KV и
  отсутствие выдумки при неполном DTO.
- Принятый honest gap (`feature_gate`/`last_applied_turn` в `/api/config` не
  отдаются, UR-22.1 verified_scope) сохраняется — не блокер.

### UR-29 — PASS
- В разметке ровно одно `[data-time-zone-input]` (1440 и 390), `data-time-editor`/
  `data-time-actions` по одному; второй пояс не рендерится (`legacyTzFields=0`).
- Один вход, полнотекстовый поиск по серверному zoneinfo, наследование при пустом
  значении, серверные часы (`as_of_utc` + offset, тик от серверной базы), offset/DST,
  Save/Reset, 422 без применения черновика — всё это уже покрыто тестами и повторно
  наблюдалось.
- Три чат-поверхности пояса скрыты в каталоге; `limits.worker_budget_tz` — другая
  сущность (фон бюджетов), не второй пояс чата (F5).

### UR-RES-07 — FAIL (F-1)
- Содержимое последнего контекста есть и честное: `turnBlockRows` выводит имя блока,
  даты, source IDs, токены, причину пропуска, `turnDroppedLines` — потери; тест
  `test_last_assembled_context_content` читает реальные поля `direct_turn_selection`
  (на базе он уже проходил).
- Режим и источник есть в строках карточек (`itemEffLine`, «Инициатива» — из гейта).
- Блокирует статус-чип: он по-прежнему выводится из наличия данных и на выключенных
  режимах пишет «действует» (F-1), причём это видно в присланном acceptance-скриншоте.
  Панель, которая по приёмке должна показывать действующий режим, в двух карточках
  противоречит сама себе.

## Мутации и восстановление
Все три мутации убиты (см. JSON). После каждой файл восстанавливался из blob кандидата;
итоговые sha256 префиксы совпали с `git show 90f4114f3:<path>`, повторный прогон дал
`36 passed`, `UNIFIED-UI21-OK`, `UR-F-UI-OK`, `URF-VISUAL-OK`. Работа шла в одноразовом
экспорте дерева (`git archive`, без worktree), канонический checkout не менялся:
HEAD `9e089b9bc` (master), список untracked тот же, что до ревью.

## Ограничения доказательств
- Живой backend не поднимался, поэтому end-to-end «прод-путь» не проверялся; для этих
  строк он и не требуется (`live_required=false`, `live_when=preprod`).
- Присланный визуальный артефакт не покрывает `eff.readonly`/`eff.status` (F-2) —
  ревьюер проверил это отдельным прогоном со стабом, повторяющим реальный контракт.
- Полный набор «361» из evidence не перепрогонялся: перечень в документе усечён.
