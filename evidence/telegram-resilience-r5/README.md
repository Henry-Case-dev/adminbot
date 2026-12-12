# Telegram E2E resilience — r5 ledger validation / 31df compatibility

- Original base: `775cabb80281ce0cdc3041914e2d96a6fe882513`
- Corrections base: `17a2d61cff727db17473d2966ea597b31fa9322b`
- Candidate (code): `bfd7eb6b79e0eed11eb66d6038ec4b6b15c75fe2`
- Evidence HEAD: see `git rev-parse HEAD` after the evidence commit.
- Diff binding: base `17a2d61c`, exact three paths, SHA-256
  `3442937c23326ade219b129ed9ecc83dd1192525996da5679466a2248a0be7aa`,
  17703 bytes (`source-manifest.json`).
- Per-file commit hashes and the full client/browser/runner/scenario/locking
  boundary are in `source-manifest.json` and `source-deps.md`.

## R2.1 — no silent drop / no invalid-state acceptance

`BrowserReplayStore._load` now validates the entire ledger before making it
available:

- A `requests` entry that is null/non-dict/invalid no longer disappears. One
  invalid used id sets `available=False`; every mutating effect fails closed
  and the bad bytes are preserved (never overwritten).
- Every v2 record requires a valid `state` (`reserved`/`completed`), non-empty
  `signature`/`fingerprint`/`op`, valid `parts` when present, and the
  state-specific `response`/`reservation`. An unknown state with otherwise
  valid binding is rejected, not executed.
- Missing fresh stores and the permitted legacy top-level
  `completed`/`pending` shape still load. A transient `_save` failure remains
  retryable and does not permanently ban the store.
- Non-dict/invalid legacy values are rejected as `invalid_record`.

RED on `17a2d61c` (`red-base-17a2.txt`): null entry silently skipped, available
true, used id ran a new effect and the file was overwritten; bogus state with
valid binding executed. GREEN is covered by
`test_invalid_v2_record_blocks_the_entire_ledger` (null/state/parts/missing
fields), corrupt-ledger effect checks, and valid-missing-store tests.

## R2.5 — exact 31df text/reply compatibility

The actual 31df v2 producer wrote text/reply records with full
`signature`/`fingerprint` but **no `parts` field**. r5 normalizes that exact
shape as a no-attachment binding using the stored account/chat/bot, op, reply
target and payload; legitimate completed text replays and reserved text/reply
recover without a resend.

- `31df-produced-ledger.json` is produced by the actual 31df code paths
  (completed text, reserved text, reserved reply) and hashed in the source
  manifest.
- Explicitly null/invalid `parts` is corruption (whole ledger unavailable),
  distinct from a missing field on an old text record.
- Old media without `parts` is **not** invented: it stays unbound, is never
  replayed, and does not weaken real media SHA-256/size checks.
- A legacy media record surviving a ledger round-trip remains without a
  `parts` field (no self-corruption).

RED on `17a2d61c`: the 31df completed text returned `request_id_unbound`, the
reserved text raised a media-binding error, and no legitimate replay/recovery
was possible. GREEN:
`test_31df_v2_text_completed_replays_without_parts`,
`test_31df_v2_text_and_reply_reserved_recover_without_resend`,
`test_31df_v2_media_without_parts_is_unbound_not_replayed`,
`test_v2_text_missing_parts_is_compatible_but_parts_null_is_not`,
`test_legacy_media_without_parts_survives_a_ledger_round_trip`.

## Preserved prior fixes

All r4 protections remain: per-part media binding, actual adapter `replyTo`,
survivor-first `ensure_session`, real fixed/port0 Chromium ownership,
occupied foreign fixed-port rejection, startup cleanup, crash/restart
reservations, scenario non-resumability, and live tab/conflict handling.

## Checks

- `pytest tests/test_telegram_e2e_browser_resilience.py
  tests/test_test_environment_registry.py -q` → **71 passed**
  (`pytest-green.txt`).
- `py_compile` all changed tool/test files → PASS (`pycompile.txt`).
- RED on base `17a2d61c`: `red-base-17a2.txt`.
- Independent executor R2 probes replayed read-only
  (`executor-probe-replay.txt`): storage failure, eviction boundaries,
  completed text/reply/media mismatch, concurrency, crash/restart
  text/click/vote/scenario PASS. Pending/reply cases raise the intended typed
  rejection and stop the frozen script before `record()` (no resend).
  R3/R4 code paths are unchanged from 17a2d61c; their actual r4 probes remain
  in `evidence/telegram-resilience-r4/**` (normal fixed/port0, foreign CDP,
  occupied port, profile-in-use, startup cleanup).

## Residual / process

- No live Telegram send/Gateway connect/restart/auth-retention; independent
  review and live acceptance remain.
- Live viewer PID `107170`, Chromium `107220`, owner profile/native tabs and
  ports 8791/8799/9222 were not touched.
- Executor evidence `...-runtime/**` and `...-runtime-r3/**` were read only,
  never modified.
- Scratch retained without recursive cleanup:
  `/tmp/opencode/red-base-17a2`, `/tmp/opencode/red-base-31df`,
  `/home/node/.local/share/AdminbotE2E/probe-*`, plus the 31df producer
  scratch. Probe Chromium/wrapper processes are terminated.
- `evidence/telegram-resilience-r3/owner-login-verification.json` remains
  parent-owned and is not committed.
