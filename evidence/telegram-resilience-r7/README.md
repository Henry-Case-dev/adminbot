# Telegram E2E resilience — r7 reply binding / media upload ownership

- Original base: `775cabb80281ce0cdc3041914e2d96a6fe882513`
- Corrections base: `df7a2d5f7c3358590b00ce6c8aee97e4bb56e3b4`
- Candidate (code): `b88e0b68f0fcf5b6761af8fc36de01dc8e7cd137`
- Evidence HEAD: see `git rev-parse HEAD` after the evidence commit.
- Diff binding: base `df7a2d5f`, exact three paths, SHA-256
  `88cd2f7f323d6795694e1fb30d71871cd9b6f00779dae3bbe176e3edf8e09a59`,
  24706 bytes (`source-manifest.json`).
- Per-file hashes and full client/browser/runner/scenario/locking boundary are
  in `source-manifest.json` / `source-deps.md`.

## R2.1 — reply reservation bound to the exact target

- The actual reply producer stores `op:"send"`, `reply:true`, exact
  `message_id` target, text and baseline. The validator now requires the
  target for any reply reservation and the stored signature must agree with
  the reconstructed reservation fields (op/kind/text/media/target/options).
- Missing target or a changed well-typed target is corruption: ledger
  unavailable, typed failure, zero effects, raw bytes preserved.
- Recovery requires `reply:true` + target; it never substitutes `None` or
  credits an ordinary same-text own message. A valid target-42 reply recovers
  the own `replyTo:42` record once; ordinary/wrong/ambiguous messages stay
  unknown with no resend; a different requested target is
  `request_id_mismatch`.
- Actual positives: text send/reply and non-target semantics still work.

## R2.1 — media input ownership lifecycle

- Photo/album inputs are resolved and reserved before effect. Only after the
  reservation succeeds are their paths recorded under the request id.
- A pre-effect reservation `_save` failure now preserves every staged input;
  the same-id retry after healthy storage performs exactly one media effect.
- The service calls `settle_request` only after `BrowserReplayStore.complete`
  durably succeeds, releasing staged files after a known completed request.
  Unknown/post-effect/non-durable completion keeps them; managed
  `prune_artifacts` remains the eventual cleanup. This is not a new registry:
  the existing runtime/service/store lifecycle owns it.

## Checks

- `pytest tests/test_telegram_e2e_browser_resilience.py
  tests/test_test_environment_registry.py -q` → **82 passed**
  (`pytest-green.txt`).
- `py_compile` all changed tool/test files → PASS (`pycompile.txt`).
- RED on base `df7a2d5f`: `red-base-df7a.txt`:
  - missing reply target falsely completed with an ordinary same-text message;
  - changed well-typed target cross-bound a reply to 43 for a request to 42;
  - photo/album reservation save failure deleted the staged input and the
    healthy same-id retry failed with a missing file.
- Independent r6 executor R2 controls replayed read-only
  (`executor-probe-replay.txt`): **94/94 PASS, 0 RED**, including actual
  31df reply producer missing/valid/wrong/cross target, actual photo/album
  save-failure preserve/retry/replay, and all prior ledger/media/reply/R2.4
  controls.
- Prior r6 actual positives retain: missing-baseline corruption, v1 migration
  round-trip, fake attachment shape, explicit null parts, actual producer
  shapes, concurrency/lock/crash-restart, R3/R4 unchanged controls.

## Residual / process

- No live Telegram send/Gateway connect/restart/auth/retention/failover; no
  deployment and no full acceptance.
- Live viewer PID `107170`, Chromium `107220`, owner profile/native tabs and
  ports 8791/8799/9222 were not touched.
- Executor evidence r3/r4/r5/r6 was read only, never modified.
- Own probe processes stopped; scratch retained without recursive cleanup:
  `/tmp/opencode/red-base-df7a`, `red-base-31df`, `red-base-775cabb`,
  `red-base-bfd7`, `/home/node/.local/share/AdminbotE2E/probe-*`.
- `owner-login-verification.json` remains parent-owned, not committed.
