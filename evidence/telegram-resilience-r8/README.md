# Telegram E2E resilience — r8 cleanup original request identity

- Original base: `775cabb80281ce0cdc3041914e2d96a6fe882513`
- Corrections base: `b88e0b68f0fcf5b6761af8fc36de01dc8e7cd137`
- Candidate (code): `1d4c65150413a41aed7ac5fb90f760f9c5680df4`
- Evidence HEAD: see `git rev-parse HEAD` after the evidence commit.
- Diff binding: base `b88e0b68`, exact three paths, SHA-256
  `43244c9f00db61d7b7798360a69b121df09c2d4868e4fa57f8029280b8586b43`,
  11531 bytes (`source-manifest.json`).
- Per-file hashes and full client/browser/runner/scenario/locking boundary are
  in `source-manifest.json` / `source-deps.md`.

## R2.5 — cleanup `--last` signature identity

The actual cleanup producer signs the **original request** (`last` or `ids`,
`full_wipe`) but the reservation also stores the resolved owned message ids.
Previously the signature helper preferred resolved `ids`, reconstructing a
different request and marking fresh loads `invalid_binding`, blocking the
whole ledger including good records.

- New cleanup reservations store `request_args` — the exact validated original
  request — alongside resolved `ids`, `last`, `full_wipe`.
- `_reservation_signature_matches` uses `request_args` when present. Legacy b88
  records without it try both legitimate original forms (`last` and `ids`,
  with/without `full_wipe`), each still bound by the stored signature. No check
  is skipped and the cleanup branch is not weakened.
- Valid `cleanup --last 3` with actual owned ids `[1,2,3]` completes, saves,
  fresh-loads and replays the same id with no effect; a good record in the same
  ledger remains available.
- Explicit `--ids [1,2,3]` and `--last` with an empty resolved id set are
  positive. A different `last`/`ids` request remains `request_id_mismatch`;
  malformed `request_args` is fail-closed with raw bytes preserved.

## Checks

- `pytest tests/test_telegram_e2e_browser_resilience.py
  tests/test_test_environment_registry.py -q` → **86 passed**
  (`pytest-green.txt`).
- `py_compile` all changed tool/test files → PASS (`pycompile.txt`).
- RED on base `b88e0b68`: `red-base-b88.txt` — actual cleanup `--last3`
  producer completed and a good text record completed, then fresh store
  `invalid_binding`, both ids unavailable, replay false. Explicit ids control
  was unaffected.
- GREEN: `test_cleanup_last_signature_replays_with_resolved_ids`,
  `test_cleanup_ids_and_empty_last_resolved_positive`,
  `test_cleanup_different_request_still_mismatches`,
  `test_cleanup_malformed_request_args_preserves_bytes`.
- Prior r7 independent 103-control proof and r6/r5/r4 positives are retained;
  no unrelated CDP live audit was repeated.

## Residual / process

- No real Telegram delete/history action; only the isolated fake edge was used.
- No live Gateway start/authenticated send/auth-retention/lifecycle/failover/
  deploy; no self-approval or full acceptance.
- Live viewer PID `107170`, Chromium `107220`, owner profile/native tabs and
  ports 8791/8799/9222 were not touched.
- Executor evidence r3–r7 was read only, never modified.
- Own probe processes stopped; scratch retained without recursive cleanup:
  `/tmp/opencode/red-base-b88`, `red-base-df7a`, `red-base-31df`,
  `red-base-775cabb`, `red-base-bfd7`,
  `/home/node/.local/share/AdminbotE2E/probe-*`.
- `owner-login-verification.json` remains parent-owned, not committed.
