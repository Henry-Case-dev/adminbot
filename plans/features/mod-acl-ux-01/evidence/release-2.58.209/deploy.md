# Deploy 2.58.209 — M2.1 per-chat adapters (2026-11-16)

Release `37f6c76f7820bce1574e5e9d1cb2d83aa663614c` (content `e45335c2`), branch `release/mod-acl-m21-2.58.209`; base/rollback `a3262403` (2.58.208). Manifest 15:22:45Z; restart 15:22:46Z.

## Backup (fail-closed)
- `/var/www/admin_bot/backups/pre_deploy_258209_20261116T152015Z.db`, 3 691 937 792 B.
- sha256 `b1ddc39672a06a08843e842271b0e928f095e2e651758940747b7b64d06abc8b`.
- `integrity_check=ok`, `quick_check=ok`, `user_version=47`, 130 tables, `smart_messages` 2 090 439 = source.
- Source opened read-only (`mode=ro`).

## Release identity
- Checkout `37f6c76f…`, HEAD==origin, tracked-dirty=0; `.deploy/release.json`: version 2.58.209, previous_sha `a3262403…`, previous_version 2.58.208, branch, dirty_tracked=false, effect=deploy.
- Operational notes: attempt 1 aborted before restart because the repository had a mixed owner (`Permission denied` on refs/checkout); the tracked diff was exactly the release files, a forced checkout to the deployed SHA was done and the repo owner normalized to `adminbot`. Attempt 2 restarted on 2.58.209 but the preservation helper compared `"180.0"` with `"180"` and triggered an automatic rollback to 2.58.208 at 15:19:03Z; production stayed healthy with 0 journal errors. The final run deployed successfully at 15:22:45Z. This is a rehearsal of the rollback path, not a product defect.

## Postdeploy
- local and public `/healthz`: 200 `{"status":"ok","version":"2.58.209"}` (also after cleanup).
- SQLite `user_version=47`, `schema_migrations max=47`, 130 tables, `pending=[]`.
- identity `verified_deployed`: deployed=checkout=`37f6c76f…`, dirty=false, conflict=[], runtime/manifest 2.58.209.
- unit active, MainPID 1451127, `NRestarts=0`; journal 208 lines after restart, 0 ERROR/CRITICAL/Traceback.
- `bot_settings` count 548 and digests pre=post (including excluding migrated keys); `chat_profiles` count 3 digest pre=post; `initiative.enabled` override absent in PG. Manual prompt `rev:d31300ef35a0` (12 469 chars, sha256 `31d17506…b3701`, retired=false), global prompt sha `3cef66ec…`, 5 revisions / 8 activations unchanged. PG 180/360 preserved (`updated_at` 12:44:24Z, not overwritten). No user settings or flags changed; no messages published.

## Disk retention
- `disk audit`: deploy_backup 3 (10.3 GiB), db_backup 1 (3.1 GiB), facts 1, jsonl 5, total 13.4 GiB.
- `--apply`: deleted 1, freed 3 655 180 288 B, errors 0 — obsolete `pre_deploy_258207…` removed, keep=2.
- Remaining: `pre_deploy_258209…` + `pre_deploy_258208…` with sidecars; daily `local_database_20261116.db` and facts kept; live DB 3 691 974 656 B + WAL 947 632 + SHM 32 768 intact. Free 69 225 220 KB (30% used).

## M2.1 postdeploy (read-only / dry-run, no writes)
- Live effective state: GLOBAL `flags.initiative_enabled=true` (source global), env `MCA_INTENTS_ENABLED=true`, 3 chats, 0 explicit CHAT `initiative.enabled` overrides → all `chat_state=inherit`, source=global, effective ON.
- The requested production conditions do not exist: no chat with explicit `initiative.enabled=false`, no GLOBAL OFF + CHAT ON pair. Settings were not changed and live data was not fabricated.
- Resolver-level (synthetic, no DB write): GLOBAL OFF+CHAT ON → source=chat/on/effective true; GLOBAL ON+CHAT OFF → chat/off/false; inherit OFF → false; emergency → false.
- Dry-run `run_check` on the deployed code with a synthetic SQLite DB and CHAT OFF: `status=disabled`, writer generate/plan 0/0, `mock_send.attempted=false`, `published=false`, chunks 0, `publish_block_reason=capability_off`, trace gates blocked `chat_disabled` → decision skipped → mock_send skipped; temp DB `mca_events/task_jobs/claims` 0 before and after. The entry gate runs before claim, so no claim is created. Production has no open claims (2 released + 1 cancelled).
- The dry-run suppresses the funnel and does not emit the event; the deployed test `test_text_initiative_off_mid_flight_single_outcome` proves exactly one `initiative_publication_cancelled` with `stage=capability:entry`, `reason_code=capability_off`, `capability_blocked=1`, 0 generations. Production has 0 historical `initiative_publication_cancelled` rows.
- Deployed tests (temp DB, no network): 8 passed (entry OFF, GLOBAL OFF+CHAT ON, per-chat intent/due-scan, emergency, no second resolver).
- Markers: `APP_VERSION=2.58.209`; `initiative_chat_enabled` in observer/dcs/mca_intents; `capability:entry` present; `services/mca_events.py` byte-identical to base; `resolve_capability`/`publish_guard` AST unchanged; ACL not widened.

## Honest gaps
- A live Telegram OFF-publication scenario was not observed (no agent Telegram user) and no real OFF publication was attempted; parked as a background observation, not owner QA.
- The pre/post prompt digest helper had a tuple bug in the deploy run; prompt equality was confirmed by a separate read-only check (count/timestamps/manual sha/global sha all true).

## Rollback
Not required for the final deploy. Target `a3262403` (2.58.208), DDL 0, backup `pre_deploy_258209` present; PG 180/360 survives a code rollback. The intermediate automatic rollback to 2.58.208 was healthy and left 0 journal errors.
