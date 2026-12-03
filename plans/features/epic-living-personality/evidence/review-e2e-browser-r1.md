# Independent review r1 — durable Telegram Web transport

Status: NEEDS_FIXES (blocking defects below). Read-only review: no product,
test or shared-plan edit; no live browser launch, no login, no deploy.
Reviewer: independent (subagent), not the builder.

## Identity

- Worktree: `...\WorkspaceData\worktrees\c742e4de9e92c489\TELEGRAM-E2E-TRANSPORT-BROWSER-8a2207da3a5e-d46a3112`
- Candidate HEAD: `138ac4a1c8619a26f4b76cdb0f98f05c7908925b`
- Base: `013ebf59431ba848757d0ef8de3195bbf0634ca0`
- Worktree clean at review start; 24 changed files, matching the stated scope
  (browser_gateway/guards/identity, telegram_web, transport/gateway retirement,
  docs/runbook/skill, tests, requirements).
- Evidence read as untrusted: `plans/features/epic-living-personality/evidence/telegram-e2e-browser-transport.md`.

## Independent checks actually run

```
py -3 -m pytest tests/test_telegram_e2e_browser.py tests/test_telegram_e2e_gateway.py \
  tests/test_telegram_e2e_runner.py tests/test_telegram_e2e_browser_gateway.py -q
# 181 passed, 2 skipped  (matches the claim)

pytest ... -rs
# SKIPPED test_telegram_e2e_browser_gateway.py:936 live browser smoke (opt-in)
# SKIPPED test_telegram_e2e_runner.py:549 real Telethon vote request (telethon not installed)

py -3 -m tools.telegram_e2e.gateway serve            # exit 2, "gateway is retired"
py -3 -m tools.telegram_e2e --transport telethon whoami
# exit 2: TelethonUnavailable (the MTProto path is attempted, not rejected as retired)
```

Direct probes of the pure guards (temp script outside the repo, removed after):

```
nav settings -> ForbiddenNavigation ; nav external -> ForbiddenNavigation
nav chat     -> accepted (canonical id)
identity 9051401257 -> False mismatch ; 9190579388 -> False mismatch
identity 9191771888 -> True verified ; None -> False unverified
action login/navigate/send_text(with url) -> ForbiddenAction
scenario $ref from message text -> ALLOW (see R1)
profile <personal Chrome User Data> -> accepted (see F4)
map_error(playwright TimeoutError) -> internal_error (see F3)
map_error(OSError) -> internal_error (see F3)
```

No live Telegram action was executed; the durable profile is not signed in in
this environment and the owner's only permitted action is the single manual
sign-in. Nothing below claims a live send.

## Findings

### F1 — BLOCKING: a live MTProto/old-gateway path is still shipped and tested

Expected (owner contract): Telegram Web only; one independent local runner;
local IPC only; Telethon retired with no hidden switch or env var.

Actual:
- `tools/telegram_e2e/transport.py:34,112-137`: `TRANSPORTS` still contains
  `telethon`, and `open_transport("telethon")` calls `open_telethon()` and
  returns the MTProto runner.
- `tools/telegram_e2e/__main__.py`: `--transport` still accepts `telethon`,
  `_open_telethon()` builds a `TelegramClient` via
  `tools/telegram_e2e/client.py:284-321` (`connect_client`), and
  `--session/--proxy/--max-flood-*` remain.
- The branch keeps this path alive on purpose: `tests/test_telegram_e2e_browser.py:253-265`
  asserts `open_transport("telethon")` invokes the Telethon opener, and
  `tests/test_telegram_e2e_runner.py:931,953` now force
  `["--transport","telethon",...]`.
- `tools/telegram_e2e/diagnostics.py:51,162-175` still returns `use_telethon`
  when given `TELE_READY`; `tests/test_telegram_e2e_browser.py:1428,1513` still
  assert that recommendation.
- `tools/telegram_e2e/gateway_client.py:249-340` still supports `--mode ssh`
  and the old gateway relay; `gateway.py:1413` still contains `relay`.

Verified: `gateway serve` now exits 2 with a retired message, and `auto` opens
the browser without falling back (test + code). That part is correct. But
`requirements.txt` merely omitting Telethon is not "no path": the switch is
explicit, and any interpreter with Telethon installed (for example the old
`/opt/adminbot-e2e/venv`, or a single `pip install telethon`) makes
`--transport telethon send` a working MTProto sender. `gateway serve` being
dead does not retire the client CLI path or the SSH relay client.

Minimal fix: remove `telethon` from `TRANSPORTS` (or always raise
`TransportRetired` when requested), delete `_open_telethon`/`connect_client`
usage from the CLI, make `--mode ssh` a typed retired error (or delete the SSH
gateway client), remove the `TELE_READY`/`USE_TELETHON` diagnostic branch and
its tests, and switch the two runner tests back to the browser/fake path.
Impact: the owner's "Telegram Web only / no hidden switches / local IPC only"
contract is violated and the evidence's "no re-enable path" claim is false.

### F2 — BLOCKING: `check` opens a second Chromium on the profile held by `serve`

Expected: one profile = one runner process; the documented verification step
must be safe while the runner owns the profile.

Actual: `browser_gateway.py:1431-1454` (`_run_check`) constructs
`BrowserRuntime` and `start()`s it, which calls
`launch_persistent_context(user_data_dir=<same profile>)`; it never takes
`ProcessLock`. `serve()` takes `ProcessLock` at lines 1279-1284.
`docs/runbook-telegram-e2e-browser-runner.md` step 2 starts `serve`, step 3
signs in, step 4 says "in a second terminal" run `browser_gateway check`; the
skill repeats it. The evidence's "a second process fails to acquire the lock"
is true only for a second `serve`, not for `check`.

Impact: the owner's post-sign-in verification can fail as
`transport_unavailable`/`profile_corrupted` (or contend with the live runner)
even though the runner is healthy; it also contradicts the one-process-per-
profile guarantee.

Minimal fix: have `check` acquire the same `ProcessLock` and, if busy, return a
typed "runner already running; use `gateway_cli auth-status`" (or query the
running service over the loopback socket), and change runbook step 4 to
`gateway_cli auth-status` for the concurrent case.

### F3 — BLOCKING: failure taxonomy is not applied to primitive operations

Expected (review item 5, evidence section 4): `page_closed`, `web_loading`,
`transient_network`, `wrong_account`, `profile_missing`, `not_signed_in`,
`server_revoked` are distinct; a network/timeout/DOM error is never reported as
a logout and is reported as transport/dom, not a generic internal error.

Actual: `browser_gateway.py:954-1056` (`map_error`) has no
`is_transport_exception`/`classify_transport_exception` branch. A raw Playwright
timeout or `OSError` raised by a primitive (`send_text` click/fill/press,
`click`, `delete`, etc. are not wrapped by `_guard`) maps to
`INTERNAL_ERROR` ("internal browser runner error", retryable=False). Probe
confirmed for a class named `playwright._impl._errors.TimeoutError` and for
`OSError`. Separately, `classify_transport_exception` (`browser_guards.py:437-439`)
reports `chromium_missing` only when the Playwright package is absent; a missing
Chromium executable at launch is classified `profile_corrupted`.

Impact: an agent gets a non-retryable dead end for a transient browser timeout
and cannot branch on the promised causes; the owner may read a missing Chromium
as a corrupt profile. This is classification only (no send is executed on the
failure), but it is a concrete unmet contract.

Minimal fix: add an `is_transport_exception(exc)` branch to `map_error` (map to
`network_unavailable` with `details.reason` from `classify_transport_exception`),
and detect the missing-executable launch error as `chromium_missing`.

### F4 — non-blocking (hardening): profile root is not pinned to the owner root

Default resolves to `%LOCALAPPDATA%\AdminbotE2E\profile` (POSIX:
`$XDG_DATA_HOME/AdminbotE2E/profile`) and repo/temp paths are refused. But
`--profile`/`TELEGRAM_E2E_BROWSER_PROFILE` accept any other path: the probe
accepted `C:\Users\main\AppData\Local\Google\Chrome\User Data` (the owner's
personal Chromium profile) and `C:\Windows\Temp\e2e-profile` (system temp is
not in `temp_roots()` on Windows). Mutating ops are still blocked by identity,
but `messages`/`wait`/`screenshot` do not require identity, so a misconfigured
override could drive/screenshot the canonical chat under another account and
disturb the personal browser. Recommend requiring the resolved profile to be
inside `adminbot_e2e_home()` and adding Windows system temp roots.

### F5 — non-blocking (test gap): click-by-text adapter is untested

`telegram_web.py:493-530` (`click_inline_button_by_text`) is new and
security-relevant (exact visible label, duplicate -> error), but only the
gateway-level `FakeRunner` delegation is tested; a wrong implementation (for
example clicking index 0) would still pass. Add a fake-DOM test mirroring
`test_telegram_web_vote_clicks_options_without_guessing`.

### F6 — non-blocking (test-quality regression): corrupted fixture literals

`tests/test_telegram_e2e_runner.py` gained a UTF-8 BOM and lines 498/504 now
contain mojibake (`РґР°` / `РЅРµС‚`, i.e. the UTF-8 bytes of "да"/"нет" decoded
as cp1251). The test still passes, but it now asserts the corrupted bytes and
no longer pins the intended Cyrillic option. Restore the original literals.

### F7 — non-blocking (evidence accuracy)

- Section 6 skip reasons are wrong here: the two skips are the opt-in live
  smoke and `test_real_telethon_send_vote_request_enforces_bytes_contract`
  (telethon not installed), not a linked-worktree profile test (those pass in
  this linked worktree).
- Section 5 "no re-enable path" is contradicted by F1.
- Section 3 "canonical root" is only the default (F4), and the extra
  `ADMINBOT_E2E_ALLOWED_CHAT_IDS` dialogs cannot actually be targeted because
  the runner always opens `TEST_CHAT_ID`.

### F8 — non-blocking (diagnostic clarity): `auth-status.authorized` ignores identity

`browser_gateway.py:593-609` sets `authorized` from page auth alone; a signed-in
wrong account reports `authorized=true` with `identity.verified=false`. Sends
are still refused, but the runbook tells agents to use `auth-status`; either
set `authorized = authenticated and identity.verified`, or state the rule.

### R1 — residual risk (not a finding): message text can feed an action selector

`runner._resolve_refs` allows a scenario to pass a message's `.text` into a
mutating argument; the probe confirmed
`click_inline_button(button_text="$m.text")` passes `assert_scenario_allowed`.
There is no code/eval channel and the value only selects an exact inline-button
label on the referenced message, but it is the one place where remote content
can influence an action. Consider restricting `$ref` for action-selector fields
or documenting the constraint.

## Areas that are correct (independently checked)

- Durable profile: `BrowserSession._launch_persistent` uses
  `launch_persistent_context(user_data_dir=...)`; no `new_context`, incognito,
  per-session profile, or profile deletion anywhere in `tools/telegram_e2e`.
  Recovery reopens the same profile once (`_recover_once`).
- Navigation/action/argument guards reject settings/login/security/device
  paths, external hosts, credentials-in-URL, and forbidden action/arg keys
  (probe + tests).
- Chat target is pinned to `TEST_CHAT_ID`; the visible header is re-verified
  before every mutating operation (`_ensure_chat`, `_preflight`); no chat
  parameter exists in the protocol.
- Identity: only `9191771888` verifies; passive `9051401257` and `9190579388`
  are mismatches; username alone is unverified; unreadable identity refuses
  sends.
- No auto-login/logout, no device/session management, no code/QR reading, no
  profile reset; `login`/`navigate` ops are typed `transport_retired`.
- Single-owner lock for `serve` (advisory OS lock, stale lock clears on process
  death); scenario TTL lock; operations serialized; no automatic retry of
  mutating ops.
- `gateway serve` exits 2 retired; `auto` opens browser only (verified).

## What is unit-proven vs still requires the owner's one sign-in

Unit/integration-proven (no account, no network): protocol mapping/framing;
guard and identity logic; profile-path rules; failure classification for the
probe path; page-closed recovery once with a fake; vote DOM; gateway-level
click/vote/cleanup delegation; the tests above.

Still unverified and must not be claimed (live steps A-H): A independent
subagent against the live loopback runner; B real page-close/renderer recovery;
C real browser-restart persistence of cookies/localStorage/IndexedDB; D real
runner-restart persistence and lock; E a fresh agent session against the live
runner; F OpenCode independence/crash behavior; G live security rejections in
the real page; H real profile persistence and the real `user_auth`/
`tt-global-state` identity shape. Also unverified: real send/reply/click-by-
text/vote/cleanup with real message ids, uploads, screenshots, and the
security-notice/revocation presentation.

## Minimal owner sign-in procedure I would accept (after F1-F3)

1. Tool venv with `tools/telegram_e2e/requirements.txt` (no Telethon) and
   `python -m playwright install chromium`; no runner process running; profile
   root not inside a repo/worktree/Temp.
2. `python -m tools.telegram_e2e.browser_gateway serve` in a normal terminal.
3. The owner signs in manually in the visible Chromium window. No QR token,
   code, password or phone number goes through an agent, prompt, log or
   evidence; the runner does not click login controls.
4. In a second terminal, `python -m tools.telegram_e2e.gateway_cli --mode local
   auth-status` (or `check` only with the runner stopped) and require
   `identity.verified=true`, `expected_user_id=9191771888`, and the canonical
   chat title. Do not run `check` while `serve` owns the profile (F2).
5. Keep the runner at logon (Task Scheduler) or running; never start a second
   copy; never clear/delete `%LOCALAPPDATA%\AdminbotE2E\profile`.
6. Agents then run A-H; anything still failing is reported with the typed
   reason, not as "human required".

Verdict: **NEEDS_FIXES** (F1, F2, F3 blocking; F4-F8 and R1 non-blocking).