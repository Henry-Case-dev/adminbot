# Independent review — Telegram Web runner loopback-port fallback (r1)

Status: APPROVED. No blocking finding against the port-fallback/discovery
change. Read-only review: no product, test or shared-plan edit; no live
browser launch, no sign-in, no deploy. Reviewer is not the builder.

## Identity and scope

- Repository: `C:\Code\Python\adminbot` (master)
- Candidate HEAD: `dbdbe722fda47f41fcb2b5e1e1a13f23dffd58a1`
- Base: `42612d8e8`
- Commit `dbdbe722f`: 8 files, all in scope: `tools/telegram_e2e/endpoint.py`,
  `browser_gateway.py`, `gateway_client.py`, `gateway_cli.py`, `errors.py`,
  `tests/test_telegram_e2e_browser_gateway.py`, the browser-runner runbook and
  the skill. No product code outside `tools/telegram_e2e`, tests or docs.
- The worktree has unrelated untracked `media/...` and shop `*.png` files;
  they are not part of this commit and were not touched.

## Checks and results

```
py -3 -m pytest tests/test_telegram_e2e_browser.py tests/test_telegram_e2e_gateway.py \
  tests/test_telegram_e2e_runner.py tests/test_telegram_e2e_browser_gateway.py -q -rs
# 189 passed, 4 skipped
# SKIPPED two linked-worktree-only profile tests (this is the main checkout)
# SKIPPED real Telethon vote test (telethon not installed)
# SKIPPED live browser smoke (TELEGRAM_E2E_BROWSER_SMOKE opt-in)

py -3 -m compileall -q tools/telegram_e2e   # exit 0
git diff --check                             # exit 0
```

No live browser was launched: the fallback/discovery tests use
`browser_gateway._ServeRuntime` and in-process/sockets. No Telegram action,
sign-in or deploy.

## Publication safety — GREEN

`tools/telegram_e2e/endpoint.py`:

- `write_endpoint` writes a temporary file in the target directory, flushes and
  `fsync`s it, applies owner-only mode, then `os.replace`s it over the target;
  the temporary file is removed on failure. Readers never see a partial file.
- `_chmod_owner_only` sets `0o600` on POSIX. On Windows `os.chmod` only tracks
  the read-only bit; the file is under the per-user `%LOCALAPPDATA%` root and
  contains only transport/host/port/pid/timestamp, no credential or path. The
  runbook honestly says "owner-only permissions where the OS supports them".
- `read_endpoint` rejects malformed JSON, non-dict payloads, non-loopback
  hosts, a non-integer/bool port, and ports outside 1..65535; it treats a
  missing/malformed file as "no published endpoint" and falls back to defaults.
  A probe that writes `10.0.0.5`/port 0 or malformed JSON yields `None`.
- `clear_endpoint(..., endpoint=published)` removes the file only when the
  current host/port still equal the runner's own endpoint; a mismatched file is
  preserved. The single-runner lock means there cannot be two live runners on
  the same host/port, so this is sufficient. The clean-stop test asserts the
  file is gone after `serve` is cancelled.
- `test_endpoint_state_file_roundtrip_and_guards` covers roundtrip, malformed
  JSON, non-loopback host, port 0, and conditional clear. The fallback test
  also asserts the POSIX file mode has no group/other bits.
- Stale endpoint: `test_stale_published_endpoint_is_a_typed_error_not_a_hang`
  publishes a dead loopback port; `GatewayClient` raises `GatewayUnavailable`
  with `reason="endpoint_stale"` promptly, and `gateway_cli status` exits 5.
  The no-listener case is an immediate connection refusal, not a hang.

## Fallback correctness — GREEN

`_start_tcp_server` catches `OSError` only for `EADDRINUSE`/Windows 10048 and
only when a concrete port was requested, then binds `127.0.0.1:0`. It publishes
the actual bound host/port (from `server.sockets[0].getsockname()`) and the
startup JSON reports the actual `endpoint`, `port_fallback`, and
`endpoint_published`; the old `hint_endpoint` is gone. The socket-path branch is
unchanged and does not publish. Guards, identity checks, the single-Chromium
`ProcessLock`, scenario serialization and the operation allowlist are untouched.
If the default port is free, the server binds it and publishes the same
endpoint; the only added side effect is the endpoint file, which is cleared on
clean stop. On publication failure the runner logs a warning and remains usable
with `--tcp`.

`test_serve_binds_free_port_when_requested_port_is_busy` holds a real loopback
socket, starts `serve` with a fake runtime, asserts the published port differs,
the host is `127.0.0.1`, the pid is the process, a real `ping` over the
published port returns `pong`, and the state file disappears after cancellation.
`test_cli_discovers_published_endpoint_without_tcp` proves the CLI follows the
published endpoint when no `ADMINBOT_E2E_TCP`/socket is set.

## Discovery precedence — GREEN

`GatewayClient` precedence is: explicit `--tcp` (constructor
`tcp_host`/`tcp_port`) > `ADMINBOT_E2E_TCP` > `ADMINBOT_E2E_SOCKET` >
published `endpoint.json` > platform default. Explicit `--tcp` is parsed with
`parse_tcp_endpoint`; the env TCP value, the published host and the default are
all loopback-only or a local socket. A non-loopback `--tcp`/env value is
rejected; a non-loopback published file is ignored. No CLI/published/default
path silently targets a non-loopback host. `test_explicit_tcp_overrides_published_endpoint`
proves the explicit live port wins over a published dead port.

## RED/GREEN proof for the new tests

Temporary `git archive` checkouts of `dbdbe722f` outside the repo (removed
after use) with one mutation each:

- Fallback removed: forcing `_start_tcp_server` to re-raise the busy-port
  `OSError` makes `test_serve_binds_free_port_when_requested_port_is_busy`
  **FAIL**.
- Discovery removed: deleting the `read_endpoint()` branch in
  `_resolve_local_endpoint_detail` makes
  `test_cli_discovers_published_endpoint_without_tcp` **FAIL**.

Both tests are genuine oracles; the unmodified candidate passes them (5
related tests passed in a focused run).

## Non-blocking observations (not a veto)

1. **Docs claim on uploads is inaccurate.** The runbook and skill now say
   `ADMINBOT_E2E_UPLOADS` is "only needed for media when the runner uses a
   non-default uploads directory." `GatewayClient._stage_local` still raises
   `GatewayUnavailable("local mode needs ADMINBOT_E2E_UPLOADS ...")` when the
   variable is unset, even for the default uploads dir (probe:
   `uploads None` -> `GatewayUnavailable`). The `send --photo` examples in the
   "no env needed" block will fail for agents. This is a documentation/CLI
   default issue, not a port-fallback defect; fix the wording or default
   `_local_uploads` to the canonical `DEFAULT_UPLOADS_DIR`.
2. **`browser_gateway check` busy branch uses configured TCP/socket, not
   published discovery.** With the fallback active, `check` while `serve` is
   live attempts the configured (possibly foreign) port and reports
   `runner_active` instead of the runner's auth status. It still never launches
   a second Chromium, and the runbook correctly directs agents to
   `gateway_cli --mode local auth-status` while the runner is live. Optional
   improvement: let the busy branch use the published endpoint.
3. `write_endpoint` itself does not reject a non-loopback `RunnerEndpoint`;
   `read_endpoint` does, and the production caller only passes the bound
   loopback address. Optional hardening.
4. A stale endpoint whose port has been reused by another local listener will
   connect and return a bounded `network_unavailable` timeout rather than the
   immediate `endpoint_stale` no-listener case. Bounded, typed, not a hang.

## Verdict

**APPROVED.** The port fallback, atomic conditional publication, discovery
precedence, loopback validation, cleanup and typed stale-endpoint behavior are
correct and independently exercised; the suite/compileall/diff-check are clean.
No blocking finding. The uploads documentation wording should be corrected as a
follow-up, but it does not invalidate the port change.

## Owner procedure

The owner sign-in procedure is unchanged and accurate: install the tool venv
and Chromium, start `browser_gateway serve` (now also on a fallback loopback
port), sign in manually in the visible window, verify with
`gateway_cli --mode local auth-status`, require `authorized=true`,
`identity.verified=true`, `expected_user_id=9191771888`, and use `check` only
with the runner stopped. No live launch, sign-in or deploy was performed for
this review.

## r2 note — follow-up fixes for non-blocking observations 1 and 2

Candidate: `5b785612e` (base `dbdbe722f`). Builder, not the reviewer.

- **Uploads default (observation 1).** `GatewayClient._stage_local` no longer
  raises when `ADMINBOT_E2E_UPLOADS` is unset: `_resolve_uploads` falls back to
  the canonical `DEFAULT_UPLOADS_DIR` (`%LOCALAPPDATA%\AdminbotE2E\tmp\uploads`
  on Windows). The explicit argument and the env variable still win. A typed
  `GatewayUnavailable` is raised only when the resolved path is unusable
  (exists but is not a directory, or the directory cannot be created).
  `browser_gateway --uploads`/server-side staging is unchanged, so a runner
  started with a custom uploads directory still requires the env override.
- **`check` busy branch (observation 2).** `_runner_client` now prefers the
  published `state/endpoint.json` while the runner lock is held, falling back
  to the configured socket/TCP when nothing is published. With the port
  fallback active, `browser_gateway check` reports the live runner's
  `auth_status` instead of `runner_active`. It still only speaks IPC; no second
  Chromium is launched and the single-runner lock is untouched.

New tests (all in `tests/test_telegram_e2e_browser_gateway.py`):
`test_stage_upload_defaults_to_canonical_uploads_dir`,
`test_stage_upload_env_override_wins`,
`test_stage_upload_invalid_uploads_path_is_typed`,
`test_non_loopback_endpoint_env_is_a_typed_error`,
`test_check_busy_branch_uses_published_endpoint_on_fallback` (asserts exit 5
from a real auth response, not the old exit 6).

Verification:

```
py -3 -m pytest tests/test_telegram_e2e_browser.py tests/test_telegram_e2e_gateway.py \
  tests/test_telegram_e2e_runner.py tests/test_telegram_e2e_browser_gateway.py -q
# 194 passed, 4 skipped

py -3 -m compileall -q tools/telegram_e2e tests/test_telegram_e2e_browser_gateway.py
# exit 0
```

Manual probe with `ADMINBOT_E2E_UPLOADS` unset:
`gateway_cli --mode local --tcp 127.0.0.1:1 send --photo <temp png>` staged
`...-photo-probe.png` into `%LOCALAPPDATA%\AdminbotE2E\tmp\uploads` (count
0 → 1) and then failed only on the dead transport endpoint; the staged file was
removed afterwards. No login, sign-in, deploy, or foreign-process action.

Observations 3 and 4 from r1 remain optional/non-blocking and unchanged.