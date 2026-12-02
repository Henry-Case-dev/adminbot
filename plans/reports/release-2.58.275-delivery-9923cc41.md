# Release 2.58.275 — delivery evidence for `9923cc41c1b5dc6508400ead94d4fbdec85640a9`

Status: **DEPLOYED_AND_POSTCHECKED** (2026-11-29 UTC). This record covers the exact approved candidate only; no product files were edited by delivery.

## Authority and delivery identity

- Independent review: `APPROVED_FOR_DELIVERY_REVIEW`, exact candidate `9923cc41c1b5dc6508400ead94d4fbdec85640a9`; product parent `7e7f25832270e1bcf2e1d74c623fd2dcb35e9d9a`.
- Base/rollback dry-run target: `07eb6302d4ef5f74d5956a7dd3b6b354d99238ac`.
- Target: `root@192.255.209.205:/var/www/admin_bot`, systemd unit `admin_bot`.
- No repeated recon was made after the successful prior recon. One corrected delivery SSH session performed the checkout/restart; one subsequent SSH session collected the postproof after the first session stopped locally after restart on a shell formatting error. No duplicate deploy or retry storm occurred.

Production proof:

```
HEAD=9923cc41c1b5dc6508400ead94d4fbdec85640a9
REF=release/2.58.275
TREE=7f8db1cf0eca1a17e50454792bdc7772387dfe87
DIRTY_TRACKED=0
```

The deployed manifest recorded `deployed_sha=9923cc41c1b5dc6508400ead94d4fbdec85640a9`, `previous_sha=8daef97c86307327d93a932de9cb2e6f11f1dbb2`, and `version=2.58.275` at `2026-11-29T05:38:48.365805Z`.

## Runtime and effective state

- Version agreement: AST/import/manifest all `2.58.275`.
- Local health: HTTP `200`, `{"status":"ok","version":"2.58.275"}`.
- Public health: HTTP `200`, `{"status":"ok","version":"2.58.275"}`.
- Unit: `active`; `NRestarts=0`; `BOTPROCS=1`; stable `MainPID=1641534` at final settle.
- Effective direct-L1 canon: SHA-12 `64a80fb8c4ff`, length `21617`, known canon `True`, R4 present `True`, R3 section present `False`.
- Effective runtime includes `fragment_from_memory_originals=True`.

## Settings, prompts, schema and DDL

The delivery-session pre/post fingerprints were identical:

```
PG_ROWS=558
KV_SHA=dc72aa55cdc3c54b
PROMPTS=29
PROMPT_EMPTY=0
DIRECT_SHA12=2d0daa25422a
SETTINGS_PROMPTS_PRESERVED=yes
```

The read-only database checks after restart were `SQLITE_USER_VERSION=50` and `SQLITE_QUICK_CHECK=ok`. The candidate-to-rollback diff reported `DDL_FILES=` and `SCHEMA_DIFF_COUNT=0`; no schema migration or DDL was delivered.

## Journal, disk and rollback

- First post-restart journal window: `JOURNAL_LINES=700`, `J_TRACEBACK=0`, `J_SQL_ERR=0`, `J_CRITICAL=0`, `J_402_403=0`.
- Six-minute settle window: unit remained active, `NRestarts=0`, local/public health remained HTTP `200`; final journal counters were `J2_TRACEBACK=2`, `J2_SQL_ERR=0`, `J2_CRITICAL=0`, `J2_402_403=8`. The sampled lines are unrelated scheduled/runtime source-fetch activity (`anticliche` source unavailable); this is retained as a limitation rather than reported as a clean journal. No restart storm or database error was observed.
- Disk before/after: `/dev/vda1 99G 52G 42G 56% /`.
- `python manage.py disk audit`: deploy backup count `2` (keep=2), total retained bytes `20400595685` (19.0 GiB).
- `python manage.py disk cleanup --apply`: `deleted=0 bytes_freed=0 skipped=0 errors=0`; retention was already within policy.
- Rollback dry-run against `07eb6302d4ef5f74d5956a7dd3b6b354d99238ac`: `RB_RC=0`; temporary worktree removed, `RB_WORKTREE_LEFT=0`.
- Final tracked tree remained clean and delivery-created temporary files were removed: `FINAL_DIRTY_TRACKED=0`, `TMP_LEFTOVERS=0`.

## Limits

This proof establishes exact runtime identity, effective state, health, persistence/configuration preservation, schema state, disk retention and rollback-script readiness. It does not claim a deterministic live LLM multi-media scenario or prove that every unrelated scheduled source-fetch/HTTP event is caused by this release. Browser Use remains NOT_PASS (`oci` unavailable) and QM-08 remains incomplete as disclosed by the independent review; neither was a production deploy gate for this candidate.

Raw command output was retained in the delivery-session artifacts `adminbot-delivery-9923cc41.log` and `adminbot-postproof-9923cc41.log` under the approved local OpenCode temporary workspace; the compact facts above are the durable evidence record.
