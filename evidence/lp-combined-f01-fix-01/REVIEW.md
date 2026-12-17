# Independent review — LP-COMBINED-F01-FIX-01

> Transcribed by Orchestrator from independent Reviewer session
> `ses_d83785aa1ffdP4luL8CB0wxA15` (2026-12-16). This is the Reviewer verdict,
> not an Orchestrator approval. Reviewer inspected read-only worktree
> `/workspace/adminbot/.review-f01-fix` at evidence HEAD
> `831a098c507d46acdee2a2367a01e97c7d89fdea`.

## Verdict: APPROVED / READY_TO_SHIP (code fix)

**Exact candidate:** `d04d56a435767df12dfc498ef97bf93f7f748251`
(tree `b199fae45ac18f1dfc5a1cadf2341784647e5932`, branch
`release/2.58.352-lp`, prior product candidate `ddf0d602426cec6d2bb9775478c6ab9d6f2a12ab`)
**Reviewed evidence HEAD:** `831a098c507d46acdee2a2367a01e97c7d89fdea`
**Recommended `review_ref`:** `evidence/lp-combined-f01-fix-01/REVIEW.md`
Read-only review; no files modified.

## What was independently verified

- **Client uniqueness across reloads — `web/app.js:36-56`:** `OP_PAGE_NONCE`
  uses `crypto.randomUUID()` with timestamp + `Math.random` fallback;
  `makeOperationId(prefix, seq)` emits `<prefix>-<nonce>-<seq>`. All six call
  sites updated (`sticky`, `modc`, `mod`, `modg`, `op`, `del` at lines 25956,
  29122, 29346, 29709, 42407, 44428); no stale bare `op-<seq>` pattern remains
  in `web/`. Explicit retry `opts.operationId` retained unchanged
  (`web/app.js:42406`), preserving in-action idempotency. Nonce changes on
  actual reload because the IIFE reruns; fallback also worked in real-app.js
  Node test.
- **Server fingerprint and conflict semantics — `web/api/routes.py:6987-7182`:**
  Fingerprint covers scope, chat_id, actor, reason, kind, per-item `block_id`,
  exact text, `expected_updated_at`, `set_level`. Same operation id + same
  fingerprint replays cached result (deep copy); same id + different
  fingerprint raises HTTP 409 `operation_id_conflict` with `applied: []`
  before any journal call. Cache access/eviction under `threading.Lock`;
  in-flight reservation returns `pending` for identical payload, `conflict`
  for different payload; `except BaseException` releases reservation on
  errors/cancellation. TTL/limits unchanged (`900s`, `512`); no new artificial
  caps/timeouts.
- **No bypass/regression:** All three `_write_prompt_items` call sites have
  permission/validation checks before cache path (`routes.py:1265-1353`,
  `3662-3759`, `8593-8621`); prompt journal/inheritance/CAS/audit remains
  existing `write_prompt_values` path. Version/schema/prompt identity remain
  `APP_VERSION=2.58.352`, `user_version=65`, shop schema `56`, factory
  fingerprint `1ade908a92cc`.
- **API/UI contract consistency:** Real `api()` throws `ApiError(status,
  detailObject)` (`web/app.js:17198-17210`); `persistItems` maps
  `detail.code=operation_id_conflict` to failed reason without treating it as
  CAS `conflict` (no conflict reload/draft overwrite) and reports
  `Не сохранено` (`web/app.js:42525-42634`). Existing draft-preservation path
  unchanged.
- **Regression tests exercise real code:** Python tests use real FastAPI
  `TestClient` routes and real `write_prompt_values` path with only external
  PG/journal boundary fakes; verify global/chat 409 no-write, unchanged
  value/revision/activation/token, exact retry response, new operation id
  applies V2, history preserved, reservation state transitions. JS test loads
  real `web/app.js` twice with `_opSeq=0` (simulated reload), checks distinct
  nonces/sequence/fallback and explicit retry id, exercises real `persistItems`
  409 handling. Existing idempotency test remains green.
- **Evidence consistency:** `evidence/lp-combined-f01-fix-01/` contains README,
  fix report, O-01 decision, identity, commands, test log, HTTP probe script,
  raw probe output, checksums. Probe output matches report: 8/8 checks true;
  409 response, unchanged V1/rev1, idempotent retry, V2 applied as new revision
  both retained. No secrets observed. O-01 documented as pre-existing LOW
  shared-component residual with no CSS/markup change.

## Blocking findings

None for the F-01 code fix in candidate `d04d56a435767df12dfc498ef97bf93f7f748251`.

## Nonblocking / remaining evidence gaps

1. Fresh rendered browser recheck pending non-author executor on fixed
   candidate; Builder evidence is local isolated HTTP + real-app.js Node test.
   No markup/CSS/copy changed in fix; rendered product acceptance still needed
   before production deployment.
2. No deploy/production verification; isolated local stand with external
   PG/Telegram/Stars/LLM boundaries simulated.
3. Base-identical failure assertions summarized in `checks/tests.txt` (4 Python
   + 20 JS in unrelated untouched areas); no separate base-run artifact in this
   evidence directory; does not block focused F-01 fix.
4. Concurrency coverage helper-level (reservation/conflict/pending/release
   unit-tested; no end-to-end concurrent HTTP waiter test); implementation
   lock/reservation reviewed sound.
5. Reviewer read-only tool constraints limited SHA/diff recomputation; files
   inspected read-only. Original visual FINDINGS referenced from c2dfdef.

## Russian outcome

Исправление F-01 по существу корректно: клиентский `operation_id` содержит
страничный nonce и не переиспользуется после reload, серверный кэш привязан к
SHA-256 отпечатку точного payload и возвращает явный 409
`operation_id_conflict` без записи при совпадении номера операции с другим
содержимым; точный повтор остаётся идемпотентным. Проверки реального
`web/app.js` и реального HTTP-маршрута подтверждают исправление; версия
2.58.352, схема 65/56 и отпечаток промптов `1ade908a92cc` не изменены.
**APPROVED / READY_TO_SHIP** для `d04d56a435767df12dfc498ef97bf93f7f748251`;
перед production-приёмкой остаются независимые свежие browser-проверки
сохранения после reload и проверка развёрнутого состояния. O-01 (низкий
остаточный дефект вкладок на 320px) обоснованно оставлен вне точечного
исправления.
