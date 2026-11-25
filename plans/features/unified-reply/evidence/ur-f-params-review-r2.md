# UR-F (params) — дельта-ревью r2 после исправления URF-R1-F1

Ревьюер: отдельная сессия `ses_dec13136affef0fFg1Qhk4P8Jm`. Предмет — узкая
коррекция по блокеру r1 (`URF-R1-F1`: чип режима противоречил строке на
«Интернет для фактов» и «Память»). Продукт/тесты/план ревьюером не
редактировались; работа шла в одноразовом экспорте `git archive`.

```json verdict
{
  "schema": "openworkflow-review-v1",
  "reviewer_session": "ses_dec13136affef0fFg1Qhk4P8Jm",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "candidate": "55cd1b4b3c084d24119a6d0bb7a794c292047b2a",
  "previous_tip": "90f4114f3049487a477c61c2ce27628cb6a6f7d8",
  "base": "b01138b556572e55802755960cf4437eb3ff3b06",
  "branch": "feat/ur-f-params",
  "slice": "UR-F",
  "changed_files": [
    "web/app.js",
    "web/index.html",
    "tests/js/ur_ui_settings_test.js",
    "tools/ui_urf_visual_e2e.py",
    "plans/features/unified-reply/evidence/ur-f-params-2026-11-26.md",
    "plans/features/unified-reply/evidence/ur-f-params-2026-11-26/visual/** (24 png + urf-visual-report.json)"
  ],
  "product_backend_change": false,
  "new_gate": false,
  "finding_closure": {
    "URF-R1-F1": "CLOSED",
    "URF-R1-F2": "CLOSED (стаб теперь на pc.effective_meta)",
    "URF-R1-F3": "PARTIAL (JS-числа уточнены, «361» и «7» по-прежнему не воспроизводятся; non-blocking)",
    "URF-R1-F4": "OBSERVATION (без изменений)",
    "URF-R1-F5": "BACKLOG (без изменений)",
    "URF-R1-F6": "BACKLOG (без изменений)",
    "URF-R1-F7": "CLOSED (мёртвые чтения __uiHidden удалены)"
  },
  "per_row": {
    "UR-21": "PASS",
    "UR-22": "PASS",
    "UR-29": "PASS",
    "UR-RES-07": "PASS"
  },
  "blocking_findings": [],
  "findings": [
    {
      "id": "URF-R2-N1",
      "row": "process/evidence",
      "disposition": "BACKLOG_ONLY",
      "severity": "low",
      "blocking": false,
      "title": "Числа в evidence по-прежнему не воспроизводятся",
      "expected": "pytest-набор «361 passed» и JS-каталог «7 failed»",
      "actual": "Перечисленные в evidence три файла дают 233 passed / 1 pre-existing (не 361); JS-каталог в git-экспорте даёт 9 failed на кандидате и 10 на базе (7 в репозитории + 2 git-зависимых glass-теста, которые в экспорте без .git падают на обоих снапшотах). Существенное утверждение «ни одно падение не вызвано кандидатом» верно.",
      "repro": "git archive 55cd1b4b3 -> pytest tests/test_webapp_api.py tests/test_ur_f_inspector_step1.py tests/test_ur_e_speech.py -q; полный перебор tests/js/*_test.js на cand/prev/base",
      "note": "Повтор прежнего F3; на приёмку строк не влияет."
    },
    {
      "id": "URF-R2-N2",
      "row": "UR-RES-07",
      "disposition": "BACKLOG_ONLY",
      "severity": "info",
      "blocking": false,
      "title": "modeItemStatus считает eff.status=legacy активным для bool-карточек",
      "expected": "Чип и бейдж eff говорят одно и то же для любого статуса поля",
      "actual": "inactive/no_op -> «не применяется», всё остальное, включая legacy, -> active/off по значению. Для flags.search_enabled / flags.chat_running_summary_enabled / limits.chat_temperature_preset_default / flags.initiative_enabled effective_meta отдаёт status=active, поэтому сейчас недостижимо; защитная ветка на будущее.",
      "repro": "services.param_catalog.effective_meta(pg_key).status для четырёх ключей карточек = active"
    },
    {
      "id": "URF-R2-N3",
      "row": "UR-RES-07",
      "disposition": "OBSERVATION",
      "severity": "info",
      "blocking": false,
      "title": "Синтетический value=null у bool-поля: чип «нет данных», строка «выключен»",
      "expected": "—",
      "actual": "Клиентская нормализация приводит null к false, строка говорит «выключен · заводское значение», чип остаётся «нет данных» (консервативно, без ложного «действует»). Реальный /api/config для этих ключей null не отдаёт, поэтому к контракту неприменимо.",
      "repro": "свой Playwright-прогон со стабом, где value/effective_value = null"
    }
  ],
  "tests": {
    "candidate": {
      "tests/test_ur_ui_effective_config.py": "36 passed",
      "param_catalog+cfg03+ur_11_single_owner+ur_12_summary_watermark+ur_context_selection+ur_c_clock+ur_ui_effective_config": "201 passed, 1 failed (pre-existing test_visible_dead_knobs_are_exactly_documented)",
      "test_webapp_api+test_ur_f_inspector_step1+test_ur_e_speech": "233 passed, 1 failed (pre-existing FakeDB в test_identical_quotes_credit_only_the_surviving_item)",
      "js": "UR-F-UI-OK, UNIFIED-UI21-OK (node --check web/app.js OK)",
      "js_catalog_export": "138 файлов, 9 failed на кандидате; те же 9 падают на базе (10-й на базе — старый ur_ui_settings)",
      "playwright": "URF-VISUAL-OK, 1440x900 + 390x844, console_errors=0, zoneInputCount=1, legacyTzFields=0, deadFound=[], hScroll=false"
    },
    "base_red": {
      "tests/test_ur_ui_effective_config.py (файл кандидата на коде базы)": "9 failed, 27 passed — ровно заявленные имена",
      "js (файл теста кандидата на коде 90f4114f3)": "AssertionError «UR-RES-07: включённый интернет — статус active»: actual undefined, expected 'active'",
      "pre_existing": [
        "test_cfg03_param_audit.py::TestConsumerCoverage::test_visible_dead_knobs_are_exactly_documented — падает и на базе",
        "test_ur_f_inspector_step1.py::test_identical_quotes_credit_only_the_surviving_item — FakeDB AttributeError и на базе"
      ]
    }
  },
  "mutations": [
    {
      "id": "M1",
      "change": "modeItemStatus -> return 'active' при наличии item (снова «наличие данных = действует»)",
      "killed_by": [
        "node tests/js/ur_ui_settings_test.js: AssertionError «URF-R1-F1: чип памяти не «действует» при выключенном конспекте», 'active' !== 'off'",
        "URF-VISUAL FAIL на 1440 и 390: chip Интернет/Память = действует, ожидалось выключено + chip противоречит строке"
      ]
    },
    {
      "id": "M2",
      "change": "index.html: off -> 'действует' (подмена метки в шаблоне)",
      "killed_by": [
        "URF-VISUAL FAIL на 1440 и 390: chip Интернет/Память = действует, ожидалось выключено; chip противоречит строке",
        "JS-тест при этом зелёный (UR-F-UI-OK) — именно поэтому рендер-проверка обязательна"
      ]
    }
  ],
  "probes": [
    {
      "id": "P1",
      "what": "Свой Playwright-прогон (не инструмент кандидата) с тремя вариантами /api/config",
      "result": "default: выключено/выключено/действует/не применяется/заблокировано; active (search+memory=true, env-ось ON): действует/действует/действует/не применяется/действует; nodata (4 ключа отсутствуют, модуль initiative убран): нет данных у всех четырёх, «Подробность» = действует. console_errors=[]"
    },
    {
      "id": "P2",
      "what": "Ручная проверка логики чипа",
      "result": "index.html не ссылается на mode.available; метка зависит только от mode.status (active/off/blocked/inactive/null). Пустое значение null -> «нет данных». Для четырёх ключей effective_meta.status=active, поэтому legacy-ветка недостижима (N2)"
    },
    {
      "id": "P3",
      "what": "Живой рендер в независимом браузере (Browser Use, настоящий Chrome, стаб-сервер на 127.0.0.1:8860)",
      "result": "1440x900 и 390x844: пять карточек, бейджи совпадают со строками, hScroll=false; текст читается, ничего не обрезано, «Инициатива» достижима скроллом"
    }
  ],
  "ui_checks": {
    "playwright": "URF-VISUAL-OK (1440/390), console_errors=0; modes: Интернет=выключено, Память=выключено, Подробность=действует, Речь=не применяется, Инициатива=заблокировано; chip-line сверка проходит",
    "browser_use": "выполнен: отдельный Chrome (CDP 9222) + локальный стаб-сервер; 1440x900 и 390x844; визуальная иерархия, перенос бейджей, отсутствие обрезки/горизонтального скролла проверены вживую",
    "viewports": ["1440x900", "390x844"],
    "artifacts": [
      "свои скриншоты probe-modes-default/active/nodata.png и снимки Browser Use (вне репозитория, удалены после проверки)",
      "plans/features/unified-reply/evidence/ur-f-params-2026-11-26/visual/urf-modes-{desktop-1440,mobile-390}.png"
    ]
  },
  "write_scope_violations": [],
  "write_scope_notes": [
    "Изменения кандидата ограничены web/app.js, web/index.html, tests/js/ur_ui_settings_test.js, tools/ui_urf_visual_e2e.py и evidence; продуктового backend, services/, web/static/ и python-тестов в дельте нет"
  ],
  "limitations": [
    "живой backend/прод не поднимался (для строк live_required=false); стаб повторяет реальные поля effective_meta",
    "2 git-зависимых JS-теста (evol_glass_seam, evol032_health_glass) в экспорте без .git падают на обоих снапшотах; в рабочем дереве они зелёные",
    "«361 passed» из evidence не воспроизведён: названные файлы дают 233 passed / 1 pre-existing"
  ]
}
```

## Что проверено по дельте

`git diff 90f4114f3..55cd1b4b3`: 30 файлов, из них продуктовый код — только
`web/app.js` (48 строк) и `web/index.html` (17); остальное — JS-тест,
визуальный инструмент, evidence и 24 png. `services/**`, `web/static/**`,
python-тесты не менялись; новых гейтов/флагов нет.

## URF-R1-F1 — закрыт

- Чип в `index.html` теперь выводится ТОЛЬКО из `mode.status`; ссылок на
  `mode.available` не осталось. Метки: active→«действует», off→«выключено»,
  blocked→«заблокировано», inactive→«не применяется», null→«нет данных».
  Класс: active→badge-ok, blocked/inactive→badge-warn, прочее→badge-muted;
  состояние читается текстом, а не только цветом.
- `directModesView` берёт статус из того же item, что формирует строку
  (`modeItemStatus`): нет item/value → null; `eff.status` inactive/no_op →
  «не применяется»; иначе по значению true/false. Наличие данных больше не
  означает «действует» — это прямо закреплено тестом (в off-кейсе у item
  стоит `eff.status='active'`, а ожидание — `off`).
- «Инициатива»: статус по-прежнему из модульного гейта (env важнее KV), с
  фолбэком на item; `blocked` при desired && !effective.
- Выключенный/заводской режим не может показать «действует»: default-стаб
  даёт `выключено/выключено`, active-вариант — `действует`; null-вариант —
  `нет данных` (P1/P3).
- Мёртвые чтения `__uiHidden` удалены; `git grep __uiHidden` по кандидату
  даёт только строку теста, который проверяет, что поле не выставляется.

## UR-21 / UR-22 / UR-29 — прежний PASS сохранён

Дельта не трогает backend-каталог, `eff.readonly`, скрытие мёртвых ключей и
экран «Время». Повторно: 36 passed, 201/1 (та же pre-existing), 233/1 (та же
pre-existing), `UNIFIED-UI21-OK`, Playwright `zoneInputCount=1`,
`legacyTzFields=0`, `deadFound=[]`, hScroll=false на 1440 и 390. Регрессий
общих компонентов не обнаружено.

## UR-RES-07 — PASS

Содержимое последнего контекста и диагностика хода не менялись с r1 (там
подтверждены). Блокировавший чип исправлен: на всех пяти режимах чип и строка
согласованы в трёх независимых вариантах данных и в живом браузере. Строка
считается удовлетворённой.

## Мутации

M1 («наличие данных = active») убит JS-тестом и Playwright; M2 (подмена
метки в шаблоне) убит только Playwright при зелёном JS — подтверждает, что
рендер-проверка действительно независима. Оба файла восстановлены из blob
кандидата: sha256 `web/app.js` = 2D07188859C8FD5064187931D2DAFDB652332C0F5AD8F5F7BE932E8173E4491B,
`web/index.html` = 9696AD6AE83A1BE1D29DBD6CD6C4100527F90067172613D480BF5ED9335CF051
(совпадают с `git show 55cd1b4b3:`), повторные прогоны зелёные.

## Вывод

Срез UR-F готов к подготовке релиза: блокеров нет, все четыре строки PASS.
F5/F6 и новые N1–N3 остаются в бэклоге и не мешают приёмке. Деплой, merge и
push не выполнялись.
