# Telegram E2E resilience — r6 reservation contract / v1 migration / attachment-shaped text

- Original base: `775cabb80281ce0cdc3041914e2d96a6fe882513`
- Corrections base: `bfd7eb6b79e0eed11eb66d6038ec4b6b15c75fe2`
- Candidate (code): `df7a2d5f7c3358590b00ce6c8aee97e4bb56e3b4`
- Evidence HEAD: see `git rev-parse HEAD` after the evidence commit.
- Diff binding: base `bfd7eb6b`, exact three paths, SHA-256
  `584b0d5e6d230c54f08b6efafe8f08c5055674540cb73e14a54393422119a1ef`,
  23470 bytes (`source-manifest.json`).
- Per-file commit hashes and full ProcessLock/ScenarioLock/scenario/client/
  browser/runner boundary are in `source-manifest.json` / `source-deps.md`.

## R2.1 — op-specific reservation contract; no baseline default

- `_normalize_v2_record` validates the actual producer reservation for its op:
  - text/reply: `kind:"text"`, non-empty text, boolean reply, valid target,
    **non-negative baseline required**;
  - photo/album: path(s)/caption/target shape;
  - click/vote/retract/cleanup/scenario: their required fields.
- A reservation missing `baseline` is corruption, not a default-0 recovery.
  The ledger becomes unavailable (`invalid_reservation`), effects are zero,
  and the raw bad bytes are preserved.
- The runtime recovery path independently refuses an incomplete reservation
  with `BrowserUnknownEffect`; it no longer manufactures baseline 0.
- Valid actual 31df reserved text/reply with baseline still recovers without a
  resend. Actual 31df reserved missing-baseline fixture is typed unavailable.
- RED on bfd7: missing-baseline record accepted, old own message 1 falsely
  credited, ledger overwritten. GREEN: `red-base-bfd7.txt` controls +
  `test_actual_31df_reserved_missing_baseline_fails_closed`,
  `test_missing_baseline_is_not_manufactured_as_zero`.

## R2.5 — v1 migration -> v2 save -> fresh reload

- v1 top-level `completed`/`pending` records migrate to explicit
  `binding:"legacy_unbound"` records. Old ids stay available-but-unbound:
  retries return typed unknown/unbound with no repeat effect.
- The loader also recognizes the already-persisted v2 null-binding shape
  (`signature:null`, `fingerprint:null`, `parts:null`) produced by the old
  migrator as legacy-unbound, not corruption.
- New valid records in the same ledger remain usable across migration, save
  and fresh reload; the old record remains unknown and does not repeat.
- RED on bfd7: migrate → new valid request → save v2 → fresh load
  `invalid_binding`, whole ledger unavailable, new id unreplayable. GREEN:
  `test_v1_migration_roundtrip_keeps_new_requests_usable`,
  `test_already_v2_migrated_null_binding_shape_is_accepted`, using the actual
  775cabb v1 producer fixture.

## Third finding — attachment-shaped text must not become text-only

- A 31df record with `reservation.kind:"text"` but attachment-like
  `path`/`paths` fields and no `parts` is **not** normalized to `parts: []`.
  It stays unbound; a retry returns `request_id_unbound` with no replay or
  false confirmation.
- An explicit empty `parts` list also cannot erase the attachment shape; the
  record remains unbound.
- Actual 31df fake-attachment fixture proves the RED behavior on bfd7 and the
  GREEN r6 behavior. Prior legitimate text/reply missing-parts remains
  replayable; explicit null parts remains corruption; old media missing parts
  remains unbound.

## Checks

- `pytest tests/test_telegram_e2e_browser_resilience.py
  tests/test_test_environment_registry.py -q` → **77 passed**
  (`pytest-green.txt`).
- `py_compile` all changed tool/test files → PASS (`pycompile.txt`).
- RED on base `bfd7eb6b`: `red-base-bfd7.txt` (missing baseline false
  completion/overwrite; v1 migration poisoning).
- Independent r5 executor R2 probes replayed read-only
  (`executor-probe-replay.txt`): **73 PASS / 1 RED**.
  - The three actual RED findings now PASS:
    `R2.1-missing-baseline-no-false-complete`,
    `R2.5-v1-migration-roundtrip-valid-new-record`,
    `R2.5-text-with-fake-attachment-shape`.
  - The remaining RED `R2.1-transient-save-retry-positive` uses a
    non-producer reservation `{"kind":"text"}` (no text/reply/baseline). Under
    the corrected op-specific contract that fixture is invalid, so the fresh
    reload is correctly `invalid_reservation`. The genuine positive (complete
    reservation + one-off save failure + retry + fresh reload) passes in
    `test_transient_save_failure_does_not_block_a_later_reservation`.
- Preserved prior actual controls: per-part media, reply target, survivor,
  fixed/port0 CDP, occupied port, startup cleanup (r4/r5 evidence unchanged).

## Residual / process

- No live Telegram send/Gateway connect/restart/auth-retention; no deployment.
- Live viewer PID `107170`, Chromium `107220`, owner profile/native tabs and
  ports 8791/8799/9222 were not touched.
- Executor evidence r3/r4/r5 was read only, never modified.
- Scratch retained without recursive cleanup:
  `/tmp/opencode/red-base-bfd7`, `/tmp/opencode/red-base-31df`,
  `/home/node/.local/share/AdminbotE2E/probe-*`, `r6-31df-fake-attach`,
  `r6-775-v1-producer`. Probe processes are terminated.
- `owner-login-verification.json` remains parent-owned, not committed.
