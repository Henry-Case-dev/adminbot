# Delta-review 2.58.231 - P0-EMBED-503-FAILOVER postdeploy park + bounded spend-group probe

- Task: `p0-embed-503-failover` (P0). Independent pre-deploy delta review; product/tests/maps/queue untouched.
- Candidate: branch `release/p0-embed-postdeploy-2.58.231`, tip `7a4d5724da04fd34821584717d63657f6fc53a50`,
  content tip `08d213b5f4456d609ffb01d2528d34d43de74c6d`, code `8ca1371d3` (source `7171a227d`),
  evidence `05b80b9a4` (source `fe5ab2c5e`), bump `08d213b5f`, docs `7a4d5724d`.
- Base/rollback: `d86bf66d408266c928e24714c2f5779a4ddf8ebe` (2.58.230, schema 48, DDL 0).
- Date: 2026-11-22. No deploy/SSH/LLM/DB/production action in this review.

## 0. Verdict

**APPROVED_FOR_DEPLOY.** Lineage and scope hold; D1/D2/D3 are implemented and covered by discriminating
tests (the 11F/8P RED on base was reproduced here), the 32/35/35 bump is correct, and manifest/runbook carry
the mandatory postdeploy proof (restart -> probe -> real `graph_facts_vec`/KNN/backlog) plus honest external
constraints. No VERIFIED claim before a deployed SHA and production observations.

```json
{
  "artifact": "P0-EMBED-503-FAILOVER delta-review r1 (release 2.58.231)",
  "task": "p0-embed-503-failover",
  "ticket": "P0-EMBED-503-FAILOVER-POSTDEPLOY",
  "reviewed_tip": "7a4d5724da04fd34821584717d63657f6fc53a50",
  "reviewed_content_tip": "08d213b5f4456d609ffb01d2528d34d43de74c6d",
  "reviewed_code": "8ca1371d341d9b322abe4cb8a0b4107cdb8f3524",
  "reviewed_code_source": "7171a227d93fdb990c591a65fc0a33bd110ce092",
  "reviewed_evidence_commit": "05b80b9a48a10577f7b334392f1256de49fff282",
  "base_rollback": "d86bf66d408266c928e24714c2f5779a4ddf8ebe",
  "base_version": "2.58.230",
  "version": "2.58.231",
  "previous_review": "postdeploy-fix-review-r1.md (master 73a6ca8f0, APPROVED_FOR_RELEASE_PREPARATION)",
  "verdict": "APPROVED_FOR_DEPLOY",
  "deploy_allowed": true,
  "blocking_findings": [],
  "in_scope_blocking": [],
  "critical_out_of_scope": [],
  "nonblocking": ["EMBED-POSTDEPLOY-R1-N01", "EMBED-POSTDEPLOY-R1-N02", "REL231-NB01", "REL231-NB02", "REL231-NB03"],
  "backlog_carried_not_reaudited": ["REL230-N04", "REL230-N05", "E503-R1-N01"],
  "lineage_ok": true,
  "commits_in_range": 4,
  "merge_commits_in_range": 0,
  "patch_id_identical": true,
  "product_files": ["services/embedding_control_plane.py", "tests/test_p0_embed_503_failover.py", "config/settings.py"],
  "product_delta_stat": {"services/embedding_control_plane.py": "+253/-28", "tests/test_p0_embed_503_failover.py": "+324/-4", "config/settings.py": "1 line + changelog"},
  "version_wave": "32 files, 35 insertions / 35 deletions",
  "routes_web_migrations_db_prompts_handlers_unchanged": true,
  "ddl": 0,
  "schema": 48,
  "new_flags": 0,
  "new_endpoints": 0,
  "app_version": "2.58.231",
  "js_pins": "4/4 rc=0",
  "honest_limitations": {
    "n01": "same-process spend-429 probe waits for credential cooldown; not universal self-heal",
    "n02": "second healthy credential of the same quota group may be skipped; prod has one key per Google group",
    "live_vector_knn_backlog": "postdeploy only (runbook section 5), not claimed here"
  },
  "verified": false
}
```

## 1. Lineage, patch-id, scope (verified)

- `git merge-base --is-ancestor d86bf66d4 7a4d5724d` -> true; commits in range = **4**; merges = **0**;
  `origin/release/p0-embed-postdeploy-2.58.231` = `7a4d5724d` (push is current).
- Patch-ids match: code `c5cd409470a3eb3c3c3141b862de6ca94a5eb8d0` (`8ca1371d3` = `7171a227d`),
  evidence `88fe3ef441703664f28f3b72c5253df544b98061` (`05b80b9a4` = `fe5ab2c5e`); 0 conflicts.
- `git diff --name-status d86bf66d4..7a4d5724d`: product = `services/embedding_control_plane.py` (+253/-28),
  `tests/test_p0_embed_503_failover.py` (+324/-4), `config/settings.py` (version line/changelog), 31 files of the
  standard version wave (version-only), `plans/.../evidence/postdeploy-fix.md` and release evidence (docs).
- `git diff --name-only base..tip -- routes web migrations database.py prompts handlers indexes` -> empty.
  C2 `feat/mod-acl-m4c2` is untouched at `ba8b93121`; no `mod-acl`/`m4c2` path in the candidate.
- `git diff --name-status 08d213b5f..7a4d5724d` -> only `plans/.../evidence/release-2.58.231/*` (docs-only);
  product diff from the content tip is empty, as runbook sections 3.4/4 require.
## 2. Bump and invariants

- `APP_VERSION = "2.58.231"` (`config/settings.py`); `git show --stat 08d213b5f` = **32 files, 35/35**.
- Every non-product diff line is only `2.58.230 -> 2.58.231` (24 Python version-pin files, 4 JS regex files,
  2 tools, `plans/docs/param-registry-round1025.meta.md`). Those 31 blobs keep their byte size.
- BOM/EOL: `config/settings.py` base and tip have the identical profile (CRLF 3645, LF-only 1, UTF-8 BOM);
  the +892 byte delta is the rewritten changelog on the same line, not an EOL change. JS/meta stay LF, no BOM.
- No live `2.58.230` pin remains: only the historical changelog entry ("Prior 2.58.230"), one service docstring
  (postdeploy defect 2.58.230) and one RED-test docstring mention it.
- JS version pins hotfix7/8/9/10 -> 4/4 `rc=0`; `node --check web/app.js` rc=0; `py_compile` of 29 changed .py
  files rc=0; `git diff --check base..08d213b5f` rc=0 (rc=2 appears only on the docs commit - see NB01).

## 3. Code: D1 / D2 / D3 / MSI

- **D1** (`_mark_transport_failure` now returns `EmbeddingCredential | None`; new `_park_transport_credential`):
  with another CONFIGURED leg present, a 5xx/timeout credential is excluded immediately and parked in the
  existing `credential_health` (HEALTH_COOLDOWN 60 s) even when the alternative is currently unusable. A truly
  single configured leg returns `deferred_park` and is parked at operation terminal (:1635-1639), so the
  bounded 4-attempt retry is preserved. No second breaker.
- **D2**: `_GROUP_PROBE_INTERVAL_S=900`, per-group in-memory `_group_probe_last` (cleared by `reset_runtime`),
  `group_parked_kind/spend_parked/group_probe_due/note_group_probe`; `acquire(..., ignore_group_cooldown=True)`
  only for one P2 probe (concurrency/AIMD still enforced); the probe is exactly one `_call_with_segmentation`;
  success -> existing `set_group_state(healthy, "probe_ok")`; 429/5xx -> group stays parked and the caller raises
  `EmbeddingGroupCoolingDown`; 401/403 re-raise; code defect -> `EmbeddingCodeDefect`; throttle is noted BEFORE HTTP.
- **D3**: when `_pick_credential() is None` and `excluded` is empty - if ALL groups are healthy ->
  `EmbeddingNoUsableCredential` without acquire; otherwise `blocked` is non-empty (guard right above) and the
  wait targets the blocked group with the minimal `next_allowed_at`, not the healthy `pool[0]`; no spin.
- **MSI admission / identity / routes / prompts / handlers / web / DDL unchanged** (scope diff above); the MSI
  suite is green 10/10. The probe reuses the same write path and does not bypass admission.
- Callers: `embed_recovery_tick` -> `backfill_graph_fact_vectors`/`backfill_archive_vectors` call `_embed` with
  `_PRIO_REPAIR` (= `P2_REPAIR`); `MemoryManager.initialize()` performs `_embed(["probe"], priority=P2_REPAIR)`
  (summary_memory.py:2721) - the prod sequence in runbook section 5.2 exists in code.
- Restart path: `load_group_states()` preserves `state/next_allowed_at/note`; `spend_parked()` recognizes the
  persisted `parked kind=spend ...` note; `credential_health` is in-memory and a restart clears it (read +
  independent probe below).

## 4. Executed checks (this review, candidate)

| Check | Command (abridged) | Result |
|---|---|---|
| New failover suite | `pytest tests/test_p0_embed_503_failover.py -q` | **19 passed** (4.63 s) |
| MSI admission | `pytest tests/test_p0_embed_admission_msi.py -q` | **10 passed** (5.34 s) |
| 19-file profile (same list as 2.58.230) | `pytest <19 files> --deselect ...warning_coalesced` | **667 passed, 1 deselected, 1 warning** (67.49 s) |
| evol010 + embed_meta_wire | `pytest tests/test_evol010_embedding_defects.py tests/test_embed_meta_wire.py` | **16 passed** (3.93 s) |
| Pin-guard (24 version-pin files) | `pytest <24 files> -q` | **856 passed / 4 failed** (73.23 s), same 4 IDs |
| Base control of those 4 IDs | same 4 tests in the `d86bf66d4` worktree | **4 failed** (10.06 s); worktree left clean |
| RED control | base service blob + candidate test file | **11 failed / 8 passed** (3.76 s); blob restored to `62f8883` |
| B1 status e2e (Playwright, 6 viewports) | `python tools/ui_mod_acl_m4b_status_e2e.py` | **138 checks / 0 failures**, `M4B-STATUS-E2E-OK` |
| JS pins / app.js / py_compile | `node ...`, `node --check`, `py_compile` | 4/4 rc=0; rc=0; 29 files rc=0 |
| `git diff --check` on content tip | `git diff --check base..08d213b5f` | rc=0 |

The RED failures are assertion-level and behavioral (`['k-primary'] * 4 != ['k-primary']`, missing park/probe),
not missing-symbol failures. The base control reproduces exactly the same 4 pin IDs, i.e. they are pre-existing.

## 5. Independent risk-driven challenge

A one-off probe (outside the repo, deleted afterwards) used the real `QuotaGroupRegistry`, `PriorityScheduler`
and `EmbeddingExecutor` against a fake persisted `embedding_quota_state`: `google_free_1/2` = `exhausted`,
future `next_allowed_at`, note `parked kind=spend est=utc_day_end`, `apinet_paid` healthy.

- Restart path: `blocked=True`, `spend=True`, `kind='spend'`, `due=True` -> `_pick_group_probe` selects
  `fallback_1` and immediately notes the probe slot (per-group throttle). A second `_pick_group_probe` in the
  same window selects `fallback_2` - the documented per-group throttle (NB02), not spam: 1 probe/group/900 s.
- Success path: `set_group_state('google_free_1', healthy, 0, 'probe_ok')` -> a fresh registry after
  `load_group_states()` sees `healthy/probe_ok`, `blocked=False`, `spend=False` (persistence works).
- Expired window: `blocked=False`, `spend=False`, note `cooldown_expired` - after 00:05Z the group needs no probe.
- The P1 no-spin / zero-HTTP-under-credential-cooldown path is covered by the suite (CoolingDown/NoUsable) and
  matches the prior review's independent probe.

Bottom line: the runbook's central promise (restart + persisted spend park -> exactly one P2 probe -> healthy) is
independently confirmed on the real classes; the production effect (live 200/3072, `graph_facts_vec` growth,
KNN hit, backlog) remains a deploy check.
## 6. Manifest and runbook

- `manifest-dry-run.json`: `version=2.58.231`, `previous_sha=d86bf66d4...`/2.58.230, `deployed_sha=08d213b5f...`,
  correct `release_branch`, `dirty_tracked=false`, `effect=deploy`; `.deploy` was removed. The docs commit above
  the bump does not change product bytes, and the runbook requires recording the actual HEAD plus an empty
  product diff from `08d213b5f`.
- Runbook covers: profile/MSI/backlog T0 preflight without secrets; backup keep=2 and disk; actual manifest before
  restart; restart; postdeploy health/version/identity/schema/DDL/NRestarts/journal/digests/disk; section 5 - the
  restart clears the in-memory credential cooldown, the persisted spend-parked group is probed by the first P2
  tick, mandatory real `graph_facts_vec` growth + KNN on a backfilled fact + backlog before/after, 429/5xx ->
  stays parked (honest degradation); prohibitions: manual state/model/key/settings edits, reindex, mass backfill,
  forced 503; `apinet` 503 and Google 429 are declared external. Rollback `d86bf66d4`, schema 48, DDL 0.

## 7. Findings

No blockers.

Nonblocking (inherited, honestly confirmed):
- `EMBED-POSTDEPLOY-R1-N01` - in the same process after a spend-429 the probe does not bypass the credential
  cooldown; recovery waits for cooldown/restart. Not universal self-heal; the postdeploy incident is covered by
  the restart.
- `EMBED-POSTDEPLOY-R1-N02` - a second healthy credential of the same quota group may be skipped (prod has one
  key per Google group); not exercised live.

New observations (non-blocking):
- `REL231-NB01` - `git diff --check base..HEAD` = rc=2 because two committed `test-output/*.txt` capture pytest
  output containing trailing whitespace; content tip returns rc=0 and no product file is involved. The assembly
  statement "diff --check rc=0" is correct for the content tip.
- `REL231-NB02` - the probe throttle is per group: the next P2 call inside the window may probe the SECOND parked
  group (at most 1 probe/group/900 s). This matches runbook section 5.2 and the prior review; no spam.
- `REL231-NB03` - the probe slot is noted before `scheduler.acquire`; on `EmbeddingConcurrencyBusy` the probe is
  skipped and that group waits for the next 900 s window. Conservative, no retry storm; unlikely in the current
  single-process maintenance profile.

Backlog carried without re-audit: `REL230-N04`, `REL230-N05`, `E503-R1-N01`.

## 8. Limitations of this review

- No production/SSH/LLM/DB was touched; the live provider, real `graph_facts_vec`/KNN/backlog, the TMA session and
  the deployed SHA were not observed - that is postdeploy (runbook sections 4-5) and VERIFIED is not claimed.
- UI: there is no `web/*` product change (0 files); the visual layer was checked with deterministic Playwright
  (B1 138/0, 6 viewports) and by inspecting the desktop_1440 and mobile_390 renders (no clipping/overflow).
  Browser Use in a real session was not run: it needs the production backend/session and the release has zero UI
  byte delta; B2/B3 reports record `status_version=2.58.231`. The real production version string is postdeploy
  section 4.
- The RED/base controls used a temporary blob swap inside the candidate worktree with verified restoration
  (`62f8883` = tip blob, `git status` empty); no separate clean base worktree was created.
- The 19-file profile and the 24-file pin guard were rebuilt from the file list recorded in 2.58.230 (same names).
  `pytest-timeout` is missing in the global Python, so runs used the project venv (`C:\Code\Python\adminbot\.venv`);
  timings differ from the evidence, counts match.
- The full ~10k test repository was not run; the profile is targeted, as in the previous releases.

## 9. Decision

Deploy of 2.58.231 is allowed under the runbook conditions: deploy only the authorized `08d213b5f`/actual HEAD
with an empty product diff, record the manifest before restart, keep the rollback backup (keep=2), then run the
mandatory postdeploy section 5 (probe -> real vec row -> KNN -> backlog; 429/5xx = honest external degradation,
not VERIFIED). On a bytes/identity mismatch roll back to `d86bf66d4` (2.58.230, schema 48, DDL 0).