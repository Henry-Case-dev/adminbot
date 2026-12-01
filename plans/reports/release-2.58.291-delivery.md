# Release 2.58.291 — delivery evidence

- Candidate: `bfea4f1646adf9f678f3070f08d6b447dafb2aa6` (tree `f02f9666d7a86b05bfac030dabba29daa8005bf2`)
- Base / previous production: `24d7c24392d5558d9c5f6d44a66bcb23b135022b` (2.58.290)
- Review: `plans/reports/release-2.58.291-review.md` commit `ac0e56aac` — APPROVED_FOR_DEPLOY
- Branch `release/2.58.291` pushed without force (tip `ac0e56aac`); production checked out the exact candidate, not the review commit on top.

## Deployment (single sequential SSH sessions, short timeouts, no retries after auth failure)

- Pre: `HEAD=24d7c2439`, tree `d0f4cc483`, `APP_VERSION=2.58.290`, tracked-clean, unit active, NRestarts 0, 41.3 GB free.
- Fetch `refs/heads/release/2.58.291` → ancestry `24d7c2439 → bfea4f164` verified, candidate is in the pushed branch, tree matches.
- `git checkout -B release/2.58.291 bfea4f164` → HEAD/tree exact, tracked-clean, `git diff HEAD` empty; on-disk `APP_VERSION = "2.58.291"`.
- `systemctl restart admin_bot`; local `/healthz` 200 and public `https://admin-bot.duckdns.org/healthz` 200, both `{"status":"ok","version":"2.58.291"}`; unit active, `NRestarts=0`, MainPID 2653634.
- `/api/status` (signed global-admin initData, local): `bot.version=2.58.291`, `state=polling`, `local_api=true`, disk 57.8%.
- Journal since restart (3393 lines, ~40 min): 0 `client has been closed`, 0 `ImportError`, 0 HTTP 500, 0 CRITICAL; 2 ERROR + 4 tracebacks = pre-existing `anticliche_worker` wikipedia fetch errors and `mca_experience_jobs` «semantic batch failed — retry next pass» (same classes documented before 2.58.290).
- Schema unchanged: `user_version=51`, 134 tables (identical to pre-deploy), `quick_check=ok`; no migration, no DDL in the diff.
- Disk: audit 19.5 GiB (db_backup 1, deploy_backup 2 keep=2) before and after; `disk cleanup --apply` deleted 0; 41.3 GB free.
- Saved state untouched: `.env` sha256 + mtime identical, `bot_settings` 566 rows with identical md5 of key/value pairs and unchanged `max(updated_at)`; no flags, keys, prompts, connections or defaults added by the release (version-only change in `config/settings.py`).
- Rollback: `24d7c2439` (code-only; no schema/data change), ref present on the host, not executed.

## Inspector / AR-C6 on real production data

API (`GET /api/analytics/execution/latest`, real production rows, read-only):

- Live "latest" after the restart is the honest empty shape: `run_id=null`, `nodes=[]`, `actions=[]` (the run snapshot store is in-memory and explicitly documented as lost on restart), UI shows «Последний ответ ещё не планировался… Данных нет.»
- Real run `bbdebf724e1a4ec2916235faea385b01` (production image generation): `models` l1_planner `nvidia/nemotron-3-ultra-550b-a55b:free` / provider `—`, l2_writer `z-ai/glm-5.3-flash-uncensored` / `—`; `actions[0]` tool `image_generation`, status `ok`, `asset_id art_9b73b79236f6173ef74da3c4b7adf7f4`, `sha256 46f69a03943237b2…`, `mime image/png`, `byte_size 1749015`, `delivery_status delivered`, `receipt_message_id 18183`; `policies` `{tool: image_generation, auth_class: paid_media, effect: create, idempotent: false, retryable: false}`; `delivery.receipts[0]` output 2148, `tg_message_id 18183`, `content_ref artifact:art_9b73…`, delivered; `action_comparison` match «Артефакт art_9b73… доставлен сообщением tg:18183».
- Real run `34e4156809b94f11a73c1c276bb77fbf` (production summary): 3 model rows (l1_clusterizer/stage1/stage2, provider `—`), action `reply` delivered `tg:15`, comparison match.

Playwright (deterministic, production URL, real signed global-admin session; request interception only for loading/error states and to render the exact captured API payload):

- desktop 1440×900 and mobile 390×844 render 2 nodes: «Модели · выбранные» and «Действие · image_generation»; expanded axes show `asset_id/asset_kind/sha256/mime/byte_size/receipt_message_id/delivery_status`; «План → Факт» ✓ Совпало; «Доставка · reply» for the summary run (`tg:15`).
- empty state: honest «Данных нет»; loading: spinner visible, then 2 nodes; error (500): graceful «Данных нет», no page errors, no crash.
- Overflow: desktop doc 1425 / win 1440, block 1177/1175; mobile doc 390 / win 390, block 359/357 — no page overflow.
- No leaks in the rendered block or the API payload: no `content_text`, prompt text, full `content_hash`, base64 blobs, tokens or keys; only ids/codes/numbers and a 16-char sha prefix.

Browser Use (independent render, real Brave, production URL, real session):

- Authenticated app («Owner · admin»), «Аналитика → Саммари» block present with the honest live empty text; mobile 390×844: doc 390 = win, block 357/357, no overflow. Screenshots: desktop 1563×921 window, mobile 390×844.
- Limit: the in-memory snapshot ({goal}, bound inputs, per-call allow/deny) exists only for a live turn and is lost on restart, so no historical run can show those fields; a live Direct turn was not possible (see below). Goal/bound-input/policy-deny paths are covered by the reviewed AR-C6 tests; the durable action/receipt/policy-declaration layer was verified on real data above.

## Factcheck FCT221-R3-F1 (deployed code)

- Pure aggregation in the deployed process: `refuted` + parts all `insufficient_evidence` → `insufficient_evidence`; `refuted` + all parts `refuted` → `refuted`; `supported` + unverified parts → `insufficient_evidence`; `refuted` with `basis_marked` → `refuted`.
- Deployed test file `tests/test_fc_trust_fct221_r3_top_refuted.py` run against the deployed checkout: 13 passed (no cache artifacts left).

## Image edit — honest external blocker

- Single-image edit and base+2-references were **not** run: the Telethon session has an empty `auth_key` (length 0, logged out), MTProto from the workstation is unavailable, and Telegram Web in the available browser is at the QR-login screen. This is the same external prerequisite as 2.58.290 (one-time login of the test account), not a defect of the candidate; no mock is reported as live.
- A standalone capability probe in a separate CLI process reports `not_configured/key_absent` because hot-config keys live in the running bot process, so it is not representative and is not claimed as effective-state evidence.

## Non-blocking

- The inspector's `latest` mode requires a live (post-restart) run: after the restart the block honestly says there is no data until the next Direct answer. Documented ADR-1026-10 limitation, unchanged by this release.
- Pre-existing `anticliche_worker` / `mca_experience_jobs` warnings continue (same on 2.58.290).
