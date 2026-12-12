# Telegram E2E resilience — independent-review correction (rev19)

- Base candidate: `775cabb80281ce0cdc3041914e2d96a6fe882513` (preserved)
- Owner source: `plans/owner_inputs/2026-12-12-browser-resilience.md`
- Scope: existing Telegram E2E Chromium/Gateway only; no product
  services/handlers/web, production/SSH/remotes/global Harness/queue, no
  config/launch/security changes.
- Worktree diff hash: `candidate-diff.sha256`.

## Findings and correction

### R2.1 — durable reservation before every effect; honest storage failure

- `BrowserReplayStore` now persists a **reservation before** the external
  effect for every mutating operation. `_save` returns success/failure and
  fsyncs the temp file and directory. If the reservation write fails,
  `BrowserReservationError` is raised **before** the effect; the service
  returns `ui_automation_error` with `reason=reservation_failed` and
  `effect_performed=false`. No false ACK, no effect.
- Completion is also durable. If the completion write fails after a confirmed
  effect, the previous reservation remains on disk; a restart reconciles a
  send or reports honest uncertainty for non-resumable effects. The current
  process may still return the confirmed result.
- All count-based eviction was removed (`MAX_COMPLETED_REQUESTS=512`,
  `MAX_PENDING_REQUESTS=128` are gone). Reservations and completed responses
  are retained for the life of the ledger; no arbitrary expiry or user budget
  was added. A test inserts >700 completed and 200 reserved records and keeps
  the oldest ids.
- In-process store ownership is shared by resolved path (`replay_store_for`),
  so a second service in the same process cannot hold a divergent ledger.
  Cross-process single ownership remains the existing runner `ProcessLock`
  (`serve`/`check`).

### R2.2 — payload-bound idempotency (text/media/reply/options/defaults)

- Each record stores a deterministic `signature` (all validated args, including
  media paths) and a content `fingerprint` (media SHA-256/size). Reusing a
  `request_id` with different text, media, reply target, options or other
  material arguments is rejected **before any effect** with
  `reason=request_id_mismatch`; the old result is never returned.
- Completed photo replay remains possible after the staged upload was consumed:
  when the file is gone, the path/argument signature still proves the same
  logical request. If the file still exists but its content changed, the
  content fingerprint mismatch rejects it.
- Optional kwargs explicitly set to `None` fingerprint identically to omitted
  kwargs. Errors/logs contain only hashes and reason codes, not payloads.

### R2.3 — no false confirmation of an uncertain send/reply

- A pending send is reconciled only when one unclaimed own text message in the
  canonical chat matches the exact text, author/chat/media and, for a reply,
  the proven `replyTo` target. A reply candidate is never accepted merely
  because some independent same-text send exists.
- Message ids already claimed by another completed request are excluded. Any
  competing pending text reservation with the same text makes the result
  ambiguous. Ambiguity returns `reason=unknown_effect` and never resends.
- Reply correlation is extracted from the message DOM (`replyTo`); when it is
  unavailable, the reply retry is reported unknown instead of guessed.
  Completed first sends still return their real result.

### R2.4 — reservations at click/vote/retract/cleanup/scenario boundaries

- `click`, `vote`, `retract`, `cleanup` and `scenario` reserve durably before
  their first external effect. An exception after the boundary marks the
  effect unknown; a retry returns `unknown_effect` and never reruns it.
- `scenario` is one non-resumable external effect: nested sends/clicks/votes
  are covered by the owning reservation, so a crash/restart cannot rerun prior
  steps. The reservation identity is retained; the operation is not blindly
  disabled for its first attempt.
- The generic runtime guard covers the remaining mutating entrypoints; tests
  exercise click, vote, retract, cleanup and scenario.

### R3/R4 — closed-tab rebind, normal fixed-port viewer startup, foreign CDP

- **Closed working tab:** the independent real-Chromium R3 probe closed the
  bound tab and left a live survivor. `reconcile_telegram_tabs` and
  `refresh_telegram_tabs` now rebind `BrowserSession._page` **and** the adapter
  to the survivor; the survivor is never closed, and the adapter proves the
  composer/TestChat surface after rebind. Attach-mode inventory remains
  count-only.

- Verified with the real isolated Chromium 156: a fixed
  `--remote-debugging-port` does **not** create `DevToolsActivePort`. The
  viewer now proves ownership from the launched child command line
  (`--user-data-dir`, `--remote-debugging-port`) and the listening socket inode
  owned by the child process tree (`/proc` on Linux). `/json/version` is queried
  only after that proof; `/json/list`/`/json/new` are never called on an
  unowned endpoint. A dynamically chosen port additionally checks
  `DevToolsActivePort` and the browser websocket path.
- A real isolated Chromium fixed-port test passes without a precreated
  `DevToolsActivePort`. A foreign loopback HTTP endpoint is rejected with zero
  `/json/list`/`/json/new` access. A matching marker from an earlier port-0
  launch of the same profile is accepted only when its port and browser
  websocket path match; it is not "any CDP on the port". A live profile owner
  (`SingletonLock` pid) is refused before any runtime file is removed. A
  startup failure now occurs inside `serve`'s try/finally, so it terminates its
  own child and removes its own lock/state (including the previous
  `_start_chromium`-before-try leak).
- Live tabs: every probe refreshes the live Telegram tab set (launch profile
  dedups, attach only counts), rebinds the adapter, and treats
  `Many logins. So conflict.` / `[Inactive]` as `tab_conflict`, never logout.

## Checks

- RED on base `775cabb` (targeted probes): `red-base-775cabb.txt`.
  - R2.1: persistence failure swallowed while the reservation stays only in
    memory; old completed id evicted after 512.
  - R2.2: same id with a different text returned the old result.
  - R2.3: an unsent reply was confirmed by an independent same-text send.
  - R2.4: a click effect ran without a durable reservation.
  - R4: real fixed-port Chromium startup failed because the base required
    `DevToolsActivePort`.
- GREEN: `pytest tests/test_telegram_e2e_browser_resilience.py
  tests/test_test_environment_registry.py` → **45 passed**
  (`pytest-green.txt`). Includes a real isolated Chromium fixed-port test,
  a closed-tab rebind test, and a viewer startup-failure cleanup test.
- `py_compile` all changed tool/test files → PASS (`pycompile.txt`).
- New tests cover: storage failure before effect; completion failure retaining
  the reservation; >old count boundaries; payload mismatch completed/pending,
  media/reply; completed media replay after upload consumption and changed
  content; independent same-text send/reply ambiguity; claimed competing ids;
  click/vote/retract/cleanup/scenario partial-effect retry; shared store/restart
  replay; live tabs/conflict; closed-tab page+adapter rebind; real fixed-port
  ownership; foreign CDP with no list/new; live profile owner refusal; viewer
  startup-failure lock/state cleanup; two services sharing one ledger.

### Independent executor probe replay (read-only use of its artifacts)

The executor's frozen probes were reused against this corrected candidate with
`SNAPSHOT_ROOT=/workspace/adminbot` and scratch under
`/home/node/.local/share/AdminbotE2E/`. Its artifact was not modified.

- R2: `R2.1-storage-failure-before-effect`, both old-Boundary evictions,
  completed text/reply/media payload mismatch, concurrency, and all four
  crash/restart cases now PASS in its own harness. Pending-text/pending-reply
  cases now raise the intended typed rejection (`ProtocolError` /
  `BrowserUnknownEffect`) and stop the frozen script before its `record()`
  call; that is the corrected no-resend behavior, not a resend.
- R3: all four real-Chromium results pass, including
  `active_tab_closed_survivor_exists` (page+adapter survivor, composer) and
  attach inventory/conflict markers.
- R4: normal startup without a precreated marker, foreign CDP (version-only),
  owned-version check, profile-in-use (fixture and real owner), launch-failure
  cleanup, and occupied-port child cleanup all PASS. The only RED is
  `R4-normal-fixed-port-devtools-marker`, which records the real Chromium
  behavior that a fixed port does not write `DevToolsActivePort`; the corrected
  viewer proves fixed-port ownership from the child command line/socket
  instead.

## Live state and retained artifacts

- Existing live viewer PID `107170` / Chromium `107220` and the profile were
  **not** started, stopped, reloaded, inspected or touched by this correction.
  The owner login is resolved (parent evidence
  `evidence/telegram-resilience-r3/owner-login-verification.json`, parent-owned,
  not overwritten). Gateway attach/live send/restart/auth-retention remain not
  proven until independent fixed-code acceptance and safe coordination.
- No real Telegram/Stars/production/SSH/global queue/remotes/config/launch/
  security changes were made. All browser checks above used isolated scratch
  profiles/processes.
- Disposable RED scratch retained at `/tmp/opencode/red-base-775cabb` (base
  archive + probes). It is outside the repository and contains no secrets; it
  can be removed after review.
- `evidence/telegram-resilience-r2/**` and commit `775cabb` are preserved.

## Nonauthoring executor handoff

```bash
cd /workspace/adminbot
/home/node/.venvs/adminbot/bin/python -m pytest \
  tests/test_telegram_e2e_browser_resilience.py \
  tests/test_test_environment_registry.py -q
python -m py_compile \
  tools/telegram_e2e/browser_gateway.py \
  tools/telegram_e2e/telegram_web.py \
  tools/telegram_e2e/live_viewer.py \
  tests/test_telegram_e2e_browser_resilience.py
```

The real Chromium test uses `tmp_path`, an isolated profile and
`about:blank`; it does not touch the live viewer/profile. For a manual check,
reuse the same isolated pattern from
`test_real_chromium_fixed_port_ownership_without_active_port_file`.

## Remaining proof (not claimed)

- Independent review of the corrected candidate.
- Gateway attach/live send/restart/auth-retention with the owner-approved live
  identity, after coordinated handoff. Do not connect a mutating Gateway to the
  live viewer before that review.
