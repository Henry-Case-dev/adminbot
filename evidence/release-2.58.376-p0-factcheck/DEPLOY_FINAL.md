# Release 2.58.376 — P0 factcheck: production deployment and verification

Task: `P0-RELEASE-2.58.376` (Orchestrator owns workflow finish).
Target: `192.255.209.205:/var/www/admin_bot` (SSH alias `vanilla-dream-vps`).
Deployed release candidate HEAD: `c9d4e8de6870d04990ebcfa8bb2dfa395e22947e`
(tree `ad5e9662c21ada775e65a3fcc6d2eff432574e0f`).
Branch: `release/2.58.376-p0` (pushed to `origin` at exact deployed SHA before checkout).
Release metadata commit: `a07c4c2db` (version `2.58.376`; `release_checks.txt` captured at this metadata HEAD before evidence-only commits; product runtime identical at deployed HEAD).
Reviewed candidate HEAD: `ea31c7d453f0fcb15524418794315728327a2c30`; product candidate `a0d4a05e1ea052026dc3276ef2e57524bac37070`; independent PASS: `evidence/review-source-inputs-adminbot-p0/final-release-review3/validation.md`.
Previous production / rollback target: 2.58.375 product `4e6dc4b044b57688e4c73b7897501679a401f419`, release ref `5d97fe2082bb327985b518dfdc71a491b6fec9f8`; earlier rollback 2.58.374 `96797a6dc46364b21508398b10d932fd54c3ee6c`.
Ancestry verified before checkout: `git merge-base --is-ancestor 4e6dc4b04 c9d4e8de6` -> OK.
Restart window: 2026-12-22 05:44:05–22 UTC, one controlled `systemctl restart admin_bot`.
Manifest `deployed_at`: `2026-12-22T05:44:00.120746Z`.
No DB migrations/DDL, no schema/data migration, no new secrets/dependencies, no product edits beyond checkout/restart, no Telegram/production chat messages sent.

## Pre-deploy state (2026-12-22 05:43–05:44 UTC)

- Git: HEAD `4e6dc4b044b57688e4c73b7897501679a401f419`, tree `98a1ab1112c700c83d8059d7ea10d9aa39317c52`, branch `release/2.58.375-r05`; tracked dirty 0; untracked 606 entries, sorted list SHA-256 `29de65df82ae64a02620f0965807103d26e320bdd6abca1f1ab18cb9f999c4c0`; top-level `.cache/ Advanced App Apps`.
- Unit `admin_bot`: active/running, MainPID `2682383`, NRestarts=0, ExecMainStatus=0, user `adminbot`, WorkingDirectory `/var/www/admin_bot`.
- Local and public `/healthz`: HTTP 200, `Cache-Control: no-store`, body `{"status":"ok","version":"2.58.375"}`.
- Schema: SQLite `user_version=65`, `schema_migrations=54`, tables=170; constants `SHOP_SCHEMA_VERSION=56`, `SHOP_VOTES_SCHEMA_VERSION=55`. SQLite key counts: `shop_orders=88`, `shop_votes=47`, `shop_vote_ballots=98`, `shop_vote_events=303`, `action_directives=67`, `obligation_effects=32`, `tg_chat_membership=90`.
- Prompt: `FACTORY_SET_SHA256_12=1ade908a92cc`, `seal_integrity={}`, labels `factcheck.subject=factcheck-subject-s13`, `temporal.analyst=temporal-analyst-fct113-192-u1`, `temporal.validator=temporal-validator-fc04-corrective`.
- PostgreSQL 9-table counts and canonical-row hashes in `checks/deploy_pre_summary.json`: `bot_settings` 589, `bot_roles` 4, `bot_admins` 4, `chat_admins` 1, `chat_links` 1, `personas` 2, `prompt_revisions` 246, `prompt_activations` 248, `chat_profiles` 4.
- Disk: `/dev/vda1` 99G size, 37G used, 57G available (40%); free_bytes 61,014,798,336. Backup `backups/local_database_current.db.zst` verified=True, sqlite-zstd, size 2,674,920,061 B, uncompressed 15,088,254,976 B, user_version 65, purposes `daily`. `backup ensure --purpose deploy --release-class code-only --old-code-schema-compatible yes` -> `created=False reused=True adopted=False reason=code_only_release_reused_verified_snapshot`.

## Deploy actions

1. Remote `git fetch --prune origin`; `origin/release/2.58.376-p0` fetched at `c9d4e8de6870d04990ebcfa8bb2dfa395e22947e`; ancestry from `4e6dc4b04` verified; rollback refs `4e6dc4b04`, `5d97fe208`, `96797a6dc` present.
2. Checkout local branch `release/2.58.376-p0` at exact `c9d4e8de6870d04990ebcfa8bb2dfa395e22947e` (`--no-track`); HEAD/tree exact; tracked dirty 0; untracked count unchanged 606.
3. `venv/bin/python tools/release_manifest.py` wrote `.deploy/release.json`: `deployed_sha=c9d4e8de6870d04990ebcfa8bb2dfa395e22947e`, `version=2.58.376`, `previous_sha=4e6dc4b044b57688e4c73b7897501679a401f419`, `previous_version=2.58.375`, `effect=deploy`, `release_branch=release/2.58.376-p0`, `deployed_at=2026-12-22T05:44:00.120746Z`, `schema=1`, `dirty_tracked=false`.
4. One `systemctl restart admin_bot` at 2026-12-22 05:44:05–22 UTC; new unit start 05:44:22 UTC.

## Health / unit / logs

- Unit after restart (final check 05:45:28 UTC): active/running, MainPID `3239326`, NRestarts=0, ExecMainStatus=0, ExecMainStartTimestamp Tue 2026-12-22 05:44:22 UTC, user `adminbot`, WorkingDirectory `/var/www/admin_bot`; old PID `2682383` gone.
- Local `http://127.0.0.1:8000/healthz`: HTTP 200, `Cache-Control: no-store`, body `{"status":"ok","version":"2.58.376"}`.
- Public `https://admin-bot.duckdns.org/healthz`: HTTP 200, `Cache-Control: no-store`, same body.
- Deployed git: HEAD `c9d4e8de6870d04990ebcfa8bb2dfa395e22947e`, tree `ad5e9662c21ada775e65a3fcc6d2eff432574e0f`, branch `release/2.58.376-p0`, tracked dirty 0; untracked unchanged 606 / list SHA `29de65df…`.
- Old PID shutdown 05:44:05–22 UTC: graceful (`polling stop graceful=True`, summary drain finalized, workers stopped, runtime sqlite closed, `bye elapsed_ms=10202`, systemd `Deactivated successfully`).
- New PID journal since start: 300 lines at final check; 3 error/traceback lines are the known pre-existing IBM QRNG `permission_denied` task at 05:44:31 (2 Traceback lines + `TASK_FAILED ... IbmError`). No new non-IBM errors. Factcheck log lines are startup technical prompt activation/migration no-op only; no live factcheck message path exercised (no production messages sent).

## Preserved state / schema / prompts

- Post state (`checks/deploy_post_summary.json`, `checks/deploy_state_diff.txt`) vs pre: SQLite `user_version=65`, tables=170, `schema_migrations=54`, all tracked table counts unchanged; `SHOP_SCHEMA_VERSION=56`, `SHOP_VOTES_SCHEMA_VERSION=55` unchanged.
- Prompt pins post: `FACTORY_SET_SHA256_12=f2fcbcef6056`, `factory_set_fingerprint=f2fcbcef6056`, `seal_integrity={}`; labels/seals `factcheck.subject=factcheck-subject-s13-p0-live-fix`/`ba33debd4c1e`, `temporal.analyst=temporal-analyst-fct113-192-u1-p0-live-fix3`/`46dabfbfaa50`, `temporal.validator=temporal-validator-fc04-corrective-p0-live-fix3`/`518956ab14f7`.
- Technical factcheck service prompt factory activation only: `bot_settings` 589 keys, exactly 1 key changed (`prompts.factcheck_subject_system_prompt`); other 588 keys unchanged. `personas` 2 rows unchanged. `bot_roles`, `bot_admins`, `chat_admins`, `chat_links`, `chat_profiles` unchanged. Prompt journal: 3 new factory revisions (`factcheck.subject` global, `temporal.analyst` code, `temporal.validator` code; ids `rev:d5ad5bf7507f`, `rev:b801b50db488`, `rev:0c87843cac20`) and 3 `deploy_activate` activations (3005–3007); all 246 prior revisions and 248 prior activations unchanged (including existing manual `checkup.base.system` history). Owner-authored prompts/personality/Style/settings not overwritten; no prompt/personality/Style/settings edits by deployment.

## Web shell / static contract

- Public `/web/`: HTTP 200, `Cache-Control: no-cache, no-store, must-revalidate`, CSP unchanged (`default-src 'self'; script-src 'self' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; frame-ancestors https://web.telegram.org https://*.telegram.org; base-uri 'self'; object-src 'none'; form-action 'self'`), version `2.58.376` present, no `__APP_VERSION__` placeholder.
- Public shell body SHA-256 `75b3698a5d619d67772c27b553ef09d34aaae592b3072be3114c3a72706e6ddc` equals local endpoint body; deployed `web/index.html` template SHA-256 `535820d8e01ba2bcfc405200216b3d2c744de3c476bc7b55bb8b243dafd2d894` (identical to 2.58.375, web unchanged). Shell size 1,883,129 B.
- Unauthenticated `/api/status`, `/api/status/summary`, `/api/shop/catalog`: HTTP 401, `Cache-Control: no-store`.

## Disk / backup cleanup

- `python manage.py disk audit` post: db_backup count=1 2,674,920,061 B; facts_export count=1 13,622,747 B; jsonl_retention count=5 32,570 B; other count=22 269,311 B; total 2,688,844,689 B.
- `python manage.py disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0` (no-op).
- `backup status --verify` post: verified=True, format sqlite-zstd, size 2,674,920,061 B, uncompressed 15,088,254,976 B, user_version 65, purposes `daily,deploy`; free_bytes 60,981,780,480.
- `/dev/vda1` 37G/99G used (40%). No temporary deploy artifacts or backup copies left; `.deploy/release.json` is the standard manifest.

## Rollback readiness

- Code-only rollback to deployed 2.58.375 product `4e6dc4b044b57688e4c73b7897501679a401f419` / release ref `5d97fe2082bb327985b518dfdc71a491b6fec9f8` is safe and ready: commit present, schema unchanged 65/56/55, no DB restore/migration needed; would require checkout + one controlled restart after quiesce. Not executed (deploy healthy).
- Earlier rollback 2.58.374 `96797a6dc46364b21508398b10d932fd54c3ee6c` remains present.
- Rollback note: reverting code does not undo the new factory prompt activation rows written to PG prompt journal; the existing 2.58.375 code can use its prior factory revision/activation entries and no DB restore is needed. Owner prompt/manual entries remain intact.
- Existing verified current snapshot remains single backup; no DB restore performed.

## Pending / deviations / gaps

- **External live LLM/Vision factcheck checks remain OPEN / NOT PASS** — provider balance/quota unavailable per owner release decision `plans/ADMINBOT-P0-FACTCHECK-RELEASE-AND-AGENT-CONTEXT.md`; full 17-case live matrix not run; no live factcheck Telegram message sent. Release is authorized anyway per that decision; residual stays tracked with resume condition when provider service is available.
- No deviations or new non-IBM errors: old PID stopped gracefully; new PID only known pre-existing IBM QRNG permission_denied traceback.
- No product edits, no workflow DB edits, no force-push, no DB restore, no untracked cleanup, no new secrets/dependencies/schema changes, no R05B changes, no Telegram/production chat messages.
- Raw artifacts in `evidence/release-2.58.376-p0-factcheck/checks/`: `release_checks.txt`, `pytest_targeted.txt`, `provenance_hashes.txt`, `deploy_pre_summary.json`, `deploy_post_summary.json`, `deploy_state_diff.txt`, `deploy_log_summary.txt`, `final_checks.txt`.
