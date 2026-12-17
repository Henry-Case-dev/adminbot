# Release 2.58.364 — production deployment

Task: `RELEASE-2.58.364-FINAL-01`.
Target: `192.255.209.205:/var/www/admin_bot`.
Deployed commit: `e3ec7c4a1cc47c48b44fda8febbbdf1c1c606484`
(tree `c0eeebf4ec3ae96d0b5ddf0bf2846d34457c403d`, branch
`fix/2.58.364-release` tracking `origin/fix/2.58.364-release`).
Previous production: `f88f071d60124adeb3bd70880b8c5fa6dbcda63c` (2.58.363).
Version: `2.58.364`. Deployed at `2026-12-17T20:56:16Z`.

## Procedure

- Fetched exact approved candidate, verified base ancestry and clean tracked tree,
  stopped `admin_bot` cleanly (`MainPID=0`, inactive/dead, no `bot.py` process),
  checked out `e3ec7c4a1`, verified `APP_VERSION=2.58.364`, restarted unit once,
  waited for local health ready (~20 s).
- Manifest `.deploy/release.json` written `20:56:05Z`:
  `deployed_sha=e3ec7c4a1…`, `version=2.58.364`, `previous_sha=f88f071d…`,
  `previous_version=2.58.363`, `effect=deploy`,
  `release_branch=fix/2.58.364-release`, `dirty_tracked=false`, mode `644 adminbot:adminbot`.
- Pre-existing untracked `.cache/`, `Advanced`, `App`, `Apps` preserved.

## Verified deployed state

- Unit `admin_bot` `active/running`, `MainPID=1187846`, `NRestarts=0`,
  `ExecMainStatus=0`, `User=adminbot`, single worker `/var/www/admin_bot/bot.py`.
- Local `http://127.0.0.1:8000/healthz` HTTP 200
  `{"status":"ok","version":"2.58.364"}`; public
  `https://admin-bot.duckdns.org/healthz` HTTP 200 same; `/api/health` HTTP 200
  `{"status":"ok"}`. `/web/`, `/web/index.html`, `/static/app.css` HTTP 200
  version 2.58.364; served `web/app.js` and `web/static/app.css` hashes match
  deployed files.
- All 56 candidate files changed vs production base outside `evidence/` match
  local candidate SHA-256 exactly (`missing=[] extra=[] mismatch=[]`).
- Schema/migrations unchanged: SQLite `user_version=65`, `schema_migrations=54`,
  max 65, 170 tables; `mca_incidents` 23 cols; shop schema 56, votes schema 55,
  `shop_runtime_cursors=true`, `tg_chat_membership=86`; startup log
  `migrations: start current user_version=65 pending=[]`, `complete user_version=65`,
  no DDL applied.
- Prompts/registry/factory identity unchanged pre/post:
  `FACTORY_SET_SHA256_12=1ade908a92cc`, `factory_set_fingerprint()=1ade908a92cc`,
  `seal_integrity()={}`, startup `prompt_release changed=0`.
- State/effective-config preservation pre/post identical: SQLite counts
  `orders=88`, `votes=47`, `ballots=98`, `directives=67` active `2`; active
  directives/moderation obligations/effects and order/vote distributions
  unchanged; PG `bot_settings=589` md5 `68421f0f…`, `bot_roles=4`, `bot_admins=4`,
  `chat_profiles=4`, `chat_params_md5=958f9a9e…`, `persona_traits=50`,
  `personas=2`, `prompt_revisions=246`, `prompt_activations=248`, server 16.15.
  Spot settings unchanged: `flags.persona_enabled=true`,
  `flags.budgets_enabled=false`, `memory.dream_enabled=true`,
  `limits.chat_context_budget_tokens=24000`, `models.llm_timeout=180`,
  `models.llm_total_budget=360`.
- Intended code active: `NOSTALGIA_MAX_SEND_CHARS` setting/catalog/worker cap gone
  (catalog count 768), `validate_media_file` present,
  `replaced_by_temporary_personality` skip reason present,
  `temporary_personality_of_core` present; `CHARACTER_LAYERS` unchanged
  (`owner_core`, `owner_style`, `derived_traits`).
- Logs since restart: `ERROR` 0, forbidden patterns 0, warnings 8; bot polling
  started, webapp lifespan `pg_available=True`.
- Backup/disk: `backup ensure --purpose deploy --release-class code-only
  --old-code-schema-compatible yes` reused existing verified snapshot
  (`created=false reused=true`, `local_database_current.db.zst`, sha256
  `e1791d6a…`, manifest verified, `integrity_check=ok`). `disk audit` total
  2,453,617,694 bytes; cleanup dry-run candidates 0; `disk cleanup --apply`
  deleted 0 bytes 0 skipped 0 errors 0; disk 36% used, 63,024,244 KiB available.
- Rollback: target `f88f071d60124adeb3bd70880b8c5fa6dbcda63c` tree 2bf27410 is
  ancestor of deployed HEAD; local branch `fix/2.58.363-direct-chat-release`
  exists at f88f; code-only rollback after stop is safe, no DB restore over
  accepted votes/orders.

## Deviations

- First pre-restart transaction aborted before service restart due an operator
  shell quoting error in a `stat` diagnostic line; its trap restored
  `fix/2.58.363-direct-chat-release`, restored the old manifest, and restarted
  2.58.363 (verified healthy) before retrying. Final transaction succeeded
  cleanly. No product code, workflow DB, remote refs, production data/settings/
  overlays were modified during deployment.
- Production access used authorized key-based SSH from the standard local
  deploy setup (`vanilla_dream_recovery`); secrets were not written to repo,
  evidence or remote. One initial format inspection of the local credentials
  file emitted values only into the subagent tool output; values were not
  repeated or stored in repo/evidence/remote (processing defect noted under
  AGENTS §7.1; recipient was the configured project model provider, no
  third-party artifact exposure).
