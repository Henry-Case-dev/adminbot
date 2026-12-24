# Release 2.58.387 — production deployment and verification

Task: `AUDIT-385-RELEASE-2.58.387` (delivery/independent test executor;
workflow finish by Orchestrator).
Target: `192.255.209.205:/var/www/admin_bot`.

Deployed commit: `1eeff34bc80e82d3479beb78683f0446c14bb0ae`
(tree `9152d03c81624cbe2931576de959decd0e0e8b4f`), branch
`release/2.58.387-final`; product runtime identical to independently reviewed
integration `0496555b8b07f65f9ee1cdceea535bbbe8cc5335` (code identical to
`24a93c30fb05aa6c6f4485b8112e17efb24a3bb4`).

Release metadata-only commit content:
- `config/settings.py`: `APP_VERSION = "2.58.387"` + concise audit summary.
- `plans/docs/param-registry-round1025.meta.md`: version/HEAD short updated.
- `tests/test_r04_04_qrng_matrix.py`: version fixture `2.58.386 -> 2.58.387`.
- `CHANGELOG.md`, `README.md`, `evidence/release-2.58.387-audit/`.
- Product code diff vs `0496555b8`: empty (verified locally and on production).
- No product behavior, prompts/personality/Style/settings/PERMsoc changes.
- Schema unchanged (`67/56/55`), no migration.

## Pre-deploy state (captured 2026-12-24T10:38:20Z)

- Git: HEAD `9568103ae45a0e15623045dc577271fd38e99e15`, tree
  `e07f7968c72eb0061ba7f0aee917118f5be6ff90`, branch
  `release/2.58.386-final`, tracked dirty 0, untracked top-level 4 unchanged
  (`.cache/`, `Advanced`, `App`, `Apps`); `APP_VERSION = "2.58.386"`.
- Unit `admin_bot`: active/running, PID `104068`, NRestarts 0,
  ExecMainStatus 0, start `2026-12-24 09:16:05 UTC`, user `adminbot`,
  WorkingDirectory `/var/www/admin_bot`.
- Local `http://127.0.0.1:8000/healthz`: HTTP 200, `Cache-Control: no-store`,
  body `{"status":"ok","version":"2.58.386"}`. Public health was not re-probed
  during the pre-error window; previous 2.58.386 deploy evidence recorded
  public HTTP 200 version `2.58.386`.
- `.env` metadata `adminbot:adminbot` mode 600 8348 B mtime `1796554147`
  sha256 `cd9a6260b8e2e122924a2b493410e2d49beec9f49ad51ab1d723872b6d934442`;
  `local_database.db` `adminbot:adminbot 640`; `media` `adminbot:adminbot`.
- Manifest `.deploy/release.json`: deployed_sha `9568103ae...`,
  version `2.58.386`, previous `e01594fa2...` / `2.58.385`, branch
  `release/2.58.386-final`, deployed_at `2026-12-24T09:15:57.096629Z`,
  dirty_tracked false, effect deploy, schema 1.
- SQLite `user_version=67`, user tables 179, filtered schema objects 393,
  `schema_migrations=56` max 67. Counts: `action_directives=69`,
  `obligation_effects=32`, `shop_orders=92`, `shop_order_events=719`,
  `shop_panel_drafts=217`, `shop_panel_windows=0`,
  `shop_panel_deliveries=4`, `shop_panel_links=0`, `shop_votes=49`,
  `shop_vote_ballots=117`, `shop_vote_events=313`, `shop_idempotency=627`,
  `shop_ledger=0`, `tg_chat_membership=90`, `self_diag_samples=7752`,
  `mca_random_batches=15`, `mca_random_draws=10326`.
- PostgreSQL read-only counts: `bot_settings=589`, `bot_roles=4`,
  `bot_admins=4`, `chat_admins=1`, `chat_links=1`, `personas=2`,
  `prompt_revisions=253`, `prompt_activations=255`, `chat_profiles=4`,
  prompt activation max `2026-12-23 08:36:49.103052+00:00`.
- Disk `/dev/vda1` 99G, 38G used, 56G avail (41%).
- Verified daily SQLite backup present: `local_database_current.db.zst`
  created/verified `2026-12-24T00:14:12Z`, `status=verified`,
  `user_version=67`, `integrity_check=ok`, size 2,778,109,508 B, sha256
  `5e2a3327876d60a1832dd8a1d1cf7325fa7b3f607dff63855c7741b97f8f5ab3`,
  `verify_error=""`. Code-only release without schema changes → existing
  verified snapshot reused; no new full snapshot required.

## Local release metadata verification

On release commit `1eeff34bc` (before push/deploy):
- `python -m py_compile config/settings.py` OK.
- `git diff --check` clean.
- `tests.version_contract.assert_version_contract()` →
  `VERSION_CONTRACT_OK 2.58.387`.
- `python tools/gen_param_registry_round1025.py --check` → `CHECK OK`.
- `pytest tests/test_release_manifest.py -q` → 20 passed.
- `pytest tests/test_r04_04_qrng_matrix.py -q` → 29 passed.
- `git diff 0496555b8..HEAD -- ':!config/settings.py' ':!CHANGELOG.md'
  ':!README.md' ':!plans/docs/param-registry-round1025.meta.md'
  ':!tests/test_r04_04_qrng_matrix.py' ':!evidence/'` → empty.

## Deploy actions

1. As `adminbot`: `git fetch origin release/2.58.387-final` fetched exact
   `1eeff34bc80e82d3479beb78683f0446c14bb0ae` (tree
   `9152d03c81624cbe2931576de959decd0e0e8b4f`); expected SHA/tree matched;
   ancestry checks confirmed `9568103ae` (2.58.386), `0496555b8` (reviewed
   integration), `24a93c30f` (product code), `4ca7ea6f0` (2.58.385) are
   ancestors of the release commit.
2. Exact checkout as `adminbot`:
   `git checkout -B release/2.58.387-final 1eeff34bc...`; HEAD/tree/branch
   exact; tracked dirty 0; untracked 4 unchanged; `.env`, `local_database.db`,
   `media` ownership/mode preserved; `APP_VERSION` line `2.58.387`; product
   diff vs `0496555b8` empty.
3. `runuser -u adminbot -- venv/bin/python tools/release_manifest.py` wrote
   `.deploy/release.json`: deployed_sha `1eeff34bc...`, version `2.58.387`,
   previous_sha `9568103ae...`, previous_version `2.58.386`, effect `deploy`,
   release_branch `release/2.58.387-final`, deployed_at
   `2026-12-24T10:38:47.969534Z`, dirty_tracked false, schema 1; rc 0.
4. One controlled `systemctl restart admin_bot` window
   10:38:47–10:38:57 UTC, rc 0; new MainPID `130575`, start
   `2026-12-24 10:38:57 UTC`, NRestarts 0, ExecMainStatus 0, active/running,
   user `adminbot`.

## Post-deploy state (captured 2026-12-24T10:39:55Z)

- Local and public `/healthz`: HTTP 200, `Cache-Control: no-store`,
  `{"status":"ok","version":"2.58.387"}`.
- HEAD `1eeff34bc80e82d3479beb78683f0446c14bb0ae`, tree
  `9152d03c81624cbe2931576de959decd0e0e8b4f`, branch
  `release/2.58.387-final`, tracked dirty 0, untracked top-level 4 unchanged.
- Schema unchanged (`user_version=67`, user tables 179, filtered schema objects
  393, raw `sqlite_master` objects 515, migrations 56 max 67); startup log
  `migrations: start | current user_version=67 | pending=[]` then complete
  `user_version=67`; no migration ran.
- All SQLite counts equal pre==post; `.env` stat/sha256 unchanged; PostgreSQL
  counts equal expected values, prompt activation max unchanged.
- Disk unchanged 99G/38G/56G (41%); `manage.py disk audit` total 2,792,548,439 B;
  `manage.py disk cleanup --apply` deleted 0 bytes, skipped 0, errors 0.
- Logs: new PID `130575` logged 0 error/traceback lines in changed modules;
  1 known pre-existing IBM `random.source` `TASK_FAILED`
  (`permission_denied` / IBM account-instance access) at 10:39:10, same
  category present in pre-restart journal. Old PID `104068` shutdown window
  10:38:47–10:38:53 logged `sqlite3.ProgrammingError: Cannot operate on a
  closed database` / `ValueError: no active connection` on closing connections
  (`b01_observe_checkpoint`, `task_jobs_finish`, `upsert_media_asset`) and 2
  aiogram update-processing exceptions for in-flight updates; old process
  exited 10:38:53. New PID opened 2 `INCIDENT` events (`qnd.event`,
  `asap8b01`) at 10:40:15, consistent with those aborted updates; no
  changed-module error/traceback. Late window after 10:40:30: 0 errors.

## Live post-deploy product probe (read-only, deployed code + real config)

`deploy_pricing_live.json`: read-only PostgreSQL SELECT of
`bot_settings`/`chat_profiles` and deployed `ShopCatalog` evaluation for the
production moderation target chat (alias `bb8fd239`, migration `applied`):
- kick effective: `PriceState.CONFIGURED`, `price_xtr=0`,
  `pricing_source=ConfigSource.DEFAULT_FREE`, `payment_mode=free`,
  `pricing_issue=null`;
- ordinary user offer: `can_purchase=true`, `price_kind=free`, `price_xtr=0`,
  `authorization_options=["AuthorizationSource.ZERO_PRICE"]`, `reasons=[]`;
- global kick: `PriceState.CONFIGURED`, `price_xtr=0`, `DEFAULT_FREE`.
No writes, messages or Stars.

`deploy_audit_modules.json`: read-only deployed import check of 17
changed/audit modules (shop_task_plan, managed_directives,
moderation_deferred, action_continuations, event_ingress,
shop_vote_lifecycle, shop_moderation_intake, moderation_interaction,
chart_renderer, shop_catalog, shop_votes, universal_capabilities,
obligations_admin, handlers moderation_join/shop_panel/shop_votes, web.api.shop):
all imported; key audit symbols present; audit test files present. No DB
writes or external effects. Full behavioral semantics remain validated by the
reviewed isolated evidence with unchanged runtime identity.

## Live Telegram E2E

UNVERIFIED live: no authorized Telegram Web session/gateway/native browser in
this executor container (`gateway_cli --mode local status` →
`network_unavailable`/`endpoint_stale`; no DISPLAY/E2E env/listeners).
Isolated evidence (`evidence/audit-2.58.385-corrective/`,
`evidence/p0-group-delivery-free-pricing/`) remains valid for runtime semantics;
production runtime tree equals accepted candidate. Details and exact top-level
next step: `deploy_telegram_e2e_availability.json`. No owner personal session,
Telethon, live messages or production chat writes attempted.
**Natural-LLM C1–C2 remains UNVERIFIED** and is not claimed as live proof.

## Rollback

Checkout `9568103ae45a0e15623045dc577271fd38e99e15` (2.58.386) as `adminbot`,
one controlled `systemctl restart admin_bot`, confirm `/healthz` version
`2.58.386`. No schema migration in 2.58.387, so no schema downgrade/restore
needed; `.env`/DB/data/config preserved. Verified rollback target manifest and
pre-deploy state recorded above.
