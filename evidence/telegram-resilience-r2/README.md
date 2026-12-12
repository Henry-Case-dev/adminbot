# Telegram E2E resilience — Reviewer correction round (rev13)

- Base candidate: `8809f28dd9cd1bf21da28b6dfd2ecbdb490cc99b`
- Owner source: `plans/owner_inputs/2026-12-12-browser-resilience.md`
- Scope: existing Telegram E2E Chromium/Gateway only; no product services,
  handlers, web, global harness/queue, production/SSH/remote.
- Worktree diff hash: `candidate-diff.sha256` (regenerated at handoff).

## Reviewer findings and correction

| ID | Finding | Correction |
| --- | --- | --- |
| R1 | `BrowserRuntime._send` referenced absent `self.runtime` → send/reply `AttributeError` | The live send branch uses the runtime's own replay state; the unreachable duplicate text branch was removed. The actual text send records a durable pending marker before the effect. |
| R2 | cache check happened before the serialization lock (no second check) → concurrent duplicate; memory-only cache + uncertain state lost restart protection; `GatewayClient.request` created a new id every call | Completed responses are recorded inside the operation lock after a second cache check. The cache and pre-send baseline are durable (`state/browser_replay.json`, minimal protocol metadata; no cookies/tokens/storage). `GatewayClient.request(..., request_id=...)` and `gateway_cli --request-id` give callers a stable logical retry id. A retry of the same id reconciles the visible own message and never resends an ambiguous effect; a different id with identical text is still an independent send. |
| R3 | tab count/conflict computed only at session creation; live tab open/close and Telegram's `Many logins. So conflict.` / `[Inactive]` not recognized | Every probe refreshes the live tab set (launch profile dedups; attach profile only counts) and rebuilds the adapter on the surviving page. A page marker or `>1` Telegram tab is `tab_conflict` with `next_action=close_extra_telegram_web_tabs`; a visible composer wins, and it is never reported as a logout. |
| R4 | live viewer accepted any existing CDP on the fixed port and could create/touch tabs in a foreign browser | The viewer removes only the transient `DevToolsActivePort` file, launches its own Chromium, and requires the child's `DevToolsActivePort` port + browser websocket path to match `/json/version` before any `/json/list`/`/json/new` call. A foreign endpoint makes it fail without interacting. |

## Changed paths

- `tools/telegram_e2e/browser.py` — `refresh_telegram_tabs`, adapter rebuild.
- `tools/telegram_e2e/browser_gateway.py` — replay store, lock-safe dispatch,
  durable pending/completed metadata, pending-send reconciliation, live probe.
- `tools/telegram_e2e/browser_auth.py` — `PageState.tab_conflict`.
- `tools/telegram_e2e/telegram_web.py` — conflict marker detection + title read.
- `tools/telegram_e2e/live_viewer.py` — owned-CDP proof.
- `tools/telegram_e2e/gateway_client.py`, `gateway_cli.py` — stable request id.
- `tests/test_telegram_e2e_browser_resilience.py` — 12 new focused tests.
- `docs/runbook-telegram-e2e-browser-runner.md` — retry/tab/viewer contract.

## Checks

- RED on base `8809f28dd` (new tests cannot import the corrected mechanisms;
  targeted probes reproduce R1/R2/R4 behavior): `red-base-8809f28.txt`.
  - R1: `'BrowserRuntime' object has no attribute 'runtime'`.
  - R2: two concurrent identical requests executed twice.
  - R4: a foreign `/json/version` was accepted and tab creation would follow.
- GREEN: `pytest tests/test_telegram_e2e_browser_resilience.py
  tests/test_test_environment_registry.py` → **23 passed**
  (`pytest-green.txt`).
- `python -m py_compile` for all changed tool/test files → PASS
  (`pycompile.txt`).

New tests cover: actual text send branch without `self.runtime`; concurrent
same-request single execution; durable replay after a fresh service instance;
uncertain send reconciles or raises `BrowserUnknownEffect` without resending;
two independent identical-text requests both send; unknown-effect failures are
not cached completed; stable/independent client request ids; conflict marker
recognition; live tab count/conflict and owned-profile dedup; foreign CDP is
rejected before any endpoint/tab access.

## Artifacts and live state

- The pre-existing owner viewer (`PID 107170`) and its owned Chromium
  (`PID 107220`) were **not** started, stopped, reloaded, inspected or touched
  by this correction; interactive login in that surface is preserved.
- No durable profile, native browser, Gateway process or Telegram chat was
  touched. All checks above are isolated unit tests with fakes.
- Disposable RED scratch retained at `/tmp/opencode/red-base-8809f28` (base
  `config/` + `tools/telegram_e2e/` archive and four probe scripts); it is
  outside the repository and contains no secrets. It can be removed after
  review.
- Local candidate commit on top of
  `8809f28dd9cd1bf21da28b6dfd2ecbdb490cc99b`; no push or deploy was performed
  by this Builder candidate. Independent review and coordinated handoff are
  required before loading the corrected source into the live viewer process.
