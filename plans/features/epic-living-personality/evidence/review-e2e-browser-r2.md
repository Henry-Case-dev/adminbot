# Independent review r2 — durable Telegram Web transport (bounded delta)

Status: NEEDS_FIXES (one blocking residual in the F3 mapping; F1/F2 and the
F4-F8/R1 spot-checks otherwise pass). Read-only review: no product, test or
shared-plan edit; no live browser launch, no login, no deploy. Reviewer is not
the builder.

## Identity and delta

- Worktree: `...\WorkspaceData\worktrees\c742e4de9e92c489\TELEGRAM-E2E-TRANSPORT-BROWSER-8a2207da3a5e-d46a3112`
- Candidate HEAD: `9469bc7db0ef79eb74ab33eb67694828c8608dc6`
- Base: `013ebf59431ba848757d0ef8de3195bbf0634ca0`
- Previous reviewed candidate: `138ac4a1c8619a26f4b76cdb0f98f05c7908925b`; review r1 evidence `1eed0c681a0dafaa4f90542833409a058ef43225`.
- Delta r1-r2: 20 files, two builder commits (`418d642f9`, `9469bc7db`).
  `git status` clean; no product edits by this review.
- Evidence read as untrusted: `plans/features/epic-living-personality/evidence/telegram-e2e-browser-transport.md` (r2 section present).

## Commands actually run

```
py -3 -m pytest tests/test_telegram_e2e_browser.py tests/test_telegram_e2e_gateway.py \
  tests/test_telegram_e2e_runner.py tests/test_telegram_e2e_browser_gateway.py -q -rs
# 186 passed, 2 skipped
# SKIPPED test_telegram_e2e_browser_gateway.py:1058 live browser smoke (opt-in)
# SKIPPED test_telegram_e2e_runner.py:548 real Telethon vote test (telethon not installed)

py -3 -m compileall -q tools/telegram_e2e   # exit 0

py -3 -m tools.telegram_e2e --transport telethon whoami
# argparse: argument --transport: invalid choice: 'telethon' (choose from 'browser', 'auto'), exit 2

py -3 -m tools.telegram_e2e.gateway_cli --mode ssh status
# transport_retired / reason=telethon_retired / exit 2 (no network, no relay)

py -3 -m tools.telegram_e2e.gateway serve
# "the Telethon Telegram E2E gateway is retired", exit 2

py -3 -m tools.telegram_e2e diagnose --skip-browser
# telethon_state=retired, recommended_transport=start_browser_runner, no MTProto probe
```

Pure probes (temp script outside the repo, removed after): `TRANSPORTS`,
`normalize_transport`, `open_transport`, `build_client`, `map_error`,
`classify_transport_exception`, profile paths, scenario `$ref`, BOM/bytes.
No live browser was launched; no Telegram send; no deploy.

## RED/GREEN per finding

### F1 — Telethon/MTProto execution path — GREEN (with non-blocking residue)

- `TRANSPORTS = ("browser", "auto")`; `normalize_transport("telethon")` raises
  `ValueError("transport must be one of: browser, auto")`; `--transport
  telethon` is rejected by argparse with the exact message above.
- `open_transport` has no `open_telethon` parameter; `connect_client` is gone
  (`assert not hasattr(client_mod, "connect_client")` in the suite);
  `build_client()` raises `TransportRetired`; `gateway serve` exits 2;
  `gateway.main(["login"])` is an argparse error; `relay`/`_connect_gateway`
  are gone; `--session/--proxy/--max-flood-*` are gone from the CLI.
- `--mode ssh` still exists as a `gateway_cli` choice but `GatewayClient`
  raises `TransportRetired` before any socket/network; the CLI prints a typed
  `transport_retired` response (exit 2). `SshSettings`, `load_ssh_settings`,
  `find_deploy_commands`, `_read_deploy_fields` and the `--mode ssh` flag
  remain as dead residue; they cannot connect or send. Non-blocking cleanup,
  but it means "ssh-mode gone" is not literally true.
- `_transport_plan` retains an unreachable `if requested == "telethon"` branch;
  `diagnostics.py` retains `TELE_READY`, `TELE_REVOKED`,
  `TELE_CREDENTIALS_MISSING`, `FIX_CREDENTIALS` and unreachable branches.
  No `USE_TELETHON` constant/recommendation remains; the CLI probe always
  returns `retired`. Non-blocking dead-code/doc residue.

### F2 — `check` second browser — GREEN

`_run_check` now takes `ProcessLock(config.lock_path)` first; on failure it
queries `AUTH_STATUS` over the local IPC (`_runner_client`) and returns
`busy` + `details.reason=runner_active` (exit 6) if IPC is dead; it never
constructs `BrowserRuntime` on that branch. Tests
`test_check_queries_running_runner_instead_of_second_browser` and
`test_check_returns_runner_active_when_ipc_does_not_answer` pass, and the
second test monkeypatches `BrowserRuntime` to prove it is not touched. The
runbook and skill now use `gateway_cli --mode local auth-status` while the
runner is live and reserve `check` for a stopped runner. The old second-browser
path is unreachable when the lock is held.

### F3 — failure mapping — PARTIAL; BLOCKING residual

GREEN (primitive path, verified):
- `map_error(playwright TimeoutError)` -> `network_unavailable`,
  `details.reason=transient_network`, retryable=True.
- `map_error(OSError)` -> `network_unavailable`, `transient_network`,
  retryable=True.
- `map_error(missing-executable PlaywrightError)` -> `network_unavailable`,
  `details.reason=chromium_missing`.
- `classify_transport_exception(missing-executable PlaywrightError, phase=launch)`
  -> `chromium_missing`; `phase=navigate` timeout -> `web_loading`.

RED (real launch path): when Chromium is missing, `BrowserSession.open`
wraps the Playwright error in
`BrowserUnavailable("the browser could not be opened (Error); check the CDP endpoint or the dedicated profile")`
(`browser.py:open`). `BrowserRuntime.start`/`probe` pass that wrapper to
`classify_transport_exception`; the wrapper text contains no "executable", the
cause is not inspected, and phase is `launch`, so the result is
`profile_corrupted`, not `chromium_missing`. Probe result:
`classify_transport_exception(BrowserUnavailable(<generic message>), phase="launch").reason == "profile_corrupted"`
and `map_error(wrapper)` reports `reason=transport_unavailable`. The new test
`test_missing_chromium_executable_is_not_profile_corrupted` calls the pure
classifier with the *unwrapped* Playwright error, so a wrong/wrapped
implementation still passes. This is the one remaining blocking defect: the
owner-facing `check`/`serve` path still reports `profile_corrupted` when
Chromium is not installed, which points at the durable profile instead of the
missing browser and contradicts the r2 acceptance item.

Minimal fix: classify the cause chain (walk `exc.__cause__`/`__context__` in
`classify_transport_exception`, or preserve the executable signal when
`BrowserSession.open` wraps), and add a test through
`BrowserRuntime.start`/`_transport_failure` with a wrapped Playwright error.

### F4 — profile root — GREEN

`resolve_browser_profile_dir` now requires the resolved path to be inside
`adminbot_e2e_home()` after the repo/temp checks. Probes:
`%LOCALAPPDATA%\AdminbotE2E\profile` accepted; the owner's personal Chrome
`User Data`, `C:\Windows\Temp\e2e-profile`, and any path outside the root are
refused with `SafetyError`; `paths.temp_roots()` adds Windows system Temp.
`test_profile_outside_canonical_root_is_refused` covers both. Non-blocking:
`ADMINBOT_E2E_HOME` itself is still an operator-set root (by design).

### F5 — click-by-text adapter — GREEN

`telegram_web.py` now collects exact label matches per selector container,
raises on duplicate matches without clicking, and only clicks the single exact
match. `test_telegram_web_click_by_text_clicks_exact_label_only` covers exact
click, missing label, duplicate refusal and no click on duplicate. This is a
real adapter-level oracle, not only gateway delegation.

### F6 — BOM/mojibake — GREEN

`tests/test_telegram_e2e_runner.py` now starts without a BOM
(`b'"""'`), and lines 497/503 contain the correct UTF-8 bytes for the Cyrillic
"da"/"net" literals; the assertion checks the restored value. The two CLI
tests now use `--transport browser`.

### F7 — evidence claims — mostly GREEN, minor residue

Corrected: skip reasons (live smoke + historical Telethon vote test), pinned
profile root, extra `ADMINBOT_E2E_ALLOWED_CHAT_IDS` explicitly described as
unreachable by design, code-enforced Telethon removal described. Residue:
evidence section 7 still says "Run `browser_gateway check`" after starting
`serve` (the runbook now correctly says `auth-status`; `check` is safe because
it queries IPC, but the wording is inconsistent); evidence section 5 says the
`TELE_READY` branch was removed while the constant/dead branches remain (see
F1 residue); the skill still has stale "MTProto + browser" and
"Optional MTProto proxy"/old-gateway sections. Non-blocking documentation
cleanup, not a functional path.

### F8 — auth-status authorized — GREEN

`auth_status` now returns `authorized = page_authenticated and identity.verified`
and a separate `page_authenticated`; the mismatch test asserts
`page_authenticated=True`, `authorized=False`, `identity.verified=False`.
`_exit_for_status` also requires both for exit 0.

### R1 — scenario `$ref` selector — GREEN

`assert_scenario_allowed` rejects a `$ref` string in `button_text` or
`button_index` for `click_inline_button`; probes:
`button_text="$m.text"` -> ScenarioError; `button_index="$m.text"` ->
ScenarioError; literal `"OK"` -> allowed. Test covers the `$ref` rejection.
No code/eval channel exists; other `$ref` uses are data (message id, read-only
query) rather than a command.

## Verdict

**NEEDS_FIXES** — blocking: F3-r2 (real launch path still maps missing
Chromium to `profile_corrupted`; the test only covers the unwrapped exception).
Non-blocking residues: F1 `--mode ssh`/`SshSettings` dead code and unreachable
Telethon diagnostics; F7 evidence/skill/help wording.

## Exact owner sign-in procedure I accept (after F3-r2)

1. Isolated tool venv with `tools/telegram_e2e/requirements.txt` (no Telethon)
   and `python -m playwright install chromium`; no runner process running.
2. `python -m tools.telegram_e2e.browser_gateway serve` in a normal terminal;
   a visible Chromium window opens at the canonical Telegram Web surface.
3. The owner signs in manually in that window. No QR token, code, password or
   phone number goes through an agent, prompt, log or evidence; the runner
   does not click login/QR controls.
4. In a second terminal, `python -m tools.telegram_e2e.gateway_cli --mode local
   auth-status` (not `check` while `serve` runs) and require
   `identity.verified=true`, `expected_user_id=9191771888`, and the canonical
   chat title. `browser_gateway check` only with the runner stopped.
5. Keep the runner at logon (Task Scheduler) or running; never start a second
   copy; never clear/delete `%LOCALAPPDATA%\AdminbotE2E\profile`.
6. Agents then run A-H; a missing Chromium must surface as `chromium_missing`
   and a login screen as `login_required`/`profile_missing`, never as
   `not_signed_in` or a network error.

## Still requires the owner's one sign-in (must not be claimed)

A independent subagent against the live loopback runner; B real page-close/
renderer recovery; C real browser-restart persistence of cookies/localStorage/
IndexedDB; D real runner-restart persistence and lock; E a fresh agent session
against the live runner; F OpenCode independence/crash behavior; G live
security rejections in the real page; H real profile persistence and the real
`user_auth`/`tt-global-state` identity shape. Also unverified: real
send/reply/click-by-text/vote/cleanup with real message ids, uploads,
screenshots, and security-notice/revocation presentation.

No live browser launch, sign-in or deploy was performed for this review.