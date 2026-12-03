# Independent review r3 — durable Telegram Web transport (bounded delta)

Status: APPROVED_FOR_RELEASE_PREPARATION. No blocking finding. Read-only
review: no product, test or shared-plan edit; no live browser launch, no login,
no deploy. Reviewer is not the builder.

## Identity and delta

- Worktree: `...\WorkspaceData\worktrees\c742e4de9e92c489\TELEGRAM-E2E-TRANSPORT-BROWSER-8a2207da3a5e-d46a3112`
- Candidate HEAD: `9ec315ed3d1d2e7cff15c01589ddc0c0b5f20fa7`
- Base: `013ebf59431ba848757d0ef8de3195bbf0634ca0`
- Previous reviewed candidate: `9469bc7db0ef79eb74ab33eb67694828c8608dc6`; r2 evidence `168b004e9d0646142cdaced9e2f823c8237430c1`.
- r3 builder commit: `9ec315ed3` "fix(e2e): classify wrapped Chromium launch via cause chain (r3)", 10 files (guards/gateway/CLI/diagnostics/tests/docs/skill). `git status` clean; `git diff --check` exit 0.
- Evidence read as untrusted: `plans/features/epic-living-personality/evidence/telegram-e2e-browser-transport.md` (r3 section present, lines 245+).

## Checks and results

```
py -3 -m pytest tests/test_telegram_e2e_browser.py tests/test_telegram_e2e_gateway.py \
  tests/test_telegram_e2e_runner.py tests/test_telegram_e2e_browser_gateway.py -q -rs
# 186 passed, 2 skipped
# SKIPPED test_telegram_e2e_browser_gateway.py:1133 live browser smoke (opt-in)
# SKIPPED test_telegram_e2e_runner.py:548 real Telethon vote test (telethon not installed)

py -3 -m compileall -q tools/telegram_e2e    # exit 0
git diff --check                             # exit 0
```

No live browser was launched (the runtime tests use a fake session); no live
Telegram action, sign-in or deploy.

### 1. Cause-chain handling — GREEN

`browser_guards._exception_chain` walks `__cause__`/`__context__`, bounded to
8, cycle-safe via an `id` set. `classify_transport_exception` and
`is_transport_exception` now inspect the chain; the executable-missing
signature is matched in any cause.

The two new runtime-level tests:

- `test_runtime_start_missing_chromium_through_wrapped_error` — production
  shape: `BrowserUnavailable("the browser could not be opened (Error)")` with
  `__cause__ = PlaywrightError("Executable doesn't exist ... run playwright install")`;
  `BrowserRuntime.start()` must set `last_failure["reason"] == "chromium_missing"`.
  **GREEN on candidate** (2 passed with the control test).
- `test_runtime_start_genuine_profile_corruption_stays_corrupted` — wrapper
  caused by a plain `RuntimeError("profile is locked or corrupt")` must remain
  `profile_corrupted`. **GREEN on candidate.**

RED/GREEN proof against the previous candidate: a temporary `git archive` of
`9469bc7d` with the new test file overlaid (outside the repo, removed after)
ran the same two tests:

```
FAILED test_runtime_start_missing_chromium_through_wrapped_error
E  assert 'profile_corrupted' == 'chromium_missing'
1 failed, 1 passed, 34 deselected
```

The missing-Chromium test is a real oracle (it fails on the old code); the
corruption control passes on old and new as expected. Cycle probes also
return `profile_corrupted`/no hang for self-cause and mutual-cause cycles.

### 2. `is_transport_exception` chain — GREEN

Probe with `RuntimeError("wrapper")` whose cause is a Playwright
`TimeoutError`: `is_transport_exception` is True; `classify_transport_exception`
returns `transient_network`; `map_error` returns `network_unavailable` with
`details.reason=transient_network`, retryable=True. A wrapped `OSError` and a
direct Playwright timeout behave the same. A wrapped missing-executable error
is classified `chromium_missing` by `classify_transport_exception`; a
`BrowserUnavailable` wrapper on the primitive path reports the accepted
`transport_unavailable`.

### 3. Stale invocation / no live MTProto or SSH path — GREEN

- `gateway_cli --mode ssh status` returns `transport_retired` /
  `reason=telethon_retired`, exit 2; no socket, no relay, no network.
- `GatewayClient(mode="ssh")` is covered by
  `test_ssh_gateway_mode_is_typed_retired` and still raises `TransportRetired`.
- `python -m tools.telegram_e2e --transport telethon whoami` is rejected by
  argparse: `argument --transport: invalid choice: 'telethon' (choose from
  'browser', 'auto')`, exit 2.
- Grep of `tools/telegram_e2e` finds no `paramiko`, `_ssh_roundtrip`,
  `connect_client`, `open_telethon`, `load_ssh_settings`, `SshSettings` or
  `USE_TELETHON`; the r3 cleanup removed the dead SSH client and the
  unreachable diagnostic branches. `gateway serve` remains exit 2 retired;
  `diagnostics` constants `TELE_NOT_AUTHORIZED`/`TELE_SESSION_MISSING` remain
  as unused historical names, with no branch that recommends Telethon.

### 4. Full suite / compileall / diff-check — GREEN

186 passed, 2 legitimate skips (live smoke opt-in; historical Telethon vote
test because telethon is not installed). `compileall` exit 0; `git diff
--check` exit 0. No new failure.

### 5. Owner procedure and honesty — GREEN

`docs/runbook-telegram-e2e-browser-runner.md` step 4 uses `gateway_cli --mode
local auth-status` and reserves `browser_gateway check` for a stopped runner;
the skill repeats this. Evidence section 7 now uses `auth-status` and notes
`check` queries IPC rather than launching a second Chromium. The procedure is
unchanged in substance and accurate. No live launch/sign-in/deploy was
performed. Non-blocking doc nit only: the skill still says "an explicit legacy
`telethon` request is not used by any current runbook" (the value is now
rejected outright); harmless wording.

## Verdict

**APPROVED_FOR_RELEASE_PREPARATION.** The r2 blocker F3-r2 is fixed on the real
runtime path and proven by a RED/GREEN runtime-level test pair; F1/F2 and the
F4-F8/R1 spot-checks remain green; the suite/compileall/diff-check are clean.
No blocking findings.

## Still requires the owner's single manual sign-in (must not be claimed)

A independent subagent against the live loopback runner; B real page-close/
renderer recovery; C real browser-restart persistence of cookies/localStorage/
IndexedDB; D real runner-restart persistence and lock; E a fresh agent session
against the live runner; F OpenCode independence/crash behavior; G live
security rejections in the real page; H real profile persistence and the real
`user_auth`/`tt-global-state` identity shape. Also unverified: real
send/reply/click-by-text/vote/cleanup with real message ids, uploads,
screenshots, and security-notice/revocation presentation.

Exact accepted owner procedure: install the isolated tool venv and
`python -m playwright install chromium`; start
`python -m tools.telegram_e2e.browser_gateway serve`; owner signs in manually in
the visible window (no QR code, login code, password or phone through an agent,
prompt, log or evidence); verify with `gateway_cli --mode local auth-status`
requiring `authorized=true`, `identity.verified=true`,
`expected_user_id=9191771888` and the canonical chat; `check` only with the
runner stopped; never a second copy or a profile clear.