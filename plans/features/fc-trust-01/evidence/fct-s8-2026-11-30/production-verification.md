# FC-TRUST-01 S8 read-only production verification

Date: 2026-11-30
Scope: read-only verification of the already deployed FCT-192 S4/U2 release. No deploy, restart, setting change, prompt change, or live chat was performed.

## Candidate identity and runtime

The approved candidate named for this check is `30ec9a024c5e80170ae6c2702481c82a9873aaa4`, tree `a66a41c09efb6250de9930891f9ba4da9d36c56f`, version `2.58.276`. The candidate parent is `d483b98f930cb9f2e3c7bcabe4602b85b730ba93`. The recorded production rollback baseline `04b8486f64b98bee5fd20dd767172add2ea4e96c` is an ancestor of the candidate. A rollback dry-run was not performed.

Read-only production commands and results:

```text
ssh -i %USERPROFILE%\.ssh\adminbot_vps -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=15 root@192.255.209.205 "cd /var/www/admin_bot && git rev-parse HEAD && git rev-parse HEAD^{tree} && git show -s --format=%P HEAD && git branch --show-current && git status --porcelain"
HEAD      30ec9a024c5e80170ae6c2702481c82a9873aaa4
TREE      a66a41c09efb6250de9930891f9ba4da9d36c56f
PARENT    d483b98f930cb9f2e3c7bcabe4602b85b730ba93
BRANCH    release/2.58.275
STATUS    ?? .cache/

curl.exe -fsS --max-time 15 https://admin-bot.duckdns.org/healthz
{"status":"ok","version":"2.58.276"}

systemctl show admin_bot --property=ActiveState,SubState,NRestarts,ExecMainStartTimestamp --no-pager
ActiveState=active
SubState=running
NRestarts=0
ExecMainStartTimestamp=Sun 2026-11-29 12:07:56 UTC

journalctl -u admin_bot -p err --since '2026-11-30 00:00:00' --no-pager -n 50
-- No entries --

df -Pk /var/www/admin_bot
/dev/vda1 103083636 54762736 43061948 56% /
```

The only untracked production path is the pre-existing runtime `.cache/`. Changed deployed bytes match the delivery record: `services/factcheck_service.py` SHA-256 `38a86dd902e0172d0f8a7f2648af7a10b486ae885fad52f865feb56d76c8d583` and `tests/test_fc_trust_relation_binding.py` SHA-256 `a4294225fd3d2a9f8cc347997b42bcf3b5eb2933e41b36101df1ad0897f071ee`. The delivered factcheck prompt file hash is `4cd1e893d8c5fed8566ed242af1b1c54d90da91d71bd6dd7b782f1415dde1bb4`.

## Schema and saved/effective configuration

Production read-only SQLite checks through `venv/bin/python` returned `PRAGMA user_version=50`, `PRAGMA quick_check=ok`, and 132 rows in `sqlite_master` with `type='table'`. The existing delivery record for the same database reports 131 tables. The verification query counted every SQLite table entry and did not exclude SQLite-internal tables, so the counts may use different conventions. No schema migration was run and no schema change is indicated by the unchanged user version.

Exact SQLite command:

```bash
cd /var/www/admin_bot && venv/bin/python - <<'PY'
import json, sqlite3
db = sqlite3.connect('file:local_database.db?mode=ro', uri=True)
print(json.dumps({
    'user_version': db.execute('PRAGMA user_version').fetchone()[0],
    'quick_check': db.execute('PRAGMA quick_check').fetchone()[0],
    'tables_including_internal': db.execute(
        "SELECT count(*) FROM sqlite_master WHERE type='table'"
    ).fetchone()[0],
}, sort_keys=True))
db.close()
PY
```

The existing delivery record reports PostgreSQL 559 `bot_settings` rows, 3 `chat_profiles`, 30 public tables and no migration tables. Its read-only settings snapshot hashes are `105c5729485ed7132406ee9f701854673b380ce98f17c23a8d2abf5e6b7f35a7` for `bot_settings` and `e3442c3cbf86e4d3fa3109ee3dd6b80643ba470cf1e0449b70266222df5df656` for `chat_profiles`. Versioned config-data aggregate SHA-256 was unchanged before and after delivery at `5e7b18ed1ce4da4599e9b80ad3448106d6c141bcafbf663300b50ac4c1ac2956`.

An additional PostgreSQL connection used asyncpg with `default_transaction_read_only=on`, selecting only the three factcheck flag keys. It returned PostgreSQL `16.15`, 559 settings, and these saved global values. Exact query and invocation:

```python
dsn = dotenv_values('.env')['POSTGRES_DSN']
conn = await asyncpg.connect(
    dsn, timeout=8,
    server_settings={'default_transaction_read_only': 'on'},
)
rows = await conn.fetch(
    "SELECT key,value,category,updated_at FROM bot_settings "
    "WHERE key=ANY($1::text[])",
    ['flags.factcheck_pipeline_v2',
     'flags.factcheck_suitability_gate',
     'flags.factcheck_wide_context'],
)
```

The command was run as `cd /var/www/admin_bot && venv/bin/python - <<'PY'` over the authenticated SSH session, after importing `asyncpg` and `dotenv_values`. Output contained no DSN or credential.

| Key | Saved value | `updated_at` |
|---|---:|---|
| `flags.factcheck_pipeline_v2` | `true` | `2026-10-20 09:44:06.723000+00:00` |
| `flags.factcheck_suitability_gate` | `false` | `2026-10-20 09:41:26.093986+00:00` |
| `flags.factcheck_wide_context` | `true` | `2026-10-26 08:29:48.870318+00:00` |

The deployed resolver reads the saved hot `flags.factcheck_pipeline_v2` value before env/factory defaults. The v2 pipeline is therefore effectively enabled globally in the running deployment. The saved value predates this release and was not changed. The suitability flag remains explicitly false. The deployed factory default for v2 is true. The release diff has no changes to `config/settings.py` or `services/factcheck_prompts.py`, and the deployed prompt hash matches its recorded pin.

Limit: the delivery record says a pre-mutation PostgreSQL row-hash comparison was unavailable. This check confirms the current saved values and their timestamps, while the before/after config aggregate and cache fingerprints are recorded in the delivery evidence. It does not claim a before/after hash of PostgreSQL rows.

## S8 row assessment

The following status is an evidence assessment for the seven requested rows. The FC map was not edited.

| Row | Assessment | Evidence and remaining gap |
|---|---|---|
| FCT-220 | Remains pending | The deployed identity, health and U2 relation-binding fixture do not perform the independent Mironov replay from S7 scenario 8. No replay or live result was fabricated. |
| FCT-221 | Remains pending | The independent U2 review was located in the active FC worktree and SHA-256 verified as `A7F80DD218F556F4EDC9E89A69FA2EC11F492D51F8D9572B9F2BF55C7E89EDDD`. It approves the exact candidate and independently probes claim-to-passage binding. Its bounded scope covers FCT-192 relation semantics, while the review does not examine source authority/URL provenance or the wider S7 search assertions. It is insufficient by itself for the full three-part system-level requirement. |
| FCT-223 | Remains pending | Requires a fresh, previously unused claim through active external providers and the complete query/read/proof/verdict/publication path. No provider-backed run or live chat was attempted. |
| FCT-224 | Remains pending | Delivery evidence has 45 passing FCT deterministic fixture tests. It does not establish the requested cross-product regression coverage for direct/vision/search, commands, admin, QRNG, self-diagnostics, memory, histories and PostgreSQL on this deployed candidate. Production health is not a substitute for those checks. |
| FCT-225 | Remains pending | The S0 reconciliation artifact's recorded SHA-256 values for `pvr-fc-corrective-01/requirements-map.json` and `factcheck-clean-publication/requirements-map.json` still match the current files. However, the PVR-FC map has `deployed_commit=""` and 7 PENDING rows; the FCP map has empty candidate/deployed commits and 7 PENDING rows. Those tracked gaps mean all affected FC/FCP obligations are not reconciled to this deployed SHA. |
| FCT-226 | Partial, remains pending | The deployment record has an unchanged pre/post versioned config-data aggregate and cache fingerprint, post-delivery settings snapshots, no changed settings/default or prompt files in the release diff, and the production prompt hash matches the pin. The live global v2 override is unchanged from its October timestamp. However, the delivery record explicitly lacks a pre-mutation PostgreSQL row hash, so unchanged owner/global/per-chat saved settings are not proven by a database before/after comparison. |
| FCT-227 | Evidence-complete for this delivery | The exact-candidate independent review, fast-forward release delivery, production identity, version, runtime health, schema, settings, journal, cause and before/after examples are available in the linked U2 review, delivery record and this report. Outstanding scenario/regression/map acceptance remains separately open in FCT-220/221/223/224/225/226. |

## Release cause and bounded before/after examples

The U2 review identifies the concrete cause addressed. Quantitative metric binding had been applied too broadly, so unrelated numeric evidence could incorrectly support a qualitative claim. The corrective accepts `number:<metric>+<unit>` only where the current claim already has quantitative metrics and units. The `mixed` decision also validates the supporting and contradicting sides independently.

| Input/evidence shape | Before | Delivered candidate behavior |
|---|---|---|
| Qualitative claim with unrelated numeric evidence and no contained quote | Could be treated as supported by a numeric binding unrelated to that claim | Downgraded to `insufficient_evidence`, with a gap note and empty relation binding |
| A `mixed` claim with a metric-bound supporting side and a quoted contradiction | Heterogeneous support/contradiction could be downgraded because both sides were forced through the same binding rule | Remains `mixed`; valid heterogeneous bindings are represented conservatively as `quote` |

Next verification work remains the specific open S8 rows: independent Mironov replay (FCT-220), wider system-level reviewer confirmation (FCT-221), fresh-claim live provider E2E when providers are available (FCT-223), exact-candidate cross-product regression (FCT-224), FC/FCP map reconciliation (FCT-225), and a complete settings before/after comparison if available (FCT-226).

### FCT-225 source map comparison

The earlier S0 source map records these exact map-file SHA-256 values, which match the current files:

```text
plans/features/pvr-fc-corrective-01/requirements-map.json
15c2964c9c903a8931f22873d11e4a4ac8f7296203b67dbee9388cb759e986b4
candidate_commit=ce6b27f983b13c3917cba9109c73c19ef22cb6b3
deployed_commit=""
50 VERIFIED / 7 PENDING

plans/features/factcheck-clean-publication/requirements-map.json
15a392a89f49320031be7638ece8f60e62d1d2885f28082868cd961b2991e55c
candidate_commit=""
deployed_commit=""
7 PENDING
```

This verifies the known reconciliation gap against current map bytes and preserves the pending rows. It does not rebind or edit either map.

## Independent-review reference and procedure limits

The independent review was found at `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\fc-trust-01-5efb63338e2a-4b7ba59b\plans\features\fc-trust-01\evidence\fct-u2-2026-11-29\review-r2.md`. SHA-256 is `A7F80DD218F556F4EDC9E89A69FA2EC11F492D51F8D9572B9F2BF55C7E89EDDD`; it names the exact candidate and `APPROVED_FOR_RELEASE_PREPARATION`. The candidate tree contains the U2 builder/corrective evidence but no review file, so the review is retained in the active evidence worktree rather than the deployed tree. Its approval is scoped to the U2 relation-binding correction and is not treated as proof of the remaining S7/system-wide requirements.

SSH used one short key-only recon session and one sequential read-only verification session. No password/auth retries, parallel SSH sessions, settings or prompt writes, restart/deploy, disk cleanup, test fixture execution on production, or Telegram messages occurred. The first verification command used a nonexistent `.venv/bin/python` path and exited before Python ran; the corrected `venv/bin/python` read-only query completed successfully. No persistent temporary files were created on production.

## Result

FCT-227 is evidence-complete for the delivered release. FCT-220, FCT-221, FCT-223, FCT-224, FCT-225 and FCT-226 remain open for the specific reasons above. Current live effective v2 state is verified, while FCT-226's historical preservation comparison remains incomplete. This is a release-verification addendum only and does not declare FC-TRUST-01 complete.
