# QRNG UI-06 — независимое ревью r1

- Reviewer: independent subagent; модель DeepSeek V4.1 Flash 1017 (opencode-go/deepseek-v4.1-flash).
- Дата: 2026-11-24 10:26 +12:00.
- Режим: read-only; product/tests/plans не редактировались. Без SSH/prod/LLM/deploy/release; live production UI не проверялся.
- Кандидат: fix/qrng-ui06-2026-11-24, base b81ec52aa4834896c8e901269e69058612ae81bf (2.58.238), tip 93a06c1f7bf639f32dac8cacfee2ac5ba7ea6ffe; remote branch совпадает, worktree clean.
- Product/test commits: fe2383644a8afeb18d67c8ea5fb5ecaa5a91e88c (state model/draft/provider states), b52c4cec94ecd126e65287c5d85f3043e7d1bf06 (full effective chain); 2698cdda0, 93a06c1f7 — evidence-only.
- Source: owner input plans/owner_inputs/2026-11-24-qrng-ibm-p5-ui-correction.md sha256 9386ecca7fa5259d8ad52d06699ccbe7d638f53cab7149721984dc016410b1cb; PM rows QAN-REC-UI-06 / boundary QAN-REC-UI-07.

JSON verdict:

{
  "review": "QRNG UI-06 selected/effective/saved/factory state and explicit reserve write-path",
  "verdict": "APPROVED",
  "verdict_scope": "QAN-REC-UI-06; UI-07 remains PENDING; not a release/deploy/live approval",
  "base": "b81ec52aa4834896c8e901269e69058612ae81bf",
  "tip": "93a06c1f7bf639f32dac8cacfee2ac5ba7ea6ffe",
  "branch": "fix/qrng-ui06-2026-11-24",
  "branch_remote_matches": true,
  "worktree_clean": true,
  "recommended_row_status": {"QAN-REC-UI-06": "VERIFIED", "QAN-REC-UI-07": "PENDING"},
  "blockers": [],
  "nonblocking": [
    {"id": "RFL-UI06-R1-01", "severity": "P3", "class": "BACKLOG_ONLY", "title": "savedHint противоречит effective при выключенном резерве/модуле", "repro": "Mock live shape (primary absent, fallback_order_raw=[], effective_order=[ibm]); POST random.fallback_enabled=false; rendered savedHint='сохранён пустой; действует заводская цепочка', effective='автоматический резерв выключен'. Аналогично при random.enabled=false.", "expected": "При выключенном резерве/модуле savedHint не утверждает, что заводская цепочка действует.", "actual": "Подсказка утверждает действие заводской цепочки, хотя effective route пуст; строка effective рядом корректна.", "disposition": "Не блокирует live-путь с включённым резервом; copy fix в UI-07/backlog."},
    {"id": "RFL-UI06-R1-02", "severity": "P3", "class": "BACKLOG_ONLY", "title": "Node-тест не различает наследуемый primary и его factory display", "repro": "Mutation: убрать 'if (inherited) selected = QRNG_FACTORY_PRIMARY;' в web/app.js; node tests/js/qrng_ui_state_test.js всё равно печатает QRNG-UI06-OK.", "expected": "Assert randomPrimarySettingView().selected==='ibm_quantum' для DTO primary_setting_state=absent.", "actual": "Центральный live-shape assert отсутствует; поведение корректно и подтверждено независимым Playwright/Browser Use.", "disposition": "Добавить assert; не блокирует."},
    {"id": "RFL-UI06-R1-03", "severity": "P2", "class": "BACKLOG_ONLY", "title": "Существующий tools/ui_qrng_p4_e2e.py устарел после намеренной смены draft-семантики", "repro": "python tools/ui_qrng_p4_e2e.py -> ok=false; false checks: off_no_fake_default, fallback_order, mobile_arrows_attached, mobile320_arrows_attached (page_errors=[]).", "expected": "Harness обновлён под draft/Save и новые селекторы; off-state ожидание согласовано с новым honest setting summary.", "actual": "Harness проверяет старый immediate-save toggle, старый '.text-sm.truncate' и старый off-state 'нет данных'.", "disposition": "Test-maintenance отдельно; не продуктовый блокер UI-06."},
    {"id": "RFL-UI06-R1-04", "severity": "P3", "class": "BACKLOG_ONLY", "title": "ANU card: 'проверено' рядом с 'Последняя проверка: не проверялась'", "repro": "Live-shape providers: anu.configured=true, anu.state='active'; card badge='проверено', lastCheck='не проверялась'.", "expected": "Различить functional activation и ручную проверку подключения.", "actual": "Два разных смысла 'проверки' показаны рядом без пояснения; key presence при этом честно не выдаётся за проверку.", "disposition": "Copy/UX polish, UI-07; не блокирует."},
    {"id": "RFL-UI06-R1-05", "severity": "P3", "class": "BACKLOG_ONLY", "title": "Primary select из live [] сужает effective fallback без предупреждения", "repro": "Live shape primary absent, order []; saveRandomPrimary('anu') sends only primary. Backend build_effective_order('anu', [], true) == ('anu',), т.е. LfDR/IBM выпадают из effective chain.", "expected": "Явный product choice: seed/confirm fallback при смене primary либо предупредить, что saved empty order станет действующим.", "actual": "Смена primary сохраняется (RFL-UI06-3); сохранённый [] начинает действовать как 'без резерва' без отдельного предупреждения.", "disposition": "Не дефект fallback Save-пути UI-06; записать в UI-07/backlog."},
    {"id": "RFL-UI06-R1-06", "severity": "P3", "class": "BACKLOG_ONLY", "title": "Invalid-primary chip показывает effective head как 'Основной (настройка)'", "repro": "DTO primary_setting_raw='lizaonair', state=requires_resolution: chip 'Основной (настройка): IBM Quantum · требует разрешения'; summary card correctly shows '— · требует разрешения · lizaonair'.", "expected": "Chip не называет effective head сохранённой настройкой.", "actual": "Компактный chip использует act.primaryLabel при отсутствии selected; полный summary корректен.", "disposition": "Малый copy/UI-07 residual; не блокирует."}
  ],
  "not_verified": [
    "Production/TMA /api/status с реальным initData: нет доступа в этой роли; live UI и реальные owner values не проверялись.",
    "Реальный deployed 2.58.238 runtime UI: используется локальный mock DTO на реальных web/index.html + web/app.js + static assets.",
    "UI-07: per-provider reserve/last success/switch reasons/collapsed secrets/IBM P5 card не реализованы и не проверялись.",
    "Реальный Telegram client 320/390 (device): вместо него viewport Chromium/Playwright и Browser Use на localhost.",
    "P4 Python e2e harness не обновлён (RFL-UI06-R1-03); его текущий red не является runtime-доказательством продукта."
  ],
  "scope": {
    "product_diff_files": ["web/app.js", "web/index.html"],
    "test_diff_files": ["tests/js/qrng_p4_random_ui_test.js", "tests/js/qrng_ui_state_test.js"],
    "evidence_diff_files": ["plans/features/vmq-onto-01/evidence/qrng-p5-ui/ui06-2026-11-24.md"],
    "backend_api_config_db_changes": "none",
    "unified_reply": "untouched",
    "user_values_history": "candidate does not rewrite values; review used mock state only",
    "new_flags_store_endpoint_llm": "none"
  },
  "live_shape_probe": {
    "dto": {"primary_provider": "ibm_quantum", "primary_setting_raw": "", "primary_setting_state": "absent", "fallback_order": ["anu", "lfdr"], "fallback_order_raw": [], "fallback_order_state": "set", "effective_order": ["ibm_quantum", "anu", "lfdr"], "effective_provider": "anu"},
    "rendered": {"summary_primary": "IBM Quantum · наследуется по умолчанию", "summary_effective": "ANU Quantum Numbers", "summary_fallback": "ANU Quantum Numbers → LfDR QRNG", "saved": "пусто (резерв не выбран)", "saved_hint": "сохранён пустой; действует заводская цепочка", "effective_chain": "IBM Quantum → ANU Quantum Numbers → LfDR QRNG", "rows": ["ANU: checked/действует", "LfDR: checked/действует"], "false_not_in_reserve": false},
    "draft_probe": {"toggle_anu": "черновик [lfdr, anu], posts_delta=0", "save": "ровно один POST random.fallback_order=['lfdr','anu']; черновик закрыт", "cancel": "posts_delta=0; сохранённое/effective восстановлено", "invalid_primary": "summary raw='lizaonair' + warning; rows effective, без 'не в резерве'", "mobile": "390/320: scrollWidth==viewport; Save/Cancel видимы; overflow нет"}
  },
  "commands": [
    {"cmd": "node tests/js/qrng_ui_state_test.js", "result": "QRNG-UI06-OK"},
    {"cmd": "node tests/js/qrng_p4_random_ui_test.js", "result": "QRNG-P4-UI-OK"},
    {"cmd": "node tests/js/round1037_random_source_test.js", "result": "MCA10A-RANDOM-OK"},
    {"cmd": "pytest tests/test_webapp_js_unit.py tests/test_mca10a_random_source_js_round1037.py -q", "result": "48 passed (TIKTOKEN_CACHE_DIR workaround for session temp; environment-only)"},
    {"cmd": "node --check web/app.js", "result": "OK"},
    {"cmd": "git diff --check b81ec52aa..HEAD", "result": "OK"},
    {"cmd": "new UI06 test against base b81ec52aa app.js", "result": "fails: TypeError Cannot read properties of undefined (reading 'call') — required state model absent on base"},
    {"cmd": "mutation: treat live [] as absent", "result": "killed: 'absent' !== 'set' at qrng_ui_state_test.js:228"},
    {"cmd": "mutation: remove draft/effective rows base", "result": "killed: saved/factory reserve visibility assertion false at line 363"},
    {"cmd": "mutation: remove inherited primary factory selection", "result": "NOT killed — test gap RFL-UI06-R1-02"},
    {"cmd": "playwright local live-shape 1440/1280/390/320 + invalid/off", "result": "no horizontal overflow; draft no POST; Save full order; Cancel no POST; pageerror=[]"},
    {"cmd": "browser-use independent 1440/1280/390/320", "result": "same live shape, draft/Save/Cancel visible, no overflow; no console/page failure observed"},
    {"cmd": "python tools/ui_qrng_p4_e2e.py", "result": "ok=false; stale checks RFL-UI06-R1-03; page_errors=[]"}
  ],
  "critical": [],
  "rfl": [
    "RFL-UI06-1: IBM 'адаптер не реализован' — UI-known state until P5B; UI-07 must switch to real adapter/check/job state.",
    "RFL-UI06-2: provider type is not repeated in compact fallback rows; full type remains on provider cards.",
    "RFL-UI06-3: primary select still saves explicit selection immediately; fallback editor uses draft/Save/Cancel; documented, does not rewrite untouched values.",
    "RFL-UI06-4: production /api/status requires TMA auth; live raw came from Builder DB read-only, not Reviewer.",
    "RFL-UI06-5: UI-07 remains: per-provider reserve, last success, switch reasons, collapsed secrets/diagnostics, IBM P5 card.",
    "RFL-UI06-6: independent review completed; UI-06 bound VERIFIED; no whole QRNG/P5 close.",
    "RFL-UI06-7: primary-select from live empty order narrows effective fallback; product decision for UI-07 (RFL-UI06-R1-05).",
    "RFL-UI06-8: update tools/ui_qrng_p4_e2e.py to draft/Save and new labels/selectors (RFL-UI06-R1-03).",
    "RFL-UI06-9: savedHint copy fix for fallback-off/module-off (RFL-UI06-R1-01).",
    "RFL-UI06-10: add test assertion for inherited primary factory display (RFL-UI06-R1-02)."
  ],
  "next_action": "Orchestrator/PM may bind QAN-REC-UI-06 VERIFIED with this artifact; keep QAN-REC-UI-07 PENDING and carry RFL-UI06-7..10 as backlog/UI-07. No deploy/release/live claim from this review."
}

## 1. Проверенная причина и исправление

- Live shape воспроизведён на DTO: primary_setting_state=absent, primary_setting_raw='', fallback_order_raw=[], fallback_order_state=set, effective_order=[ibm_quantum,anu,lfdr], effective_provider=anu. UI показывает четыре разных состояния (selected/factory, saved, effective tail, full effective chain) и не рисует «не в резерве» для ANU/LfDR.
- Null и [] различаются: null/absent даёт «наследуется заводское»; [] — реальное сохранённое пустое значение с подсказкой «сохранён пустой; действует заводская цепочка».
- Draft write-path: toggle/up/down меняют только randomFallbackDraft; POST только по «Сохранить»; Save отправляет полный порядок; Cancel не пишет. Playwright: posts_delta=0 на toggle/cancel, один POST ['lfdr','anu'] на Save.
- Primary setting отделён от effective: primary_setting_raw/_state → setting; effective_provider/resolved_primary → фактическое; primary_provider в DTO — голова effective chain, не сохранённый выбор.
- Provider states: adapter_not_implemented (IBM до P5B), unconfigured, unavailable, saved_unverified, checked; key presence не даёт badge-ok/«проверено» (ANU unverified проверен тестом и независимым просмотром).

## 2. Дискриминация тестов и независимые проверки

- Новый tests/js/qrng_ui_state_test.js исполняет реальные методы web/app.js через Vue.createApp capture; это не grep. Base b81ec52aa падает на отсутствии randomPrimarySettingView.
- Мутация «live [] считать absent» и мутация «не строить draft/effective rows» убиваются; мутация наследуемого primary factory display выживает — зафиксировано как RFL-UI06-R1-02 (тест-гэп, не текущий дефект; поведение подтверждено Playwright/Browser Use).
- P4 JS test обновлён на draft-семантику; старые immediate-save assertions заменены на проверки отсутствия POST и полного Save — это не ослабление, а требуемое изменение контракта. Серверный 422 guard сохранён.
- pytest 48 passed; в этой среде потребовался TIKTOKEN_CACHE_DIR (session temp path), это окружение, не кандидат. P4 Python e2e устарел: 4 false checks, объяснены намеренной сменой поведения/селекторов (RFL-UI06-R1-03).

## 3. Визуальный gate

- Playwright на реальных web/index.html + web/app.js + static, mock /api/* live-shape: 1440x900, 1280x800, 390x844, 320x700; documentElement.scrollWidth == viewport во всех; карточки не клиппятся; Save/Cancel видны в draft; invalid-primary warning и raw видны; off-state без краша; pageerror=[].
- Browser Use независимо (реальный Chromium): те же live-shape и viewport; подтверждены summary primary/effective, saved/factory/effective chain, draft bar и Save/Cancel, отсутствие горизонтального overflow. Скриншоты — временный harness WorkspaceData/runs/...; после проверки удалены; в артефакте сохранены измерения/наблюдения, не бинарные копии.
- Замечания: противоречие savedHint при выключенном резерве (R1-01), ANU card «проверено» ↔ «Последняя проверка: не проверялась» (R1-04), invalid chip (R1-06). Они не блокируют live-путь UI-06, но должны попасть в backlog/UI-07.

## 4. Границы

Live production/TMA /api/status и реальные owner values этим ревью не проверялись (нет доступа роли; SSH/prod запрещены заданием). Production raw [] — из read-only evidence Builder; Reviewer воспроизвёл его форму на backend-коде (resolve_selection/build_effective_order) и на mock DTO. UI-07 и IBM P5 не закрываются. Release/deploy не заявляются.

## 5. Итог

QAN-REC-UI-06 можно bind VERIFIED по acceptance P0: причина рассинхронизации устранена в модели состояния, ложный «не в резерве» для effective chain невозможен, draft/Save/Cancel безопасны, live [] и null обработаны, backend/API/config/DB не изменены. QAN-REC-UI-07 остаётся PENDING. RFL-UI06-R1-01..06 — nonblocking backlog/UI-07; RFL-UI06-7..10 — follow-up.
