# Deploy 2.58.215 — evidence (2026-11-18)

Deploy executed as an emergency recovery by the Orchestrator over the existing SSH key after several subagent sessions were killed by repeated OpenCode server restarts. Every step below is a real production fact.

## Identity

| Field | Value |
|---|---|
| Deployed SHA | `f20645f13bbd742aae380596dd9ead52b5888a84` |
| Branch | `release/p0-2.58.215` |
| Version | `2.58.215` |
| Previous / rollback | `ea9f760f…` (2.58.214) |
| Manifest | `.deploy/release.json`, `deployer=orchestrator-emergency`, `dirty_tracked=false`, `previous_version=2.58.214` |
| Product tree | identical to content tip `2b00ad03` (`git diff 2b00ad03..HEAD -- . ':(exclude)plans'` empty) |
| Unit | `active`, `NRestarts=0` |
| Health | local and public `/healthz` = `{"status":"ok","version":"2.58.215"}` |
| Schema | `user_version=47`, 130 tables, no DDL |

## Backup

`backups/predeploy-258215-20261118T044953Z.db`, 3 931 025 408 B, sha256 `cd2698c19f8c942e8e46838722eae813b60c7e190c3b4d6c1ffcc5ed91287dde`, `integrity_check=ok`, `quick_check=ok`, `user_version=47`, 130 tables. Free space before backup 65.6 GB against a need of 8.2 GB (≈7.9x). The backup was created by the interrupted phase-A session and independently re-validated (same sha256).

## Disk

`disk audit` before cleanup: deploy backups 3 / 10.8 GiB. `disk cleanup --apply`: `deleted=1 bytes_freed=3814223872 (3.6 GiB)`. Remaining deploy backups: `predeploy-258215…` and `pre_deploy_258214…`; daily `local_database_20261118.db` and facts untouched. Second dry-run: `candidates=0`. Free after: 65 GB (31% used).

## L1 — controlled real call (one request)

Route: `model=z-ai/glm-5.3-uncensored`, `provider=nanogpt`, `endpoint=nano-gpt.com`, `key_slot=main`, `dedicated=false`, `usable=true`; `timeout_seconds=180`, `deadline_seconds=360`, `timeout_source=transport_policy`; `output_field=max_tokens`, `max_output_tokens=4608`, `output_reserve=2048`, `output_source=model_capability+max_output`, `max_output_ceiling=131072`; `context_window=1048576`, `context_source=provider_catalog`, `window_confidence=verified`, `window_estimated=false`; `supports_reasoning=true`.

Completion: `finish_reason=stop`, `max_output_tokens_sent=4608`, `attempt=1`, `fallback_chain=[]`, elapsed 8 956 ms, usage prompt 5 031 / completion 448 (reasoning 296), cost ≈ $0.0073. Plan parsed: action `silent`, response_act `other`, execution_mode `none`, confidence `low`, capabilities `[]`. `failure_mode=success`.

This is the direct before/after of the incident: previously HTTP 200 with `finish_reason=length`, `out=512`, empty content and deterministic fallback; now 4608 tokens sent, reasoning 296 fits, a structured plan is returned, one attempt, no fallback.

## Vision — nine-asset re-drive after deploy

The reusable backup pre-dates the fix, so the re-drive used the live production state. The nine stored assets (`08898876…`, `86cc901e…`, `37bef817…`, `6df01f88…`, `3758bc84…`, `e471f16e…`, `3c670dd4…`, `6aa46816…`, `eed4777c…`) were retried through the existing `TaskJobStore.set_next_retry` operation: 9/9 `changed=true` (attempt 3→4 where consumed).

Outcome after 75 s: **0 analyses** for the nine assets. Job results: 2 × `vision_missing_source` with `error_code=invalid_file_id` (attempt 4/4) and 7 × `deadline_exceeded` (attempt 3/4, `error_code=null`). The old `vision_unavailable` download reason is no longer the observed class, which confirms the download transport change is active, but the end-to-end Vision path is **not proven**: the remaining failures are in the analysis/deadline stage (and two ids rejected as invalid), not evidence of a successful download+analysis. The local Bot API files directory is still unwritable (separate infra lane), and these 9 runs did not demonstrate the cloud fallback succeeding end to end.

Honest status: Vision download transport deployed; **nine-asset end-to-end not achieved**; further diagnosis of `deadline_exceeded`/`invalid_file_id` is required before any VERIFIED claim. No analysis row was fabricated and no job was marked successful.

## Scheduler

Deployed code contains the worker-thread claim and explicit grace. Production lag measurement and the `slot_claims`↔`summary_runs` reconciliation were not completed in this window; the build-time probe measured 547 ms claim with 16 ms loop gap. Postdeploy measurement remains a separate check.

## Rollback

Target `ea9f760f` (2.58.214), schema 47, DDL 0, data not reset. Backup `predeploy-258215…` plus `pre_deploy_258214…` retained (keep=2).

## Residual risks / not verified

- Real L1 call: **verified** (one request, fields above).
- Vision end-to-end: **not verified**; 9 assets retried, 0 analyses, remaining classes `invalid_file_id` and `deadline_exceeded`.
- Scheduler production lag/reconciliation: not measured postdeploy.
- `MEDIA_DOWNLOAD_CLOUD_FALLBACK` effective state: default ON in code; not independently re-dumped after deploy.
- The deploy was executed by the Orchestrator over SSH in emergency mode; no DevOps subagent completed the run.


## Vision recovery after the local Bot API ACL fix (same window)

The production root cause was confirmed and repaired as a separate infrastructure action: the local `telegram-bot-api` container runs as uid 101 (`messagebus`), while the bind-mounted files tree was owned by `999:987` with mode `2775` and no ACL entry for uid 101, so the local server could not materialise files and returned 400 for every id. The original owner/mode and the full recursive ACL were recorded first (5 445 lines, `/tmp/tgapi-acl-before-20261118T053540Z.txt`); then a minimal ACL was added recursively (`u:101:rwx` plus the default entry) without changing ownership or mode. Before/after checks under uid 101: `DIR_WRITABLE`, `FILE_WRITABLE`.

Immediately after the ACL fix, seven new files were materialised by the local Bot API within five minutes, and the nine-asset Vision re-drive produced real results:

| Outcome | Count | Detail |
|---|---|---|
| `ready` analyses | **5** | real `visual_description` 146–332 chars, `ocr_blocks` 0–1 589 chars, model `nvidia/nemotron-3.5-super-vl:free`, completed_at current |
| completed jobs | 3 | `reason_code=null`, `error_code=null` |
| downstream | success | `vision_media` `stage=consumers` = success for completed assets |
| still failed | 4 × `deadline_exceeded` (attempt 4/4) | analysis-stage deadline, not download |
| still failed | 2 × `vision_missing_source` / `invalid_file_id` (attempt 4/4) | ids rejected as invalid |

The journal shows a successful `vision_adapt` with `transport_success=true`, `schema_valid=true`, `analysis_ready=true`, output 1 612 tokens (1 209 reasoning) and a following `outcome=success stage=consumers`. This proves the end-to-end path **download → analysis → store → consumers** works again for the five recovered assets; it does not prove all nine, and the four `deadline_exceeded` plus two `invalid_file_id` remain open classes to diagnose. No success was fabricated.

The ACL change is reversible: the recorded `getfacl -R` snapshot is the rollback input (`setfacl --restore=/tmp/tgapi-acl-before-…`), and the owner/mode were not modified.
