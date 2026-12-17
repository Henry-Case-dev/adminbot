# F-01 (HIGH) — prompt save after reload silently skipped

Status: **fixed in product commit `d04d56a435767df12dfc498ef97bf93f7f748251`**
(branch `release/2.58.352-lp`, base `d5ec0fcebdce8a597ab0df4c0dd1800823b705ea`,
product candidate before fix `ddf0d602426cec6d2bb9775478c6ab9d6f2a12ab`).

## Root cause (confirmed from finding evidence)

Finding evidence: `evidence/lp-combined-visual-accept-01/FINDINGS.md` and
`checks/reload-idempotency-repro.txt` / `raw/reload-idempotency-repro.json`
(commit `c2dfdef83e80933366c02995783a05d4ce999f77`).

1. `web/app.js` kept `_opSeq: 0` in the Vue instance. Every page load/reload
   restarted it at `op-1`, and `persistItems` sent that value as
   `operation_id`.
2. `web/api/routes.py` cached successful prompt writes in process-global
   `_PROMPT_OP_RESULTS` keyed only by `(operation_id, scope, chat_id)` for
   900 s and returned the cached result without comparing keys/values/CAS
   tokens. A second save after reload with a different V2 therefore got the
   cached V1 HTTP 200 response and no write happened.

## Fix

Client (`web/app.js`):

- Added per-page `OP_PAGE_NONCE` (`crypto.randomUUID()` with timestamp +
  `Math.random` fallback) and `makeOperationId(prefix, seq)` producing
  `<prefix>-<nonce>-<seq>`.
- `persistItems` default `op-*` and explicit `sticky-*`, `modc-*`, `mod-*`,
  `modg-*`, `del-*` call sites now include the page nonce. Retry/double-click
  of one action still passes the same explicit `operationId`, so in-action
  idempotency is preserved, while a reload cannot reuse the previous page's
  operation id.

Server (`web/api/routes.py`):

- `_PROMPT_OP_RESULTS` entries now bind to a canonical SHA-256 fingerprint of
  the exact prompt write request (scope, chat_id, actor, reason, kind, and
  every item's block_id, exact text, `expected_updated_at`, `set_level`).
- Same `operation_id` + same fingerprint still replays the cached successful
  result without a second write (legitimate retry).
- Same `operation_id` + different fingerprint returns explicit HTTP 409
  `{"code": "operation_id_conflict", "message": ..., "applied": []}` and
  performs no journal write. It is not treated as CAS conflict by UI; the
  existing `persistItems` error path reports "Не сохранено" and keeps the draft.
- Cache access and eviction are guarded by `threading.Lock`. An in-flight
  request reserves its key under the fingerprint; a concurrent different
  payload gets conflict immediately, while concurrent identical payload waits
  for the result (cancellation/error releases the reservation so retry is
  honest). Existing TTL/size limits (`900 s`, `512` entries) unchanged.

Prompt journal/inheritance/409 CAS/audit/bytes remain on the same existing
path; conflicts are raised before any journal call.

## Regression tests

- `tests/test_pvr_backend_state.py::test_api_config_reused_operation_id_with_changed_payload_conflicts`
  — global HTTP save V1; same op + V2 => 409 `operation_id_conflict`, value,
  revision and activation count unchanged; exact original retry => same 200
  response and no new revision; new op => V2 applied, new revision, V1 kept.
- `tests/test_pvr_backend_state.py::test_prompt_operation_cache_reservation_is_payload_bound`
  — fingerprint binding and in-flight reservation conflict/pending/release.
- `tests/test_prompt_library_inheritance_01.py::test_save_after_reload_conflict_same_op_and_applies_with_new_op`
  — chat prompt save V1, exact retry idempotent, reused `op-1` + V2 => 409 no
  write/token change/event, new page op applies V2 and creates new revision while
  V1 stays in history and global stays unchanged.
- `tests/js/prompt_operation_id_reload_test.js` — real `web/app.js` loaded
  twice (simulated reload with `_opSeq=0`) yields distinct `op-<nonce>-<seq>`
  ids; within-page sequence unique; explicit retry id wins; `randomUUID` absent
  fallback also unique across loads; UI treats 409 `operation_id_conflict` as
  explicit error, not saved/CAS-conflict.
- Existing idempotency test `test_api_config_save_is_idempotent_by_operation_id`
  remains green.

## Live HTTP proof on isolated local real-app stand

`scripts/reload_fixed_probe.py` against real candidate app stand (real FastAPI
routes/config cache/chat_params/prompt registry/journal; external PG/Telegram/
Stars/LLM boundaries only simulated; not official Telegram/production):

- `checks/reload-idempotency-fixed.txt`
- `raw/reload-idempotency-fixed.json`
- All checks true: POST#1 op-1 V1 applied; POST#2 op-1 V2 -> 409
  `operation_id_conflict`, server stays V1/rev1; exact retry op-1 V1 same
  response; unique op-page2-1 V2 applied and creates rev2; both revisions
  preserved in history with matching hashes.

## Base-identical failure distinctions

New regression tests pass. The broad relevant Python suite still shows 4
unrelated failures and full `node tests/js/*.js` still shows 20 unrelated
failures; all 4 + 20 were reproduced with exit 1 on a clean `git archive HEAD`
(base archive) as well and are untouched by this fix. Details in
`checks/tests.txt`.
