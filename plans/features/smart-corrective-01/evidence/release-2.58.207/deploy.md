# Deploy 2.58.207 — production facts (2026-11-16)

Release `8e68e48b8b13022e1361903701d3f1508ae2a911` (content `1519ec04`), branch `release/smart-corrective-2.58.207`; base/rollback `6a878fec` (2.58.206). Deployed 2026-11-16T12:44:18Z.

## Backup (fail-closed)
- `/var/www/admin_bot/backups/pre_deploy_258207_20261116T124016Z.db`, 3 655 147 520 B.
- sha256 `b40b25ac09e8779d042c34687a25170469627f56cbaec3bb73a4afadfdc70ab6`.
- read-back `quick_check=ok`, `integrity_check=ok`, `user_version=47`, 130 tables, `schema_migrations max=47`.

## Release identity
- HEAD == origin == `8e68e48b…`, tracked-dirty 0; `.deploy/release.json`: version 2.58.207, previous_sha `6a878fec…`, branch, dirty_tracked=false, effect=deploy.
- `1519ec04..8e68e48b` only `plans/**` (5 files) — product content equals the reviewed content tip.

## Postdeploy
- local and public `https://admin-bot.duckdns.org/healthz`: HTTP 200, `{"status":"ok","version":"2.58.207"}`.
- SQLite `user_version=47`, `schema_migrations max=47`, 130 tables, `pending=[]`.
- identity `verified_deployed`; deployed=checkout=`8e68e48b…`, dirty=false, conflict=[], runtime/manifest provenance 2.58.207 consistent, `previous_sha=6a878fec…`.
- unit active, `NRestarts=0`.
- `bot_settings` digest excluding the two migrated keys pre=post; `unexpected_changed_keys=[]`. `chat_profiles` digest pre=post. Manual prompt `rev:d31300ef35a0`, sha256 `31d175065461…3701`, retired=false, 12 469 chars, revisions 5 / activations 8 pre=post.

## LLM migration / effective policy
- journal `[llm_guard_migration]` updated `models.llm_timeout` → 180.0 and `models.llm_total_budget` → 360.0.
- PG values 30.0→180.0, 60.0→360.0 (`migrated_default`); custom model/base/fallback preserved (`google/gemini-4-hydrogen`, `https://nano-gpt.com/api/v1`, `deepseek-flash`/`https://api.deepseek.com`).
- deployed `LLMClient`: model `google/gemini-4-hydrogen`, timeout 180, budget 360.
- Hot-apply proven in-memory (model/timeout/budget changed and restored); persisted settings untouched.

## Disk retention
- `disk audit`: deploy backups 3 / 10 653 081 600 B; daily 1; facts 1.
- `disk cleanup --apply`: deleted 1 / 3 355 029 504 B, skipped 0, errors 0 — obsolete `pre_deploy_258205…` and its sidecars removed, keep=2.
- Remaining: `pre_deploy_258207…`, `pre_deploy_258206…`, daily `local_database_20261116.db`, facts; live `local_database.db` + WAL/SHM intact.
- `df -k /`: available 69 342 512 KiB ≈ 66.1 GiB, 30%.

## Functional evidence (agent-run)
- Real `CheckupService` run on the deployed journal text (95 520 chars): 9 rounds, 27 tool calls, tools `inspect_runtime` + `read_source_code`; `research_status=complete`, `research_cause=evidence_sufficient`, `research_degraded=false`, confirmed 26 / unresolved 0 / evidence_refs 8; report 2 956 chars, sha12 `2d259da67c45`, 0 HTML tags.
- `read_source_code`: status ok, verified=true, commit=`8e68e48b…`, provider=local_snapshot, network_calls=0; read deployed `config/settings.py`.
- Derived `would_be_delivery_status=report_sent`; a real `checkup_triggered` Telegram event was not produced because the direct service call bypasses the handler. `checkup_triggered` counter stayed 4 (last 08:01:30Z).
- S7 owner-reply live scenario not executed: needs a real Telegram user replying to the delivered report; no agent Telegram user exists. Static wiring present (`recent_reply`, `structural_diagnostic_research`, `structured_partial_from_result`). No imitation performed.
- Served `/web/app.js?v=2.58.207` contains `STATUS_DISK_WARN_PERCENT=85`, `STATUS_DISK_CRIT_PERCENT=90`, `ctlDiskAlert`, `prov_policy`, `llm_guard` without `zone:'advanced'`; `/web/` has `status-disk`; CSS has `.status-disk__alert--crit`. At 30% fill the warn/crit levels are not visually observable — limitation, not a failure.

## Journal
- Restart window 12:44:20–12:44:30: 0 ERROR/CRITICAL/Traceback; one known embedding-superseded WARNING.
- Later pre-existing noise: AntiCliche `sources_unavailable` (1 in baseline), `mca_experience_jobs` empty-content traceback (7 in baseline).
- Two transient `sqlite3.OperationalError: database is locked` in `publication_coordination` at 13:02:53 and 13:03:28; none in the 09:00–12:44 baseline and none after 13:04:00. Probable cause: the long read-only checkup harness (killed by a 600 s timeout, `functional_rc=124`) holding a connection; causality not proven. No orphan processes or `/tmp` files remained.

## Rollback
Not required. `6a878fec` (2.58.206) and its backup are present; `pre_deploy_258207` is the newest copy. Code rollback leaves the PG hot values 180/360 in place; returning to 30/60 requires an explicit setting change.

## Honest gaps
- No real Telegram delivery/rich-render event and no real owner reply were produced; both remain postdeploy observations, not fabricated.
- Release gate with the old 224-row map is not green because that map is bound to `c97c06e4` (2.58.203); the amendment map `requirements-map-p0-2026-11-16.json` must be bound to the deployed SHA and its engineering rows re-evaluated.
- `VERIFIED` is not claimed here; component reviews and this deploy evidence are separate artifacts.
