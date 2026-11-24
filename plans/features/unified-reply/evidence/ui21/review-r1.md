# UR-21 UI-21 — независимое ревью r1

- Reviewer: independent subagent; модель DeepSeek V4.1 Flash 1017 (opencode-go/deepseek-v4.1-flash).
- Дата: 2026-11-24, +12:00.
- Режим: read-only; product/tests/plans не редактировались. Без SSH/prod/LLM/deploy/release; live production UI не проверялся.
- Кандидат: fix/ur-21-ui, base b054b8d35 (merge QRNG UI-07 + UR main), tip 8cf500325; product/test aec594fa7, evidence 284dba92c; branch remote совпадает, worktree clean.
- Source: PM plan plans/features/unified-reply/evidence/ur-23/next-ui21-2026-11-24.md; map ui21_plan_2026_11_24; rows UR-21.02–21.18 (14) + UI parts UR-12.1/12.4.

JSON verdict:

{
  "review": "UR-21 UI-21 honest settings and inspector semantics",
  "verdict": "APPROVED_WITH_PARTIAL_ROWS",
  "verdict_scope": "UI presentation rows; no whole UR-C close; not a release/deploy/live approval",
  "base": "b054b8d35cfacc5df351511c5a50116d97dbe25e",
  "tip": "8cf500325d5349db72bfc3069d86b690b655a0bb",
  "product_test_commit": "aec594fa763e5244d57c8b760be4eebb742f794a",
  "branch": "fix/ur-21-ui",
  "branch_remote_matches": true,
  "worktree_clean": true,
  "row_status": {
    "UR-21.02": "VERIFIED",
    "UR-21.03": "VERIFIED",
    "UR-21.04": "VERIFIED",
    "UR-21.05": "VERIFIED",
    "UR-21.06": "VERIFIED-UI",
    "UR-21.07": "VERIFIED-UI",
    "UR-21.08": "VERIFIED-UI",
    "UR-21.09": "VERIFIED",
    "UR-21.10": "VERIFIED",
    "UR-21.11": "PARTIAL/REVIEW",
    "UR-21.12": "VERIFIED-UI",
    "UR-21.14": "VERIFIED-UI",
    "UR-21.16": "VERIFIED",
    "UR-21.18": "PARTIAL/REVIEW",
    "UR-12.1": "VERIFIED-UI",
    "UR-12.4": "VERIFIED-UI"
  },
  "blockers": [],
  "partial_rows": [
    "UR-21.11: current turn inspector shows code+label; legacy context-diagnostics path has counts but no reason_code, so the UI honestly says 'не зафиксировано'. RFL-UI21-6.",
    "UR-21.18: UI shows actual output reserve and labels ratio as technical; CHAT_BUDGET_RESERVE_RATIO remains editable/backend-active, model-aware physical replacement not proven. RFL-UI21-1."
  ],
  "nonblocking": [
    {"id": "RFL-UI21-1", "severity": "P2", "class": "PARTIAL_ROW", "title": "CHAT_BUDGET_RESERVE_RATIO still backend/editable; actual reserve is only displayed", "source": "UR-21.18 literal model-aware replacement vs UI-21 presentation scope", "repro": "services/model_capacity.py still reads reserve ratio; direct limits shows 'Технический резерв вывода' input enabled; inspector displays budget.output_reserve=12800. No backend replacement in diff.", "expected": "Either backend contract change for model-aware reserve, or row explicitly narrowed/accepted as UI-presentation-only.", "actual": "UI honest, backend ratio remains; row cannot be VERIFIED literally.", "disposition": "PARTIAL/REVIEW for 21.18; no blocker for other UI rows."},
    {"id": "RFL-UI21-2", "severity": "P2", "class": "BACKLOG_ONLY", "title": "Depth/hops/TTL/map parameters remain active backend knobs", "source": "RFL-UI21-2; PM UI-21 is presentation-only", "repro": "CHAT_THREAD_MAX_DEPTH, CHAT_BRANCH_CONTEXT_HOPS, RUNNING_SUMMARY_TTL_MINUTES, CHAT_MAP_PARTICIPANTS_HOURS remain in param catalog/consumers; UI labels/advanced placement only.", "expected": "UI-21 owns presentation; literal backend semantics need a separate contract.", "actual": "UI labels/actual depth/coverage are honest; backend remains active.", "disposition": "Nonblocking for VERIFIED-UI rows; if literal backend required, rows 21.06/07/12/14 become PARTIAL."},
    {"id": "RFL-UI21-3", "severity": "P3", "class": "BACKLOG_ONLY", "title": "Thread depth >=N branch not asserted by node test", "source": "RFL-UI21-3; code prefixes >= when selection.truncated or depth>=8", "repro": "unified_ui21_test.js fixture has truncated=false, depth=3; it asserts exact '3'. A mutation ignoring truncated/>=8 would survive; visual builder reports >=3 but no test.", "expected": "Add a fixture with truncated=true and source_ids bounded to assert >=N; keep no invented exact count.", "actual": "Code handles; test gap only.", "disposition": "Nonblocking test improvement."},
    {"id": "RFL-UI21-4", "severity": "P3", "class": "BACKLOG_ONLY", "title": "Fill ratio is UI-hidden, not literally removed from backend registry/permission/API", "source": "UR-12.1/21.08 literal removal vs UI scope", "repro": "web UI has no input/groups/search for limits.chat_context_fill_ratio; services/param_catalog.py registry/permission and /api/config still carry the key; value/override preserved.", "expected": "UI-21 row requires removal from user setting/UI form; backend compatibility key may remain. Literal API/registry deletion would be a separate contract.", "actual": "UI hiding verified; backend key remains. No value reset.", "disposition": "VERIFIED-UI for 12.1/21.08; RFL if literal backend removal is demanded."},
    {"id": "RFL-UI21-5", "severity": "P3", "class": "BACKLOG_ONLY", "title": "Stale tools/ui_urf_visual_e2e.py and pre-existing mod_time assertion", "source": "RFL-UI21-5; not in node/pytest gate", "repro": "tools/ui_urf_visual_e2e.py /api/config mock lacks modules registry; tests/js/ur_ui_settings_test.js has pre-existing mod_time failure on base; neither changed by UI-21.", "expected": "Separate test-maintenance update; no product blocker.", "actual": "Known pre-existing/stale; not used as product proof.", "disposition": "Backlog."},
    {"id": "RFL-UI21-6", "severity": "P2", "class": "PARTIAL_ROW", "title": "Legacy context-diagnostics has no reduction reason code", "source": "UR-21.11 literal visible reduction reason vs legacy DTO", "repro": "direct/context-diagnostics exposes excluded_low_priority/physical_overflow counts only; turn inspector uses selection.dropped reason_code when present, otherwise 'Сокращение: не зафиксировано'. Current turn fixture shows budget_exceeded, legacy path does not.", "expected": "Current turn: code+label (done). Legacy path: honest not recorded or separate read-only DTO field if reason is mandatory.", "actual": "UI honest; legacy reason unavailable; 21.11 partial.", "disposition": "PARTIAL/REVIEW for legacy; no invented reason."}
  ],
  "not_verified": [
    "Production/TMA /api/direct/turn-diagnostics and /api/config with real initData; no live UI/owner values.",
    "Literal backend model-aware reserve replacement (UR-21.18).",
    "Literal backend key/API/registry deletion of CHAT_CONTEXT_FILL_RATIO; only UI hiding is verified.",
    "Legacy context-diagnostics reason code (UR-21.11).",
    "Live Telegram device 320/390; Playwright/Browser Use localhost only."
  ],
  "scope": {
    "product_diff_files": ["web/app.js", "web/index.html"],
    "test_diff_files": ["tests/js/unified_ui21_test.js", "tests/test_webapp_js_unit.py"],
    "evidence_diff_files": ["plans/features/unified-reply/evidence/ui21/builder-2026-11-24.md", "plans/features/unified-reply/evidence/ui21/visual-ui21-2026-11-24.json"],
    "backend_api_db_config_param_qrng_ur_backend": "no changes",
    "unified_reply_backend": "untouched",
    "new_flags_store_endpoint_llm": "none",
    "user_values": "read-only presentation; values/overrides preserved"
  },
  "tests": {
    "node_ui21": "UNIFIED-UI21-OK",
    "existing_js": "UR-F-STEP3-OK, ASAP7-F2-DIRECT-UI-OK, ASAP3-DIRECT-CONTEXT-OK, CFG04-FORMS-OK, METHODS-DUP-KEYS-OK, VUE-MOUNT-OK",
    "pytest_49": "49 passed",
    "pytest_52": "52 passed",
    "node_check": "OK",
    "diff_check": "OK",
    "base_red": "new test against b054b8d35 fails: UR-21.08/12.1 fill ratio hidden expected true, actual undefined",
    "mutations": "fill-visible killed; fake-zero killed; readonly mutation survived only because __uiReadonly redundant guard also blocks; unknown-code test target not the UR switch helper",
    "test_limitations": ">=N/truncated depth and legacy reason code are not covered; RFL-UI21-3/6"
  },
  "visual": {
    "tools": ["Playwright", "Browser Use"],
    "viewports": ["1440x900", "1280x800", "390x844", "320x700"],
    "reduced_motion": "Playwright emulateMedia reduce",
    "no_overflow": "cw==sw at all viewports; desktop cw 1440/1280, mobile exact 390/320",
    "fill_ratio": "absent from DOM/text at all viewports",
    "active_limit": "limits.chat_global_context_limit input enabled value 200",
    "legacy_disabled": "limits.chat_global_context_max_chars and limits.chat_budget_map_ratio disabled; legacy badges 'legacy' after opening advanced",
    "inspector": "настройка 200 · доступно 25 · в окне 40 · вошло 12; depth 6/3; reserve 12800/0.1/110000; coverage/TTL/newer; reduction budget_exceeded + label + 3 шт.",
    "direct_used": "настройка 200 · фактически 12 · резерв 12800 · сокращено 2",
    "memory": "summary_max_window_messages and summary_window_hours present; fill ratio absent",
    "errors": "pageerror=[]; consoleErrors=[] in Playwright; Browser Use 1440/390 collectors empty",
    "browser_use_limits": "real browser 1440 screenshot/measurements: no overflow, active limits tab, no fill ratio, active limit enabled",
    "browser_use_mobile": "390 memory/inspector: cw==sw, no page errors, inspector lines visible"
  },
  "falsification": {
    "base_red": "yes",
    "mutations_killed": ["fill_visible", "fake_zero"],
    "mutations_survived": ["readonly_guard_removed (redundant __uiReadonly path)"],
    "notes": "No tautologies: test requires real web/app.js and reads actual methods; static markup checks are supplementary."
  },
  "rfl": [
    "RFL-UI21-1: reserve ratio backend/active; UR-21.18 PARTIAL/REVIEW; UI shows actual reserve.",
    "RFL-UI21-2: depth/hops/TTL/map backend active; UI presentation-only; no blocker, literal backend would need separate contract.",
    "RFL-UI21-3: >=N depth test gap; add truncated fixture.",
    "RFL-UI21-4: fill ratio UI-hidden only; backend registry/permission/API remains; values/overrides preserved.",
    "RFL-UI21-5: stale e2e and pre-existing mod_time; test-maintenance.",
    "RFL-UI21-6: legacy reduction reason missing; UR-21.11 PARTIAL; no invented reason."
  ],
  "next_action": "PM may bind VERIFIED/VERIFIED-UI for the 14 UI presentation rows; keep UR-21.11 and UR-21.18 PARTIAL/REVIEW; do not close whole UR-C. If literal backend reserve or fill-ratio API removal is required, open a separate backend contract. No deploy/release/live claim."
}

## 1. Scope and static boundary

- Diff b054b8d35..8cf500325: web/app.js, web/index.html, tests/js/unified_ui21_test.js, tests/test_webapp_js_unit.py, evidence only. No services/web API/DB/param_catalog/QRNG/Unified Reply backend change.
- Fill ratio is hidden from config groups/search and has no input; backend key/permission remains for compatibility (RFL-UI21-4). Values/overrides are preserved; no load-time write.
- Legacy/compat numeric fields are actually disabled in the rendered form (max chars, budget map), not merely labeled. Debug/safety/legacy keys move to Advanced; legacy/no-op badges come from item.eff and appear after opening Advanced.
- Summary trigger text is the honest watermark/eviction explanation; TTL is labeled technical storage, not memory lifetime.

## 2. Implemented semantics

- UR-21.02: direct limits title/description says soft first-read boundary; direct status line and turn inspector show setting 200 vs actually used 12, available/window/included counts.
- UR-21.03/21.04/21.05/21.09/21.10/21.12/21.16: titles/descriptions, Advanced placement and read-only flags match the row intent; backend effective-meta legacy/no-op status is not replaced by UI.
- UR-21.06/21.07/21.14: actual branch depth and UID/alias identity note are shown; hops/map/depth remain backend parameters (RFL-UI21-2). UI is presentation-only by plan.
- UR-21.11: current turn selection shows reduction reason code + human label + count; legacy context-diagnostics has no reason code and honestly says not recorded (RFL-UI21-6, partial).
- UR-21.18: actual output reserve 12 800 and setting ratio 0.1 are both visible in the inspector; the ratio remains editable/backend-active and was not replaced by a model-aware physical reserve (RFL-UI21-1, partial).
- UR-12.1/21.08: fill ratio hidden from UI groups/search; this is UI hiding, not literal backend key deletion.
- UR-12.4: coverage dates, TTL, window count and newer-replies comparison come from existing selection blocks; no invented status.

## 3. Tests and falsification

- node tests/js/unified_ui21_test.js -> UNIFIED-UI21-OK; UR-F/ASAP7/ASAP3/CFG04/method-duplicate/vue-mount JS suites green; node --check and git diff --check clean.
- pytest 49 passed; targeted UR-12/UR-F pytest 52 passed.
- Base b054b8d35 RED: new test fails at fill ratio hidden expected true, actual undefined.
- Mutations: making fill ratio visible is killed; faking a zero when counts absent is killed; removing only the UI21 readonly early return survives because the normalized __uiReadonly guard also blocks it (redundant safety, not a product pass). Unknown-code path is covered by turnCodeText; the test does not cover the >=N truncated-depth branch (RFL-UI21-3).
- No existing assertions weakened; only a new pytest entry is added. The legacy no-reason and backend reserve gaps are recorded, not hidden by test changes.

## 4. Visual gate

- Playwright on real web/index.html + web/app.js + static with honest mocked config/turn/context DTOs: 1440x900, 1280x800, 390x844, 320x700; reduced-motion emulation; cw==sw at all; no pageerror/console errors.
- Direct limits: fill ratio absent from DOM/text; global limit 200 enabled; legacy max chars disabled; budget map disabled; legacy badges after Advanced; labels and TTL/map/depth text visible.
- Inspector: setting 200, available 25, window 40, included 12; depth 6 / 3 messages; reserve 12 800 / 0.1 / 110 000; coverage/TTL/newer; reduction budget_exceeded + Russian label + 3 items; direct status line setting 200 / actually 12 / reserve 12 800 / reduced 2.
- Memory: summary max window and hours inputs present; fill ratio absent; no horizontal overflow.
- Browser Use independent real browser at 1440 (limits) and 390 (inspector/memory): active limits tab, no fill ratio, no overflow, collectors empty; mobile surface capture shows the same narrow layout.
- Mocked DTO only; production/TMA was not available. No live production UI claim.

## 5. Verdict

The web presentation layer is approved for the UI rows listed as VERIFIED/VERIFIED-UI. UR-21.11 (legacy reduction reason) and UR-21.18 (model-aware reserve replacement) remain PARTIAL/REVIEW and cannot be bound VERIFIED from this web-only diff. UR-12.1/21.08 are UI-verified as removal from user settings/search, but not as literal backend/API key deletion. No whole UR-C closure, no release/deploy, no owner QA. RFL-UI21-1..6 remain visible backlog/partial rows.
