# Deploy 2.58.214 — W2b B3 summary/random history + F1 Summary source (2026-11-17)

Release `ea9f760f398a5859c5e8b981c1710b1c8bf9e787` (content `885b43e1`, evidence tip `ea9f760f`), branch `release/mod-acl-w2b3-2.58.214`; base/rollback `34c25d09` (2.58.213). Manifest `2026-11-17T06:39:48.527079Z`; restart `06:39:48Z`; health back in 5 s.

Predeploy plan gate: `requirements_gate.py check --stage deploy` on the whole map is red by design (`stage=deploy inventory=279 manual=102 scoped=288 errors=290`: future-wave rows PENDING, M3/M2.1 dependencies unbound). The scoped `--slice M4A` run is also red (`scoped=35 errors=86`: M3/M2.1 dependency status and `candidate mismatch`) — the deploy ran under the explicit "2.58.214 Approved for deploy at `ea9f760f`" verdict; PM binding follows. No green gate was fabricated.

Harness note: the first attempt aborted in the preconditions block (exit 2) because the wrapper's `APP_VERSION` parser cut a quoted fragment from the changelog line; no backup, checkout or restart had happened, production stayed on 2.58.213. The fixed run is the one documented below.

## Backup (fail-closed)
- `/var/www/admin_bot/backups/pre_deploy_258214_20261117T063627Z.db`, 3 834 957 824 B.
- sha256 `01235b2ef077a9eefc5ccedd2ac857d92421e32fd06461e01fc7ef5a2fab3cd2`.
- `integrity_check=ok`, `quick_check=ok`, `user_version=47`, 130 tables; `smart_messages` 2 091 228 / max(id) 2 413 456 (live at copy time; +74 rows vs the 2.58.213 copy — normal growth).
- Read-only `.backup()` via `/var/www/admin_bot/venv/bin/python`; the copy was made before checkout and reused, no second 3.8 GB copy.
- Pre-conditions: HEAD `34c25d09`, tracked-dirty 0, `APP_VERSION=2.58.213`, unit active, free 70 288 527 360 B (65.46 GiB).

## Release identity
- Checkout by exact SHA (`git fetch` + `git checkout -B release/mod-acl-w2b3-2.58.214 ea9f760f`), not a branch pull; HEAD == `ea9f760f`, tracked-dirty 0, `APP_VERSION=2.58.214`; upstream `refs/remotes/origin/release/mod-acl-w2b3-2.58.214` = `ea9f760f`.
- `node` absent on the host → no `node --check`; the JS was exercised by the deployed-byte e2e below.
- `.deploy/release.json` written on the actual HEAD before restart: version 2.58.214, deployed_sha `ea9f760f`, previous_sha `34c25d09`, previous_version 2.58.213, release_branch, dirty_tracked=false, effect=deploy. Evidence content tip `885b43e1` is not compared to the deployed SHA.
- Identity via `services.deploy_identity.collect_identity(repo_root, process_started_at=status.started_at)`: `verified_deployed`, conflict `[]`, deployed=checkout=`ea9f760f`, dirty=false, previous_sha `34c25d09`, version_provenance consistent, process_started_at `06:39:55.346Z` > deployed_at `06:39:48.527Z`.

## Postdeploy
- Local `127.0.0.1:8000/healthz` and public `https://admin-bot.duckdns.org/healthz`: 200 `{"status":"ok","version":"2.58.214"}` (public re-checked from the operator machine).
- SQLite `user_version=47`, 130 tables, 47 migration steps/max 47, `schema_migrations` 12..47 (36, no gaps) → `pending=[]`.
- Unit active, MainPID 1644510, `NRestarts=0`; journal since restart 199 lines, 0 `ERROR`/`CRITICAL`/`Traceback` (re-counted after cleanup: 0).
- PG pre/post read-only digests over 8 template tables — counts and md5 identical, `CHANGED_TABLES=[]`:
  bot_settings 548, bot_settings_bak_20260903 244, chat_profiles 3, param_permissions 1,
  chat_lore_history 303, cover_style_profiles 1, prompt_revisions 191, prompt_activations 189.
- Hot values unchanged: `models.llm_timeout=180.0` (updated 2026-11-16 12:44:24) same pre/post; no `%timeout%` key holds 360 in `bot_settings`; the full-table digest identical means nothing was rewritten. Manual prompt activation `rev:d31300ef35a0` (`checkup.base.system`, chat) unchanged; last activations identical.
- Registry reads 21 modules and 6 history sources; M4A/W2a/M2.1 rows read (`summary→oversight:summary`, `random→oversight:random.uses`, `factcheck→factcheck.temporal.runs`, `experience→memory.lessons`, `sleep→memory.dream.log`, `nostalgia→memory.nostalgia.log`).

## Disk retention
- Audit before: `db_backup` 1 / 3 571 834 880 B, `deploy_backup` 3 / 11 443 171 328 B, `facts_export` 1 / 6 416 831 B, total 15 021 618 157 B; fresh daily `local_database_20261117.db`.
- `disk cleanup --apply`: `deleted=1 bytes_freed=3 794 022 400 (3.5 GiB) skipped=0 errors=0` — obsolete `pre_deploy_258212` and its `-shm/-wal`; keep=2.
- Remaining: `pre_deploy_258213` 3 814 191 104 and `pre_deploy_258214` 3 834 957 824 with sidecars. Daily backup and facts untouched (same size/mtime, facts sha256 `f6f91c86…e457`). Live DB 3 834 966 016 + WAL 1 936 432 + SHM 32 768 intact.
- Free after: 70 252 851 200 B (65.4 GiB, 30% used).

## B3 deployed-byte checks
- Served `app.js?v=2.58.214` 2 411 198 B sha256 `a791ec08cc4c36bf58aa90b1a3ab8ed1ad8d503adfe8d646473ba59162595835` — byte-identical to the checkout and to the public URL. `no-cache, no-store, must-revalidate`.
- Served `/web/` 1 379 956 B sha256 `4a9abcab…146e` and `/static/app.css` 509 717 B sha256 `549d8257…8019` differ from the checkout only by `__APP_VERSION__`→`2.58.214` substitution (17 and 2 replacements; 17×7=119 and 2×7=14 bytes). Applying the same substitution to the checkout reproduces both served hashes exactly — no other byte changed.
- Markers: `oversight:summary` ×3, `'oversight:random.uses'` ×2, `pipeline_type=` ×7, `random.uses` ×13, `moduleRuns` ×20, `loadModuleRuns` ×9, index `data-summary-runs` ×1 / `data-random-runs` ×1, version pins ×17. The source-map key `'oversight:summary.window'` is absent (0); the 10 plain `summary.window` strings are comments. Backend `web/api/*` untouched by the release (diff `34c25d09..ea9f760f`); `services/module_registry.py` changed only the existing presentation label `history_source` and its docstring.
- Chromium is absent on the host (`Executable doesn't exist at /root/.cache/ms-playwright/chromium_headless_shell-1234/...`), so the host e2e could not run and no production e2e was fabricated. The e2e ran on the exact commit `ea9f760f` with the deployed static bytes reproduced locally (same app.js sha; index/CSS byte-identical after the production version substitution).
- `tools/ui_mod_acl_m4_catalog_e2e.py`: rc 0, failures `[]`, 5 viewports (1440/1280/768/390/320), 114 flows, 58 screenshots, no page errors.
- Summary: Overview 5 events/1 block; History 6 rows (`srun-1..6`, statuses succeeded/failed/partial/failed/succeeded/degraded), filter `failed` → 2 (`srun-2`, `srun-4`); detail `#/oversight?view=runs&run_id=srun-1`; one existing loader (`idle=1` second load, no poller). Random: Overview 2/1; History 3 rows (`rrun-1..3`); denied → honest `denied`, no tab/request.
- States: denied/off/empty honest, `available:false` → off; deep link `#/modules/<slug>/history` at empty → bare `#/modules/summary` once; history never default (bare → settings).
- A→B→A at 1280 and 390: `srun-1` → `srun-B` → `srun-1`, one fetch per area, no foreign rows, `scrollWidth=390`, 12 px rows.
- `types_seen = ["random.uses", "summary"]` — `summary.window` never requested.
- `MOD_ACL_M4A_SHOTS` pointed at temporary directories; both were deleted. Production `/tmp/deploy258214.*` = 0 leftovers, no `ppid=1` agent processes.

## Honest gaps
- Host-side Playwright e2e not run (missing Chromium); the deployed-byte equivalence is proven by sha256, and the run used those bytes.
- Browser Use not used: `BU_CDP_URL` unset, `127.0.0.1:9222` and `:19988` closed.
- Stubs: the e2e `/api/oversight/runs` rows are synthetic, shaped as the real contract; live rows were not read (the API is cross-chat by design — W2c/W3).
- Live 403/503/TMA sessions not tested (W3).
- No settings/flags changed and no messages published.

## Rollback
Not required: health/version/schema/identity/served bytes are green and PG is unchanged. Target `34c25d09` (2.58.213), schema 47, DDL 0; `pre_deploy_258214` and `pre_deploy_258213` retained. History state is in-memory/client-side, nothing to roll back on the server.
