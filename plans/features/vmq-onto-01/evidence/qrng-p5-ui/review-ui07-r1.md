# QRNG UI-07 — независимое ревью r1

- Reviewer: independent subagent; модель DeepSeek V4.1 Flash 1017 (opencode-go/deepseek-v4.1-flash).
- Дата: 2026-11-24, +12:00.
- Режим: read-only; product/tests/plans не редактировались. Без SSH/prod/LLM/deploy/release; live production UI не проверялся.
- Кандидат: fix/qrng-ui06-2026-11-24, base 93a06c1f7 (UI-06 approved), product/test 8097c0b9e, evidence tip 26aadf208; remote branch совпадает, worktree clean.
- Source: owner input plans/owner_inputs/2026-11-24-qrng-ibm-p5-ui-correction.md sha256 9386ecca7fa5259d8ad52d06699ccbe7d638f53cab7149721984dc016410b1cb; PM plan next-ui07-2026-11-24.md; row QAN-REC-UI-07.

JSON verdict:

{
  "review": "QRNG UI-07 compact adaptive provider block",
  "verdict": "APPROVED",
  "verdict_scope": "QAN-REC-UI-07; UI-06 remains VERIFIED; no whole QRNG/P5 close; not a release/deploy/live approval",
  "base": "93a06c1f7bf639f32dac8cacfee2ac5ba7ea6ffe",
  "tip": "26aadf208efdd6b2ca91081903e87ff8f74c084f",
  "product_test_commit": "8097c0b9e16a86a2b648aac6cd35431353183a09",
  "branch": "fix/qrng-ui06-2026-11-24",
  "branch_remote_matches": true,
  "worktree_clean": true,
  "recommended_row_status": {"QAN-REC-UI-07": "VERIFIED", "QAN-REC-UI-06": "VERIFIED (unchanged)"},
  "blockers": [],
  "nonblocking": [
    {"id": "RFL-UI07-R1-01", "severity": "P2", "class": "BACKLOG_ONLY", "title": "Глобальная строка 'Последнее переключение' построена из ANU-scoped last_fallback_reason", "repro": "Backend mca_random_source._mark_fallback (G16) пишет mca_random_state только для provider None/ANU; web/app.js randomLastSwitchView показывает act.lastFallback как общую строку. Mock last_fallback_reason=circuit_open + resolved_primary=lfdr: global показывает circuit_open, LfDR row показывает current blocker; источник глобальной строки не доказан.", "expected": "Либо relabel 'Последнее переключение ANU/последний fallback', либо показывать только при attributable-источнике, либо отдельный реально глобальный DTO.", "actual": "Строка подписана как общее последнее переключение, хотя поле ANU-scoped и может быть устаревшим/чужим при LfDR/dream path.", "disposition": "Не блокирует per-provider acceptance: строки ANU/LfDR/IBM используют свои attributable-источники; global line — extra. Backlog/UI-07 follow-up."},
    {"id": "RFL-UI07-R1-02", "severity": "P3", "class": "BACKLOG_ONLY", "title": "IBM 'Переключение: adapter_not_implemented' — состояние адаптера, не событие переключения", "repro": "randomProviderLastSwitch('ibm_quantum') возвращает pack('adapter_not_implemented', null, 'adapter'); summary показывает 'Переключение: adapter_not_implemented · адаптер не реализован' при уже видимом state badge и P5 note.", "expected": "Для IBM без истории переключений 'Переключение: нет данных' или отдельная подпись 'состояние адаптера'; adapter state already shown.", "actual": "Adapter state дублируется как причина переключения; время '—'.", "disposition": "Copy/UX, nonblocking; IBM P5B/UI-07 residual."},
    {"id": "RFL-UI07-R1-03", "severity": "P3", "class": "BACKLOG_ONLY", "title": "Full per-provider switch history отсутствует в DTO; показан только attributable last reason / 'нет данных'", "repro": "Acceptance: per-provider last reason + честное 'нет данных' при отсутствии данных; DTO не содержит historical switch record. UI показывает последнюю attributable причину (ANU state-scoped last_fallback_reason; LfDR last_error; current blocker for resolved_primary) и 'нет данных' иначе; draw journal не используется.", "expected": "Полная история не требуется acceptance; при появлении требования нужен отдельный read-only DTO, не backend-догадка.", "actual": "Full history отсутствует; accepted last-reason presentation honest; RFL-UI07-1.", "disposition": "Не blocker: acceptance требует last reason, а не full history; 'нет данных' разрешено. Backlog/future DTO."},
    {"id": "RFL-UI07-R1-04", "severity": "P3", "class": "BACKLOG_ONLY", "title": "LfDR last_success_at — in-memory check, не durable receipt", "repro": "providers[lfdr].last_success_at/last_error сбрасываются на restart; UI подписывает 'Последняя успешная проверка', не 'получение'.", "expected": "Различать durable batch и in-memory check; текущая подпись честная.", "actual": "Check label; no durable claim; RFL-UI07-2.", "disposition": "Nonblocking; UI-07 backlog."},
    {"id": "RFL-UI07-R1-05", "severity": "P3", "class": "BACKLOG_ONLY", "title": "IBM P5B adapter/check/job/usage остаётся adapter_not_implemented", "repro": "randomProviderStateInfo всегда adapter_not_implemented для ibm_quantum; compact/state/reserve no fabricated values.", "expected": "P5B/UI-07 переключит на реальные adapter/check/job states; сейчас honest placeholder.", "actual": "Placeholder; no invented reserve/green; RFL-UI07-3.", "disposition": "Nonblocking; explicitly scoped."},
    {"id": "RFL-UI07-R1-06", "severity": "P3", "class": "BACKLOG_ONLY", "title": "Stale tools/ui_qrng_p4_e2e.py не обновлён", "repro": "UI-07 не менял harness; UI-06 RFL-R1-03 остаётся: известные false checks off_no_fake_default/fallback_order/mobile_arrows. Не входит в node/pytest gate.", "expected": "Обновить harness под draft/Save и новые селекторы отдельным test-maintenance.", "actual": "Stale; page_errors не показатель продукта; RFL-UI07-4.", "disposition": "Nonblocking; backlog."},
    {"id": "RFL-UI07-R1-07", "severity": "P3", "class": "BACKLOG_ONLY", "title": "ANU card 'проверено' рядом с 'Последняя проверка: не проверялась'", "repro": "Live-shape providers: anu.state=active, lastCheck отсутствует; badge 'проверено', lastCheck 'не проверялась'.", "expected": "Различить functional activation и ручную проверку подключения.", "actual": "Два смысла проверки рядом; carried from UI-06 RFL-R1-04.", "disposition": "Nonblocking copy/UI-07."}
  ],
  "not_verified": [
    "Production/TMA /api/status с реальным initData и реальные owner values: нет доступа в этой роли; live UI не проверялся.",
    "Реальный deployed 2.58.238 runtime UI: локальный mock DTO на реальных web/index.html + web/app.js + static.",
    "Реальный Telegram client 320/390 (device): Chromium/Playwright и Browser Use на localhost.",
    "P5B IBM adapter/check/job/usage: отдельный этап; UI-07 не закрывает.",
    "stale tools/ui_qrng_p4_e2e.py не является доказательством runtime; RFL-UI07-R1-06."
  ],
  "scope": {
    "product_diff_files": ["web/app.js", "web/index.html"],
    "test_diff_files": ["tests/js/qrng_ui07_provider_block_test.js"],
    "evidence_diff_files": ["plans/features/vmq-onto-01/evidence/qrng-p5-ui/ui07-2026-11-24.md"],
    "backend_api_db_config_param_qrng_service": "no changes",
    "unified_reply": "untouched",
    "new_flags_store_endpoint_llm": "none",
    "user_values_history": "read-only; no writes introduced"
  },
  "render_probe": {
    "scenario": "mocked degraded: ANU/LfDR недоступны, IBM adapter; last_batch ANU; LfDR last_error validation_failed; global last_fallback_reason provider_unavailable; recent_draws with python-random/circuit_open",
    "rows": ["IBM", "ANU", "LfDR"],
    "ibm": ["адаптер не реализован", "Остаток: нет данных · адаптер не реализован", "Последнее получение: нет данных", "Переключение: adapter_not_implemented"],
    "anu": ["недоступен", "Остаток: 5 · расходуется", "Карантин: 2", "Последнее получение: ANU · 1024 значений", "Переключение: provider_unavailable"],
    "lfdr": ["недоступен", "Остаток: 7 · расходуется", "Карантин: 1", "Последняя успешная проверка: LfDR", "Переключение: validation_failed"],
    "global": "Последнее переключение: provider_unavailable",
    "detailsClosed": true,
    "summaryInputs": 0,
    "detailsNetworkDelta": 0,
    "unknownCode": "future_code · причина не описана",
    "missingProviders": "all rows 'нет данных'; no fabricated numbers",
    "overflow": "none at 1440/1280/390/320 (scrollWidth == clientWidth; desktop 15px scrollbar)"
  },
  "commands": [
    {"cmd": "node tests/js/qrng_ui07_provider_block_test.js", "result": "QRNG-UI07-OK"},
    {"cmd": "node tests/js/qrng_ui_state_test.js", "result": "QRNG-UI06-OK"},
    {"cmd": "node tests/js/qrng_p4_random_ui_test.js", "result": "QRNG-P4-UI-OK"},
    {"cmd": "node tests/js/round1037_random_source_test.js", "result": "MCA10A-RANDOM-OK"},
    {"cmd": "pytest tests/test_webapp_js_unit.py tests/test_mca10a_random_source_js_round1037.py -q", "result": "48 passed (TIKTOKEN_CACHE_DIR workaround for session temp; environment-only)"},
    {"cmd": "node --check web/app.js", "result": "OK"},
    {"cmd": "git diff --check 93a06c1f7..HEAD", "result": "OK"},
    {"cmd": "new UI07 test against base 93a06c1f7 app.js", "result": "fails: TypeError Cannot read properties of undefined (reading 'call') — randomProviderSummaries absent on base"},
    {"cmd": "mutation: ANU always uses lastFallback", "result": "killed: circuit_open attributed to ANU; expected null at qrng_ui07_provider_block_test.js:244"},
    {"cmd": "mutation: last_batch for any provider", "result": "killed: ANU/LfDR last success assertions fail"},
    {"cmd": "mutation: IBM reserve zero", "result": "killed: IBM reserveText expected 'нет данных'"},
    {"cmd": "Playwright real assets + mocked DTO 1440/1280/390/320", "result": "3 rows, details closed, summary inputs 0, details network delta 0, no overflow, pageerror/consoleErrors []"},
    {"cmd": "Browser Use independent 1440/1280/390/320", "result": "same rows/layout/details; no overflow; secret only in expanded details; no console/page failure observed"},
    {"cmd": "python tools/ui_qrng_p4_e2e.py", "result": "not re-run; unchanged stale harness RFL-UI07-R1-06/RFL-UI06-R1-03"}
  ],
  "critical": [],
  "rfl": [
    "RFL-UI07-1: full per-provider historical switch record is absent in DTO; last attributable reason is shown, 'нет данных' otherwise. Full history is NOT required by current acceptance; future read-only DTO if owner asks. Not a blocker.",
    "RFL-UI07-2: LfDR last_success_at/last_error are in-memory health; UI labels as check, not durable batch. Backlog.",
    "RFL-UI07-3: IBM real adapter/check/job/usage remains P5B; UI keeps adapter_not_implemented, no invented reserve/green. Backlog/UI-07.",
    "RFL-UI07-4: stale tools/ui_qrng_p4_e2e.py; test-maintenance, not in node/pytest gate.",
    "RFL-UI07-R1-01/02: global ANU-scoped last switch line and IBM adapter-as-switch are nonblocking copy/semantics; do not present as global historical truth.",
    "RFL-UI07-R1-04/07: LfDR in-memory check and ANU 'проверено'/'не проверялась' wording; UI-06 backlog carried.",
    "UI-06 RFL-R1-01/02/04/05/06 remain nonblocking backlog; UI-06 remains VERIFIED."
  ],
  "next_action": "Orchestrator/PM may bind QAN-REC-UI-07 VERIFIED; UI-06 stays VERIFIED; keep whole QRNG/P5 open. Carry RFL-UI07-1..4 and R1-01/02/04/07 as backlog/UI-07; no deploy/release/live claim from this review."
}

## 1. Acceptance

- Compact adaptive block: three rows IBM/ANU/LfDR in canonical order, repeat(auto-fit, minmax(220px, 1fr)); one column at 390/320, no horizontal overflow; details below, closed by default.
- Each row shows factual state, consumable reserve, quarantine (if >0), last receipt/check, last switch code + Russian label; missing data is honest 'нет данных', not 0.
- IBM remains adapter_not_implemented; reserve 'нет данных'; no green/invented values. The detailed cards/keys/diagnostics are inside closed details; summary has no inputs/secret fields.
- Global 'Последнее переключение' line is present; see nonblocking R1-01: its source is ANU-scoped last_fallback_reason, so the label overclaims global history. Per-provider rows are the attributable acceptance fields and remain honest.

## 2. Attribution correctness

- The UI does not use recent_draws[].fallback_reason for per-provider reasons; test case (b) includes a deliberate draw row and asserts no per-provider reason.
- ANU uses last_fallback_reason/at only when ANU state is degraded/quota/unconfigured/unavailable/disabled; LfDR uses its own in-memory last_error/last_failure_at; IBM uses adapter state; current blocker only for resolved_primary, with no historical time. Unknown code shows raw code + 'причина не описана'.
- This matches the conservative attribution boundary. The global line is the only overclaim (R1-01); the per-provider rows do not fabricate a foreign provider's reason.

## 3. Tests and falsification

- Node UI07/UI06/P4/round1037 all green; pytest 48 passed; node --check and diff --check clean.
- Base 93a06c1f7 fails the new test at randomProviderSummaries (TypeError), confirming the feature did not exist.
- Mutations killed: ANU always uses lastFallback (false circuit_open on ANU), last_batch used for any provider, IBM reserve forced to 0. The test exercises real app methods, not grep.
- The stale P4 Python harness is not part of node/pytest gates; it remains a known test-maintenance item (R1-06). No assertions were weakened; UI07 test has deliberate negative cases for no-data, unknown code, draw-journal non-attribution, and secret containment.

## 4. Visual gate

- Playwright on real web/index.html + web/app.js + static, mocked DTO: 1440x900 (vw 1440, cw/sw 1425), 1280x800 (1265/1265), 390x844, 320x700; 3 rows; details closed; summary inputs 0; details network delta 0; pageerror/consoleErrors []; no horizontal overflow.
- Browser Use independent Chromium: same rows/layout at four viewports; details expand without network; secret field becomes visible only after expansion; no console/page failure observed.
- Checked degraded, unknown-code and missing-providers states: unknown shows raw code + 'причина не описана'; missing shows 'нет данных' without invented numbers; no page errors.
- Screenshots were temporary in WorkspaceData/runs/... and are cleaned after review; measurements/text are preserved here, not binary copies.

## 5. Limits

Production/TMA /api/status with real initData, real owner values and a real Telegram device were not checked (no access in this role; SSH/prod forbidden by task). The visual proof is a mocked preprod shape on real assets, not a live production UI claim. UI-07 does not close IBM P5B, full per-provider history, or UI-06 backlog.

## 6. Verdict

QAN-REC-UI-07 can be bound VERIFIED: the compact adaptive block, per-provider state/reserve/last success/attributable last reason, IBM honest placeholder, closed detailed/secret block, mobile layout and no network on expansion are implemented and independently verified. QAN-REC-UI-06 remains VERIFIED; whole QRNG/P5 is not closed. RFL-UI07-R1-01/02 and RFL-UI07-1..4 are nonblocking backlog/UI-07 residuals; no blocker found.
