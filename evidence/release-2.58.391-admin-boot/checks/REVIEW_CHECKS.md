# P0-2 admin boot — independent execution checks

Candidate: `c77da96fcb1504278c37b0b88e5086b40494bd10`
Base: `69676d2b273f499c3a795a53ac79a9998b2e0b68` (production 2.58.390)
Worktree: `/scratch/worktrees/b09e23f3a1543f6e/P0-ADMIN-BOOT-2026-12-25-2088fb68fa0e-df9a2035`
Requirements: `plans/owner_inputs/2026-12-25-p0-model-config-secrets-boot.md` §12–13
(performed on 2026-12-25, UTC; no product files / workflow DB / secrets / deployments touched).

## 1. Candidate identity and snapshot consistency

Saved in `candidate_identity_check.txt`.

- `git status --porcelain` in worktree: empty (clean).
- `HEAD` = `c77da96fcb1504278c37b0b88e5086b40494bd10`, parent/base =
  `69676d2b273f499c3a795a53ac79a9998b2e0b68`, branch `p0-admin-boot-2026-12-25`.
- Live `git diff base..HEAD` SHA-256 = snapshot `candidate.diff` SHA-256
  (`018c4ed44a9bb48a6b02300922ebd7104b558a709c8de2e1b49be0c2f388fb7c`).
- All 11 changed files in `changed_files/` are byte-identical to the worktree.
- Changed paths: `services/chat_links.py`, `web/api/access.py`, `web/api/avatars.py`,
  `web/api/chat_links.py`, `web/app.js`, `web/static/boot-watchdog.js`, and 5 test files
  (`tests/test_p0_admin_boot_resilience.py`, `tests/test_p0_admin_boot_ui.py`,
  `tests/test_asap7_chat_lifecycle.py`, `tests/js/p0_admin_boot_resilience_test.js`,
  `tests/js/evol_glass_seam_test.js`).

## 2. Target and adjacent automated checks

All Python commands run from the candidate worktree with
`TMPDIR=/tmp /scratch/r05-venv312/bin/python -m pytest -q ...`.

| Command / target | Result | Exit | Log |
|---|---|---|---|
| `tests/test_p0_admin_boot_resilience.py` | 6 passed, 0 skipped | 0 | `pytest_p0_admin_boot_resilience.txt` |
| `tests/test_p0_admin_boot_ui.py -rs` | 6 passed, 0 skipped (ran 1280×900 and 390×844 parametrizations, real Chromium) | 0 | `pytest_p0_admin_boot_ui.txt` |
| `tests/test_asap7_chat_lifecycle.py` | 22 passed | 0 | `pytest_test_asap7_chat_lifecycle.txt` |
| `tests/test_chat_links_ui_e2e.py` | 4 passed (real Chromium) | 0 | `pytest_test_chat_links_ui_e2e.txt` |
| `tests/test_webapp_api.py -k "access_chats or chats"` | 2 passed, 171 deselected | 0 | `pytest_test_webapp_api_chats.txt` |
| `tests/test_audit_combined_round1_fixes_2026_12_23.py -k "link or chats or access"` | 6 passed, 11 deselected | 0 | `pytest_test_audit_combined_round1_fixes.txt` |

Node checks (`node tests/js/<file>` from candidate worktree, Node v22.24.0):

| File | Exit | Log |
|---|---|---|
| `p0_admin_boot_resilience_test.js` | 0 | `js_p0_admin_boot_resilience_test.txt` |
| `evol_glass_seam_test.js` | 0 | `js_evol_glass_seam_test.txt` |
| `r05_perf_entry_test.js` | 0 | `js_r05_perf_entry_test.txt` |
| `speech_core_scope_ctx_test.js` | 0 | `js_speech_core_scope_ctx_test.txt` |
| `app_methods_dup_keys_guard_test.js` | 0 | `js_app_methods_dup_keys_guard_test.txt` |
| `round1025_scope_selector_test.js` | 0 | `js_round1025_scope_selector_test.txt` |
| `ui_false_403_toast_test.js` | 0 | `js_ui_false_403_toast_test.txt` |
| `admin_ui_r2_ascii_addendum_test.js` | 0 | `js_admin_ui_r2_ascii_addendum_test.txt` |
| `admin_ui_r2_corrective_03_test.js` | 0 | `js_admin_ui_r2_corrective_03_test.txt` |
| `admin_ui_r2_corrective_04_cogmap_test.js` | 0 | `js_admin_ui_r2_corrective_04_cogmap_test.txt` |
| `admin_ui_r2_corrective_04_heartbeat_test.js` | 0 | `js_admin_ui_r2_corrective_04_heartbeat_test.txt` |
| `admin_ui_r2_corrective_04_r0403_test.js` | 0 | `js_admin_ui_r2_corrective_04_r0403_test.txt` |
| `admin_ui_r2_corrective_04_test.js` | 0 | `js_admin_ui_r2_corrective_04_test.txt` |
| `admin_ui_r2_corrective_test.js` | 0 | `js_admin_ui_r2_corrective_test.txt` |
| `admin_ui_r2_effect_fidelity_test.js` | 0 | `js_admin_ui_r2_effect_fidelity_test.txt` |
| `admin_ui_r2_full_migration_test.js` | 0 | `js_admin_ui_r2_full_migration_test.txt` |
| `admin_ui_r2_live_fix_03_test.js` | **1** | `js_admin_ui_r2_live_fix_03_test.txt`, baseline attribution in `js_admin_ui_r2_live_fix_03_test_baseline.txt` |
| `admin_ui_r2_round2_regressions_test.js` | 0 | `js_admin_ui_r2_round2_regressions_test.txt` |

`admin_ui_r2_live_fix_03_test.js` fails on assertion
`dispose clears pending programmatic scroll reset timer/flag`. Attribution:
both `web/static/neural/neural-scene.js` and the test file are byte-identical between
base and candidate (SHA-256 `893fa492…`), and the same regex fails on the base blob
(the `_clearProgrammaticScrollReset()` call is 841 chars after `dispose = function () {`
while the test regex allows 700). This is a pre-existing stale test on unchanged base
code, not a regression from the candidate diff.

Note on candidate test edits: `tests/test_asap7_chat_lifecycle.py` was updated to pass
`display=True` for the enriched-title assertion (default boot request now intentionally
never calls Telegram), and `tests/js/evol_glass_seam_test.js` adds
`web/api/avatars.py`/`web/api/chat_links.py` to its allowlist of non-glass API changes.
Both edits are consistent with the declared contract; the independent checks above show
passing results.

## 3. Independent rendered-UI checks (Playwright/Chromium)

Script: `run_ui_checks.py` (kept outside product tree). Run:

```
cd /workspace/adminbot/evidence/review-source-inputs-p0-admin-boot-2026-12-25/checks
TMPDIR=/tmp /scratch/r05-venv312/bin/python run_ui_checks.py
# exit 0
```

Method: local HTTP server rooted in the candidate worktree serving real
`web/index.html`, `web/app.js`, `web/static/*`; only `/api/*` responses are replaced by
Playwright route stubs. Chromium `/usr/bin/chromium` (`--no-sandbox --disable-gpu`),
`TMA_STUB` synthetic Telegram WebApp initData in sessionStorage only (no real
Telegram/LLM/network). Each case records DOM state, bounding boxes, `scrollWidth` vs
`innerWidth`, boot stage, page errors, timings and screenshots.

Summary from `ui/ui_checks_report.json`: **11/11 PASS**, exit 0.

| Case | Viewports | Result | Key measured facts |
|---|---|---|---|
| normal_load | 1440×900, 1280×900, 390×844, 320×568 | PASS | app-ready 0.62–0.72 s; `scrollWidth == innerWidth` at all sizes; 0 header control overlaps; scope "Audit Chat" visible at ≥390; mobile scope panel opens and stays within viewport |
| hanging_secondary_chat_links | 1440×900, 390×844 | PASS | shell app-ready in 0.63–0.67 s while `/api/access/chat_links` never responds; loading state visible; bounded error appears (`сервер не ответил вовремя — нажмите «Обновить»`), shell stays `app-ready`; no overflow |
| hanging_me_stage_retry | 390×844, 320×568 | PASS | retry banner at 7.40–7.49 s (7 s bounded timeout); text names `этап: данные пользователя` + `сервер не ответил вовремя`; `authLocked=true` on failure; after server recovers, real button click re-initializes and reaches shell stage with `me` and chats loaded |
| server_http500_retry | 390×844 | PASS | `/api/me` 500 → `Не удалось проверить вход ... HTTP 500, этап: данные пользователя`; `authLocked=true`; no JS exceptions; retry after 200 recovers |
| network_abort_chats_retry | 390×844 | PASS | `/api/access/chats` aborted → `Не удалось получить доступы: нет связи с сервером (этап: список чатов)`; `authLocked=true`; no JS exceptions; retry recovers |
| repeat_entry_reload | 390×844 | PASS | page reload reaches app-ready/shell stage with context loaded, no errors/overflow |

Screenshots (in `ui/`): `normal_{1440x900,1280x900,390x844,320x568}.png`,
`normal_390x844_scope_panel.png`, `normal_320x568_scope_panel.png`,
`hang_chat_links_{loading,error}_{1440x900,390x844}.png`,
`hang_me_{390x844,320x568}_{error,recovered}.png`,
`http500_me_390x844_{error,recovered}.png`,
`network_abort_chats_390x844_{error,recovered}.png`, `reload_390x844.png`.

Observation (pre-existing, not introduced by candidate): at 320×568
`.scope-trigger` is only ~11 px wide and `.scope-name` is hidden
(`data-header-fit="tight"`), so the header scope button shows no text/icon there.
Verified identical on base `web/app.js` (10.8 px, `nameVisible=false`); the button still
opens the scope panel via click and has `aria-label`/`title`. Recorded in
`ui_checks_report.json` `observations`.

## 4. Security / boundary review of diff

See `security_boundary_review.txt` (diff scans + server RBAC hunks).

- No secrets/PII added to messages, logs, URLs, localStorage/sessionStorage or tests.
  New error strings contain only stage labels, HTTP status and fixed text; no
  response bodies, initData or keys are echoed. Test initData is synthetic (`hash=audit`).
- No auth/RBAC/ACL weakening: `access_chats` keeps `roles_srv.access_for` and the same
  `is_global_admin` / `_CHAT_ROLE_DOMAIN` visibility filter; default `display=false`
  only reads RAM cache and skips Telegram; `display=1` enriches only already-visible
  chats. `list_chat_links` remains fail-closed: non-global admins still require
  `_both_admin` (now concurrent) and timeouts resolve to `False` → no links; global admin
  keeps its existing bypass of Telegram probes.
- Timed Bot API calls (`get_chat` 3 s, display enrichment 4 s, admin probe 4 s) stay
  best-effort or fail-closed; transient timeouts are not cached.
- No public test bypasses/flags added in product code. Test-only stubs are confined to
  tests.
- No infinite automatic reload/retry loop: bounded 7 s boot preflight turns into a stage
  error; user-controlled retry (`Попробовать снова`/`Повторить`) re-runs init in place;
  `window.location.reload()` remains only as the watchdog fallback when the in-app hook
  is unavailable. Retry guard prevents competing duplicate boots.
- Note: `_bootFetchWithTimeout` / `api(timeoutMs)` introduce bounded client timeouts as
  explicitly requested by §12; no retry storm or polling interval added.

## 5. Limitations / what is simulated

- All `/api/*` responses in the independent UI script and in
  `tests/test_p0_admin_boot_ui.py` are local Playwright stubs; backend DB/Telegram/LLM
  are not started. Real Telegram Mini App on Android WebView, real network/proxy
  timeouts, and production deployment were not exercised (out of scope for this
  execution; no production access used).
- Python backend tests monkeypatch Bot API / pools as isolated contract tests.
- The independent UI script did not run against staging/real backend; it proves
  rendered frontend behavior and bounded boot/retry logic against controlled API
  responses, including hanging requests.
- No production keys, secrets, Telegram sessions, deploys or SSH were used.
- This file reports execution facts for the Reviewer; it does not contain an
  independent Reviewer verdict.
