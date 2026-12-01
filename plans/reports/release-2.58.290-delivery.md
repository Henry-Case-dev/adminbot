# Release 2.58.290 — delivery evidence

- Candidate: `24d7c24392d5558d9c5f6d44a66bcb23b135022b` (tree `d0f4cc483cb2a10568bea40dd80a59a3a32ef0ba`)
- Base: `47ca9e6c5` (2.58.289)
- Review: `plans/reports/release-2.58.290-review.md` commit `bac929b20` — APPROVED_FOR_DEPLOY
- Assembly: `plans/reports/release-2.58.290-assembly.md` (15/17 product/test files byte-identical to AR-C4 `e55d3b959`, AR-C5 `3eb9ff4a3`, probe `36230c82`; two deliberate unions reviewed as code: `direct_chat_service.py` = AR-C4 additions only on top of AR-C5, `action_runtime.py` = AR-C5 three hunks with AR-C1/C2 intact; no `f285cea97`)

## Deployment

- Branch `release/2.58.290` pushed without force; production deployed the exact candidate (not the review commit on top).
- Production HEAD `24d7c2439…`, tree `d0f4cc483…`, `APP_VERSION=2.58.290`; ancestry from `47ca9e6c5` verified.
- `/healthz` local and public 200/2.58.290; unit active, MainPID 2597990, NRestarts 0.
- Journal 2960 lines after restart: 0 `Cannot send a request, as the client has been closed`, 0 ImportError; 3 ERROR on the new PID = 1 expected takeover incident (watchdog recovered an interrupted checkpoint, then sweep success) + 2 pre-existing anticliche/wikipedia fetch errors; 4 tracebacks = 2 pre-existing mca_experience `TimeoutError` warnings (81 such warnings and 210 tracebacks exist before this release).
- Schema `user_version=51`, 134 tables, `quick_check=ok`, `migrations: pending=[]` — no migration.
- Disk 40G free, audit 19.5 GiB (db_backup 1, deploy_backup 2 keep=2), `cleanup --apply` deleted 0.
- Saved settings untouched: `.env` mtime unchanged, `bot_settings` 566 rows with max `updated_at` before the deploy; no keys/connections changed.
- Rollback `47ca9e6c5` (code-only), not executed.

## Probe «Проверить» (real API, signed global-admin initData, local production)

- `direct_main` three clicks ≥5 s apart: `ok=true, 200`, 2927/3416/2453 ms.
- `direct_fallback` three clicks: `ok=true, 200`, 4167/1969/2337 ms.
- Deliberately wrong payload-only key: `ok=false, 401`, sanitized error — no false green.
- Block without secret (`media_share`): `ok=false`, honest "секрет подписи не задан".
- Rate limit: repeat <5 s → 429 with the documented message.
- Unknown block → honest unknown-block error.
- No `empty_response`/`reasoning_only` in the window.
- Note: the production reserve is configured (apinet + key) and stable `ok`, so `not_configured` for the reserve was not observed; the honest `not_configured` path was confirmed on the secret-less block.

## Reconciliation / double debit

- `image_reservation`: 14 rows, all `committed`, 0 in-flight, none from today (active path is legacy/consume as in 2.58.288); no `(chat_id, day, source, message_id)` duplicates.
- `worker_budget`: today global image_calls=5, test chat = 1 (from 2.58.288, not after this deploy); no increase after 2.58.290.
- `mca_bot_outputs`: 2152 rows, all `delivered`; no `(chat_id, tg_message_id, revision_no)` duplicates; 63 `media_caption` receipts all carry `content_ref`; 0 artifact receipts without a `mca_media_assets` row.
- Destructive fault injection was not performed on production. Unit proof on the candidate (20/20): reaper terminal → `delivery_unknown`, unknown Telegram outcome → `delivery_unknown` not regeneration, restart with claimed attempt → single `delivery_unknown`, replay → no second send/debit, media completion backfills a missing receipt once.

## Honest gap — live Telegram E2E not executed

All transports were checked and are externally unavailable:
- Telethon/MTProto from the workstation: 6 timeouts → `Connection to Telegram failed 5 time(s)`; no local proxy listening (2080/1080/7890/10808/9050).
- Telegram Web: shows QR login; the previously used Brave profile has an empty Telegram store (session logged out); the current extension profile has no Telegram cookies.
- From production as an MTProto client: `lightnight.session` has an empty auth_key; a fresh login needs the account's code/QR.

Therefore the live scenarios (simple image → one photo; complex request without command words → photo + text; explicit second command; error path with a non-stuck breaker) were not run and no mock is reported as live. This is an external access prerequisite (one-time QR/web login of the test account), not a defect of the candidate; rollback would only restore the defects the release fixes.

## Non-blocking

- R290-N1: no dedicated test for the new text-path `ensure_media_receipts` call site (the function is covered incl. idempotency).
- R290-N2: one receipt per artifact with a single `tg_message_id` could over-credit a multi-artifact step with one send; watch in postdeploy (not reproducible for image steps).
- R290-N3: stale `ToolContext.image_delivered` docstring (file outside the diff).
- `.deploy/release.json` remains stale (pre-existing), identity proven directly.
