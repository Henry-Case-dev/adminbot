# Telegram E2E resilience — rev25 correction (r4)

- Original base: `775cabb80281ce0cdc3041914e2d96a6fe882513`
- Corrections base: `31df6390d39dced27482354324d824b1131538f7` (frozen)
- Candidate: `17a2d61cff727db17473d2966ea597b31fa9322b`
- Diff binding: base `31df639`, five paths, SHA-256
  `1eaae2c5269d6f46c1f15f8eba9d3c2d927a7a8cc2a65e13dfa7e8a9c16203e7`,
  71797 bytes (`source-manifest.json`).
- Per-file hashes and the full client/browser/runner/scenario/locking
  dependency boundary are in `source-manifest.json` and `source-deps.md`.

The earlier `aba362c1…` hash is a historical assertion for the previous
working-tree export; it is not rewritten here and is not used for this
candidate. This r4 binding is an explicit commit + exact path list + diff
SHA-256 + per-file commit bytes/hashes.

## Actual defects corrected

### 1. Ledger load corruption was treated as empty

- `BrowserReplayStore._load` now distinguishes: missing file (fresh store),
  valid v2/legacy ledger, empty file, malformed/partial JSON, unknown schema,
  and read error.
- Malformed/empty/partial/unreadable/unknown-schema ledgers set
  `available=False`; `reserve`/`complete`/service dispatch fail closed before
  any external effect. The bad file is **never overwritten**.
- A transient save failure does not permanently mark a legitimate store
  unavailable; a later retry can reserve. Missing fresh stores remain usable.
- RED on 31df: corruption was loaded as empty, one effect ran, and the ledger
  was overwritten with a new v2 file.

### 2. Album fingerprint aborted on the first missing file

- The ledger now stores per-artifact parts (`key`, name, SHA-256, size).
  `verify_media_parts` checks **every still-available part** independently:
  a missing first file no longer skips a changed second file.
- Disposed staged files are allowed on replay. A changed available part is
  rejected. Missing/incomplete/legacy binding metadata fails honestly.
- First-call binding still fails before effect if any required artifact is
  missing. Actual media file fingerprints, not only paths.
- RED on 31df: first album file missing + second changed returned old success.

### 3. Actual adapter `replyTo` was discarded

- `BrowserRunner._record` preserves the normalized `replyTo` from
  `parse_dom_messages` into `MessageRecord.raw` (canonical chat/own marker
  retained).
- `reconcile_text_send` accepts a pending reply only with that target;
  wrong-target, non-reply and ambiguous candidates are rejected with no
  resend.
- Tests use the actual adapter producer (`parse_dom_messages` →
  `_record` → gateway) plus the real Chromium local Telegram-shaped probe.
- RED on 31df: parsed `replyTo=42` was lost before the gateway.

### 4. `ensure_session` closed a live survivor before rebind

- `BrowserRuntime.ensure_session` now refreshes/rebinds the session page and
  adapter to a live survivor **before** closing a persistent context.
- `refresh_telegram_tabs`/`reconcile_telegram_tabs` rebind both
  `BrowserSession._page` and the adapter; owner tabs are never closed.
- Real Chromium local-shape test (route-intercepted `web.telegram.org` page):
  close the bound working tab, call `ensure_session`, and assert the survivor
  page/context remains alive and the adapter/runner page are rebound.
- RED on 31df: `ensure_session` closed/reopened (close=1, open=1) and lost the
  survivor.

### 5. Stale marker could approve a foreign fixed port

- Fixed-port ownership now requires the current launched child's listening
  socket **and** the endpoint browser's real command line
  (`Browser.getBrowserCommandLine` via the already-used Playwright CDP client)
  to name this exact profile and requested port. `--enable-automation` is set
  only to make that Chromium command available.
- A stale `DevToolsActivePort` or a foreign listener cannot approve the
  endpoint; `/json/list`/`/json/new` are never called before ownership.
- Normal fixed-port startup without a marker still works via the child socket
  + command-line identity. Port 0 still uses its fresh marker + child socket +
  command-line identity.
- Occupied fixed-port control: a foreign CDP server already on the requested
  port is not adopted; `serve` fails, foreign `list=new=0`, only its own child
  is cleaned, and its lock/state are removed.
- RED on 31df: a stale marker + matching websocket path approved a foreign
  endpoint without current-child socket ownership.

## Checks

- RED on base `31df639`: `red-base-31df.txt` — corrupt ledger effect+overwrite,
  album missing-first+changed-second replay, lost `replyTo`, ensure_session
  close/open, stale marker accepted.
- GREEN: `pytest tests/test_telegram_e2e_browser_resilience.py
  tests/test_test_environment_registry.py` → **61 passed**
  (`pytest-green.txt`). Includes:
  - real Chromium fixed-port and port0 ownership;
  - actual occupied foreign fixed port through `serve` (no adoption, no
    list/new, own cleanup);
  - actual real-Chromium survivor/context/adapter rebind through
    `ensure_session`;
  - actual adapter `replyTo` producer path;
  - corrupt/empty/unknown-schema/unreadable ledgers;
  - per-part album missing/changed checks;
  - durable reservation/completion/restart, concurrency, two services,
    crash/restart text/click/vote/scenario;
  - live tabs/conflict/profile-in-use/startup cleanup.
- `py_compile` all changed tool/test files → PASS (`pycompile.txt`).
- Independent executor probes replayed read-only (`executor-probe-replay.txt`):
  - R2 storage failure, eviction boundaries, completed text/reply/media
    mismatch, concurrency, crash/restart text/click/vote/scenario → PASS.
    Pending/reply retries now raise the intended typed rejection
    (`ProtocolError`/`BrowserUnknownEffect`) and stop the frozen script before
    its `record()`; this is no-resend, not a resend.
  - R3 all real-Chromium tab/adapter/conflict results → PASS.
  - R4 normal startup without marker, foreign CDP, profile-in-use,
    launch-failure/occupied-port cleanup → PASS. `R4-owned-version-check` is
    RED because the frozen fixture expects a stale marker to be accepted;
    the corrected ownership correctly refuses it. `R4-normal-fixed-port-
    devtools-marker` is the known Chromium behavior control (fixed port does
    not write the marker).

## Residual / not claimed

- No live Telegram send/Gateway connect/restart/auth-retention was performed;
  those remain for independent live acceptance after review.
- The live viewer PID `107170`, Chromium `107220`, owner profile, native tabs
  and ports 8791/8799/9222 were not touched.
- Independent review is still required; this Builder does not self-approve.

## Artifacts / processes

- Judge-owned/immutable: `evidence/telegram-resilience-independent-runtime/**`
  and `...-runtime-r3/**` were read only, never modified.
- This round's evidence: `evidence/telegram-resilience-r4/**`.
- Disposable scratch retained (no recursive cleanup): `/tmp/opencode/red-base-31df`,
  `/tmp/opencode/red-base-775cabb`, `/home/node/.local/share/AdminbotE2E/probe-*`.
  Probe Chromium/wrapper processes are terminated; no listeners on
  8791/8799/9222 from this work.
- `owner-login-verification.json` is parent-owned and is not committed here.
