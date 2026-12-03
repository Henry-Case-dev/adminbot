# Independent review — uploads default + check-with-fallback follow-up (r1)

Status: APPROVED. No blocking finding. Read-only review: no product, test or
shared-plan edit; no live browser launch, no `serve`, no sign-in, no deploy.
Reviewer is not the builder.

## Identity and scope

- Repository: `C:\Code\Python\adminbot` (master)
- Reviewed candidate HEAD: `5f91189cb290cf57ce8ab8ec8dee80757611454b`
- Prior approved candidate/evidence: `dbdbe722f` / `170b8003c`
- Commits under review:
  - `5b785612e` — default media staging + `check` busy branch
  - `5f91189cb` — r2 evidence note (docs only)
- Files changed vs `170b8003c` (4): `tools/telegram_e2e/gateway_client.py`,
  `tools/telegram_e2e/browser_gateway.py`,
  `tests/test_telegram_e2e_browser_gateway.py`,
  `plans/features/epic-living-personality/evidence/review-e2e-port-r1.md`.
  No product code outside `tools/telegram_e2e`, tests or docs/evidence.
- No test was removed or weakened: the test diff is additions only (109 lines,
  no deleted assertion lines).
- Unrelated untracked `media/...` and shop `*.png` files in the worktree were
  not touched.

Constraints honoured: no `browser_gateway serve`, no Chromium launch, no access
to `%LOCALAPPDATA%\AdminbotE2E\profile`, no live operation. All checks used
fakes/in-process sockets.

## Checks and results

```
py -3 -m pytest tests -k "telegram_e2e" -q -rs
# 194 passed, 4 skipped (15833 deselected) in 14.50s
# SKIPPED: 2 linked-worktree-only profile tests (main checkout)
# SKIPPED: live browser smoke (TELEGRAM_E2E_BROWSER_SMOKE opt-in)
# SKIPPED: real Telethon vote test (telethon not installed)

py -3 -m compileall -q tools/telegram_e2e        # exit 0
git diff --check                                 # exit 0
```

## Finding 1 — uploads default: GREEN

`GatewayClient._resolve_uploads` (gateway_client.py) resolves
explicit argument -> `ADMINBOT_E2E_UPLOADS` -> `DEFAULT_UPLOADS_DIR`
(`E2E_HOME/tmp/uploads`, i.e. `%LOCALAPPDATA%\AdminbotE2E\tmp\uploads` on
Windows). `_stage_local` no longer raises for the unset-env case; it creates the
directory and copies the file. A resolved path that exists but is not a
directory, and any `OSError` from mkdir/copy, is re-raised as the typed
`GatewayUnavailable` ("the local uploads path is not a directory" / "the local
uploads directory is not usable"). The CLI builds `GatewayClient` without
`local_uploads`, so `send --photo`/album/reply media use this default.

Tests: `test_stage_upload_defaults_to_canonical_uploads_dir` (unset env ->
`_local_uploads == DEFAULT_UPLOADS_DIR`, staged file bytes match, cleaned up),
`test_stage_upload_env_override_wins`, and
`test_stage_upload_invalid_uploads_path_is_typed` (file-as-directory ->
`GatewayUnavailable`).

Docs now match the code: runbook line 126-127 and skill line 52-53 say
`ADMINBOT_E2E_UPLOADS` is only needed for a non-default uploads directory;
runbook line 58 "No environment variables or port arguments are needed" refers
to the published endpoint and is consistent.

## Finding 2 — `check` busy branch: GREEN

`_run_check` returns before constructing any runtime when `ProcessLock.acquire()`
fails, so it never launches Chromium. `_runner_client` now reads the published
`state/endpoint.json` first (validated loopback by `read_endpoint`) and dials it
over local IPC (`AUTH_STATUS`), falling back to the configured socket/TCP when
nothing is published. With the port fallback active the busy branch therefore
returns the live runner's auth status instead of the old bare `runner_active`.

Test `test_check_busy_branch_uses_published_endpoint_on_fallback` holds the
configured port with a real loopback socket, starts `serve` with `_ServeRuntime`,
waits for the published endpoint (port differs), then calls `_run_check` and
asserts exit 5 with `result.state == "transport_unavailable"`. Exit 6 is the old
path, so the assertion is a genuine oracle. The test uses a fake runtime and
in-process sockets only.

## Finding 3 — no regression to the approved guarantees: GREEN

- Single-instance `ProcessLock` and one-Chromium ownership: `serve` and the busy
  branch are unchanged in lock semantics; the busy branch returns before any
  runtime construction.
- Guards, identity comparison, operation allowlist, scenario serialization:
  untouched by this diff.
- Endpoint publication/clearing: `serve` code is unchanged (only an import was
  added); atomic write and conditional `clear_endpoint` remain.
- Discovery precedence for the CLI is unchanged: `--tcp` > `ADMINBOT_E2E_TCP` >
  `ADMINBOT_E2E_SOCKET` > published endpoint > default
  (`_resolve_local_endpoint_detail`).
- Loopback-only validation: `parse_tcp_endpoint` and `read_endpoint` both reject
  non-loopback hosts; `test_non_loopback_endpoint_env_is_a_typed_error` covers
  the env path.
- Typed `endpoint_stale`: unchanged for the CLI `"state"` source.

## RED/GREEN proof

A temporary `git archive` checkout of `HEAD` (outside the repo, removed after
use; `--noconftest` because the repo conftest pulls unrelated product services)
with the pre-fix module swapped in from `170b8003c`:

- Uploads default removed (`gateway_client.py` from `170b8003c`):
  `test_stage_upload_defaults_to_canonical_uploads_dir` **FAILS**
  (`assert client._local_uploads == DEFAULT_UPLOADS_DIR`, actual `None`).
  Unmodified candidate: 4 focused tests pass.
- Endpoint preference removed (`browser_gateway.py` from `170b8003c`):
  `test_check_busy_branch_uses_published_endpoint_on_fallback` **FAILS**
  (`assert 6 == 5`, the old `runner_active` path; ~10 s bounded dial timeout).
  Unmodified candidate: passes (exit 5).

Both new tests are genuine oracles: a wrong implementation fails them, and the
approved candidate passes them.

## Non-blocking observations (not a veto)

1. `_runner_client` prefers the published endpoint over `ADMINBOT_E2E_TCP` for
   `check` while the lock is held. This is intentional: the lock holder is the
   live runner and its publication is authoritative. The documented
   `--tcp > env > published > default` precedence applies to `gateway_cli`, not
   to `check`, and `check` has no `--tcp` flag. No action required.
2. In the short window between lock acquisition and publication (during
   `BrowserRuntime.start()`), a stale publication could be dialled; it fails as
   a bounded `GatewayUnavailable` -> exit 6, which is the safe fallback, not a
   hang. Pre-existing window; unchanged.
3. `test_stage_upload_defaults_to_canonical_uploads_dir` writes one uniquely
   named temp file into the real canonical uploads dir and removes it in a
   `finally`; it does not touch the profile. Acceptable for a default-path test.

## Verdict

**APPROVED.** Both follow-up findings are correctly fixed and independently
exercised, the docs now match the code, and the approved port-fallback
guarantees are intact. No blocking finding.

Evidence SHA (reviewed candidate): `5f91189cb290cf57ce8ab8ec8dee80757611454b`
(prior approved base `170b8003c`). This docs-only evidence commit is reported in
the review reply.
