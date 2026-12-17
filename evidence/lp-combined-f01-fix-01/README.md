# LP-COMBINED-F01-FIX-01 — F-01 prompt save after reload root-cause fix

Builder evidence for finding **F-01 (HIGH)** from
`evidence/lp-combined-visual-accept-01` (commit
`c2dfdef83e80933366c02995783a05d4ce999f77`), on branch
`release/2.58.352-lp`.

- Base release HEAD: `d5ec0fcebdce8a597ab0df4c0dd1800823b705ea`
- Base product candidate: `ddf0d602426cec6d2bb9775478c6ab9d6f2a12ab`
- Product fix commit: `d04d56a435767df12dfc498ef97bf93f7f748251`
  (tree `b199fae45ac18f1dfc5a1cadf2341784647e5932`)
- Evidence base HEAD (this evidence commit adds only under
  `evidence/lp-combined-f01-fix-01/**`): `d04d56a435767df12dfc498ef97bf93f7f748251`.
  The actual pushed evidence HEAD containing these files is reported by the
  Builder final response.
- Worktree: `/scratch/worktrees/b09e23f3a1543f6e/LP-COMBINED-RELEASE-01`
- APP_VERSION remains `2.58.352`; schema global `user_version 65` / shop `56`;
  prompt factory fingerprint remains `1ade908a92cc` (`seal_integrity {}`);
  prompt bytes, AGENTS, workflow, media untouched.

**Surface notice:** HTTP proof ran on a local isolated real-candidate app
stand (real FastAPI routes/config cache/chat_params/prompt registry/journal;
in-memory PostgreSQL boundary, Telegram initData/Bot API/Stars/effect queue,
LLM/intent boundaries simulated). **This is local simulation, not official
Telegram and not production.** No deploy/workflow/workflow DB changes were
made.

## Product changes (commit `d04d56a43`)

- `web/app.js`: per-page operation nonce + `makeOperationId(prefix, seq)`,
  used by `persistItems` and all config/prompt operation call sites
  (`op-`, `sticky-`, `modc-`, `mod-`, `modg-`, `del-`). Explicit retry
  `operationId` remains untouched, preserving in-action idempotency.
- `web/api/routes.py`: prompt operation cache entries bind to canonical
  SHA-256 request fingerprint (scope/chat_id/actor/reason/kind + all prompt
  items: block_id, exact text, expected_updated_at, set_level). Same
  operation_id + same payload replays cached result; same operation_id +
  different payload returns explicit HTTP 409
  `operation_id_conflict` without writing. Cache guarded by
  `threading.Lock`; in-flight reservation prevents concurrent different-payload
  reuse and waits on identical in-flight retry; errors/cancellation release
  reservation.
- `tests/test_pvr_backend_state.py`,
  `tests/test_prompt_library_inheritance_01.py`,
  `tests/js/prompt_operation_id_reload_test.js`: focused regressions.

Root cause, fix and test details: `F-01-fix.md`.

## Verification summary

| Check | Result | Evidence |
|---|---|---|
| Focused new pytest regressions (4 tests) | 4 passed | `checks/tests.txt` §1 |
| Relevant prompt inheritance/conflict/audit/versioning/readback/migrations/checkup-truth files | 190 passed | `checks/tests.txt` §2 |
| JS reload/idempotency contract test + affected save UI JS tests | all passed | `checks/tests.txt` §3 |
| `node --check` and Python 3.12 `py_compile` | passed | `checks/tests.txt` §3–4 |
| Isolated stand HTTP repro after fix | 8/8 checks true, all_pass=true | `checks/reload-idempotency-fixed.txt`, `raw/reload-idempotency-fixed.json` |
| Broad relevant Python suite | 242 passed, 4 failed (all base-identical) | `checks/tests.txt` §5 |
| Full `node tests/js/*.js` (155 files) | 135 passed, 20 failed (all base-identical) | `checks/tests.txt` §6 |

Base-identical failures were confirmed by running the same 4 Python tests and
the same 20 JS tests on a clean `git archive HEAD` base tree: all fail
identically there and are unrelated to the F-01 changes.

## O-01 decision

O-01 (LOW, 320px active `История` tab partially offscreen inside horizontally
scrollable `.workspace-tabs--scroll` strip) is documented as a pre-existing
shared-component residual; no shared workspace-tabs/CSS change was made.
See `O-01-decision.md`.

## Gaps / limits

- No new official Telegram or rendered browser visual acceptance was run for
  this focused code defect; the fix was proven through real HTTP on the local
  isolated stand plus the real `web/app.js` Node contract test. The visible
  save error path uses the existing `persistItems` failure/toast/draft
  preservation behavior; no UI copy/layout changed.
- O-01 remains a pre-existing LOW residual not fixed here.
- Stand boundary simulation is not production/Telegram acceptance; no deploy
  was performed and the workflow task was not modified.

## Retained evidence paths

Retained under `evidence/lp-combined-f01-fix-01/`:

- `README.md` — this summary.
- `F-01-fix.md` — F-01 root cause, fix, regression proof.
- `O-01-decision.md` — O-01 residual decision.
- `identity.json` — candidate/fix/evidence identity.
- `checks/commands.txt` — exact reproduction commands.
- `checks/tests.txt` — compact test log and honest base-identical failures.
- `checks/reload-idempotency-fixed.txt` — human-readable stand probe output.
- `raw/reload-idempotency-fixed.json` — raw probe statuses/responses/checks.
- `scripts/reload_fixed_probe.py` — small probe script used for the HTTP proof.
- `SHA256SUMS` — checksums of retained evidence files.

Temporary stand/root and base-archive copies under `/tmp/opencode/` are
disposable and were cleaned after verification.
